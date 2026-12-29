# Game Status Report

Updated: 2026-12-29 (Round 11)

## Summary

- **Universal Proxy deployed**: 36 x64 locations + 7 x86 locations (43 total)
- **Online working**: 17 games (was 15 at Round 10 start)
- **Launches OK**: 6 games (MP blocked by external auth or needs tutorial)
- **Broken**: 2 games (file corruption, x86 freeze)
- **Build**: 34 overrides + ~1,500 forwarded exports (x64) / ~1,314 (x86)
- **PlayFab bypass**: LoginWithSteam → LoginWithCustomID JIT hook working (Valheim confirmed)

## Online Working (15)

| # | Game | AppID | Arch | Engine | Mode | Notes |
|---|------|-------|------|--------|------|-------|
| 1 | Lethal Company | 1966720 | x64 | Unity | Proxy | ManualDispatch, overlay works |
| 2 | Stardew Valley | 413150 | x64 | MonoGame | Proxy | Init returns -255 but works |
| 3 | Gamble With Friends | 2793440 | x64 | Unity | Proxy | Overlay + invites confirmed |
| 4 | Teardown | 1167630 | x64 | Custom | Proxy | Use teardown.exe.unpacked.exe |
| 5 | Stick Fight | 674940 | x64 | Unity | Proxy | |
| 6 | Dome Keeper | 1637320 | x64 | Godot | Proxy | |
| 7 | RV There Yet | 2817990 | x64 | UE5 | Proxy | |
| 8 | Satisfactory | 526870 | x64 | UE5 | Proxy | |
| 9 | Barotrauma | 602960 | x64 | Custom | Proxy | UGC queries working |
| 10 | REPO | 3241660 | x64 | Unity | Proxy | PhotonAuthBypass.dll via dlllist.txt |
| 11 | Risk of Rain 2 | 632360 | x64 | Unity | Proxy | Shutdown no-op fix |
| 12 | Ravenswatch | 2071280 | x64 | Custom | Proxy | Use Ravenswatch.exe.unpacked.exe (SteamStub) |
| 13 | Defilade | 2529180 | x64 | Godot | Proxy | Export union expanded to 1536 |
| 14 | Moon Sweepers | 5335510 | x64 | Unity | Proxy | valve_ever_inited fix |
| 15 | Golf With Friends | 431240 | x64 | Unity | Proxy | UGC AppID rewriting works |
| 16 | Bread & Fred | 1607680 | x64 | Unity+EOS | Proxy | Hosting confirmed, no overlay |
| 17 | Valheim | 892970 | x64 | Unity Mono | Proxy | PlayFabBypass.dll — LoginWithCustomID hook |

## Launches OK / MP Blocked (6)

| # | Game | AppID | Arch | Issue | Notes |
|---|------|-------|------|-------|-------|
| 1 | Core Keeper | 1621690 | x64 | PlayFab auth | PlayFabBypass deployed, needs test |
| 2 | Factorio | 427520 | x64 | Ticket verification | Server checks ticket AppID |
| 3 | Cuphead | 497950 | x64 | Local co-op only | No online MP to test |
| 4 | PlateUp | 1599600 | x64 | Photon auth | PhotonAuthBypass deployed, needs test |
| 5 | DRG | 548430 | x64 | Needs tutorial | Complete tutorial to unlock MP |
| 6 | The Forest | 242760 | x64 | No overlay | Steam init succeeds, needs MP test |

## Broken (2)

| # | Game | AppID | Arch | Issue | Root Cause |
|---|------|-------|------|-------|------------|
| 1 | Necesse | 1169040 | x64 | Crashes on launch | Game files corrupted (NUL bytes in Necesse.json, jvm.cfg). Needs re-download. |
| 2 | Terraria | 105600 | x86 | No window appears | Init succeeds but game freezes at 173KB after ManualDispatch_Init. x86 FNA issue. |

## Round 11 Fixes Applied

1. **PlayFabBypass.dll**: JIT hook redirects LoginWithSteam → LoginWithCustomID using Mono embedding API. Finds assemblies via `mono_assembly_foreach` with exact name match. Uses `mono_object_new` + `mono_field_set_value` for proper object construction including Nullable<bool> handling.
2. **Bread & Fred proxy deployment**: Deployed to `Bread&Fred_Data/Plugins/x86_64/` (Unity loads from Plugins, not root). Game is x64, not x86.
3. **The Forest proxy deployment**: Deployed to `TheForest_Data/Plugins/` where Unity actually loads from. Disabled winmm.dll hook mode.
4. **PlateUp PhotonAuthBypass**: PlateUp uses Photon networking — deployed PhotonAuthBypass.dll via dlllist.txt.

## Round 10 Fixes Applied

1. **SteamAPI_Shutdown → no-op**: Games that call Init→Shutdown→Init (RoR2, Moon Sweepers) would fail because valve DLL state was inconsistent. Shutdown now preserves all state.
2. **g_valve_ever_inited tracking**: Prevents double-initialization of valve DLL after Shutdown/re-Init cycles.
3. **Export union expanded**: Collected 1,536 x64 exports from 36 valve DLLs (up from 1,489). Fixed Defilade missing export crash.
4. **PhotonAuthBypass.dll deployment**: REPO loads PhotonAuthBypass.dll via dlllist.txt to skip Photon Steam auth.
5. **SteamStub bypass**: Ravenswatch uses unpacked exe to bypass .bind section DRM check.
6. **Config fixes**: Fixed steam_appid.txt for multiple games, cleaned up stale dlllist.txt files.
7. **Performance**: SteamOverlay DLL no longer loaded by default, relay pump throttled to 100ms, log fflush throttled.

## Auth Categories

### P2P Games (Local validation — FIXED)
BeginAuthSession override forces OK, ManualDispatch callback 143/207 intercepted.
- Barotrauma, Lethal Company, DRG, Golf With Friends, Stardew Valley, etc.

### PlayFab Games (LoginWithCustomID bypass — FIXED)
PlayFabBypass.dll hooks LoginWithSteam via Mono JIT, redirects to LoginWithCustomID with machine-unique CustomId.
- **Valheim**: WORKING — PlayFab login succeeds, entity ID assigned
- **Core Keeper**: PlayFabBypass deployed, needs test

### Server-Validated Games (UNFIXABLE client-side)
Server checks ticket AppID against Steam Web API — tickets stamped with 480 get rejected.
- **Factorio**: Server-side ticket verification
