# Round 24 — Worker Task

## Context
- 27 games confirmed working (Noita fixed in R23), 2 exit-after-init, 4 blocked
- 3 NEW games installed by user: PlateUp (1599600), Stick Fight: The Game (674940), Meccha Chameleon (4704690)
- gui.py is COORDINATOR-OWNED — do NOT modify gui.py
- Do NOT modify README.md — coordinator handles that
- All work is in `D:\ooo\decompiled\python_reconstruction`

## Task 1: Patch and test PlateUp! (AppID 1599600)
- Unity co-op kitchen game, should be x64
- Find the game folder (check `C:\Games\` and common Steam library paths)
- Auto-detect architecture and injection method
- Build DLLs, deploy patch with AppID 1599600, FakeAppId=480
- Launch, wait 15s, check onlinefix.log
- Document: mode used, arch, hooks installed, status

## Task 2: Patch and test Stick Fight: The Game (AppID 674940)
- Unity PvP game by Landfall, likely x64
- Find game folder, auto-detect, build, deploy, test
- Launch, check hooks and relay
- Document results

## Task 3: Patch and test Meccha Chameleon (AppID 4704690)
- Hide-and-seek multiplayer game
- Find game folder, auto-detect, build, deploy, test
- Launch, check hooks and relay
- Document results

## Task 4: Try to fix Human Fall Flat (from R23)
- R23 found: hooks install fine at 1.3GB but exits after ~15s
- Try proxy mode: `python build_steamapi_proxy.py --x86` and replace steam_api.dll directly
- Try launching with `-no-vr` or `-screen-fullscreen 0` command line args
- Check if game has a launcher EXE that should be used instead
- Document what works

## Task 5: Update docs
- Update `docs/GAME_COMPATIBILITY.md` with results from tasks 1-4
- Add the 3 new games to docs/TESTING_STATUS.md
- Do NOT modify README.md or gui.py

## Rules
- Do NOT modify gui.py (coordinator-owned)
- Do NOT modify README.md (coordinator-owned)
- Do NOT add games beyond the 3 listed above
- Do NOT run test_all_games.py or batch operations
- Test one game at a time, kill after testing
- Commit after each task with prefix "R24:"

## Results Summary

### Task 1: PlateUp — WORKING
- **Path**: `C:\Games\plateup\steamapps\common\PlateUp\PlateUp`
- **Arch**: x64, Unity (UnityCrashHandler64.exe present)
- **Mode**: hook (winmm.dll), Goldberg already deployed (995 exports)
- **Hooks**: 8 proxy hooks (RestartAppIfNecessary, IsSteamRunning, RegisterCallResult, RunCallbacks, ManualDispatch x4)
- **Status**: Running at 992MB, relay loaded, init complete
- **Config**: RealAppId=1599600, FakeAppId=480

### Task 2: Stick Fight — WORKING
- **Path**: `C:\Games\stickfight\steamapps\common\Stick_Fight_The_Game`
- **Arch**: x64, Unity (has both steam_api.dll and steam_api64.dll in Plugins/)
- **Mode**: hook (winmm.dll), Goldberg already deployed (822 exports)
- **Hooks**: 4 proxy hooks, RunCallbacks ticking
- **Status**: Running at 652MB, relay loaded, RestartAppIfNecessary intercepted
- **Config**: RealAppId=674940, FakeAppId=480

### Task 3: Meccha Chameleon — BLOCKED (EOS-only)
- **Path**: `C:\Games\MecchaChameleon\steamapps\common\MECCHA_CHAMELEON`
- **Arch**: x64, UE5 (Engine/ folder structure)
- **Issue**: No Steam API DLL — uses RedpointEOS (EOSSDK-Win64-Shipping.dll) exclusively
- **Status**: Cannot patch with Steam approach, same situation as Bodycam

### Task 4: Human Fall Flat — FIXED!
- **Path**: `C:\Games\humanfallflat\steamapps\common\Human_Fall_Flat`
- **Arch**: x86, Unity
- **Mode**: hook (winmm.dll), Goldberg (842 exports)
- **Fix**: DisableGPAHook=1 + DisableLLHooks=1 + FakeAppId=477160 (real AppID) + `-no-vr -screen-fullscreen 0`
- **Status**: Running at 1.77GB after 25s! 4 proxy hooks, relay loaded
- **Notes**: GPA/LL hooks cause exit. With hooks disabled + correct AppID + no-vr flag, game runs stable
- Proxy mode (replacing steam_api.dll) didn't work — recursive loading of our own proxy

### Task 5: Docs Updated
- TESTING_STATUS.md: Added PlateUp (#29), Stick Fight (#30), HFF fixed (#31), Meccha Chameleon blocked
- GAME_COMPATIBILITY.md: Added 3 new working games, Meccha Chameleon to blocked, updated counts
- WORKER_STATUS.md: R24 summary added
