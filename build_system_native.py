#!/usr/bin/env python3
"""Build System.Native.dll stub for Unity 6 games on Windows.

Unity 6 (6000.x) uses Mono with .NET Core compatibility APIs that P/Invoke
into 'System.Native' for POSIX-style file operations. On Windows, these
calls fail with DllNotFoundException because there is no System.Native.dll.

This script builds a stub DLL that provides Windows implementations of the
SystemNative_* functions, allowing games like Core Keeper to load properly.

Usage:
    python -I build_system_native.py
    copy build\\System.Native.dll <game_dir>\\CoreKeeper_Data\\Plugins\\x86_64\\
"""
import subprocess
import sys
import os

BUILD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "build")

C_SOURCE = r"""
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <io.h>
#include <sys/stat.h>
#include <errno.h>
#include <direct.h>
#include <fcntl.h>
#include <stdint.h>
#include <time.h>
#include <bcrypt.h>
#pragma comment(lib, "bcrypt.lib")

// Error codes matching .NET PAL
#define PAL_SUCCESS         0
#define PAL_ENOENT          2
#define PAL_EACCES         13
#define PAL_EEXIST         17
#define PAL_ENOTEMPTY      39
#define PAL_ENOSYS         78 // Function not implemented

// File types
#define FILE_TYPE_FILE        1
#define FILE_TYPE_DIRECTORY   2
#define FILE_TYPE_SYMLINK     3

#pragma pack(push, 4)
typedef struct {
    int     Flags;
    int     Mode;
    int     Uid;
    int     Gid;
    __int64 Size;
    __int64 ATime;
    __int64 ATimeNsec;
    __int64 MTime;
    __int64 MTimeNsec;
    __int64 CTime;
    __int64 CTimeNsec;
    __int64 BTime;
    __int64 BTimeNsec;
    __int64 Dev;
    __int64 Ino;
} FileStatus;
#pragma pack(pop)

typedef struct {
    int   revents;
    int   fileDescriptor;
} PollEvent;

typedef struct {
    void*  dirHandle;
    WIN32_FIND_DATAW findData;
    int    hasData;
    wchar_t searchPath[MAX_PATH];
    char   lastNameUtf8[1024];  // persists between ReadDirR calls
    int    lastNameLen;
} DirState;

static FILE* logfile = NULL;

static void dlog(const char* fmt, ...) {
    if (!logfile) {
        logfile = fopen("system_native.log", "a");
        if (!logfile) return;
    }
    va_list args;
    va_start(args, fmt);
    fprintf(logfile, "[System.Native] ");
    vfprintf(logfile, fmt, args);
    fprintf(logfile, "\n");
    fflush(logfile);
    va_end(args);
}

BOOL WINAPI DllMain(HINSTANCE hinstDLL, DWORD fdwReason, LPVOID lpvReserved) {
    if (fdwReason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hinstDLL);
        dlog("System.Native.dll stub loaded");
    }
    return TRUE;
}

static __int64 filetime_to_unix(__int64 ft) {
    return (ft - 116444736000000000LL) / 10000000LL;
}

static int fill_stat(const wchar_t* path, FileStatus* fs) {
    WIN32_FILE_ATTRIBUTE_DATA data;
    if (!GetFileAttributesExW(path, GetFileExInfoStandard, &data))
        return -1;
    memset(fs, 0, sizeof(*fs));
    LARGE_INTEGER sz;
    sz.HighPart = data.nFileSizeHigh;
    sz.LowPart = data.nFileSizeLow;
    fs->Size = sz.QuadPart;
    fs->Mode = (data.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) ? 0040755 : 0100644;
    LARGE_INTEGER ft;
    ft.HighPart = data.ftLastAccessTime.dwHighDateTime;
    ft.LowPart = data.ftLastAccessTime.dwLowDateTime;
    fs->ATime = filetime_to_unix(ft.QuadPart);
    ft.HighPart = data.ftLastWriteTime.dwHighDateTime;
    ft.LowPart = data.ftLastWriteTime.dwLowDateTime;
    fs->MTime = filetime_to_unix(ft.QuadPart);
    ft.HighPart = data.ftCreationTime.dwHighDateTime;
    ft.LowPart = data.ftCreationTime.dwLowDateTime;
    fs->CTime = filetime_to_unix(ft.QuadPart);
    fs->BTime = fs->CTime;
    return 0;
}

// --- Exported functions ---

__declspec(dllexport) int SystemNative_Stat2(const char* path, FileStatus* output) {
    if (!path || !output) return -1;
    wchar_t wpath[MAX_PATH];
    MultiByteToWideChar(CP_UTF8, 0, path, -1, wpath, MAX_PATH);
    int r = fill_stat(wpath, output);
    dlog("Stat2(%s) = %d", path, r);
    return r;
}

__declspec(dllexport) int SystemNative_LStat2(const char* path, FileStatus* output) {
    return SystemNative_Stat2(path, output);
}

__declspec(dllexport) int SystemNative_FStat2(int fd, FileStatus* output) {
    if (!output) return -1;
    memset(output, 0, sizeof(*output));
    // Minimal: get size from fd
    struct _stat64 st;
    if (_fstat64(fd, &st) == 0) {
        output->Size = st.st_size;
        output->Mode = (st.st_mode & _S_IFDIR) ? 0040755 : 0100644;
        output->ATime = st.st_atime;
        output->MTime = st.st_mtime;
        output->CTime = st.st_ctime;
        return 0;
    }
    return -1;
}

__declspec(dllexport) int SystemNative_Open(const char* path, int flags, int mode) {
    dlog("Open(%s, 0x%x, 0%o)", path ? path : "null", flags, mode);
    if (!path) return -1;
    // Map POSIX flags to Windows _open flags
    int wflags = 0;
    if ((flags & 3) == 0) wflags = _O_RDONLY;
    else if ((flags & 3) == 1) wflags = _O_WRONLY;
    else if ((flags & 3) == 2) wflags = _O_RDWR;
    if (flags & 0x40) wflags |= _O_CREAT;
    if (flags & 0x200) wflags |= _O_TRUNC;
    if (flags & 0x400) wflags |= _O_APPEND;
    wflags |= _O_BINARY;
    int fd = _open(path, wflags, _S_IREAD | _S_IWRITE);
    return fd;
}

__declspec(dllexport) int SystemNative_Close(int fd) {
    return _close(fd);
}

__declspec(dllexport) int SystemNative_Read(int fd, void* buf, int count) {
    return _read(fd, buf, count);
}

__declspec(dllexport) int SystemNative_Write(int fd, const void* buf, int count) {
    return _write(fd, buf, count);
}

__declspec(dllexport) int SystemNative_Unlink(const char* path) {
    if (!path) return -1;
    return _unlink(path) == 0 ? 0 : -1;
}

__declspec(dllexport) int SystemNative_Link(const char* source, const char* link) {
    if (!source || !link) return -1;
    wchar_t wsrc[MAX_PATH], wlnk[MAX_PATH];
    MultiByteToWideChar(CP_UTF8, 0, source, -1, wsrc, MAX_PATH);
    MultiByteToWideChar(CP_UTF8, 0, link, -1, wlnk, MAX_PATH);
    return CreateHardLinkW(wlnk, wsrc, NULL) ? 0 : -1;
}

__declspec(dllexport) int SystemNative_Symlink(const char* target, const char* link) {
    dlog("Symlink(%s, %s) - not supported", target ? target : "null", link ? link : "null");
    return -1;
}

__declspec(dllexport) int SystemNative_ReadLink(const char* path, char* buf, int bufSize) {
    dlog("ReadLink(%s) - not supported", path ? path : "null");
    return -1;
}

__declspec(dllexport) int SystemNative_Rename(const char* oldPath, const char* newPath) {
    if (!oldPath || !newPath) return -1;
    wchar_t wold[MAX_PATH], wnew[MAX_PATH];
    MultiByteToWideChar(CP_UTF8, 0, oldPath, -1, wold, MAX_PATH);
    MultiByteToWideChar(CP_UTF8, 0, newPath, -1, wnew, MAX_PATH);
    return MoveFileExW(wold, wnew, MOVEFILE_REPLACE_EXISTING) ? 0 : -1;
}

__declspec(dllexport) int SystemNative_MkDir(const char* path, int mode) {
    if (!path) return -1;
    return _mkdir(path) == 0 ? 0 : -1;
}

__declspec(dllexport) int SystemNative_RmDir(const char* path) {
    if (!path) return -1;
    return _rmdir(path) == 0 ? 0 : -1;
}

__declspec(dllexport) int SystemNative_ChMod(const char* path, int mode) {
    dlog("ChMod(%s, 0%o) - no-op on Windows", path ? path : "null", mode);
    return 0;
}

__declspec(dllexport) int SystemNative_CopyFile(const char* src, const char* dst, int overwrite) {
    if (!src || !dst) return -1;
    wchar_t wsrc[MAX_PATH], wdst[MAX_PATH];
    MultiByteToWideChar(CP_UTF8, 0, src, -1, wsrc, MAX_PATH);
    MultiByteToWideChar(CP_UTF8, 0, dst, -1, wdst, MAX_PATH);
    return CopyFileW(wsrc, wdst, !overwrite) ? 0 : -1;
}

__declspec(dllexport) void* SystemNative_OpenDir(const char* path) {
    if (!path) return NULL;
    DirState* state = (DirState*)calloc(1, sizeof(DirState));
    if (!state) return NULL;
    MultiByteToWideChar(CP_UTF8, 0, path, -1, state->searchPath, MAX_PATH - 3);
    wcscat(state->searchPath, L"\\*");
    state->dirHandle = FindFirstFileW(state->searchPath, &state->findData);
    if (state->dirHandle == INVALID_HANDLE_VALUE) {
        free(state);
        return NULL;
    }
    state->hasData = 1;
    dlog("OpenDir(%s) ok", path);
    return state;
}

__declspec(dllexport) int SystemNative_CloseDir(void* dir) {
    if (!dir) return -1;
    DirState* state = (DirState*)dir;
    if (state->dirHandle && state->dirHandle != INVALID_HANDLE_VALUE)
        FindClose(state->dirHandle);
    free(state);
    return 0;
}

__declspec(dllexport) int SystemNative_GetReadDirRBufferSize(void) {
    return 1024;
}

// DirectoryEntry struct matching .NET runtime pal_io.h (natural alignment)
typedef struct {
    char*   Name;        // 8 bytes on x64, 4 on x86
    int32_t NameLength;  // without null terminator
    int32_t InodeType;   // DT_REG=8, DT_DIR=4, DT_LNK=10, DT_UNKNOWN=0
} DirectoryEntry;

#define DT_UNKNOWN 0
#define DT_DIR     4
#define DT_REG     8

__declspec(dllexport) int SystemNative_ReadDirR(void* dir, void* buffer, int bufSize, DirectoryEntry* outputEntry) {
    if (!outputEntry) return -1;
    if (!dir) {
        // Treat NULL dir as empty directory (EOF) instead of error
        outputEntry->Name = NULL;
        outputEntry->NameLength = 0;
        outputEntry->InodeType = DT_UNKNOWN;
        return 0;
    }
    DirState* state = (DirState*)dir;
    if (!state->hasData) {
        outputEntry->Name = NULL;
        outputEntry->NameLength = 0;
        outputEntry->InodeType = DT_UNKNOWN;
        return 0; // End of directory — managed code checks Name != null
    }

    // Convert name to UTF-8 and store in DirState for pointer stability
    {
    int nameLen = WideCharToMultiByte(CP_UTF8, 0, state->findData.cFileName, -1,
                                       state->lastNameUtf8, sizeof(state->lastNameUtf8), NULL, NULL);
    if (nameLen <= 0) {
        outputEntry->Name = NULL;
        outputEntry->NameLength = 0;
        outputEntry->InodeType = DT_UNKNOWN;
        return -1;
    }
    nameLen--; // exclude null terminator for NameLength
    state->lastNameLen = nameLen;

    // Also copy to caller buffer if provided
    if (buffer && bufSize > 0) {
        int copyLen = nameLen + 1;
        if (copyLen > bufSize) copyLen = bufSize;
        memcpy(buffer, state->lastNameUtf8, copyLen);
    }

    // Point Name to DirState's persistent buffer (survives until next ReadDirR call)
    outputEntry->Name = state->lastNameUtf8;
    outputEntry->NameLength = nameLen;
    outputEntry->InodeType = (state->findData.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) ? DT_DIR : DT_REG;
    dlog("ReadDirR: '%s' len=%d type=%d", state->lastNameUtf8, nameLen, outputEntry->InodeType);
    }

    // Advance to next entry
    if (!FindNextFileW(state->dirHandle, &state->findData))
        state->hasData = 0;
    return 0;
}

__declspec(dllexport) int SystemNative_FLock(int fd, int operation) {
    dlog("FLock(fd=%d, op=%d) - no-op", fd, operation);
    return 0;
}

__declspec(dllexport) int SystemNative_Poll(PollEvent* events, int eventCount, int timeout, int* triggered) {
    if (triggered) *triggered = 0;
    if (timeout > 0) Sleep(timeout < 100 ? timeout : 100);
    return 0;
}

__declspec(dllexport) int SystemNative_Pipe(int pipefd[2]) {
    return _pipe(pipefd, 4096, _O_BINARY) == 0 ? 0 : -1;
}

__declspec(dllexport) int SystemNative_FcntlSetCloseOnExec(int fd) { return 0; }
__declspec(dllexport) int SystemNative_FcntlCanGetSetPipeSz(void) { return 0; }
__declspec(dllexport) int SystemNative_FcntlGetPipeSz(int fd) { return 65536; }
__declspec(dllexport) int SystemNative_FcntlSetPipeSz(int fd, int sz) { return sz; }

__declspec(dllexport) int SystemNative_INotifyInit(void) {
    dlog("INotifyInit - not supported on Windows");
    return -1;
}
__declspec(dllexport) int SystemNative_INotifyAddWatch(int fd, const char* path, int mask) { return -1; }
__declspec(dllexport) int SystemNative_INotifyRemoveWatch(int fd, int wd) { return -1; }

__declspec(dllexport) int SystemNative_GetEUid(void) { return 1000; }
__declspec(dllexport) int SystemNative_GetEGid(void) { return 1000; }
__declspec(dllexport) int SystemNative_SetEUid(int uid) { return 0; }

__declspec(dllexport) int SystemNative_GetHostName(char* name, int nameLength) {
    return gethostname(name, nameLength) == 0 ? 0 : -1;
}

__declspec(dllexport) int SystemNative_GetDomainSocketSizes(int* pathOffset, int* pathSize, int* addrSize) {
    if (pathOffset) *pathOffset = 2;
    if (pathSize) *pathSize = 108;
    if (addrSize) *addrSize = 110;
    return 0;
}

__declspec(dllexport) int SystemNative_GetPeerID(int fd, int* euid) {
    if (euid) *euid = 1000;
    return 0;
}

__declspec(dllexport) int SystemNative_GetPeerUserName(int fd, char* buf, int bufSize) {
    if (buf && bufSize > 0) {
        DWORD sz = (DWORD)bufSize;
        if (GetUserNameA(buf, &sz)) return 0;
        strncpy(buf, "user", bufSize);
        buf[bufSize - 1] = 0;
    }
    return 0;
}

__declspec(dllexport) int SystemNative_UTime(const char* path, int isDir) {
    dlog("UTime(%s) - no-op", path ? path : "null");
    return 0;
}

__declspec(dllexport) int SystemNative_UTimes(const char* path, long long atime, long long mtime) {
    dlog("UTimes(%s) - no-op", path ? path : "null");
    return 0;
}

__declspec(dllexport) int SystemNative_LChflags(const char* path, int flags) { return 0; }
__declspec(dllexport) int SystemNative_LChflagsCanSetHiddenFlag(void) { return 0; }

__declspec(dllexport) int SystemNative_ConvertErrorPlatformToPal(int platformErrno) {
    switch (platformErrno) {
        case 0: return 0;
        case ENOENT: return PAL_ENOENT;
        case EACCES: return PAL_EACCES;
        case EEXIST: return PAL_EEXIST;
        default: return platformErrno;
    }
}

__declspec(dllexport) int SystemNative_ConvertErrorPalToPlatform(int palError) {
    switch (palError) {
        case 0: return 0;
        case PAL_ENOENT: return ENOENT;
        case PAL_EACCES: return EACCES;
        case PAL_EEXIST: return EEXIST;
        default: return palError;
    }
}

__declspec(dllexport) int SystemNative_StrErrorR(int platformErrno, char* buf, int bufSize) {
    if (!buf || bufSize <= 0) return -1;
    strerror_s(buf, bufSize, platformErrno);
    return 0;
}

__declspec(dllexport) void SystemNative_GetNonCryptographicallySecureRandomBytes(void* buf, int count) {
    if (!buf || count <= 0) return;
    BCryptGenRandom(NULL, (PUCHAR)buf, (ULONG)count, BCRYPT_USE_SYSTEM_PREFERRED_RNG);
}

__declspec(dllexport) int SystemNative_GetRandomBytes(void* buf, int count) {
    if (!buf || count <= 0) return -1;
    NTSTATUS status = BCryptGenRandom(NULL, (PUCHAR)buf, (ULONG)count, BCRYPT_USE_SYSTEM_PREFERRED_RNG);
    return (status >= 0) ? 0 : -1;
}

__declspec(dllexport) int SystemNative_Access(const char* path, int mode) {
    if (!path) return -1;
    wchar_t wpath[MAX_PATH];
    MultiByteToWideChar(CP_UTF8, 0, path, -1, wpath, MAX_PATH);
    DWORD attrs = GetFileAttributesW(wpath);
    return (attrs != INVALID_FILE_ATTRIBUTES) ? 0 : -1;
}

__declspec(dllexport) int SystemNative_GetPid(void) {
    return (int)GetCurrentProcessId();
}

__declspec(dllexport) __int64 SystemNative_GetSystemTimeAsTicks(void) {
    FILETIME ft;
    GetSystemTimeAsFileTime(&ft);
    return ((__int64)ft.dwHighDateTime << 32) | ft.dwLowDateTime;
}

__declspec(dllexport) __int64 SystemNative_GetTimestamp(void) {
    LARGE_INTEGER li;
    QueryPerformanceCounter(&li);
    return li.QuadPart;
}

__declspec(dllexport) int SystemNative_GetErrNo(void) { return errno; }
__declspec(dllexport) void SystemNative_SetErrNo(int err) { errno = err; }

__declspec(dllexport) int SystemNative_FSync(int fd) {
    HANDLE h = (HANDLE)_get_osfhandle(fd);
    if (h != INVALID_HANDLE_VALUE) FlushFileBuffers(h);
    return 0;
}

__declspec(dllexport) __int64 SystemNative_LSeek(int fd, __int64 offset, int whence) {
    return _lseeki64(fd, offset, whence);
}

__declspec(dllexport) int SystemNative_FTruncate(int fd, __int64 length) {
    __int64 pos = _lseeki64(fd, length, SEEK_SET);
    if (pos < 0) return -1;
    HANDLE h = (HANDLE)_get_osfhandle(fd);
    return SetEndOfFile(h) ? 0 : -1;
}

__declspec(dllexport) void SystemNative_SysLog(int priority, const char* msg, ...) { (void)priority; (void)msg; }

__declspec(dllexport) int SystemNative_GetCwd(char* buf, int bufSize) {
    if (!buf || bufSize <= 0) return -1;
    DWORD len = GetCurrentDirectoryA((DWORD)bufSize, buf);
    return (len > 0 && len < (DWORD)bufSize) ? 0 : -1;
}

__declspec(dllexport) int SystemNative_IsATty(int fd) { return 0; }

__declspec(dllexport) int SystemNative_GetWindowSize(int* cols, int* rows) {
    if (cols) *cols = 120;
    if (rows) *rows = 30;
    return 0;
}
"""

DEF_EXPORTS = """\
LIBRARY "System.Native"
EXPORTS
    SystemNative_Stat2
    SystemNative_LStat2
    SystemNative_FStat2
    SystemNative_Open
    SystemNative_Close
    SystemNative_Read
    SystemNative_Write
    SystemNative_Unlink
    SystemNative_Link
    SystemNative_Symlink
    SystemNative_ReadLink
    SystemNative_Rename
    SystemNative_MkDir
    SystemNative_RmDir
    SystemNative_ChMod
    SystemNative_CopyFile
    SystemNative_OpenDir
    SystemNative_CloseDir
    SystemNative_GetReadDirRBufferSize
    SystemNative_ReadDirR
    SystemNative_FLock
    SystemNative_Poll
    SystemNative_Pipe
    SystemNative_FcntlSetCloseOnExec
    SystemNative_FcntlCanGetSetPipeSz
    SystemNative_FcntlGetPipeSz
    SystemNative_FcntlSetPipeSz
    SystemNative_INotifyInit
    SystemNative_INotifyAddWatch
    SystemNative_INotifyRemoveWatch
    SystemNative_GetEUid
    SystemNative_GetEGid
    SystemNative_SetEUid
    SystemNative_GetHostName
    SystemNative_GetDomainSocketSizes
    SystemNative_GetPeerID
    SystemNative_GetPeerUserName
    SystemNative_UTime
    SystemNative_UTimes
    SystemNative_LChflags
    SystemNative_LChflagsCanSetHiddenFlag
    SystemNative_ConvertErrorPlatformToPal
    SystemNative_ConvertErrorPalToPlatform
    SystemNative_StrErrorR
    SystemNative_GetNonCryptographicallySecureRandomBytes
    SystemNative_GetRandomBytes
    SystemNative_Access
    SystemNative_GetPid
    SystemNative_GetSystemTimeAsTicks
    SystemNative_GetTimestamp
    SystemNative_GetErrNo
    SystemNative_SetErrNo
    SystemNative_FSync
    SystemNative_LSeek
    SystemNative_FTruncate
    SystemNative_SysLog
    SystemNative_GetCwd
    SystemNative_IsATty
    SystemNative_GetWindowSize
"""


def find_msvc():
    vswhere = r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"
    if not os.path.exists(vswhere):
        sys.exit("vswhere not found")
    result = subprocess.run(
        [vswhere, "-latest", "-property", "installationPath"],
        capture_output=True, text=True
    )
    vs_path = result.stdout.strip()
    if not vs_path:
        sys.exit("Visual Studio not found")
    import glob
    vcvars = glob.glob(os.path.join(vs_path, "VC", "Auxiliary", "Build", "vcvars64.bat"))
    if not vcvars:
        sys.exit("vcvars64.bat not found")
    return vcvars[0]


def main():
    os.makedirs(BUILD_DIR, exist_ok=True)

    c_path = os.path.join(BUILD_DIR, "system_native.c")
    def_path = os.path.join(BUILD_DIR, "system_native.def")
    dll_path = os.path.join(BUILD_DIR, "System.Native.dll")

    with open(c_path, "w") as f:
        f.write(C_SOURCE)
    print(f"[+] Generated {c_path}")

    with open(def_path, "w") as f:
        f.write(DEF_EXPORTS)
    print(f"[+] Generated {def_path}")

    vcvars = find_msvc()
    cmd = (
        f'call "{vcvars}" >nul 2>&1 && '
        f'cl /nologo /O2 /LD /Fe"{dll_path}" "{c_path}" '
        f'/link /DEF:"{def_path}" /NODEFAULTLIB:libcmt '
        f'kernel32.lib user32.lib ws2_32.lib advapi32.lib '
        f'/NOENTRY'
    )

    # Can't use /NOENTRY with CRT functions, use regular entry
    cmd = (
        f'call "{vcvars}" >nul 2>&1 && '
        f'cl /nologo /O2 /LD /Fe"{dll_path}" "{c_path}" '
        f'/link /DEF:"{def_path}" '
        f'kernel32.lib user32.lib ws2_32.lib advapi32.lib bcrypt.lib'
    )

    print("[*] Compiling System.Native.dll (x64)...")
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=BUILD_DIR)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        sys.exit(f"Compilation failed (rc={r.returncode})")

    size = os.path.getsize(dll_path)
    print(f"[+] Built {dll_path} ({size:,} bytes)")
    return dll_path


if __name__ == "__main__":
    main()
