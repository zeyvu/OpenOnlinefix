# Worker Round 10 Task Brief

## Context
Project: `D:\ooo\decompiled\python_reconstruction`
GitHub: https://github.com/zeyvu/OpenOnlinefix

### Latest Progress
- The Forest MP CONFIRMED — fix was CSteamworks.dll hook (game calls RestartAppIfNecessary through native wrapper, not steam_api64 directly)
- Lethal Company MP confirmed earlier
- 9 games with confirmed MP, 6 games that launch/hook but need fixes
- Core Keeper still crashes (ReadDirR struct alignment in System.Native.dll)
- Many games skip hooks ("function too small for 14-byte hook") — Raft has 1 hooked / 16 skipped, Valheim same

### New Games Discovered (all installed)
- **Raft** (`C:\Games\raft`) — Unity Mono, PlayFab Party networking, already patched (hook mode), 16 skipped hooks
- **Valheim** (`C:\Games\valheim`) — Unity Mono, PlayFab Party + Xbox GDK, `Splatform.Steam.dll`, already patched, 16 skipped hooks
- **PEAK** (`C:\Games\peak`) — Unity Mono, Photon PUN + EOS SDK

---

## Task 1: Fix "function too small" hook skips with short-jump trampolines

**Problem**: Many games (Raft, Valheim, etc.) have steam_api64.dll functions that are only 1-6 bytes long (jmp stubs). Our ihook needs 14 bytes (x64) but these functions are too small.

**Solution**: Implement a 2-byte short-jump trampoline approach:
1. For functions smaller than HOOK_SIZE (14 bytes), check if there's a code cave nearby (within 127 bytes)
2. If the function is a simple `jmp` or `call` stub (1-6 bytes), we can use a 2-byte relative jump (`EB xx`) to redirect to a nearby code cave that has our full 14-byte hook
3. Alternative: use `INT3` padding after the function as the code cave
4. The minimum hookable size should be 2 bytes (short jump), not 14

**Files**: `build_onlinefix.py` — modify `fn_size_ok()` and `ihook()` functions
**Test**: Rebuild and check that Raft/Valheim log shows more hooks installed instead of "SKIPPED"

## Task 2: Fix Core Keeper ReadDirR DirectoryEntry struct

**Problem**: `SystemNative_ReadDirR` returns DirectoryEntry in wrong format, causing NullReferenceException in `FileSystemEntry.Initialize`. 4 NullRefs remain during CloudSyncDown and mod file enumeration.

**Expected struct layout** (from .NET runtime source):
```c
struct DirectoryEntry {
    char* Name;        // 8 bytes (pointer to name string)
    int32_t NameLength; // 4 bytes
    int32_t InodeType;  // 4 bytes (DT_DIR=4, DT_REG=8, DT_LNK=10, DT_UNKNOWN=0)
};
```

**Key issues to investigate**:
- Alignment/padding between fields
- Whether Name should be a pointer into the buffer or a pointer to a separately allocated string
- Whether the buffer parameter is used to store the struct, or just the name
- Check .NET 8 / .NET 9 runtime source for `Interop.Sys.ReadDirR` and `FileSystemEntry` to get exact struct

**Files**: `build_system_native.py`
**Test**: Deploy to `C:\Games\corekeeper\steamapps\common\Core_Keeper\` (both root and `CoreKeeper_Data/Plugins/x86_64/`). Game should load past the menu without NullRefs.

## Task 3: Deploy and test Raft with improved hooks

**Prerequisites**: Task 1 complete (short-jump trampolines)

1. Rebuild OnlineFix64.dll with the improved hook system
2. Deploy to `C:\Games\raft\steamapps\common\Raft\`
3. Delete old `onlinefix.log`
4. Launch game (let user click through launcher), check log
5. Verify more hooks are installed (should be >1 now)
6. Check if game reaches multiplayer menu

**Note**: Raft uses PlayFab Party for networking — even with all hooks working, MP may need a PlayFab bypass. Document what happens.

## Task 4: Analyze Valheim networking architecture

1. Check `Splatform.Steam.dll` — what does it wrap? Is it Facepunch.Steamworks or custom?
2. Check if Valheim uses PlayFab Party for ALL networking or just matchmaking
3. Check `valheim_Data/Managed/` for `ZPlayFabManager`, `ZSteamSocket`, etc.
4. Document: does Valheim need PlayFab bypass for LAN play? Or only for dedicated servers?
5. Check if there's a `--server` or LAN mode that bypasses PlayFab

**Files**: Create `docs/VALHEIM_ANALYSIS.md`

## Task 5: Update README and push

1. Add Raft, Valheim, PEAK to the game list in README.md with correct status
2. Commit all changes with descriptive message
3. Push to GitHub

---

## Rules
- Do NOT modify `gui.py` — coordinator only
- Do NOT auto-launch games — let user click Play
- Write status to `WORKER_STATUS.md` after each task
- Pull before push: `git pull --rebase origin main`
- Commit message format: `R10-Task N: description`
