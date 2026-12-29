# Game Status Report

Updated: 2026-12-29 (Round 14)

## Summary

- **Online working**: 22 games (overlay + lobby confirmed)
- **Lobby works / MP not tested**: 8 games (overlay works, need 2-player test)
- **Not tested / old patches**: 3 games
- **Broken / needs fix**: 5 games (The Forest, Raft, Payday 2, Phasmophobia, Palworld)
- **Broken / old patches**: 5 games (Castle Crashers, Overcooked, Human Fall Flat, Moving Out 2, Noita)
- **Server-side blocked**: 2 games (Rust, PEAK)
- **Total tested**: 45 games
- **Build**: 38 overrides + ~1,500 forwarded exports (x64) / ~1,078 (x86)
- **PlayFab bypass**: LoginWithSteam → LoginWithCustomID JIT hook working (Valheim confirmed)

## Online Working (22)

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
| 21 | Deep Rock Galactic | 548430 | x64 | UE4 | Proxy | Shift+Tab overlay, invites via Spacewar confirmed |
| 22 | Portal 2 | 620 | x86 | Source | Proxy | x86 proxy deployed to bin/ — Source engine loads from there |

## Lobby Works / MP Not Tested with 2 Players (8)

Overlay and lobby creation work, but we haven't tested actual 2-player multiplayer yet.

| # | Game | Arch | Engine | Patch Mode | Notes |
|---|------|------|--------|------------|-------|
| 1 | PlateUp | x64 | Unity Mono | Hook | Photon auth bypass deployed |
| 2 | Bodycam | x64 | UE5 | Hook | EOS proxy, EAC bypass |
| 3 | Cuphead | x64 | Custom | Proxy | Old steam_api |
| 4 | Rivals of Aether | x64 | GameMaker | Proxy | Online versus |
| 5 | Gang Beasts | x64 | Unity | Proxy | Online brawler, ManualDispatch |
| 6 | Killing Floor 2 | x64 | UE3 | Hook | Online co-op |
| 7 | Ultimate Chicken Horse | x64 | Unity | Proxy | Online party, ManualDispatch |
| 8 | Hearts of Iron IV | x64 | Paradox Clausewitz | Hook | Grand strategy MP |

## Not Tested / Old Patches (3)

| # | Game | Arch | Notes |
|---|------|------|-------|
| 1 | Factorio | x64 | Old patch, never launched |
| 2 | Meccha Chameleon | x64 | Old patch, empty log |
| 3 | Terraria | x86 | XNA, ManualDispatch works but game freezes after 11s |

## Broken / Needs Fix (5)

| # | Game | Arch | Issue | Root Cause |
|---|------|------|-------|------------|
| 1 | The Forest | x64 | No overlay, can't host | Unity Mono, old SDK — no Shift+Tab overlay, no multiplayer |
| 2 | Raft | x64 | No overlay, no online | PlayFab server-side auth rejects Spacewar tickets, CancelAuthTicket loop |
| 3 | Payday 2 | x64 | Stuck at 144 MB | Steam init OK but Diesel engine stalls, never reaches menu |
| 4 | Phasmophobia | x64 | Crash after init | IL2CPP + Unity Cloud auth rejects Spacewar token, can't hook without Mono |
| 5 | Palworld | x64 | SP works, MP blocked | UE5 GDK — EOS server-side token validation blocks multiplayer |

## Broken / Old Patches (5)

Games that broke with old hook/proxy patches and haven't been retested with our emulator.

| # | Game | Arch | Issue |
|---|------|------|-------|
| 1 | Castle Crashers | x86 | SteamStub DRM exits before SteamAPI_Init is reached |
| 2 | Overcooked | x86 | Old CSteamworks P/Invoke path, hooks never trigger |
| 3 | Human Fall Flat | x86 | Crashes during ISteamMatchmaking vtable patching |
| 4 | Moving Out 2 | x64 | Game exits without ever calling SteamAPI_Init |
| 5 | Noita | x86 | Doesn't open with patch applied |

## Server-Side Blocked (2)

| # | Game | Arch | Issue |
|---|------|------|-------|
| 1 | Rust | x64 | Unity IL2CPP + EAC — Facepunch API rejects Spacewar tickets (401). Not possible |
| 2 | PEAK | x64 | GDK game — original OnlineFix is for MS Store version (GDK/Xbox auth), not Steam |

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
