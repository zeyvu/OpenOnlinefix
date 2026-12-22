# Worker Task Brief — Round 9

## Context
Round 8 complete. Games still have issues despite fixes:

1. **The Forest** — Still shows "run Steam first" even though RestartAppIfNecessary is hooked and log confirms it fires. Goldberg may be failing SteamAPI_Init, or steam_appid.txt mismatch.

2. **Core Keeper** — Gets past System.Native crash but NullReferenceException in `FileSystemEntry.Initialize` during `ReadDirR`. DirectoryEntry struct format wrong. Steam initializes, 14k data blocks load, game crashes during file enumeration.

3. **R.E.P.O** — Photon auth hook installed, need to verify bypass works.

4. **Phasmophobia** — winhttp.dll loads, 401 PERMISSION_DENIED on auth.

## RULES
- Do NOT modify `gui.py` — coordinator owns it
- Do NOT modify `README.md` — coordinator owns it
- You ARE allowed to modify `build_onlinefix.py` for Task 1 only
- You ARE allowed to modify `build_system_native.py` for Task 2 only
- Always read a file before editing it
- Commit each task separately with prefix `R9-Task N:`
- Push all commits at the end

## Tasks

### Task 1: Debug The Forest "Run Steam" Error
RestartAppIfNecessary hook IS installed (log confirms). But game still says "run Steam". Investigate:

1. Read `build_onlinefix.py` — check `hooked_RestartAppIfNecessary` returns 0 (false = no restart)
2. Check The Forest's output_log.txt at `C:\Games\theforest\steamapps\common\The_Forest\TheForest_Data\output_log.txt` or `%USERPROFILE%\AppData\LocalLow\SKS\TheForest\` for Steam errors
3. Check `steam_appid.txt` in game root — if it says 480 but Goldberg needs 242760, Init may fail
4. Check OnlineFix.ini: `DelayFakeAppId=1` means env var starts as 242760 then switches to 480. But `steam_appid.txt` may override
5. If Goldberg Init fails, hook SteamAPI_Init/SteamAPI_InitSafe in Goldberg mode too (force return true)
6. **Critical**: Check if the "run Steam" message comes from RestartAppIfNecessary or from SteamAPI_Init returning false. Add dlog inside hooked_RestartAppIfNecessary to confirm it actually fires

Game path: `C:\Games\theforest\steamapps\common\The_Forest\`

### Task 2: Fix Core Keeper ReadDirR NullRef
`SystemNative_ReadDirR` returns DirectoryEntry but FileSystemEntry.Initialize crashes. Fix the struct:

The .NET runtime (dotnet/runtime pal_io.c) defines:
```c
struct DirectoryEntry {
    char*   Name;        // UTF-8 name pointer
    int32_t NameLength;  // without null terminator  
    int32_t InodeType;   // DT_REG=8, DT_DIR=4, DT_LNK=10
};
```

The `result` out-param should point to a `DirectoryEntry` inside the buffer. Check:
1. Is the struct properly packed? Use `#pragma pack(push, 4)` or natural alignment
2. Does `Name` point to valid memory that outlives the call? (must be inside buffer)
3. On EOF, `*result` must be NULL and return 0
4. On error, return errno value
5. Test: rebuild, deploy to `C:\Games\corekeeper\steamapps\common\Core_Keeper\`, launch, check Player.log

### Task 3: Verify R.E.P.O Photon Bypass Actually Works
1. Check if PhotonAuthBypass.dll is loaded (check onlinefix.log or a separate log)
2. Launch R.E.P.O, try to go online
3. Check if CustomAuthenticationFailed error is gone
4. If still failing: the bypass needs to run BEFORE PhotonNetwork.ConnectUsingSettings. Check timing
5. Document results in `docs/PHOTON_AUTH_BYPASS.md`

Game path: `C:\Games\repo\steamapps\common\REPO\`

### Task 4: Improve deploy_game.py for Unity 6
Update `deploy_game.py` to auto-handle Unity 6 games:
1. Detect Unity 6 (version 6000.x) from globalgamemanagers or boot.config
2. Auto-build and deploy System.Native.dll when Unity 6 detected
3. Auto-add `libsteam_api → steam_api64.dll` dllmap when Facepunch.Steamworks.dll exists in Managed/
4. Auto-add `System.Native → System.Native.dll` dllmap for Windows

### Task 5: Document Unity 6 Fixes
Create `docs/UNITY6_SYSTEM_NATIVE.md`:
- Why Unity 6 needs System.Native.dll on Windows (Mono BCL P/Invoke)
- Functions implemented (60+)
- Deployment: game root + Plugins/x86_64/ + Mono dllmap
- The libsteam_api mapping for Facepunch.Steamworks
- Known issues (ReadDirR, file enumeration)

### Task 6: Push to GitHub
Commit all tasks and push. Update `WORKER_STATUS.md` with Round 9 results.
