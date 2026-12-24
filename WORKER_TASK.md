# WORKER TASK: Fix Terraria + Factorio Multiplayer

## Context
Project: `D:\ooo\decompiled\python_reconstruction`
GitHub: https://github.com/zeyvu/OpenOnlinefix

Steam multiplayer patch system. Hooks Steam API vtables, spoofs AppID to Spacewar (480) for multiplayer. 21 games already working.

**DO NOT TOUCH THE 21 WORKING GAMES OR THEIR FILES.**

Build DLLs: `D:\ooo\decompiled\python_reconstruction\build\`
Key DLLs: `OnlineFix64.dll` / `OnlineFix.dll` (x86), `winmm_x64.dll` / `winmm_x86.dll`, `StubDRM64.dll`, `EOSSDK-Win64-Shipping.dll` (EOS proxy), `steamapi_proxy_x64.dll` / `steamapi_proxy_x86.dll`

## General rules
- OnlineFix.ini must be **ASCII (no UTF-8 BOM!)** — `[System.IO.File]::WriteAllText($path, $content, [System.Text.Encoding]::ASCII)`
- `steam_appid.txt` = **REAL AppID** (not 480)
- Hook mode: `ForceProxy=0` / Proxy mode: `ForceProxy=1`
- INI sections: `[Main]` for RealAppId/FakeAppId, `[Misc]` for ForceProxy/DelayFakeAppId
- Always check `onlinefix.log` after launch
- If the game doesn't open or crashes, check the game's own crash log too

## GAME 1: Terraria (PRIORITY — x86 game)

**Location:** `C:\Games\terraria\steamapps\common\Terraria`
**AppID:** 105600
**Architecture:** x86 (.NET/XNA game)
**Steam API:** `steam_api.dll` (265,064 bytes original, backed up as `steam_api_o.dll`)
**Current state:** Worker previously deployed hook+proxy combo (winmm.dll + steam_api proxy + ForceProxy=1 + DisableGPAHook=1 + DisableLLHooks=1). Claims it works but NOT VERIFIED by user.

**What you need to do:**
1. The game already has patch files deployed. Launch it and see if it actually opens and runs.
2. Check if it shows as Spacewar in Steam (this is what we need for MP).
3. If it crashes, read `onlinefix.log` and the game's crash log.
4. If the current approach doesn't work, try different configs:
   - Try hook-only mode (remove steam_api proxy, ForceProxy=0)
   - Try proxy-only mode (remove winmm.dll, ForceProxy=1)
   - Try with DisableGPAHook=0 and DisableLLHooks=0
5. IMPORTANT: Terraria uses `steamnetworkingsockets.dll` for networking — make sure our hooks don't break that.
6. Terraria is x86 (.NET), so use x86 DLLs: `winmm_x86.dll`, `OnlineFix.dll` (not OnlineFix64.dll)

**Key files to check:**
- `steam_api.dll` — currently our proxy (284,160 bytes)
- `steam_api_o.dll` — original backup (265,064 bytes)
- `winmm.dll` — our hook loader (154,624 bytes)
- `OnlineFix.dll` — x86 hooks (190,976 bytes)
- `OnlineFix.ini` — config (ForceProxy=1, DisableGPAHook=1, DisableLLHooks=1)
- `dlllist.txt` — SteamOverlay.dll, OnlineFix.dll, RelayClient.dll

**To rebuild x86 DLLs:**
```powershell
cd D:\ooo\decompiled\python_reconstruction
python -I build_winmm_proxy.py --x86
python -I build_onlinefix.py --x86
python -I build_steamapi_proxy.py --source "C:\Games\terraria\steamapps\common\Terraria\steam_api_o.dll" --x86
```

---

## GAME 2: Factorio

**Location:** `C:\Games\factorio\steamapps\common\Factorio`
**AppID:** 427520
**Architecture:** x64 (custom engine)
**Current state:** Worker deployed hook mode (winmm.dll + OnlineFix64.dll). Claims it works but NOT VERIFIED by user. ForceProxy=0, Relay disabled.

**What you need to do:**
1. The game already has patch files deployed. Launch it and see if it opens.
2. Check if it shows as Spacewar in Steam.
3. The EXE is likely in `bin/x64/factorio.exe` (Factorio uses a subfolder structure). Make sure our winmm.dll is next to the actual EXE, not in root.
4. If it crashes, read `onlinefix.log`.
5. Factorio has its own multiplayer system (direct IP connect + Steam matchmaking). Test if the game's multiplayer menu works.
6. Previous session said "network issues (ticket verification)" — the game may validate Steam auth tickets server-side. If the lobby/join fails, check if it's client-side or server-side auth rejection.

**Key files:**
- `winmm.dll` — our hook loader (in root, may need to be next to exe)
- `OnlineFix64.dll` — hooks
- `OnlineFix.ini` — config (ForceProxy=0, all hooks enabled)
- `dlllist.txt` — DLL load list

**To rebuild x64 DLLs:**
```powershell
cd D:\ooo\decompiled\python_reconstruction
python -I build_winmm_proxy.py
python -I build_onlinefix.py
```

---

## SUCCESS CRITERIA

For each game, report:
1. **Does it launch?** (yes/no, with error if no)
2. **Does it show as Spacewar in Steam?** (check Steam friend list / overlay)
3. **Can you reach multiplayer menu?** (host/join)
4. **What config worked?** (exact OnlineFix.ini content)
5. **What was the issue if it failed?** (client crash, server auth rejection, hook failure, etc.)

**If a game doesn't work:** Clean up all patch files so it goes back to its original state. Report what you tried and why it failed.

**If a game works:** Leave the patch files in place and report the exact configuration.

## DO NOT
- Touch any of the 21 working game directories
- Modify build_onlinefix.py, build_winmm_proxy.py, gui.py, or any build scripts
- Push to GitHub
- Install new games
