# OpenOnlineFix — Continuation Guide

This guide explains the full architecture, known issues, and how to continue development on another Claude account or with a local LLM (Ollama).

---

## Architecture Overview

### Three Modes

1. **Hook Mode** (default): Uses `winmm.dll` proxy as a DLL loader. When the game starts, Windows loads our `winmm.dll` instead of the system one. Our DLL reads `dlllist.txt` and loads each DLL listed (SteamOverlay, OnlineFix, StubDRM). OnlineFix polls for `steam_api64.dll` to appear, then hooks its functions and vtables.

2. **Proxy Mode**: Replaces `steam_api64.dll` (or `steam_api.dll` for x86) with our proxy DLL. The original is renamed to `steam_api64_o.dll`. Our proxy exports every function from the original DLL using assembly `jmp` stubs, but intercepts key functions (Init, RestartAppIfNecessary, RunCallbacks, ManualDispatch, etc.).

3. **Emulator Mode**: Uses Goldberg Steam Emulator (GBE) by detanup01. No Steam needed. LAN multiplayer only.

### DLL Chain (Hook Mode)

```
Game.exe
  → loads winmm.dll (our proxy, forwarding all real winmm exports to winmm_o.dll)
    → reads dlllist.txt
    → LoadLibrary("SteamOverlay64.dll")
      → loads Steam's GameOverlayRenderer64.dll for Shift+Tab
    → LoadLibrary("OnlineFix64.dll")
      → hooks LoadLibrary to intercept steam_api64.dll loading
      → watcher thread polls GetModuleHandle("steam_api64.dll") every 100ms for 120s
      → when found: hooks SteamAPI functions + patches ISteamClient/ISteamApps vtables
      → hooks ISteamApps::BIsSubscribed to return true
      → hooks ISteamApps::GetAppOwner to return current Steam user
      → local achievement/stats storage in %PUBLIC%\Documents\OnlineFix\<AppID>\Stats\
    → LoadLibrary("StubDRM64.dll") [only if Steamstub DRM detected]
      → bypasses Steamstub DRM (see DRM section)
```

### DLL Chain (Proxy Mode)

```
Game.exe
  → loads steam_api64.dll (OUR proxy)
    → LoadLibrary("steam_api64_o.dll") (original Valve DLL)
    → all 300+ exports → jmp [real_func] assembly stubs
    → intercepted functions:
      → RestartAppIfNecessary(appId): captures real AppID, returns false
      → Init/InitFlat/InitSafe: forward to real (uses AppID 480 from steam_appid.txt)
      → ManualDispatch_GetNextCallback: patches m_nGameID in callbacks 1101/1102/1108
      → RunCallbacks: simple forward
      → ISteamApps_BIsSubscribed: returns true
      → ISteamUser_GetSteamID: forward to real
```

---

## Key Technical Details

### Spacewar AppID 480

All patched games run as Spacewar (AppID 480) on Steam. This lets multiple patched users see each other on Steam's network and send game invites. The `steam_appid.txt` file contains `480`, and our hooks ensure the game's own code sees its real AppID while Steam sees Spacewar.

**OnlineFix.ini** stores both:
```ini
[Main]
RealAppId=105600    ; Game's actual Steam AppID
FakeAppId=480       ; Spacewar — what Steam sees
```

### ManualDispatch Callback Patching (Critical for .NET Games)

Games using Steamworks.NET (like Terraria) use `SteamAPI_ManualDispatch_*` instead of `SteamAPI_RunCallbacks`. When running as Spacewar (480), the `UserStatsReceived_t` callback (ID 1101) has `m_nGameID=480` instead of the real AppID. The game checks `m_nGameID == myAppID` and ignores mismatches, causing an infinite busy-wait.

**Fix** (in `build_steamapi_proxy.py`): Intercept `ManualDispatch_GetNextCallback` and patch callbacks 1101 (UserStatsReceived_t), 1102 (UserStatsStored_t), 1108 (UserStatsUnloaded_t):
- Replace `m_nGameID` from 480 to real AppID (captured from `RestartAppIfNecessary`)
- Force `m_eResult` to 1 (k_EResultOK) for callback 1101

### Steamstub DRM Bypass

Many Steam games use Steamstub DRM. The EXE has a `.bind` section containing encrypted code. On launch, Steamstub's TLS callback decrypts `.text`, removes `.bind` from memory, and validates via Steam.

**Two approaches:**

1. **EXE-swap** (preferred, used in deploy): Replace the game EXE with the Steamless-unpacked version. Original backed up as `Game.exe.drm_backup`. No runtime DRM bypass needed.

2. **Runtime StubDRM** (legacy, for reference): `StubDRM64.dll` reads `text_section.bin` (raw `.text` bytes from unpacked EXE), overwrites the encrypted `.text` in memory, redirects EP to OEP. Requires ASLR relocation fixups on x64.

**EXE-swap is preferred** because:
- Runtime StubDRM has ASLR complications (`.reloc` data directory zeroed by TLS callback)
- Some Steamstub versions use TLS callbacks that run before DllMain
- The unpacked EXE just works

### .NET Game Detection

.NET games (Terraria, etc.) only import `mscoree.dll` — the .NET CLR loads everything at runtime via P/Invoke. `winmm.dll` proxy won't work because the game never imports it. These games MUST use proxy mode.

Detection in `gui.py`: Check if the game's PE imports contain `mscoree.dll` → if yes, force proxy mode.

### PE Import Patching

For games that don't load `winmm.dll` (checked via PE imports), hook mode adds a fake import entry in a new `.ofpat` section. This makes Windows automatically load `OnlineFix64.dll` and `StubDRM64.dll` at startup.

### x86 vs x64 Calling Conventions

x64 uses Microsoft x64 calling convention (first 4 args in RCX, RDX, R8, R9). x86 COM/C++ vtable methods use `__thiscall` (this in ECX). In MSVC, `__thiscall` can't be used as a function pointer type, so we use `__fastcall` with a dummy `edx_unused` parameter:

```c
// x64
typedef bool (__fastcall *fn_BIsSubscribed)(void* self);

// x86
typedef bool (__fastcall *fn_BIsSubscribed)(void* self, void* edx_unused);
```

### Inline Hooking (ihook)

- **x64**: 14-byte absolute jump: `mov rax, addr; jmp rax` (48 B8 xx xx xx xx xx xx xx xx FF E0)
- **x86**: 6-byte push+ret: `push addr; ret` (68 xx xx xx xx C3)

Always `VirtualProtect` to `PAGE_EXECUTE_READWRITE` before patching, restore after.

### UTF-8 BOM in INI Files

`GetPrivateProfileIntA` (Windows API) cannot parse INI files with UTF-8 BOM (EF BB BF bytes at start). Always write INI files with `encoding="ascii"` in Python, never `encoding="utf-8"`.

---

## Known Issues & Solutions

### Game-Specific Issues

| Issue | Cause | Solution |
|-------|-------|----------|
| Terraria hangs with Spacewar | ManualDispatch callbacks have wrong m_nGameID | Callback patching in proxy mode |
| How to Fish crashes with Steam+Spacewar | Steam overlay injection conflicts with Unity unpacked EXE when AppID=480 | Use real AppID (loses Spacewar multiplayer) or run without Steam |
| How to Fish "Application load error" | Steamstub DRM blocks direct launch | EXE-swap with Steamless-unpacked version |
| Bread & Fred error 7000 | No relay server for multiplayer matchmaking | Needs relay server implementation |
| .NET games fail with hook mode | mscoree.dll-only imports, winmm not loaded | Auto-detect .NET → force proxy mode |
| Steam re-downloads patched files | Steam-managed game detects modified DLLs | Set "Only update when I launch it" in Steam |
| crashpad_handler.exe freezes restart | Sentry crash reporter persists between runs | Kill in pre-deploy cleanup |
| Double Shift+Tab browse bug | Game directory sometimes needs two selections | Known Tkinter focus issue |

### Unsolved Problems

1. **Steam Relay**: Real OnlineFix connects to `online-fix.me:1337` for multiplayer relay. This server is VMProtect-protected and cannot be decompiled. We need our own relay server. Games show "Steam Relay Status: Not Connected" without it. **Critical finding**: calling `SteamAPI_ISteamNetworkingUtils_InitRelayNetworkAccess()` with Spacewar (480) causes an ACCESS_VIOLATION crash — Valve's relay network does not support Spacewar. The fix is a custom relay server (see RELAY_SERVER.md for design).

2. **Spacewar + Steam + Unity**: Some Unity games crash intermittently when running as Spacewar (480) with Steam open. The crash is in UnityPlayer.dll's initialization, likely caused by Steam's overlay injection + AppID mismatch. The crash is **intermittent** (~50% of launches). Root cause unknown — timing/race condition. Workaround: retry launch, or use proxy mode.

3. **Unity DLL loading**: Unity loads native plugins from `*_Data/Plugins/x86_64/` BEFORE `winmm.dll` proxy loads OnlineFix64.dll. `GetModuleHandleA("steam_api64.dll")` returns NULL during DllMain (loader lock). **Fix implemented**: `try_load_steam_api_fallback()` searches Unity Plugins paths directly via `LoadLibraryA` with full path. Also `SetDllDirectoryA` adds Plugins dir so Mono P/Invoke can find the DLL.

4. **DllMain loader lock**: Threads created during `DLL_PROCESS_ATTACH` (DllMain) are deadlocked — they can't execute until ALL DllMain calls complete. The watcher thread never ran. **Fix**: do critical work directly in DllMain (unhook LoadLibrary, call fallback load, re-hook) instead of relying on background threads.

5. **SteamOverlay x86**: The overlay builder has hardcoded "SteamOverlay64" strings — x86 overlay tries to load 64-bit renderer.

---

## How to Add a New Game

1. Open `gui.py`, click Browse, select the game directory
2. Auto-detection fills in: architecture, injection method, DRM, AppID
3. If auto-detection fails:
   - Check PE imports manually (`python -c "import pefile; pe=pefile.PE('game.exe'); print([e.dll.decode() for e in pe.DIRECTORY_ENTRY_IMPORT])"`)
   - If `mscoree.dll` in imports → .NET game → proxy mode
   - If `steam_api64.dll` or `steam_api.dll` in imports → has Steam API
   - If `.bind` section in PE → Steamstub DRM → needs StubDRM or EXE-swap
4. Build and deploy
5. Test: game should launch, Shift+Tab should work (Steam must be running)

### Debugging a New Game

Check these log files in the game directory:
- `onlinefix.log` — Hook installation, watcher status, vtable patches
- `steamoverlay.log` — Overlay loading
- `stubdrm.log` — DRM bypass status

Key things to look for:
- "Watcher: steam_api64.dll found at XXX after YYYms" — hooks are working
- "ISteamClient vtable at XXX" — vtable patching successful
- "Local achievement/stats hooks installed" — stats system active

If game crashes:
1. Check if it's a DRM issue (Application load error → needs StubDRM/EXE-swap)
2. Check if it's a .NET game (should be in proxy mode)
3. Check if there's an architecture mismatch (x86 game getting x64 DLLs)
4. Check if Steam is interfering (try without Steam first)

---

## Continuing Development

### On Another Claude Account

Provide this context to the new Claude session:

```
I have a Steam patch tool project at https://github.com/zeyvu/OpenOnlinefix

Clone the repo and read:
1. README.md for project overview
2. docs/CONTINUATION_GUIDE.md for full technical details
3. docs/TECHNICAL_REFERENCE.md for decompilation reference

The tool patches Steam games for multiplayer by hooking Steam API functions.
It runs as Spacewar (AppID 480) so patched users can find each other.

Key files:
- gui.py: Main GUI application with auto-detection
- build_onlinefix.py: OnlineFix DLL (Steam API hooks, achievements, stats)
- build_steamapi_proxy.py: Steam API proxy for .NET games (ManualDispatch patching)
- build_stubdrm.py: Steamstub DRM bypass
- build_winmm_proxy.py: winmm.dll proxy loader

Current status:
- Terraria: WORKS (proxy mode, x86, ManualDispatch patching, Spacewar 480)
- Teardown: WORKS (hook mode, x64, EXE-swap DRM bypass, stable)
- How to Fish: PARTIALLY WORKS (hook mode, x64, Unity game, EXE-swap, intermittent crash ~50%)
  - Root cause: Steam+Spacewar+Unity race condition in UnityPlayer.dll init
  - All hooks install correctly, game runs when it doesn't crash
  - Shift+Tab overlay loads but may not respond
  - Steam Relay shows "Not Connected" (needs custom relay server)
- Bread & Fred: WORKS but error 7000 on multiplayer (needs relay server)

PRIORITY: Build custom relay server to replace online-fix.me:1337.
See docs/RELAY_SERVER.md for the full relay server design and implementation plan.

Please read the full CONTINUATION_GUIDE.md before making changes.
```

### On Ollama (Local LLM)

For using with a local LLM via Ollama:

1. Install Ollama: https://ollama.ai
2. Pull a coding model: `ollama pull deepseek-coder-v2` or `ollama pull codellama:34b`
3. Clone the repo: `git clone https://github.com/zeyvu/OpenOnlinefix.git`
4. Feed the model context:

```
You are helping with a Steam game patching tool. Here is the project structure:

[paste contents of README.md]
[paste contents of docs/CONTINUATION_GUIDE.md]

The code is in Python. Each build_*.py file generates C source code and compiles it 
with MSVC (cl.exe). The GUI is Tkinter.

Key constraints:
- Must compile with MSVC (Visual Studio Build Tools)
- x86 uses __fastcall with dummy edx_unused for vtable hooks
- INI files must be ASCII (no UTF-8 BOM)
- .NET games need proxy mode (not hook mode)
- steam_appid.txt must contain 480 (Spacewar) for multiplayer
- ManualDispatch callback patching is critical for .NET games

What I need help with: [describe your task]
```

**Important for Ollama**: Local LLMs have smaller context windows. Feed one file at a time. Start with the specific `build_*.py` file you're modifying, plus the relevant section of this guide.

### Key Development Principles

1. **Always test with multiple games** — a fix for one game can break another
2. **Hook mode vs Proxy mode** — different games need different approaches, auto-detect handles this
3. **x86 and x64** — every DLL must compile and work on both architectures
4. **DRM handling** — prefer EXE-swap over runtime bypass (simpler, more reliable)
5. **Callback patching** — any game using ManualDispatch needs m_nGameID patching in proxy mode
6. **INI encoding** — always ASCII, never UTF-8 (Windows API can't parse BOM)
7. **Working directory** — some games (Terraria) look for content relative to CWD, not EXE path

---

## Build System

Each `build_*.py` generates C source → compiles with MSVC `cl.exe`:

```
python build_onlinefix.py [--x86]      # Builds OnlineFix64.dll or OnlineFix.dll
python build_steamapi_proxy.py [--x86]  # Builds steamapi_proxy_x64.dll or _x86.dll
python build_winmm_proxy.py [--x86]     # Builds winmm_x64.dll or _x86.dll
python build_stubdrm.py [--x86] [--oep=0x1264] [--unpacked=path]
python build_overlay.py [--x86]         # Builds SteamOverlay64.dll or SteamOverlay.dll
python build_all.py [--x86]             # Builds everything
```

Output goes to `build/` directory. The GUI calls these scripts via `subprocess.run()`.

MSVC is found at: `C:\Program Files\Microsoft Visual Studio\<year>\Community\VC\Auxiliary\Build\vcvars64.bat`

The build scripts search common VS install paths automatically.

---

## File Reference

### Deployed to Game Directory (Hook Mode)
```
winmm.dll           — Our proxy (loads DLLs from dlllist.txt)
winmm_o.dll         — Backup of system winmm.dll
OnlineFix64.dll     — Steam API hooks + achievements
SteamOverlay64.dll  — Loads Steam's overlay renderer
StubDRM64.dll       — DRM bypass (only if Steamstub detected)
text_section.bin    — Raw .text bytes for StubDRM (only if Steamstub)
dlllist.txt         — DLLs to load (one per line)
steam_appid.txt     — "480" (Spacewar)
OnlineFix.ini       — Config (RealAppId, FakeAppId, interfaces)
Game.exe.drm_backup — Original DRM-protected EXE (if EXE-swapped)
```

### Deployed to Game Directory (Proxy Mode)
```
steam_api64.dll     — Our proxy (replaces original)
steam_api64_o.dll   — Original Valve DLL (backed up)
OnlineFix64.dll     — Steam API hooks (loaded via proxy import)
SteamOverlay64.dll  — Overlay loader
steam_appid.txt     — "480"
OnlineFix.ini       — Config
```
