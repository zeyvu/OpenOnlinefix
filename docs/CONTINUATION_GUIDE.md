# OpenOnlineFix — Continuation Guide

**Last updated: 2026-12-17**  
This guide explains the full architecture, known issues, relay server system, and how to continue development on another Claude account or with a local LLM (Ollama).

---

## Quick Start for a New Claude Account

Copy-paste this into a new Claude Code session to pick up where we left off:

```
I have a Steam patch tool project at https://github.com/zeyvu/OpenOnlinefix
Clone it and read docs/CONTINUATION_GUIDE.md — it has everything.

The project is at D:\ooo\decompiled\python_reconstruction on this machine.

Key files:
- gui.py: Tkinter GUI with auto-detection of games
- build_onlinefix.py: Generates OnlineFix64.dll C source and compiles with MSVC
- build_steamapi_proxy.py: Steam API proxy DLL for .NET games
- build_stubdrm.py: Steamstub DRM bypass
- build_winmm_proxy.py: winmm.dll proxy loader
- build_overlay.py: Steam overlay loader
- relay_server.py: Custom relay server (replaces online-fix.me:1337)

CURRENT PRIORITY: Fix the relay client integration into OnlineFix64.dll.
The relay server works (relay_server.py). The client code needs to be added
to OnlineFix64.dll WITHOUT crashing games. See the "Relay Client Integration"
section in docs/CONTINUATION_GUIDE.md for the full crash history and what
approaches have been tried and failed.

Game status:
- Teardown: WORKS (hook mode, x64, EXE-swap DRM)
- Terraria: WORKS (proxy mode, x86, ManualDispatch patching, Spacewar 480)
- How to Fish: BROKEN — was stable, now crashes. See crash investigation below.
- Bread & Fred: Hook mode works but error 7000 (needs relay server)

Read the FULL docs/CONTINUATION_GUIDE.md before making any changes.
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

### Relay Client Integration -- CRITICAL UNSOLVED PROBLEM

The relay client code needs to be in OnlineFix64.dll to:
1. Connect to our relay server after the game is fully loaded
2. Report "Connected" status when the game queries relay status
3. Route game traffic through our relay

**WHAT HAS BEEN TRIED AND FAILED:**

#### Attempt 1: Static linking ws2_32.lib
- Added `#include <winsock2.h>`, `#pragma comment(lib, "ws2_32.lib")`
- **RESULT**: DLL now has ws2_32.dll as an import dependency. When Windows loads OnlineFix64.dll during DllMain, it also loads ws2_32.dll (loader lock). This conflicts with Unity's initialization. **Game crashes 100% of the time.**

#### Attempt 2: Hooking InitRelayNetworkAccess + GetRelayNetworkStatus
- Used ihook (14-byte x64 hook) on `SteamAPI_ISteamNetworkingUtils_InitRelayNetworkAccess` and `SteamAPI_ISteamNetworkingUtils_GetRelayNetworkStatus`
- **RESULT**: These Steam API functions are tiny stubs (< 14 bytes). The 14-byte hook overwrites adjacent code. **Game crashes 100% of the time.**

#### Attempt 3: Timer-based relay connection (10s delay)
- `CreateTimerQueueTimer` with 10-second delay to connect to relay after game loads
- **RESULT**: Timer fires during Unity initialization, before the game is stable. **Game crashes.**

#### Attempt 4: Timer with 30s delay + runtime-loaded winsock
- Used `LoadLibraryA("ws2_32.dll")` + `GetProcAddress` for all winsock functions (no static link)
- 30-second timer delay to avoid Unity init
- **RESULT**: Compile error — used `WSAAPI` macro which requires winsock2.h header. After fixing to `__stdcall`, DLL compiles but game still crashes. The relay code exists as dead code but something about its presence still causes issues.

#### Attempt 5: Remove ALL relay code, keep only function stubs
- Removed ws2_32.lib link, removed all relay functions, kept only a comment
- DLL is 199,168 bytes (same size as previously stable version)
- **RESULT**: Game STILL crashes 3/3. This was previously 6/6 stable. Something changed.

### RECOMMENDED APPROACH (NOT YET TRIED)

**Build relay as a SEPARATE DLL** (`OnlineFixRelay64.dll`) instead of baking it into OnlineFix64.dll:

1. Create `build_relay_client.py` that generates a standalone DLL
2. This DLL links ws2_32.lib (doesn't matter — it loads after game is running)
3. OnlineFix64.dll loads it via `LoadLibraryA("OnlineFixRelay64.dll")` from a timer (30s+ delay)
4. Communication between the two DLLs via shared memory or exported functions
5. Add `OnlineFixRelay64.dll` to `dlllist.txt` for hook mode (but it loads late, not at startup)

**Alternative: Named pipe approach**
- Separate process `relay_bridge.exe` handles the TCP connection
- OnlineFix64.dll communicates with it via named pipe (no winsock in the game process at all)
- The bridge process can crash without taking the game down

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
| Terraria hangs with Spacewar | ManualDispatch callbacks have wrong m_nGameID | Callback patching in proxy mode |
| How to Fish crashes consistently | Was 6/6 stable, now 3/3 crash even with identical DLL size. Possibly game state corruption from repeated patching, or ws2_32.lib ghost dependency | Need fresh rebuild from clean state, see investigation below |
| How to Fish "Application load error" | Steamstub DRM blocks direct launch | EXE-swap with Steamless-unpacked version |
| Bread & Fred error 7000 | No relay server for multiplayer matchmaking | Needs relay server + client integration |
| .NET games fail with hook mode | mscoree.dll-only imports, winmm not loaded | Auto-detect .NET -> force proxy mode |
| Steam re-downloads patched files | Steam-managed game detects modified DLLs | Set "Only update when I launch it" in Steam |
| crashpad_handler.exe freezes restart | Sentry crash reporter persists between runs | Kill in pre-deploy cleanup |
| Double browse bug in GUI | Game directory sometimes needs two selections | Known Tkinter focus issue |
| SteamOverlay x86 | Hardcoded "SteamOverlay64" strings in x86 build | Need to fix string references |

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

### Unsolved Problems

1. **Steam Relay "Not Connected"**: Needs relay client integration (see above). The relay server works but the client can't be integrated into OnlineFix64.dll without crashing the game.

2. **Spacewar + Steam + Unity**: Some Unity games crash intermittently when running as Spacewar (480) with Steam open. Race condition in UnityPlayer.dll init + Steam overlay injection.

3. **Unity DLL loading order**: Unity loads native plugins from `*_Data/Plugins/x86_64/` BEFORE winmm.dll proxy loads OnlineFix64.dll. **Fix implemented**: `try_load_steam_api_fallback()` searches Unity Plugins paths.

4. **DllMain loader lock**: Threads created during DLL_PROCESS_ATTACH are deadlocked. **Fix**: do critical work directly in DllMain.

5. **SteamOverlay x86**: Hardcoded "SteamOverlay64" strings in x86 build.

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

Provide this context to the new Claude session:

```
I have a Steam patch tool project at https://github.com/zeyvu/OpenOnlinefix
The project is at D:\ooo\decompiled\python_reconstruction on this machine.

Clone the repo and read:
1. docs/CONTINUATION_GUIDE.md for full technical details and crash history
2. docs/RELAY_SERVER.md for relay server design
3. docs/TECHNICAL_REFERENCE.md for decompilation reference

The tool patches Steam games for multiplayer by hooking Steam API functions.
It runs as Spacewar (AppID 480) so patched users can find each other.

Key files:
- gui.py: Main GUI application with auto-detection
- build_onlinefix.py: OnlineFix DLL builder (Steam API hooks, achievements, stats)
- build_steamapi_proxy.py: Steam API proxy for .NET games (ManualDispatch patching)
- build_stubdrm.py: Steamstub DRM bypass
- build_winmm_proxy.py: winmm.dll proxy loader
- relay_server.py: Custom relay server (replaces online-fix.me:1337) -- WORKING

Current game status:
- Terraria: WORKS (proxy mode, x86, ManualDispatch patching, Spacewar 480)
- Teardown: WORKS (hook mode, x64, EXE-swap DRM bypass, stable)
- How to Fish: BROKEN - crashes consistently, see CONTINUATION_GUIDE.md "How to Fish Crash Investigation"
- Bread & Fred: Hook mode works but error 7000 on multiplayer (needs relay)

PRIORITY TASKS (in order):
1. Fix How to Fish crash: Clean deploy, rebuild DLL without any relay references,
   check for ghost ws2_32.dll dependency with dumpbin
2. Build relay client as SEPARATE DLL (OnlineFixRelay64.dll) - do NOT put relay
   code inside OnlineFix64.dll (crashes). Use LoadLibraryA from a 30s timer.
3. Hook ISteamNetworkingSockets via vtable patching (NOT ihook - functions too small)
4. Fix SteamOverlay x86 hardcoded strings
5. Test all games after each change (Teardown, Terraria, How to Fish, Bread & Fred)

CRITICAL RULES:
- NEVER statically link ws2_32.lib in OnlineFix64.dll (causes loader lock crash)
- NEVER use ihook on InitRelayNetworkAccess or GetRelayNetworkStatus (< 14 bytes, corrupts adjacent code)
- NEVER create threads in DllMain (loader lock deadlock)
- Always use __fastcall with dummy edx for x86 vtable hooks
- INI files MUST be ASCII (no UTF-8 BOM)
- Always test with Teardown + Terraria + How to Fish after every change
- The user explicitly REJECTED the DisplayName feature

Please read the full CONTINUATION_GUIDE.md before making changes.
```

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
8. **Relay code isolation** -- keep relay client in a SEPARATE DLL, not in OnlineFix64.dll
9. **No static winsock** -- use LoadLibrary("ws2_32.dll") + GetProcAddress, never #pragma comment(lib, "ws2_32.lib")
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
SteamOverlay64.dll  -- Loads Steam's overlay renderer
StubDRM64.dll       -- DRM bypass (only if Steamstub detected)
text_section.bin    -- Raw .text bytes for StubDRM (only if Steamstub)
dlllist.txt         -- DLLs to load (one per line)
steam_appid.txt     -- "480" (Spacewar)
OnlineFix.ini       -- Config (RealAppId, FakeAppId, interfaces)
Game.exe.drm_backup -- Original DRM-protected EXE (if EXE-swapped)
```

### Deployed to Game Directory (Proxy Mode)
```
steam_api64.dll     -- Our proxy (replaces original)
steam_api64_o.dll   -- Original Valve DLL (backed up)
OnlineFix64.dll     -- Steam API hooks (loaded via proxy import)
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
