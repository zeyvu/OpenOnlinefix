# OpenOnlineFix — Project Brief

## What This Project Is

OpenOnlineFix is an **open-source reimplementation** of the Steam multiplayer compatibility layer, similar in purpose to projects like Goldberg Steam Emulator, SmartSteamEmu, and Steamworks.NET wrappers. It allows Steam games to use Steam's networking infrastructure (lobbies, relay, matchmaking) through the Spacewar (AppID 480) test application — the same public test app Valve provides for developers.

This is a **DLL proxy/hook toolchain** written in Python that generates C source code and compiles native Windows DLLs using MSVC. The DLLs intercept Steam API calls to redirect networking through Spacewar's public infrastructure, enabling multiplayer testing and compatibility research.

**Repository**: https://github.com/zeyvu/OpenOnlinefix  
**Local path**: `D:\ooo\decompiled\python_reconstruction`  
**License**: Open source  

---

## Project Architecture

### Build System

Python scripts generate C source code and compile with MSVC (`cl.exe`). Each script produces one DLL:

| Script | Output | Purpose |
|--------|--------|---------|
| `build_onlinefix.py` | OnlineFix64.dll / OnlineFix.dll | Core Steam API hooks (AppID spoofing, ownership bypass, local stats/achievements) |
| `build_relay_client.py` | RelayClient64.dll / RelayClient.dll | TCP relay client for custom multiplayer relay server |
| `build_steamapi_proxy.py` | steam_api64.dll proxy | Proxy DLL for .NET games (ManualDispatch callback patching) |
| `build_winmm_proxy.py` | winmm.dll proxy | DLL loader — reads `dlllist.txt`, loads other DLLs at startup |
| `build_overlay.py` | SteamOverlay64.dll | Loads Steam's GameOverlayRenderer for Shift+Tab |
| `build_stubdrm.py` | StubDRM64.dll | Steamstub DRM bypass (runtime .text section restore) |
| `relay_server.py` | (Python server) | Custom TCP relay server on port 1337 |

Build commands:
```
python build_onlinefix.py --arch x64    # or --arch x86
python build_relay_client.py --arch x64
python build_steamapi_proxy.py --arch x64 --steamapi "path/to/original/steam_api64.dll"
python build_winmm_proxy.py --arch x64
python build_overlay.py --arch x64
python build_all.py                     # builds everything
```

Output goes to `build/` directory. MSVC is auto-detected from Visual Studio install paths.

### Two Deployment Modes

**Hook Mode** (most games): `winmm.dll` proxy loads DLLs from `dlllist.txt`. OnlineFix64.dll hooks Steam API functions via inline patching (14-byte absolute jump on x64, 6-byte push+ret on x86).

```
Game.exe → winmm.dll (ours) → reads dlllist.txt → loads:
  SteamOverlay64.dll → Steam overlay
  OnlineFix64.dll    → Steam API hooks
  RelayClient64.dll  → Relay server connection
  StubDRM64.dll      → DRM bypass (if needed)
```

**Proxy Mode** (.NET games like Terraria, Stardew Valley): Replaces `steam_api64.dll` with our proxy. Original renamed to `steam_api64_o.dll`. Proxy forwards 1000+ exports via assembly jmp stubs, intercepts key functions. Other DLLs (OnlineFix, RelayClient) are loaded via PE import patching on the proxy.

```
Game.exe → steam_api64.dll (ours) → loads steam_api64_o.dll (original)
  → PE imports also load: OnlineFix64.dll, RelayClient64.dll
```

### Relay Server System

Steam's relay infrastructure doesn't work with Spacewar (AppID 480) — calling `InitRelayNetworkAccess()` with AppID 480 causes ACCESS_VIOLATION. Games that need relay show "Not Connected" and multiplayer fails.

**Solution**: Custom TCP relay server (`relay_server.py`) on port 1337 with a separate client DLL (`RelayClient64.dll`).

**Protocol**: TCP, 4-byte LE length + 1-byte type (0x00=JSON control, 0x01=binary game data) + payload.

**RelayClient DLL**: Loaded via `dlllist.txt` (hook mode) or PE import patching (proxy mode). Uses timer-delayed init (10s) to avoid DllMain restrictions. Worker thread handles WSAStartup, connect, register, heartbeat (25s), auto-reconnect (15s retry). Reads config from `OnlineFix.ini` [Relay] section.

```
python relay_server.py --host 0.0.0.0 --port 1337 --debug
```

---

## Current State (2026-12-17)

### What Works
- **OnlineFix64.dll** (199KB): All Steam API hooks working — AppID spoofing, ownership bypass, local achievements/stats storage, LoadLibrary interception, ISteamClient/ISteamApps vtable patching, steamclient64.dll CreateInterface hooking
- **RelayClient64.dll** (158KB): Separate DLL, TCP connects to relay server successfully, timer-delayed init, WSAStartup from worker thread (not DllMain)
- **Proxy mode**: Working for .NET games with ManualDispatch callback patching (m_nGameID fix for callbacks 1101/1102/1108)
- **relay_server.py**: Working async TCP server — registration, rooms, lobbies, heartbeat, binary data relay
- **Build system**: All scripts compile both x64 and x86 variants

### What Needs Fixing

#### 1. Teardown — Steamstub DRM issue
**Status**: Crashes with "Application load error V:0000065432" (hook mode) or 0xc000007b (proxy mode)  
**Root cause**: Game EXE has `.bind` section (Steamstub DRM). Our `StubDRM64.dll` doesn't bypass it correctly. The original online-fix.me StubDRM64.dll (101KB, in `other-ofme-games/teardown/`) works but only with the original proxy approach.  
**What to try**: 
- EXE-swap approach: Use Steamless to unpack the EXE, rename original to `.drm_backup`
- Or: Use the original online-fix.me StubDRM64.dll from the reference files  
**Game path**: `C:\Games\teardown\steamapps\common\Teardown`  
**AppID**: 1167630

#### 2. How to Fish — Crashes on launch
**Status**: Crashes within 20-35 seconds regardless of configuration  
**Root cause**: Unknown — crashes even with original online-fix.me DLLs. Likely corrupted game install.  
**What to try**: Fresh game reinstall, then deploy clean patch  
**Game path**: `D:\howtoofish\steamapps\common\How to Fish\How to Fish`  
**AppID**: 4001890  
**Notes**: Unity game, x64, has Steamstub (needs unpacked EXE)

#### 3. Bread & Fred — Error 7000 on multiplayer
**Status**: Game launches fine with hooks, but multiplayer gives error 7000  
**Root cause**: No relay connection — needs RelayClient64.dll + running relay server  
**What to try**: Deploy with RelayClient64.dll in dlllist.txt, run relay_server.py, test multiplayer  
**Game path**: `C:\Games\breadandfred\steamapps\common\Bread__Fred`  
**AppID**: 1436350  
**EXE name**: `Bread&Fred.exe`

#### 4. Stardew Valley & Terraria — Need testing with RelayClient
**Status**: Previously worked without relay, need to verify with new separate RelayClient DLL  
**Stardew**: `C:\Games\stardewvalley\steamapps\common\Stardew_Valley` (proxy mode, x64, AppID 413150)  
**Terraria**: `C:\Games\terraria\steamapps\common\Terraria` (proxy mode, x86, AppID 105600)

#### 5. PE Import Patching — May corrupt DLLs
**Status**: Manual PE import patching (adds DLL imports to proxy) may produce 0xc000007b errors  
**Root cause**: The manual `.ofpat` section PE patcher in `build_steamapi_proxy.py` might corrupt the binary when adding multiple imports  
**What to try**: Install LIEF (`pip install lief`) for proper PE manipulation, or verify the manual patcher with more testing

#### 6. ISteamNetworkingSockets hooks (Phase 3)
**Status**: Not implemented yet  
**Purpose**: Route actual game multiplayer traffic through our relay server  
**Key functions**: CreateListenSocketP2P, ConnectP2P, SendMessageToConnection, ReceiveMessagesOnConnection  
**IMPORTANT**: Must use vtable patching, NOT inline hooks (ihook). InitRelayNetworkAccess and GetRelayNetworkStatus are < 14 bytes — ihook overwrites adjacent code and crashes.

---

## Critical Technical Rules

1. **Never call WSAStartup, connect, or any Winsock function in DllMain** — causes loader lock deadlock. Use `CreateTimerQueueTimer` with delay, then spawn a worker thread.

2. **INI files must be ASCII encoding** — `GetPrivateProfileIntA` cannot parse UTF-8 BOM. Always write with `encoding="ascii"` in Python.

3. **x86 vtable hooks use `__fastcall` with dummy edx** — COM vtable methods on x86 use `__thiscall` (this in ECX). MSVC can't use `__thiscall` as a function pointer, so use `__fastcall` with `void* edx_unused`.

4. **Inline hook sizes**: x64 needs 14 bytes (`mov rax, addr; jmp rax`), x86 needs 6 bytes (`push addr; ret`). Always verify target function is large enough before hooking.

5. **Prefer EXE-swap over runtime DRM bypass** for Steamstub — simpler and more reliable than the runtime StubDRM approach.

6. **.NET games must use proxy mode** — they only import `mscoree.dll`, so `winmm.dll` hook mode doesn't work.

7. **steam_appid.txt must contain `480`** (Spacewar) — this is how patched users find each other on Steam's network.

8. **The relay client is in a SEPARATE DLL** (`RelayClient64.dll`) — not built into OnlineFix64.dll. This prevents relay crashes from affecting core Steam API hooks.

9. **Known build issue**: MSVC `subprocess.run` with `capture_output=True, text=True` throws `UnicodeDecodeError` on cp1252. The DLL still compiles — the error is in output capture, not compilation. Add `2>$null` when running from PowerShell.

10. **Reference files**: `other-ofme-games/` contains original online-fix.me patch files for 6 games. Use these as reference for INI format, DLL list, and deployment structure.

---

## Reference: OnlineFix.ini Format

```ini
[Main]
RealAppId=105600
FakeAppId=480
#Language=english
BuildId=0
InstallDir=
UnlockAllDLC=false

[Misc]
ExtraProtection=false
PhotonIntegration=false
EmulateTicket=false

[Interfaces]
Apps=true
User=true
Utils=true
Storage=true
UserStats=true
Friends=true

[Relay]
Server=127.0.0.1
Port=1337
Enabled=1
```

## Reference: dlllist.txt Format

```
SteamOverlay64.dll
OnlineFix64.dll
RelayClient64.dll
StubDRM64.dll
```

One DLL per line, loaded in order by winmm.dll proxy. x86 versions drop the "64" suffix.

## Reference: Game Architectures

| Game | Arch | Mode | DRM | EXE |
|------|------|------|-----|-----|
| Teardown | x64 | Hook or Proxy | Steamstub (.bind) | teardown.exe |
| How to Fish | x64 | Hook | Steamstub (.bind) | How to Fish.exe |
| Bread & Fred | x64 | Hook | None | Bread&Fred.exe |
| Factorio | x64 | Hook | None | factorio.exe (in bin/x64/) |
| Stardew Valley | x64 | Proxy | None | Stardew Valley.exe |
| Terraria | x86 | Proxy | None | Terraria.exe |

## Reference: Relay Protocol

**Message format**: `[4B length LE][1B type][payload]`  
- Type 0x00: JSON control message  
- Type 0x01: Binary game data  

**Client→Server**: register, heartbeat, relay_status, lobby_create/join/leave/list  
**Server→Client**: registered, heartbeat_ack, relay_status, player_joined/left, lobby_created/joined/list  
**Game data**: `[8B target_steam_id LE, 0=broadcast][data]` (client→server), `[8B sender_steam_id LE][data]` (server→client)

---

## File Map

```
build_onlinefix.py          # Generates OnlineFix C source + compiles
build_relay_client.py       # Generates RelayClient C source + compiles  
build_steamapi_proxy.py     # Steam API proxy for .NET games
build_winmm_proxy.py        # winmm.dll DLL loader
build_overlay.py            # Steam overlay loader
build_stubdrm.py            # Steamstub DRM bypass
build_all.py                # Builds everything
relay_server.py             # Custom TCP relay server (asyncio)
gui.py                      # Tkinter GUI with auto-detection
build/                      # Compiled DLLs output
other-ofme-games/           # Reference: original online-fix.me patches
  howtofish/                #   How to Fish reference files
  teardown/                 #   Teardown reference files  
  breadandfred/             #   Bread & Fred reference files
  factorio/                 #   Factorio reference files
  stardewvalley/            #   Stardew Valley reference files
  terraria/                 #   Terraria reference files
docs/
  CONTINUATION_GUIDE.md     # Full technical docs (detailed crash history, protocol spec)
  PROJECT_BRIEF.md          # This file
  RELAY_SERVER.md           # Relay server design doc
```
