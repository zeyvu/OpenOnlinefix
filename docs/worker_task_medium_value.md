# Worker Task: GUI Medium-Value Features + Relay Server

## Project
- **Repo**: `D:\ooo\decompiled\python_reconstruction`
- **GitHub**: https://github.com/zeyvu/OpenOnlinefix
- **GUI file**: `gui.py` (tkinter dark theme)
- **Build script**: `build_custom_emu.py`
- **Push to**: `main` branch directly
- **IMPORTANT**: Pull latest before starting — `git pull` first! Recent commits added SDK detection, batch patch, and workshop browser.

## What to Add

### 1. Per-Game Config Editor
When a game directory is loaded (Browse or via batch scan), add a way to view/edit the game's `OnlineFix.ini`:
- Add an "Edit Config" button near the existing Save/Load Config buttons
- Opens a dialog/panel showing the current OnlineFix.ini values for the loaded game:
  - RealAppId, FakeAppId (read-only, informational)
  - WorkshopSupport (checkbox)
  - AchievementPopups (checkbox)
  - EmulateTicket (checkbox)
  - DisableManualDispatch (checkbox)
  - Extra DLLs list (text field)
- "Save" writes changes back to the game's OnlineFix.ini
- "Reset to Defaults" button
- If no OnlineFix.ini exists, show "Not patched" message
- Look for ini in: `<game_dir>/OnlineFix.ini` and `<game_dir>/steam_settings/OnlineFix.ini`

### 2. Game Info Panel
Add a collapsible/small info panel below the Game Configuration section that auto-populates when a game directory is set:
- Patch status: PATCHED / UNPATCHED / PARTIAL (check if `steam_api64_valve.dll` exists)
- Workshop status: X mods installed (count folders in `workshop/content/<appid>/`)
- Backup status: Original DLL backed up as `steam_api64_o.dll` or `steam_api64_valve.dll` (show which)
- Engine detection: Unity / UE4/UE5 / Godot / .NET / Native
- Proxy log: show last line of `emu.log` if it exists (last run timestamp)
- Auto-refresh when game_dir changes (use trace on the StringVar)

### 3. Mod Manager per Game
Enhance the Workshop section to show currently installed mods:
- When AppID is set, scan `C:\Program Files (x86)\Steam\steamapps\workshop\content\<appid>\` for mod folders
- Show a listbox/treeview of installed mods with:
  - Mod ID
  - Mod name (from `filelist.xml` if exists, otherwise just the folder ID)
  - Size on disk
- "Delete" button to remove selected mod
- "Open Folder" button to open the mod folder in Explorer
- "Refresh" button to rescan
- This goes inside the existing Workshop Mod Downloader LabelFrame, as a sub-section below the download controls

### 4. Relay Server Launcher
The project has relay server code but no easy way to run it from the GUI:
- Add "Start Server" / "Stop Server" buttons in the existing Relay Server LabelFrame
- The relay server is a Python script — check for `relay_server.py` in the project
- If `relay_server.py` doesn't exist yet, CREATE IT: a simple Python TCP/UDP relay server for P2P game discovery that:
  - Listens on configurable port (default 1337)
  - Accepts client registrations (game name + player name + IP)
  - Broadcasts player lists to connected clients
  - Supports both TCP (reliable) and UDP (fast) modes
  - Logs connections to console
  - Works with the existing `RelayClient64.dll` that the proxy loads
- Show server status (running/stopped) and connected clients count
- Server runs in a background thread, killed on GUI close

## Technical Details

### GUI Theme (must match existing)
- tkinter with ttk, theme "clam"
- Background: `#1e1e2e`, foreground: `#cdd6f4`
- Field background: `#313244`
- Accent blue: `#89b4fa`, green: `#a6e3a1`, red: `#f38ba8`, orange: `#fab387`
- Font: "Segoe UI" 9-11pt, code: "Cascadia Code" 9pt
- LabelFrame border: `#89b4fa` with bold label

### Key GUI patterns
- Long operations: `threading.Thread(daemon=True)`
- GUI updates from threads: `self.root.after(0, lambda: ...)`
- Logging: `self.log(text, tag)` — tags: "ok", "err", "info", "warn", "dim"
- Status: `self.set_status(text, color)`
- Config: `configparser` based save/load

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

### Workshop content location
- Steam: `C:\Program Files (x86)\Steam\steamapps\workshop\content\<appid>\<modid>\`
- Each mod folder contains game-specific files + optionally `filelist.xml` with metadata

### Existing relay settings in GUI
- Server IP field: `self.relay_host` (default `127.0.0.1`)
- Port field: `self.relay_port` (default `1337`)
- Enabled checkbox: `self.relay_enabled`
- These are in the "Relay Server" LabelFrame

### Important rules
- **Don't remove or simplify existing features** — user gets upset if things disappear
- **Don't touch working games** — never re-patch something that already works
- **FakeAppId is ALWAYS 480** (Spacewar) — never use the real AppID for env vars
- **Pull latest before starting** — other workers may have pushed changes

## Done Criteria
- All four features work in the GUI
- relay_server.py created if it doesn't exist
- Committed and pushed to GitHub on main branch
- Don't break existing functionality
