# Worker Task: GUI High-Value Features

## Project
- **Repo**: `D:\ooo\decompiled\python_reconstruction`
- **GitHub**: https://github.com/zeyvu/OpenOnlinefix
- **GUI file**: `gui.py` (4124 lines, tkinter dark theme)
- **Build script**: `build_custom_emu.py`
- **Push to**: `main` branch directly

## What to Add

### 1. Auto-detect Steamworks SDK version
When the user selects a game directory or clicks "Detect", scan the original `steam_api64.dll` (or `steam_api64_o.dll` backup) for version strings:
- Look for patterns like `SteamAPI_SteamUGC_v020`, `STEAMUGC_INTERFACE_VERSION018`, `Steamworks SDK v1.57` etc.
- Display which SDK version the game uses in the GUI (e.g. next to the Game EXE row or as a label)
- This helps users know if something's incompatible
- Our proxy supports v016-v021 for UGC, and exports version aliases for all interfaces

### 2. Batch patch all games in a folder
Add a "Batch Patch" button or section:
- User picks a folder (default `C:\Games`)
- Scan all subdirectories for games (look for `.exe` files and `steam_api64.dll` / `steam_api.dll`)
- Show a list of detected games with checkboxes (use a scrollable frame or Toplevel window)
- Patch all selected ones at once using Universal Proxy mode
- Skip already-patched games (detect by checking if `steam_api64_valve.dll` exists)
- Show progress per game
- Note: There's already a `batch_scan_games()` / `_batch_scan_thread()` method that scans `C:\Games` and shows status — reuse that logic but add the actual patching capability
- Skip folders: `minecraft dungeons`, `sm64coopdx`

### 3. Workshop mod browser
Instead of typing workshop IDs manually, let users search/browse mods by name:
- Use Steam's public web API to search workshop items for a given AppID
- API endpoint: `https://api.steampowered.com/IPublishedFileService/QueryFiles/v1/?key=...` (may need a Steam Web API key) OR scrape `https://steamcommunity.com/workshop/browse/?appid=XXXXX&searchtext=QUERY`
- Show results in a listbox/treeview with mod name, description preview, subscriber count
- "Download" button that feeds the selected mod ID into the existing SteamCMD downloader
- SteamCMD is at `C:\steamcmd\steamcmd.exe` (auto-installed if missing)
- Downloaded mods go to `Steam\steamapps\workshop\content\<appid>\<modid>\`

## Technical Details

### GUI Theme
- tkinter with ttk, theme "clam"
- Background: `#1e1e2e`, foreground: `#cdd6f4`
- Field background: `#313244`
- Accent blue: `#89b4fa`, green: `#a6e3a1`, red: `#f38ba8`, orange: `#fab387`
- Font: "Segoe UI" 9-11pt, code: "Cascadia Code" 9pt

### Key GUI structure
```
Mode radio buttons (Universal Proxy | Hook Mode | Emulator LAN)
Game Configuration (LabelFrame)
Universal Proxy Settings (LabelFrame, shown in proxy mode)
Relay Server (LabelFrame)
Buttons row (Auto Patch | Build | Deploy | Restore | Scan | Launch | Save/Load Config)
Workshop Mod Downloader (LabelFrame)
Progress bar + status
Build Log (Text widget)
```

### Important patterns
- Long operations run in `threading.Thread(daemon=True)`
- Use `self.root.after(0, lambda: ...)` to update GUI from threads
- Use `self.log(text, tag)` to write to build log (tags: "ok", "err", "info", "warn", "dim")
- Use `self.set_status(text, color)` to update status label
- Config saved/loaded via `save_config()` / `load_config()` using configparser

### Existing workshop downloader methods
- `_find_steamcmd()` — checks C:/steamcmd, Steam folder, tools folder
- `_install_steamcmd()` — downloads from Akamai CDN
- `_start_workshop_download()` — validates inputs, starts thread
- `_workshop_download_thread()` — runs SteamCMD, copies mods

### OnlineFix.ini format
```ini
[Main]
RealAppId=602960
FakeAppId=480

[Misc]
WorkshopSupport=1
AchievementPopups=1
EmulateTicket=0
DisableManualDispatch=0
```

## Done Criteria
- All three features work in the GUI
- Committed and pushed to GitHub on main branch
- Don't break existing functionality
- Don't remove or simplify existing features
