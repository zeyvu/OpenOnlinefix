# Universal Proxy — Custom Emulator Architecture

Our custom-built transparent proxy DLL. This is the main patch mode and the recommended approach for all games.

## Overview

The Universal Proxy is a compiled C DLL (`steam_api64.dll` / `steam_api.dll`) that:
- **Forwards ~1,500 exports** to the real Valve DLL (renamed to `steam_api64_valve.dll`)
- **Overrides ~38 functions** for AppID spoofing, auth, workshop, achievements
- **All other calls** go straight to real Steam — overlay, friends, invites, P2P networking

The game thinks it's talking to Steam, and mostly it is. We only intercept the minimum needed.

## Architecture

```
┌──────────────────────────────────────────────┐
│                   GAME                        │
│         (calls steam_api64.dll)               │
└──────────────┬───────────────────────────────┘
               │
┌──────────────▼───────────────────────────────┐
│          OUR PROXY DLL                        │
│      steam_api64.dll (199 KB)                 │
│                                               │
│  ┌─────────────────┐  ┌───────────────────┐  │
│  │ 38 Overrides    │  │ ~1,500 Forwarded  │  │
│  │ - Init/Shutdown │  │ via .def file     │  │
│  │ - GetAppID      │  │ direct to valve   │  │
│  │ - Auth tickets  │  │ zero overhead     │  │
│  │ - Workshop/UGC  │  │                   │  │
│  │ - Achievements  │  │                   │  │
│  │ - RunCallbacks  │  │                   │  │
│  └────────┬────────┘  └────────┬──────────┘  │
│           │                    │              │
└───────────┼────────────────────┼──────────────┘
            │                    │
┌───────────▼────────────────────▼──────────────┐
│        VALVE DLL (real Steam)                  │
│    steam_api64_valve.dll (original)            │
│    - Overlay, friends, chat                    │
│    - P2P networking                            │
│    - Everything else                           │
└───────────────────────────────────────────────┘
```

## Build Process

`build_custom_emu.py` generates the proxy:

1. **Collects exports** from a union of ~36 Valve DLLs (1,536 unique x64 exports, 1,314 x86)
2. **Generates C source** (`proxy_source.c`) with all override functions
3. **Generates .def file** (`steam_api64.def`) forwarding non-overridden exports to `steam_api64_valve`
4. **Compiles** with MSVC (`cl.exe`) with `/GL /LTCG` optimization
5. **Output**: `steam_api64.dll` (~199 KB x64, ~174 KB x86)

```powershell
python build_custom_emu.py --arch x64   # builds steam_api64.dll
python build_custom_emu.py --arch x86   # builds steam_api.dll
```

## Overridden Functions (38)

### Init/Shutdown
- `SteamAPI_Init` / `SteamAPI_InitSafe` / `SteamAPI_InitFlat` / `SteamInternal_SteamAPI_Init`
- `SteamAPI_Shutdown` (no-op — preserves state for Init→Shutdown→Init games)
- `SteamAPI_RestartAppIfNecessary` (always returns false)
- `SteamAPI_RunCallbacks` / `SteamAPI_ManualDispatch_RunFrame` (pumps relay)

### AppID Spoofing
- `SteamAPI_ISteamUtils_GetAppID` → returns RealAppId
- `SteamAPI_ISteamAppList_GetAppName` → returns "Spacewar" for FakeAppId

### Auth & Ownership
- `SteamAPI_ISteamApps_BIsSubscribedApp` → returns true for RealAppId
- `SteamAPI_ISteamApps_BIsDlcInstalled` → returns true (UnlockDLC mode)
- `SteamAPI_ISteamApps_GetDlcCount` / `BGetDLCDataByIndex`
- `SteamAPI_ISteamUser_BeginAuthSession` → forces OK result
- `SteamAPI_ISteamUser_GetAuthSessionTicket` → builds ticket with RealAppId

### Workshop/UGC
- `SteamAPI_ISteamUGC_CreateQueryAllUGCRequest` → rewrites AppId to RealAppId
- `SteamAPI_ISteamUGC_CreateQueryUGCDetailsRequest`
- `SteamAPI_ISteamUGC_SubscribeItem` / `UnsubscribeItem`

### Achievements
- `SteamAPI_ISteamUserStats_SetAchievement` → shows popup overlay + forwards to valve
- `SteamAPI_ISteamUserStats_GetAchievement` / `ClearAchievement` / `StoreStats`

### ManualDispatch
- `SteamAPI_ManualDispatch_Init` (skippable via DisableManualDispatch=1)
- `SteamAPI_ManualDispatch_GetNextCallback` → intercepts auth callbacks (143/207)
- `SteamAPI_ManualDispatch_FreeLastCallback`

### GameServer
- `SteamGameServer_Init` / `SteamGameServer_Shutdown` / `SteamGameServer_RunCallbacks`

## Config: OnlineFix.ini

```ini
[Main]
RealAppId=1966720          ; The actual game AppID
FakeAppId=480              ; Spacewar (for Steam overlay)
Language=english           ; Game language
AchievementPopups=1        ; Show achievement popup overlay

[Misc]
DisableManualDispatch=0    ; Set to 1 for FNA/x86 games that freeze on ManualDispatch
UnlockDLC=0                ; Set to 1 to report all DLC as installed
EnableWorkshop=0           ; Set to 1 for workshop/UGC support
EmulateTicket=0            ; Set to 1 for auth ticket emulation
Debug=0                    ; Set to 1 for verbose logging
```

## Deployment Layout

After patching, the game directory looks like:

```
GameName/
├── Game.exe
├── GameName_Data/Plugins/x86_64/     (Unity games)
│   ├── steam_api64.dll               ← OUR PROXY (199 KB)
│   ├── steam_api64_valve.dll         ← REAL VALVE DLL (renamed)
│   ├── OnlineFix.ini                 ← Config
│   ├── steam_appid.txt               ← Real AppID
│   ├── dlllist.txt                   ← Extra DLLs to load (optional)
│   ├── PlayFabBypass.dll             ← PlayFab auth bypass (if needed)
│   └── PhotonAuthBypass.dll          ← Photon auth bypass (if needed)
```

For non-Unity games, the proxy goes in the same directory as the original `steam_api64.dll`.

## Achievement Popup Overlay

When `AchievementPopups=1`, the proxy creates a custom overlay window:

- **Style**: Dark rounded rectangle with green accent bar (Steam-like)
- **Font**: Segoe UI, white text
- **Position**: Bottom-right corner of screen
- **Animation**: Fade in (500ms), hold (3s), fade out (500ms)
- **Window flags**: `WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE`
- Runs on a background thread, never steals focus from the game

## Extra DLL Loading (dlllist.txt)

The proxy reads `dlllist.txt` from its own directory and loads each listed DLL:

```
PlayFabBypass.dll
PhotonAuthBypass.dll
```

Used for games that need third-party auth bypass DLLs.

## FakeAppId / RealAppId Split

This is the core trick that makes multiplayer work:

| Context | AppID Used | Why |
|---------|-----------|-----|
| Steam overlay | 480 (Spacewar) | Shows "Playing Spacewar" so Steam doesn't block it |
| `ISteamApps::GetAppID` | RealAppId | Game needs its real AppID for content loading |
| `ISteamApps::BIsSubscribedApp` | Returns true | Ownership check passes |
| Auth tickets | RealAppId | P2P auth between patched players |
| Workshop queries | RealAppId | Loads correct workshop items |
| `SteamAppId` env var | RealAppId | Valve DLL inits with real AppID |
| `GameOverlayGameId` env var | 480 | Overlay uses Spacewar |

## Logging

The proxy writes `emu.log` in its directory:

```
[PROXY] [0.001] Config: FakeAppId=480 RealAppId=1966720 (from ...\OnlineFix.ini)
[PROXY] [0.002] Universal Proxy v1.0 (x64, build Dec 29 2026)
[PROXY] [0.003] Env: SteamAppId=1966720 (real), OverlayGameId=480 (Spacewar)
[PROXY] [0.005] Valve DLL: 00007FFB... Init=... RunCB=...
[PROXY] [0.007] DllMain complete -- all Steam calls forwarded to valve DLL
[PROXY] [0.008] SteamAPI_RestartAppIfNecessary(0) -> false
[PROXY] [0.090] Valve SteamInternal_SteamAPI_Init -> 0
[PROXY] [0.090] Steam initialized -- overlay, friends, invites all via valve DLL
```

Timestamps use `QueryPerformanceCounter` for sub-millisecond precision. Log flush is throttled to reduce disk I/O during gameplay.

## SteamStub DRM Handling

Some games (Raft, Palworld, Ravenswatch) use SteamStub DRM which encrypts the EXE. The proxy doesn't help here — the EXE needs to be unpacked first:

1. `Steamless.exe` unpacks `Game.exe` → `Game.exe.unpacked.exe`
2. Rename unpacked to `Game.exe` (or launch the unpacked version)
3. Then the proxy loads normally

The GUI handles this automatically via the Steamless integration.

## Thread Safety

- Init functions use `InterlockedCompareExchange` to prevent concurrent init
- Achievement popup uses a critical section for the shared name buffer
- Relay pump is throttled to 100ms intervals via `GetTickCount()`
- Log file access is single-threaded from the game's callback thread

## Compatibility

Works with:
- Unity (Mono, IL2CPP) — loads from `Plugins/x86_64/`
- Unreal Engine 4/5 — loads from game root or `Binaries/`
- Godot — loads from game root
- Source engine — loads from `bin/` (x86) or `bin/win64/` (x64)
- Java (steamworks4j) — loads from native library path
- Custom engines — anywhere `steam_api64.dll` is loaded from

Does NOT work with:
- Games that verify DLL signatures/hashes
- Games with server-side ticket validation (server checks AppID via Steam Web API)
- EAC/BattlEye protected games (anti-cheat blocks modified DLLs)
