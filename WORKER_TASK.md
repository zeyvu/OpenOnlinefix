# Worker Round 15 Task Brief

## Context
Project: `D:\ooo\decompiled\python_reconstruction`
GitHub: https://github.com/zeyvu/OpenOnlinefix

### Current State
- 32 games installed (new: Human Fall Flat, Golf With Your Friends, Palworld incoming)
- Relay server built (`tools/relay_server.py`) in R14
- Log verbosity fixed, hook counting added, game status audited
- PlayFab Harmony bypass researched — LoginWithCustomID approach documented
- GUI auto-patcher is fully scan-based, detection tested on all 30 games

### New Games to Patch
- `C:\Games\humanfallflat\steamapps\common\Human_Fall_Flat\` — Human.exe (Unity, Steam P2P)
- `C:\Games\golfwithyourfriends\steamapps\common\Golf_With_Your_Friends\` — Golf With Your Friends.exe (Unity, Steam networking)

---

## Task 1: Patch Human Fall Flat

1. Run detection on `C:\Games\humanfallflat\steamapps\common\Human_Fall_Flat\Human.exe`
2. Build required DLLs for detected arch/method
3. Deploy patch files to game directory
4. Check `onlinefix.log` for hook count and errors
5. Add to APPID_CACHE in gui.py if AppID not already there

## Task 2: Patch Golf With Your Friends

1. Run detection on `C:\Games\golfwithyourfriends\steamapps\common\Golf_With_Your_Friends\Golf With Your Friends.exe`
2. Build required DLLs for detected arch/method
3. Deploy patch files to game directory
4. Check `onlinefix.log` for hook count and errors
5. Add to APPID_CACHE in gui.py if AppID not already there

## Task 3: Test relay server with patched games

1. Start `python tools/relay_server.py` on port 1337
2. Update OnlineFix.ini in a few patched games to use `Server=127.0.0.1` `Port=1337` `Enabled=1`
3. Launch one game and check if relay connects (look for "CONNECTED and registered" in onlinefix.log)
4. If relay doesn't connect, debug the protocol mismatch between RelayClient DLL and relay_server.py
5. Document results in WORKER_STATUS.md

## Task 4: Redeploy all games with improved DLLs

R14 improved logging and hooks. Rebuild and redeploy to ALL games in C:\Games\:
1. Build OnlineFix64.dll, OnlineFix.dll (x86), winmm_x64.dll, winmm_x86.dll, RelayClient64.dll, RelayClient.dll
2. For each game that has our patch deployed (has OnlineFix.ini), redeploy the new DLLs
3. Skip games that don't have our patch (no OnlineFix.ini = not patched)
4. Log which games were updated

## Task 5: Implement PlayFab Harmony bypass

Based on R14 research, implement the actual bypass:
1. Build the Harmony-based managed DLL that redirects `LoginWithSteam` -> `LoginWithCustomID`
2. Test on Core Keeper (`C:\Games\corekeeper\steamapps\common\Core_Keeper\`) — it uses PlayFab + Facepunch
3. If Harmony DLL injection via Mono doorstep works, integrate into deploy flow
4. If not, document what's blocking and alternative approaches
5. Update `docs/PLAYFAB_BYPASS.md`

## Task 6: Fix remaining game issues

Check `docs/GAME_STATUS.md` and fix what you can:
1. Raft — redeploy with latest DLLs, check if PlayFab bypass helps
2. R.E.P.O — Photon auth still fails, check if DelayFakeAppId helps
3. Core Keeper — check System.Native + Facepunch dllmap + PlayFab status
4. DRG — still black screen, check if it's a Goldberg config issue at Engine path

## Task 7: Commit and push

1. Update WORKER_STATUS.md with all results
2. Update README.md game count
3. Update docs/GAME_STATUS.md with new games
4. `git pull --rebase origin main && git push`

---

## Rules
- Do NOT modify `gui.py` — coordinator only (EXCEPT adding to APPID_CACHE dict)
- Do NOT auto-launch games (deploy only, user tests)
- Write status to `WORKER_STATUS.md` after each task
- Pull before push: `git pull --rebase origin main`
- Commit message format: `R15-Task N: description`
