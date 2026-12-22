# Worker Round 13 Task Brief

## Context
Project: `D:\ooo\decompiled\python_reconstruction`
GitHub: https://github.com/zeyvu/OpenOnlinefix

### New Games Installed
- Castle Crashers: `C:\Games\castlecrashers\steamapps\common\Castle_Crashers` — x86, pure Steam, `castle.exe`, `steam_api.dll` (268KB original)
- Noita: `C:\Games\noita\steamapps\common\Noita` — x86, pure Steam, `noita.exe`, `steam_api.dll` (259KB)
- Satisfactory: `C:\Games\satisfactory\steamapps\common\Satisfactory` — UE5 x64, EOS SDK at `Engine/Binaries/Win64/`, steam_api64.dll at `Engine/Binaries/ThirdParty/Steamworks/Steamv157/Win64/`, `FactoryGameSteam.exe`
- Human Fall Flat: may be downloading still, check `C:\Games\` for it

### GUI Update
The GUI auto-patcher is now fully scan-based. It detects CSteamworks, System.Native, Facepunch dllmap, UE4 Engine paths, Goldberg, EOS, etc. all from file scanning. `KNOWN_GAMES` renamed to `APPID_CACHE` — only used for AppID shortcuts.

---

## Task 1: Patch and deploy Castle Crashers

1. Game at `C:\Games\castlecrashers\steamapps\common\Castle_Crashers`
2. x86 game — use `winmm_x86.dll` as `winmm.dll`
3. Deploy: `winmm.dll`, `OnlineFix.dll` (x86), `SteamOverlay.dll` (x86), `RelayClient.dll` (x86)
4. Create `OnlineFix.ini` with RealAppId=204360, FakeAppId=480
5. Create `dlllist.txt`, `steam_appid.txt`
6. Check if steam_api.dll is original or Goldberg — if original, our hook mode works directly
7. This is a pure Steam game, should work for online co-op

## Task 2: Patch and deploy Noita

1. Game at `C:\Games\noita\steamapps\common\Noita`
2. x86 game — use `winmm_x86.dll` as `winmm.dll`
3. Same deployment as Castle Crashers (pure Steam, x86)
4. Create `OnlineFix.ini` with RealAppId=881100, FakeAppId=480
5. Noita has limited multiplayer (mods), but patch ensures Steam API works

## Task 3: Patch and deploy Satisfactory

1. Game at `C:\Games\satisfactory\steamapps\common\Satisfactory`
2. UE5 x64 game with EOS SDK
3. `FactoryGameSteam.exe` is the launcher — find the actual game EXE (check `FactoryGame/Binaries/Win64/`)
4. steam_api64.dll at `Engine/Binaries/ThirdParty/Steamworks/Steamv157/Win64/`
5. Deploy winmm proxy + OnlineFix64.dll to game EXE directory
6. Deploy OnlineFix.ini + steam_appid.txt to both game dir AND Engine/Steamworks path
7. Build and deploy EOS proxy (EOSSDK-Win64-Shipping.dll) — found at `Engine/Binaries/Win64/`
8. AppID: 526870
9. Satisfactory has dedicated servers — check if our patch allows server browsing

## Task 4: Patch Human Fall Flat (if downloaded)

1. Check `C:\Games\` for human fall flat folder
2. If found: scan, detect engine/arch, deploy patch
3. AppID: 477160, Unity game with Steam P2P

## Task 5: Fix DRG black screen

1. DRG already has our patch at `FSD/Binaries/Win64/`
2. Last run: relay not connecting (connected=0), black screen
3. Deploy OnlineFix.ini and steam_appid.txt to `Engine/Binaries/ThirdParty/Steamworks/Steamv157/Win64/` if not done
4. Check if DRG needs mod.io auth (`ModIOAuth.exe` in reference patch at `other-ofme-games/deeprockgalactic/`)
5. Compare reference OnlineFix64.dll exports with ours — reference is 11.9MB vs our 253KB

## Task 6: Patch remaining downloaded games

Check `C:\Games\` for these and patch any that exist:
- Dome Keeper: Godot + GodotSteam, AppID 1637320
- Barotrauma: Custom engine, Steamworks.NET, AppID 602960
- Grounded: UE4 + Xbox GDK + PlayFab, AppID 962130
- Crawl: Custom engine, pure Steam, AppID 293780

For each: find EXE, detect arch, deploy winmm + OnlineFix + config.

## Task 7: Rebuild and redeploy to ALL games with latest DLL

The OnlineFix DLL and winmm proxy have been updated many times. Make sure ALL installed games have the latest build:
1. Run `python -I build_onlinefix.py` to get fresh x64 and x86 builds
2. Run `python -I build_winmm_proxy.py` to get fresh winmm proxies
3. For EVERY game folder in `C:\Games\*\steamapps\common\*`, check if our patch files exist and redeploy with latest versions
4. Clear old `onlinefix.log` files so we get fresh logs on next launch

## Task 8: Core Keeper ReadDirR fix

Core Keeper still has 4 NullRefs in FileSystemEntry.Initialize from System.Native ReadDirR.
1. Read `build_system_native.py` — the DirectoryEntry struct alignment may be wrong
2. The struct should be: `{ char* Name; int32 NameLength; int32 InodeType; }` — verify padding
3. Fix NULL handling: if `readdir_r` returns NULL entry, return -1 (EOF) not error
4. Rebuild and deploy to Core Keeper at `C:\Games\corekeeper\steamapps\common\Core_Keeper`

## Task 9: PlayFab LoginWithCustomID bypass research

Raft, Valheim, RoR2, Grounded all use PlayFab with LoginWithSteam that rejects Goldberg tickets.
1. Read PlayFab.dll managed exports (it's .NET) — find LoginWithSteam and LoginWithCustomID methods
2. Research: can we hook the HTTP layer to change the auth method?
3. Document findings in `docs/PLAYFAB_BYPASS.md`
4. If possible, build a managed DLL that patches PlayFab calls at runtime

## Task 10: Commit and push

1. Update WORKER_STATUS.md with ALL results
2. Update README.md — add new games, update game count
3. `git pull --rebase origin main && git push`

---

## Rules
- Do NOT modify `gui.py` — coordinator only
- Do NOT auto-launch games — let user click Play
- Write status to `WORKER_STATUS.md` after each task
- Pull before push: `git pull --rebase origin main`
- Commit message format: `R13-Task N: description`
