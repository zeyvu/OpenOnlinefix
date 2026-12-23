# Worker Task R32 — Bodycam EOS testing + documentation

## DO NOT MODIFY: gui.py, build_onlinefix.py, build_eos_proxy.py, build_eac_bypass.py

## ⚠️ CRITICAL RULE: DO NOT RE-PATCH WORKING GAMES
R31 broke 6 games by re-patching them. NEVER touch a game that is already working.
Only work on games explicitly listed in this task.

## Context
We rebuilt the EOS proxy DLL (build_eos_proxy.py) to do REAL DeviceId login instead
of faking it. The updated proxy (253KB) is deployed to Bodycam and Rust. We need to
test if Bodycam actually works now (the user saw "Connection to Steam FAILED" before
the fix). We also need documentation for each bypass technique.

The user is currently reinstalling Cuphead, Valheim, Stick Fight, and Teardown.
DO NOT touch those games or any other games on the working list.

## Step 1: Test Bodycam with updated EOS proxy

Game dir: `C:\Games\bodycam\steamapps\common\Bodycam`

1. Make sure Steam is running
2. Launch Bodycam.exe (the patched launcher stub)
3. Check `eos_proxy.log` in `Bodycam\Binaries\Win64\` — look for:
   - "DeviceId created" or "DuplicateNotAllowed" (both OK)
   - "DeviceId login SUCCESS" ← this is the key line
   - If you see "DeviceId login FAILED" → note the error code
4. Check `onlinefix.log` for Steam hook status
5. Does the game get past the 99% loading screen?
6. Does it still show "Connection to Steam FAILED"?
7. Screenshot or log everything

## Step 2: Test Rust with updated EOS proxy

Game dir: `C:\Games\rust\steamapps\common\Rust`

1. Make sure Steam is running
2. Launch RustClient.exe directly (or via Rust.exe if EAC bypass is deployed)
3. Check eos_proxy.log
4. Does the game reach the main menu?
5. Note any errors

## Step 3: Document EOS bypass technique

Create `docs/EOS_BYPASS_TECHNIQUE.md` with:
- How the EOS proxy works (load real SDK, intercept specific functions, forward rest)
- The DeviceId login flow (CreateDeviceId → Login with Type=11 → CreateUser if needed)
- Which functions are intercepted vs forwarded
- How anti-cheat is stubbed (fake handles for GetAntiCheatClientInterface etc)
- Configuration: [EOSAuthWrapper] DeviceIdAuth=1 in OnlineFix.ini

## Step 4: Check Raft status

Game dir: `C:\Games\raft\steamapps\common\Raft`

Raft was re-patched by R31 into hook mode (32 hooks). Just verify:
1. Launch Raft.exe with Steam running
2. Does it reach the main menu?
3. Can you click "New World" or "Load World"?
4. Check onlinefix.log for any errors
5. DO NOT re-deploy anything — just test and report

## Deliverables
- `docs/EOS_BYPASS_TECHNIQUE.md` — new documentation
- `docs/R32_RESULTS.md` — test results for Bodycam, Rust, Raft
- Push when done

## For each game tested, report honestly:
- Does it launch? Does it reach main menu?
- Any error messages on screen?
- Any errors in logs?
- "Process is running" does NOT mean "game works"
