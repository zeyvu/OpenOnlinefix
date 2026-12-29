# OpenOnlineFix

Open-source Steam patch tool for enabling online multiplayer on games. Reverse-engineered from the OnlineFix patch system and rebuilt from scratch.

**22 games confirmed online working** — overlay, friends, invites all via real Steam. 40+ games tested total.

## Three Patch Modes

### 1. Universal Proxy (Custom Emulator) — Recommended

Our custom-built transparent proxy DLL. Replaces `steam_api64.dll`, forwards ~1,500 exports to the real Valve DLL, overrides only ~38 for AppID spoofing, auth, and workshop. The game talks to real Steam — overlay, friends list, invites all work natively.

**Features:**
- Automatic AppID spoofing (FakeAppId=480 Spacewar for overlay, RealAppId for auth)
- Steam overlay via Shift+Tab (shows Spacewar)
- Friend invites and join game via Steam
- Achievement popup overlay (custom GDI toast, Steam-style)
- Workshop/UGC support with AppID rewriting
- Auth ticket emulation (BeginAuthSession override)
- ManualDispatch callback interception
- PlayFab bypass (LoginWithSteam → LoginWithCustomID via Mono hook)
- Photon auth bypass (AuthType=None via Mono hook)
- Auto-detection of game architecture, engine, DRM, and third-party auth
- SteamStub DRM unpacking via Steamless

### 2. Hook/Proxy Mode (Real Steam)

The original OnlineFix approach. Uses `winmm.dll` (or `version.dll`) as a loader that injects `OnlineFix64.dll`, which hooks Steam API functions at runtime. Good for games where DLL replacement isn't possible.

**Files:** `winmm.dll` → `OnlineFix64.dll` → hooks `steam_api64.dll` in memory

### 3. Emulator Mode (Goldberg LAN)

Uses Goldberg Steam Emulator (GBE) for LAN-only play without Steam running. No internet required.

## Requirements

- **Windows 10/11** (x64)
- **Python 3.10+** with `pefile` package
- **Visual Studio 2022+** (Build Tools with C++ workload)
- **Steam** running (for Universal Proxy and Hook modes)

## Quick Start

```powershell
pip install pefile
python gui.py
```

1. Select your patch mode (Universal Proxy recommended)
2. Click **Browse** to select the game directory
3. The tool auto-detects architecture, engine, DRM, AppID, and third-party auth
4. Click **Build & Deploy** to compile and install the patch
5. Launch the game — Shift+Tab for Steam overlay

### Batch Scan

In Universal Proxy mode, click **Scan All Games** to scan every game in `C:\Games`:
- Shows patched/unpatched status per game
- Detects architecture, engine, AppID
- Identifies Photon/PlayFab games needing bypass DLLs

## Game Status

All patching is **fully automatic** — the tool detects injection method, architecture, engine, DRM, and third-party auth by scanning game files.

### Online Working (22) — Overlay + Lobby Confirmed

| # | Game | Arch | Engine | Patch Mode | Notes |
|---|------|------|--------|------------|-------|
| 1 | Lethal Company | x64 | Unity | Hook | ManualDispatch, overlay works |
| 2 | Stardew Valley | x64 | MonoGame | Hook | |
| 3 | Gamble With Friends | x64 | Unity | Hook | Overlay + invites confirmed |
| 4 | Teardown | x64 | Custom | Hook | SteamStub DRM bypass |
| 5 | Stick Fight | x64 | Unity | Proxy | Old steam_api |
| 6 | Dome Keeper | x64 | Godot | Hook | |
| 7 | RV There Yet | x64 | UE5 | Hook (version.dll) | EOS |
| 8 | Satisfactory | x64 | UE5 | Hook (version.dll) | EOS |
| 9 | Barotrauma | x64 | Custom | Hook | UGC queries working |
| 10 | REPO | x64 | Unity Mono | Hook | Photon auth bypass |
| 11 | Risk of Rain 2 | x64 | Unity Mono | Proxy | EOS |
| 12 | Ravenswatch | x64 | Custom | Hook | SteamStub DRM bypass, EOS |
| 13 | Defilade | x64 | Godot 4.7 | Hook | |
| 14 | Moon Sweepers | x64 | Unity | Hook | |
| 15 | Golf With Friends | x64 | Unity | Hook | UGC AppID rewriting |
| 16 | Bread & Fred | x86 | Unity+EOS | Proxy | Old steam_api |
| 17 | Valheim | x64 | Unity Mono | Hook | PlayFab bypass |
| 18 | Core Keeper | x64 | Unity Mono | Hook | PlayFab bypass |
| 19 | Project Zomboid | x64 | Java | Proxy | |
| 20 | Necesse | x64 | Java/LWJGL | Hook | JAR-patched steamworks4j |
| 21 | Deep Rock Galactic | x64 | UE4 | Hook | DisableLLHooks=1 |
| 22 | Portal 2 | x86 | Source | Proxy | x86 proxy in bin/ |

### Lobby Works / MP Not Tested with 2 Players (8)

Overlay and lobby creation work, but we haven't tested actual 2-player multiplayer yet.

| Game | Arch | Engine | Patch Mode | Notes |
|------|------|--------|------------|-------|
| PlateUp | x64 | Unity Mono | Hook | |
| Bodycam | x64 | UE5 | Hook | EOS proxy, EAC bypass |
| Cuphead | x64 | Custom | Proxy | Old steam_api |
| Rivals of Aether | x64 | GameMaker | Proxy | Online versus |
| Gang Beasts | x64 | Unity | Proxy | Online brawler |
| Killing Floor 2 | x64 | UE3 | Hook | Online co-op |
| Ultimate Chicken Horse | x64 | Unity | Proxy | Online party |
| Hearts of Iron IV | x64 | Paradox Clausewitz | Hook | Grand strategy MP |

### Not Tested / Old Patches (3)

| Game | Arch | Notes |
|------|------|-------|
| Factorio | x64 | Old patch, never launched |
| Meccha Chameleon | x64 | Old patch, empty log |
| Terraria | x86 | XNA, freezes after 11s of Steam init — ManualDispatch works but game hangs |

### Broken / Needs Fix (5)

| Game | Arch | Issue |
|------|------|-------|
| The Forest | x64 | Unity Mono — no Shift+Tab overlay, can't host a match |
| Raft | x64 | Unity — PlayFab server-side auth rejects Spacewar tickets, no overlay |
| Payday 2 | x64 | Diesel engine — stalls at 144MB after successful Steam init |
| Phasmophobia | x64 | Unity IL2CPP — cloud auth rejects Spacewar token, can't hook without Mono |
| Palworld | x64 | UE5 GDK — single player works, MP blocked by EOS server-side token validation |

### Broken / Old Patches (5)

Games that broke with old hook/proxy patches and haven't been retested with our emulator.

| Game | Arch | Issue |
|------|------|-------|
| Castle Crashers | x86 | SteamStub DRM exits before SteamAPI_Init is reached |
| Overcooked | x86 | Old CSteamworks P/Invoke path, hooks never trigger |
| Human Fall Flat | x86 | Crashes during ISteamMatchmaking vtable patching |
| Moving Out 2 | x64 | Game exits without ever calling SteamAPI_Init |
| Noita | x86 | Doesn't open with patch applied |

### Can't Work / Server-Side Blocked (2)

| Game | Arch | Issue |
|------|------|-------|
| Rust | x64 | Unity IL2CPP + EAC — Facepunch API rejects Spacewar tickets (401). Not possible |
| PEAK | x64 | GDK game — original OnlineFix is for MS Store version (GDK/Xbox auth), not Steam |

## Project Structure

```
├── gui.py                        # Main GUI (3 modes: Hook, Universal Proxy, Emulator)
├── build_custom_emu.py           # Universal proxy DLL builder (38 overrides + ~1,500 forwarded)
├── build_winmm_proxy.py          # winmm.dll proxy builder (hook mode loader)
├── build_onlinefix.py            # OnlineFix DLL builder (hook mode Steam API hooks)
├── build_relay_client.py         # RelayClient DLL builder (TCP relay)
├── build_photon_auth_bypass.py   # Photon auth bypass (Mono hook, AuthType=None)
├── build_playfab_bypass.py       # PlayFab bypass (Mono hook, LoginWithCustomID)
├── build_emu_mode.py             # Goldberg emulator mode
├── relay_server.py               # Relay server for public lobby discovery
├── deploy_game.py                # CLI deployment automation
├── docs/
│   ├── GAME_STATUS.md            # Detailed game compatibility report
│   ├── HOOK_PROXY_MODE.md        # How OnlineFix hook/proxy mode works
│   ├── UNIVERSAL_PROXY.md        # Our custom emulator architecture & features
│   ├── THIRD_PARTY_BYPASS.md     # Photon, PlayFab, EOS bypass techniques
│   └── RELAY_SYSTEM.md           # Relay multiplayer system documentation
├── tools/
│   └── Steamless/                # Steamless CLI for DRM unpacking
├── other-ofme-games/             # Reference OnlineFix patches (16 games)
└── build/                        # Compiled DLLs (gitignored)
```

## Documentation

### Our Patch System
| Doc | Description |
|-----|-------------|
| [Universal Proxy](docs/UNIVERSAL_PROXY.md) | Our custom emulator — architecture, all 38 overrides, config reference |
| [Hook/Proxy Mode](docs/HOOK_PROXY_MODE.md) | How the hook/proxy injection mode works |
| [Third-Party Bypass](docs/THIRD_PARTY_BYPASS.md) | Photon, PlayFab, EOS auth bypass techniques |
| [Game Status](docs/GAME_STATUS.md) | Full compatibility report with all test results |
| [Relay System](docs/RELAY_SYSTEM.md) | Public lobby discovery + relay multiplayer |

### Original OnlineFix Reverse Engineering
| Doc | Description |
|-----|-------------|
| [DLL Analysis](docs/ONLINEFIX_DLL_ANALYSIS.md) | Full analysis of OnlineFix DLLs — SHA-256 hashes, signatures, how they work together |
| [Decompilation Guide](docs/ONLINEFIX_DECOMPILATION_GUIDE.md) | Detailed decompilation of OnlineFix64.dll — every function, every hook |
| [Decompilation Index](docs/ONLINEFIX_DECOMPILATION_INDEX.md) | Function map with addresses and purposes from Ghidra/IDA output |
| [Reference Patches](docs/REFERENCE_PATCH_ANALYSIS.md) | Analysis of original OnlineFix patches across 16 games |
| [Patch Comparison](docs/REFERENCE_PATCH_COMPARISON.md) | Side-by-side comparison of OnlineFix vs our implementation |
| [PE Info](docs/OnlineFix64_pe_info.txt) | PE header, sections, entry point of OnlineFix64.dll |
| [Exports](docs/OnlineFix64_exports.txt) | Exported functions from OnlineFix64.dll |
| [Imports](docs/OnlineFix64_imports.txt) | Imported DLLs and functions |
| [Strings](docs/OnlineFix64_strings.txt) | Extracted strings (config keys, API names, URLs) |

## How It Works (Universal Proxy)

```
Game loads steam_api64.dll (our proxy)
    ├── Forwards ~1,500 exports to steam_api64_valve.dll (real Valve DLL)
    ├── Overrides SteamAPI_Init → sets FakeAppId=480 for overlay
    ├── Overrides ISteamApps → returns RealAppId for auth/ownership
    ├── Overrides ISteamUserStats → achievement popup overlay
    ├── Overrides ISteamUser → auth ticket handling
    ├── Loads relay DLL if present (public lobby discovery)
    ├── Loads bypass DLLs via dlllist.txt (Photon/PlayFab)
    └── All other calls → real Steam (overlay, friends, invites, P2P)
```

## License

Open source. See [GitHub](https://github.com/zeyvu/OpenOnlinefix).
