# OpenOnlineFix

Open-source Steam patch tool for enabling online multiplayer. Reverse-engineered from OnlineFix and rebuilt from scratch.

**25 games working online** — Steam overlay, friends, invites all via real Steam.

## How It Works

Our custom transparent proxy replaces `steam_api64.dll`. It forwards ~1,500 exports to the real Valve DLL and overrides ~38 for AppID spoofing and auth. The game talks to real Steam — overlay, friends, invites all work natively.

```
Game loads steam_api64.dll (our proxy)
    ├── Forwards ~1,500 exports → steam_api64_valve.dll (real Valve DLL)
    ├── Overrides Init → FakeAppId=480 (Spacewar) for overlay
    ├── Overrides ISteamApps → RealAppId for auth/ownership
    ├── Overrides ISteamUserStats → achievement popup
    └── All other calls → real Steam (overlay, friends, invites, P2P)
```

## Quick Start

```powershell
pip install pefile
python gui.py
```

1. Click **Browse** to select the game folder
2. Auto-detects architecture, engine, DRM, AppID
3. Click **Build & Deploy**
4. Launch the game — Shift+Tab for Steam overlay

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
│   ├── UNIVERSAL_PROXY.md      # Our proxy architecture & features
│   └── ONLINEFIX_*.md          # Original OnlineFix reverse engineering
└── tools/
    └── Steamless.CLI.exe       # DRM unpacker
```

Each build script generates a C source file + compiles it to a DLL. You can read any script to understand exactly how that component works.

## Documentation

| Doc | Description |
|-----|-------------|
| [Universal Proxy](docs/UNIVERSAL_PROXY.md) | Our proxy architecture — all 38 overrides, config, build process |
| [OnlineFix Analysis](docs/ONLINEFIX_DLL_ANALYSIS.md) | Reverse engineering of original OnlineFix DLLs |
| [Decompilation Guide](docs/ONLINEFIX_DECOMPILATION_GUIDE.md) | Full decompilation of OnlineFix64.dll |

## License

Open source. [github.com/zeyvu/OpenOnlinefix](https://github.com/zeyvu/OpenOnlinefix)
