# Work Task: Test Workshop + Online on More Games

## IMMEDIATE TASK
Test workshop and online support on games beyond Teardown and Project Zomboid. Subscribe to workshop mods on Steam, verify they download, then launch each game and confirm the proxy picks them up.

**Priority games to test workshop on:**
1. **Barotrauma** (602960) — C:\Games\barotrauma — already patched, needs workshop mods subscribed
2. **Noita** (881100) — C:\Games\noita — x86 game (steam_api.dll not steam_api64.dll), needs x86 build
3. **Portal 2** (620) — C:\Games\portal2 — x86 game, has workshop maps
4. **Hearts of Iron IV** (394360) — C:\Games\heartsofiron4 — has tons of workshop mods
5. **Deep Rock Galactic** (548430) — C:\Games\deeprockgalactic — has workshop mods
6. **PlateUp** (1599600) — C:\Games\plateup — has workshop

**For each game:**
1. Check if game is already patched (has `steam_api64_valve.dll` and `OnlineFix.ini`)
2. If patched, make sure `OnlineFix.ini` has `WorkshopSupport=1` 
3. Update proxy DLL to latest build: `build/custom_emu_build/steam_api64.dll`
4. Subscribe to 1-2 workshop mods on the Steam Workshop page for that game
5. Wait for Steam to download the mods to `steamapps/workshop/content/<appid>/`
6. Launch the game exe directly and check `emu.log` for workshop scan results
7. Verify mods appear in-game
8. Close the game after testing

**For games that need adding to Steam library (no appmanifest yet):**
```
cd D:\ooo\decompiled\python_reconstruction
python -I -c "from build_custom_emu import setup_steam_library; r=setup_steam_library('C:\\Games\\<gamename>\\steamapps\\common\\<GameName>', app_id='<APPID>'); [print(s) for s in r['steps']]; [print('ERR:',e) for e in r['errors']]"
```
Then restart Steam so it picks up the new manifest.

## Project Overview

**Repository:** https://github.com/zeyvu/OpenOnlinefix  
**Working directory:** `D:\ooo\decompiled\python_reconstruction`  
**Games directory:** `C:\Games` (external/accela installs) + `C:\Program Files (x86)\Steam\steamapps\common\` (internal/luatools installs)

### Architecture
- `build_custom_emu.py` generates C source + .def file + ASM thunks, compiles to DLL (~166KB x64)
- The proxy DLL loads real Valve DLL (`steam_api64_valve.dll`) and forwards ~1000 exports
- Overrides: SteamAppId (always 480/Spacewar), ISteamUGC (workshop folder scan), achievement popups
- `gui.py` is the auto-patch GUI — handles external, internal, and legit installs automatically

### How Workshop Works
Two paths for workshop mod discovery:
1. **Flat API exports** (`SteamAPI_ISteamUGC_GetNumSubscribedItems`, etc.) — always active, used by most games
2. **Vtable hooks** — for games that call ISteamUGC methods via interface pointer (PZ, Teardown)

The proxy scans workshop folders at:
- Relative: `..\..\workshop\content\<RealAppId>\` (works for internal installs)
- Hardcoded: `C:\Program Files (x86)\Steam\steamapps\workshop\content\<RealAppId>\` (works for external)

Dual vtable index patching for VERSION016: patches both {67,68,69,70} AND {74,75,76,77} so it works with any Valve DLL version.

### Three Install Types
1. **External (Accela)** — Game in `C:\Games\<name>\steamapps\common\<GameName>\`
   - Workshop: found via hardcoded Steam path
   - Needs junction from Steam's common folder to game folder (for overlay + workshop downloads)
   - Needs appmanifest in Steam's steamapps folder (so Steam recognizes it and downloads workshop mods)

2. **Internal (Luatools)** — Game in `C:\Program Files (x86)\Steam\steamapps\common\<GameName>\`
   - Workshop: found via relative path
   - No junction needed — game is already in Steam's folder
   - Set `AutoUpdateBehavior=2` in appmanifest to prevent Steam from overwriting patch
   - May need DRM unpacking with Steamless (`tools/Steamless.CLI.exe`)

3. **Legit Steam** — Same as internal, no DRM unpacking needed

### Patching Steps (any game)
1. Find the game's exe and `steam_api64.dll` (or `steam_api.dll` for x86)
2. Check for DRM — `.bind` section in exe header → unpack with Steamless
3. Backup original DLL as `steam_api64_valve.dll` (or `steam_api_valve.dll` for x86)
4. Build proxy: `python build_custom_emu.py --arch x64` (or `--arch x86`)
5. Deploy proxy as `steam_api64.dll` (or `steam_api.dll`)
6. Write `OnlineFix.ini`: RealAppId=<appid>, FakeAppId=480, WorkshopSupport=1
7. Write `steam_appid.txt`: 480
8. Write `dlllist.txt`: SteamOverlay64.dll
9. For internal installs: set AutoUpdateBehavior=2 in appmanifest
10. For external installs: run `setup_steam_library()` to create manifest + junction
11. Test: launch exe directly, check `emu.log`, verify Shift+Tab shows Spacewar

## Key Rules — READ THESE
- **SteamAppId MUST be 480 (Spacewar)** — using real AppID makes Steam think user owns the game
- **Shift+Tab MUST show Spacewar** — confirms patch is working
- **NEVER re-patch working games** — R31 broke 6 games by forcing hook mode
- **NEVER test Minecraft Dungeons or sm64coopdx**
- **NEVER test games from `D:\SteamLibrary`** — those are real Steam library games
- **Only test games in `C:\Games` or `C:\Program Files (x86)\Steam\steamapps\common\`**
- **Close games after testing each one**
- **Steam account:** rut6611 / SteamID 76561198585867570
- **Commit working changes to GitHub before and after testing**

## Current Game Status (2026-12-31)

### 25 Working (DO NOT RE-PATCH — only update config/proxy if needed)
Lethal Company, Stardew Valley, Gamble With Friends, Teardown, Stick Fight, Dome Keeper, RV There Yet, Satisfactory, Barotrauma, REPO, Risk of Rain 2, Ravenswatch, Defilade, Moon Sweepers, Golf With Friends, Bread & Fred, Valheim, Core Keeper, Project Zomboid, Necesse, Deep Rock Galactic, Portal 2, Rivals of Aether 2, Noita, Factorio

### Workshop Tested & Working
- **Teardown** (1167630) — 3 mods, vtable hook path, works internal + external
- **Project Zomboid** (108600) — 3 mods, vtable hook path, works external

### Workshop Untested (need mods subscribed)
- Barotrauma (602960), Noita (881100), Portal 2 (620), Hearts of Iron IV (394360), Deep Rock Galactic (548430), PlateUp (1599600), Human Fall Flat (477160), Payday 2 (322500)

### 8 Broken — Fix List
| Game | Issue | Engine |
|------|-------|--------|
| The Forest | No overlay, can't host | Unity Mono |
| Raft | PlayFab rejects Spacewar tickets | Unity |
| Payday 2 | Engine stall after init | Diesel |
| Phasmophobia | Unity Cloud auth rejects Spacewar | IL2CPP |
| Palworld | SP works, EOS blocks MP | UE5 GDK |
| Cuphead | SteamAPI_InitSafe -> 0 | Unity |
| Ultimate Chicken Horse | No overlay, no online | Unity |
| Meccha Chameleon | 449 missing exports crash | UE5 |

### 4 Server-Side Blocked
Rust, PEAK, Moving Out 2, Killing Floor 2

## Key Files
- `build_custom_emu.py` — Build script, generates C + compiles proxy
- `gui.py` — Auto-patch GUI
- `build/custom_emu_build/steam_api64.dll` — Latest proxy (166KB x64)
- `build/valve_steam_api64_298384.dll` — Known-good genuine Valve DLL
- `tools/Steamless.CLI.exe` — DRM unpacker
- `WORK_TASK.md` — This file
