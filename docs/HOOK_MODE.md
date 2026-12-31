# Hook Mode — DLL Proxy Loader

Hook Mode is the original OnlineFix-style approach. Instead of replacing `steam_api64.dll`, it uses a **system DLL proxy** (like `winmm.dll`) to load hook DLLs that modify Steam's behavior at runtime.

---

## Table of Contents

1. [Overview](#1-overview)
2. [How Hook Mode Works](#2-how-hook-mode-works)
3. [The winmm.dll Proxy](#3-the-winmmdll-proxy)
4. [Other Proxy DLLs](#4-other-proxy-dlls)
5. [OnlineFix64.dll — The Hook DLL](#5-onlinefix64dll--the-hook-dll)
6. [DLL Loading Chain](#6-dll-loading-chain)
7. [Hook Mode vs Universal Proxy](#7-hook-mode-vs-universal-proxy)
8. [When to Use Hook Mode](#8-when-to-use-hook-mode)
9. [Build Process](#9-build-process)
10. [Deployment Layout](#10-deployment-layout)
11. [Configuration](#11-configuration)

---

## 1. Overview

Hook Mode works by:
1. Placing a **proxy DLL** (e.g., `winmm.dll`) in the game directory
2. Windows loads our proxy instead of the real system DLL (DLL search order)
3. Our proxy forwards all original functions to the real system DLL
4. Our proxy reads `dlllist.txt` and loads additional DLLs (hook DLLs)
5. The hook DLLs modify Steam's behavior (AppID spoofing, auth bypass)

This is a more complex approach than the Universal Proxy but works for games where replacing `steam_api64.dll` isn't possible (SteamStub DRM, signature checks).

---

## 2. How Hook Mode Works

```
Game.exe loads
    │
    ├── Windows DLL search: finds winmm.dll in game dir (OUR PROXY)
    │   instead of C:\Windows\System32\winmm.dll
    │
    ├── Our winmm.dll:
    │   1. Loads real winmm.dll from System32
    │   2. Resolves all winmm exports → function pointer table
    │   3. Reads dlllist.txt
    │   4. Loads OnlineFix64.dll (from dlllist.txt)
    │   5. Loads SteamOverlay64.dll (from dlllist.txt)
    │   6. Returns — game continues
    │
    ├── Game loads steam_api64.dll (REAL Valve DLL, unmodified)
    │
    └── OnlineFix64.dll hooks steam_api64.dll functions in memory
        ├── Patches AppID to Spacewar (480)
        ├── Hooks auth functions
        └── Hooks ownership checks
```

The key difference from Universal Proxy: the game's original `steam_api64.dll` is **unmodified**. The hooks are applied in-memory after loading.

---

## 3. The winmm.dll Proxy

`winmm.dll` (Windows Multimedia) is loaded by almost every game for audio. By placing our version in the game directory, Windows loads ours first (DLL search order: game directory before System32).

Our `winmm.dll`:
- Exports all ~180 functions from the real `winmm.dll`
- Each export is an ASM thunk: `jmp QWORD PTR [p_originalFunction]`
- Function pointers are resolved at load time from the real `System32\winmm.dll`
- After resolving, reads `dlllist.txt` and loads listed DLLs

```c
// winmm.dll proxy — DllMain
BOOL WINAPI DllMain(HINSTANCE hModule, DWORD reason, LPVOID reserved) {
    if (reason == DLL_PROCESS_ATTACH) {
        // 1. Load real winmm.dll
        g_real_winmm = LoadLibraryA("C:\\Windows\\System32\\winmm.dll");

        // 2. Resolve all function pointers
        p_waveOutOpen = GetProcAddress(g_real_winmm, "waveOutOpen");
        p_midiOutOpen = GetProcAddress(g_real_winmm, "midiOutOpen");
        // ... ~180 more ...

        // 3. Read dlllist.txt and load hook DLLs
        load_dlls_from_list();

        // 4. Set SteamAppId from steam_appid.txt
        set_steam_appid();
    }
}
```

**Zero overhead for audio:** Every `winmm` function call does a single indirect jump to the real function. The game's audio works identically.

---

## 4. Other Proxy DLLs

Some games don't load `winmm.dll`, or they load it too late. Alternative proxy DLLs:

| Proxy DLL | Used By | Notes |
|-----------|---------|-------|
| `winmm.dll` | Most games | Most common, loaded early |
| `dinput8.dll` | DirectInput games | For games that use DirectInput |
| `version.dll` | Some UE4 games | Alternative when winmm doesn't work |

The proxy technique is the same for all — forward original exports, load hook DLLs.

---

## 5. OnlineFix64.dll — The Hook DLL

This is the main hook DLL loaded by the proxy. It:

1. **Hooks steamclient64.dll exports** — intercepts `CreateInterface` to control Steam interface creation
2. **Hooks steam_api64.dll** — patches AppID, auth, and ownership functions in-memory
3. **Registry redirect** — changes `HKCU\Software\Valve\Steam\ActiveProcess\SteamClientDll` to point to our DLL

### Steamclient Hooking

OnlineFix64.dll exports all 41 `steamclient64.dll` functions:

```
Breakpad_SteamMiniDumpInit
Breakpad_SteamSendMiniDump
CreateInterface
Steam_BConnected
Steam_BGetCallback
Steam_BLoggedOn
Steam_CreateSteamPipe
... (41 total)
```

When SteamStub DRM loads `steamclient64.dll`, it finds our DLL instead (via registry redirect). Our DLL forwards all calls to the real steamclient while intercepting `CreateInterface` to control which Steam interfaces the game gets.

### In-Memory Hooks

After loading, OnlineFix64.dll patches the real `steam_api64.dll` in memory:
- `SteamAPI_RestartAppIfNecessary` → returns false
- `SteamAPI_ISteamUtils_GetAppID` → returns RealAppId
- `SteamAPI_ISteamApps_BIsSubscribedApp` → returns true
- `SteamAPI_ISteamUser_BeginAuthSession` → returns OK

These are **IAT hooks** (Import Address Table) or **inline hooks** (overwriting function bytes).

---

## 6. DLL Loading Chain

```
Game.exe
  ├── winmm.dll (OUR PROXY)
  │     ├── Loads real winmm.dll from System32
  │     ├── Reads dlllist.txt:
  │     │     OnlineFix64.dll
  │     │     SteamOverlay64.dll
  │     │     RelayClient64.dll
  │     │     PlayFabBypass.dll      (optional)
  │     │     PhotonAuthBypass.dll   (optional)
  │     ├── Loads each DLL in order
  │     └── Sets SteamAppId env var
  │
  ├── steam_api64.dll (REAL VALVE DLL, unmodified)
  │     └── Hooked in-memory by OnlineFix64.dll
  │
  ├── OnlineFix64.dll
  │     ├── Hooks steam_api64 functions
  │     ├── Redirects steamclient64 registry
  │     └── AppID spoofing + auth bypass
  │
  ├── SteamOverlay64.dll
  │     └── Loads GameOverlayRenderer64.dll from Steam dir
  │
  └── RelayClient64.dll (optional)
        └── Public lobby discovery relay
```

---

## 7. Hook Mode vs Universal Proxy

| Feature | Hook Mode | Universal Proxy |
|---------|-----------|----------------|
| **Approach** | In-memory patching of real DLL | Replace DLL entirely |
| **steam_api64.dll** | Unmodified (real Valve DLL) | Replaced with our proxy |
| **Requires** | Proxy DLL + hook DLLs | Just our DLL + config |
| **Files deployed** | 3-6 DLLs | 2 files (DLL + ini) |
| **SteamStub DRM** | Works (doesn't touch steam_api) | Needs Steamless first |
| **Complexity** | Higher (in-memory hooks) | Lower (simple forwarding) |
| **Stability** | Can break with Steam updates | More stable |
| **Workshop** | No vtable hooking | Full vtable hooking |
| **GameServer retry** | No | Auto-retry with RealAppId |

**Universal Proxy is recommended** for all games where it works. Hook Mode is the fallback for games with DRM or signature checks.

---

## 8. When to Use Hook Mode

- **SteamStub DRM** that can't be removed with Steamless
- **DLL signature verification** that rejects modified steam_api64.dll
- **Games that re-download** steam_api64.dll on launch
- **Legacy games** that were originally patched with OnlineFix's hook mode

---

## 9. Build Process

```powershell
# Build winmm.dll proxy (x64)
python build_hook_mode.py

# Build winmm.dll proxy (x86 for 32-bit games)
python build_hook_mode.py --x86

# Build OnlineFix64.dll hook DLL
python build_onlinefix_hooks.py

# Build SteamOverlay64.dll
python build_overlay.py
```

Each script generates C source + ASM thunks and compiles with MSVC.

---

## 10. Deployment Layout

```
GameFolder/
├── Game.exe
├── steam_api64.dll            ← REAL VALVE DLL (unmodified!)
├── winmm.dll                  ← OUR PROXY (DLL loader)
├── OnlineFix64.dll            ← Steam API hooks
├── SteamOverlay64.dll         ← Overlay loader
├── RelayClient64.dll          ← Relay client (optional)
├── OnlineFix.ini              ← Configuration
├── steam_appid.txt            ← Real game AppID
└── dlllist.txt                ← DLLs to load:
      OnlineFix64.dll
      SteamOverlay64.dll
      RelayClient64.dll
```

---

## 11. Configuration

### dlllist.txt
```
OnlineFix64.dll
SteamOverlay64.dll
RelayClient64.dll
```

One DLL per line. The proxy loads them in order during `DllMain`.

### steam_appid.txt
```
108600
```

The real game AppID. Read by the proxy to set environment variables.

### OnlineFix.ini
Same format as Universal Proxy mode — see [Custom Emulator Guide](CUSTOM_EMU_GUIDE.md#12-configuration-reference).
