# Unity 6 System.Native.dll Stub

## Problem

Unity 6 (version 6000.x) Mono games on Windows use `System.IO.Enumeration` for
directory traversal. The managed runtime P/Invokes into `System.Native` for
POSIX-style file operations (`Stat2`, `Open`, `ReadDirR`, `OpenDir`, `CloseDir`).

On Linux/macOS this is a standard .NET runtime library. On Windows, Unity ships
the Windows-native equivalents — but the P/Invoke declarations still reference
`System.Native`, causing `DllNotFoundException` at startup.

**Symptom**: `DllNotFoundException: System.Native` in Player.log, game crashes
during asset loading or save-file enumeration.

## Affected Games

| Game | Unity Version | Status |
|------|--------------|--------|
| Core Keeper | 6000.0.x | Working — loads to menu, 2 non-fatal NullRefs in mod enumeration |

## Solution

`build_system_native.py` generates a Windows stub DLL that implements the
required POSIX-style functions using Win32 APIs:

### Implemented Functions

| Function | Signature | Win32 Implementation |
|----------|-----------|---------------------|
| `SystemNative_Stat2` | `(const char* path, FileStatus* output)` | `GetFileAttributesExW` |
| `SystemNative_LStat2` | `(const char* path, FileStatus* output)` | Same as Stat2 (no symlink distinction) |
| `SystemNative_Open` | `(const char* path, int flags, int mode)` | `CreateFileW` → fd mapping |
| `SystemNative_Close` | `(int fd)` | `CloseHandle` on mapped handle |
| `SystemNative_OpenDir` | `(const char* path)` | `FindFirstFileW`, returns `DirState*` |
| `SystemNative_ReadDirR` | `(void* dir, void* buf, int bufSize, DirectoryEntry* out)` | `FindNextFileW` |
| `SystemNative_CloseDir` | `(void* dir)` | `FindClose` |
| `SystemNative_GetCwd` | `(char* buf, int bufSize)` | `GetCurrentDirectoryW` |
| `SystemNative_MkDir` | `(const char* path, int mode)` | `CreateDirectoryW` |

### DirectoryEntry Struct

```c
typedef struct {
    char*   Name;        // 8 bytes on x64, 4 on x86
    int32_t NameLength;  // without null terminator
    int32_t InodeType;   // DT_REG=8, DT_DIR=4, DT_LNK=10, DT_UNKNOWN=0
} DirectoryEntry;
```

**Critical alignment**: Natural alignment (no `#pragma pack`). Matches .NET
runtime's `pal_io.h` definition. The managed P/Invoke uses `out DirectoryEntry`
(passed by reference as `DirectoryEntry*`, NOT `DirectoryEntry**`).

### Name Pointer Lifetime

The `Name` field in `DirectoryEntry` must point to memory that remains valid
after `ReadDirR` returns, because managed code copies the string in
`FileSystemEntry.Initialize`. The name is stored in both:

1. The caller's `buffer` parameter (immediate use by managed marshaler)
2. `DirState.lastNameUtf8[1024]` (persistent across calls)

## Deployment

`deploy_game.py` handles Unity 6 deployment automatically:

1. **Detection**: Scans `UnityPlayer.dll` for version string `6000.`
2. **Auto-build**: Runs `build_system_native.py` if DLL not already built
3. **Placement**: Copies to both `<Game>_Data/Plugins/x86_64/` and game root
4. **Mono dllmap**: Adds `System.Native -> System.Native.dll` mapping in
   `MonoBleedingEdge/etc/mono/config` for Windows

### Manual Build

```
python -I build_system_native.py
```

Requires MSVC (cl.exe) in PATH. Outputs `build/System.Native.dll`.

### Manual Deploy

Copy `build/System.Native.dll` to:
- `<GameDir>/<Game>_Data/Plugins/x86_64/System.Native.dll`
- `<GameDir>/System.Native.dll`

## Known Issues

- 2 non-fatal `NullReferenceException` in `FileSystemEntry.Initialize` during
  mod directory enumeration (PugMods.Factions). These are edge cases in
  empty/missing mod directories and do not affect gameplay.
- `MusicManager.FadeInVolume` NullRef is unrelated to System.Native (game bug).

## Files

- `build_system_native.py` — Generates the stub DLL
- `deploy_game.py` — Auto-detects Unity 6 and deploys the stub
