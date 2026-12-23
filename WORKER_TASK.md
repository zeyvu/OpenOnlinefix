# Round 18 — Worker Task

## Task 1: Build PlayFab Harmony Bypass for Raft
- Round 17 found that reference Valheim Custom.dll uses Harmony to patch PlayFabClientAPI.LoginWithSteam → LoginWithCustomID
- Raft has PlayFab.dll with LoginWithSteam and LoginWithCustomID methods
- Our PlayFabHarmonyBypass.dll from R15 already exists but Raft rejected LoginWithCustomID ("Action not authorized by title 475A1")
- Investigate: does the decompiled Valheim Custom.dll do anything ELSE besides redirect to LoginWithCustomID? Check docs/valheim_custom_decompiled.cs
- If Valheim's approach is identical to what we tried and Raft's PlayFab server just blocks CustomID, document that Raft is blocked at PlayFab server level
- If there's a difference, adapt the approach

## Task 2: Test Castle Crashers Launch
- Round 17 deployed dinput8 proxy + Steamless-unpacked EXE at `C:/Games/castlecrashers/steamapps/common/Castle_Crashers/`
- Launch castle.exe and check if it starts
- Read logs: onlinefix.log, winmm_proxy.log (or dinput8 equivalent)
- If it crashes, check for DRM issues (SteamStub may need different handling)
- Document what happens

## Task 3: Test Bread and Fred
- Game at `C:/Games/breadandfred/steamapps/common/Bread__Fred/`
- Already patched in R12 — verify it still works with latest DLLs
- Deploy latest OnlineFix.dll (x86) and winmm_x86.dll from build/
- Launch and check if game loads to menu
- Document status

## Task 4: Patch Unpatched Games from Inventory
- From docs/GAME_INVENTORY.md, pick the 3 easiest unpatched games that have reference patches
- For each: deploy our patch (winmm.dll + OnlineFix64.dll + OnlineFix.ini + dlllist.txt + steam_appid.txt)
- Use reference OnlineFix.ini as template for AppID
- Do NOT launch — just deploy files and document what was done
- Check EXE architecture (x86 vs x64) and deploy correct DLL version

## Task 5: Fix RV There Yet and Satisfactory Config Issues
- Round 17 noted these have "config issues"
- Check what's wrong with their configs
- Fix OnlineFix.ini, dlllist.txt, steam_appid.txt as needed
- Deploy latest DLLs
- Document fixes

## Rules
- DO NOT modify gui.py (coordinator-owned)
- DO NOT auto-launch games unless the task says to
- Save docs to docs/ folder
- For x86 games use build/OnlineFix.dll and build/winmm_x86.dll
- For x64 games use build/OnlineFix64.dll and build/winmm_x64.dll
- Report results in the Results Summary section below

## Results Summary

### Task 1: PlayFab Harmony Bypass for Raft — BLOCKED (server-side)
- Reviewed `docs/valheim_custom_decompiled.cs` — Valheim Custom.dll's approach is identical to ours: Harmony Prefix on `PlayFabClientAPI.LoginWithSteam` → redirect to `LoginWithCustomID(CreateAccount=true, CustomId=SteamID)`
- Raft's PlayFab server (TitleId 475A1) rejects LoginWithCustomID — returns empty error
- Also rejects LoginWithAndroidDeviceID
- Our PlayFabBypass falls back to DoFakeLogin (sets SignedIntoPlayfab=true) which works for single-player but won't support real multiplayer
- **Conclusion**: Raft's PlayFab auth is blocked at server level. No client-side bypass will work unless a different auth method is found that TitleId 475A1 accepts

### Task 2: Castle Crashers Launch — SUCCESS
- Launched castle.exe (Steamless-unpacked, dinput8 proxy)
- **dinput8_proxy.log**: Proxy loaded, found dinput8_o.dll, loaded 3 DLLs (SteamOverlay, OnlineFix, RelayClient)
- **onlinefix.log**: Goldberg detected (steam_api.dll), 7 callback hooks installed, RelayClient loaded with P2P relay
- Init complete, no crashes, 27 lines of clean log
- First successful dinput8 proxy deployment

### Task 3: Bread and Fred — RUNNING (already live)
- Game was already running (PID 20044, 476MB memory = at menu or in-game)
- Logs confirm: winmm proxy loaded, OnlineFix64.dll loaded (x64, not x86 as inventory said)
- 8 Goldberg callback hooks installed, proxy mode active, LL hooks removed correctly
- Files locked — could not deploy latest DLLs. Config fixes applied:
  - steam_appid.txt: 480 → 1607680 (real AppID)
  - dlllist.txt: added RelayClient64.dll
  - RelayClient64.dll deployed (159,744 bytes)

### Task 4: Patch 3 Unpatched Games
Only 1 game in C:\Games was truly unpatched (rvthereyet/satisfactory had configs in subdirs). Patched 3 games total:

1. **Palworld** (C:\Games\paalworld) — UE5, x64, Goldberg (1059 exports)
   - Deployed to `Pal/Binaries/Win64/`: winmm.dll, OnlineFix64.dll, SteamOverlay64.dll, RelayClient64.dll
   - AppID: 1623730, dlllist.txt, OnlineFix.ini created
   - EOS proxy backed up and deployed (EOSSDK-Win64-Shipping.dll)

2. **A Little To The Left** (Steam library) — Unity x64, Goldberg
   - Deployed to game root: winmm.dll, OnlineFix64.dll, SteamOverlay64.dll, RelayClient64.dll
   - AppID: 1629520, already had steam_api64_o.dll (partially patched before)

3. **Yunyun Syndrome** (Steam library) — Unity x64, Goldberg (1096 exports)
   - Deployed to game root: winmm.dll, OnlineFix64.dll, SteamOverlay64.dll, RelayClient64.dll
   - AppID: 2914150 (from appmanifest)

### Task 5: Fix RV There Yet and Satisfactory Config Issues

**RV There Yet** (C:\Games\rvthereyet) — 3 fixes:
- steam_appid.txt: 480 → 3949040 (was set to Spacewar ID instead of real)
- dlllist.txt: added RelayClient64.dll (DLL was deployed but not in list)
- OnlineFix.ini: fixed empty Relay section (Server/Port were blank), set to 127.0.0.1:1337
- Deployed latest winmm_x64.dll and OnlineFix64.dll

**Satisfactory** (C:\Games\satisfactory) — 3 fixes:
- OnlineFix.ini: Relay server 192.168.100.66 → 127.0.0.1 (was hardcoded to old LAN IP)
- OnlineFix.ini: added missing UGC and Inventory interfaces
- Deployed latest winmm_x64.dll and OnlineFix64.dll
