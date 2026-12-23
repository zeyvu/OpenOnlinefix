# Worker Task R29 — Re-patch 8 broken games + test Payday 2

## DO NOT MODIFY: gui.py, README.md

## Context
Critical bug was found and fixed: Goldberg detection used export count >500, but real
Valve steam_api DLLs have 690-1096 exports. ALL 8 "broken" games were falsely entering
proxy mode (only 7-8 callback hooks) instead of full hook mode (23-32 hooks).

Fix: build_onlinefix.py now uses DLL file size >2MB (Goldberg is 5-13MB, Valve is <500KB).

**IMPORTANT**: Folder names changed:
- `dunekeeper` → `domekeeper`
- `overcooked2` → `overcooked`  
- `paalworld` → `palworld`

## Step 1: Pull latest and rebuild

```
cd D:\ooo\decompiled\python_reconstruction
git pull origin main
python build_onlinefix.py
```

This rebuilds OnlineFix64.dll and OnlineFix.dll with the fixed Goldberg detection.

## Step 2: Re-patch these 8 games

For EACH game:
1. Kill game process if running
2. Delete old: OnlineFix.ini, OnlineFix64.dll/OnlineFix.dll, dlllist.txt, steam_appid.txt
3. Copy fresh built DLLs + winmm.dll proxy
4. Create OnlineFix.ini with FakeAppId=480, Relay Enabled=1, Server=127.0.0.1
5. Launch game, check onlinefix.log
6. Verify log says "REAL VALVE" (NOT "Goldberg steam_api detected")
7. Verify hook count is 20+ (NOT 7-8)

### Game list:

1. **Castle Crashers** — `C:\Games\castlecrashers\steamapps\common\Castle_Crashers`
   - x86 game, needs OnlineFix.dll (32-bit), steam_api.dll = 268KB real Valve
   - Uses dinput8.dll proxy (not winmm)

2. **Overcooked 1** — `C:\Games\overcooked\steamapps\common\Overcooked`
   - x86 game, steam_api.dll = 182KB real Valve
   - FakeAppId=480 (was wrongly 448510), Relay Enabled=1

3. **Moving Out 2** — `C:\Games\movingout2\steamapps\common\Moving_Out_2`
   - x64, steam_api64.dll in mo2_Data/Plugins/x86_64/ = 259KB real Valve
   - FakeAppId=480 (was wrongly 1641700)

4. **PlateUp** — `C:\Games\plateup\steamapps\common\PlateUp\PlateUp`
   - x64, steam_api64.dll in PlateUp_Data/Plugins/x86_64/ = 257KB real Valve

5. **Core Keeper** — `C:\Games\corekeeper\steamapps\common\Core_Keeper`
   - x64, steam_api64.dll in CoreKeeper_Data/Plugins/x86_64/ = 291KB real Valve

6. **Dome Keeper** — `C:\Games\domekeeper\steamapps\common\Dome_Keeper`
   - x64, steam_api64.dll = 312KB real Valve

7. **Defilade** — `C:\Games\defilade\steamapps\common\Defilade`
   - x64, steam_api64.dll = 312KB real Valve

8. **Human Fall Flat** — `C:\Games\humanfallflat\steamapps\common\Human_Fall_Flat`
   - x86, steam_api.dll in Human_Data/Plugins/ = 220KB real Valve
   - FakeAppId=480 (was wrongly 477160)
   - DisableGPAHook=0, DisableLLHooks=0 (not .NET, was wrongly set)

## Step 3: Patch Payday 2 (new game)

`C:\Games\payday2\steamapps\common\PAYDAY 2` (or similar)

1. Scan the game exe — find architecture, imports, steam_api DLL location
2. Check if winmm.dll is imported (for hook proxy)
3. Deploy OnlineFix patch with FakeAppId=480
4. Launch and test — Payday 2 uses Crime.NET for matchmaking (Steam P2P)
5. Check if you can see/create a lobby

## For each game, report:
- Detection result: "REAL VALVE" or "Goldberg"
- Hook count from log
- Does game reach main menu?
- Can you navigate to multiplayer?
- Can you create/see a lobby?

## Output
Write results to `docs/R29_RESULTS.md`
Commit with prefix "R29:"

## Rules
- Do NOT modify gui.py (coordinator-owned)
- Do NOT modify README.md (coordinator-owned)
- Test one game at a time, kill process after testing
- Always use FakeAppId=480 (Spacewar)
