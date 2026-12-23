# Worker Task R28 — Re-patch broken games after Goldberg detection fix

## DO NOT MODIFY: gui.py, README.md

## Context
We found a critical bug: Goldberg detection used export count >500, but real Valve
steam_api DLLs have 690-1096 exports. ALL these games were falsely detected as Goldberg
and entered proxy mode (only callback hooks), breaking them.

The fix is in build_onlinefix.py: now uses DLL file size >2MB instead of export count.
Real Goldberg is 5-13MB, real Valve is <500KB.

## Task: Rebuild DLLs and re-deploy on these 8 games

For EACH game below:
1. `git pull origin main` first to get the fixed build_onlinefix.py
2. Rebuild OnlineFix DLLs (python build_onlinefix.py)
3. Kill the game process if running
4. Remove old OnlineFix.ini, OnlineFix64.dll/OnlineFix.dll, RelayClient64.dll/RelayClient.dll
5. Re-deploy with FakeAppId=480, Relay Enabled=1, Server=127.0.0.1
6. Launch the game
7. Check onlinefix.log — it should now say "REAL VALVE" instead of "Goldberg steam_api detected"
8. Check if game reaches main menu, can navigate to MP, can create a lobby

### Games to re-patch:

1. **Castle Crashers** (204360) — `C:\Games\castlecrashers\steamapps\common\Castle_Crashers`
   - x86, dinput8 proxy, steam_api.dll = 268KB REAL VALVE (1076 exports)
   - Was: proxy mode, exits after init
   
2. **Overcooked 1** (448510) — `C:\Games\overcooked2\steamapps\common\Overcooked`
   - x86, hook, steam_api.dll = 182KB REAL VALVE (690 exports)
   - Was: proxy mode, FakeAppId=448510 (WRONG), Relay disabled
   - Fix: FakeAppId=480, Relay Enabled=1

3. **Moving Out 2** (1641700) — `C:\Games\movingout2\steamapps\common\Moving_Out_2`
   - x64, hook, steam_api64.dll in mo2_Data/Plugins/x86_64/ = 259KB REAL VALVE
   - Was: proxy mode, FakeAppId=1641700 (WRONG)
   - Fix: FakeAppId=480

4. **PlateUp** (1599600) — `C:\Games\plateup\steamapps\common\PlateUp\PlateUp`
   - x64, hook, steam_api64.dll in PlateUp_Data/Plugins/x86_64/ = 257KB REAL VALVE
   - Was: proxy mode, crashed

5. **Core Keeper** (1621690) — `C:\Games\corekeeper\steamapps\common\Core_Keeper`
   - x64, hook, steam_api64.dll in CoreKeeper_Data/Plugins/x86_64/ = 291KB REAL VALVE
   - Was: proxy mode, stuck on loading

6. **Dome Keeper** (1637320) — `C:\Games\dunekeeper\steamapps\common\Dome_Keeper`
   - x64, hook, steam_api64.dll = 312KB REAL VALVE (1096 exports)
   - Was: proxy mode, ConnectToGlobalUser failed

7. **Defilade** (5246700) — `C:\Games\defilade\steamapps\common\Defilade`
   - x64, hook, steam_api64.dll = 312KB REAL VALVE (1064 exports)
   - Was: proxy mode, leaked Steam library license

8. **Human Fall Flat** (477160) — `C:\Games\humanfallflat\steamapps\common\Human_Fall_Flat`
   - x86, hook, steam_api.dll in Human_Data/Plugins/ = 220KB REAL VALVE
   - Was: proxy mode with DisableGPAHook=1, blank screen, FakeAppId=477160 (WRONG)
   - Fix: FakeAppId=480, DisableGPAHook=0, DisableLLHooks=0 (not .NET)

## Critical checks in onlinefix.log:
- Must say `REAL VALVE` not `Goldberg steam_api detected`
- Must have full hook count (23-32 hooks), NOT "Proxy mode: 7/8 callback hooks"
- FakeAppId must be 480 in OnlineFix.ini
- Relay must be Enabled=1

## For each game, report:
- Old log: what detection said before
- New log: what detection says now
- Hook count (should be 20+ instead of 7-8)
- Does game reach main menu?
- Can you navigate to multiplayer?
- Can you create a lobby?

## Output
Write results to `docs/R28_RESULTS.md`
Commit with prefix "R28:"

## Rules
- Do NOT modify gui.py (coordinator-owned)
- Do NOT modify README.md (coordinator-owned)
- Test one game at a time, kill after testing
