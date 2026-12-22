# Worker Round 14 Task Brief

## Context
Project: `D:\ooo\decompiled\python_reconstruction`
GitHub: https://github.com/zeyvu/OpenOnlinefix

### Current State
- 30+ games installed in `C:\Games\`
- GUI auto-patcher is fully scan-based (detects engine, arch, SDKs from files)
- R13 patched Castle Crashers, Noita, Satisfactory, Human Fall Flat, DRG fix
- Multiplayer confirmed: Lethal Company, The Forest (Steam P2P works)
- Relay connected=0 is expected (no relay server) — Steam P2P games work without it

### Key Blockers
- PlayFab auth rejects Goldberg tickets (Raft, Valheim, RoR2, Grounded)
- Photon CustomAuth rejects Goldberg tickets (R.E.P.O, Phasmophobia)
- Core Keeper: System.Native ReadDirR still has NullRefs

---

## Task 1: Build a local relay server

Games using Steam Networking Sockets need a relay. Build a simple TCP relay server in Python:
1. Create `tools/relay_server.py` — a TCP server on port 1337
2. Protocol: 1-byte type + 4-byte length + payload (match RelayClient format in `build_relay_client.py`)
3. Message types: 0x01=register(steamid+appid), 0x02=heartbeat, 0x03=p2p_data, 0x04=control_msg
4. Server routes P2P packets between clients registered with same AppID
5. Control messages: lobby creation, lobby listing, lobby join
6. Test with `python tools/relay_server.py` — should accept connections on 127.0.0.1:1337

## Task 2: Improve OnlineFix DLL logging

The `onlinefix.log` is too verbose (thousands of GPA tick lines). Fix `build_onlinefix.py`:
1. The `vlog` macro should be completely silent in release builds (it already is with `RELEASE_BUILD`)
2. Add `RELEASE_BUILD` define to the build command if not already there
3. Keep `dlog` for important messages (hook installed, Goldberg detected, etc.)
4. Suppress repeated `LoadLibraryW` / `LoadLibraryExW` log lines after first 20
5. Suppress `RunCallbacks tick` after first 10
6. Rebuild both x64 and x86

## Task 3: Check all game logs and fix issues

For every game in `C:\Games\*`, check `onlinefix.log` if it exists:
1. List which games have logs and summarize key info (hooks installed, errors, Goldberg detected)
2. For games with errors or crashes, document the issue
3. For games with 0 hooks or missing DLLs, redeploy
4. Create `docs/GAME_STATUS.md` with a table: Game | Engine | Arch | Hooks | Status | Notes

## Task 4: Improve hook compatibility

Some games skip hooks because functions are too small. Check `build_onlinefix.py`:
1. Verify short-jump trampoline fallback works for both x64 and x86
2. Add a `fn_size_estimate` function that disassembles first bytes to find function boundaries
3. For functions smaller than 6 bytes (x86) or 14 bytes (x64), try the 2-byte short-jmp approach
4. Count and log: "X hooks installed, Y skipped (too small), Z via short-jmp trampoline"

## Task 5: PlayFab managed code bypass (continued from R12)

Raft/Valheim/RoR2/Grounded use PlayFab LoginWithSteam — Goldberg ticket is rejected.
1. Use `python -c "import clr; ..."` or manual PE parsing to list PlayFab.dll exports
2. Find `LoginWithSteam` and `LoginWithCustomID` method signatures
3. Research: Harmony patching (inject managed DLL via Mono) to redirect LoginWithSteam -> LoginWithCustomID
4. If Harmony approach works, create `build_playfab_bypass.py`
5. Document in `docs/PLAYFAB_BYPASS.md`

## Task 6: Commit and push

1. Update WORKER_STATUS.md
2. Update README.md game count and status
3. `git pull --rebase origin main && git push`

---

## Rules
- Do NOT modify `gui.py` — coordinator only
- Do NOT auto-launch games
- Write status to `WORKER_STATUS.md` after each task
- Pull before push: `git pull --rebase origin main`
- Commit message format: `R14-Task N: description`
