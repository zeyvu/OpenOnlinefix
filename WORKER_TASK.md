# Worker Round 10 Task Brief

## Context
Project: `D:\ooo\decompiled\python_reconstruction`
GitHub: https://github.com/zeyvu/OpenOnlinefix

### Full Game List (23 games installed)
Status key: ✅ MP confirmed | 🔧 Hooks work, needs fix | 🔨 Needs work | ❌ Blocked

| # | Game | Install Path | Status | Issue |
|---|------|-------------|--------|-------|
| 1 | Bodycam | `C:\Games\bodycam` | ❌ | EAC bypass needed + EOS auth |
| 2 | Bread & Fred | `C:\Games\breadandfred` | 🔧 | EOS proxy built, reaches MP lobby |
| 3 | Core Keeper | `C:\Games\corekeeper` | 🔧 | System.Native ReadDirR struct crash |
| 4 | Defilade | `C:\Games\defilade` | ✅ | Godot + GodotSteam, relay lobbies work |
| 5 | Factorio | `C:\Games\factorio` | 🔧 | Server-side ticket verification blocks MP |
| 6 | Gamble With Your Friends | `C:\Games\gamblewithyourfriends` | ✅ | Spacewar invites confirmed |
| 7 | Hearts of Iron IV | `C:\Games\heartsofiron4` | 🔨 | Paradox launcher, needs launcher bypass |
| 8 | Lethal Company | `C:\Games\lethalcompany` | ✅ | Public lobby, MP confirmed |
| 9 | Moon Sweepers | `C:\Games\moonsweepers` | ✅ | Relay MP, ManualDispatch |
| 10 | Necesse | `C:\Games\necesse` | ✅ | P2P LAN + Spacewar invites |
| 11 | Overcooked 2 | `C:\Games\overcooked2` | 🔧 | x86, hooks work, needs MP test |
| 12 | PEAK | `C:\Games\peak` | 🔨 | Photon PUN + EOS SDK, needs analysis |
| 13 | Phasmophobia | `C:\Games\phasmophobia` | 🔧 | Unity Cloud auth blocks online |
| 14 | Project Zomboid | `C:\Games\projectzomboid` | 🔧 | Must launch via .bat |
| 15 | Raft | `C:\Games\raft` | 🔧 | PlayFab Party, 16 skipped hooks |
| 16 | Ravenswatch | `C:\Games\ravenswatch` | 🔧 | EOS proxy, needs MP test |
| 17 | R.E.P.O | `C:\Games\repo` | 🔧 | Photon CustomAuth fails |
| 18 | RV There Yet | `C:\Games\rvthereyet` | 🔧 | EOS proxy, needs MP test |
| 19 | Stardew Valley | `C:\Games\stardewvalley` | ✅ | Relay MP, LAN both work |
| 20 | Teardown | `C:\Games\teardown` | ✅ | Relay MP, public matches |
| 21 | Terraria | `C:\Games\terraria` | 🔧 | SP works, needs MP test |
| 22 | The Forest | `C:\Games\theforest` | ✅ | CSteamworks hook, public lobby |
| 23 | Valheim | `C:\Games\valheim` | 🔨 | PlayFab Party + Xbox GDK, 16 skipped hooks |

### Key Findings
- The Forest fix: game uses CSteamworks.dll wrapper — hook `RestartAppIfNecessary` on CSteamworks too
- 16/17 hooks skipped on Raft/Valheim — functions too small for 14-byte inline hook
- Core Keeper ReadDirR struct alignment still wrong (4 NullRefs remain)
- Defilade now has original OnlineFix patch installed for reference

---

## Task 1: Fix "function too small" hook skips with short-jump trampolines

**Problem**: Many games (Raft, Valheim, etc.) have steam_api64.dll functions that are only 1-6 bytes long (jmp stubs). Our ihook needs 14 bytes (x64) but these functions are too small.

**Solution**: Implement a 2-byte short-jump trampoline approach:
1. For functions smaller than HOOK_SIZE (14 bytes), check if there's a code cave nearby (within ±127 bytes)
2. If the function is a simple `jmp` or `call` stub (1-6 bytes), use a 2-byte relative jump (`EB xx`) to redirect to a nearby code cave that has our full 14-byte hook
3. Alternative: use `INT3` padding after the function as the code cave
4. Minimum hookable size should be 2 bytes (short jump), not 14

**Files**: `build_onlinefix.py` — modify `fn_size_ok()` and `ihook()` functions
**Test**: Rebuild and check Raft/Valheim log shows more hooks installed

## Task 2: Fix Core Keeper ReadDirR DirectoryEntry struct

**Problem**: `SystemNative_ReadDirR` returns DirectoryEntry in wrong format → NullReferenceException in `FileSystemEntry.Initialize`. 4 NullRefs remain.

**Expected struct** (from .NET runtime):
```c
struct DirectoryEntry {
    char* Name;        // 8 bytes (pointer)
    int32_t NameLength; // 4 bytes
    int32_t InodeType;  // 4 bytes (DT_DIR=4, DT_REG=8, DT_LNK=10)
};
```

**Investigate**: Check .NET 8/9 runtime source for exact `Interop.Sys.ReadDirR` + `FileSystemEntry` struct layout. Check alignment/padding.

**Files**: `build_system_native.py`
**Deploy**: Both `C:\Games\corekeeper\steamapps\common\Core_Keeper\` root AND `CoreKeeper_Data/Plugins/x86_64/`

## Task 3: Analyze and fix Hearts of Iron IV

**Problem**: Uses Paradox Launcher (dowser.exe / Paradox Launcher.exe) which must run first.
**Path**: `C:\Games\heartsofiron4\steamapps\common\Hearts_of_Iron_IV`

1. Check if game can be launched directly bypassing launcher (find the actual game exe)
2. Check what steam_api DLL it uses and if it's already Goldberg
3. Check for Clausewitz engine specifics
4. Check if there's a `--skip-launcher` or similar flag
5. Deploy our patch and test — the game should work in single-player at minimum

## Task 4: Analyze PEAK, Defilade reference patch, and remaining games

**PEAK** (`C:\Games\peak`):
1. Unity Mono + Photon PUN + EOS SDK — analyze networking
2. Check if it's similar to R.E.P.O (Photon CustomAuth issue)
3. Document findings

**Defilade** (`C:\Games\defilade`):
1. Check if original OnlineFix patch is now installed (we have it for reference)
2. Compare their approach with ours — what DLLs did they deploy?
3. Document any techniques we can replicate

**Remaining 🔧 games** — for each, check the onlinefix.log and document what's missing:
- Ravenswatch, RV There Yet, Bread & Fred, Overcooked 2, Project Zomboid, Terraria

## Task 5: Update README with full 23-game list and push

1. Update README.md game tables to include ALL 23 games with accurate status
2. Add any new docs created
3. Commit all changes: `R10-Task 5: Full 23-game status update`
4. `git pull --rebase origin main && git push`

---

## Rules
- Do NOT modify `gui.py` — coordinator only
- Do NOT auto-launch games — let user click Play
- Write status to `WORKER_STATUS.md` after each task
- Pull before push: `git pull --rebase origin main`
- Commit message format: `R10-Task N: description`
