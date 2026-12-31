# Work Task: Patch More Games with Workshop + Online Support

## Project Overview

This is the **OpenOnlineFix** project — a universal Steam emulator (transparent proxy) that replaces `steam_api64.dll`, forwards most calls to the real Valve DLL, and overrides only what's needed for online play, workshop mods, and Steam overlay.

**Repository:** https://github.com/zeyvu/OpenOnlinefix
**Working directory:** `D:\ooo\decompiled\python_reconstruction`
**Games directory:** `C:\Games` (external installs) + `C:\Program Files (x86)\Steam\steamapps\common\` (internal installs)

## How the Patch Works

### Architecture
- `build_custom_emu.py` generates C source + .def file + ASM thunks, compiles to `steam_api64.dll` (~166KB x64)
- The proxy DLL loads the real Valve DLL (`steam_api64_valve.dll`) and forwards 994/1042 exports
- It overrides: SteamAppId (always 480/Spacewar), ISteamUGC vtable (workshop), achievement popups
- `gui.py` is the auto-patch GUI tool — handles all three install types automatically

### Three Install Types
1. **External (Accela)** — Game in `C:\Games\<name>\steamapps\common\<GameName>\`
   - Workshop: found via hardcoded Steam path `C:\Program Files (x86)\Steam\steamapps\workshop\content\<appid>`
   - Overlay: needs junction from Steam's common folder to external game folder
   - DRM: usually no DRM

2. **Internal (Luatools)** — Game in `C:\Program Files (x86)\Steam\steamapps\common\<GameName>\`
   - Workshop: found via relative path `..\..\workshop\content\<appid>`
   - Overlay: works automatically (game is already in Steam's folder)
   - DRM: has SteamStub DRM, must unpack with Steamless
   - Must set `AutoUpdateBehavior=2` in appmanifest to prevent Steam from overwriting

3. **Legit Steam** — Game bought on Steam
   - Same as internal, but no DRM unpacking needed
   - Same auto-update protection

### Patching Steps (for any game)
1. **Find the game's exe and `steam_api64.dll`** (or `steam_api.dll` for x86)
2. **Check for DRM** — look for `.bind` section in exe header. If present, unpack with Steamless (`tools/Steamless.CLI.exe`)
3. **Backup original DLL** as `steam_api64_valve.dll`
4. **Build and deploy proxy** — `python build_custom_emu.py --arch x64` (or x86)
5. **Write config files:**
   - `OnlineFix.ini` — RealAppId=<game's Steam AppID>, FakeAppId=480, WorkshopSupport=1
   - `steam_appid.txt` — always `480`
   - `dlllist.txt` — `SteamOverlay64.dll`
6. **For internal installs:** Set AutoUpdateBehavior=2 in appmanifest
7. **For external installs:** Create junction from Steam's common folder to game folder
8. **Test:** Launch exe directly (NOT through Steam), check Shift+Tab shows Spacewar

### Key Rules
- **SteamAppId MUST be 480 (Spacewar)** — using real AppID makes Steam think user owns the game
- **Shift+Tab MUST show Spacewar** — this confirms the patch is working correctly
- **NEVER re-patch working games** — R31 broke 6 games by forcing hook mode on working ones
- **NEVER test Minecraft Dungeons or sm64coopdx**
- **NEVER test games from `D:\SteamLibrary`** — those are real Steam library games
- **Only test games in `C:\Games`**
- **Close games after testing each one**
- **Steam account:** rut6611 / SteamID 76561198585867570
- **Use the REAL Steam overlay, NOT a custom one**

### Workshop Support Details
The proxy hooks ISteamUGC VERSION016 vtable with dual-index patching:
- Old SDK (~1.57): indices {67, 68, 69, 70}
- New SDK (~1.59+): indices {74, 75, 76, 77}
- Both sets are patched so it works with any Valve DLL version

Hooks: `GetNumSubscribedItems`, `GetSubscribedItems`, `GetItemState`, `GetItemInstallInfo`
Workshop mods must be subscribed on Steam first — the proxy scans the workshop folder.

## Current Game Status (2026-12-31)

### 25 Working (DO NOT TOUCH)
Lethal Company, Stardew Valley, Gamble With Friends, Teardown, Stick Fight, Dome Keeper, RV There Yet, Satisfactory, Barotrauma, REPO, Risk of Rain 2, Ravenswatch, Defilade, Moon Sweepers, Golf With Friends, Bread & Fred, Valheim, Core Keeper, Project Zomboid, Necesse, Deep Rock Galactic, Portal 2, Rivals of Aether 2, Noita, Factorio

### 3 Lobby Works / MP Not Tested
PlateUp, Bodycam, Hearts of Iron IV

### 8 Broken — PRIORITY FIX LIST
| Game | Issue | Engine | Notes |
|------|-------|--------|-------|
| The Forest | No Shift+Tab overlay, can't host | Unity Mono | Try different valve DLL |
| Raft | PlayFab rejects Spacewar tickets | Unity | CancelAuthTicket loop |
| Payday 2 | Diesel engine stall after init | Custom | May need specific exports |
| Phasmophobia | Unity Cloud auth rejects Spacewar | IL2CPP | Server-side check |
| Palworld | SP works, EOS blocks MP | UE5 GDK | EOS auth issue |
| Cuphead | SteamAPI_InitSafe -> 0 | Unity | Valve init fails entirely |
| Ultimate Chicken Horse | No Shift+Tab, no online | Unity | Steam init OK but features missing |
| Meccha Chameleon | 449 missing exports crash | UE5 | Delay-load, needs more thunks |

### 5 Broken / Old Patches
Castle Crashers, Overcooked, Human Fall Flat, Moving Out 2, Terraria

### 4 Server-Side Blocked (probably unfixable)
Rust, PEAK, Moving Out 2, Killing Floor 2

## Task: Fix Broken Games

### Approach for Each Broken Game
1. Read the game's log (`emu.log` in game folder) to understand what's failing
2. Check if the valve DLL is genuine (not another emulator) — look for `[EMU]`, `Custom Steam Emulator`, `OnlineFix`, `Goldberg` markers
3. If valve init fails: try using the saved genuine valve DLL from `build/valve_steam_api64_298384.dll`
4. If missing exports: check what the game needs and add overrides to `build_custom_emu.py`
5. If server rejects tickets: check if `EmulateTicket=1` in OnlineFix.ini helps
6. Test: launch exe directly, check Shift+Tab shows Spacewar, try online features

### How to Use the GUI
```
cd D:\ooo\decompiled\python_reconstruction
python gui.py
```
- Select "Universal Proxy" mode
- Browse to game folder
- Set Real App ID (from SteamDB)
- Check "Workshop Support" if game has workshop
- Click "Auto Patch"

### How to Build Proxy Manually
```
cd D:\ooo\decompiled\python_reconstruction
python build_custom_emu.py --arch x64
```
Output: `build/custom_emu_build/steam_api64.dll`

### Key Files
- `build_custom_emu.py` — Main build script, generates C source + compiles proxy DLL
- `gui.py` — Auto-patch GUI tool
- `build/custom_emu_build/steam_api64.dll` — Built proxy (166KB x64)
- `build/valve_steam_api64_298384.dll` — Known-good genuine Valve DLL (298KB)
- `tools/Steamless.CLI.exe` — DRM unpacker

### Finding a Game's Real AppID
- Search on SteamDB: https://steamdb.info/
- Or check the game's Steam store page URL: `store.steampowered.com/app/<APPID>/`

## Important Notes
- The proxy uses the genuine Valve DLL for all real Steam operations — we're not emulating Steam, we're proxying it
- FakeAppId=480 makes Steam think we're playing Spacewar (free game, allows online)
- RealAppId is used for auth tickets so game servers accept the connection
- Workshop mods download normally through Steam — the proxy just intercepts the game's queries to point at the right folder
- Always commit working changes to GitHub before testing new games
