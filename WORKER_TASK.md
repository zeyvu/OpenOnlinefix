# Worker Task R31 — Re-patch Raft + fix broken games with fresh build

## DO NOT MODIFY: gui.py, README.md, build_eac_bypass.py, build_eos_proxy.py

## Context
Several games were patched with an OLD build that had a critical Goldberg false-detection
bug (export count >500 instead of size >2MB). These games entered PROXY mode (only 8 hooks)
instead of HOOK mode (32+ hooks). We need to rebuild and redeploy.

**Raft is the PRIORITY** — the user specifically wants this fixed. It uses PlayFab for
multiplayer backend, and the current patch is in proxy mode instead of hook mode.

## Step 0: Pull latest and rebuild
```
cd D:\ooo\decompiled\python_reconstruction
git pull origin main
python build_onlinefix.py
python build_onlinefix.py --x86
```

Verify the new build has the fix:
- Check build_onlinefix.py around line 2699 for `SizeOfImage > 2 * 1024 * 1024`
- NOT `NumberOfNames > 500`

## Step 1: Fix Raft (PRIORITY)

Game dir: `C:\Games\raft\steamapps\common\Raft`

Raft info:
- Unity Mono game (MonoBleedingEdge), x64
- steam_api64.dll = 319KB REAL VALVE (1064 exports) — should be HOOK mode
- Uses PlayFab for multiplayer backend
- AppID: 648800
- Current patch log shows "Proxy mode: 8 callback hooks" — WRONG, needs hook mode

Steps:
1. Kill Raft.exe if running: `taskkill /f /im Raft.exe 2>nul`
2. Backup current OnlineFix64.dll: `copy OnlineFix64.dll OnlineFix64.dll.old`
3. Copy fresh `build\OnlineFix64.dll` to game root
4. Copy fresh `build\winmm_x64.dll` as `winmm.dll` to game root
5. Ensure dlllist.txt contains `OnlineFix64.dll`
6. Ensure steam_appid.txt contains `480`
7. Ensure OnlineFix.ini has:
   ```ini
   [Main]
   RealAppId=648800
   FakeAppId=480
   ```
8. Launch Raft.exe
9. Check onlinefix.log — it MUST show:
   - `REAL VALVE` (not Goldberg)
   - `Hook mode` (not Proxy mode)
   - `32 hooks` (not 8)
10. Check if game reaches main menu and can create/join lobbies

## Step 2: Check other games that may need re-patching

For each game below, check the existing onlinefix.log. If it says "Proxy mode" or
"Goldberg" for a game with REAL VALVE steam_api DLL, re-deploy with fresh build.

Games to check (all in C:\Games\<name>\steamapps\common\):
- barotrauma
- factorio
- theforest
- valheim
- projectzomboid
- stickfight
- teardown
- cuphead
- movingout2
- plateup
- meccachameleon

For each:
1. Check existing onlinefix.log for mode (hook vs proxy)
2. If proxy mode on a REAL VALVE DLL → redeploy fresh OnlineFix DLLs
3. If hook mode → skip, already working
4. Report which games were fixed

## Step 3: Document results

Create or update `docs/R31_RESULTS.md` with:
- Raft: hook mode working? Can create lobby?
- Each re-patched game: before (proxy) vs after (hook)
- Any games that have new issues

## For each game, report:
- Mode: hook or proxy (and was it changed?)
- Steam API: Real Valve or Goldberg? File size?
- Can it reach main menu?
- Can it create/join a lobby?
- Any errors in onlinefix.log?

Push when done.
