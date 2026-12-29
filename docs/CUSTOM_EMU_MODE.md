# Universal Proxy Mode — Deployment Guide

## Quick Start

### Using the GUI
1. Run `python gui.py`
2. Select **Universal Proxy** mode
3. Browse to game directory
4. Enter the Real AppID (use Search to look it up)
5. Click **Build + Deploy Proxy**

### Manual Deployment
1. Find `steam_api64.dll` in the game directory (may be in a subdirectory)
2. Rename it to `steam_api64_valve.dll`
3. Copy our proxy DLL as `steam_api64.dll`
4. Create `OnlineFix.ini` in the same directory:
   ```ini
   [Main]
   RealAppId=892970
   FakeAppId=480
   Language=english
   ```
5. Launch the game

For x86 games, use `steam_api.dll` / `steam_api_valve.dll` instead.

## File Layout

After patching, the game directory contains:
```
game_dir/
  steam_api64.dll          <- Our proxy (188KB)
  steam_api64_valve.dll    <- Original valve DLL (backup)
  OnlineFix.ini            <- Config: RealAppId, FakeAppId
  emu.log                  <- Generated at runtime
  steam_appid.txt          <- Generated at runtime (RealAppId)
```

For Unity games, the DLLs are typically in `GameName_Data/Plugins/x86_64/`.
For UE4/UE5 games, often in `Engine/Binaries/ThirdParty/Steamworks/SteamvNNN/Win64/`.

## OnlineFix.ini Fields

| Field | Default | Description |
|-------|---------|-------------|
| `RealAppId` | 480 | The game's actual Steam AppID |
| `FakeAppId` | 480 | AppID used for Steam init (always 480 = Spacewar) |
| `Language` | english | Game language |

## Troubleshooting

### "Invalid APPID" / game exits immediately
- Check `steam_appid.txt` contains the RealAppId (not 480)
- Verify `OnlineFix.ini` has the correct RealAppId

### Steam overlay doesn't appear
- Make sure Steam is running and logged in
- Check `emu.log` for "Valve SteamAPI_Init -> 1" (success)

### Workshop mods don't load
- Check `emu.log` for UGC query lines — AppIDs should show the real game ID
- Games using C++ vtable calls (not flat API) bypass our overrides

### "Ticket for other app" / auth failure
- Expected for server-validated games (Valheim/PlayFab, REPO/Photon)
- P2P multiplayer and LAN should still work

### Game crashes on startup
- Verify the valve DLL is the game's ORIGINAL DLL — different SDK versions crash when mixed

## Restoring a Game

1. Delete our proxy `steam_api64.dll`
2. Rename `steam_api64_valve.dll` back to `steam_api64.dll`
3. Delete `OnlineFix.ini`, `emu.log`, `steam_appid.txt`

Or use the GUI: select Universal Proxy mode, set game dir, click Restore.
