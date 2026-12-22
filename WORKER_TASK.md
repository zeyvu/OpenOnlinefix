# Worker Agent — Round 5 Tasks

Coordinator is fixing x86 crash and IL2CPP crash in build_onlinefix.py. You handle documentation, scanning, and deployment improvements.

## TASK 1: Scan ALL reference patches — comparison table

Scan every folder in `D:/ooo/decompiled/python_reconstruction/other-ofme-games/` and create a comparison document.

For each game's reference patch:
1. List ALL files with sizes
2. Check OnlineFix.ini — what keys are set?
3. Check if OnlineFix64.dll size is "normal" (~250KB) or "large" (>1MB) — large means custom embedded logic
4. Check for steam_settings/ folder (Goldberg config)
5. Check for any .of backup files
6. Check for EOS proxy, PlayFab files, or other third-party bypasses
7. Note anything unusual

Output: `docs/REFERENCE_PATCH_COMPARISON.md` — a table comparing ALL reference patches side by side.

## TASK 2: Create steam_settings templates

For games using Goldberg (most of ours), create proper `steam_settings/` configuration templates.

Create `templates/steam_settings/` with:
- `steam_appid.txt` (placeholder)
- `account_name.txt` with "OnlineFix_User"
- `language.txt` with "english"
- `configs.app.ini` — standard app config
- `configs.user.ini` — standard user config

Then check each reference patch for custom steam_settings and document what games need special configs.

## TASK 3: Improve deploy_game.py

The deploy script from Round 3 needs improvements:
1. Add `--scan` mode that just analyzes a game without deploying
2. Add `--restore` mode that removes our patch and restores originals
3. Add `--status` mode that checks if a game is already patched and shows the log
4. Add support for x86 games (detect and use x86 DLLs)
5. Add steam_settings/ deployment for Goldberg games
6. Add EOS proxy deployment for EOS games

Test the script's `--scan` mode on at least 3 installed games.

## TASK 4: Document all game results

Create `docs/GAME_RESULTS.md` with a comprehensive table:

| Game | Engine | Arch | Mode | Third-Party | Hooks | Status | Issues |
|------|--------|------|------|-------------|-------|--------|--------|

Include ALL games we've ever tested (Teardown, Terraria, How to Fish, Bread & Fred, Bodycam, Lethal Company, R.E.P.O, Ravenswatch, RV There Yet, The Forest, Overcooked 2, Core Keeper, Phasmophobia, Defilade, Gamble With Friends, Necesse) with current status.

## TASK 5: Add GDK stub support

PEAK uses Xbox GDK (from reference patch analysis). Create:
1. Read `docs/REFERENCE_PATCH_ANALYSIS.md` for PEAK/GDK info
2. Document what GDK functions are needed
3. Create `docs/GDK_BYPASS.md` with the approach
4. Create a skeleton `build_gdk_proxy.py` (similar structure to build_eos_proxy.py)

## TASK 6: Commit and push

After all tasks:
1. `git add -A`
2. Check nothing sensitive
3. `git commit -m "Round 5: Reference comparison, steam_settings, deploy improvements, game results doc, GDK stubs"`
4. `git push origin main`

## RULES:
1. Write progress to `WORKER_STATUS.md` after EACH task
2. Git commit after each task
3. Use `python -I` for scripts
4. Do NOT modify build_onlinefix.py — coordinator is fixing that
5. Do NOT modify gui.py — coordinator may be editing it
