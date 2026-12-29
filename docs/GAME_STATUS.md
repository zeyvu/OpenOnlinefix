# Game Status Report

Updated: 2026-12-29 (Round 13)

## Summary

- **Universal Proxy deployed**: 38 x64 locations + 7 x86 locations (45 total)
- **Online working**: 21 games (confirmed in Rounds 10-12)
- **Launches OK**: 12 games (8 new in Round 13 + 4 from before)
- **Broken**: 5 games (Portal 2, Raft, Payday 2, Phasmophobia, Terraria)
- **Build**: 34 overrides + ~1,500 forwarded exports (x64) / ~1,314 (x86)
- **PlayFab bypass**: LoginWithSteam → LoginWithCustomID JIT hook working (Valheim confirmed)

## Online Working (20)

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
| 18 | Core Keeper | 1621690 | x64 | Unity Mono | Proxy | PlayFabBypass.dll — LoginWithCustomID hook, relay DLL |
| 19 | Project Zomboid | 108600 | x64 | Java | Proxy | Relay DLL, Steam init works with latest proxy |
| 20 | Necesse | 1169040 | x64 | Java/LWJGL | Proxy | JAR-patched — proxy DLL replaces steam_api64.dll inside steamworks4j JAR |

## Launches OK / MP Needs Test (12)

| # | Game | AppID | Arch | Engine | Init | Notes |
|---|------|-------|------|--------|------|-------|
| 1 | Factorio | 427520 | x64 | Custom | OK | Server checks ticket AppID — MP blocked |
| 2 | Cuphead | 497950 | x64 | Unity | OK | Local co-op only |
| 3 | PlateUp | 1599600 | x64 | Unity | OK | PhotonAuthBypass deployed, needs test |
| 4 | DRG | 548430 | x64 | UE4 | OK | Complete tutorial to unlock MP |
| 5 | The Forest | 242760 | x64 | Unity | InitSafe->1 | Old SDK, no overlay, GameServer init works |
| 6 | Palworld | 1623730 | x64 | UE5 | Init->1 | Steamless required (SteamStub), 1 GB+ |
| 7 | Overcooked | 448510 | x86 | Unity | InitSafe->1 | x86 proxy, loads from root |
| 8 | Rivals of Aether 2 | 2217000 | x86 | GameMaker | InitSafe->1 | x86, Steamworks.gml, 581 MB |
| 9 | Gang Beasts | 467530 | x64 | Unity | Init->1 | ManualDispatch, 1.35 GB |
| 10 | Human Fall Flat | 477160 | x86 | Unity Mono | Init->0 | Valve init fails but game runs, 1.3 GB |
| 11 | Moving Out 2 | 1693980 | x64 | Unity | Init->1 | ManualDispatch, 662 MB |
| 12 | Noita | 881100 | x86 | Custom | Init->1 | Single player only, 256 MB |
| 13 | Ultimate Chicken Horse | 386940 | x64 | Unity | Init->1 | ManualDispatch, 680 MB |

## Broken (5)

| # | Game | AppID | Arch | Issue | Root Cause |
|---|------|-------|------|-------|------------|
| 1 | Terraria | 105600 | x86 | Frozen at 173KB | ManualDispatch_Init freeze, x86 FNA issue |
| 2 | Portal 2 | 620 | x64 | Proxy not loaded | Source engine uses steamclient directly, not steam_api64 |
| 3 | Raft | 648800 | x64 | Frozen at 21 MB | SteamStub unpacked but Unity freezes during init |
| 4 | Payday 2 | 218620 | x64 | Stuck at 144 MB | Steam init OK but Diesel engine stalls, never reaches menu |
| 5 | Phasmophobia | 739630 | x64 | Crash after init | IL2CPP, Photon auth — can't JIT hook without Mono |

## Round 13 — 12 New Games Tested

1. **Portal 2**: BROKEN — Source engine bypasses steam_api64.dll, uses steamclient directly
2. **Palworld**: LAUNCHES — Steamless unpacking required, UE5, Init->1, needs MP test
3. **Raft**: BROKEN — SteamStub unpacked but Unity freezes at 21 MB
4. **Overcooked**: LAUNCHES — x86, Init->1, online co-op needs test
5. **Rivals of Aether 2**: LAUNCHES — x86 GameMaker, Steamworks.gml works
6. **Gang Beasts**: LAUNCHES — x64 Unity, ManualDispatch, Init->1
7. **Human Fall Flat**: LAUNCHES — x86, valve Init->0 but game runs (1.3 GB)
8. **Moving Out 2**: LAUNCHES — x64 Unity, ManualDispatch, Init->1
9. **Noita**: LAUNCHES — x86, Init->1, single player confirmed
10. **Payday 2**: STUCK — Diesel engine stalls at 144 MB after successful Steam init
11. **Phasmophobia**: BROKEN — IL2CPP + Photon, crashes after init (can't hook without Mono)
12. **Ultimate Chicken Horse**: LAUNCHES — x64 Unity, ManualDispatch, Init->1

**Score: 8/12 launch, 4/12 broken**

## Round 12 Improvements

1. **Performance: Init timestamps**: Added `QueryPerformanceCounter` timing to all log entries — format `[PROXY] [0.003] ...`. DllMain completes in ~6ms, full Steam init in ~100ms.
2. **Performance: Log flush throttle**: Only flush first 20 log entries eagerly, then every 5 seconds. Reduces disk I/O during gameplay.
3. **Performance: Relay pump skip**: Skip `GetTickCount()` call entirely when no relay DLL loaded. Zero overhead in RunCallbacks for non-relay games.
4. **Thread safety**: Init functions use `InterlockedCompareExchange` to prevent concurrent init from multiple threads.
5. **Build optimization**: Added `/GL /LTCG /OPT:REF /OPT:ICF` linker flags for whole-program optimization.
6. **Version header**: Logs `Universal Proxy v1.0 (x64, build Dec 29 2026)` on startup.
7. **Better error logging**: Valve DLL not-found shows Windows error code and full path tried.
8. **Config fallback**: If `OnlineFix.ini` missing, auto-reads `steam_appid.txt` for RealAppId.
9. **Project Zomboid FIXED**: Game #19 online working. Latest proxy resolves previous Java crash.
10. **Batch proxy update**: All 37 deployed proxies updated to v1.0 with timestamps + thread safety.

## Round 11 Fixes Applied

1. **PlayFabBypass.dll**: JIT hook redirects LoginWithSteam → LoginWithCustomID using Mono embedding API. Finds assemblies via `mono_assembly_foreach` with exact name match. Uses `mono_object_new` + `mono_field_set_value` for proper object construction including Nullable<bool> handling.
2. **Bread & Fred proxy deployment**: Deployed to `Bread&Fred_Data/Plugins/x86_64/` (Unity loads from Plugins, not root). Game is x64, not x86.
3. **The Forest proxy deployment**: Deployed to `TheForest_Data/Plugins/` where Unity actually loads from. Disabled winmm.dll hook mode.
4. **PlateUp PhotonAuthBypass**: PlateUp uses Photon networking — deployed PhotonAuthBypass.dll via dlllist.txt.
5. **Core Keeper PlayFab bypass**: Fixed BOM in dlllist.txt that prevented PlayFabBypass.dll from loading. LoginWithCustomID hook confirmed working.
6. **Necesse native library approach**: Extracted steamworks4j + LWJGL natives to `native/` dir. Proxy deployed there. Launch via `launch_patched.bat` with `-Djava.library.path` and `-Dorg.lwjgl.librarypath`. Steam init confirmed working.
7. **DisableManualDispatch config option**: Added `[Misc] DisableManualDispatch=1` to skip valve's ManualDispatch_Init for FNA/x86 games that freeze.
8. **BOM stripping in dlllist.txt reader**: Proxy now strips UTF-8 BOM from first line of dlllist.txt.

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
