# Worker Round 12 Task Brief

## Context
Project: `D:\ooo\decompiled\python_reconstruction`
GitHub: https://github.com/zeyvu/OpenOnlinefix

### R11 Results
- All games redeployed with latest DLLs (short-jump trampolines)
- Ravenswatch relay fixed (was missing RelayClient64.dll)
- PEAK fully patched (Photon + EOS)
- RoR2 and DRG analyzed

### Current Blockers (server-side auth rejection)
- Raft: PlayFab LoginWithSteam rejects Goldberg ticket
- R.E.P.O: Photon CustomAuth rejects Goldberg ticket
- Phasmophobia: Unity Cloud auth rejects Goldberg ticket
- RoR2: PlayFab + EOS auth — same pattern

### Games That Should Work (need testing)
- Deep Rock Galactic: UE4, pure Steam, Goldberg already deployed
- Overcooked 2: x86, 6 hooks, fresh DLL deployed
- Terraria: x86, 10 hooks, fresh DLL deployed
- Bread & Fred: EOS proxy, fresh DLL with short-jmp
- Defilade: Already confirmed working (relay connected, lobby data flowing)

### New Games Being Downloaded
- Dome Keeper, Barotrauma, Grounded, Crawl (not ready yet)

---

## Task 1: Build PlayFab anonymous auth bypass

The core problem: Raft, Valheim, RoR2 all use `LoginWithSteam` which sends a Goldberg auth ticket to PlayFab servers — rejected. OnlineFix solves this with managed code injection.

Build a managed C# DLL that hooks PlayFab's `LoginWithSteam` and redirects to `LoginWithCustomID`:

1. Read `build_playfab_bypass.py` if it exists (worker built a skeleton in R2)
2. The bypass should:
   - Hook `PlayFabClientAPI.LoginWithSteam` in managed code
   - Redirect to `PlayFabClientAPI.LoginWithCustomID` using a device-unique ID
   - OR hook the HTTP request layer to modify the auth payload
3. This is a MANAGED (.NET) DLL — PlayFab.dll is managed, so the bypass must be too
4. Use Mono injection: our winmm proxy loads native DLL, native DLL injects managed assembly

**Reference**: Check `docs/PLAYFAB_BYPASS.md` and `other-ofme-games/` for how OnlineFix handles PlayFab games

**Files**: `build_playfab_bypass.py` (update or create)
**Output**: `build/PlayFabBypass.dll` (managed) + native loader integration

## Task 2: Analyze Deep Rock Galactic reference patch

The original OnlineFix patch for DRG is at `other-ofme-games/deeprockgalactic/`:
- `Engine/Binaries/ThirdParty/Steamworks/Steamv151/Win64/` — Goldberg + OnlineFix64.dll (11.9MB!) + OnlineFix.ini
- `OnlineFix.json` — launcher config with ModIO API key
- `ModIOAuth.exe` — mod.io authentication tool

1. Compare reference OnlineFix64.dll (11.9MB) exports with our DLL (253KB)
2. Check if reference DLL has extra functionality we're missing
3. Check what `ModIOAuth.exe` does — DRG uses mod.io for mods
4. Document: does DRG MP work with just Goldberg + our patch, or does it need the mod.io stuff?
5. Our patch is at `FSD/Binaries/Win64/` — reference is at `Engine/...`. Check which location the game actually loads from

**Output**: `docs/DRG_ANALYSIS.md`

## Task 3: Test and fix Bread & Fred with short-jump trampolines

Previous state: 12 hooks + 22 SKIPPED. With short-jmp trampolines, more should work now.

1. Check the fresh `onlinefix.log` in Bread & Fred (DLL was redeployed in R11)
2. If game hasn't been run yet, document current hook count expectations
3. Check EOS proxy status — was deployed earlier
4. Document: what's needed for Bread & Fred MP to work?

## Task 4: Check new downloaded games (if available)

For each new game found in `C:\Games\`:
- `crawl`, `domekeeper`, `riskofrain2` (already analyzed), `deeprockgalactic` (already analyzed), `barotrauma`, `grounded`

For each NEW one:
1. Determine engine, architecture, networking type
2. Deploy our patch (winmm.dll + OnlineFix64.dll + dlllist.txt + OnlineFix.ini)
3. Look up Steam AppID
4. Document findings

## Task 5: Commit and push

1. Update WORKER_STATUS.md
2. Update README.md with any new game status changes
3. `git pull --rebase origin main && git push`

---

## Rules
- Do NOT modify `gui.py` — coordinator only
- Do NOT auto-launch games — let user click Play
- Write status to `WORKER_STATUS.md` after each task
- Pull before push: `git pull --rebase origin main`
- Commit message format: `R12-Task N: description`
