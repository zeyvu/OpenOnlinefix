# OpenOnlineFix

Open-source Steam patch tool for enabling online multiplayer, Steam library integration, and Workshop mod support. Reverse-engineered from OnlineFix and rebuilt from scratch.

**25 games working online** — Steam overlay, friends, invites all via real Steam.
**35 games in Steam library** — appear as legit installed games with Workshop support.

## Features

- **Online multiplayer** — play with friends via Spacewar (Steam P2P, invites, lobbies)
- **Steam library integration** — games appear in your real Steam library with correct metadata
- **Workshop mod support** — subscribe and download mods directly from Steam Workshop
- **Achievement popups** — Steam-like toast notifications for achievements
- **Co-op hosting** — host game servers with automatic AppID retry
- **Friend patching** — share the proxy with friends so they can join your games

## How It Works

Our custom transparent proxy replaces `steam_api64.dll`. It forwards ~1,500 exports to the real Valve DLL and overrides ~38 for AppID spoofing, auth, workshop, and achievements. The game talks to real Steam — overlay, friends, invites all work natively.

```
Game loads steam_api64.dll (our proxy, ~165 KB)
    ├── Forwards ~1,500 exports → steam_api64_valve.dll (real Valve DLL)
    ├── Overrides Init → FakeAppId=480 (Spacewar) for overlay
    ├── Overrides ISteamApps → RealAppId for auth/ownership
    ├── Overrides ISteamUGC → vtable hooking for Workshop mod support
    ├── Overrides ISteamUserStats → achievement popup
    ├── Overrides GameServer_Init → auto-retry with RealAppId for co-op hosting
    └── All other calls → real Steam (overlay, friends, invites, P2P)
```

### Steam Library Integration

Games appear in your real Steam library via fake appmanifest files:

```
steamapps/
├── appmanifest_108600.acf      ← Fake manifest (tells Steam "PZ is installed")
├── common/
│   └── Project Zomboid/        ← Junction → C:\Games\projectzomboid\...
└── workshop/
    └── content/108600/         ← Workshop mods downloaded here by Steam
```

Build IDs come from [Hubcap Manifest](https://hubcapmanifest.com/) lua files so Steam doesn't try to "update" the game.

### Workshop Mods

The proxy hooks ISteamUGC vtable calls to report subscribed mods:

```
User subscribes via Shift+Tab → Steam downloads to workshop/content/<AppID>/
    → Our vtable hooks report mods to the game
    → Game loads mods normally
```

## Quick Start

### GUI (single game)
```powershell
pip install pefile
python gui.py
```

1. Click **Browse** to select the game folder
2. Auto-detects architecture, engine, DRM, AppID
3. Click **Build & Deploy**
4. Launch the game — Shift+Tab for Steam overlay

### Add ALL games to Steam Library + Workshop
```powershell
# Dry run first (see what would change)
python build_custom_emu.py --setup-library --dry-run

# Do it for real
python build_custom_emu.py --setup-library

# Single game
python build_custom_emu.py --setup-game "C:\Games\lethalcompany"
```

This creates fake manifests, junctions, deploys proxy DLLs, and sets up workshop folders for every game. Restart Steam after running.

**Requirements:** Windows 10/11, Python 3.10+, Visual Studio Build Tools (C++), Steam running.

## Game Status

### Working (25)

| # | Game | Arch | Engine |
|---|------|------|--------|
| 1 | Lethal Company | x64 | Unity |
| 2 | Stardew Valley | x64 | MonoGame |
| 3 | Gamble With Friends | x64 | Unity |
| 4 | Teardown | x64 | Custom |
| 5 | Stick Fight | x64 | Unity |
| 6 | Dome Keeper | x64 | Godot |
| 7 | RV There Yet | x64 | UE5 |
| 8 | Satisfactory | x64 | UE5 |
| 9 | Barotrauma | x64 | Custom |
| 10 | REPO | x64 | Unity Mono |
| 11 | Risk of Rain 2 | x64 | Unity Mono |
| 12 | Ravenswatch | x64 | Custom |
| 13 | Defilade | x64 | Godot |
| 14 | Moon Sweepers | x64 | Unity |
| 15 | Golf With Friends | x64 | Unity |
| 16 | Bread & Fred | x86 | Unity |
| 17 | Valheim | x64 | Unity Mono |
| 18 | Core Keeper | x64 | Unity Mono |
| 19 | Project Zomboid | x64 | Java |
| 20 | Necesse | x64 | Java/LWJGL |
| 21 | Deep Rock Galactic | x64 | UE4 |
| 22 | Portal 2 | x86 | Source |
| 23 | Rivals of Aether 2 | x86 | GameMaker |
| 24 | Noita | x86 | Custom |
| 25 | Factorio | x64 | Custom |

### Not Tested (3)

| Game | Arch | Note |
|------|------|------|
| PlateUp | x64 | Not installed |
| Bodycam | x64 | Not installed |
| Hearts of Iron IV | x64 | Not installed |

### Broken — No Overlay (5)

Steam init works, game runs, but Shift+Tab overlay doesn't activate.

| Game | Arch | Issue |
|------|------|-------|
| Cuphead | x64 | Partial overlay — friend list works but incomplete |
| Ultimate Chicken Horse | x64 | No Shift+Tab, can't host |
| The Forest | x64 | No Shift+Tab, can't host |
| Overcooked | x86 | Game runs, no overlay |
| Human Fall Flat | x86 | No GUI window |

### Broken — Crashes (5)

| Game | Arch | Issue |
|------|------|-------|
| Gang Beasts | x64 | Coatsink platform SDK crash |
| Meccha Chameleon | x64 | UE5 delay-load crash |
| Terraria | x86 | No GUI window (XNA) |
| Payday 2 | x64 | Exits silently after init |
| Castle Crashers | x86 | SteamStub DRM unpack fails |

### Server-Side Blocked (4)

Backend servers reject Spacewar auth tickets.

| Game | Issue |
|------|-------|
| Rust | Facepunch API rejects tickets |
| PEAK | GDK game, not Steam |
| Palworld | EOS server-side validation |
| Moving Out 2 | Team17 server auth required |

## Project Structure

```
├── gui.py                      # Patch tool GUI — auto-detect, build, deploy
├── build_custom_emu.py         # Universal proxy DLL builder (C + ASM → DLL)
├── build_hook_mode.py          # Hook mode loader (winmm.dll proxy)
├── build_onlinefix_hooks.py    # OnlineFix-style Steam API hooks DLL
├── build_photon_bypass.py      # Photon auth bypass (Mono hook → AuthType=None)
├── build_playfab_bypass.py     # PlayFab bypass (Mono hook → LoginWithCustomID)
├── build_emu_mode.py           # Goldberg emulator mode (LAN multiplayer)
├── build_relay_client.py       # Relay client DLL (public lobby discovery)
├── build_overlay.py            # Achievement popup overlay (GDI toast)
├── docs/
│   ├── CUSTOM_EMU_GUIDE.md     # Full emulator guide (all systems documented)
│   ├── UNIVERSAL_PROXY.md      # Proxy architecture deep-dive
│   ├── HOOK_MODE.md            # Hook mode (winmm.dll proxy + OnlineFix hooks)
│   ├── EMULATOR_LAN_MODE.md    # Goldberg emulator (LAN mode)
│   ├── THIRD_PARTY_BYPASSES.md # Photon, PlayFab, Relay, Overlay bypasses
│   └── ONLINEFIX_*.md          # Original OnlineFix reverse engineering
└── tools/
    └── Steamless.CLI.exe       # DRM unpacker
```

Each build script generates a C source file + compiles it to a DLL. You can read any script to understand exactly how that component works.

## Documentation

### Custom Emulator (Our System)

| Doc | Description |
|-----|-------------|
| [Custom Emulator Guide](docs/CUSTOM_EMU_GUIDE.md) | **Full guide** — architecture, Spacewar trick, auth tickets, Workshop vtable hooking, achievements, GameServer retry, library integration, all 47+ overrides documented |
| [Universal Proxy](docs/UNIVERSAL_PROXY.md) | Proxy architecture deep-dive, ASM thunk system, build process |
| [Hook Mode](docs/HOOK_MODE.md) | winmm.dll proxy loader, OnlineFix64.dll hooks, steamclient redirect, when to use vs Universal Proxy |
| [Emulator (LAN) Mode](docs/EMULATOR_LAN_MODE.md) | Goldberg Steam Emulator mode — offline/LAN multiplayer, no Steam required |
| [Third-Party Bypasses](docs/THIRD_PARTY_BYPASSES.md) | Photon auth bypass, PlayFab bypass, Relay client, Steam overlay loader, EOS status |

### Original OnlineFix Reverse Engineering

| Doc | Description |
|-----|-------------|
| [OnlineFix Analysis](docs/ONLINEFIX_DLL_ANALYSIS.md) | Reverse engineering of original OnlineFix DLLs |
| [Decompilation Guide](docs/ONLINEFIX_DECOMPILATION_GUIDE.md) | Full decompilation of OnlineFix64.dll |
| [Decompilation Index](docs/ONLINEFIX_DECOMPILATION_INDEX.md) | Index of decompiled functions and structures |

## License

Open source. [github.com/zeyvu/OpenOnlinefix](https://github.com/zeyvu/OpenOnlinefix)
