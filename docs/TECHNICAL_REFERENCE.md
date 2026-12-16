# OnlineFix Patch Builder — Technical Reference

> Full documentation of the reconstructed Steam patch system.
> Last updated: 2026-12-16

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [Modes of Operation](#2-modes-of-operation)
3. [DLL Components](#3-dll-components)
4. [Detection System](#4-detection-system)
5. [Build Pipeline](#5-build-pipeline)
6. [Deploy Pipeline](#6-deploy-pipeline)
7. [DRM Bypass (StubDRM)](#7-drm-bypass-stubdrm)
8. [Steam API Hooking (OnlineFix)](#8-steam-api-hooking-onlinefix)
9. [Steam API Proxy](#9-steam-api-proxy)
10. [Architecture Support (x86/x64)](#10-architecture-support-x86x64)
11. [Known Issues & Edge Cases](#11-known-issues--edge-cases)
12. [Tools & Dependencies](#12-tools--dependencies)
13. [File Reference](#13-file-reference)

---

## 1. System Overview

The OnlineFix Patch Builder reconstructs the OnlineFix Steam patching system. It allows games to run with Steam multiplayer features (friends, lobby, overlay) by intercepting Steam API calls and redirecting them through the real Steam client under a different AppID (Spacewar, 480).

**Core principle**: The game runs as Spacewar (AppID 480) on Steam, but our DLLs intercept `ISteamApps::GetAppId()` and similar calls to return the game's real AppID. This lets Steam handle networking, friends, and overlay while the game thinks it's running legitimately.

### How it reaches the game

There are two injection paths:

```
Hook Mode:                              Proxy Mode:
  Game.exe                                Game.exe
    └─ imports winmm.dll (our proxy)        └─ imports steam_api64.dll (our proxy)
         └─ DllMain reads dlllist.txt            └─ PE import table has:
              └─ LoadLibrary:                         ├─ OnlineFix64.dll
                   ├─ SteamOverlay64.dll               ├─ StubDRM64.dll (if DRM)
                   ├─ OnlineFix64.dll                  └─ forwards calls to steam_api64_o.dll
                   └─ StubDRM64.dll (if DRM)
```

---

## 2. Modes of Operation

### Hook Mode (real Steam)
- **Injection**: `winmm.dll` proxy in game directory
- **How it works**: Our `winmm.dll` replaces the system one. Windows loads it because it's in the game directory (DLL search order). Its `DllMain` reads `dlllist.txt` and `LoadLibrary`s each DLL listed.
- **When to use**: Game imports `winmm.dll` directly OR indirectly (most games via DirectSound/Unity)
- **Steam API**: The real `steam_api64.dll` is untouched. OnlineFix hooks `LoadLibraryA/W/ExW` in `kernelbase.dll` to intercept when `steamclient64.dll` loads, then hooks functions inside it.
- **Requires**: Steam running, game launched through Steam (or with `steam_appid.txt`)
- **Limitation**: Doesn't work for .NET games or games that never load `winmm.dll`

### Proxy Mode (real Steam)
- **Injection**: Our DLL replaces `steam_api64.dll` (or `steam_api.dll` for x86)
- **How it works**: Our proxy DLL exports all 1000+ Steam API functions. Each export is a `jmp` stub to the real DLL (renamed to `steam_api64_o.dll`). The proxy's PE import table includes `OnlineFix64.dll` and `StubDRM64.dll` as fake imports, so Windows loads them automatically.
- **When to use**: Game has Steamstub DRM, or game is .NET (doesn't load `winmm.dll`), or hook mode fails
- **Steam API**: Our proxy intercepts specific functions (ownership, AppID, DLC) and forwards the rest
- **Requires**: Steam running
- **Note**: For Steam-managed games (in a Steam library folder with `appmanifest_*.acf`), Steam may re-download the replaced DLL. Disable auto-updates or launch EXE directly.

### Emulator Mode (no Steam, LAN)
- **Injection**: Same as hook mode (`winmm.dll`) but loads GBE (Goldberg Steam Emulator) instead
- **How it works**: GBE replaces Steam entirely. No Steam client needed. LAN multiplayer only.
- **When to use**: No Steam available, LAN-only multiplayer desired
- **Requires**: Nothing (fully offline)

---

## 3. DLL Components

### winmm.dll — Hook Injector
- **Tag**: `[HOOK]` — only used in hook mode
- **Source**: `build_winmm_proxy.py`
- **Purpose**: Proxy for the system `winmm.dll`. Forwards all winmm functions to the real DLL (`winmm_o.dll`)
- **DllMain behavior**:
  1. Loads real `winmm.dll` from `C:\Windows\System32` (x64) or `SysWOW64` (x86)
  2. Writes `steam_appid.txt` with fake AppID (480)
  3. Reads `dlllist.txt` from game directory
  4. `LoadLibrary` each DLL listed
  5. Logs everything to `winmm_proxy.log`

### steam_api64.dll / steam_api.dll — Steam API Proxy
- **Tag**: `[PROXY]` — only used in proxy mode
- **Source**: `build_steamapi_proxy.py`
- **Purpose**: Drop-in replacement for the game's Steam API DLL
- **How exports work**: Each of the 1000+ Steam API exports is a naked function containing a single `jmp` instruction to the corresponding function in `steam_api64_o.dll` (the renamed original)
- **Hookable functions**: A subset of exports (`ALL_HOOKABLE` set) are wrapped with C functions that check if OnlineFix wants to intercept them. These include:
  - `SteamAPI_ISteamApps_BIsSubscribedApp` — ownership spoofing
  - `SteamAPI_ISteamApps_GetAppID` — AppID redirection
  - `SteamAPI_ISteamApps_BGetDLCDataByIndex` — DLC unlock
  - `SteamAPI_ISteamUser_GetSteamID` — ID management
  - `Steam_TerminateGameConnection` — crash prevention (hooked to prevent DNS crash on restart)
- **PE import trick**: The proxy's PE import table includes fake imports for `OnlineFix64.dll` and `StubDRM64.dll`. These DLLs don't export anything the proxy uses — the import is just to make Windows load them automatically via the PE loader.
- **Process blocking**: `CreateProcessA/W` hooked to block `steam.exe` and `crashpad_handler.exe` launches

### OnlineFix64.dll / OnlineFix.dll — Steam API Interceptor
- **Tag**: `[BOTH]` — used in hook and proxy mode
- **Source**: `build_onlinefix.py`
- **Purpose**: The core patching DLL. Hooks Steam API functions to redirect AppID, spoof ownership, etc.
- **DllMain behavior**:
  1. Reads `OnlineFix.ini` for config (RealAppId, FakeAppId, UnlockAllDLC)
  2. Writes `steam_appid.txt` = FakeAppId (480)
  3. Finds real `steamclient64.dll` path from registry (`HKLM\Software\Valve\Steam\InstallPath`)
  4. Hooks `LoadLibraryA`, `LoadLibraryW`, `LoadLibraryExW` in `kernelbase.dll`
  5. Starts watcher thread for `steam_api64.dll`
  6. Logs to `onlinefix.log`
- **Inline hooks (x64)**: 14-byte absolute jump: `mov rax, addr; jmp rax`
- **Inline hooks (x86)**: 6-byte push+ret: `push addr; ret`
- **What gets hooked in steamclient64.dll**:
  - `Steam_TerminateGameConnection` — returns 0 instead of calling real function (prevents DNS crash on game restart)
  - `Steam_InitiateGameConnection` — may also be hooked for connection management
- **LoadLibrary hooks**: When any DLL is loaded, checks if it's `steamclient64.dll`. If so, hooks `Steam_TerminateGameConnection` inside it.
- **Registry redirect**: Redirects `HKCU\Software\Valve\Steam\Apps\{RealAppId}` reads to show the game as installed/owned

### SteamOverlay64.dll / SteamOverlay.dll — Overlay Marker
- **Tag**: `[BOTH]` — used in hook and proxy mode
- **Source**: `build_overlay.py`
- **Purpose**: Placeholder DLL that signals to the Steam overlay that our patch is active
- **Minimal**: Just a DllMain that logs and returns TRUE

### StubDRM64.dll / StubDRM.dll — Steamstub DRM Bypass
- **Tag**: `[BOTH]` — used when game has Steamstub DRM
- **Source**: `build_stubdrm.py`
- **Purpose**: Bypasses Steamstub DRM protection. See [Section 7](#7-drm-bypass-stubdrm) for details.

---

## 4. Detection System

The GUI auto-detects game configuration when you browse to a game directory or click "Detect".

### Detection flow (`_full_detect` in gui.py)

```
1. Find game EXE (largest .exe, skip installers)
2. detect_pe_arch(exe) → x86 or x64
3. detect_pe_imports(exe) → list of imported DLLs
4. detect_has_bind_section(exe) → Steamstub DRM check
5. detect_injection_method(exe) → hook or proxy
6. Background: search_steam_appid(game_name) → real AppID
7. Background: run_steamless(exe) → OEP + text_section.bin
```

### Injection method detection (`detect_injection_method`)

Priority order:
1. **has_steam AND has_steamstub** → proxy (DRM games need proxy for PE import patching)
2. **is_dotnet AND has_steam** → proxy (.NET games don't load winmm.dll)
3. **imports_winmm** → hook (guaranteed to work)
4. **has_steam** → hook (winmm.dll loaded indirectly by most games)
5. **default** → hook

Where:
- `has_steam` = game imports `steam_api(64).dll` OR `steam_api(64).dll` exists in game directory
- `has_steamstub` = PE has `.bind` section AND entry point is inside `.bind`
- `is_dotnet` = game imports `mscoree.dll` (the .NET CLR host)
- `imports_winmm` = game directly imports `winmm.dll`

### .NET game detection

.NET games (like Terraria) import only `mscoree.dll`. The CLR loads all other DLLs at runtime via P/Invoke, not PE imports. `winmm.dll` proxy won't work because nothing in the dependency chain triggers its load. These games must use proxy mode.

### Steamstub DRM detection

Steamstub adds a `.bind` section to the PE file and sets the entry point to code inside `.bind`. The `.bind` code decrypts the `.text` section at runtime and jumps to the real entry point (OEP).

Detection checks:
1. PE has a section named `.bind`
2. `AddressOfEntryPoint` falls within `.bind`'s virtual address range

If detected, Steamless runs in background to unpack the EXE and extract the OEP.

### Steam AppID auto-search

Queries `https://store.steampowered.com/api/storesearch/?term={name}&l=en&cc=US` to find the real Steam AppID. Prefers exact name match, falls back to first result.

### Generation counter

Background threads (AppID search, Steamless unpack) check a generation counter (`_detect_gen`) before updating the GUI. If the user switches to a different game before the background task finishes, the stale results are discarded.

---

## 5. Build Pipeline

Each DLL is compiled from generated C source code using TCC (Tiny C Compiler).

### Build flow

```
gui.py Build button
  → For each checked DLL:
      1. Python script generates C source code
      2. Writes .c file to build/ directory
      3. Calls tcc.exe to compile: tcc -shared -o DLL source.c
      4. Verifies output DLL architecture matches target
```

### Compiler: TCC

- Path: `tools/tcc/tcc.exe` (x64) or `tools/tcc32/tcc.exe` (x86)
- Flags: `-shared` (DLL output), `-lkernel32 -luser32 -ladvapi32 -lshell32`
- No Visual Studio or MSVC required

### StubDRM build specifics

When `--unpacked=path` is provided:
1. Opens the Steamless-unpacked EXE with pefile
2. Finds the `.text` section
3. Extracts raw `.text` bytes → saves as `build/text_section.bin`
4. Embeds `OEP_RVA` and `TEXT_RVA` as `#define` constants in the C source
5. The resulting DLL reads `text_section.bin` at runtime to decrypt `.text`

---

## 6. Deploy Pipeline

### Pre-deploy cleanup (automatic)

Before every deploy, the tool now:
1. **Kills the game process** (taskkill /F /IM game.exe)
2. **Kills crashpad_handler.exe** if running
3. **Removes old patch files**: winmm.dll, winmm_o.dll, steam_api*_o.dll, OnlineFix*.dll, StubDRM*.dll, SteamOverlay*.dll, OnlineFix.ini, dlllist.txt, steam_appid.txt, text_section.bin, and log files

### Hook mode deploy

1. Copy system `winmm.dll` → `winmm_o.dll` (backup)
2. Copy built `winmm.dll` proxy to game directory
3. Copy `SteamOverlay64.dll`, `OnlineFix64.dll` to game directory
4. If StubDRM checked: copy `StubDRM64.dll` and `text_section.bin`
5. Write `dlllist.txt` listing DLLs for winmm to load
6. Write `OnlineFix.ini` with AppID config
7. Write `steam_appid.txt` with fake AppID (480)
8. Verify all deployed DLLs match target architecture

### Proxy mode deploy

1. Rename original `steam_api64.dll` → `steam_api64_o.dll` (backup, with retry)
2. Copy built proxy DLL as `steam_api64.dll` (with retry on locked file)
3. Write `steam_appid.txt`
4. If StubDRM: copy `StubDRM64.dll` and `text_section.bin`
5. Copy `OnlineFix64.dll` (loaded via PE import in proxy)
6. Copy `SteamOverlay64.dll`
7. Write `OnlineFix.ini`

### Steam-managed game warning

If the game is in a Steam library folder (detected by `appmanifest_*.acf` in parent steamapps directory), the deploy logs a warning: Steam may re-download replaced files. Workaround: set Updates > "Only update when I launch it" in Steam, or launch the game EXE directly.

---

## 7. DRM Bypass (StubDRM)

### What is Steamstub DRM

Steamstub is Valve's basic DRM protection:
- Adds a `.bind` section to the game EXE
- Encrypts the `.text` section (game code)
- Sets the PE entry point to code in `.bind`
- At runtime, `.bind` contacts Steam to verify ownership, then decrypts `.text` and jumps to the real OEP

### Our bypass: Proactive decryption

StubDRM64.dll runs in `DllMain` (before the game's entry point):

```
1. GetModuleHandle(NULL) → get game EXE base address
2. Read text_section.bin from game directory
3. VirtualProtect .text to PAGE_EXECUTE_READWRITE
4. memcpy text_section.bin over .text (decrypt)
5. VirtualProtect .text back to original protection
6. FlushInstructionCache
7. Read current EP from PE header (may differ from on-disk due to TLS callbacks)
8. If EP ≠ OEP: patch EP with jmp to OEP (5-byte relative jump: E9 xx xx xx xx)
```

The DRM code in `.bind` never executes because:
- `.text` is already decrypted (no need for Steam verification)
- EP is redirected to OEP (skips `.bind` entirely)

### TLS callback handling

Some Steamstub versions use TLS callbacks (run before DllMain) to:
- Modify the in-memory PE headers
- Remove `.bind` from the section table
- Change the recorded entry point

Our StubDRM handles this by:
- Checking `OEP_RVA` (compile-time constant) instead of searching for `.bind`
- Patching whatever the current EP is, not just if it's in `.bind`

### Steamless integration

[Steamless](https://github.com/atom0s/Steamless) by atom0s unpacks Steamstub-protected EXEs:
- Location: `tools/Steamless/Steamless.CLI.exe`
- Called automatically during detection
- Produces `Game.exe.unpacked.exe` in the game directory
- The unpacked EXE has decrypted `.text` and the real OEP
- `get_oep_from_unpacked()` reads the OEP from the unpacked PE header

### Additional protections

StubDRM also:
- **Blocks steam.exe launches** via `ShellExecuteA/W` hooks (prevents "buy this game" popups)
- **Blocks crashpad_handler.exe** via `CreateProcessA/W` hooks (prevents crash reporter persistence causing freeze on restart)
- **Cleans sentry crash state** on startup: deletes `.sentry-native` directory and `%LOCALAPPDATA%\{game}\crash`

---

## 8. Steam API Hooking (OnlineFix)

### Inline hooking technique

**x64 (14 bytes)**:
```asm
mov rax, target_addr    ; 48 B8 xx xx xx xx xx xx xx xx
jmp rax                 ; FF E0
```

**x86 (6 bytes)**:
```asm
push target_addr        ; 68 xx xx xx xx
ret                     ; C3
```

The original bytes are saved and restored when calling the real function (trampoline pattern: unhook → call original → rehook).

### What gets hooked

| Target DLL | Function | Purpose |
|---|---|---|
| kernelbase.dll | LoadLibraryA | Intercept DLL loads, detect steamclient64.dll |
| kernelbase.dll | LoadLibraryW | Same (wide string version) |
| kernelbase.dll | LoadLibraryExW | Same (extended version) |
| steamclient64.dll | Steam_TerminateGameConnection | Return 0 to prevent DNS crash on restart |
| shell32.dll | ShellExecuteA/W | Block steam:// URLs |
| kernel32.dll | CreateProcessA/W | Block steam.exe / crashpad_handler.exe |

### OnlineFix.ini config

```ini
[Main]
RealAppId=1167630        # Game's real Steam AppID
FakeAppId=480            # Spacewar (what Steam sees)
Language=english         # Optional language override
BuildId=0
InstallDir=
UnlockAllDLC=false       # If true, all DLC appears owned

[Misc]
ExtraProtection=false
PhotonIntegration=false
EmulateTicket=false

[Interfaces]
Apps=true                # Hook ISteamApps (AppID, ownership, DLC)
User=true                # Hook ISteamUser
Utils=true               # Hook ISteamUtils
Storage=true             # Hook ISteamRemoteStorage
UserStats=true           # Hook ISteamUserStats
Friends=true             # Hook ISteamFriends
UGC=true                 # Hook ISteamUGC
Inventory=true           # Hook ISteamInventory
AppTicket=true           # Hook ISteamAppTicket
```

---

## 9. Steam API Proxy

### Export forwarding

The proxy DLL must export every function that `steam_api64.dll` exports (1000+). Most are pure assembly stubs:

```asm
; x64 example
jmp qword ptr [rip + offset]    ; FF 25 xx xx xx xx
; where offset points to the real function address in steam_api64_o.dll
```

The build script:
1. Reads all exports from the real `steam_api64.dll` using pefile
2. For each export, generates either:
   - A hookable C wrapper (if in `ALL_HOOKABLE` set)
   - A naked jmp stub (for all others)
3. Creates a `.def` file listing all exports

### Hookable vs non-hookable

The `ALL_HOOKABLE` set defines which Steam API functions get C wrappers that OnlineFix can intercept. Functions not in this set are pure jmp stubs with zero overhead.

### PE import patching

The proxy DLL's PE import table is modified to include fake imports:
```
IMPORT_DIRECTORY:
  steam_api64_o.dll  → real Steam API (the renamed original)
  OnlineFix64.dll    → our interceptor (fake import, just for auto-load)
  StubDRM64.dll      → DRM bypass (fake import, only if DRM detected)
```

The `.ofpat` section is added to hold the new import directory entries.

---

## 10. Architecture Support (x86/x64)

| Component | x64 | x86 |
|---|---|---|
| winmm.dll | From System32 | From SysWOW64 |
| steam_api DLL | steam_api64.dll | steam_api.dll |
| Suffix | 64 (OnlineFix64.dll) | none (OnlineFix.dll) |
| Hook size | 14 bytes (mov rax; jmp rax) | 6 bytes (push; ret) |
| TCC compiler | tools/tcc/tcc.exe | tools/tcc32/tcc.exe |
| PE magic | 0x020b (PE32+) | 0x010b (PE32) |

Detection: `detect_pe_arch()` reads `PE.OPTIONAL_HEADER.Magic` from the game EXE.

---

## 11. Known Issues & Edge Cases

### Games that don't import winmm.dll
Some games (like Teardown) don't import `winmm.dll` directly or indirectly. Hook mode won't work. Use proxy mode.

### .NET games (Terraria)
.NET games import only `mscoree.dll`. The CLR loads everything at runtime. Hook mode fails. Auto-detected: proxy mode is selected.

### Steamstub TLS callbacks
Some Steamstub versions modify in-memory PE headers via TLS callbacks before DllMain runs. The `.bind` section becomes invisible. StubDRM now uses compile-time OEP instead of runtime `.bind` detection.

### Steam-managed games
Games in Steam library folders (with `appmanifest_*.acf`) may have replaced DLLs re-downloaded by Steam. Workaround: disable auto-updates.

### Restart crash (DNS)
`Steam_TerminateGameConnection` in `steamclient64.dll` causes a DNS-related crash when the game restarts. Hooked to return 0.

### crashpad_handler.exe persistence
Sentry's crash reporter persists between game runs. If still running from a previous session, the game freezes on restart. Blocked via `CreateProcessA/W` hooks + sentry state cleanup.

### Stale text_section.bin
When switching between games, old `text_section.bin` from a different game could be deployed. Fixed: automatically deleted when browsing to a new game directory.

---

## 12. Tools & Dependencies

| Tool | Location | Purpose |
|---|---|---|
| TCC (x64) | tools/tcc/tcc.exe | C compiler for x64 DLLs |
| TCC (x86) | tools/tcc32/tcc.exe | C compiler for x86 DLLs |
| Steamless CLI | tools/Steamless/Steamless.CLI.exe | Steamstub unpacker (OEP + .text extraction) |
| pefile | Python package | PE file analysis |
| Python 3.x | System | GUI and build scripts |

### Python files

| File | Purpose |
|---|---|
| `gui.py` | Main GUI application (~1600 lines) |
| `build_winmm_proxy.py` | Generates winmm.dll proxy C source + compiles |
| `build_onlinefix.py` | Generates OnlineFix DLL C source + compiles |
| `build_steamapi_proxy.py` | Generates Steam API proxy C source + compiles |
| `build_stubdrm.py` | Generates StubDRM DLL C source + compiles |
| `build_overlay.py` | Generates SteamOverlay placeholder DLL |

---

## 13. File Reference

### Files deployed to game directory

**Hook mode**:
```
game_dir/
  winmm.dll              ← our proxy (loads other DLLs)
  winmm_o.dll            ← backup of system winmm.dll
  SteamOverlay64.dll     ← overlay marker
  OnlineFix64.dll        ← Steam API interceptor
  StubDRM64.dll          ← DRM bypass (if Steamstub detected)
  text_section.bin        ← decrypted .text section (if DRM)
  dlllist.txt            ← list of DLLs for winmm to load
  OnlineFix.ini          ← config (AppIDs, settings)
  steam_appid.txt        ← "480" (Spacewar)
```

**Proxy mode**:
```
game_dir/
  steam_api64.dll        ← our proxy (replaces original)
  steam_api64_o.dll      ← backup of original steam_api64.dll
  SteamOverlay64.dll     ← overlay marker
  OnlineFix64.dll        ← loaded via PE import in proxy
  StubDRM64.dll          ← loaded via PE import (if DRM)
  text_section.bin        ← decrypted .text section (if DRM)
  OnlineFix.ini          ← config
  steam_appid.txt        ← "480"
```

### Build artifacts

```
build/
  winmm_x64.dll / winmm_x86.dll
  steamapi_proxy_x64.dll / steamapi_proxy_x86.dll
  OnlineFix64.dll / OnlineFix.dll
  StubDRM64.dll / StubDRM.dll
  SteamOverlay64.dll / SteamOverlay.dll
  text_section.bin       ← extracted from Steamless unpack
  *.c                    ← generated C source files
```

### Log files (in game directory, for debugging)

```
winmm_proxy.log          ← winmm proxy loading log
onlinefix.log            ← OnlineFix hook/intercept log
stubdrm.log              ← StubDRM DRM bypass log
steamoverlay.log         ← Overlay marker log
```

---

## Appendix: Game Compatibility Matrix

| Game | Arch | Mode | DRM | Steam API Location | Notes |
|---|---|---|---|---|---|
| How to Fish | x64 | Hook | Steamstub | `_Data/Plugins/x86_64/` | Unity game, 2 PE imports only |
| Teardown | x64 | Proxy | Steamstub | Game root | 34 PE imports, needs proxy for DRM |
| Terraria | x86 | Proxy | None | Game root | .NET game, winmm won't load |
