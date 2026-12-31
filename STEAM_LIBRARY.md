# Adding Games to Steam Library — How It Works

## Why Add Games to Steam Library?

Even if the game is installed outside Steam (e.g. `C:\Games\` via Accela), adding it to Steam Library gives you:
- **Workshop mod downloads** — Steam downloads subscribed mods automatically
- **Steam Overlay** (Shift+Tab) — works through our proxy (shows Spacewar)
- **Game appears in sidebar** — easy to find and manage
- **Cloud save sync** (sometimes)

## Two Install Methods

### 1. Luatools (Internal Install) — Shows "PLAY" button
Luatools runs Lua scripts **inside Steam's own process**. It:
1. Calls `addappid(depot_id, 1, "decryption_key")` — registers the game's depot with its **decryption key** in Steam's internal encrypted database
2. Calls `setManifestid(depot_id, "manifest_id", size)` — tells Steam which version to download
3. Steam then **downloads the game itself** through its CDN, using the decryption keys
4. Steam creates a proper `appmanifest_<appid>.acf` with full depot info
5. Puts depot manifests (`.manifest` files) in `Steam/depotcache/`

**Result:** Steam thinks the game is legitimately installed → shows **"PLAY"** button.

The Lua manifest zips (from Hubcap) contain:
- `<appid>.lua` — the Lua script with `addappid()` calls that include decryption keys
- `<depot_id>_<manifest_id>.manifest` — depot manifest files

**Location of lua manifest zips:** `C:\Users\<user>\Downloads\lua-manifests\`

### 2. Accela (External Install) — Shows "BUY" button
Accela downloads games from Steam's CDN externally and puts them in a custom folder (e.g. `C:\Games\barotrauma\`). Our patch tool:
1. Creates an `appmanifest_<appid>.acf` in Steam's `steamapps/` folder
2. Creates a **junction** (symlink) from `Steam\steamapps\common\<GameName>` → external game folder
3. Copies depot `.manifest` files to `Steam\depotcache/`

**Result:** Game appears in Steam sidebar, but shows **"BUY"** button because Steam **cannot verify the files** (missing decryption keys in its internal database).

## Why "BUY" Instead of "PLAY"?

Steam determines the Play/Buy button based on **ownership verification**, not just the manifest file:

```
Our manifest (external) → Steam reads it → tries to verify depots
                        → "Missing decryption key" error
                        → Sets StateFlags to 6 (Update Required)
                        → Shows "BUY" button

Luatools manifest → registers decryption keys internally
                  → Steam downloads and verifies everything
                  → StateFlags stays at 4 (Fully Installed)
                  → Shows "PLAY" button
```

**The decryption keys are stored in Steam's internal encrypted database**, which we cannot modify from outside. Only luatools (running inside Steam's process) can inject them.

### What Shows in Steam Logs

For games with "BUY" button (`Steam/logs/content_log.txt`):
```
AppID 602960 state changed : Update Required,Fully Installed,
AppID 602960 update prefetch canceled : Failed to initialize depot 602961,
  manifest 7802223506170095622 (Missing decryption key)
```

For games with "PLAY" button:
```
AppID 1167630 state changed : Fully Installed,
```

## Does "BUY" Matter? Not Really!

**Workshop still works with "BUY"** — Steam recognizes the appid in the manifest and downloads workshop mods to `steamapps/workshop/content/<appid>/`. Our proxy picks them up.

**The game still runs** — just launch the `.exe` directly (not through Steam's Play button).

**Steam Overlay works** — through our proxy + junction setup.

**The only thing you lose:**
- Can't click the Play button in Steam (use the .exe instead)
- Steam may show "Update Required" warnings (safe to ignore with AutoUpdateBehavior=2)

## How to Convert "BUY" to "PLAY"

If you want the Play button, you need to use **luatools** to install the game:

1. Download the lua manifest zip from Hubcap for your game
2. Use luatools to load the `.lua` script into Steam
3. Steam will download the game with proper decryption keys
4. Apply our patch on top (proxy DLL + OnlineFix.ini)

**You can also use luatools first, then our patch adds online + workshop support.**

## Manifest File Format

### appmanifest (Steam\steamapps\appmanifest_<appid>.acf)

```vdf
"AppState"
{
    "appid"        "<appid>"
    "Universe"     "1"
    "LauncherPath" "C:\Program Files (x86)\Steam\steam.exe"
    "name"         "<Game Name>"
    "StateFlags"   "4"              ← 4 = Fully Installed, 6 = Update Required
    "installdir"   "<FolderName>"   ← folder name inside steamapps/common/
    "LastUpdated"  "<unix_timestamp>"
    "SizeOnDisk"   "<total_bytes>"  ← sum of all depot sizes
    "buildid"      "<build_number>" ← from lua manifest
    "LastOwner"    "<steam_id>"
    "AutoUpdateBehavior"  "2"       ← 2 = never auto-update (protects our patch)
    "InstalledDepots"               ← REQUIRED for proper recognition
    {
        "<depot_id>"
        {
            "manifest"  "<manifest_id>"
            "size"      "<bytes>"
            "dlcappid"  "<dlc_appid>"   ← only for DLC depots
        }
    }
}
```

### Depot Manifest Files (Steam\depotcache\<depot_id>_<manifest_id>.manifest)

Binary files that describe every file in a depot (names, sizes, checksums). Steam uses these to verify installed files. Available in the lua manifest zips.

### Lua Manifest Script (<appid>.lua)

```lua
-- Hubcap Manifest format
addappid(602960, 1, "<decryption_key>")        -- Main app
addappid(602961, 1, "<decryption_key>")        -- Win Content depot
setManifestid(602961, "<manifest_id>", <size>) -- Which version
```

The third argument to `addappid()` is the **depot decryption key** — this is the secret sauce that only luatools can inject into Steam.

## Our Tool's Capabilities

### What Our Tool Does:
- ✅ Creates full `appmanifest` with `InstalledDepots` from lua manifest zips
- ✅ Copies depot `.manifest` files to `depotcache/`
- ✅ Creates junction for external games
- ✅ Filters out Linux/Mac depots automatically
- ✅ Sets `AutoUpdateBehavior=2` to prevent Steam overwriting patches
- ✅ Workshop mods download and work
- ✅ Steam Overlay works
- ✅ Online multiplayer works (via Spacewar proxy)
- ✅ Can batch-upgrade all existing minimal manifests

### What Our Tool Cannot Do:
- ❌ Inject depot decryption keys (requires running inside Steam's process)
- ❌ Make the "PLAY" button appear for externally installed games
- ❌ Prevent Steam from showing "Update Required" warnings

### Functions Available:

```python
from build_custom_emu import setup_steam_library, upgrade_all_manifests

# Add one game to library (creates full manifest + junction + workshop)
setup_steam_library("C:\\Games\\barotrauma\\steamapps\\common\\Barotrauma", app_id="602960")

# Upgrade ALL existing minimal manifests to full (adds InstalledDepots)
upgrade_all_manifests()

# Force recreate a manifest
setup_steam_library(..., force_manifest=True)
```

## File Locations

| File | Location | Purpose |
|------|----------|---------|
| App Manifest | `Steam\steamapps\appmanifest_<appid>.acf` | Tells Steam a game is installed |
| Depot Manifests | `Steam\depotcache\<depot>_<manifest>.manifest` | File checksums for verification |
| Lua Manifest Zips | `~\Downloads\lua-manifests\<appid>.zip` | Source data from Hubcap |
| Content Log | `Steam\logs\content_log.txt` | Debug install/update issues |
| Junction | `Steam\steamapps\common\<Game>` → external folder | Links external game to Steam |
| Workshop Mods | `Steam\steamapps\workshop\content\<appid>\` | Downloaded mods |
