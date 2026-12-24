# Worker Task: Clean Re-patch 6 Games with Old/Broken Patches

## Context

Project: `D:\ooo\decompiled\python_reconstruction`
GitHub: https://github.com/zeyvu/OpenOnlinefix

We have 23 verified working games. These 6 games have OLD patches from previous sessions that are outdated or bugged. Your job is to **clean them all out** and **re-patch from scratch** using the current GUI tool, then verify multiplayer works on each one.

The tool is fully scan-based now — it auto-detects injection method, proxy DLL, engine type, DelayFakeAppId, DisableLLHooks, everything. Just point it at the game folder.

**DO NOT TOUCH THE 23 WORKING GAMES OR THEIR FILES.**

## The 6 Games

### 1. Barotrauma (AppID 602960)
- **Path**: `C:\Games\barotrauma\steamapps\common\Barotrauma`
- **Engine**: Custom (FarseerPhysics / Lidgren networking)
- **Old patch**: Hook mode (winmm + OnlineFix64 + steam_api64_o.dll proxy backup)
- **Old log showed**: Hooks loaded, relay connected, but MP never confirmed
- **What to do**: Clean ALL old patch files, re-patch fresh, test multiplayer (host a submarine, verify lobby)

### 2. Golf With Your Friends (AppID 431240)
- **Path**: `C:\Games\golfwithyourfriends\steamapps\common\Golf_With_Your_Friends`
- **Engine**: Unity (x64)
- **Old patch**: Hook mode (winmm + OnlineFix64), steam_api64.dll in Unity Plugins subfolder
- **Old log showed**: Full vtable patching working (matchmaking + P2P), AppID shows 480
- **What to do**: Clean old files, re-patch fresh, test multiplayer (host a game, verify lobby visible)

### 3. Terraria (AppID 105600)
- **Path**: `C:\Games\terraria\steamapps\common\Terraria`
- **Engine**: .NET/XNA (x86, uses steam_api.dll not steam_api64.dll)
- **Old patch**: Proxy mode (winmm + OnlineFix x86 + steam_api_o.dll backup)
- **Old log showed**: Proxy hooks running, ManualDispatch working
- **What to do**: Clean old files, re-patch fresh, test multiplayer (host world, verify friend can join)

### 4. Factorio (AppID 427520)
- **Path**: `C:\Games\factorio\steamapps\common\Factorio`
- **Engine**: Custom C++ engine
- **Old patch**: Hook mode files present (winmm + OnlineFix64 + ini + dlllist) but NEVER LAUNCHED — no log
- **What to do**: Clean old files, re-patch fresh, launch and test multiplayer

### 5. Meccha Chameleon (AppID 4704690)
- **Path**: `C:\Games\mecchachameleon\steamapps\common\MECCHA_CHAMELEON`
- **Engine**: Unknown (x64)
- **Old patch**: Has BOTH winmm.dll AND version.dll (suspicious — shouldn't have both), OnlineFix64, empty log
- **What to do**: Clean ALL old files (especially the duplicate proxy DLLs), re-patch fresh, test

### 6. Palworld (AppID 1623730)
- **Path**: `C:\Games\palworld\steamapps\common\Palworld`
- **Engine**: UE5 (Unreal Engine 5), EOS SDK, x64
- **Previous test**: Hook mode works, single player OK, Shift+Tab shows Spacewar. BUT multiplayer blocked by EOS server-side token validation.
- **What we know**: Needs DisableLLHooks=1 (LoadLibrary hooks crash during early loading). EOS proxy rename approach breaks SDK self-references (GetModuleHandle returns wrong module). EOS server rejects Spacewar tickets for MP.
- **What to do**: Re-patch fresh with current tool. Confirm single player still works. Try multiplayer again — if still blocked by EOS server auth, that's expected. Document the exact error and clean up if MP doesn't work.

## How to Patch Each Game

### Step 1: Clean old patch files
For each game, remove ALL of these if they exist:
- `winmm.dll` (our proxy)
- `version.dll` (our proxy)
- `dinput8.dll` (our proxy)
- `OnlineFix64.dll` / `OnlineFix.dll`
- `OnlineFix.ini`
- `dlllist.txt`
- `steam_appid.txt`
- `onlinefix.log`
- `winmm_proxy.log`
- `StubDRM64.dll`
- `SteamOverlay64.dll`
- `RelayClient64.dll`
- Restore any `_o.dll` backups: if `steam_api64_o.dll` exists, delete `steam_api64.dll` and rename `_o.dll` back. Same for `steam_api_o.dll`.

### Step 2: Re-patch with GUI
```powershell
cd D:\ooo\decompiled\python_reconstruction
python gui.py
```
1. Browse to game folder
2. Let it auto-detect (verify detection looks right)
3. Build
4. Deploy

### Step 3: Test
1. Launch the game
2. Check `onlinefix.log` in the game dir for errors
3. Verify Steam overlay (Shift+Tab) shows Spacewar
4. Try multiplayer: host a lobby/game, check if it's visible and joinable

## Alternative: Scanner + Manual

If you prefer to check detection before patching:
```python
import sys
sys.path.insert(0, r"D:\ooo\decompiled\python_reconstruction")
from gui import detect_injection_method
info = detect_injection_method(r"<exe_path>", r"<game_dir>")
for k, v in sorted(info.items()):
    print(f"  {k}: {v}")
```

## Critical Rules

- **OnlineFix.ini must be ASCII** — no UTF-8 BOM (EF BB BF bytes break Windows GetPrivateProfileIntA)
- **INI sections**: `[Main]` for RealAppId/FakeAppId, `[Misc]` for ForceProxy/DelayFakeAppId/DisableLLHooks/SpoofGetAppID
- **ForceProxy=1** for proxy mode, **ForceProxy=0** for hook mode
- **steam_appid.txt** = REAL AppID (the game's actual AppID, not 480)
- **DO NOT modify the 23 working game directories** — only work on these 6 games
- Always **clean before re-patching** — don't layer new files on old broken patches
- If a game is blocked by server-side auth, clean up patch files and document why

## Report Format

For each game report at the bottom of this file:
```
Game: <name>
AppID: <id>
Cleaned: yes/no (what was removed)
Scanner: method=<x> proxy=<x> arch=<x> delay=<x> ue4=<x> mono=<x> eos=<x> stub=<x>
Build: OK / FAIL
Deploy: OK / FAIL
Launch: OK / FAIL
Overlay: Spacewar shows / doesn't show
Multiplayer: WORKING (details) / BLOCKED (error) / NOT WORKING (error)
Log highlights: (key lines from onlinefix.log)
Status: WORKING / BLOCKED / NOT WORKING
```

## Priority Order

1. **Golf With Your Friends** — most likely to work (old log showed full vtable patching)
2. **Barotrauma** — hooks were loading fine
3. **Terraria** — proxy mode was running
4. **Factorio** — never tested, fresh start
5. **Meccha Chameleon** — unknown state, clean start
6. **Palworld** — SP works, MP likely blocked but re-verify

## Success Criteria

- All 6 games cleanly re-patched with current tool
- Each one tested for multiplayer
- Working games documented with exact config
- Blocked/broken games cleaned up with reason documented
- Results written at the bottom of this file
- Do NOT update README.md or push to GitHub — I'll do that
