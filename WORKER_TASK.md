# Worker Task Brief — Round 6

## Context
Coordinator fixed two critical bugs and improved the codebase:
- **x86 DllMain crash**: `CreateDirectoryA` crashes during DLL_PROCESS_ATTACH on x86. Fixed by deferring `init_stats_paths()` to lazy init. Overcooked 2 now gets 23 hooks (was 5).
- **IL2CPP/Goldberg crash**: Added Goldberg auto-detection (>500 exports) in `hook_steam_api()`. When Goldberg is the steam_api DLL, skip flat API hooks and only hook callbacks. Phasmophobia no longer crashes (exits on Unity Cloud auth failure — server-side, not our patch).
- **Log spam fixed**: LoadLibrary and relay control logging suppressed after first 10 occurrences.
- **GUI improved**: Goldberg and IL2CPP auto-detection added to GUI.
- **Bodycam analyzed**: Reference patch uses custom .ofme packer, 746-export EOS replacement, launcher EAC bypass.

Latest commit: `87864a0` on main.

## Rules
- Do NOT modify `build_onlinefix.py` — coordinator is working on it
- Do NOT modify `gui.py` — coordinator may be editing it
- Write progress to `WORKER_STATUS.md` after each task
- Commit and push after each task

## Tasks

### Task 1: Update GAME_RESULTS.md with coordinator fixes
Update `docs/GAME_RESULTS.md`:
- **Phasmophobia**: Change from "Crashes" to "Hooks work". Notes: "Goldberg auto-detected (steam_api64.dll has 690+ exports), 6 callback hooks only, game launches but Unity Cloud Authentication rejects Goldberg tickets (server-side issue, not our patch). No crash."
- **Overcooked 2**: Change from "5 hooks (x86 DLL init issue)" to "23 hooks, 0 skipped, game runs". Notes: "Fixed x86 DllMain crash — init_stats_paths deferred to lazy init"
- Update the summary counts accordingly

### Task 2: Expand EOS proxy to 746 exports
Our `build_eos_proxy.py` only generates ~20 EOS exports. The Bodycam reference patch has **746 exports**.
- Read the EOS SDK export list from `eos_exports.txt` (already in repo)
- If that file is incomplete, extract exports from a real EOSSDK-Win64-Shipping.dll (check `C:/Games/bodycam/steamapps/common/Bodycam/Engine/Binaries/Win64/EOSSDK-Win64-Shipping.of` or our reference at `other-ofme-games/bodycam/Engine/Binaries/Win64/EOSSDK-Win64-Shipping.of`)
- Update `build_eos_proxy.py` to generate ALL exports as passthrough trampolines (jmp to original `_o.dll`), intercepting only the auth-related functions (EOS_Platform_Create, EOS_Auth_Login, EOS_Connect_Login, EOS_AntiCheatClient_*)
- Test that it compiles for x64

### Task 3: Build Unity Cloud auth bypass skeleton
Create `build_unity_auth_proxy.py` — a new builder for games using Unity Authentication Service (like Phasmophobia).
- Unity Auth flow: game calls `UnityServices.InitializeAsync()` → tries Steam sign-in → server validates ticket → fails with Goldberg
- Approach: Create a native proxy DLL that intercepts Unity's HTTP auth requests
- The proxy should:
  - Hook `winhttp.dll` or `wininet.dll` to intercept HTTPS requests to `*.services.api.unity.com`
  - Return fake successful auth responses with a generated player ID
  - Or alternatively, generate a `com.unity.services.authentication` config that uses anonymous auth
- This is a SKELETON — does not need to fully work, just compile and have the right structure
- Document the approach in `docs/UNITY_AUTH_BYPASS.md`

### Task 4: Create automated batch test script
Create `test_all_games.py` — builds DLLs, deploys to all games, launches each briefly, checks logs.
- Reads game list from a config (games.json or the KNOWN_GAMES dict)
- For each game:
  1. Build the correct architecture DLL
  2. Deploy using deploy_game.py
  3. Launch the game EXE
  4. Wait 10 seconds
  5. Read onlinefix.log
  6. Check for: "Init complete", hook count, any "ACCESS_VIOLATION" or crash markers
  7. Kill the game process
  8. Report results
- Output a summary table
- Add `--dry-run` flag to just show what would happen

### Task 5: Improve deploy_game.py with auto-cleanup
Add to `deploy_game.py`:
- `--clean` mode: Remove all OnlineFix patch files from a game directory (restore to vanilla)
  - Remove: winmm.dll, OnlineFix64.dll, OnlineFix.dll, dlllist.txt, OnlineFix.ini, RelayClient64.dll, onlinefix.log
  - Restore: steam_api64_o.dll → steam_api64.dll, EOSSDK-Win64-Shipping_o.dll → EOSSDK-Win64-Shipping.dll
- `--kill` flag: Kill the game process before deploying (by exe name from path)
- `--log` flag: After deploy, show the last 20 lines of onlinefix.log
- `--all` flag: Deploy to ALL known games at once (reads from games database)

### Task 6: Push to GitHub and update README
- Commit each task separately with descriptive messages
- Update README.md game status table with Phasmophobia and Overcooked 2 fixes
- Add new tools (test_all_games.py, build_unity_auth_proxy.py) to README
- Final push
