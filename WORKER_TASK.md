# Round 26 — Worker Task

## Context
- 9 MP confirmed, 6 relay-connected, 15 patch-loads, 1 exits, 5 blocked
- R25 found: relay only connects when Enabled=1 in OnlineFix.ini — many games had it disabled!
- R25 skipped Cuphead and Moving Out 2 — need to patch and test those
- gui.py and README.md are COORDINATOR-OWNED — do NOT modify
- All work is in `D:\ooo\decompiled\python_reconstruction`

## Task 1: Patch and test Cuphead (AppID 268910)
- Custom engine, local+online co-op
- Find game folder (check `C:\Games\` and Steam library paths)
- Auto-detect architecture and injection method
- Build DLLs, deploy with RealAppId=268910, FakeAppId=480, Relay Enabled=1
- Launch, check onlinefix.log for hooks and relay
- Document: mode, arch, hooks, relay status, MP rating

## Task 2: Patch and test Moving Out 2 (AppID 1641700)
- Unity, online co-op
- Find game folder, auto-detect, build, deploy with Relay Enabled=1
- Launch, check logs
- Document results

## Task 3: Enable relay on games that had it disabled
R25 found several games had Relay Enabled=0. For each of these, update their OnlineFix.ini to Enabled=1 and re-test:

1. **Stick Fight** (674940) — had relay disabled
2. **PlateUp** (1599600) — had relay disabled  
3. **Castle Crashers** (204360) — had relay disabled
4. **Dome Keeper** (1637320) — had relay disabled
5. **Defilade** (5246700) — had relay disabled
6. **Barotrauma** (602960) — had relay disabled but pump was active
7. **Core Keeper** (1621690) — had relay disabled

For each: edit OnlineFix.ini → set Enabled=1, relaunch, check if relay connects and ISteamMatchmaking gets patched

## Task 4: Check if ISteamMatchmaking hooks happen after navigating to MP menu
R25 key finding: "ISteamMatchmaking vtable patching only occurs after the game's first ManualDispatch/RunCallbacks call — some games don't trigger this until the user navigates to the MP menu"
- For games where ISteamMatchmaking was NOT patched on startup, this is expected
- Just document which games need manual menu navigation vs which hook automatically

## Task 5: Update docs
- Update `docs/GAME_COMPATIBILITY.md` with new results
- Do NOT modify README.md or gui.py

## Rules
- Do NOT modify gui.py (coordinator-owned)
- Do NOT modify README.md (coordinator-owned)
- Do NOT add games beyond the ones listed
- Test one game at a time, kill after testing
- Commit after each task with prefix "R26:"
