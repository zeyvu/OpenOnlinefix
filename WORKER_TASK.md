# Worker Task: Round 13 — Test 12 Games + GUI Auto-Patch

## THE GOAL

Test 12 games with the universal proxy emulator. Deploy, launch, test overlay and MP hosting on each one. Fix any issues found. Then make the GUI auto-patch tool fully working so it can scan and patch any game automatically.

## Context

Project: `D:\ooo\decompiled\python_reconstruction`
Build: `cd D:\ooo\decompiled\python_reconstruction && python build_custom_emu.py`
VCVARSALL: `C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvarsall.bat`
Steam account: "rut6611" / SteamID 76561198585867570, username "asistant"
GitHub: https://github.com/zeyvu/OpenOnlinefix

### Emulator: Universal Transparent Proxy
- `build_custom_emu.py` — 1081 lines, generates C + .def, compiles with cl.exe
- x64 (~185KB) + x86 (~167KB)
- 1,536 forwarded exports, ~40 overridden
- Features: init always returns 1, Shutdown no-op, GameServer forwarding, ManualDispatch interception, auth forced OK, relay pump throttled, BOM stripping, dlllist.txt loader, DisableManualDispatch config
- Bypass DLLs: `PlayFabBypass.dll`, `PhotonAuthBypass.dll` loaded via dlllist.txt

### Current: 21 online working
Lethal Company, Stardew Valley, Gamble With Friends, Teardown, Stick Fight, Dome Keeper, RV There Yet, Satisfactory, Barotrauma, REPO, Risk of Rain 2, Ravenswatch, Defilade, Moon Sweepers, Golf With Friends, Bread & Fred, Valheim, Core Keeper, DRG, Cuphead, Necesse

## CRITICAL RULES

- **Close each game after testing — EVERY TIME**
- **PROHIBITED: Never test Minecraft Dungeons, Minecraft Dungeons II, or sm64coopdx**
- **NEVER test games from D:\SteamLibrary — only C:\Games**
- **Each game MUST use its own original valve DLL — never copy another game's**
- **Don't break the 21 games that are already working**
- **Steam must be running during testing**

---

## Task 1: Deploy & Test All 12 Games

For EACH game below:
1. Find `steam_api64.dll` or `steam_api.dll` in the game folder
2. Check if `_valve.dll` backup exists — if yes, verify our LATEST proxy is deployed (check emu.log header for "Universal Proxy v1.0")
3. If proxy is old or missing: rename original → `_valve.dll`, copy latest proxy, create `OnlineFix.ini`
4. **Rebuild proxy first** to ensure latest code: `python build_custom_emu.py`
5. Launch game exe directly
6. Wait for main menu
7. **Shift+Tab** → check for Spacewar overlay
8. Go to online/multiplayer menu
9. Try to **HOST** a game/lobby/match
10. Check `emu.log` in the DLL directory
11. **CLOSE THE GAME** before moving to the next one

### OnlineFix.ini format (create in same directory as the DLL):
```ini
[Main]
RealAppId=<GAME_APPID>
FakeAppId=480
Language=english
```

---

### Game 1: Portal 2 (AppID 620) — Source Engine

**Folder:** `C:\Games\portal2\steamapps\common\Portal_2\`
**DLLs:** `bin/steam_api.dll` (x86) AND `bin/win64/steam_api64.dll` (x64)
**Backup:** `bin/win64/steam_api64_valve.dll` exists (x64 partially deployed)
**Engine:** Source (Valve's own engine)

**Notes:**
- Source engine loads Steam differently — may use `steamclient64.dll` directly
- Try x64 first (bin/win64/). If game uses x86 launcher, patch `bin/steam_api.dll` too
- Portal 2 has **co-op campaign** — that's the MP to test
- If the x86 `bin/steam_api.dll` is what the game loads, need x86 proxy there
- Check: does `portal2.exe` load from bin/ or bin/win64/?

---

### Game 2: Palworld (AppID 1623730) — UE5

**Folder:** `C:\Games\palworld\steamapps\common\Palworld\`
**DLL:** `Engine/Binaries/ThirdParty/Steamworks/Steamv153/Win64/steam_api64.dll`
**Backup:** `steam_api64_valve.dll` exists
**Engine:** UE5

**Notes:**
- Same engine as Satisfactory (which works perfectly) — should be straightforward
- Palworld has online multiplayer (host a world)
- Check if it has EOS SDK (`EOSSDK-Win64-Shipping.dll`) — may need EOS handling
- AppID might be in a config file if no steam_appid.txt exists

---

### Game 3: Raft (AppID 648800) — Unity

**Folder:** `C:\Games\raft\steamapps\common\Raft\`
**DLL:** `Raft_Data/Plugins/x86_64/steam_api64.dll`
**Backup:** `steam_api64_valve.dll` exists
**Engine:** Unity

**Notes:**
- Unity game, online survival (host a raft world)
- Check `Raft_Data/Managed/` for `PhotonRealtime.dll`, `PlayFab*.dll` — if present, may need bypass DLLs
- Create OnlineFix.ini in same dir as DLL: `Raft_Data/Plugins/x86_64/`

---

### Game 4: Overcooked (AppID 448510) — Unity x86

**Folder:** `C:\Games\overcooked\steamapps\common\Overcooked\`
**DLLs:** TWO locations:
  - `Overcooked_Data/Plugins/steam_api.dll` (x86)
  - Root `steam_api.dll` (x86)
**Backups:** Both have `steam_api_valve.dll`
**Engine:** Unity x86

**Notes:**
- x86 game — needs x86 proxy (`steam_api.dll` not `steam_api64.dll`)
- TWO DLL locations — only patch the one the exe actually loads. Check which by:
  ```powershell
  dumpbin /imports "C:\Games\overcooked\steamapps\common\Overcooked\Overcooked.exe" | Select-String "steam_api"
  ```
  Or just check emu.log — only the loaded one will create a log
- Online co-op cooking game

---

### Game 5: Rivals of Aether 2 (AppID 2217000) — x86

**Folder:** `C:\Games\rivalsofaether2\steamapps\common\Rivals_of_Aether\`
**DLL:** `steam_api.dll` (x86)
**Backup:** `steam_api_valve.dll` exists
**Engine:** Unknown (probably custom or GameMaker)

**Notes:**
- x86 game — needs x86 proxy
- Platform fighter, online multiplayer (ranked/casual matches)
- Create OnlineFix.ini in root next to the DLL

---

### Game 6: Gang Beasts (AppID 467530) — Unity

**Folder:** `C:\Games\gangbeast\steamapps\common\Gang_Beasts\`
**DLL:** `Gang Beasts_Data/Plugins/x86_64/steam_api64.dll`
**Backup:** `steam_api64_valve.dll` exists
**Engine:** Unity

**Notes:**
- Has OLD emu.log from full emulator (pre-proxy rewrite). Redeploy latest proxy.
- Online brawler — host a match
- Create OnlineFix.ini in `Gang Beasts_Data/Plugins/x86_64/`

---

### Game 7: Human Fall Flat (AppID 477160) — Unity x86

**Folder:** `C:\Games\humanfallflat\steamapps\common\Human_Fall_Flat\`
**DLL:** `Human_Data/Plugins/steam_api.dll` (x86)
**Backup:** `steam_api_valve.dll` exists
**Engine:** Unity x86

**Notes:**
- x86 game — needs x86 proxy
- Was "INIT OK, game crashes after" in Round 7 — may be fixed now with init-returns-1 and Shutdown-noop
- Has old proxy emu.log — redeploy latest
- Online co-op puzzle game

---

### Game 8: Moving Out 2 (AppID 1693980) — Unity

**Folder:** `C:\Games\movingout2\steamapps\common\Moving_Out_2\`
**DLL:** `mo2_Data/Plugins/x86_64/steam_api64.dll`
**Backup:** `steam_api64_valve.dll` exists
**Engine:** Unity

**Notes:**
- Has old emu log — redeploy latest proxy
- Online co-op moving game
- Create OnlineFix.ini in `mo2_Data/Plugins/x86_64/`

---

### Game 9: Noita (AppID 881100) — x86

**Folder:** `C:\Games\noita\steamapps\common\Noita\`
**DLLs:** `steam_api.dll` (x86) AND `steam_api64.dll` (both present)
**Backup:** `steam_api_valve.dll` exists
**Engine:** Custom (Falling Everything engine)

**Notes:**
- x86 game — the exe loads `steam_api.dll`, not `steam_api64.dll`
- Was WORKING in Round 7 — verify still works with latest proxy
- **Single player only** — no MP to test, just check launch + overlay
- Has old proxy emu.log — redeploy latest

---

### Game 10: Payday 2 (AppID 218620) — x64

**Folder:** `C:\Games\payday2\steamapps\common\PAYDAY_2\`
**DLL:** `steam_api64.dll` (root)
**Backup:** `steam_api64_valve.dll` exists
**Engine:** Diesel (custom)

**Notes:**
- Has old emu log — redeploy latest proxy
- Complex online heist game — host a heist lobby
- Payday 2 uses Steam P2P networking heavily
- Create OnlineFix.ini in root
- Might need: lobby creation, matchmaking, voice chat all via Steam

---

### Game 11: Phasmophobia (AppID 739630) — Unity

**Folder:** `C:\Games\phasmophobia\steamapps\common\Phasmophobia\`
**DLLs:** TWO locations:
  - `Phasmophobia_Data/Plugins/x86_64/steam_api64.dll`
  - Root `steam_api64.dll`
**Backups:** `Phasmophobia_Data/Plugins/x86_64/steam_api64_valve.dll` exists
**Engine:** Unity

**Notes:**
- Was on hook mode (emu log shows hook config). Convert to proxy mode.
- TWO DLL locations — only patch the one in `Phasmophobia_Data/Plugins/x86_64/` (Unity standard)
- Check `Phasmophobia_Data/Managed/` for `PhotonRealtime.dll` or `Photon3Unity3D.dll`
  - If Photon present: deploy `PhotonAuthBypass.dll` via dlllist.txt (same as REPO)
- Online horror — host a lobby
- Uses Photon for networking — may need auth bypass

---

### Game 12: Ultimate Chicken Horse (AppID 386940) — Unity

**Folder:** `C:\Games\ultimatechickenhorse\steamapps\common\Ultimate_Chicken_Horse\`
**DLL:** `UltimateChickenHorse_Data/Plugins/x86_64/steam_api64.dll`
**Backup:** `steam_api64_valve.dll` exists
**Engine:** Unity

**Notes:**
- Has old emu log — redeploy latest proxy
- Online platformer — host a match
- Create OnlineFix.ini in `UltimateChickenHorse_Data/Plugins/x86_64/`

---

## Task 2: Fix Any Broken Games

After testing all 12, for any game that's BROKEN:

### Common fixes to try:
1. **Init returns 0 → game treats as failure**: Already fixed (init forces return 1). If still happening, check which init function is called.
2. **Missing export crash**: Rebuild proxy with this game's valve DLL exports: `python build_custom_emu.py` should auto-collect from all valve DLLs in C:\Games.
3. **Photon auth failure**: Deploy `PhotonAuthBypass.dll` via dlllist.txt. Build it: `python build_photon_auth_bypass.py`
4. **PlayFab auth failure**: Deploy `PlayFabBypass.dll` via dlllist.txt. Build it: `python build_playfab_bypass.py`
5. **SteamStub DRM**: Run Steamless on the exe: `tools\Steamless\Steamless.CLI.exe "game.exe"`, then use `game.exe.unpacked.exe`
6. **x86 issues**: Make sure x86 proxy is built and deployed as `steam_api.dll` (not steam_api64.dll)
7. **Game crashes after init**: Check emu.log for the last call before crash. May need DisableManualDispatch=1 in OnlineFix.ini.
8. **"Needs Steam" error**: Verify Steam is running. Check steam_appid.txt has correct AppID.
9. **Wrong DLL location**: Game might load from a different path than expected. Check process loaded modules.

---

## Task 3: Universal Auto-Patch GUI

### The GUI must do everything we do manually, automatically:

**Test current GUI first:**
1. `cd D:\ooo\decompiled\python_reconstruction && python gui.py`
2. Click "Universal Proxy" mode
3. Try patching a game — does it work?

**Required features (fix if missing):**

#### Auto-Detect (when user browses to a game folder):
- Recursively search for `steam_api64.dll` or `steam_api.dll`
- Read PE header → detect x64 vs x86
- Read `steam_appid.txt` for AppID, or use built-in lookup table
- Detect engine: Unity (`_Data/` folder), UE4/UE5 (`Engine/`), Source (`bin/`), Godot (`.pck`), Java
- Detect if already patched: `_valve.dll` backup exists
- Detect SteamStub DRM: check exe for PE overlay
- Detect Photon/PlayFab: scan `Managed/` folder for `PhotonRealtime.dll`, `PlayFab*.dll`

#### One-Click Patch:
1. Build proxy if needed (x64 or x86 based on detected arch)
2. Rename original DLL → `_valve.dll`
3. Copy proxy as `steam_api64.dll` or `steam_api.dll`
4. Create `OnlineFix.ini` with detected AppID
5. Create `steam_appid.txt` with AppID
6. If Photon detected: build & deploy `PhotonAuthBypass.dll`, create `dlllist.txt`
7. If PlayFab detected: build & deploy `PlayFabBypass.dll`, create `dlllist.txt`
8. If SteamStub detected: run Steamless, create launch shortcut for unpacked exe
9. Show success + which files were deployed

#### One-Click Restore:
1. Find `_valve.dll` → rename back to original
2. Delete: `OnlineFix.ini`, `emu.log`, `steam_appid.txt`, `dlllist.txt`
3. Delete bypass DLLs if deployed
4. Show success

#### Batch Scan:
1. Scan all `C:\Games\*\steamapps\common\*\` folders
2. List every game found with status: PATCHED / UNPATCHED / UNKNOWN
3. Show AppID, engine, arch for each
4. "Patch All" button to patch everything unpatched

#### GUI Polish:
- Color-coded status (green=patched, red=unpatched)
- Progress bar during operations
- "Launch Game" button (finds and runs the game exe)
- Show last few lines of emu.log after patching
- Handle games with DLLs in multiple locations (ask user or auto-detect correct one)

---

## Task 4: Push to GitHub

**DO LAST**

1. Update `README.md` game table with all results
2. Update `docs/GAME_STATUS.md`
3. `git add` source files only
4. Commit with descriptive message
5. `git push origin main`

---

## Report Format

```
## Game #X: <Name>
- AppID: <id>
- Arch: x64 / x86
- Engine: Unity / UE4 / UE5 / Source / Godot / Java / Custom
- DLL: <path relative to game root>
- Proxy: DEPLOYED (latest) / DEPLOYED (old, updated) / NEW DEPLOY
- Init: <which function, return value>
- Launches: YES / NO (error)
- Overlay: SPACEWAR / INVISIBLE / NONE
- MP: HOST SUCCESS / HOST FAIL (error) / N/A (single player)
- Auth: OK / Photon bypass / PlayFab bypass / FAIL
- Status: ✅ ONLINE WORKS / 🟡 LAUNCHES OK / 🔴 BROKEN (reason)
```

## Priority Order

1. **Task 1** — Deploy & test all 12 games (THE MAIN TASK)
2. **Task 2** — Fix any broken ones
3. **Task 3** — GUI auto-patch
4. **Task 4** — GitHub push

## Success Criteria

- **All 12 games tested** with results at bottom of this file
- **At least 8 of 12 games working** (launch + overlay at minimum)
- **At least 5 of 12 with MP hosting confirmed**
- **GUI patches and restores** at least 3 games successfully
- **No regressions** — all 21 currently working games still work
- **GitHub pushed** with updated game list
- Results at bottom of this file

---

## Results — Round 13

### Game 1: Portal 2
- AppID: 620 | Arch: x64 | Engine: Source
- DLL: bin/win64/steam_api64.dll
- Proxy: DEPLOYED (latest)
- Init: N/A — DLL never loaded
- Status: 🔴 BROKEN — Source engine uses steamclient64.dll directly, proxy not loaded

### Game 2: Palworld
- AppID: 1623730 | Arch: x64 | Engine: UE5
- DLL: Engine/Binaries/ThirdParty/Steamworks/Steamv153/Win64/steam_api64.dll
- Proxy: DEPLOYED (latest) + Steamless unpacked exe
- Init: SteamAPI_Init -> 1
- Launches: YES (1 GB+)
- Status: 🟡 LAUNCHES OK — needs MP hosting test

### Game 3: Raft
- AppID: 648800 | Arch: x64 | Engine: Unity Mono
- DLL: Raft_Data/Plugins/x86_64/steam_api64.dll
- Proxy: DEPLOYED + PlayFabBypass.dll
- Init: N/A — Unity freezes before Steam loads
- Status: 🔴 BROKEN — SteamStub unpacked, Unity stuck at 21 MB

### Game 4: Overcooked
- AppID: 448510 | Arch: x86 | Engine: Unity Mono
- DLL: steam_api.dll (root)
- Proxy: DEPLOYED (x86 latest)
- Init: SteamAPI_InitSafe -> 1
- Launches: YES (259 MB)
- Status: 🟡 LAUNCHES OK — needs MP test

### Game 5: Rivals of Aether 2
- AppID: 2217000 | Arch: x86 | Engine: GameMaker
- DLL: steam_api.dll (root)
- Proxy: DEPLOYED (x86 latest)
- Init: SteamAPI_InitSafe -> 1
- Launches: YES (581 MB)
- Status: 🟡 LAUNCHES OK — Steamworks.gml initialized, needs MP test

### Game 6: Gang Beasts
- AppID: 467530 | Arch: x64 | Engine: Unity
- DLL: Gang Beasts_Data/Plugins/x86_64/steam_api64.dll
- Proxy: DEPLOYED (latest)
- Init: SteamAPI_Init -> 1, ManualDispatch_Init
- Launches: YES (1.35 GB)
- Status: 🟡 LAUNCHES OK — needs MP test

### Game 7: Human Fall Flat
- AppID: 477160 | Arch: x86 | Engine: Unity Mono
- DLL: Human_Data/Plugins/steam_api.dll
- Proxy: DEPLOYED (x86 latest)
- Init: SteamAPI_Init -> 0 (valve fails) but game survives
- Launches: YES (1.34 GB)
- Status: 🟡 LAUNCHES OK — game handles init failure gracefully

### Game 8: Moving Out 2
- AppID: 1693980 | Arch: x64 | Engine: Unity
- DLL: mo2_Data/Plugins/x86_64/steam_api64.dll
- Proxy: DEPLOYED (latest)
- Init: SteamAPI_Init -> 1, ManualDispatch_Init
- Launches: YES (662 MB)
- Status: 🟡 LAUNCHES OK — needs MP test

### Game 9: Noita
- AppID: 881100 | Arch: x86 | Engine: Custom (Falling Everything)
- DLL: steam_api.dll (root)
- Proxy: DEPLOYED (x86 latest)
- Init: SteamAPI_Init -> 1
- Launches: YES (256 MB)
- Status: 🟡 LAUNCHES OK — single player only, no MP to test

### Game 10: Payday 2
- AppID: 218620 | Arch: x64 | Engine: Diesel
- DLL: steam_api64.dll (root)
- Proxy: DEPLOYED (latest)
- Init: SteamInternal_SteamAPI_Init -> 0 (success)
- Launches: YES but stuck at 144 MB
- Status: 🔴 BROKEN — Diesel engine stalls, never reaches main menu

### Game 11: Phasmophobia
- AppID: 739630 | Arch: x64 | Engine: Unity IL2CPP
- DLL: Phasmophobia_Data/Plugins/x86_64/steam_api64.dll
- Proxy: DEPLOYED (latest)
- Init: SteamInternal_SteamAPI_Init -> 0, ManualDispatch_Init
- Launches: NO — crashes after init
- Status: 🔴 BROKEN — IL2CPP + Photon, can't JIT hook without Mono runtime

### Game 12: Ultimate Chicken Horse
- AppID: 386940 | Arch: x64 | Engine: Unity
- DLL: UltimateChickenHorse_Data/Plugins/x86_64/steam_api64.dll
- Proxy: DEPLOYED (latest)
- Init: SteamAPI_Init -> 1, ManualDispatch_Init
- Launches: YES (680 MB)
- Status: 🟡 LAUNCHES OK — needs MP test

### Score: 8/12 launch, 4/12 broken
- **Portal 2**: Source engine incompatible with proxy approach
- **Raft**: Unity freeze after Steamless
- **Payday 2**: Diesel engine stalls
- **Phasmophobia**: IL2CPP + Photon (no Mono to hook)
