# Worker Task: Custom Emu Round 2 — Fix Broken Games, Verify Multiplayer, Polish

## Context

Project: `D:\ooo\decompiled\python_reconstruction`
Main file: `build_custom_emu.py` (~7000+ lines Python generating C code → compiles to steam_api64.dll)
Build: `cd D:\ooo\decompiled\python_reconstruction && python build_custom_emu.py`
VCVARSALL: `C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvarsall.bat`
Steam account: "rut6611" / SteamID 76561198585867570, username "asistant"
Current build: ~305KB DLL, 1337 exports (from Round 1)

## What This Emulator Is

A full custom `steam_api64.dll` replacement that mimics OnlineFix's Steam patch system:
- Connects to real Steam client via IPC (steamclient64.dll → CreateInterface("SteamClient021"))
- Registers as Spacewar (FakeAppId=480) for overlay/MP invites
- Uses RealAppId for auth tickets and game validation
- Gets real Steam username from Steam client (NOT hardcoded)
- 1337 exports matching real steam_api64.dll via stristr matching
- Callback system (regular + ManualDispatch), lobby system, auth ticket generation
- WinHTTP hooks for auth bypass (6 functions, unhook-call-rehook method)
- Curl hooks for auth bypass
- Mono patching for PlayFab (LoginWithSteam→LoginWithCustomID) and Photon (set_AuthType→None)
- Relay system (all 10 exports wired)
- Reads OnlineFix.ini for config (RealAppId, FakeAppId, etc.)

## CRITICAL RULES

- **Shift+Tab MUST show Spacewar overlay, no other game name**
- **Get Steam username in real time from Steam client, NOT hardcoded "Player"**
- **Don't add games to Steam library**
- **Close games after testing each one**
- **Unity games have steam_api64.dll in `GameName_Data/Plugins/x86_64/` not root**
- **NEVER re-patch working games without testing first** (R31 broke 6 games by forcing hook mode)
- **PROHIBITED: Never test Minecraft Dungeons, Minecraft Dungeons II, or sm64coopdx**
- **Also NEVER test games from D:\SteamLibrary — those are real Steam library games**
- **Only test games in C:\Games — those are the cracked/patched games**
- **Always close games after testing** — don't leave them running

## Round 1 Results Summary

### Working (21 games): RoR2, Gamble, Stardew Valley, Dome Keeper, Golf, Gang Beasts, UCH, Bread & Fred, Core Keeper, Payday 2, Moving Out 2, Phasmophobia, PlateUp, Moon Sweepers, DRG, Satisfactory, RV There Yet, REPO (bypass installed), Valheim (Mono detected), Factorio, Project Zomboid

### Broken/Incomplete:
- **Teardown**: DllMain OK but lazy_init not triggered in 12s (game delays API calls)
- **Defilade**: DllMain OK but lazy_init not triggered
- **Noita (x86)**: STATUS_DLL_INIT_FAILED — x86 custom emu crashes
- **Cuphead**: Stack overflow (0xC00000FD) in KERNELBASE.dll
- **Castle Crashers (x86)**: Crash during init
- **Human Fall Flat (x86)**: External crash after init
- **Stick Fight**: External crash after init

### Not Deployed / No Log:
- Barotrauma, Bodycam, Hearts of Iron 4, Lethal Company, Necesse, Overcooked, Rivals of Aether 2, Terraria — no OnlineFix.ini or other issues
- Portal 2, The Forest, Ravenswatch, Meccha Chameleon — no log produced

### Wrong AppIDs in Logs:
- Golf With Friends, UCH, Payday 2, Factorio, Moving Out 2 all show AppID=480 instead of their real AppID. The OnlineFix.ini RealAppId might be wrong or missing.

## OnlineFix.ini Format
```ini
[Main]
RealAppId=GAME_REAL_APPID
FakeAppId=480
Language=english

[Relay]
Server=127.0.0.1
Port=1337
Enabled=1
```

## Existing valve DLL
The 296KB valve DLL from RoR2 (`C:\Games\riskofrain2\steamapps\common\Risk_of_Rain_2\steam_api64_valve.dll`) works well for connecting to Steam client. Copy it as `steam_api64_valve.dll` next to our custom DLL for games that need it.

---

## Task 1: Fix Games That Crash or Don't Init

**Priority**: HIGH

### 1a. Teardown — lazy_init not triggered

The custom emu's `lazy_init` is called from `CreateInterface` (the first Steamworks call a game makes). Teardown might be calling a different entry point first, or delaying its first call.

**Investigate**:
1. Check `C:\Games\teardown\steamapps\common\Teardown\emu.log` — what DllMain logs say
2. Check what Steamworks functions Teardown calls first (might not be CreateInterface)
3. Consider adding lazy_init triggers to other common entry points:
   - `SteamAPI_Init` / `SteamAPI_InitSafe`
   - `SteamAPI_RestartAppIfNecessary`
   - `SteamAPI_GetHSteamPipe` / `SteamAPI_GetHSteamUser`
   - `SteamInternal_CreateInterface`
4. Teardown previously worked with the custom emu (it was in the original "working" list), so something changed. Compare current config with what worked before.

### 1b. Defilade — same lazy_init issue
Same investigation as Teardown. Defilade is a Godot game using GodotSteam.

### 1c. x86 Games — Noita, Castle Crashers, Human Fall Flat

The custom emu has an x86 build but it may have issues. These games all crash.

**Investigate**:
1. Check if the x86 build (278KB) is correctly generated — look at build_custom_emu.py for x86 handling
2. Check emu.log in each game's directory for what loaded before the crash
3. Castle Crashers uses dinput8.dll as proxy (not winmm) — the custom emu IS the steam_api.dll replacement though, so dinput8 proxy shouldn't matter
4. For x86 games, the DLL name is `steam_api.dll` (not steam_api64.dll)
5. Noita: STATUS_DLL_INIT_FAILED happens during DLL loading — could be missing x86 exports or import resolution failure

### 1d. Cuphead — Stack overflow
Stack overflow during init suggests infinite recursion. Check if our hooked functions call back into themselves.

### 1e. Stick Fight — External crash
Check emu.log. May need a different approach for this game.

### Fix approach
For each broken game:
1. Read emu.log (same dir as steam_api64.dll or steam_api.dll)
2. If no log → the DLL isn't even loading (check PE imports, architecture mismatch)
3. If log shows init but crash → find the crashing function and fix
4. Build, deploy, test, verify fix
5. If a game can't work with custom emu, document why and leave it on hook/proxy mode

---

## Task 2: Fix Wrong AppIDs and Missing OnlineFix.ini

**Priority**: HIGH

Several games show AppID=480 (Spacewar) in their logs, which means OnlineFix.ini is missing or has wrong RealAppId. Without the correct RealAppId:
- Auth tickets use wrong AppID → server-side validation fails
- DLC checks break
- Some games won't launch or won't reach main menu

### Games to fix:
| Game | Folder | Correct AppID |
|------|--------|---------------|
| Golf With Your Friends | golfwithyourfriends | 431240 |
| Ultimate Chicken Horse | ultimatechickenhorse | 386940 |
| Payday 2 | payday2 | 218620 |
| Factorio | factorio | 427520 |
| Moving Out 2 | movingout2 | 1693420 |

### Games that need OnlineFix.ini created:
| Game | Folder | AppID | Notes |
|------|--------|-------|-------|
| Barotrauma | barotrauma | 602960 | .NET 8/coreclr game |
| Overcooked | overcooked | 448510 | x86 Unity |
| Rivals of Aether 2 | rivalsofaether2 | 2217000 | Check if it has steam_api64.dll |
| Lethal Company | lethalcompany | 1966720 | Nested steamapps path issue |

For each game:
1. Find where steam_api64.dll (or steam_api.dll for x86) is located
2. Create or fix OnlineFix.ini in the same directory with correct RealAppId and FakeAppId=480
3. Deploy our custom steam_api64.dll if not already there
4. Copy steam_api64_valve.dll from RoR2 if needed
5. Verify: launch game, check emu.log shows correct RealAppId

### Games to investigate:
- **Portal 2** (portal2) — AppID 620. Check if it has steam_api64.dll and can be patched
- **The Forest** (theforest) — AppID 242760. Was working before, check what happened
- **Ravenswatch** (ravenswatch) — AppID 2071280. Check config
- **Meccha Chameleon** (mecchachameleon) — AppID 4704690. EOS-only game, may not work
- **Necesse** (necesse) — AppID 1169040. Java game, may not load native DLLs
- **Terraria** (terraria) — AppID 105600. x86 .NET game, check if x86 custom emu works

---

## Task 3: Verify Multiplayer on All Working Games

**Priority**: MEDIUM

Most games from Round 1 only confirmed "init=Y, no crash" — that means the DLL loaded but we don't know if multiplayer actually works. For multiplayer to work we need:
- Correct RealAppId (for auth tickets)
- Steam IPC connected (for overlay/invites)
- Relay connected (for P2P networking) OR game uses Steam networking directly
- Shift+Tab shows Spacewar overlay

### For each working game:
1. Launch the game
2. Check emu.log for: `Steam IPC: connected`, `valve DLL loaded`, real username showing
3. Press Shift+Tab — verify Spacewar overlay appears
4. Try hosting a multiplayer lobby/game
5. Document: does hosting work? Can you see the lobby? Any errors?
6. Close the game

### Priority testing order (most likely to have MP):
1. **Teardown** — fix init first (Task 1), then test MP hosting (was working before with invite codes)
2. **Phasmophobia** — popular MP game
3. **Lethal Company** — popular MP game
4. **Deep Rock Galactic** — 4-player co-op
5. **Core Keeper** — multiplayer with PlayFab
6. **REPO** — test if Photon bypass actually lets you go online
7. **Valheim** — test if PlayFab bypass actually connects to backend
8. **PlateUp** — Photon bypass was auto-installed
9. **Stardew Valley** — has online co-op
10. Rest of working games

### What to check in each game's emu.log:
- `lazy_init: Steam IPC connected` — good
- `valve DLL: loaded` or `steamclient64: CreateInterface OK` — good
- `g_persona_name = "asistant"` — good (not "Player")
- `Mono: PlayFab bypass installed` or `Mono: Photon bypass installed` — good for auth games
- `Relay: connected` — good for P2P
- Any `CRASH` or `ERROR` lines — bad

---

## Task 4: Push to GitHub and Update Documentation

**Priority**: LOW (do last)

### GitHub repo: https://github.com/zeyvu/OpenOnlinefix

1. Check if `D:\ooo\decompiled\python_reconstruction` has a `.git` folder and remote configured
2. If yes, pull latest, commit any changes from Round 1 + Round 2
3. If no, `git init`, set remote, push
4. Update `README.md`:
   - Custom Emu section with updated game count
   - Game compatibility table (all tested games with status)
   - Build instructions
   - How to deploy to a new game
5. Update `docs/CUSTOM_EMU_ARCHITECTURE.md` with Round 1 additions (Mono patching, relay wiring)
6. Create `CHANGELOG.md` with Round 1 and Round 2 changes
7. Make sure build artifacts are in `.gitignore` (build/, *.obj, *.dll in build dir)
8. Commit and push with meaningful commit message

---

## Task 5: Quality Improvements

**Priority**: MEDIUM — do alongside other tasks

### 5a. Add more lazy_init triggers
Currently only `CreateInterface` triggers lazy_init. Add it to:
- `SteamAPI_Init` / `SteamAPI_InitSafe` / `SteamAPI_InitFlat`
- `SteamAPI_RestartAppIfNecessary`
- `SteamInternal_CreateInterface`
- `SteamAPI_GetHSteamPipe` / `SteamAPI_GetHSteamUser`
This fixes Teardown, Defilade, and any game that calls a different entry point first.

### 5b. Improve error logging
When a game crashes, the emu.log often doesn't have enough info. Add:
- SEH exception handler that writes crash details to emu.log before exit
- Log the last 5 Steamworks API calls before a crash
- Log valve DLL function call failures with GetLastError

### 5c. Auto-detect RealAppId
Instead of requiring OnlineFix.ini, try to auto-detect the game's AppID:
- Check `steam_appid.txt` in the game directory
- Check the exe's PE resources for SteamAppId
- Check registry entries
- Fall back to OnlineFix.ini

### 5d. Config file fallback paths
Check multiple locations for OnlineFix.ini:
1. Same directory as our DLL (current behavior)
2. Game root directory
3. Parent directory (for Unity games where DLL is in Plugins/x86_64/)

---

## Report Format

For each game you work on, add a report at the bottom of this file:
```
Game: <name>
AppID: <id>
Issue: <what was wrong>
Fix: <what you did>
Build: OK (size) / FAIL (error)
Deploy: <path>
Test: PASS / FAIL (details)
Overlay: Spacewar shows / doesn't show
Multiplayer: WORKS (details) / FAILS (error) / NOT TESTED
Status: WORKING / FIXED / BROKEN / BLOCKED
```

## Priority Order

1. **Task 5a** — Add lazy_init triggers (quick fix, unblocks Task 1a/1b)
2. **Task 1** — Fix broken/crashing games
3. **Task 2** — Fix wrong AppIDs and missing configs
4. **Task 3** — Verify multiplayer on working games
5. **Task 5b-d** — Quality improvements (while testing)
6. **Task 4** — GitHub push (last)

## Success Criteria

- Teardown and Defilade init properly with custom emu
- x86 games (Noita, Castle Crashers, HFF) either fixed or documented as incompatible
- All working games have correct RealAppId in OnlineFix.ini
- At least 5 games verified with actual multiplayer hosting
- Shift+Tab overlay confirmed on at least 3 games
- REPO and Valheim online status confirmed (or documented as server-side blocked)
- GitHub repo up to date
- Results written at the bottom of this file
- Do NOT break any games that were working in Round 1
