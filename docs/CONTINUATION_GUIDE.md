# OpenOnlineFix — Continuation Guide

**Last updated: 2026-12-22 (session 4)**  
This guide explains the full architecture, known issues, relay server system, and how to continue development on another Claude account or with a local LLM (Ollama).

---

## Quick Start for a New Claude Account

Copy-paste this into a new Claude Code session to pick up where we left off:

```
I have an open-source Steam multiplayer compatibility layer project (like Goldberg Steam Emulator 
but with relay support). It's a DLL proxy/hook toolchain that lets Steam games use Spacewar 
(AppID 480) for multiplayer networking.

Project: https://github.com/zeyvu/OpenOnlinefix
Local path: D:\ooo\decompiled\python_reconstruction

Read docs/CONTINUATION_GUIDE.md first — it has the full architecture, current state, 
crash history, protocol specs, and all technical rules.

Key build scripts (Python generates C, compiles with MSVC):
- build_onlinefix.py: Core Steam API hooks DLL (the main one)
- build_relay_client.py: Separate relay client DLL (connects to custom relay server)
- build_steamapi_proxy.py: Steam API proxy for .NET games
- build_winmm_proxy.py: DLL loader (winmm.dll proxy)
- relay_server.py: Custom TCP relay server on port 1337

Reference files in other-ofme-games/ — original patches for 6 games to compare against.

CURRENT STATE (2026-12-20):
- 15 games patched and launching (single player confirmed)
- Relay multiplayer CONFIRMED working on 6 games: Moon Sweepers, How to Fish, Stardew Valley, Teardown, Gamble With Your Friends, Necesse
- 3 games online-incompatible: Raft & Valheim (PlayFab auth), Defilade (GodotSteam)
- EOS proxy built and working: Bread & Fred (was error 7000, now reaches multiplayer lobby)
- OnlineFix64.dll features: GetProcAddress trampoline, 5-byte short JMP hooks, vtable hooks 
  for ISteamMatchmaking (17), ISteamNetworking (6 P2P), ISteamUser, ISteamFriends, 
  ISteamUtils, ISteamApps. ManualDispatch callback injection. Real SteamID resolution.
  SteamAPI_Init + SteamInternal_SteamAPI_Init + SteamAPI_IsSteamRunning hooks.
  RestartAppIfNecessary calls real function with fake AppID.
  Re-hooking after steamclient integrity checks. Rich presence. Deferred set_steam_id.
  Real lobby join (relay for discovery only, then join host's REAL Steam lobby).

RELAY MULTIPLAYER RESULTS:
  WORKING (6): Moon Sweepers (IL2CPP), How to Fish (Unity Mono), Stardew Valley (.NET 6), 
               Teardown (custom engine, proxy mode), Gamble With Your Friends (AppID 3892270, Spacewar invites),
               Necesse (AppID 1169040, P2P LAN + Spacewar invites)
  INCOMPATIBLE (3): Raft (PlayFab), Valheim (PlayFab), 
                    Defilade (GodotSteam lobby error 15)
  TICKET VERIFICATION (1): Factorio (server-side Steam ticket check rejects Spacewar)
  NOT YET TESTED (4): Terraria, R.E.P.O (AppID 3241660), RV There Yet (AppID 3949040),
                      Ravenswatch (AppID 2071280)
  NOT COMPATIBLE (3): Bodycam (EAC+EOS), PEAK (GDK), Hearts of Iron 4 (needs Paradox launcher)

WHY SOME GAMES DON'T WORK ONLINE:
  Games that use third-party multiplayer backends (PlayFab, EOS, Photon) authenticate the 
  Steam session ticket server-side. The server sees AppID 480 (Spacewar) instead of the 
  real game's AppID and rejects it. This cannot be fixed with client-side hooks.
  Quick check: search game directory for PlayFab.dll, EOSSDK*.dll, Photon*.dll.

CURRENT PRIORITIES:
1. Test relay multiplayer on R.E.P.O, RV There Yet, Ravenswatch, Terraria
2. Collect per-game relay patterns for GUI auto-detection improvements
3. Build GUI auto-detection improvements based on collected patterns

CRITICAL RULES:
- Relay client is in SEPARATE DLL (RelayClient64.dll) — NOT inside OnlineFix64.dll
- NEVER call WSAStartup/connect in DllMain — use CreateTimerQueueTimer for delayed init
- NEVER use ihook on InitRelayNetworkAccess or GetRelayNetworkStatus (< 14 bytes)
- Always use __fastcall with dummy edx for x86 vtable hooks
- INI files MUST be ASCII (no UTF-8 BOM)
- Games must be launched from CLI (cd to game dir, then ./Game.exe), NOT via `start ""`
- Relay server must be running: python relay_server.py (port 1337)
- OnlineFix.ini [Relay] Server= must be 127.0.0.1 for local testing, LAN IP for 2-PC testing

Read the full CONTINUATION_GUIDE.md before making changes.
```

---

## Architecture Overview

### Three Modes

1. **Hook Mode** (default): Uses `winmm.dll` proxy as a DLL loader. When the game starts, Windows loads our `winmm.dll` instead of the system one. Our DLL reads `dlllist.txt` and loads each DLL listed (SteamOverlay, OnlineFix, StubDRM). OnlineFix polls for `steam_api64.dll` to appear, then hooks its functions and vtables.

2. **Proxy Mode**: Replaces `steam_api64.dll` (or `steam_api.dll` for x86) with our proxy DLL. The original is renamed to `steam_api64_o.dll`. Our proxy exports every function from the original DLL using assembly `jmp` stubs, but intercepts key functions (Init, RestartAppIfNecessary, RunCallbacks, ManualDispatch, etc.).

3. **Emulator Mode**: Uses Goldberg Steam Emulator (GBE) by detanup01. No Steam needed. LAN multiplayer only.

### DLL Chain (Hook Mode)

```
Game.exe
  -> loads winmm.dll (our proxy, forwarding all real winmm exports to winmm_o.dll)
    -> reads dlllist.txt
    -> LoadLibrary("SteamOverlay64.dll")
      -> loads Steam's GameOverlayRenderer64.dll for Shift+Tab
    -> LoadLibrary("OnlineFix64.dll")
      -> hooks LoadLibrary to intercept steam_api64.dll loading
      -> watcher thread polls GetModuleHandle("steam_api64.dll") every 100ms for 120s
      -> when found: hooks SteamAPI functions + patches ISteamClient/ISteamApps vtables
      -> hooks ISteamApps::BIsSubscribed to return true
      -> hooks ISteamApps::GetAppOwner to return current Steam user
      -> local achievement/stats storage in %PUBLIC%\Documents\OnlineFix\<AppID>\Stats\
    -> LoadLibrary("RelayClient64.dll")
      -> reads [Relay] from OnlineFix.ini
      -> 10s timer -> worker thread -> connects to relay server
    -> LoadLibrary("StubDRM64.dll") [only if Steamstub detected]
      -> bypasses Steamstub DRM (see DRM section)
```

### DLL Chain (Proxy Mode)

```
Game.exe
  -> loads steam_api64.dll (OUR proxy)
    -> LoadLibrary("steam_api64_o.dll") (original Valve DLL)
    -> all 300+ exports -> jmp [real_func] assembly stubs
    -> intercepted functions:
      -> RestartAppIfNecessary(appId): captures real AppID, returns false
      -> Init/InitFlat/InitSafe: forward to real (uses AppID 480 from steam_appid.txt)
      -> ManualDispatch_GetNextCallback: patches m_nGameID in callbacks 1101/1102/1108
      -> RunCallbacks: simple forward
      -> ISteamApps_BIsSubscribed: returns true
      -> ISteamUser_GetSteamID: forward to real
```

---

## Key Technical Details

### Spacewar AppID 480

All patched games run as Spacewar (AppID 480) on Steam. This lets multiple patched users see each other on Steam's network and send game invites. The `steam_appid.txt` file contains `480`, and our hooks ensure the game's own code sees its real AppID while Steam sees Spacewar.

**OnlineFix.ini** stores both:
```ini
[Main]
RealAppId=105600    ; Game's actual Steam AppID
FakeAppId=480       ; Spacewar -- what Steam sees

[Relay]
Server=127.0.0.1    ; Relay server address
Port=1337            ; Relay port (same as online-fix.me)
Enabled=1            ; Enable relay (0 to disable)
```

### ManualDispatch Callback Patching (Critical for .NET Games)

Games using Steamworks.NET (like Terraria) use `SteamAPI_ManualDispatch_*` instead of `SteamAPI_RunCallbacks`. When running as Spacewar (480), the `UserStatsReceived_t` callback (ID 1101) has `m_nGameID=480` instead of the real AppID. The game checks `m_nGameID == myAppID` and ignores mismatches, causing an infinite busy-wait.

**Fix** (in `build_steamapi_proxy.py`): Intercept `ManualDispatch_GetNextCallback` and patch callbacks 1101 (UserStatsReceived_t), 1102 (UserStatsStored_t), 1108 (UserStatsUnloaded_t):
- Replace `m_nGameID` from 480 to real AppID (captured from `RestartAppIfNecessary`)
- Force `m_eResult` to 1 (k_EResultOK) for callback 1101

### Steamstub DRM Bypass

Many Steam games use Steamstub DRM. The EXE has a `.bind` section containing encrypted code. On launch, Steamstub's TLS callback decrypts `.text`, removes `.bind` from memory, and validates via Steam.

**Two approaches:**

1. **EXE-swap** (preferred, used in deploy): Replace the game EXE with the Steamless-unpacked version. Original backed up as `Game.exe.drm_backup`. No runtime DRM bypass needed.

2. **Runtime StubDRM** (legacy, for reference): `StubDRM64.dll` reads `text_section.bin` (raw `.text` bytes from unpacked EXE), overwrites the encrypted `.text` in memory, redirects EP to OEP. Requires ASLR relocation fixups on x64.

**EXE-swap is preferred** because:
- Runtime StubDRM has ASLR complications (`.reloc` data directory zeroed by TLS callback)
- Some Steamstub versions use TLS callbacks that run before DllMain
- The unpacked EXE just works

### .NET Game Detection

.NET games (Terraria, etc.) only import `mscoree.dll` -- the .NET CLR loads everything at runtime via P/Invoke. `winmm.dll` proxy won't work because the game never imports it. These games MUST use proxy mode.

Detection in `gui.py`: Check if the game's PE imports contain `mscoree.dll` -> if yes, force proxy mode.

### PE Import Patching

For games that don't load `winmm.dll` (checked via PE imports), hook mode adds a fake import entry in a new `.ofpat` section. This makes Windows automatically load `OnlineFix64.dll` and `StubDRM64.dll` at startup.

### x86 vs x64 Calling Conventions

x64 uses Microsoft x64 calling convention (first 4 args in RCX, RDX, R8, R9). x86 COM/C++ vtable methods use `__thiscall` (this in ECX). In MSVC, `__thiscall` can't be used as a function pointer type, so we use `__fastcall` with a dummy `edx_unused` parameter:

```c
// x64
typedef bool (__fastcall *fn_BIsSubscribed)(void* self);

// x86
typedef bool (__fastcall *fn_BIsSubscribed)(void* self, void* edx_unused);
```

### Inline Hooking (ihook)

- **x64**: 14-byte absolute jump: `mov rax, addr; jmp rax` (48 B8 xx xx xx xx xx xx xx xx FF E0)
- **x86**: 6-byte push+ret: `push addr; ret` (68 xx xx xx xx C3)

Always `VirtualProtect` to `PAGE_EXECUTE_READWRITE` before patching, restore after.

### UTF-8 BOM in INI Files

`GetPrivateProfileIntA` (Windows API) cannot parse INI files with UTF-8 BOM (EF BB BF bytes at start). Always write INI files with `encoding="ascii"` in Python, never `encoding="utf-8"`.

---

## Relay Server System

### Overview

Steam's networking relay (ISteamNetworkingSockets / ISteamNetworkingUtils) provides NAT traversal and packet relay for multiplayer games. When two players can't connect directly (NAT, firewalls), Steam routes packets through Valve's relay servers.

Games show "Steam Relay Status: Connected/Not Connected" based on whether `InitRelayNetworkAccess()` succeeded and the client connected to relay infrastructure.

### Why We Need Our Own Relay

- **Valve's relay does NOT work with Spacewar (480)**: Calling `InitRelayNetworkAccess()` with AppID 480 causes an ACCESS_VIOLATION crash. Valve doesn't provision relay infrastructure for Spacewar.
- **Real OnlineFix uses `online-fix.me:1337`**: Their client DLL connects to this custom relay server. The server is VMProtect-protected and cannot be decompiled.
- **Without relay**: Games show "Not Connected", lobby creation fails, multiplayer matchmaking doesn't work (error 7000 on some games like Bread & Fred).

### Our Relay Server (relay_server.py) -- WORKING

A Python asyncio TCP server on port 1337 that handles:
- **Player registration**: SteamID + AppID mapping
- **Room management**: Players with the same RealAppId are in the same room
- **Lobby create/join/leave**: With host transfer on disconnect
- **Binary game data relay**: Direct send to target or broadcast to room
- **Heartbeat/timeout**: 60s timeout, 30s cleanup interval

**Protocol**: TCP socket, 4-byte length (LE) + 1-byte type (0x00=control JSON, 0x01=game data binary) + payload

**Running it**:
```bash
python relay_server.py                    # Default port 1337
python relay_server.py --port 1337        # Custom port
python relay_server.py --host 0.0.0.0     # All interfaces
python relay_server.py --debug            # Debug logging
```

**Hosting options**:
- Local (testing): `127.0.0.1`
- LAN: Any machine's IP
- Internet: VPS ($5/month), Oracle Cloud free tier, Fly.io free tier, or home server with port forwarding

### Relay Client — Separate DLL (2026-12-17)

The relay client is in a **separate DLL** (`RelayClient64.dll` / `RelayClient.dll`), built by `build_relay_client.py`. This isolates relay networking from the core Steam API hooks — if the relay crashes, it doesn't take down the game's Steam integration.

**Why separate**: Earlier attempts to build relay code into OnlineFix64.dll caused crashes. Calling steamclient vtable functions (CreateSteamPipe, ConnectToGlobalUser, GetISteamUser) from the relay worker thread crashed games like Teardown. Separating the DLLs eliminates this class of bugs.

**Implementation** (`build_relay_client.py`):
- Static link `ws2_32.lib` + `#include <winsock2.h>`
- WSAStartup is **never** called in DllMain — only from worker thread
- `CreateTimerQueueTimer` with 10s delay fires `relay_init_timer_callback`
- Timer resolves SteamID via flat API (safe from any thread), then spawns worker thread
- Worker thread: WSAStartup → connect (non-blocking, 5s timeout) → register → heartbeat loop (25s) → auto-reconnect (15s)
- Config read from `OnlineFix.ini` [Main] (AppID) and [Relay] (server, port, enabled) sections
- Logs to `relay_client.log` in game directory
- DLL_PROCESS_DETACH cleans up (closesocket + WSACleanup)

**Loading**:
- Hook mode: Listed in `dlllist.txt` after OnlineFix64.dll
- Proxy mode: Added to proxy DLL's import table via PE import patching in `build_steamapi_proxy.py`

**SteamID resolution** (in timer callback, before worker thread starts):
- Tries flat API: `GetProcAddress(steam_api64.dll, "SteamAPI_ISteamUser_GetSteamID")` with SEH protection
- Fallback: pseudo-unique ID from `GetCurrentProcessId() ^ (GetTickCount() << 32)`
- Does NOT call steamclient vtable functions (those crash from background threads)

### ISteamNetworkingSockets Functions to Hook (Phase 3)

These are the key functions for routing game traffic through our relay:
```
ISteamNetworkingSockets:
  - CreateListenSocketP2P -> register as host on relay
  - ConnectP2P -> connect via relay
  - SendMessageToConnection -> send via relay
  - ReceiveMessagesOnConnection -> receive from relay
  - GetConnectionInfo -> report "connected" status
  - CloseConnection -> disconnect from relay

ISteamNetworkingUtils:
  - InitRelayNetworkAccess -> connect to our relay (DON'T hook - too small, crashes)
  - GetRelayNetworkStatus -> report connected if relay is up (DON'T hook - too small, crashes)
```

**IMPORTANT**: Do NOT use ihook on InitRelayNetworkAccess or GetRelayNetworkStatus. These functions are likely < 14 bytes (tiny stubs) and the hook overwrites adjacent code. Use vtable patching or IAT hooking instead, or intercept at a higher level.

---

## Known Issues & Solutions

### Game-Specific Issues

| Issue | Cause | Solution |
|-------|-------|----------|
| Raft "online not available" | PlayFab auth rejects Spacewar (480) tickets | NOT FIXABLE — server-side auth check |
| Valheim "online not available" | PlayFab auth rejects Spacewar (480) tickets | NOT FIXABLE — server-side auth check |
| Bread & Fred error 7000 | EOS (Epic Online Services) multiplayer | FIXED — EOS proxy with DeviceId auth bypass |
| Defilade lobby error 15 | GodotSteam + Family Sharing + Godot 4.7 | Needs deeper GodotSteam integration |
| Teardown lobby stuck | Confirm button greyed out, no RunCallbacks ticks | SOLVED — proxy mode now hooks callback dispatch |
| Terraria hangs with Spacewar | ManualDispatch callbacks have wrong m_nGameID | Callback patching in proxy mode |
| .NET games fail with hook mode | mscoree.dll-only imports, winmm not loaded | Auto-detect .NET -> force proxy mode |
| Games crash with `start ""` | Windows `start` command sets wrong working dir | Launch from CLI: cd to game dir, ./Game.exe |
| Steam re-downloads patched files | Steam-managed game detects modified DLLs | Set "Only update when I launch it" in Steam |
| crashpad_handler.exe freezes restart | Sentry crash reporter persists between runs | Kill in pre-deploy cleanup |
| SteamOverlay x86 | Hardcoded "SteamOverlay64" strings in x86 build | Need to fix string references |

### EOS SDK Proxy (build_eos_proxy.py)

For games using Epic Online Services (Bodycam, Bread & Fred), the EOS SDK sends a Steam session ticket
to Epic's cloud servers, which verify with Valve and see AppID 480 (Spacewar) → rejected (error 7000).

**Solution**: Replace EOSSDK-Win64-Shipping.dll with our proxy:
- Original renamed to `EOSSDK-Win64-Shipping_o.dll`
- Proxy forwards all 672 EOS exports to original via MASM x64 jmp trampolines
- Intercepts `EOS_Auth_Login` and `EOS_Connect_Login` → returns fake success with DeviceId auth
- Stubs `EOS_AntiCheatClient_*` → returns success
- Forwards `EOS_Platform_Create/Tick` to real SDK for lobby/P2P to work
- Config: `[EOSAuthWrapper] DeviceIdAuth=1` in OnlineFix.ini

Build: `python build_eos_proxy.py --game-dir <path> --deploy`

### Third-Party Multiplayer Backends (Partial Support)

Games using these backends authenticate Steam tickets server-side. The server sees AppID 480 (Spacewar) and rejects it. No client-side fix possible:

| Backend | DLL to look for | Games affected |
|---------|----------------|----------------|
| PlayFab | PlayFab.dll | Raft, Valheim |
| EOS (Epic) | EOSSDK-Win64-Shipping.dll | Bread & Fred |
| Photon | Photon.dll | PEAK |
| GodotSteam | libgodotsteam.*.dll | Defilade (also has lobby permission issues) |

**Quick check**: `find <game_dir> -name "PlayFab*" -o -name "EOSSDK*" -o -name "Photon*"` — if any match, online multiplayer likely won't work.

### How to Fish Crash Investigation

**Timeline**:
1. Game was 6/6 stable with OnlineFix64.dll (199,168 bytes)
2. Added relay client code (ws2_32.lib link + relay functions + hooks)
3. Game started crashing (expected -- hooks on tiny functions)
4. Removed hooks but kept relay functions -> still crashing
5. Removed ALL relay code, back to 199,168 bytes -> STILL crashing 3/3
6. Something fundamentally changed that wasn't reverted

**Possible causes**:
- Game directory accumulated leftover files from testing (old DLLs, corrupted configs)
- The game's crash reporter (crashpad) cached crash info that blocks startup
- Steam updated the game files during testing
- The build output is NOT actually identical to the previously stable version (compiler non-determinism, different #include order, etc.)
- OnlineFix.ini has [Relay] section that didn't exist before — the DLL reads this file

**What to try next**:
1. **Clean deployment**: Delete ALL patch files from game directory, fresh install game, rebuild DLL from scratch, deploy clean
2. **Compare DLL exports**: Verify the new build has identical exports to the stable version
3. **Check OnlineFix.ini**: Remove the [Relay] section, keep only [Main]
4. **Build without ANY relay references**: Even the comment/stub might affect compilation
5. **Check for ghost ws2_32 dependency**: Run `dumpbin /imports OnlineFix64.dll` to verify ws2_32.dll is NOT listed

### Current Issues

1. **Third-party MP backends**: PlayFab (Raft, Valheim), GodotSteam (Defilade) — server-side auth rejects Spacewar tickets. EOS games (Bread & Fred, Bodycam) are NOW FIXABLE with the EOS SDK proxy (`build_eos_proxy.py`) that uses DeviceId auth instead of Steam tickets.

2. **Defilade lobby error 15 (AccessDenied)**: GodotSteam calls SteamInternal_SteamAPI_Init (which we now hook), but CreateLobby still fails. May be Family Sharing restriction, or GodotSteam resolves steam_api64.dll imports at load time bypassing our inline hooks.

4. **SteamOverlay x86**: Hardcoded "SteamOverlay64" strings in x86 build.

### Solved Issues (for reference)

1. **Steam Relay "Not Connected"**: SOLVED — relay client is a separate DLL (RelayClient64.dll) that connects to our relay server on port 1337.

2. **Unity DLL loading order**: SOLVED — `try_load_steam_api_fallback()` searches Unity Plugins paths.

3. **DllMain loader lock**: SOLVED — critical work done directly in DllMain, no threads.

4. **GodotSteam "Steam is not running"**: SOLVED — Added hook for SteamAPI_IsSteamRunning (always returns true).

5. **SteamInternal_SteamAPI_Init not hooked**: SOLVED — Added dedicated hook with parameter-preserving trampoline for GodotSteam/newer engines.

6. **Steam auto-detecting game instead of Spacewar**: PARTIALLY SOLVED — RestartAppIfNecessary now calls real function with fake AppID 480. Works for some games but not Defilade.

7. **Teardown lobby creation stuck**: SOLVED — Proxy mode was skipping ALL inline hooks including RunCallbacks/ManualDispatch. Fixed to hook callback dispatch even in proxy mode. Public matches now work.

8. **x86 build missing matchmaking vtable hooks**: SOLVED — x86 `#else` block was missing `__fastcall` wrappers for 7 vtable functions (InviteUserToLobby, GetLobbyDataCount, GetLobbyDataByIndex, RequestLobbyData, GetLobbyMemberLimit, SetLobbyType, SetLobbyJoinable) and 3 flat API functions (GetLobbyByIndex, GetLobbyMemberByIndex, GetLobbyOwner). Added all with proper `__fastcall` calling convention.

9. **Factorio server-side ticket verification**: NOT FIXABLE — Factorio verifies Steam user tickets server-side. Server sees AppID 480 (Spacewar) and rejects. Same category as PlayFab/EOS games.

---

## Tested Games Registry

| Game | AppID | Engine | Mode | Online Status | Notes |
|------|-------|--------|------|---------------|-------|
| Moon Sweepers | — | Unity IL2CPP | Hook | WORKING | Spacewar relay multiplayer confirmed |
| How to Fish | 4001890 | Unity Mono | Hook | WORKING | Spacewar relay, EXE-swap for DRM |
| Stardew Valley | 413150 | .NET 6 | Proxy | WORKING | ManualDispatch patching |
| Teardown | 1167630 | Custom | Proxy | WORKING | Proxy mode hooks callback dispatch |
| Gamble With Your Friends | 3892270 | — | — | WORKING | Online via Spacewar invites |
| Necesse | 1169040 | Java | — | WORKING | P2P LAN + Spacewar invites |
| Terraria | 105600 | .NET/Mono | Proxy | NOT YET TESTED | ManualDispatch patching, x86 |
| R.E.P.O | 3241660 | Unity | — | NOT YET TESTED | Co-op horror game |
| RV There Yet | 3949040 | — | — | NOT YET TESTED | — |
| Ravenswatch | 2071280 | — | — | NOT YET TESTED | Roguelike co-op |
| Factorio | 427520 | Custom | — | TICKET VERIFY | Server-side Steam ticket check rejects Spacewar |
| Raft | 648800 | Unity | — | INCOMPATIBLE | PlayFab auth (server-side) |
| Valheim | 892970 | Unity | — | INCOMPATIBLE | PlayFab auth (server-side) |
| Bread & Fred | 1607680 | 1273470 | Hook+EOS Proxy | WORKING | EOS proxy bypasses auth |
| Defilade | — | Godot 4.7 | — | INCOMPATIBLE | GodotSteam lobby error 15 |
| Bodycam | — | — | — | NOT COMPATIBLE | EAC + EOS anti-cheat |
| PEAK | — | — | — | NOT COMPATIBLE | GDK (Xbox backend) |
| Hearts of Iron 4 | 394360 | Clausewitz | — | NOT COMPATIBLE | Needs Paradox launcher |

---

## How to Add a New Game

1. Open `gui.py`, click Browse, select the game directory
2. Auto-detection fills in: architecture, injection method, DRM, AppID
3. If auto-detection fails:
   - Check PE imports manually (`python -c "import pefile; pe=pefile.PE('game.exe'); print([e.dll.decode() for e in pe.DIRECTORY_ENTRY_IMPORT])"`)
   - If `mscoree.dll` in imports -> .NET game -> proxy mode
   - If `steam_api64.dll` or `steam_api.dll` in imports -> has Steam API
   - If `.bind` section in PE -> Steamstub DRM -> needs StubDRM or EXE-swap
4. Build and deploy
5. Test: game should launch, Shift+Tab should work (Steam must be running)

### Debugging a New Game

Check these log files in the game directory:
- `onlinefix.log` -- Hook installation, watcher status, vtable patches
- `steamoverlay.log` -- Overlay loading
- `stubdrm.log` -- DRM bypass status

Key things to look for:
- "Watcher: steam_api64.dll found at XXX after YYYms" -- hooks are working
- "ISteamClient vtable at XXX" -- vtable patching successful
- "Local achievement/stats hooks installed" -- stats system active

If game crashes:
1. Check if it's a DRM issue (Application load error -> needs StubDRM/EXE-swap)
2. Check if it's a .NET game (should be in proxy mode)
3. Check if there's an architecture mismatch (x86 game getting x64 DLLs)
4. Check if Steam is interfering (try without Steam first)
5. Run `dumpbin /imports OnlineFix64.dll` to check for unexpected DLL dependencies
6. Check OnlineFix.ini for correct format (ASCII, no BOM, correct AppID)

---

## Continuing Development

### On Another Claude Account

Use the Quick Start section above — it has the full current state. Just copy-paste it into a new Claude Code session.

The key difference: a new Claude account won't have the memory files from this session. The Quick Start block plus docs/CONTINUATION_GUIDE.md contain everything needed.

### On Ollama (Local LLM)

For using with a local LLM via Ollama:

1. Install Ollama: https://ollama.ai
2. Pull a coding model: `ollama pull deepseek-coder-v2` or `ollama pull codellama:34b`
3. Clone the repo: `git clone https://github.com/zeyvu/OpenOnlinefix.git`
4. Feed the model context:

```
You are helping with a Steam game patching tool. Here is the project structure:

[paste contents of README.md]
[paste contents of docs/CONTINUATION_GUIDE.md]

The code is in Python. Each build_*.py file generates C source code and compiles it 
with MSVC (cl.exe). The GUI is Tkinter.

Key constraints:
- Must compile with MSVC (Visual Studio Build Tools)
- x86 uses __fastcall with dummy edx_unused for vtable hooks
- INI files must be ASCII (no UTF-8 BOM)
- .NET games need proxy mode (not hook mode)
- steam_appid.txt must contain 480 (Spacewar) for multiplayer
- ManualDispatch callback patching is critical for .NET games
- NEVER statically link ws2_32.lib in OnlineFix64.dll
- NEVER use inline hook (ihook) on InitRelayNetworkAccess or GetRelayNetworkStatus

What I need help with: [describe your task]
```

**Important for Ollama**: Local LLMs have smaller context windows. Feed one file at a time. Start with the specific `build_*.py` file you're modifying, plus the relevant section of this guide.

### Key Development Principles

1. **Always test with multiple games** -- a fix for one game can break another
2. **Hook mode vs Proxy mode** -- different games need different approaches, auto-detect handles this
3. **x86 and x64** -- every DLL must compile and work on both architectures
4. **DRM handling** -- prefer EXE-swap over runtime bypass (simpler, more reliable)
5. **Callback patching** -- any game using ManualDispatch needs m_nGameID patching in proxy mode
6. **INI encoding** -- always ASCII, never UTF-8 (Windows API can't parse BOM)
7. **Working directory** -- some games (Terraria) look for content relative to CWD, not EXE path
8. **Relay client is in a SEPARATE DLL** (`RelayClient64.dll` / `RelayClient.dll`) -- keeps relay crashes isolated from core Steam API hooks. Loaded via dlllist.txt (hook mode) or PE import patching (proxy mode).
9. **No winsock calls during DLL init** -- WSAStartup, connect, etc. must run from a timer callback or worker thread, never from DllMain or DLL_PROCESS_ATTACH
10. **Hook size matters** -- before hooking any function, verify it's >= 14 bytes (x64) or >= 6 bytes (x86)

---

## Build System

Each `build_*.py` generates C source -> compiles with MSVC `cl.exe`:

```
python build_onlinefix.py [--x86]      # Builds OnlineFix64.dll or OnlineFix.dll
python build_steamapi_proxy.py [--x86]  # Builds steamapi_proxy_x64.dll or _x86.dll
python build_winmm_proxy.py [--x86]     # Builds winmm_x64.dll or _x86.dll
python build_stubdrm.py [--x86] [--oep=0x1264] [--unpacked=path]
python build_overlay.py [--x86]         # Builds SteamOverlay64.dll or SteamOverlay.dll
python build_all.py [--x86]             # Builds everything
```

Output goes to `build/` directory. The GUI calls these scripts via `subprocess.run()`.

MSVC is found at: `C:\Program Files\Microsoft Visual Studio\<year>\Community\VC\Auxiliary\Build\vcvars64.bat`

The build scripts search common VS install paths automatically.

**Known build issue**: `subprocess.run(cmd, capture_output=True, text=True)` fails with `UnicodeDecodeError` on cp1252 when MSVC outputs Unicode characters. This hides compiler errors. The DLL still compiles but you can't see warnings. NOT FIXED.

---

## File Reference

### Deployed to Game Directory (Hook Mode)
```
winmm.dll           -- Our proxy (loads DLLs from dlllist.txt)
winmm_o.dll         -- Backup of system winmm.dll
OnlineFix64.dll     -- Steam API hooks + achievements
RelayClient64.dll   -- Relay server client (separate DLL)
SteamOverlay64.dll  -- Loads Steam's overlay renderer
StubDRM64.dll       -- DRM bypass (only if Steamstub detected)
dlllist.txt         -- DLLs to load (one per line)
steam_appid.txt     -- "480" (Spacewar)
OnlineFix.ini       -- Config (RealAppId, FakeAppId, interfaces, relay)
Game.exe.drm_backup -- Original DRM-protected EXE (if EXE-swapped)
```

### Deployed to Game Directory (Proxy Mode)
```
steam_api64.dll     -- Our proxy (replaces original)
steam_api64_o.dll   -- Original Valve DLL (backed up)
OnlineFix64.dll     -- Steam API hooks (loaded via proxy import)
RelayClient64.dll   -- Relay server client (loaded via proxy import)
SteamOverlay64.dll  -- Overlay loader
steam_appid.txt     -- "480"
OnlineFix.ini       -- Config
```

### Tools
```
tools/Steamless/Steamless.CLI.exe -- Unpacks Steamstub DRM-protected EXEs
```

---

## Relay Server Protocol Reference

### Message Format
```
[4 bytes] uint32 LE: payload length
[1 byte]  message type: 0x00 = control (JSON), 0x01 = game data (binary)
[N bytes] payload
```

### Control Messages (Client -> Server)
```json
{"type": "register", "steam_id": 76561198000000000, "app_id": 4001890, "name": "Player"}
{"type": "heartbeat"}
{"type": "relay_status"}
{"type": "lobby_create", "max_players": 8, "lobby_name": "My Game"}
{"type": "lobby_list"}
{"type": "lobby_join", "lobby_id": "abc12345"}
{"type": "lobby_leave"}
```

### Control Messages (Server -> Client)
```json
{"type": "registered", "status": "connected", "steam_id": 76561198000000000, "players_online": 3}
{"type": "heartbeat_ack", "time": 1734400000}
{"type": "relay_status", "status": "connected", "players_in_room": 2, "total_players": 5, "total_lobbies": 1}
{"type": "player_joined", "steam_id": 76561198000000001, "name": "Player2"}
{"type": "player_left", "steam_id": 76561198000000001, "name": "Player2"}
{"type": "lobby_created", "lobby_id": "abc12345", "lobby_name": "My Game"}
{"type": "lobby_list", "lobbies": [{"lobby_id": "abc12345", "name": "My Game", "host": 76561198000000000, "players": 2, "max_players": 8}]}
{"type": "lobby_joined", "lobby_id": "abc12345", "players": [{"steam_id": 76561198000000000, "name": "Host"}]}
{"type": "lobby_join_failed", "reason": "full"}
```

### Game Data Messages
```
Client -> Server: [8 bytes target_steam_id LE, 0=broadcast] [game data bytes]
Server -> Client: [8 bytes sender_steam_id LE] [game data bytes]
```

---

## GitHub Repository

**URL**: https://github.com/zeyvu/OpenOnlinefix

All code, documentation, and guides are pushed here. When making changes:
1. Make changes locally at `D:\ooo\decompiled\python_reconstruction`
2. `git add` specific files (never `git add .` to avoid secrets)
3. `git commit -m "description"`
4. `git push origin main`
