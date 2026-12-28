# Custom Emulator Mode (Mode 3)

## Overview

Custom Emulator Mode is a full Steam API emulator built as a drop-in `steam_api64.dll` replacement. Unlike Hook Mode (which hooks the real Valve DLL) or Proxy Mode (which wraps it), Custom Emu Mode implements ALL ~1337 Steam API exports from scratch, handling auth tickets, callbacks, networking, and lobby systems internally.

The emulator connects to the real Steam client via IPC (steamclient64.dll) to register as **Spacewar (AppID 480)**, enabling multiplayer invites and the Steam overlay.

## Architecture

```
Game Process
├── steam_api64.dll          ← Our custom emulator (236KB, handles ALL API calls)
│   ├── Auth ticket generation (fake tickets for Spacewar 480)
│   ├── Callback system (queue + dispatch)
│   ├── Lobby system (create/join/search)
│   ├── ISteamNetworkingSockets (GNS P2P)
│   ├── ManualDispatch support (Factorio, Steamworks.NET)
│   ├── IPC connection via steamclient64.dll → registers as Spacewar
│   └── Loads Valve DLL bridge for Steam process registration
│
├── steam_api64_valve.dll    ← Clean Valve DLL (296KB, used for Steam API bridge)
├── SteamOverlay64.dll       ← Loads GameOverlayRenderer64.dll for overlay
├── RelayClient64.dll        ← Steam Networking relay support
├── OnlineFix.ini            ← Config: RealAppId, FakeAppId=480
├── steam_appid.txt          ← Contains "480"
│
├── winmm.dll                ← DLL hijack loader (loads from dlllist.txt)
├── OnlineFix64.dll          ← Overlay activation helper (hooks LoadLibrary/GetProcAddress)
└── dlllist.txt              ← Lists: SteamOverlay64.dll, OnlineFix64.dll, RelayClient64.dll
```

## How It Works

### 1. Game Startup (DLL Loading Order)

1. **winmm.dll** loads first (Windows DLL hijack, before game code runs)
   - Sets `SteamAppId=480`, `SteamGameId=480` environment variables
   - Loads DLLs listed in `dlllist.txt`: SteamOverlay64.dll, OnlineFix64.dll, RelayClient64.dll
   - OnlineFix64.dll hooks `LoadLibrary` and `GetProcAddress` globally for overlay activation

2. **steam_api64.dll** (our emulator) loads when the game imports it
   - `DllMain`: reads `OnlineFix.ini`, sets env vars, generates SteamID, initializes vtables
   - NO LoadLibrary calls in DllMain (would deadlock due to loader lock)

3. Game calls `SteamAPI_Init()` or `SteamAPI_InitSafe()` → triggers `lazy_init()`

### 2. Lazy Init (First API Call)

Order matters — Steam IPC must be active before overlay loads:

1. **Valve DLL bridge**: Load `steam_api64_valve.dll`, call its `SteamAPI_Init` (returns 1)
2. **Steam IPC**: Load `steamclient64.dll` from `C:\Program Files (x86)\Steam\`
   - `CreateInterface("SteamClient021")` → get ISteamClient
   - `Breakpad_SteamSetAppID(480)` → register app ID
   - `CreateSteamPipe()` → get pipe handle
   - `ConnectToGlobalUser()` → connect to logged-in user
   - `ISteamClient::RunFrame()` → pump IPC
   - **Result**: Steam now sees our process as "Playing Spacewar"
3. **Overlay**: Load `SteamOverlay64.dll` → triggers GOR (GameOverlayRenderer64.dll)
   - OnlineFix64.dll's hooks ensure GOR connects through the active IPC
   - Overlay is now fully functional (Shift+Tab works, shows Spacewar)
4. **Relay**: Load `RelayClient64.dll` for Steam Networking relay support
5. **CURL hooks**: Intercept auth server calls if needed

### 3. API Call Handling

All ~1337 Steam API exports are implemented:

- **Auth**: `GetAuthSessionTicket` generates fake tickets with AppID 480, real SteamID
- **Callbacks**: Internal queue system, supports both classic and ManualDispatch
- **User**: Returns configured SteamID, persona name from OnlineFix.ini
- **Friends**: Overlay-aware friend list (via real Steam IPC)
- **Matchmaking**: Lobby create/join/search with callback injection
- **Networking**: ISteamNetworkingSockets full vtable (GNS P2P support)
- **Utils**: Reports AppID 480, overlay enabled, game language

### 4. Steam Overlay

The overlay works through a hybrid approach:
- **API calls** → handled by our emulator (custom steam_api64.dll)
- **Overlay activation** → handled by OnlineFix64.dll + SteamOverlay64.dll

OnlineFix64.dll hooks LoadLibrary/GetProcAddress at the kernel level, intercepting how GameOverlayRenderer64.dll connects to Steam. This is necessary because Steam's overlay injection is a process-launch mechanism — Steam only injects overlay for processes it launches itself. The hooks bypass this restriction.

**Result**: Full Steam overlay with friends list, invite system, workshop, chat — showing "Spacewar" as the current game.

## Files Required Per Game

| File | Location | Purpose |
|------|----------|---------|
| `steam_api64.dll` | Game's DLL directory | Our custom emulator (replaces original) |
| `steam_api64_valve.dll` | Same directory | Clean Valve DLL for Steam API bridge |
| `steam_api64_o.dll` | Same directory | Backup of original game DLL |
| `OnlineFix.ini` | Game root | Config: RealAppId, FakeAppId=480 |
| `steam_appid.txt` | Game root + DLL dir | Contains "480" |
| `SteamOverlay64.dll` | Game root | Loads GameOverlayRenderer64.dll |
| `RelayClient64.dll` | Game root + DLL dir | Steam Networking relay |
| `winmm.dll` | Game root | DLL hijack loader |
| `OnlineFix64.dll` | Game root | Overlay activation (hooks) |
| `dlllist.txt` | Game root | Lists DLLs for winmm.dll to load |

## Build System

`build_custom_emu.py` generates the emulator:

1. Scans ALL Valve DLLs in `build/custom_emu_build/real_exports.txt` (1337 unique exports)
2. Generates smart stubs for each export (matching calling conventions)
3. Implements full vtables for ISteamUser, ISteamFriends, ISteamMatchmaking, ISteamUtils, ISteamNetworkingSockets, etc.
4. Compiles to `steam_api64.dll` using MSVC (`cl.exe`)

Build command:
```
python build_custom_emu.py
```

Output: `build/custom_emu_build/steam_api64.dll` (~236KB)

## Key Differences from Other Modes

| Feature | Hook Mode | Proxy Mode | Custom Emu Mode |
|---------|-----------|------------|-----------------|
| steam_api64.dll | Real Valve DLL | Our wrapper → Valve | Our full emulator |
| API handling | Hooks specific calls | Forwards to Valve | Handles everything |
| Auth tickets | Real Steam (spoofed) | Real Steam (spoofed) | Generated internally |
| Steam overlay | Via OnlineFix hooks | Via OnlineFix hooks | Via OnlineFix hooks + IPC |
| Requires Steam | Yes (running) | Yes (running) | Yes (for IPC + overlay) |
| steamclient64.dll | Loaded by OnlineFix | Loaded by OnlineFix | Loaded by emulator |
| Complexity | Low | Medium | High |
| Compatibility | High | Medium | Highest (all exports) |

## Confirmed Working

- **Cuphead** — Full overlay with Spacewar, multiplayer invite support
- More games to be tested (all 23 working hook/proxy games should work)

## Troubleshooting

- **No overlay**: Check that `winmm.dll`, `OnlineFix64.dll`, and `dlllist.txt` are in game root
- **Wrong AppID**: Verify `OnlineFix.ini` has `FakeAppId=480` and `steam_appid.txt` contains `480`
- **Valve DLL fails**: Ensure `steam_api64_valve.dll` is a CLEAN Valve DLL (not OnlineFix-modified)
- **IPC fails**: Steam must be running and logged in
- **Game crashes**: Check `emu.log` in the DLL directory for the last successful init step
