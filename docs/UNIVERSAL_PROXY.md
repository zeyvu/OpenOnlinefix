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
│      steam_api64.dll (~165 KB)                │
│                                               │
│  ┌─────────────────┐  ┌───────────────────┐  │
│  │ ~38 Overrides   │  │ ~1,042 Forwarded  │  │
│  │ - Init/Shutdown │  │ via ASM thunks    │  │
│  │ - GetAppID      │  │ indirect JMP      │  │
│  │ - Auth tickets  │  │ through fn table  │  │
│  │ - Workshop/UGC  │  │ resolved at       │  │
│  │ - Achievements  │  │ runtime via       │  │
│  │ - GameServer    │  │ GetProcAddress    │  │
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

1. **Collects exports** from the Valve DLL's export table (1,042 x64, 1,076 x86)
2. **Generates C source** (`steam_api64.c`) with all override functions + thunk table
3. **Generates ASM thunks** (`steam_api64_thunks.asm`) — indirect JMPs through function pointer table
4. **Generates .def file** (`steam_api64.def`) listing all exports
5. **Compiles** with MSVC (`cl.exe` + `ml64.exe`) with `/GL /LTCG` optimization
6. **Output**: `steam_api64.dll` (~165 KB x64, ~155 KB x86)

The ASM thunk approach replaced .def forwarding to avoid the valve DLL loading before DllMain runs (which caused init failures on some games like Cuphead).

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

### Workshop/UGC (Vtable Hooking)
- `SteamInternal_FindOrCreateUserInterface` → intercepts STEAMUGC_INTERFACE_VERSION021, patches vtable
- Vtable[74] `GetNumSubscribedItems` → scans workshop/content/<AppID>/ for mod folders
- Vtable[75] `GetSubscribedItems` → returns list of mod IDs found on disk
- Vtable[76] `GetItemState` → returns installed state for mods
- Vtable[77] `GetItemInstallInfo` → returns mod path and size
- `SteamAPI_ISteamUGC_CreateQueryAllUGCRequest` → rewrites AppId to RealAppId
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
- `SteamInternal_GameServer_Init_V2` → auto-retries with RealAppId if Spacewar (480) fails

## Config: OnlineFix.ini

```ini
[Main]
RealAppId=1966720          ; The actual game AppID
FakeAppId=480              ; Spacewar (for Steam overlay)
Language=english           ; Game language
AchievementPopups=1        ; Show achievement popup overlay

[Main]
WorkshopSupport=1          ; Enable ISteamUGC vtable hooking for workshop mods

[Misc]
DisableManualDispatch=0    ; Set to 1 for FNA/x86 games that freeze on ManualDispatch
UnlockDLC=0                ; Set to 1 to report all DLC as installed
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

---

## Steam Library Integration

The proxy can make patched games appear in your real Steam library as if they were legitimately installed. This enables:
- **Workshop mod downloads** — subscribe and download mods directly from Steam
- **Online multiplayer** — play with friends via Spacewar (AppID 480)
- **Achievement tracking** — achievements sync through Steam

### How It Works

Steam tracks installed games via **appmanifest** files in `steamapps/`. Each game has an `appmanifest_<AppID>.acf` file. We create a fake manifest that tells Steam the game is installed, with the correct build ID from [Hubcap Manifest](https://hubcapmanifest.com/) lua files.

```
steamapps/
├── appmanifest_108600.acf      ← Fake manifest (Project Zomboid)
├── appmanifest_548430.acf      ← Fake manifest (Deep Rock Galactic)
├── common/
│   ├── Project Zomboid/        ← Junction → C:\Games\projectzomboid\...
│   ├── Deep Rock Galactic/     ← Junction → C:\Games\deeprockgalactic\...
│   └── ...
└── workshop/
    └── content/
        ├── 108600/             ← Workshop mods for PZ
        └── 548430/             ← Workshop mods for DRG
```

### Fake Appmanifest Format

```acf
"AppState"
{
    "appid"         "108600"
    "Universe"      "1"
    "name"          "Project Zomboid"
    "StateFlags"    "4"              ← 4 = fully installed
    "installdir"    "Project Zomboid"
    "LastUpdated"   "1735603200"
    "SizeOnDisk"    "0"
    "buildid"       "27379912"       ← Must match Steam's latest build ID
    "LastOwner"     "76561198585867570"
    "UpdateResult"  "0"              ← 0 = success (not 11 = update failed)
    "AutoUpdateBehavior"  "1"
}
```

**Key fields:**
- `StateFlags=4` — tells Steam the game is fully installed (not `516` which means update failed)
- `buildid` — must match Steam's current build ID or Steam may try to "update" (and fail). Get it from lua manifests
- `LastOwner` — your Steam64 ID
- `UpdateResult=0` — success; value `11` causes Steam to show "update required"
- `installdir` — the folder name under `steamapps/common/` where the game lives

### Directory Junctions

Since patched games live in `C:\Games\` but Steam expects them in `steamapps\common\`, we create **NTFS directory junctions** to bridge the gap:

```
C:\Program Files (x86)\Steam\steamapps\common\Deep Rock Galactic\
    ↑ junction → C:\Games\deeprockgalactic\steamapps\common\Deep_Rock_Galactic\
```

**Junction direction matters for some games.** Most games work either way, but games like Project Zomboid validate file paths against their registered install prefix. For PZ, the game files must physically live at the Steam path, with the cracked folder being a junction TO the Steam path:

```
# PZ requires this direction (game validates paths):
C:\Games\projectzomboid\... → junction TO → C:\Program Files (x86)\Steam\steamapps\common\Project Zomboid\
```

### Build ID from Lua Manifests

We use lua manifest files from Hubcap Manifest to get the correct `buildid`. These are zip files named `<AppID>.zip` containing a `.lua` file with:

```lua
-- 548430's Lua and Manifest Created by Hubcap Manifest
-- Deep Rock Galactic
-- Build: 27475788 (public branch)
```

The `parse_lua_manifest()` function in `build_custom_emu.py` extracts the build ID and game name.

### Automated Setup

```powershell
# Set up ALL games in C:\Games for Steam library integration
python build_custom_emu.py --setup-library

# Set up a single game
python build_custom_emu.py --setup-game "C:\Games\lethalcompany"

# Dry run — see what would change without doing it
python build_custom_emu.py --setup-library --dry-run
```

This automatically:
1. Parses lua manifest for build ID and game name
2. Creates `appmanifest_<AppID>.acf` in Steam's `steamapps/`
3. Creates junction from `steamapps/common/<GameName>/` to the cracked game folder
4. Backs up original `steam_api64.dll` → `steam_api64_valve.dll`
5. Deploys proxy DLL + `OnlineFix.ini`
6. Creates `workshop/content/<AppID>/` directory

After running, restart Steam and all games appear in your library.

---

## Workshop Support (ISteamUGC Vtable Hooking)

Workshop mod support works by intercepting the game's calls to `ISteamUGC` (Steam's User-Generated Content interface). This is more complex than simple function hooking because many games use **vtable calls** instead of flat API exports.

### The Problem

Games like Project Zomboid don't call `SteamAPI_ISteamUGC_GetSubscribedItems()` directly. Instead they:

```
Game (Java/JNI) → ZNetJNI64.dll → SteamInternal_FindOrCreateUserInterface("STEAMUGC_INTERFACE_VERSION021")
                                    → returns ISteamUGC vtable pointer
                                    → game calls vtable[74] for GetNumSubscribedItems
                                    → game calls vtable[75] for GetSubscribedItems
```

Since the game bypasses our exported functions and calls through the vtable, we need to **patch the vtable itself**.

### The Solution: Vtable Patching

When `WorkshopSupport=1` in OnlineFix.ini, our proxy:

1. **Intercepts `SteamInternal_FindOrCreateUserInterface`** — when the game requests `STEAMUGC_INTERFACE_VERSION021`, we let the real Valve DLL create the interface, then patch 4 entries in its vtable:

```c
// vtable indices for ISteamUGC (version 021)
#define IDX_GetNumSubscribedItems    74
#define IDX_GetSubscribedItems       75
#define IDX_GetItemState             76
#define IDX_GetItemInstallInfo        77
```

2. **Scans workshop folder** — `find_workshop_base()` builds the path `steamapps/workshop/content/<RealAppId>/` by parsing the exe's directory (not using `GetFullPathNameA` which follows junctions):

```c
// Build steamapps path from exe dir (exe is in steamapps/common/GameName/)
// Find "\common\" in the path, truncate there to get steamapps root
char* common_sep = strstr(steamapps_dir, "\\common\\");
if (common_sep) {
    *common_sep = 0;  // steamapps_dir is now "C:\...\steamapps"
    snprintf(workshop_path, 600, "%s\\workshop\\content\\%u", steamapps_dir, g_real_app_id);
}
```

3. **Reports mods to the game** — our hooked functions return the list of mod folder IDs found in the workshop directory, their install state, and paths.

### Workshop Flow

```
1. Game appears in Steam library (via fake manifest)
2. User opens Steam overlay (Shift+Tab) → goes to Workshop
3. User subscribes to mods → Steam downloads them to steamapps/workshop/content/<AppID>/
4. Game calls ISteamUGC vtable → our hooks return the mod list
5. Game loads mods from workshop/content/<AppID>/<ModID>/
```

### Config

```ini
[Main]
WorkshopSupport=1    ; Enable ISteamUGC vtable hooking
RealAppId=108600     ; Used to find workshop/content/<AppID>/
```

### Limitations

- Mods must be subscribed via Steam overlay or Steam client (not in-game)
- Some games may need specific junction setups for path validation
- Workshop upload is not supported (download only)

---

## Online Multiplayer via Spacewar

All patched games appear as "Playing Spacewar" (AppID 480) on Steam. This is intentional — it lets multiple patched players connect without Steam blocking them.

### How Connections Work

```
Player A (patched) ──── Spacewar (480) ──── Steam P2P ──── Spacewar (480) ──── Player B (patched)
```

Both players must:
1. Have our proxy DLL installed
2. Have Steam running
3. Be friends on Steam (for invites) or use direct IP

### Game Server Init (Co-op Hosting)

Some games start an internal Steam game server for co-op hosting (e.g., Project Zomboid's "Host" button). The server calls `SteamInternal_GameServer_Init_V2` which may fail with Spacewar (AppID 480) because Spacewar doesn't have a registered game server.

Our proxy handles this with **automatic AppID retry**:

```c
int ret = fn(unIP, usGamePort, usQueryPort, eServerMode, pchVersionString);
if (ret != 0 && g_real_app_id != 0) {
    // Spacewar failed — temporarily switch to RealAppId for server init
    SetEnvironmentVariableA("SteamAppId", real_id);
    ret = fn(unIP, usGamePort, usQueryPort, eServerMode, pchVersionString);
    // Restore Spacewar for client
    SetEnvironmentVariableA("SteamAppId", "480");
}
```

### Sharing the Patch With Friends

To play with a friend who has a legit copy, give them these files:
- `steam_api64.dll` (our proxy)
- `OnlineFix.ini` (config with the game's RealAppId)

They need to:
1. Go to their game install folder
2. Rename `steam_api64.dll` → `steam_api64_valve.dll`
3. Copy in our `steam_api64.dll` + `OnlineFix.ini`
4. (Game-specific) Rename networking DLLs if needed (e.g., PZ's `ZNetNoSteam64.dll` → `.bak`)

Both players then show as Spacewar and can connect via Steam invites or direct IP.

### Connection Methods

| Method | How |
|--------|-----|
| Steam invite | Shift+Tab → Friends → Invite to Game |
| Direct IP | Add server in game's server browser with IP:port |
| ZeroTier/Hamachi | Use virtual LAN IP as direct connection |

### Game-Specific Notes

| Game | Note |
|------|------|
| Project Zomboid | Rename `ZNetNoSteam64.dll` → `.bak` to force Steam networking. Host via Co-op menu. |
| Lethal Company | Works out of box — host creates lobby, friends join via invite |
| Stardew Valley | Host opens farm, friend joins via Steam invite |
