# Universal Transparent Proxy Architecture

## Overview

`build_custom_emu.py` generates a **thin transparent proxy DLL** that replaces `steam_api64.dll` (or `steam_api.dll` for x86). Instead of reimplementing Steam interfaces, it forwards ~1,460 exports to the game's original valve DLL via a `.def` file, overriding only 33 exports for AppID management, auth, subscription checks, and workshop queries.

**DLL sizes**: x64 ~188KB, x86 ~168KB

## How It Works

```
Game EXE → Our Proxy (steam_api64.dll) → Valve DLL (steam_api64_valve.dll) → Steam Client
                   ↓                              ↓
           33 overridden exports          ~1,460 forwarded exports
           (AppID, auth, UGC, etc.)       (overlay, friends, networking, etc.)
```

The proxy acts as a man-in-the-middle: the game loads our DLL thinking it's the Steam API. Our DLL handles init (setting AppID=480 for Spacewar), subscription checks (always true), and workshop queries (fixing AppIDs). Everything else goes straight to the real valve DLL.

## Export Forwarding (.def file)

The `.def` file contains forwarding directives like:
```
SteamAPI_ISteamFriends_GetPersonaName=steam_api64_valve.SteamAPI_ISteamFriends_GetPersonaName
```

Windows resolves these at load time — the valve DLL is loaded automatically by the Windows loader, no `LoadLibrary` needed. This means zero overhead for forwarded calls.

## Overridden Exports (33 total)

### Init (4)
- `SteamAPI_Init` / `InitSafe` / `InitFlat` / `SteamInternal_SteamAPI_Init`
- Sets SteamAppId=480 (Spacewar) for valve init, then restores to RealAppId
- Fallback chain: Init → InitSafe → InternalInit (for games with partial SDK)

### Control (2)
- `SteamAPI_RestartAppIfNecessary` → always false (don't restart via Steam)
- `SteamAPI_Shutdown` → no-op (keep connection alive for overlay)

### Callbacks (3)
- `SteamAPI_RunCallbacks` — forwards to valve + pumps relay DLL
- `SteamAPI_ManualDispatch_RunFrame` — same
- `SteamAPI_ManualDispatch_Init` — forwards to valve

### Callback Interception (1)
- `SteamAPI_ManualDispatch_GetNextCallback` — intercepts auth validation callbacks (143, 207) and forces response to OK for P2P games

### Subscriptions (4)
- `BIsSubscribed` / `BIsSubscribedApp` / `BIsDlcInstalled` → always true
- `BIsSubscribedFromFreeWeekend` → always false

### AppID (1)
- `GetAppID` → returns 480 (FakeAppId)

### Auth (4)
- `BeginAuthSession` → forces OK (P2P local validation)
- `EndAuthSession` → no-op
- `CancelAuthTicket` → forwards to valve
- `UserHasLicenseForApp` → forces Licensed

### GameServer Stubs (6)
- Init, Init_V2, InitSafe, Shutdown, RunCallbacks → stubs
- `g_pSteamClientGameServer` → NULL data export

### Workshop UGC (9)
- `CreateQueryAllUGCRequestPage/Cursor/Request` — replace AppID 480 → RealAppId
- `CreateQueryUserUGCRequest` — same
- `CreateItem` / `StartItemUpdate` — fix AppID
- `AddItemToFavorites` / `RemoveItemFromFavorites` — fix AppID
- `BInitWorkshopForGameServer` — fix AppID

## AppID Lifecycle

```
DllMain:
  SteamAppId = RealAppId (games read this early and reject 480)
  SteamOverlayGameId = 480 (overlay shows Spacewar)
  steam_appid.txt = RealAppId

prepare_env (before valve init):
  SteamAppId = 480 (Steam rejects init for unowned AppIDs)

post_init (after valve init):
  SteamAppId = RealAppId (restore for game logic)
```

## BOM Handling

Some OnlineFix.ini files have UTF-8 BOM (`\xEF\xBB\xBF`). `GetPrivateProfileIntA` doesn't handle BOM, treating `[Main]` as `\xEF\xBB\xBF[Main]`. The proxy strips BOM to a temp file for parsing.

## Universal Export Union

The proxy is built from the union of ALL game valve DLL exports:
- x64: 1,489 unique exports from 26 games → 1,457 forwarded + 33 our overrides
- x86: 1,348 unique exports from 6 games → 1,314 forwarded + 33 our overrides

This means one DLL works for all games. Each game still needs its own valve DLL backup (`steam_api64_valve.dll`) because different SDK versions have different internal implementations.

## Build Process

```bash
python build_custom_emu.py --arch x64   # Build x64 proxy
python build_custom_emu.py --arch x86   # Build x86 proxy
python build_custom_emu.py --all        # Build both + encrypted ticket DLLs
```

Requires MSVC (Visual Studio). The build:
1. `generate_emu_c()` → produces C source with all overrides
2. `generate_def_with_forwarding()` → produces .def with forwarding directives
3. `cl.exe` compiles the C + .def → DLL

## Auth Ticket Limitation

Auth tickets are stamped with AppID 480 (Spacewar) because Steam requires init with an owned AppID. This means:
- **P2P games**: Work — `BeginAuthSession` override forces local validation to OK
- **Server-validated games** (Valheim/PlayFab, REPO/Photon): Server rejects ticket AppID mismatch — cannot be fixed client-side without game ownership
