# Worker Task Brief — Round 8

## Context
Round 7 complete. Two new bugs found during game testing:

1. **The Forest** — Shows "need to run Steam" even though Steam IS running. Root cause: in Goldberg mode we skip ALL flat API hooks including `SteamAPI_RestartAppIfNecessary`. Goldberg's implementation returns true (restart needed) instead of false. Our hook returns false (no restart needed). Need to hook RestartAppIfNecessary even in Goldberg mode.

2. **Core Keeper** — Stuck on loading screen. Root cause: `System.Native.dll` is missing from the game install. This is a .NET native runtime library needed by Unity 6 (.NET Core). Without it, `System.IO.File.Exists`, `System.Guid.NewGuid`, etc. crash. The game can't get past the loading screen.

**What works:**
- Lethal Company: **MP CONFIRMED** — public lobby, another player joined
- Overcooked (x86): 23-line clean log, Goldberg, 2 hooks
- Terraria (x86): 29-line clean log, Goldberg, 6 hooks

## RULES
- Do NOT modify `gui.py` — coordinator owns it
- Do NOT modify `README.md` — coordinator owns it
- Always read a file before editing it
- Commit each task separately with prefix `R8-Task N:`
- Push all commits at the end

## Tasks

### Task 1: Fix RestartAppIfNecessary in Goldberg Mode
**File to modify: `build_onlinefix.py`** (coordinator grants permission for THIS specific fix)

In the `hook_steam_api()` function, the Goldberg/proxy mode path (around line 2595) skips all flat API hooks and only hooks callbacks. But `SteamAPI_RestartAppIfNecessary` MUST be hooked even in Goldberg mode because Goldberg returns `true` (restart needed) which causes The Forest to show "run Steam first".

Fix: In the Goldberg/proxy mode block (after `if (is_proxy_mode() || is_goldberg_api)`), add a hook for `SteamAPI_RestartAppIfNecessary` BEFORE the callback hooks. Our `hooked_RestartAppIfNecessary` returns `false` (no restart needed).

Look at the existing TRY_HOOK for RestartAppIfNecessary in the hook mode block below — do the same thing in the Goldberg block. The global variables `g_restart_orig`, `g_restart_func`, and `hooked_RestartAppIfNecessary` already exist.

Test: Deploy to The Forest (`C:\Games\theforest\steamapps\common\The_Forest\`) and launch. Should no longer show "run Steam" error.

### Task 2: Fix Core Keeper System.Native
Core Keeper uses Unity 6000.0 (Unity 6) with .NET Core runtime. It needs `System.Native.dll` which is missing.

Steps:
1. Check if `System.Native.dll` exists in another Unity 6 game or in the Unity install
2. If not found anywhere, check if Core Keeper's `CoreKeeper_Data/Managed/` has other `System.*` .NET Core DLLs that suggest what version is needed
3. Try to find `System.Native.dll` online or build it from .NET runtime sources
4. If found, copy it to Core Keeper's directory (try `CoreKeeper_Data/Plugins/x86_64/` or the game root)
5. Test: deploy our patch and launch, check if loading screen progresses
6. Document findings

Game path: `C:\Games\corekeeper\steamapps\common\Core_Keeper\`

### Task 3: Deploy and Test Photon Auth Bypass on R.E.P.O
You built `build_photon_auth_bypass.py` in Round 7. Now deploy and test it:

1. Build the PhotonAuthBypass DLL
2. Deploy to R.E.P.O (`C:\Games\repo\steamapps\common\REPO\`)
3. Launch game briefly (15s)
4. Check logs — did it intercept Photon auth? Did CustomAuthenticationFailed go away?
5. Document results in `docs/PHOTON_AUTH_BYPASS.md`

### Task 4: Deploy and Test Unity Auth Proxy on Phasmophobia
You deployed winhttp.dll in Round 7 but may not have launched the game. Test it now:

1. Verify winhttp.dll is in Phasmophobia directory
2. Launch Phasmophobia briefly (15s)
3. Check `unity_auth_proxy.log` and Player.log
4. Did it intercept Unity auth requests? Did the game get further?
5. Update `docs/UNITY_AUTH_BYPASS.md` with results

Game path: `C:\Games\phasmophobia\steamapps\common\Phasmophobia\`

### Task 5: Scan Game Installs for Missing Files
Create a simple script `check_game_health.py` that scans a game directory and reports:
1. Missing DLLs that the EXE imports (use PE import table)
2. Whether steam_api/steam_api64 is present (original or Goldberg)
3. Whether our patch files are deployed and up to date
4. Whether OnlineFix.ini exists and has correct AppID
5. Any `.dll.dll` files or other corruption signs

Test on Core Keeper and The Forest.

### Task 6: Push to GitHub
Commit all tasks and push. Update `WORKER_STATUS.md` with Round 8 results.
