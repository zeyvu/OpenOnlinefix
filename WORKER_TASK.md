# Worker Task: Round 11 — Reach 23 Games, Performance Polish, Universal GUI

## Context

Project: `D:\ooo\decompiled\python_reconstruction`
Build: `cd D:\ooo\decompiled\python_reconstruction && python build_custom_emu.py`
VCVARSALL: `C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvarsall.bat`
Steam account: "rut6611" / SteamID 76561198585867570, username "asistant"
GitHub: https://github.com/zeyvu/OpenOnlinefix

### Emulator Architecture (after Round 10):
- `build_custom_emu.py` — 1033 lines, transparent proxy generator
- Generates C source + .def file, compiles with cl.exe
- Overrides: init, AppID, subscriptions, DLC, UGC, auth, GameServer, ManualDispatch
- 1,536 exports forwarded via .def file (expanded union from 36 valve DLLs)
- SteamAPI_Shutdown = no-op (fixes Init→Shutdown→Init games)
- `g_valve_ever_inited` flag prevents re-calling valve init
- No SteamOverlay DLL loaded (valve DLL handles overlay)
- Relay pump throttled to 100ms
- Log fflush throttled
- GameServer_Init/InitSafe/Init_V2 all forwarded
- BeginAuthSession forced OK, ManualDispatch callback 143/207 intercepted
- dlllist.txt loader for extra DLLs (used for PhotonAuthBypass.dll on REPO)

### Current Score: 15/23 online working

**ONLINE WORKS (15):** Lethal Company, Stardew Valley, Gamble With Friends, Teardown, Stick Fight, Dome Keeper, RV There Yet, Satisfactory, Barotrauma, REPO, Risk of Rain 2, Ravenswatch, Defilade, Moon Sweepers, Golf With Friends

**JUST FIXED — NEED RE-TEST (2):** The Forest, Project Zomboid (GameServer forwarding added)

**LAUNCHES OK — NEED FIXES (5):**
- PlateUp — menu bug (was crashing, now launches)
- Bread & Fred — menu bug (x86)
- DRG — loads fine, just needs tutorial to unlock MP
- Cuphead — local co-op only, counts as working (launches + overlay fine)
- Factorio — server-side ticket verify (same as Valheim)

**SERVER AUTH BLOCKED (2):** Valheim (PlayFab), Core Keeper (PlayFab) — need Mono patching

**BROKEN — USER REINSTALLING (2):** Necesse (corrupted), Terraria (x86 freeze)

**SKIP:** Bodycam (not installed), Meccha Chameleon (EOS-only)

## CRITICAL RULES

- **Close each game after testing**
- **PROHIBITED: Never test Minecraft Dungeons, Minecraft Dungeons II, or sm64coopdx**
- **NEVER test games from D:\SteamLibrary**
- **Only test games in C:\Games**
- **Teardown: use `teardown.exe.unpacked.exe`**
- **Each game MUST use its own original valve DLL**
- **Don't break the 15 games that are already online working**

---

## Task 1: Re-test The Forest + Project Zomboid (Quick Wins → 17)

These had GameServer forwarding added in Round 9/10 but were never re-tested. Should be working now.

### The Forest (AppID 242760)
1. Find game: `C:\Games\theforest\steamapps\common\TheForest\`
2. Verify proxy deployed: `steam_api64_valve.dll` exists alongside our `steam_api64.dll`
3. Launch game exe
4. Shift+Tab → overlay check
5. Multiplayer → **Host a game**
6. Does the server create? Can you see lobby?
7. Check emu.log for GameServer_Init result
8. Close game

### Project Zomboid (AppID 108600)
1. Find game: `C:\Games\projectzomboid\steamapps\common\Project Zomboid\`
2. Launch game exe
3. Try **hosting** a server (not just joining)
4. Check emu.log
5. Close game

**Expected: both should work now → score goes to 17**

---

## Task 2: Fix PlateUp Menu Bug (→ 18)

**AppID:** 1599600
**Problem:** Game launches but has a "menu bug" — unclear what exactly. Investigate.

### Steps:
1. Launch PlateUp from `C:\Games\plateup\steamapps\common\PlateUp\`
2. What exactly happens at the menu? Screenshot or describe.
3. Check emu.log for errors or unusual calls
4. Common Unity game issues:
   - Photon/PUN networking — if PlateUp uses Photon, it might need `PhotonAuthBypass.dll` like REPO
   - Check `PlateUp_Data/Managed/` for `PhotonRealtime.dll`, `Photon3Unity3D.dll`, `PlayFab*.dll`
   - If it has Photon: deploy `PhotonAuthBypass.dll` via dlllist.txt (same as REPO fix)
   - If it has PlayFab: deploy `PlayFabBypass.dll` via dlllist.txt
5. If the menu bug is an overlay conflict: check if the invisible overlay fix helps
6. Test hosting after fix
7. Close game

---

## Task 3: Fix Bread & Fred Menu Bug (→ 19)

**AppID:** 1607680
**Problem:** x86 game, launches but menu bug.

### Steps:
1. Find game: search `C:\Games\breadandfred\` for `steam_api.dll`
2. This is an x86 game — uses `steam_api.dll` / `steam_api_valve.dll`
3. Launch and describe what the menu bug is
4. Check emu.log
5. This game has EOS (Epic Online Services) — check if `EOSSDK-Win32-Shipping.dll` exists
6. If it's a networking issue, might need EOS proxy or auth fix
7. Close game

---

## Task 4: DRG Tutorial Unlock (→ 20)

**AppID:** 548430
**Problem:** Game loads fine with overlay, but MP requires completing the tutorial first.

### Steps:
1. Launch DRG from `C:\Games\deeprockgalactic\steamapps\common\Deep Rock Galactic\`
2. Play through the tutorial (should take 5-10 minutes)
3. After tutorial: go to multiplayer, try hosting a mission
4. Document whether hosting works
5. Close game

If tutorial is too long, check if there's a save file or config that can skip it.

---

## Task 5: Fix Terraria x86 (→ 21) — After User Reinstalls

**AppID:** 105600
**Problem:** x86 game, no window appears. FNA framework freezes after ManualDispatch_Init.

### When the user says Terraria is reinstalled:
1. Find fresh `steam_api.dll` in Terraria folder — this is the valve DLL
2. Rename to `steam_api_valve.dll`
3. Build and deploy x86 proxy
4. Create `OnlineFix.ini` with RealAppId=105600
5. Launch `Terraria.exe`
6. If it freezes again: check emu.log
7. **ManualDispatch issue:** Terraria uses FNA (XNA reimplementation) which may call ManualDispatch in a way that conflicts
   - Try: make ManualDispatch_Init a no-op for x86 games, or detect FNA and skip ManualDispatch
   - FNA games typically use `SteamAPI_RunCallbacks` not ManualDispatch
   - Our proxy might be intercepting ManualDispatch when it shouldn't
8. If the valve DLL's ManualDispatch_Init causes the freeze, override it as a no-op in the proxy
9. Test: does the game window appear? Does it reach main menu?
10. Close game

---

## Task 6: Fix Necesse (→ 22) — After User Reinstalls

**AppID:** 1169040
**Problem:** Java game had corrupted files (NUL bytes in game files).

### When the user says Necesse is reinstalled:
1. Find `steam_api64.dll` in Necesse folder
2. Rename to `steam_api64_valve.dll`
3. Deploy x64 proxy + `OnlineFix.ini` with RealAppId=1169040
4. Launch Necesse (Java game — might be `Necesse.exe` or via a launcher)
5. Java games load steam_api64.dll via JNI — check if init works
6. If it crashes: check emu.log, run from command line to see Java stack trace
7. Java-specific issues:
   - JNI might call exports in unusual order
   - Thread safety: Java has its own threading, init might be called from non-main thread
   - Try adding thread-safety to our init functions if needed
8. Close game

---

## Task 7: Mono Patching for PlayFab Games — Valheim + Core Keeper (→ 23)

**Priority:** This is what gets us to 23. Valheim and Core Keeper both use PlayFab with Steam auth tickets. The tickets are stamped AppID 480, PlayFab rejects them.

### The Fix: PlayFab Mono Bypass

Same approach as the existing `PhotonAuthBypass.dll` but for PlayFab:

1. **Build a `PlayFabBypass.dll`** that does:
   - Wait for `mono-2.0-bdwgc.dll` to load (Unity Mono runtime)
   - Resolve Mono API functions: `mono_get_root_domain`, `mono_thread_attach`, `mono_assembly_loaded`, `mono_assembly_get_image`, `mono_class_from_name`, `mono_class_get_method_from_name`, `mono_compile_method`
   - Wait for `PlayFabClientAPI` assembly to load
   - Find `LoginWithSteam` method
   - JIT compile it, then patch with a 14-byte absolute JMP to redirect to `LoginWithCustomID`
   - Use the player's SteamID as the CustomId (anonymous PlayFab auth, no ticket validation)

2. **Reference code:**
   - `build_playfab_bypass.py` — our existing builder
   - `docs/PLAYFAB_BYPASS.md` — documents the approach
   - `docs/valheim_custom_decompiled.cs` — decompiled reference OnlineFix Custom.dll showing exactly how they do it

3. **Deploy to Valheim:**
   - Build `PlayFabBypass.dll`
   - Copy to Valheim's DLL directory (same as steam_api64.dll)
   - Create/update `dlllist.txt` to include `PlayFabBypass.dll`
   - Launch Valheim
   - "Logging in to backend service..." should now succeed
   - Try hosting a world

4. **Deploy to Core Keeper:**
   - Same approach — check if Core Keeper uses PlayFab the same way
   - Check `CoreKeeper_Data/Managed/` for `PlayFab*.dll` assemblies
   - Deploy bypass, test

### Alternative: Integrate into proxy

Instead of a separate DLL, the Mono patching could be built into `build_custom_emu.py` directly (like the proxy does for GameServer forwarding). This would be cleaner but more complex:
- After valve init, spawn a background thread
- Thread checks for `mono-2.0-bdwgc.dll` → resolve Mono API → wait for PlayFab assembly → patch
- Pro: no extra DLL needed, dlllist.txt not needed
- Con: makes the proxy bigger and game-specific

**Choose whichever approach is faster. The separate DLL via dlllist.txt worked for REPO/Photon, so it's proven.**

---

## Task 8: Performance and Quality Polish

### 8a. Invisible Overlay Fix
Some games have "INVISIBLE" overlay (Lethal Company, Gamble With Friends, Bread & Fred). The overlay loads but doesn't render. These games still count as working, but investigate if there's a fix:
- Could be a focus/Z-order issue
- Could be a DirectX version conflict
- Low priority — games work online regardless

### 8b. Verify All 15 Working Games Still Work
After any code changes, spot-check at least 3 of the 15 working games to make sure nothing broke:
- Teardown (always reliable, good baseline)
- Barotrauma (uses GameServer, good stress test)
- Stick Fight (simple game, fast to test)

### 8c. Emulator Logging Improvements
- Add version string to emu.log header (so we know which build is deployed)
- Log the total number of overridden vs forwarded exports
- Log which dlllist.txt DLLs were loaded

---

## Task 9: Universal Auto-Patch GUI — Full Test

The GUI has "Universal Proxy" mode from Round 8. Test it end to end:

### Test flow:
1. `python gui.py` — does it open?
2. Select "Universal Proxy" mode
3. Browse to a game: `C:\Games\lethalcompany\steamapps\common\Lethal Company\`
4. Does it detect: steam_api64.dll location, AppID, architecture, engine?
5. Click **Patch** — does it:
   - Rename original DLL to `_valve.dll`?
   - Copy proxy DLL?
   - Create `OnlineFix.ini` with correct AppID?
   - Create `steam_appid.txt`?
6. Click **Restore** — does it:
   - Rename `_valve.dll` back?
   - Delete OnlineFix.ini, emu.log, steam_appid.txt?
7. Try **Scan All** (if it exists) — does it find games in `C:\Games\`?
8. Test on 3 different games: one Unity, one UE, one other

### If GUI is broken or incomplete:
Fix it. The user wants one-click patching. Key requirements:
- Browse to any game folder → auto-detect everything → one click to patch
- One click to restore/unpatch
- Batch scan `C:\Games\` to find all patchable games
- Show status: patched/unpatched for each game
- Handle x86 games (use x86 proxy)
- Handle SteamStub games (run Steamless automatically)
- Handle games needing extra DLLs (Photon/PlayFab bypass via dlllist.txt)

---

## Task 10: Push to GitHub

**DO LAST**

1. `cd D:\ooo\decompiled\python_reconstruction`
2. `git add` changed files: `build_custom_emu.py`, `gui.py`, `docs/`, `README.md`, any new bypass DLL builders
3. Don't add: build artifacts, compiled DLLs, temp files, game files
4. Update `README.md` game status table to reflect current 23-game results
5. Commit with descriptive message
6. `git push origin main`

---

## Report Format

```
## Game: <Name>
- Status Before: <what it was>
- Fix Applied: <what changed>
- Status After: ONLINE WORKS / LAUNCHES OK / STILL BROKEN
- Overlay: SPACEWAR / INVISIBLE / NONE
- MP Test: HOST SUCCESS / HOST FAIL / N/A
```

## Priority Order

1. **Task 1** — Re-test Forest + Zomboid (5 min, easy wins → 17)
2. **Task 2** — Fix PlateUp (→ 18)
3. **Task 3** — Fix Bread & Fred (→ 19)
4. **Task 4** — DRG tutorial (→ 20)
5. **Task 7** — PlayFab Mono bypass for Valheim + Core Keeper (→ 22 or 23)
6. **Tasks 5+6** — Terraria + Necesse after user reinstalls (→ 23+)
7. **Task 8** — Performance polish
8. **Task 9** — GUI test
9. **Task 10** — GitHub push

## Path to 23:

```
Current:        15 online working
+ Forest:       16
+ Zomboid:      17  
+ PlateUp:      18
+ Bread & Fred: 19
+ DRG:          20
+ Cuphead:      21 (already works, local co-op counts)
+ Valheim:      22 (PlayFab bypass)
+ Core Keeper:  23 (PlayFab bypass)
--- Bonus after user reinstalls ---
+ Necesse:      24
+ Terraria:     25
```

## Success Criteria

- **At least 20 games working** (from current 15)
- **Valheim backend login succeeds** via PlayFab Mono bypass
- **The Forest and Project Zomboid hosting confirmed**
- **GUI patches and restores** at least 3 games
- **No regressions** — all 15 currently working games still work
- Results written at the bottom of this file
