# Worker Round 11 Task Brief

## Context
Project: `D:\ooo\decompiled\python_reconstruction`
GitHub: https://github.com/zeyvu/OpenOnlinefix

### R10 Results
- Short-jump trampolines added to build_onlinefix.py
- Core Keeper ReadDirR NULL dir fix
- HOI4 confirmed working (direct exe launch)
- PEAK analyzed: needs Photon + EOS bypass
- Bread & Fred has 22 skipped hooks (short-jmp should help now)

### New Games Being Downloaded (not ready yet, skip if not found)
- Dome Keeper, Risk of Rain 2, Deep Rock Galactic, Barotrauma, Grounded, Crawl

### Games Ready to Fix/Test
- Overcooked 2: x86, 6 hooks, needs MP test
- Terraria: x86, 10 hooks, needs MP test  
- Bread & Fred: 12+22 hooks, rebuild with short-jmp should fix skips
- Ravenswatch: 15 hooks but relay not connected
- Project Zomboid: 3 hooks, launches via .bat
- PEAK: needs full patch deployment (Photon + EOS)

---

## Task 1: Rebuild and deploy OnlineFix64.dll to all games

The build_onlinefix.py has short-jump trampolines now. Rebuild and deploy fresh DLL to ALL patched games:

```
python build_onlinefix.py          # x64 build
python build_onlinefix.py --x86    # x86 build (for Overcooked 2, Terraria)
```

Deploy x64 to: Bread & Fred, Raft, Ravenswatch, RV There Yet, PEAK, Project Zomboid, R.E.P.O, Phasmophobia
Deploy x86 to: Overcooked 2, Terraria

For each game, delete old `onlinefix.log` before deploying so we get fresh logs.

## Task 2: Patch and analyze new games (if downloaded)

For each new game found in `C:\Games\`:
1. Run `check_game_health.py` on it
2. Determine engine, architecture, networking type
3. Deploy appropriate patch (hook mode for most Unity games)
4. Create OnlineFix.ini with correct RealAppId (look up on SteamDB or use GUI auto-detect)
5. Document findings

Check for: `crawl`, `domekeeper`, `riskofrain2`, `deeprockgalactic`, `barotrauma`, `grounded`

## Task 3: Fix Ravenswatch relay connection

Log shows: "Relay pump=NULL (not connected)". 
1. Check if RelayClient64.dll is deployed
2. Check OnlineFix.ini relay settings
3. Fix relay configuration so it connects

## Task 4: Deploy PEAK with Photon + EOS bypass

PEAK uses Photon PUN + EOS SDK (similar to R.E.P.O but with EOS too):
1. Deploy winmm.dll + OnlineFix64.dll + dlllist.txt to PEAK
2. Create OnlineFix.ini (look up PEAK's Steam AppId)
3. Deploy PhotonAuthBypass.dll if we have it
4. Deploy EOS proxy DLL if applicable
5. Test and document results

## Task 5: Commit and push all changes

1. Update WORKER_STATUS.md with all results
2. Update README.md game status where changed
3. Commit: `R11-Task N: description`
4. `git pull --rebase origin main && git push`

---

## Rules
- Do NOT modify `gui.py` — coordinator only
- Do NOT auto-launch games — let user click Play
- Write status to `WORKER_STATUS.md` after each task
- Pull before push: `git pull --rebase origin main`
- Commit message format: `R11-Task N: description`
