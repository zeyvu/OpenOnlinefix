# Worker Task: Add GBE Emulator Mode + Fix 6 Blocked Games

## Context

Project: `D:\ooo\decompiled\python_reconstruction`
GitHub: https://github.com/zeyvu/OpenOnlinefix

We have 21 working games using our lightweight hook-based Steam API spoofing. But 4-6 games are blocked because their servers validate Steam auth tickets — when the backend checks with Valve, it sees AppID 480 (Spacewar) and rejects it. Our hook approach can't fix this. The original OnlineFix uses **Goldberg Steam Emulator (GBE)** for these games, which generates fake auth tickets entirely, bypassing server-side validation.

We already have GBE (Detanup01's fork) set up for emulator mode in our codebase. The goal is:
1. Add proper GBE/emulator mode support to our autopatch GUI (`gui.py`)
2. Test the 6 blocked games with GBE mode
3. Make the GUI auto-detect when a game needs GBE vs our hook mode

**DO NOT TOUCH THE 21 WORKING GAMES OR THEIR FILES.**

## Previous Worker Findings (from lost session)

The previous worker tested all 6 blocked games and found:

### Root Cause
Games that validate Steam auth tickets server-side (Photon, Unity Auth, EOS, PlayFab) CANNOT work with our AppID 480 spoofing. The Steam auth ticket carries the AppID it was issued for. The game's backend validates with Valve, sees AppID 480 instead of the real AppID, and rejects it. GBE generates fake tickets so this check passes.

### Game Status
- **DRG (Deep Rock Galactic)** — Crashes during UE4 PhysX init with our hooks. Original OnlineFix uses GBE emulator. Needs GBE mode.
- **Bodycam** — EAC blocks game + Steam auth tickets rejected. Original replaces launcher to bypass EAC + uses GBE. Needs GBE + EAC bypass.
- **Phasmophobia** — Unity Auth validates Steam tickets server-side. With FakeAppId=480, auth gets 401. No original patch exists. Needs GBE.
- **PEAK** — Photon server validates Steam tickets. Original OnlineFix targets GDK/Xbox version, not Steam. Needs GBE.
- **Raft** — Partially working. PlayFab bypass timing issue. Original replaces managed .NET PlayFab DLL. Needs GBE + possibly managed DLL replacement.
- **Payday 2** — version.dll proxy loads our DLL chain. Full hooks enabled. Needs testing with GBE if hooks don't work.

## Original OnlineFix Patches as Reference

Located at: `D:\ooo\decompiled\python_reconstruction\other-ofme-games\`

These are the ORIGINAL OnlineFix patches (not ours). They all use GBE (11-13MB OnlineFix64.dll with Goldberg embedded):

### Deep Rock Galactic (`other-ofme-games\deeprockgalactic\`)
- OnlineFix64.dll (11.9MB GBE) at `Engine\Binaries\ThirdParty\Steamworks\Steamv151\Win64\`
- steam_api64.dll + steam_api64.of (backup) — both identical original Valve DLLs
- OnlineFix.ini: GBE config with [Interfaces], [DLC] (13 DLCs), [Hashes]
- OnlineFix.json: ModIO integration (`gameId: 2475`)
- Uses GBE emulator mode — NO real Steam

### Raft (`other-ofme-games\raft\`)
- OnlineFix64.dll (11.9MB GBE)
- dlllist.txt loads managed DLL replacements: `com.rlabrecque.steamworks.net.net.org` (Steamworks backup), `PlayFab.net.org` (PlayFab backup), `Custom.net`
- Replacement PlayFab.dll (991KB) in `Raft_Data\Managed\` bypasses PlayFab auth
- Custom.dll (2.2MB) — custom managed DLL for runtime patches
- OnlineFix.ini: GBE config, RealAppId=648800, FakeAppId=480

### PEAK (`other-ofme-games\peak\`)
- OnlineFix64.dll (12.2MB GBE)
- OnlineFix.ini: GDK format with `ProductId=9NMKF7LPVX44`, `IsPackaged=false`
- xsapi.dll (Xbox Services API), GDK_Helper.bat, wdapp.exe
- **NOTE**: This targets Xbox/GDK version, NOT Steam. Different approach needed for Steam version.

### Bodycam (`other-ofme-games\bodycam\`)
- OnlineFix64.dll (13.4MB GBE) at `Bodycam\Binaries\Win64\`
- Bodycam.of = original exe backup, EOSSDK-Win64-Shipping.of = original EOS backup
- launch_data.of: `Bodycam\Binaries\Win64\Bodycam-Win64-Shipping.exe`
- OnlineFix.ini: GBE config with [EOSAuthWrapper] DeviceIdAuth=true
- Replaces launcher exe to bypass EAC, replaces EOS SDK

## What You Need To Do

### Step 1: Understand GBE in our codebase
- Check if `gui.py` already has emulator mode support and how it works
- Check what GBE files we have (Goldberg/Detanup01 fork binaries)
- Understand the difference: Hook mode = real Steam + our hooks. Emulator mode = GBE replaces steam_api64.dll entirely, no real Steam needed.

### Step 2: Add/improve GBE mode in GUI
- The autopatch GUI should be able to deploy in emulator mode for games that need it
- GBE mode needs: replace steam_api64.dll with GBE's version, configure GBE's settings (AppID, interfaces, etc.)
- The GUI should auto-detect or let user choose: hook mode vs emulator mode
- For the 4 server-auth games, emulator mode should be the default recommendation

### Step 3: Test each blocked game with GBE
Priority order:

**1. Deep Rock Galactic (AppID 548430)**
- Location: `C:\Games\deeprockgalactic\steamapps\common\Deep_Rock_Galactic\`
- UE4, x64. steam_api64.dll at `Engine/Binaries/ThirdParty/Steamworks/Steamv151/Win64/`
- Deploy GBE emulator mode. Configure with AppID 548430.
- Original had DLC entries — add those too if GBE supports it

**2. Bodycam (AppID 2406770)**
- Location: `C:\Games\bodycam\steamapps\common\Bodycam\`
- UE5, x64, EasyAntiCheat + EOS
- Shipping exe at `Bodycam\Binaries\Win64\Bodycam-Win64-Shipping.exe`
- Need to bypass EAC (original does this by replacing launcher to launch shipping exe directly)
- Deploy GBE + EOS proxy with DeviceIdAuth=true
- Already has `Bodycam-Win64-Shipping-Patched.exe` from previous work (Steamless unpacked?)

**3. Phasmophobia (AppID 739630)**
- Location: `C:\Games\phasmophobia\steamapps\common\Phasmophobia\`
- Unity IL2CPP x64, Photon/Unity Cloud networking
- Deploy GBE emulator mode. The fake auth tickets should pass Photon validation.
- No original OnlineFix reference — we're on our own

**4. PEAK (AppID 2707030)**
- Location: `C:\Games\peak\steamapps\common\PEAK\`
- Unity Mono x64, Photon + EOS
- Deploy GBE emulator mode
- Original targets Xbox/GDK, so ignore that approach for Steam version

**5. Raft (AppID 648800)**
- Location: `C:\Games\raft\steamapps\common\Raft`
- Unity Mono x64, PlayFab auth
- Try GBE emulator mode first
- If PlayFab still rejects, may need the managed DLL replacement approach (replace PlayFab.dll like the original does)
- Original's replacement PlayFab.dll is at `other-ofme-games\raft\Raft_Data\Managed\PlayFab.dll`

**6. Payday 2 (AppID 218620)**
- Location: `C:\Games\payday2\steamapps\common\PAYDAY_2\`
- Custom Diesel engine, x64. Has EOSSDK for crossplay.
- Previous worker got version.dll proxy loading our DLL chain
- Try GBE emulator mode — avoids the Diesel integrity check problem entirely since we replace steam_api64.dll instead of hooking it

### Step 4: Update everything
- Update APPID_CACHE in `gui.py` for any games that now work
- Update README.md game status
- Push to GitHub

## Important Rules
- **ASCII only for OnlineFix.ini** — no UTF-8 BOM
- **steam_appid.txt = REAL AppID** (not 480)
- **DO NOT modify the 21 working game directories**
- Always check `onlinefix.log` after launch
- If GBE mode works for a game, document the exact config
- If a game still doesn't work with GBE, clean up patch files and document why

## Build Commands
```powershell
cd D:\ooo\decompiled\python_reconstruction

# Build our hook-mode DLLs (for reference, not needed for GBE)
python -I build_onlinefix.py
python -I build_winmm_proxy.py

# Build version.dll proxy
python -I build_version_proxy.py
```

## Success Criteria
For each game report:
1. Does it launch with GBE? (yes/no + error)
2. Can you reach multiplayer? (host/join/lobby)
3. Does the server-side auth pass? (no more 401/rejection)
4. Exact GBE config that worked
5. What changes needed in gui.py
