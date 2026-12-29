# OnlineFix Steam Patch System — Complete Decompilation Guide

> **Comprehensive reverse-engineering analysis of the OnlineFix Steam patch system.**
> Static analysis performed with Ghidra 12.2, IDA Pro 9.3, and Capstone 5.0.
> No binaries were executed during analysis.

---

## Table of Contents

1. [Overview](#1-overview)
2. [System Architecture](#2-system-architecture)
3. [winmm.dll — The DLL Loader](#3-winmmdll--the-dll-loader)
4. [SteamOverlay64.dll — The Overlay Loader](#4-steamoverlay64dll--the-overlay-loader)
5. [steam_api64.dll — Valve's Legitimate API](#5-steam_api64dll--valves-legitimate-api)
6. [OnlineFix64.dll — The Steam Emulator](#6-onlinefix64dll--the-steam-emulator)
7. [Registry Hooking — The Core Trick](#7-registry-hooking--the-core-trick)
8. [Interface Emulation — 117 Steam Interfaces](#8-interface-emulation--117-steam-interfaces)
9. [Network Protocol & Multiplayer](#9-network-protocol--multiplayer)
10. [Configuration System](#10-configuration-system)
11. [VMProtect-Protected Sections](#11-vmprotect-protected-sections)
12. [StubDRM — Steamstub DRM Bypass](#12-stubdrm--steamstub-drm-bypass)
13. [Steam API Proxy Mode](#13-steam-api-proxy-mode)
14. [Security Analysis](#14-security-analysis)
15. [File Hashes & Versions](#15-file-hashes--versions)

---

## 1. Overview

The OnlineFix system is a Steam API interception layer that sits between a game and the real Steam client. It does **not** replace Steam — it requires Steam to be running with an active session. The system works by:

1. **Hijacking DLL loading** — A fake `winmm.dll` placed in the game directory gets loaded before the real Windows one
2. **Intercepting registry queries** — When `steam_api64.dll` asks the registry where Steam is, OnlineFix returns its own path
3. **Wrapping Steam interfaces** — OnlineFix creates wrapper objects for all 117 Steam interface versions, handling some calls locally and forwarding others to real Steam
4. **Identity spoofing** — Steam sees the game as AppID 480 ("Spacewar", Valve's test app), while the game sees its real AppID

| DLL | Version | Author | Purpose |
|-----|---------|--------|---------|
| `steam_api64.dll` | 09.31.86.04 | Valve (legitimate) | Official Steam API for the game |
| `winmm.dll` | 1.0.1.2 | OnlineFix.Me | Disguised loader ("DllLoader") |
| `SteamOverlay64.dll` | 1.0.0.1 | OnlineFix.Me | Loads Valve's official overlay |
| `OnlineFix64.dll` | 1.3.4.4 | OnlineFix.Me | Full Steam client emulator |
| `StubDRM64.dll` | — | OnlineFix.Me | Steamstub DRM bypass (separate) |

**Protection**: OnlineFix64.dll was protected with VMProtect 3.x. An unpacked version (`OnlineFix64_unpacked_fixed.dll`) was used for decompilation. The packer uses custom sections `.ofme0`, `.ofme1`, `.ofme2` — the `.text` section on disk is empty (size 0) and gets decrypted into memory at load time by the `.ofme2` stub.

---

## 2. System Architecture

### Load Chain

```
Game.exe
  │
  ├── imports ──► winmm.dll (fake, in game directory)
  │                 │
  │                 ├── LoadLibrary("C:\Windows\System32\winmm.dll")
  │                 │     └── Forwards all 192 audio functions to real winmm
  │                 │
  │                 ├── Reads dlllist.txt line by line:
  │                 │     ├── "SteamOverlay64.dll" → LoadLibrary
  │                 │     └── "OnlineFix64.dll"    → LoadLibrary
  │                 │
  │                 └── (Optional, Unity) Hooks mono_jit_init_version
  │                       └── Invokes OnlineFix.Main:Init via Mono
  │
  ├── imports ──► steam_api64.dll (Valve, legitimate, signed)
  │                 │
  │                 ├── RegQueryValueEx("SteamClientDll64")
  │                 │     └── OnlineFix64 INTERCEPTS → returns own path
  │                 │
  │                 └── LoadLibrary(intercepted_path)
  │                       └── OnlineFix64.dll acts as steamclient
  │
  └── SteamOverlay64.dll
        └── Reads registry → builds path to GameOverlayRenderer64.dll
              └── LoadLibrary → Valve's official overlay (Shift+Tab)
```

### Execution Sequence (Detailed)

1. Game starts and requests `winmm.dll` (Windows audio/timer DLL)
2. Windows DLL search order finds the fake one in the game directory first
3. Fake `winmm.dll` loads the real `C:\Windows\System32\winmm.dll` and resolves all 192 exports
4. Skips helper processes (checks command line for `UnityCrashHandler`, `GameLaunchHelper`)
5. Reads `dlllist.txt` and loads `SteamOverlay64.dll` and `OnlineFix64.dll`
6. `SteamOverlay64.dll` loads Valve's `GameOverlayRenderer64.dll` from Steam's install path
7. `OnlineFix64.dll` reads `OnlineFix.ini` configuration
8. OnlineFix hooks `RegQueryValueExA/W` using MinHook
9. `steam_api64.dll` queries registry for Steam's path → OnlineFix intercepts and returns its own path
10. OnlineFix loads the real `steamclient64.dll` and resolves its `CreateInterface` export
11. Sets environment variables: `SteamAppId=480`, `SteamGameId=<real_appid>`, `SteamOverlayGameId=<real_appid>`
12. When the game requests Steam interfaces, OnlineFix wraps them with its own implementations
13. Game thinks it's talking to Steam; actually talks to OnlineFix, which selectively forwards to real Steam

**Key insight**: `steam_api64.dll` is **never modified** — Valve's digital signature remains valid. The entire system works by lying to it about where Steam is installed.

---

## 3. winmm.dll — The DLL Loader

**Source file**: [`winmm/winmm_ida_decompiled.c`](winmm/winmm_ida_decompiled.c)

| Field | Value |
|-------|-------|
| Compiled | 2026-05-11 16:22:30 UTC |
| Internal name | "DllLoader" |
| Functions | 1,976 decompiled |
| Protection | None — fully readable |
| Exports | 193 (192 winmm proxies + `OnlineFix` marker) |
| SHA-256 | `063a8d5e57cd760a8eafb3573146cc97e18180412a5a0efc23614e23dc1a2568` |

### DllMain — Initialization (`0x1800042F0`)

The entire loader logic lives in DllMain. Here's the decompiled initialization:

```c
// DllMain → DllLoader_Init @ 0x1800042F0
// Decompiled with IDA Pro 9.3

void DllLoader_Init(HMODULE hModule) {
    // ═══════════════════════════════════════════════
    // STEP 1: Load the REAL winmm.dll from System32
    // ═══════════════════════════════════════════════
    wchar_t sysdir[MAX_PATH];
    GetSystemDirectoryW(sysdir, MAX_PATH);
    wcscat(sysdir, L"\\winmm.dll");
    
    HMODULE real_winmm = LoadLibraryW(sysdir);
    
    // STEP 2: Resolve all 192 original exports
    // The export table at 0x18006A0F0 maps ordinals to names
    // The function pointer table at 0x1800781E0 stores resolved addresses
    // Loop runs 0xC0 (192) times
    for (int i = 0; i < 192; i++) {
        g_real_funcs[i] = GetProcAddress(real_winmm, export_names[i]);
    }
    
    // STEP 3: Skip helper processes
    // If command line contains these strings, return immediately
    LPWSTR cmdline = GetCommandLineW();
    if (wcsstr(cmdline, L"UnityCrashHandler") ||
        wcsstr(cmdline, L"GameLaunchHelper") ||
        wcsstr(cmdline, L"gamelaunchhelper")) {
        return;  // Don't inject into crash handlers or launchers
    }
    
    // ═══════════════════════════════════════════════
    // STEP 4: Read dlllist.txt and load each DLL
    // ═══════════════════════════════════════════════
    wchar_t dll_dir[MAX_PATH];
    GetModuleFileNameW(hModule, dll_dir, MAX_PATH);
    // Strip filename to get directory path
    
    wchar_t listpath[MAX_PATH];
    wcscpy(listpath, dll_dir);
    wcscat(listpath, L"dlllist.txt");
    
    FILE *f = _wfopen(listpath, L"r");
    if (!f) return;
    
    char line[260];
    while (fgets(line, sizeof(line), f)) {
        // Trim newline
        line[strcspn(line, "\r\n")] = 0;
        if (line[0] == 0) continue;
        
        if (strstr(line, "mono")) {
            // ═══════════════════════════════════════
            // Unity Mono path: hook mono_jit_init_version
            // ═══════════════════════════════════════
            HMODULE hMono = LoadLibraryW(wide_line);
            if (hMono) {
                // Resolve 7 Mono API functions:
                // mono_jit_init_version, mono_domain_assembly_open,
                // mono_assembly_get_image, mono_class_from_name,
                // mono_class_get_method_from_name, mono_runtime_invoke,
                // mono_string_new
                
                // Install detour on mono_jit_init_version
                // Hook at 0x180003DB0, installer at 0x18000AC50
                // Uses MinHook-style trampoline:
                //   CreateToolhelp32Snapshot → enumerate threads
                //   SuspendThread all → VirtualProtect → write JMP
                //   FlushInstructionCache → ResumeThread all
                InstallHook(mono_jit_init_version, Hook_mono_jit_init);
            }
        }
        else if (strstr(line, ".net")) {
            // .NET assembly path: save for later loading via Mono
            // After mono_jit_init_version fires, these get loaded via:
            //   mono_domain_assembly_open → mono_assembly_get_image
            //   → mono_class_from_name("OnlineFix", "Main")
            //   → mono_class_get_method_from_name("Init")
            //   → mono_runtime_invoke
            // Exception: lines ending in ".net.org" are only loaded, not invoked
            save_dotnet_entry(line);
        }
        else {
            // ═══════════════════════════════════════
            // Direct load path (most common case)
            // ═══════════════════════════════════════
            // Builds full path: dll_dir + line
            // Loads: SteamOverlay64.dll, OnlineFix64.dll
            wchar_t fullpath[MAX_PATH];
            wcscpy(fullpath, dll_dir);
            wcscat(fullpath, wide_line);
            
            HMODULE h = LoadLibraryW(fullpath);
            if (!h) {
                // Error: show message and terminate
                MessageBoxA(NULL, "Failed to load DLL", "Error", MB_ICONERROR);
                ExitProcess(0);
            }
        }
    }
    fclose(f);
}
```

### Proxy Export Stubs

Each of the 192 audio functions is a 16-byte stub that jumps to the real function:

```asm
; Example: waveOutOpen proxy stub at 0x180003190
; Each stub is in the range 0x180003190 - 0x180003D80

waveOutOpen:
    jmp qword ptr [g_real_funcs + 0x00]    ; → real winmm!waveOutOpen
    
timeGetTime:
    jmp qword ptr [g_real_funcs + 0x08]    ; → real winmm!timeGetTime
    
; ... 190 more stubs ...
; Total: 192 stubs × 16 bytes = 3,072 bytes
```

The 193rd export, `OnlineFix`, is an empty function (just `ret`) used as a marker to identify the patched DLL.

### Mono Hook (Unity Games)

For Unity games using the Mono runtime, the hook intercepts `mono_jit_init_version`:

```c
// Hook_mono_jit_init @ 0x180003DB0
// Called when Unity initializes the Mono JIT

void* Hook_mono_jit_init(const char* domain_name, const char* version) {
    // Call the real mono_jit_init_version first
    void* domain = Real_mono_jit_init_version(domain_name, version);
    
    // For each .NET entry saved from dlllist.txt:
    for (int i = 0; i < dotnet_count; i++) {
        // Load the assembly into the Mono domain
        MonoAssembly* asm = mono_domain_assembly_open(domain, dotnet_entries[i]);
        MonoImage* img = mono_assembly_get_image(asm);
        
        // Find the OnlineFix.Main class
        MonoClass* cls = mono_class_from_name(img, "OnlineFix", "Main");
        
        // Find and invoke the Init method
        MonoMethod* method = mono_class_get_method_from_name(cls, "Init", 0);
        mono_runtime_invoke(method, NULL, NULL, NULL);
    }
    
    return domain;
}
```

### Security Note

`winmm.dll` loads **any** DLL listed in `dlllist.txt` with the game's permissions. Anyone who can edit that text file can execute arbitrary code in the game's process.

---

## 4. SteamOverlay64.dll — The Overlay Loader

**Source file**: [`steamoverlay/SteamOverlay64_ida_decompiled.c`](steamoverlay/SteamOverlay64_ida_decompiled.c)

| Field | Value |
|-------|-------|
| Compiled | 2023-09-04 |
| Functions | 472 decompiled (most are MSVC CRT / std::wstring) |
| Protection | None |
| Exports | 1 (`OnlineFix` — empty marker function at 0x180001650) |
| SHA-256 | `f784b4b85b627c7ea541bd2a90c9fc6e9736a0731707c31265aa86fe684dc2df` |

The simplest DLL in the system. All logic is in a single function called from DllMain:

```c
// FUN_180001340 — SteamOverlay64.dll main logic
// Decompiled with IDA Pro 9.3

BOOL LoadSteamOverlay(void) {
    // ═══════════════════════════════════════════════
    // STEP 1: Read Steam's install path from registry
    // ═══════════════════════════════════════════════
    HKEY hKey;
    LONG result = RegOpenKeyExW(
        HKEY_CURRENT_USER,
        L"Software\\Valve\\Steam\\ActiveProcess",
        0,
        KEY_READ,
        &hKey
    );
    
    if (result != ERROR_SUCCESS) {
        MessageBoxW(NULL, L"Inappropriate steam path.", L"Error", MB_ICONERROR);
        ExitProcess(0);
    }
    
    // Read the path to steamclient64.dll
    wchar_t steam_client_path[MAX_PATH];
    DWORD size = sizeof(steam_client_path);
    RegQueryValueExW(
        hKey,
        L"SteamClientDll",      // Points to steamclient64.dll
        NULL, NULL,
        (LPBYTE)steam_client_path,
        &size
    );
    RegCloseKey(hKey);
    
    // ═══════════════════════════════════════════════
    // STEP 2: Replace filename with GameOverlayRenderer64.dll
    // ═══════════════════════════════════════════════
    // steam_client_path = "C:\Program Files\Steam\steamclient64.dll"
    // Replace "steamclient64.dll" with "GameOverlayRenderer64.dll"
    wchar_t* last_slash = wcsrchr(steam_client_path, L'\\');
    if (last_slash) {
        wcscpy(last_slash + 1, L"GameOverlayRenderer64.dll");
    }
    // Now: "C:\Program Files\Steam\GameOverlayRenderer64.dll"
    
    // ═══════════════════════════════════════════════
    // STEP 3: Load Valve's official overlay renderer
    // ═══════════════════════════════════════════════
    HMODULE hOverlay = LoadLibraryExW(
        steam_client_path,
        NULL,
        LOAD_WITH_ALTERED_SEARCH_PATH
    );
    
    if (!hOverlay) {
        MessageBoxW(NULL,
            L"Failed to load steam overlay dll.",
            L"Error",
            MB_ICONERROR);
        ExitProcess(0);
    }
    
    return TRUE;
}
```

**Imports**: Only `KERNEL32` (CRT), `USER32` (`MessageBoxW`), and `ADVAPI32` (`RegOpenKeyExW`, `RegQueryValueExW`, `RegCloseKey`).

This DLL enables the **Shift+Tab** Steam overlay. It loads Valve's own `GameOverlayRenderer64.dll`, which provides the in-game Steam UI. Without this DLL, the overlay wouldn't appear because OnlineFix redirects where Steam looks for its client — the overlay renderer wouldn't be found through the normal path.

---

## 5. steam_api64.dll — Valve's Legitimate API

**Source file**: [`steam_api64/steam_api64_ida_decompiled.c`](steam_api64/steam_api64_ida_decompiled.c)

| Field | Value |
|-------|-------|
| Compiled | 2024-11-05 |
| Signed by | Valve Corp. (valid signature) |
| Functions | 1,087 decompiled, 1,089 exported |
| Modified | **No** — this is the unaltered original |

This is Valve's real, signed Steam API library. Games link against it to access Steam features (friends, achievements, matchmaking, etc.). Understanding how it works explains why the registry hook is so effective.

### Key Functions

```c
// SteamAPI_IsSteamRunning — Checks if Steam is open
// Decompiled with IDA Pro 9.3

bool SteamAPI_IsSteamRunning() {
    // Reads the PID of the Steam process from the registry
    HKEY hKey;
    RegOpenKeyEx(HKEY_CURRENT_USER,
                 "Software\\Valve\\Steam\\ActiveProcess", ...);
    
    DWORD pid;
    DWORD size = sizeof(pid);
    RegQueryValueEx(hKey, "pid", NULL, NULL, (LPBYTE)&pid, &size);
    
    // Checks if the process is still alive
    HANDLE h = OpenProcess(PROCESS_QUERY_INFORMATION, FALSE, pid);
    return (h != NULL);
}
```

```c
// SteamAPI_Init — Initializes the connection with Steam
// This is WHERE OnlineFix's registry hook takes effect

bool SteamAPI_Init() {
    // Looks up steamclient64.dll path from the registry
    char path[MAX_PATH];
    DWORD size = sizeof(path);
    RegQueryValueEx(
        hKey,
        "SteamClientDll64",     // ← OnlineFix INTERCEPTS this query
        NULL, NULL,
        (LPBYTE)path,
        &size
    );
    // path = "C:\Program Files\Steam\steamclient64.dll"  (normally)
    // path = "<game_dir>\OnlineFix64.dll"                 (with OnlineFix)
    
    HMODULE hClient = LoadLibrary(path);
    // Now loading OnlineFix64.dll instead of the real steamclient!
    
    // Gets CreateInterface from what it thinks is steamclient
    pfnCreateInterface = GetProcAddress(hClient, "CreateInterface");
    // This now points to OnlineFix64's CreateInterface
    
    // Opens a "Steam" session using the loaded client
    // OnlineFix handles all these calls
}
```

```c
// SteamAPI_RestartAppIfNecessary — Relaunches game via Steam if needed
// OnlineFix prevents this by setting the environment variable

bool SteamAPI_RestartAppIfNecessary(uint32 appId) {
    // If SteamAppId environment variable exists, don't relaunch
    if (getenv("SteamAppId")) {
        return false;   // ← OnlineFix sets this, so game never relaunches
    }
    
    // Otherwise, launches: steam://run/<appId>
    // This would normally relaunch the game through Steam
    ShellExecute(NULL, "open", steam_url, ...);
    return true;
}
```

**Why the whole system works**: `steam_api64.dll` trusts whatever path the registry gives it. It has no integrity checks on the DLL it loads — if the path points to OnlineFix64.dll, it happily loads it and calls its `CreateInterface`. Since `steam_api64.dll` itself is never modified, Valve's signature verification passes.

---

## 6. OnlineFix64.dll — The Steam Emulator

**Source files**:
- [`onlinefix/OnlineFix64_ghidra.c`](onlinefix/OnlineFix64_ghidra.c) — Full Ghidra decompilation (423,012 lines)
- [`onlinefix/OnlineFix64_key_functions.c`](onlinefix/OnlineFix64_key_functions.c) — OnlineFix functions only (40,000 lines)
- [`onlinefix/OnlineFix64_annotated.c`](onlinefix/OnlineFix64_annotated.c) — Annotated version (306,000 lines)

| Field | Value |
|-------|-------|
| Version | 1.3.4.4 |
| Compiled | 2026-11-04 13:31:43 UTC |
| Copyright | © 2021-2026 0xdeadc0de |
| Architecture | x86_64 (PE32+) |
| Image Base | 0x180000000 |
| .text section | 1.8 MB (3,467 functions) — **empty on disk**, decrypted at runtime |
| Protection | VMProtect 3.x with custom sections |
| C++ classes (RTTI) | 117 Steam interface implementations |
| SHA-256 | `9de5b13972a09cfc5b058a2f0dba37a3627b31169632603ca819d1f1c5f56036` |

### Embedded Libraries

| Library | Version | Address Range | Purpose |
|---------|---------|---------------|---------|
| OpenSSL | 1.0.2r (2019) | 0x180001000 - 0x18003F000 | SHA-256, AES, TLS connections |
| OnlineFix Core | — | 0x180040000 - 0x18006F000 | Application logic (~525 functions) |
| MinHook | — | 0x180069000 - 0x180080000 | Function hooking framework (~50 functions) |
| libcurl | 7.58.0-DEV (2018) | 0x180080000 - 0x180100000 | HTTP/HTTPS client (~600 functions) |
| nlohmann/json | 3.11.2 | (inlined) | JSON parsing |
| CSimpleIniTempl | — | (inlined) | INI file parser |
| MSVC CRT | — | 0x180180000 - 0x1801BC000 | C++ runtime (~400 functions) |

### Exports (44 functions)

The exports mirror `steamclient64.dll`'s interface:

```
CreateInterface              — Interface factory (the main entry point)
Breakpad_SteamMiniDumpInit   — Crash reporting (forwarded to real steamclient)
Breakpad_SteamSetAppID       — Crash reporting (forwarded)
Breakpad_SteamSetSteamID     — Crash reporting (forwarded)
Breakpad_SteamWriteMiniDump  — Crash reporting (forwarded)
Steam_BConnected             — Connection status (forwarded)
Steam_BGetCallback           — Callback system (forwarded)
Steam_BReleaseSteamPipe      — Pipe management (forwarded)
Steam_ConnectToGlobalUser    — User connection (forwarded)
Steam_CreateLocalUser        — Local user (forwarded)
Steam_CreateSteamPipe        — Pipe creation (forwarded)
Steam_FreeLastCallback       — Callback cleanup (forwarded)
Steam_GS*                    — Game server functions (forwarded)
Steam_GetAPICallResult       — API call results (forwarded)
Steam_ReleaseUser            — User release (forwarded)
ShellExecuteA                — Intercepted (loaded dynamically from SHELL32)
ShellExecuteW                — Intercepted (loaded dynamically from SHELL32)
OnlineFix                    — Returns global config pointer (marker function)
```

### Initialization Flow

```c
// OnlineFix64.dll DllMain — Initialization sequence
// Reconstructed from multiple decompiled functions

BOOL WINAPI DllMain(HINSTANCE hinstDLL, DWORD fdwReason, LPVOID lpvReserved) {
    if (fdwReason != DLL_PROCESS_ATTACH) return TRUE;
    
    // ═══════════════════════════════════════════════
    // PHASE 1: Configuration (in .text, fully decompilable)
    // ═══════════════════════════════════════════════
    
    // FUN_18004cf30: Load OnlineFix.ini
    OnlineFix_InitConfig(&g_config, "OnlineFix.ini");
    // Creates 3 CSimpleIni objects, loads the INI file
    // If file missing: MessageBoxA("Failed to load OnlineFix.ini") + ExitProcess
    
    // FUN_18004c890: Initialize API context
    OnlineFix_InitAPI(&g_api_context);
    // Sets: api_key = "601537ADF3EFEFEEFE45CF7FD37A5C66"
    //       base_url = "https://api.steampowered.com/"
    
    // ═══════════════════════════════════════════════
    // PHASE 2: Network initialization (bridges to VMProtect)
    // ═══════════════════════════════════════════════
    
    // FUN_180051810: Main network init
    // This function starts in .text but calls into VMProtect:
    //   CALL .ofme0:0x180971E33  → DNS resolution + socket setup
    //   CALL .ofme0:0x1809542D9  → Network protocol init
    //   CALL .ofme0:0x18091E16D  → Steam service emulation init
    
    // FUN_1800518de: Post-init
    //   CALL .ofme0:0x18094888C  → Install hooks (MinHook)
    //   CALL .ofme0:0x1809921D7  → Activate callback system
    
    // ═══════════════════════════════════════════════
    // PHASE 3: Registry hooking (in .text)
    // ═══════════════════════════════════════════════
    
    // Uses MinHook to detour RegQueryValueExA and RegQueryValueExW
    // The hooking technique:
    //   CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD)
    //   Thread32First/Thread32Next → enumerate all threads
    //   SuspendThread on each
    //   VirtualProtect(target, PAGE_EXECUTE_READWRITE)
    //   Write JMP instruction at function start
    //   GetThreadContext/SetThreadContext → adjust RIP if thread is in patched zone
    //   FlushInstructionCache
    //   ResumeThread on each
    
    return TRUE;
}
```

---

## 7. Registry Hooking — The Core Trick

The entire system hinges on intercepting Windows registry queries. When `steam_api64.dll` asks the registry "where is steamclient64.dll?", OnlineFix answers with its own path.

### Hook Installation (MinHook)

```c
// MinHook-based hooking — decompiled from OnlineFix64.dll
// The hooking engine uses the same technique as the public MinHook library

void InstallRegistryHooks(void) {
    // The target functions from ADVAPI32.dll:
    FARPROC pRegQueryA = GetProcAddress(
        GetModuleHandle("ADVAPI32"), "RegQueryValueExA");
    FARPROC pRegQueryW = GetProcAddress(
        GetModuleHandle("ADVAPI32"), "RegQueryValueExW");
    
    // MinHook allocates a trampoline in executable memory
    // The trampoline contains:
    //   1. The overwritten bytes from the original function
    //   2. A JMP back to original_function + N (past the hook)
    
    // The hook overwrites the first bytes of the target with:
    //   x64: MOV RAX, <hook_address>; JMP RAX  (14 bytes)
    //   x86: PUSH <hook_address>; RET           (6 bytes)
    
    // Thread safety during installation:
    //   - Enumerates all threads via CreateToolhelp32Snapshot
    //   - Suspends each thread
    //   - If any thread's RIP is in the overwritten zone,
    //     adjusts RIP via SetThreadContext to point to the trampoline
    //   - Writes the hook
    //   - Flushes instruction cache
    //   - Resumes all threads
    
    MH_CreateHook(pRegQueryA, Hook_RegQueryValueExA, &Real_RegQueryValueExA);
    MH_CreateHook(pRegQueryW, Hook_RegQueryValueExW, &Real_RegQueryValueExW);
    MH_EnableHook(MH_ALL_HOOKS);
}
```

### The Registry Hook Function

```c
// FUN_180051b70 — Hook_RegQueryValueExW
// Decompiled with Ghidra 12.2
// This is the CORE of the entire OnlineFix system

LSTATUS Hook_RegQueryValueExW(
    HKEY    hKey,
    LPCWSTR lpValueName,
    LPDWORD lpReserved,
    LPDWORD lpType,
    LPBYTE  lpData,
    LPDWORD lpcbData)
{
    // ═══════════════════════════════════════════════
    // STEP 1: Call the REAL RegQueryValueExW
    // ═══════════════════════════════════════════════
    LSTATUS result = Real_RegQueryValueExW(
        hKey, lpValueName, lpReserved, lpType, lpData, lpcbData);
    
    // ═══════════════════════════════════════════════
    // STEP 2: Check if this is the query we want to intercept
    // ═══════════════════════════════════════════════
    if (result != ERROR_SUCCESS || lpValueName == NULL)
        return result;
    
    // Only intercept "SteamClientDll64" (or "SteamClientDll" for x86)
    if (wcsstr(lpValueName, L"SteamClientDll64") == NULL)
        return result;  // Let all other registry queries pass through
    
    // ═══════════════════════════════════════════════
    // STEP 3: Verify Steam is running
    // ═══════════════════════════════════════════════
    // FUN_180051ad0: Checks SteamAPI_IsSteamRunning
    HMODULE hSteamAPI = GetModuleHandleA("steam_api64.dll");
    if (!hSteamAPI)
        hSteamAPI = GetModuleHandleA("steam_api.dll");
    
    typedef bool (*pfnIsSteamRunning)();
    pfnIsSteamRunning IsSteamRunning =
        (pfnIsSteamRunning)GetProcAddress(hSteamAPI, "SteamAPI_IsSteamRunning");
    
    if (IsSteamRunning && !IsSteamRunning()) {
        MessageBoxA(NULL, "Steam is not launched.", "Steam Error", MB_ICONERROR);
        ExitProcess(0);
    }
    
    // ═══════════════════════════════════════════════
    // STEP 4: Load the REAL steamclient (first time only)
    // ═══════════════════════════════════════════════
    if (!g_config.steamclient_loaded) {
        // lpData currently contains the REAL path to steamclient64.dll
        // from the registry — save it before we overwrite
        wchar_t real_path[MAX_PATH];
        wcscpy(real_path, (wchar_t*)lpData);
        
        // Load the actual steamclient64.dll
        HMODULE hClient = LoadLibraryExW(real_path, NULL,
                                          LOAD_WITH_ALTERED_SEARCH_PATH);
        if (!hClient) {
            DWORD err = GetLastError();
            // Show error and terminate
            MessageBoxA(NULL, "Failed to load original steamclient.", ...);
            ExitProcess(0);
        }
        
        // Check if the overlay is loaded, load it if not
        if (GetModuleHandleW(L"GameOverlayRenderer64.dll") == NULL) {
            // Build overlay path from steamclient path
            LoadLibraryExW(overlay_path, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
        }
        
        // Resolve all 41 (0x29) exported functions from steamclient
        const char* func_names[] = {
            "Breakpad_SteamMiniDumpInit",
            "Breakpad_SteamSetAppID",
            "Breakpad_SteamSetSteamID",
            "Breakpad_SteamWriteMiniDumpUsingExceptionInfoWithBuildId",
            "Steam_BConnected",
            "Steam_BGetCallback",
            "Steam_BReleaseSteamPipe",
            "Steam_ConnectToGlobalUser",
            // ... 33 more functions ...
        };
        
        for (int i = 0; i < 0x29; i++) {
            g_imported_funcs[i] = GetProcAddress(hClient, func_names[i]);
        }
        
        g_config.steamclient_loaded = true;
    }
    
    // ═══════════════════════════════════════════════
    // STEP 5: Return OUR path instead of Steam's
    // ═══════════════════════════════════════════════
    // Replace the data buffer with OnlineFix64.dll's own path
    wcscpy((wchar_t*)lpData, g_config.own_dll_path);
    *lpcbData = (wcslen(g_config.own_dll_path) + 1) * sizeof(wchar_t);
    
    // Now when steam_api64.dll does LoadLibrary(path),
    // it loads OnlineFix64.dll instead of steamclient64.dll!
    
    return ERROR_SUCCESS;
}
```

### Environment Variable Setup

```c
// FUN_180051ad0 — Set environment variables for identity spoofing

void OnlineFix_SetupIdentity(OnlineFixConfig* config) {
    // SteamAppId=480 — Makes Steam think we're running Spacewar
    // This prevents SteamAPI_RestartAppIfNecessary from relaunching
    SetEnvironmentVariableA("SteamAppId", "480");
    
    // SteamGameId=<real_appid> — The game sees its real AppID
    SetEnvironmentVariableA("SteamGameId", config->real_appid);
    
    // SteamOverlayGameId=<real_appid> — Overlay shows the right game
    SetEnvironmentVariableA("SteamOverlayGameId", config->real_appid);
}
```

---

## 8. Interface Emulation — 117 Steam Interfaces

OnlineFix implements wrappers for 117 versions of Steam interfaces. Each wrapper contains a vtable that intercepts method calls, handling some locally and forwarding others to the real Steam client.

### CreateInterface — The Interface Factory

```c
// CreateInterface @ 0x18005FF70
// Decompiled with IDA Pro 9.3
// This is the main export that steam_api64.dll calls

void* CreateInterface(const char* interfaceName, int* returnCode) {
    if (!interfaceName) return NULL;
    
    // Get OnlineFix's global context
    void* ctx = g_OnlineFixConfig;  // DAT_1802a0308
    if (!ctx) return NULL;
    
    // Only handle SteamClient interfaces
    if (!strstr(interfaceName, "SteamClient0"))
        return NULL;
    
    // ═══════════════════════════════════════════════
    // Create a wrapper based on requested version
    // ═══════════════════════════════════════════════
    // Each wrapper is a 32-byte (0x20) structure:
    // [0x00] vtable     — pointer to emulated vtable
    // [0x08] context    — pointer to OnlineFix global context
    // [0x10] global     — pointer to shared data
    // [0x18] extra      — additional data pointer
    
    SteamClientWrapper* wrapper = (SteamClientWrapper*)malloc(0x20);
    
    if      (strstr(interfaceName, "007")) wrapper->vtable = &vtable_Client007;
    else if (strstr(interfaceName, "008")) wrapper->vtable = &vtable_Client008;
    else if (strstr(interfaceName, "009")) wrapper->vtable = &vtable_Client009;
    else if (strstr(interfaceName, "010")) wrapper->vtable = &vtable_Client010;
    else if (strstr(interfaceName, "011")) wrapper->vtable = &vtable_Client011;
    else if (strstr(interfaceName, "012")) wrapper->vtable = &vtable_Client012;
    else if (strstr(interfaceName, "013")) wrapper->vtable = &vtable_Client013;
    else if (strstr(interfaceName, "014")) wrapper->vtable = &vtable_Client014;
    else if (strstr(interfaceName, "015")) wrapper->vtable = &vtable_Client015;
    else if (strstr(interfaceName, "016")) wrapper->vtable = &vtable_Client016;
    else if (strstr(interfaceName, "017")) wrapper->vtable = &vtable_Client017;
    else if (strstr(interfaceName, "018")) wrapper->vtable = &vtable_Client018;
    else if (strstr(interfaceName, "019")) wrapper->vtable = &vtable_Client019;
    else if (strstr(interfaceName, "020")) wrapper->vtable = &vtable_Client020;
    else if (strstr(interfaceName, "021")) wrapper->vtable = &vtable_Client021;
    // Note: 022 is skipped
    else if (strstr(interfaceName, "023")) wrapper->vtable = &vtable_Client023;
    else {
        // Unsupported version — fatal error
        char msg[256];
        sprintf(msg, "Unsupported SteamClient version!\n%s", interfaceName);
        MessageBoxA(NULL, msg, "Error", MB_ICONERROR);
        ExitProcess(0);
    }
    
    wrapper->context = ctx;
    wrapper->global  = g_shared_data;
    wrapper->extra   = malloc(8);
    *(uint64_t*)wrapper->extra = (uint64_t)g_shared_data;
    
    return wrapper;
}
```

### Interface Versions Covered

```
ISteamClient007  through  ISteamClient023     (16 versions, skipping 022)
ISteamUser009    through  ISteamUser023       (14 versions)
ISteamFriends003 through  ISteamFriends018   (15 versions)
ISteamApps001    through  ISteamApps009       (9 versions)
ISteamUserStats001 through ISteamUserStats013 (12 versions)
ISteamUtils002   through  ISteamUtils011      (9 versions)
ISteamRemoteStorage001 through 016            (16 versions)
ISteamUGC001     through  ISteamUGC021        (21 versions)
ISteamInventory001 through ISteamInventory003 (3 versions)
ISteamMatchmaking001 through 009
ISteamNetworking001 through 006
ISteamAppTicket, ISteamGameServer, etc.
```

### The Forwarding Pattern

Every interface method follows the same pattern — a wrapper function that reads the real interface from the context and delegates:

```c
// SteamInterface_ForwardCall @ 0x18005F1B0
// Decompiled with IDA Pro 9.3
// Base pattern used by ALL 117 interface wrappers

void* ForwardCall_GetUser(SteamWrapper* this) {
    // Read context from wrapper structure
    void* ctx = this->context;      // [rcx + 8]
    void* vtbl = *(void**)ctx;      // First indirection: real vtable
    
    // Call the method at the appropriate vtable offset
    // Different methods use different offsets:
    //   +0x10  → Init/Connect
    //   +0x28  → GetSteamUser
    //   +0x40  → GetFriends
    //   +0x48  → GetUtils
    //   +0x70  → GetMatchmaking
    //   +0x88  → GetUserStats
    //   +0x90  → GetApps
    int result = ((int(*)(void*))vtbl[2])(ctx);  // call [rax + 0x10]
    
    if (result != 0) {
        return (void*)(intptr_t)result;
    }
    
    // Fallback: try loading the real Steam client
    OnlineFix_LoadRealSteamClient();
    return NULL;
}
```

### What Gets Emulated vs. Forwarded

| Interface | Behavior |
|-----------|----------|
| **Apps** | **Partially emulated.** Reports game as owned. DLCs from INI `[DLC]` section, or all if `UnlockAllDLC=true`. Also handles language, version, install dir |
| **User** | **Mostly forwarded.** Intercepts license checks. Optionally emulates auth tickets (`EmulateTicket=true`) |
| **Utils** | **Mostly forwarded.** Only changes the AppID the game sees |
| **UserStats** | **Mostly emulated.** Achievements/stats saved locally in `C:\Users\Public\Documents\OnlineFix\<AppID>\Stats\` |
| **RemoteStorage** | **Save emulated** to local disk. Rest forwarded |
| **UGC (Workshop)** | **Mostly emulated** from local `Workshop\` directory |
| **Inventory** | **Fully emulated** from `inventory.json` |
| **AppTicket** | Forwarded using fake AppID (480) |
| **Friends, Client** | **Forwarded to real Steam.** Friends list, invites, presence all use real Steam |
| **Networking, Matchmaking** | **No emulated version.** These use real Steam infrastructure under AppID 480 |

### VAC Ban Check

```c
// Inside FUN_18005b030 — CreateAppsInterface
// Decompiled with Ghidra 12.2

void* CreateAppsInterface(OnlineFixConfig* config,
                          const char* iface_name,
                          ISteamClient* real_client) {
    if (config->extra_protection_enabled &&
        strstr(iface_name, "STEAMAPPS_INTERFACE_VERSION0")) {
        
        // For version 002+: check for VAC ban
        // vtable[3] = ISteamApps::BIsVACBanned
        bool is_banned = real_client->vtable->BIsVACBanned(real_client);
        
        if (is_banned) {
            MessageBoxA(NULL,
                "Your account has VAC ban, you cannot play the game.",
                "Cheater",
                MB_ICONERROR);
            ExitProcess(0);
        }
    }
    
    // Create wrapper for the requested version
    // ... (same pattern as CreateInterface above)
}
```

### Exported Function Thunks

The 44 exports are mostly simple redirections to the real steamclient64.dll:

```c
// Breakpad_SteamMiniDumpInit @ 0x180060330
void Breakpad_SteamMiniDumpInit(/*...*/) {
    // JMP [DAT_1802a01c0] → real steamclient64!Breakpad_SteamMiniDumpInit
    return g_imported_funcs[0](/*...*/);
}

// Steam_BConnected @ 0x180060390
bool Steam_BConnected() {
    // JMP [DAT_1802a01d8] → real steamclient64!Steam_BConnected
    return g_imported_funcs[3]();
}

// ShellExecuteA @ 0x18005fd40 — Loaded dynamically (not from IAT)
HINSTANCE OnlineFix_ShellExecuteA(HWND hwnd, LPCSTR op, LPCSTR file,
                                   LPCSTR params, LPCSTR dir, INT nShow) {
    HMODULE shell32 = LoadLibraryA("SHELL32");
    FARPROC pfn = GetProcAddress(shell32, "ShellExecuteA");
    return pfn(hwnd, op, file, params, dir, nShow);
}

// OnlineFix @ 0x18005fd30 — Returns global config pointer
void* OnlineFix(void) {
    return g_OnlineFixConfig;  // DAT_1802a0308
}
```

---

## 9. Network Protocol & Multiplayer

### HTTP Communication with Steam Web API

OnlineFix uses embedded libcurl to make HTTP requests to Steam's web API for achievements and statistics:

```c
// FUN_18004c890 — API Context Initialization
// Decompiled with Ghidra 12.2

void OnlineFix_InitAPI(APIContext* ctx) {
    // Hardcoded Steam Web API key
    ctx->api_key = "601537ADF3EFEFEEFE45CF7FD37A5C66";  // 32 bytes
    
    // Base URL for all Steam API calls
    ctx->base_url = "https://api.steampowered.com/";
}
```

```c
// FUN_18004c900 — HTTP GET to Steam Web API
// Decompiled with Ghidra 12.2

void* OnlineFix_CallSteamAPI(APIContext* ctx, char* endpoint,
                              int appid, char* language) {
    // Build URL: "https://api.steampowered.com/ISteamUserStats/
    //             GetSchemaForGame/v2/?key=601537...&appid=4218620&l=english"
    std::string url;
    url = ctx->base_url + endpoint + "?key=" + ctx->api_key
        + "&appid=" + std::to_string(appid)
        + "&l=" + language;
    
    // Initialize cURL
    CURL* curl = curl_easy_init();
    
    // Configure options
    curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, write_callback);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT, 15);
    
    // ⚠️ SECURITY: SSL verification completely disabled!
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 0L);
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 0L);
    
    // Execute request
    curl_easy_perform(curl);
    
    long http_code;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &http_code);
    
    // Parse JSON response with nlohmann/json
    if (http_code == 200) {
        json result = json::parse(response_body);
        curl_easy_cleanup(curl);
        return result;
    }
    
    curl_easy_cleanup(curl);
    return NULL;
}

// Write callback — just appends bytes to a string
size_t write_callback(char* data, size_t size, size_t nmemb, std::string* buf) {
    size_t total = size * nmemb;
    buf->append(data, total);
    return total;
}
```

### Thread-Safe Packet Queue

All network data passes through a thread-safe queue system:

```c
// FUN_180051650 — Enqueue packet for sending
// Decompiled with Ghidra 12.2

void EnqueuePacket(NetworkContext* ctx, void* data, int size,
                   int64_t sequence, int channel) {
    // Packet structure: 0x18 bytes (24 bytes)
    // ┌─────────────────────────────────────┐
    // │ [0x00] data_ptr      (8 bytes)      │
    // │ [0x08] data_size     (4 bytes)      │
    // │ [0x0C] sequence_num  (8 bytes)      │
    // │ [0x14] channel_id    (4 bytes)      │
    // └─────────────────────────────────────┘
    
    EnterCriticalSection(&ctx->lock);
    
    Packet* pkt = (Packet*)malloc(0x18);
    pkt->data     = data;
    pkt->size     = size;
    pkt->sequence = sequence;
    pkt->channel  = channel;
    
    vector_push_back(&ctx->outQueue, pkt);
    
    LeaveCriticalSection(&ctx->lock);
}
```

### Lobby Structure (0x2638 bytes = 9,784 bytes)

When creating or joining a multiplayer game, OnlineFix builds a massive lobby structure:

```c
// sub_180055690 — Lobby constructor
// Decompiled with IDA Pro 9.3

uint64_t CreateLobby(void* this, uint64_t lobbyId) {
    LobbyData* lobby = (LobbyData*)malloc(0x2638);  // 9784 bytes
    memset(lobby, 0, 0x2638);
    
    // Identity
    lobby->id           = lobbyId;              // +0x00
    lobby->state        = 2;                    // +0x08  (2 = creating)
    lobby->appid_src    = config->appid;        // +0x10
    lobby->appid_dst    = config->appid;        // +0x14
    
    // Player info
    memcpy(lobby->owner_name, playerName, 0x81);  // +0x18 (max 129 chars)
    lobby->owner_steam_id = ownerSteamId;         // +0x1FE0
    lobby->is_own_lobby   = 1;                    // +0x1FF9
    
    // ═══════════════════════════════════════════════
    // HARDCODED SERVER DATA
    // ═══════════════════════════════════════════════
    
    // Matchmaking server hostname
    memcpy(lobby + 0x99, "online-fix.me", 0x1F40);    // 8KB buffer
    
    // Server URL
    memcpy(lobby + 0x251C, "https://online-fix.me", 0x100);
    
    // Server port: 1337 (0x539) — stored in FOUR different fields
    *(uint32_t*)(lobby + 0x1FE8) = 0x539;   // Port copy 1
    *(uint32_t*)(lobby + 0x1FEC) = 0x539;   // Port copy 2
    *(uint32_t*)(lobby + 0x1FF0) = 0x539;   // Port copy 3
    *(uint64_t*)(lobby + 0x261C) = 0x539;   // Port copy 4 (64-bit)
    
    // Lobby tags — probably for filtering or identification
    memcpy(lobby + 0x1FFB, "sexual,content", 0x401);
    
    // Ping value — hardcoded as float 1337.0
    *(uint32_t*)(lobby + 0x2624) = 0x44a72000;  // IEEE 754: 1337.0f
    
    // ═══════════════════════════════════════════════
    // SEND TO NETWORK
    // ═══════════════════════════════════════════════
    
    EnterCriticalSection(&net->lock);
    int64_t seq = ++net->sequence_counter;
    LeaveCriticalSection(&net->lock);
    
    // Channel 0xD4A (3402) = lobby create/join
    EnqueuePacket(net, lobby, 0x2638, seq, 0xD4A);
    
    return seq;
}
```

### Lobby Data Structure Map

```
Offset    Size     Field
───────────────────────────────────────────────
0x0000    8        Lobby ID (uint64)
0x0008    8        State (1=active, 2=creating)
0x0010    4        AppID source
0x0014    4        AppID destination
0x0018    129      Player name (char[])
0x0099    8000     Server host: "online-fix.me"
0x1FE0    8        Owner's SteamID (uint64)
0x1FE8    4        Port (1337)
0x1FEC    4        Port (1337) copy
0x1FF0    4        Port (1337) copy
0x1FF4    4        Lobby index
0x1FF9    1        Is own lobby flag (0/1)
0x1FFB    1025     Tags: "sexual,content"
0x2400    16       Reserved
0x2514    8        Timestamp or zero
0x251C    256      URL: "https://online-fix.me"
0x261C    8        Port (1337, 64-bit)
0x2624    4        Ping (float 1337.0 = 0x44a72000)
0x2628    4        Additional flags
```

### Network Channels

| Channel ID | Decimal | Purpose |
|------------|---------|---------|
| 0xD49 | 3401 | Lobby update packets (0x118 bytes) |
| 0xD4A | 3402 | Lobby create/join (0x2638 bytes) |

### URLs Found in Binary (.rdata, plaintext)

| Address | URL | Purpose |
|---------|-----|---------|
| `0x180225770` | `https://api.steampowered.com/` | Achievement/stats queries |
| `0x180225B10` | `online-fix.me` | DNS hostname for matchmaking |
| `0x180225B60` | `https://online-fix.me` | Full server URL |
| `0x1802262D0` | `https://cdn.akamai.steamstatic.com/steam/apps/` | Game image CDN |
| `0x180274932` | `http://www.openssl.org/support/faq.html` | OpenSSL reference (unused) |

**No encrypted URLs were found** — all URLs are stored as plaintext in the `.rdata` section. XOR analysis (single-byte with all 255 keys) confirmed no additional hidden URLs.

### Steam CDN Image Download

```c
// sub_1800553A0 — Get game header image URL
// Decompiled with IDA Pro 9.3

bool GetGameHeaderImage(void* this, uint64_t lobbyId,
                         char* url_out, int max_len) {
    int appId = config->appid;
    
    // Build CDN URL
    std::string url = "https://cdn.akamai.steamstatic.com/steam/apps/"
                    + std::to_string(appId)
                    + "/header.jpg";
    
    strncpy(url_out, url.c_str(), max_len);
    return true;
}
```

### Activation Fallback

If OnlineFix can't establish a session, it falls back to Steam's install mechanism:

```c
// sub_180060580 — Steam activation fallback
// Decompiled with IDA Pro 9.3

void OnlineFix_ActivateViaSteam(void) {
    int appId = config->appid;
    
    // Launch Steam's install protocol handler
    // "steam://install/4218620"
    char url[64];
    sprintf(url, "steam://install/%d", appId);
    ShellExecuteA(NULL, "open", url, NULL, NULL, 0);
    
    // Wait for Steam to respond
    Sleep(2000);  // 2 seconds
    
    // Show instructions
    MessageBoxA(NULL,
        "Please start downloading of the showed up game in "
        "the steam for a few seconds, then stop downloading",
        "Steamworks Fix Activation",
        MB_ICONINFORMATION);
    
    // User must restart the game
    ExitProcess(0);
}
```

This activation mechanism is how OnlineFix creates the local cache files Steam needs. By briefly starting a download of the game via `steam://install/`, Steam creates the necessary `appmanifest` and cache entries that OnlineFix later uses for emulation.

---

## 10. Configuration System

### OnlineFix.ini Structure

```ini
[Main]
RealAppId=4218620           ; The game's real Steam AppID
FakeAppId=480               ; What Steam sees (480 = Spacewar)
Language=                   ; Override language (empty = use Steam's)
BuildId=0                   ; Game build version
InstallDir=                 ; Override install directory
UnlockAllDLC=false          ; Report all DLC as owned
ExtraProtection=false       ; Hide DLL from module list (anti-cheat evasion)
PhotonIntegration=false     ; Modify AppID inside auth tickets (Photon games)
EmulateTicket=false         ; Download tickets from online-fix.me servers

[Interfaces]
Apps=true                   ; Enable ISteamApps emulation
User=true                   ; Enable ISteamUser emulation
Utils=true                  ; Enable ISteamUtils emulation
Friends=true                ; Enable ISteamFriends emulation
RemoteStorage=true          ; Enable ISteamRemoteStorage emulation
UserStats=true              ; Enable ISteamUserStats emulation
UGC=true                    ; Enable ISteamUGC emulation
Inventory=true              ; Enable ISteamInventory emulation
AppTicket=true              ; Enable ISteamAppTicket emulation

[DLC]
; DLC entries: id=name
; Only used when UnlockAllDLC=false

[Hashes]
0=<512-bit hash>            ; Integrity check (SHA-512 of game EXE or related file)
```

### INI Loading Code

```c
// FUN_18004cf30 — Load OnlineFix.ini
// Decompiled with Ghidra 12.2

void OnlineFix_InitConfig(OnlineFixConfig* config, const char* ini_path) {
    memset(config, 0, sizeof(OnlineFixConfig));
    
    // Create 3 CSimpleIni parser instances (0x40 bytes each)
    // Parser 0: main config
    // Parser 1: DLC list
    // Parser 2: hashes
    for (int i = 0; i < 3; i++) {
        config->ini_parser[i] = new CSimpleIni();
    }
    
    // Load the INI file
    int result = config->ini_parser[0]->LoadFile(ini_path);
    
    if (result != 0) {
        DWORD err = GetLastError();
        char msg[256];
        sprintf(msg, "Failed to load OnlineFix.ini.\nError code: %d", err);
        MessageBoxA(NULL, msg, "Error", MB_ICONERROR);
        ExitProcess(1);
    }
    
    // Read configuration values
    // Some values are decoded with XOR (xorps instruction at 0x18004D3F6)
    config->real_appid = ini->GetLongValue("Main", "RealAppId", 0);
    config->fake_appid = ini->GetLongValue("Main", "FakeAppId", 480);
    config->unlock_all_dlc = ini->GetBoolValue("Main", "UnlockAllDLC", false);
    config->extra_protection = ini->GetBoolValue("Main", "ExtraProtection", false);
    config->emulate_ticket = ini->GetBoolValue("Main", "EmulateTicket", false);
    // ... etc.
}
```

### Local Data Storage

OnlineFix creates a persistent data directory at `C:\Users\Public\Documents\OnlineFix\<AppID>\`:

```
C:\Users\Public\Documents\OnlineFix\
└── 4218620\                          (per-game, by AppID)
    ├── Saves\                        Save game files
    ├── Stats\
    │   ├── Stats.ini                 Player statistics
    │   └── Achievements.ini          Achievement progress
    ├── Inventory\
    │   └── inventory.json            Emulated inventory
    └── Workshop\                     Workshop/mod content
```

---

## 11. VMProtect-Protected Sections

### PE Section Layout

| Section | Virtual Size | Raw Size | Entropy | Contents |
|---------|-------------|----------|---------|----------|
| .text | 1.73 MB | **0** | — | Application code (empty on disk, decrypted at runtime) |
| .rdata | 595 KB | **0** | — | Read-only data (empty on disk) |
| .data | 313 KB | **0** | — | Global variables (empty on disk) |
| .pdata | 80 KB | **0** | — | Exception handling data (empty on disk) |
| .ofme0 | 7.1 MB | **0** | — | VMProtect virtualized code (unpacked at runtime) |
| .ofme1 | 152 B | 512 B | 0.39 | VMProtect control data |
| **.ofme2** | 13 MB | 13 MB | **7.68** | Encrypted stub — **this is what runs first** |

The entry point (`0x16B6810`) is in `.ofme2`. When Windows loads the DLL:

1. `.ofme2` stub runs first (13 MB of encrypted/compressed code)
2. Decrypts `.text`, `.rdata`, `.data`, `.pdata` into their virtual addresses
3. Unpacks `.ofme0` with the virtualized function bodies
4. Transfers control to the real DllMain in `.text`

### What's Hidden in VMProtect

The `.ofme0` and `.ofme2` sections contain ~19 MB of virtualized code. The VMProtect bytecode interpreter makes these sections impossible to decompile statically. Known functionality hidden here includes:

- **DNS resolution**: `getaddrinfo("online-fix.me")` via WS2_32.dll
- **Socket setup**: `WSAIoctl` for keep-alive, timeouts
- **Connection handshake** with `online-fix.me:1337`
- **Matchmaking protocol** — packet format, encryption, auth
- **P2P relay** logic between players
- **Anti-tampering**: Thread suspension, VirtualProtect modifications, context manipulation
- **Hook installation**: The actual MinHook `MH_EnableHook` calls

### Cross-References from .text to VMProtect

272 cross-references from `.text` to VMProtect sections were identified (271 unique entry points). Key ones:

| .text address | VMProtect address | Purpose |
|---------------|-------------------|---------|
| `FUN_180051810` | `0x180971E33` | Network initialization |
| `FUN_180051810` | `0x1809542D9` | Protocol initialization |
| `FUN_180051810` | `0x18091E16D` | Steam service emulation |
| `FUN_1800518DE` | `0x18094888C` | Hook installation |
| `FUN_1800518DE` | `0x1809921D7` | Callback system activation |

### Anti-Tampering Mechanism

```c
// Reconstructed from VMProtect .ofme0 behavior
// This is what VMProtect uses to safely patch code at runtime

void VMProtect_SafePatch(void* target, void* replacement, size_t size) {
    // 1. Enumerate all threads
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
    
    THREADENTRY32 te;
    te.dwSize = sizeof(te);
    Thread32First(snap, &te);
    
    do {
        if (te.th32OwnerProcessID == GetCurrentProcessId()) {
            HANDLE hThread = OpenThread(THREAD_ALL_ACCESS, FALSE,
                                        te.th32ThreadID);
            
            // 2. Suspend each thread
            SuspendThread(hThread);
            
            // 3. Check if thread's RIP is in the zone being patched
            CONTEXT ctx;
            ctx.ContextFlags = CONTEXT_CONTROL;
            GetThreadContext(hThread, &ctx);
            
            if (ctx.Rip >= (DWORD64)target &&
                ctx.Rip < (DWORD64)target + size) {
                // Adjust RIP to point to the trampoline
                ctx.Rip = (DWORD64)trampoline;
                SetThreadContext(hThread, &ctx);
            }
        }
    } while (Thread32Next(snap, &te));
    
    // 4. Make target writable
    DWORD oldProtect;
    VirtualProtect(target, size, PAGE_EXECUTE_READWRITE, &oldProtect);
    
    // 5. Write the hook (JMP to replacement)
    memcpy(target, replacement, size);
    
    // 6. Restore protection and flush cache
    VirtualProtect(target, size, oldProtect, &oldProtect);
    FlushInstructionCache(GetCurrentProcess(), target, size);
    
    // 7. Resume all threads
    // (reverse iteration)
    ResumeThread(hThread);
    // ...
}
```

### Import Resolution

OnlineFix's IAT is minimal — only 1 function per DLL:

| DLL | Imported Function | Actual Usage |
|-----|-------------------|-------------|
| KERNEL32 | `GetModuleHandleA` | Standard API (hundreds of functions resolved at runtime) |
| USER32 | `GetUserObjectInformationW` | MessageBoxA/W loaded dynamically |
| SHELL32 | `SHGetSpecialFolderPathA` | ShellExecuteA loaded dynamically |
| WS2_32 | Ordinal #10 | Networking (sockets, getaddrinfo, etc.) |
| WLDAP32 | Ordinal #27 | LDAP (probably from statically linked libcurl) |
| ADVAPI32 | `RegisterEventSourceW` | Registry functions loaded dynamically |

All real imports are resolved at runtime by the VMProtect stub, using a custom import section `.newimp` instead of the standard IAT.

---

## 12. StubDRM — Steamstub DRM Bypass

StubDRM is a separate DLL that bypasses Valve's Steamstub DRM protection. Some games encrypt their `.text` section and place the entry point in a `.bind` section that decrypts the code at startup.

### How Steamstub DRM Works

1. The PE file has a `.bind` section containing the DRM stub
2. The entry point is in `.bind`, not in `.text`
3. At startup, the `.bind` code contacts Steam to verify ownership
4. If verified, it decrypts the `.text` section and jumps to the Original Entry Point (OEP)
5. If not verified, it terminates with "Application load error V:0000065432"

### How StubDRM Bypasses It

The real OnlineFix's StubDRM uses a **proactive approach**: it decrypts the `.text` section itself (from a pre-extracted copy) and redirects the entry point before the DRM code ever runs.

```c
// StubDRM proactive bypass — reconstructed from analysis

BOOL WINAPI DllMain(HINSTANCE hinstDLL, DWORD fdwReason, LPVOID lpvReserved) {
    if (fdwReason != DLL_PROCESS_ATTACH) return TRUE;
    
    // Get the game's base address
    BYTE* exe_base = (BYTE*)GetModuleHandle(NULL);
    
    if (OEP_RVA != 0) {
        // Try proactive decryption
        if (try_proactive_decrypt(exe_base)) {
            // Success: .text decrypted, EP redirected
            // DRM code in .bind will never execute
        }
    }
    
    return TRUE;
}

bool try_proactive_decrypt(BYTE* exe_base) {
    // 1. Read the pre-extracted .text section from disk
    FILE* f = fopen("text_section.bin", "rb");
    if (!f) return false;
    
    // Get file size
    fseek(f, 0, SEEK_END);
    size_t text_size = ftell(f);
    fseek(f, 0, SEEK_SET);
    
    BYTE* clean_text = malloc(text_size);
    fread(clean_text, 1, text_size, f);
    fclose(f);
    
    // 2. Find the .text section in the PE headers
    IMAGE_DOS_HEADER* dos = (IMAGE_DOS_HEADER*)exe_base;
    IMAGE_NT_HEADERS* nt = (IMAGE_NT_HEADERS*)(exe_base + dos->e_lfanew);
    IMAGE_SECTION_HEADER* sections = IMAGE_FIRST_SECTION(nt);
    
    for (int i = 0; i < nt->FileHeader.NumberOfSections; i++) {
        if (memcmp(sections[i].Name, ".text", 5) == 0) {
            BYTE* text_va = exe_base + sections[i].VirtualAddress;
            
            // 3. Make .text writable
            DWORD oldProtect;
            VirtualProtect(text_va, text_size, PAGE_EXECUTE_READWRITE, &oldProtect);
            
            // 4. Overwrite encrypted .text with clean copy
            memcpy(text_va, clean_text, text_size);
            
            // 5. Restore protection
            VirtualProtect(text_va, text_size, oldProtect, &oldProtect);
            break;
        }
    }
    
    free(clean_text);
    
    // 6. Redirect Entry Point to OEP
    DWORD ep_rva = nt->OptionalHeader.AddressOfEntryPoint;
    if (ep_rva != OEP_RVA) {
        BYTE* ep = exe_base + ep_rva;
        BYTE* oep = exe_base + OEP_RVA;
        
        // Write a 5-byte relative JMP from current EP to OEP
        // E9 xx xx xx xx
        int32_t rel = (int32_t)((intptr_t)oep - (intptr_t)(ep + 5));
        BYTE jmp[5] = {0xE9, 0, 0, 0, 0};
        memcpy(jmp + 1, &rel, 4);
        
        DWORD oldProtect;
        VirtualProtect(ep, 5, PAGE_EXECUTE_READWRITE, &oldProtect);
        memcpy(ep, jmp, 5);
        VirtualProtect(ep, 5, oldProtect, &oldProtect);
    }
    
    return true;
}
```

### TLS Callback Complication

Some versions of Steamstub use **TLS callbacks** (Thread Local Storage) that execute **before DllMain**. These callbacks can:

1. Remove the `.bind` section from the in-memory section table
2. Change the entry point RVA in the in-memory PE headers

This means that by the time StubDRM's DllMain runs, it cannot find `.bind` via runtime inspection. The solution is to use **compile-time constants** for the OEP, extracted from an unpacked copy of the EXE (using Steamless).

### PE Import Patching for Non-winmm Games

Games that don't load `winmm.dll` need a different injection method. The real OnlineFix handles this by patching the PE import table of `steam_api64.dll`:

```
Before patching:
  steam_api64.dll imports → KERNEL32.dll, USER32.dll

After patching:
  steam_api64.dll imports → KERNEL32.dll, USER32.dll, 
                            OnlineFix64.dll (fake import),
                            StubDRM64.dll (fake import)
```

A new PE section (`.ofpat`) is added containing the fake import directory entries. When Windows loads `steam_api64.dll`, the loader automatically loads `OnlineFix64.dll` and `StubDRM64.dll` as dependencies — no `winmm.dll` proxy needed.

---

## 13. Steam API Proxy Mode

For games where modifying the loading chain isn't possible, OnlineFix offers a **proxy mode**: the `steam_api64.dll` in the game directory is replaced with a custom proxy that forwards all 1,000+ exported functions to the original (renamed to `steam_api64_o.dll`).

### Proxy Architecture

```
Before:
  Game.exe → steam_api64.dll (Valve's)

After:
  Game.exe → steam_api64.dll (proxy) → steam_api64_o.dll (Valve's, renamed)
                │
                ├── Forwards ~1000 exports via ASM JMP stubs
                ├── Hooks specific functions (TerminateGameConnection, etc.)
                └── Embeds OnlineFix-like functionality
```

### Export Forwarding (Assembly Stubs)

Each forwarded function is a small assembly stub:

```asm
; x64 forwarding stub (14 bytes)
SteamAPI_Init:
    mov rax, [rel steam_api64_o_SteamAPI_Init]   ; Load real function address
    jmp rax                                        ; Jump to it

; x86 forwarding stub (6 bytes)  
SteamAPI_Init:
    push [steam_api64_o_SteamAPI_Init]            ; Push real function address
    ret                                            ; "Return" to it (effectively a jump)
```

### Hookable Functions

Certain functions are hooked rather than forwarded, to inject OnlineFix behavior:

- `SteamAPI_Init` / `SteamAPI_InitSafe` — Set up the interception
- `SteamAPI_RestartAppIfNecessary` — Always return false
- `SteamInternal_CreateInterface` — Return wrapped interfaces
- `Steam_TerminateGameConnection` — Prevent DNS crashes on restart
- `Steam_InitiateGameConnection` — Custom connection handling

---

## 14. Security Analysis

### Risk Assessment

| DLL | Risk Level | Reasoning |
|-----|-----------|-----------|
| `steam_api64.dll` | **None** | Valve's original, digitally signed, unmodified |
| `SteamOverlay64.dll` | **Low** | Unsigned, but fully readable, simple and coherent logic |
| `winmm.dll` | **Medium** | Loads any DLL from `dlllist.txt` — supply chain risk |
| `OnlineFix64.dll` | **Medium-High** | VMProtect sections, disabled SSL verification, outdated libraries |

### What Was NOT Found (in readable code)

- No personal data exfiltration
- No persistence mechanism (no autorun, no services)
- No malicious registry modifications
- No code injection into other processes
- No executable downloads from the internet
- No keylogging or screen capture
- No cryptocurrency mining

### What WAS Found

| Finding | Details |
|---------|---------|
| **Disabled SSL verification** | `SSL_VERIFYPEER=0, SSL_VERIFYHOST=0` in all HTTPS requests. Vulnerable to Man-in-the-Middle attacks |
| **Hardcoded API key** | `601537ADF3EFEFEEFE45CF7FD37A5C66` — Steam Web API key embedded in binary |
| **Outdated OpenSSL** | Version 1.0.2r (end-of-life since December 2019) — known vulnerabilities |
| **Outdated libcurl** | Version 7.58.0 (2018) — multiple CVEs in older versions |
| **Network communication** | Connects to `online-fix.me:1337` via raw TCP sockets |
| **HTTP to Steam API** | Sends AppID and API key to `api.steampowered.com` |
| **EMT download** | With `EmulateTicket=true`, downloads data from `ftp.online-fix.me:2053` |
| **Antivirus detection** | Malwarebytes flags as `RiskWare.GameHack` |
| **19 MB virtualized code** | `.ofme0`/`.ofme2` sections contain code that cannot be audited |
| **Process manipulation** | VMProtect sections use `SuspendThread`, `SetThreadContext` for anti-tampering |
| **Module hiding** | `ExtraProtection=true` removes the DLL from the process module list |

### Anti-Debug Features

- `IsDebuggerPresent` check
- `INT 3` (breakpoint) on initialization failures
- VMProtect bytecode virtualization prevents dynamic analysis
- Custom import resolution via `.newimp` section instead of standard IAT

---

## 15. File Hashes & Versions

### DLL Hashes

| File | SHA-256 |
|------|---------|
| `steam_api64.dll` | `670d654aa3255c5061cf0236a1cdbb2f5076cbd5ae44f613b6f4921558e83e2d` |
| `winmm.dll` | `063a8d5e57cd760a8eafb3573146cc97e18180412a5a0efc23614e23dc1a2568` |
| `SteamOverlay64.dll` | `f784b4b85b627c7ea541bd2a90c9fc6e9736a0731707c31265aa86fe684dc2df` |
| `OnlineFix64.dll` | `9de5b13972a09cfc5b058a2f0dba37a3627b31169632603ca819d1f1c5f56036` |

### Compilation Dates

| File | Compiled | Compiler |
|------|----------|----------|
| `winmm.dll` | 2026-05-11 16:22:30 UTC | MSVC |
| `SteamOverlay64.dll` | 2023-09-04 | MSVC |
| `steam_api64.dll` | 2024-11-05 | MSVC (Valve) |
| `OnlineFix64.dll` | 2026-11-04 13:31:43 UTC | MSVC + VMProtect 3.x |

### Source Files

| File | Size | Description |
|------|------|-------------|
| `onlinefix/OnlineFix64_ghidra.c` | 15.1 MB (423,012 lines) | Full Ghidra decompilation — best quality |
| `onlinefix/OnlineFix64_key_functions.c` | 1.7 MB (40,000 lines) | OnlineFix functions only (no libraries) |
| `onlinefix/OnlineFix64_annotated.c` | 13.2 MB (306,000 lines) | Annotated Capstone output |
| `onlinefix/OnlineFix64_source.c` | 13.2 MB (305,886 lines) | Raw Capstone decompilation |
| `steam_api64/steam_api64_ida_decompiled.c` | — | Valve's official API (IDA Pro) |
| `winmm/winmm_ida_decompiled.c` | — | DLL Loader (IDA Pro) |
| `steamoverlay/SteamOverlay64_ida_decompiled.c` | — | Overlay loader (IDA Pro) |

### Complete Communication Protocol Summary

```
┌──────────────────────────────────────────────────────────────────────┐
│                    COMPLETE COMMUNICATION FLOW                        │
│                                                                      │
│  PHASE 1: INITIALIZATION (DllMain)                                   │
│  ─────────────────────────────────                                   │
│  FUN_18004cf30 → Load OnlineFix.ini (CSimpleIni parser)             │
│  FUN_18004c890 → Init API context (key + base URL)                  │
│  FUN_180051810 → Network init (→ VMProtect .ofme0)                  │
│    ├─ getaddrinfo("online-fix.me")                                   │
│    ├─ WSAIoctl (socket configuration)                                │
│    └─ Handshake with online-fix.me:1337                             │
│  FUN_1800518de → Post-init (→ VMProtect .ofme0)                     │
│    ├─ Install MinHook detours                                        │
│    └─ Activate callback system                                       │
│                                                                      │
│  PHASE 2: STEAM EMULATION (Runtime)                                  │
│  ──────────────────────────────────                                  │
│  CreateInterface @ 0x18005FF70 → Interface factory                   │
│    ├─ 17 SteamClient versions (007-023, skip 022)                   │
│    └─ Each creates 32-byte wrapper with emulated vtable              │
│  ForwardCall @ 0x18005F1B0 → vtable dispatch                        │
│    ├─ ctx → real_vtable → call [rax + offset]                       │
│    └─ Fallback: load real steamclient64.dll                          │
│                                                                      │
│  PHASE 3: MULTIPLAYER (Lobby + Matchmaking)                          │
│  ──────────────────────────────────────────                          │
│  sub_180055690 → Build lobby struct (0x2638 = 9784 bytes)           │
│    ├─ server = "online-fix.me"                                       │
│    ├─ port = 1337 (0x539) in 4+ fields                              │
│    └─ Enqueue on channel 0xD4A (3402)                               │
│  FUN_180051650 → Thread-safe packet queue                            │
│    └─ VMProtect (.ofme0) consumes queue, sends via sockets          │
│                                                                      │
│  PHASE 4: HTTP (Steam Web API + CDN)                                 │
│  ────────────────────────────────────                                │
│  FUN_18004c900 → HTTP GET via libcurl (NOT virtualized)             │
│    ├─ URL: api.steampowered.com/ISteamUserStats/...                 │
│    ├─ key=601537ADF3EFEFEEFE45CF7FD37A5C66                          │
│    ├─ SSL verification: DISABLED                                     │
│    └─ Response parsed with nlohmann/json 3.11.2                      │
│  sub_1800553A0 → Game images from Steam CDN                         │
│                                                                      │
│  PHASE 5: FALLBACK                                                   │
│  ─────────────────                                                   │
│  sub_180060580 → Launch steam://install/{APPID}                      │
│    └─ User must start+stop download, then restart game              │
│                                                                      │
│  PROTECTION                                                          │
│  ──────────                                                          │
│  Anti-tampering: thread suspension + VirtualProtect + SetThreadCtx  │
│  Anti-debug: IsDebuggerPresent + INT 3 + VMProtect virtualization   │
│  Imports: .newimp section (not standard IAT)                         │
│  272 cross-refs from .text → VMProtect (271 unique entry points)    │
└──────────────────────────────────────────────────────────────────────┘
```

---

## Legal Notice

Using these DLLs violates Steam's Terms of Service and may result in account sanctions, including VAC bans. This analysis is purely educational and was conducted via static analysis without executing any of the analyzed binaries.

---

*Analysis performed with Ghidra 12.2, IDA Pro 9.3, and Capstone 5.0. The VMProtect-protected sections (.ofme0, .ofme2) remain unanalyzable via static methods — dynamic analysis in an isolated VM with memory dumping tools (x64dbg + Scylla) would be required to decompile those sections.*
