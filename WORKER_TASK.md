# Worker Task: Round 12 — Emulator Polish, Performance, GUI, Remaining Games

## Context

Project: `D:\ooo\decompiled\python_reconstruction`
Build: `cd D:\ooo\decompiled\python_reconstruction && python build_custom_emu.py`
VCVARSALL: `C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvarsall.bat`
Steam account: "rut6611" / SteamID 76561198585867570, username "asistant"
GitHub: https://github.com/zeyvu/OpenOnlinefix

### Current Score: 18/23 online working

**ONLINE WORKS (18):** Lethal Company, Stardew Valley, Gamble With Friends, Teardown, Stick Fight, Dome Keeper, RV There Yet, Satisfactory, Barotrauma, REPO, Risk of Rain 2, Ravenswatch, Defilade, Moon Sweepers, Golf With Friends, Bread & Fred, Valheim, Core Keeper

**NEEDS USER TESTING (4):** Necesse (launch_patched.bat), PlateUp (MP test), The Forest (MP host), DRG (tutorial)

**BROKEN:** Terraria (.NET/FNA platform issue, not proxy-related), Project Zomboid (Java crash)

**Emulator:** `build_custom_emu.py` — 1081 lines, transparent proxy. Features: 1,536 forwarded exports, GameServer forwarding, Shutdown no-op, ManualDispatch callback interception, auth forced OK, relay pump throttled, dlllist.txt loader, DisableManualDispatch config option, BOM stripping.

## CRITICAL RULES

- **Close each game after testing**
- **PROHIBITED: Never test Minecraft Dungeons, Minecraft Dungeons II, or sm64coopdx**
- **NEVER test games from D:\SteamLibrary — only C:\Games**
- **Each game MUST use its own original valve DLL**
- **Don't break the 18 games that are already working**

---

## Task 1: Emulator Performance Improvements

### 1a. Reduce DLL Size
Current proxy is ~185KB (x64). Optimize:
- Remove unused includes and pragmas
- Strip debug symbols in release build: add `/O2 /GS- /GL` to cl.exe flags
- Use `/link /OPT:REF /OPT:ICF /LTCG` for linker optimization
- Target: under 150KB x64, under 120KB x86

### 1b. Faster Init
- Profile init time: add timestamps to emu.log for each init phase
  ```
  [0.000] DllMain enter
  [0.012] OnlineFix.ini parsed
  [0.015] valve DLL loaded
  [0.089] valve init called
  [0.102] post_init done
  ```
- Optimize BOM stripping: only strip if first 3 bytes are EF BB BF, avoid creating temp file if no BOM
- Lazy-load relay DLL: don't load on init, load on first RunCallbacks call

### 1c. Reduce CPU Usage During Gameplay
- Current relay pump is throttled to 100ms — verify this is working properly
- RunCallbacks should do minimal work when no callbacks are pending
- Log fflush should happen at most every 5 seconds, not every write
- If `pfn_relay_pump` is NULL, skip the timer check entirely (avoid GetTickCount call)

### 1d. Memory Usage
- Don't keep the entire .ini file in memory after parsing
- Free the BOM temp file path string after init
- Use stack allocation where possible instead of heap for small buffers

### 1e. Thread Safety
- Ensure init/shutdown are protected against concurrent calls (some games call Init from multiple threads)
- Use InterlockedCompareExchange for the `g_inited` flag
- Ensure emu_log is thread-safe (use a critical section or just accept potential interleaving)

---

## Task 2: Emulator Robustness Improvements

### 2a. Better Error Handling
- If valve DLL fails to load: log the actual Windows error code (`GetLastError()`) and the full path tried
- If valve DLL has no specific export: log it once per export (not every call), use a "warned" bitfield
- If OnlineFix.ini is missing: use sensible defaults (RealAppId from steam_appid.txt, FakeAppId=480)
- If steam_appid.txt exists but OnlineFix.ini doesn't: auto-create OnlineFix.ini from steam_appid.txt

### 2b. Auto-Detect Missing Config
If OnlineFix.ini doesn't have RealAppId:
1. Check `steam_appid.txt` in game dir
2. Check parent directories for `steam_appid.txt`
3. Fall back to 480 (but warn in log)

### 2c. Graceful Fallback for Missing Exports
When a game calls an export that isn't in the valve DLL:
- Currently crashes. Instead: log a warning and return a safe default (0, NULL, or false)
- Use `__declspec(dllexport)` stubs for the most common missing ones:
  - `SteamAPI_GetHSteamPipe` → return 1
  - `SteamAPI_GetHSteamUser` → return 1
  - `SteamAPI_ISteamClient_*` → return NULL (interface not available)
  - Any unknown → log and return 0

### 2d. Version Logging
Add to emu.log header on init:
```
[EMU] Universal Proxy v1.0 (build 2026-12-29)
[EMU] Architecture: x64
[EMU] Overrides: 40, Forwarded: 1536
[EMU] Config: RealAppId=892970, FakeAppId=480, Language=english
[EMU] Valve DLL: steam_api64_valve.dll (320KB)
[EMU] Extra DLLs: PlayFabBypass.dll
```

### 2e. Config Improvements
Add optional OnlineFix.ini settings:
```ini
[Main]
RealAppId=892970
FakeAppId=480
Language=english
DisableManualDispatch=0     ; already exists
DisableOverlay=0            ; NEW: skip overlay-related env vars
DisableRelay=0              ; NEW: skip relay DLL loading
LogLevel=1                  ; NEW: 0=errors only, 1=normal, 2=verbose
GameServerForward=1         ; NEW: forward GameServer_Init to valve (default 1)
```

---

## Task 3: Fix Remaining Games

### 3a. Project Zomboid (AppID 108600) — Java Crash
- Previous diagnosis: Java crash on launch
- Try: run from command line to capture Java error output
  ```
  cd C:\Games\projectzomboid\steamapps\common\Project Zomboid\
  ProjectZomboid64.exe 2>&1 | tee zomboid_log.txt
  ```
- Check if there's a `launch_patched.bat` like Necesse (may need java.library.path fix)
- Project Zomboid's Java loads native DLLs from specific paths
- If the game's own native DLL search path doesn't include the proxy location, it won't find our DLL
- Try the same approach as Necesse: create a `launch_patched.bat` that sets `java.library.path`

### 3b. Terraria (AppID 105600) — .NET/FNA Freeze
- Previous diagnosis: even original valve DLL exits immediately, .NET/FNA platform issue
- With DisableManualDispatch=1 it still freezes
- This might need the x86 proxy to handle FNA's specific init sequence differently
- Try: add a special FNA mode that:
  1. Skips ALL ManualDispatch overrides
  2. Doesn't modify RunCallbacks behavior (pure passthrough to valve)
  3. Only overrides: RestartAppIfNecessary, GetAppID, BIsSubscribed
  4. Minimal intervention — let the valve DLL handle almost everything
- If even that doesn't work: Terraria may be incompatible with the proxy approach on x86

### 3c. Invisible Overlay Investigation
Games with INVISIBLE overlay: Lethal Company, Gamble With Friends
- These work online fine, overlay just doesn't render visually
- Check: is `SteamOverlayGameId` env var set correctly to 480?
- Check: does `SteamAPI_ISteamUtils_IsOverlayEnabled` return true?
- Try: set `SteamOverlayGameId` before DllMain (in DllAttach) instead of after
- Low priority since games work, but would be nice to fix

---

## Task 4: Universal Auto-Patch GUI — Full Working Version

### Current State:
`gui.py` (~3200+ lines) has "Universal Proxy" mode added. Needs to be fully tested and working.

### Test the GUI end-to-end:
1. `cd D:\ooo\decompiled\python_reconstruction && python gui.py`
2. Does it open? Any import errors?
3. Select "Universal Proxy" mode (should be a radio button or tab)

### Test Patch Flow:
4. Click Browse → navigate to `C:\Games\lethalcompany\steamapps\common\Lethal Company\`
5. Does it detect: steam_api64.dll, AppID 1966720, x64, Unity?
6. Click **Patch**:
   - Does it build the proxy? (or use pre-built)
   - Does it rename original DLL → `_valve.dll`?
   - Does it copy proxy DLL?
   - Does it create `OnlineFix.ini` with correct AppID?
7. Click **Restore**:
   - Does it restore original DLL?
   - Does it clean up OnlineFix.ini, emu.log, steam_appid.txt?

### Test on Multiple Games:
8. Repeat for: Satisfactory (UE5), Teardown (custom engine), Bread & Fred (x86)
9. Each should auto-detect correctly

### Fix if Broken:
If the GUI doesn't work, fix these requirements:
- **Auto-detect steam_api DLL location**: search recursively in game folder
- **Auto-detect AppID**: from steam_appid.txt, or from folder structure, or from built-in lookup table
- **Auto-detect architecture**: read PE header of the found DLL (x64 vs x86)
- **Handle x86**: deploy x86 proxy + `steam_api_valve.dll` (not x64)
- **Handle SteamStub**: detect SteamStub in exe (PE overlay), offer to run Steamless
- **Handle Photon/PlayFab**: detect `PhotonRealtime.dll` or `PlayFab*.dll` in Managed folder, auto-deploy bypass DLLs via dlllist.txt
- **Batch scan**: scan all `C:\Games\*\steamapps\common\*\` folders, list all patchable games
- **Status display**: show each game as patched/unpatched/broken
- **One-click patch all**: patch all unpatched games with one button

### GUI Polish:
- Show progress bar during patching
- Show emu.log preview after patching (last 10 lines)
- "Launch Game" button that runs the correct exe
- "Open Game Folder" button
- Color-coded status: green (patched+working), yellow (patched+unknown), red (unpatched)

---

## Task 5: Update Documentation

### Update docs/GAME_STATUS.md
Full table with ALL games and current status:
```
| Game | AppID | Emu Status | Overlay | MP | Auth | Notes |
```

### Update docs/CUSTOM_EMU_ARCHITECTURE.md
Add sections for:
- Performance optimizations (relay throttle, log throttle, no overlay DLL)
- dlllist.txt system
- DisableManualDispatch option
- PlayFab/Photon bypass integration
- GameServer forwarding

### Update README.md
- Game status table: 18+ online working
- Architecture diagram or summary
- Quick start instructions
- Build instructions

---

## Task 6: Push to GitHub

**DO LAST**

1. `cd D:\ooo\decompiled\python_reconstruction`
2. Review changes: `git diff --stat`
3. `git add` only source files (no DLLs, no build artifacts)
4. Commit: meaningful message describing Round 12 changes
5. `git push origin main`

---

## Priority Order

1. **Task 1** — Performance improvements (makes everything better)
2. **Task 2** — Robustness improvements (fewer crashes, better logging)
3. **Task 3** — Fix remaining games (Zomboid, Terraria, invisible overlay)
4. **Task 4** — GUI fully working and tested
5. **Task 5** — Documentation update
6. **Task 6** — GitHub push

## Success Criteria

- **DLL size reduced** (target: <150KB x64)
- **Init time logged** with timestamps
- **CPU usage reduced** during gameplay (no unnecessary work in RunCallbacks)
- **Version + config logged** in emu.log header
- **At least 1 more broken game fixed** (Zomboid or Terraria)
- **GUI tested end-to-end** — patch + restore works on 3+ games
- **No regressions** — all 18 working games still work
- **GitHub pushed** with all changes
- Results at bottom of this file
