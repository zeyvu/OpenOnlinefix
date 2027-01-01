# Steam Lua Injection System — How It Works

Manifest ZIP files carry depot keys and manifest IDs that, once placed in Steam's directories, make Steam treat any game as fully owned — enabling downloads, workshop access, and the Play button.

---

## Overview

Steam's Library UI decides whether to show **Play** or **Buy** not by checking a license server in real time, but by reading local data: depot manifests, decryption keys, and a JavaScript layer that renders the button.

The lua injection system exploits this by placing the right files in the right directories, then letting a CEF (Chromium Embedded Framework) injector modify the Library's JavaScript to treat the game as owned.

### Three Components

```
┌─────────────────────┐     ┌──────────────────────────────┐     ┌─────────────────────────┐
│   Manifest ZIP      │     │     Steam Directories        │     │    CEF Injection         │
│                     │     │                              │     │                         │
│  ├── 602960.lua     │────>│  config/stplug-in/           │     │  Chrome DevTools Proto   │
│  ├── 602961_*.manifest──> │  depotcache/                 │────>│  Port 8080 (WebSocket)   │
│  └── 602963_*.manifest    │                              │     │  Modifies Library UI     │
└─────────────────────┘     └──────────────────────────────┘     └─────────────────────────┘
         │                              │                                    │
    You provide             lua_injector.py installs              LuaTools handles
    the ZIP file            files to Steam dirs                   the UI injection
```

---

## The Manifest ZIP File

Each ZIP file contains everything needed to fake ownership of one game:

### Contents

| File | Purpose | Destination |
|------|---------|-------------|
| `{appId}.lua` | Depot IDs + AES-256 decryption keys | `{Steam}/config/stplug-in/` |
| `{depotId}_{manifestGid}.manifest` | Binary depot manifest (file list, hashes, chunks) | `{Steam}/depotcache/` |

### The `.lua` File Format

```lua
-- 602960's Lua and Manifest Created by Hubcap Manifest
-- Barotrauma
-- Created: December 21, 2026 at 07:34:18 EST
-- Total Depots: 5

-- MAIN APPLICATION
addappid(602960, 1, "78724f00a8538c7548a770db37d02b6d5872204c12aa66972ddf965bd6b45792") -- Barotrauma

-- MAIN APP DEPOTS
addappid(602961, 1, "9548ba939f90ad1341ef0ea0125642dabf42d425fed0a4a5b2ad3d40a88af1d2") -- Win Content
setManifestid(602961, "7802223506170095622", 1226802851)

addappid(602962, 1, "aa05725821345dfdedd93eaef1f0f4fb6e399b95cffc47dbabf9134a7eeca1d9") -- Linux
setManifestid(602962, "9039635484625142538", 1232644938)

-- DLCS WITH DEDICATED DEPOTS
addappid(1197650)
addappid(1197650, 1, "179a1e7986e8029892a8442b25794a7e3e6ca59e33a87f8b00233ab4a8fe5ddb") -- Supporter Pack
setManifestid(1197650, "4582887644478638575", 437541952)
```

### Function Reference

| Function | Parameters | Description |
|----------|-----------|-------------|
| `addappid(depotId, 1, "key")` | depot ID, always `1`, AES-256 hex key | Registers a depot with its decryption key |
| `addappid(depotId)` | depot ID only | Registers a DLC app ID (no key needed) |
| `setManifestid(depotId, "gid", size)` | depot ID, manifest GID string, size on disk | Links a manifest file to its depot |

### Where to get ZIP files

ZIP manifest files are created by tools like [Hubcap Manifest](https://hubcapmanifest.com/) which extract depot keys and manifests from Steam's CDN. The ZIPs are distributed in communities and contain everything needed for the injection.

---

## Installation Flow

### What `lua_injector.py` Does

When you run `python lua_injector.py install game.zip`, the following happens:

```
1. Open the ZIP file
   └── Find .lua and .manifest files inside

2. Parse the .lua file
   └── Extract: AppID, game name, depot IDs, decryption keys, manifest GIDs

3. Copy .lua file
   └── game.lua  →  C:\Program Files (x86)\Steam\config\stplug-in\{appId}.lua

4. Copy .manifest files
   └── {depotId}_{gid}.manifest  →  C:\Program Files (x86)\Steam\depotcache\

5. Done — Steam now has the depot data
   └── LuaTools' CEF injector modifies the UI on next tick
```

### Steam Directory Structure After Installation

```
C:\Program Files (x86)\Steam\
├── config\
│   └── stplug-in\                    ← Lua files go here
│       ├── 383980.lua                   (Rivals of Aether)
│       ├── 550.lua                      (Left 4 Dead 2)
│       ├── 602960.lua                   (Barotrauma)
│       └── ...
├── depotcache\                       ← Manifest files go here
│   ├── 383981_6494335658358269888.manifest
│   ├── 551_6414216332926769076.manifest
│   ├── 602961_7802223506170095622.manifest
│   └── ...
└── ...
```

---

## How the Play Button Changes

### The Problem

Steam's Library UI is built with **React** inside a **Chromium Embedded Framework (CEF)** browser. The Play/Buy button decision is made in JavaScript, not by calling C++ license-check functions like `BIsSubscribedApp`. This means:

- Hooking `BIsSubscribedApp` in `steamclient64.dll` does **NOT** change the button
- Modifying `config.vdf` or creating `appmanifest` files does **NOT** change the button
- The ONLY way to change it is by modifying the JavaScript running in Steam's CEF browser

### The Solution: CEF JavaScript Injection

LuaTools runs a background service (`CefInjectorService`) that:

1. **Connects to Steam's CEF debug port** at `http://127.0.0.1:8080/json`
   - Steam must be started with CEF debugging enabled
   - This exposes a Chrome DevTools Protocol (CDP) endpoint

2. **Finds Steam Library tabs** by scanning the JSON list of available pages
   - Looks for tabs with specific URLs (store pages, library pages)

3. **Injects JavaScript** via WebSocket using CDP's `Runtime.evaluate`
   - Loads `luatools.js` + a Millennium polyfill into the page
   - The JavaScript intercepts the Library's ownership checks

4. **Runs an HTTP backend** at `http://127.0.0.1:6767`
   - The injected JavaScript calls back to this server
   - Key endpoints:
     - `GET /has/{appId}` — checks if a `.lua` file exists for this game
     - `GET /loaded-apps` — lists currently loaded games
     - `POST /add/{appId}` — triggers adding a game

### CEF Debug Port

Steam's CEF debug port (`8080`) must be enabled. This can be done by:
- Running LuaTools (it handles this automatically)
- Starting Steam with `-cef-enable-debugging` flag
- Creating `steam_dev.cfg` in the Steam directory with `@cef-enable-debugging 1`

### Available Steam JavaScript API

Inside the SharedJSContext (`steamloopback.host`), these APIs are available:

```javascript
// Check ownership (returns what C++ reports — not what the UI shows)
SteamClient.Apps.GetIsSubscribedApp(383980)

// App store and details
appStore.GetAppOverviewByAppID(383980)
appDetailsStore  // cached app details
appDetailsCache  // detailed app info cache

// Workshop
SteamClient.Apps.GetSubscribedWorkshopItems(383980)
SteamClient.Apps.SubscribeWorkshopItem(383980, workshopItemId)
SteamClient.Apps.DownloadWorkshopItem(383980, workshopItemId)
```

---

## Our Tool: `lua_injector.py`

### Usage

```bash
# Install a game from a manifest ZIP
python lua_injector.py install "C:\path\to\602960.zip"

# Install multiple games
python lua_injector.py install "C:\Users\you\Downloads\lua-manifests\550.zip"
python lua_injector.py install "C:\Users\you\Downloads\lua-manifests\383980.zip"

# List all injected games
python lua_injector.py list

# Remove an injected game
python lua_injector.py uninstall 602960
```

### Example Output

```
$ python lua_injector.py install 550.zip
Installing: Left 4 Dead 2 (AppID: 550)
  Depots: 9
  Manifests: 8
  -> C:\Program Files (x86)\Steam\config\stplug-in\550.lua
  -> C:\Program Files (x86)\Steam\depotcache\557_1340205998014749215.manifest
  -> C:\Program Files (x86)\Steam\depotcache\553_7156914421218846636.manifest
  -> C:\Program Files (x86)\Steam\depotcache\556_600438406960901575.manifest
  ...
Done! Left 4 Dead 2 injected into Steam.
```

```
$ python lua_injector.py list
     AppID  Depots  Manifests  Name
------------------------------------------------------------
    383980       3          2  Rivals of Aether
       550       9          8  Left 4 Dead 2
    602960       5          5  Barotrauma
```

### How It Compares to LuaTools

| Feature | LuaTools | Our `lua_injector.py` |
|---------|----------|----------------------|
| Install from ZIP | ✅ GUI file picker | ✅ CLI command |
| Extract .lua to stplug-in | ✅ | ✅ |
| Extract .manifest to depotcache | ✅ | ✅ |
| Parse .lua format | ✅ | ✅ |
| List installed games | ✅ | ✅ |
| Uninstall (remove files) | ✅ | ✅ |
| CEF JavaScript injection | ✅ Built-in | ❌ Relies on LuaTools |
| HTTP backend (port 6767) | ✅ Built-in | ❌ Not needed |
| GUI | ✅ WPF (.NET 8) | ❌ CLI only (GUI integration planned) |

> **Note:** Our tool handles the file installation part. The CEF injection that changes the Play button is currently handled by LuaTools running in the background. Building our own CEF injector is a future goal.

---

## What This Enables

Once a game is injected:

| Capability | Status | How |
|-----------|--------|-----|
| **Play button** in Steam Library | ✅ Shows "Install" or "Play" | CEF injection modifies the UI |
| **Download the game** from Steam CDN | ✅ Works | Manifest + depot keys tell Steam what to download |
| **Workshop access** | ✅ Works | Steam thinks you own the game |
| **Subscribe to workshop items** | ✅ Works | Via Steam client or in-game |
| **Cloud saves** | ✅ Works | Steam Cloud syncs normally |
| **Achievement tracking** | ✅ Works | Via Steam overlay |
| **Online play** | ⚠️ Needs our emulator | The lua injection fakes ownership, our emulator handles online |

### Full Workflow

```
1. Get a manifest ZIP for the game you want
2. Run: python lua_injector.py install game.zip
3. Make sure LuaTools is running (for CEF injection)
4. Open Steam Library → game shows "Install" button
5. Click Install → Steam downloads the game from CDN
6. Click Play → game launches as if you own it
7. Workshop mods download automatically
8. For online play → apply our universal emulator patch
```

---

## Technical Details

### Why This Works

Steam's content delivery and DRM are separate systems:

- **Content delivery** uses depot manifests + AES decryption keys to download and decrypt game files. These are static and can be extracted.
- **DRM** (if any) is applied per-game by the developer using Steamworks SDK. Many games have no DRM beyond Steam's ownership check.
- **The Library UI** renders in a Chromium browser and makes its own decisions about what buttons to show, based on JavaScript state that can be modified via CDP.

### What LuaTools Does NOT Do

Through reverse-engineering LuaTools.dll (1.5MB .NET 8 WPF app), we confirmed it does NOT:

- Hook any C++ functions in steamclient64.dll
- Modify config.vdf or appmanifest files
- Use internal Steam interfaces (IClientEngine, IClientUser, IClientBilling)
- Modify any Steam binaries
- Use GreenLuma or any DLL injection

It ONLY:
1. Places `.lua` files in `config/stplug-in/`
2. Places `.manifest` files in `depotcache/`
3. Injects JavaScript into Steam's CEF browser via Chrome DevTools Protocol

### Key Steam Paths

| Path | Purpose |
|------|---------|
| `{Steam}/config/stplug-in/` | Lua plugin files (one per game) |
| `{Steam}/depotcache/` | Binary manifest files |
| `http://127.0.0.1:8080/json` | CEF debug port (Chrome DevTools Protocol) |
| `http://127.0.0.1:6767/` | LuaTools HTTP backend |
| `steamloopback.host` | Steam's internal JavaScript context |

---

## Reverse Engineering Sources

This documentation is based on decompiling LuaTools.dll using ILSpyCMD:

- `LuaInstaller.cs` — Core installer logic (ZIP extraction)
- `CefInjectorService.cs` — CEF JavaScript injection via CDP
- `SteamService.cs` — Steam path detection
- `LuaFileParser.cs` — Parses `addappid`/`setManifestid` commands
- `SteamLibraryService.cs` — Reads appmanifest files to list installed games
