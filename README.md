# OpenOnlineFix

An open-source Steam patch tool for enabling multiplayer on games. Reconstructed from reverse-engineering the OnlineFix patch system.

## What It Does

- **Hook Mode**: Injects into games via `winmm.dll` proxy, loads `OnlineFix64.dll` which hooks Steam API to fake AppID as Spacewar (480) for multiplayer
- **Proxy Mode**: Replaces `steam_api.dll` directly, proxying all exports to the original DLL while intercepting key functions
- **Emulator Mode**: Uses Goldberg Steam Emulator (GBE) for LAN-only play without Steam
- **Relay Multiplayer**: Custom relay server for public lobby discovery + real Steam P2P for game networking

## Features

- Auto-detect game architecture (x86/x64), injection method, and DRM
- Auto-search Steam AppID from game name
- Steamless integration for automatic Steamstub DRM unpacking
- EXE-swap for DRM-protected games (replaces with unpacked version)
- Local achievement/stats storage
- Steam overlay support (Shift+Tab)
- ManualDispatch callback patching for .NET / IL2CPP games (Steamworks.NET)
- PE import patching for games that don't load winmm.dll
- Relay server for public lobby browsing (filtered by real AppID)
- Real SteamID resolution for proper P2P networking
- Rich presence for Steam friend "Join Game" invites

## Relay Multiplayer

The relay system enables public lobby discovery across patched games:

1. **RelayClient64.dll** — Loaded by OnlineFix, connects to the relay server over TCP
2. **relay_server.py** — Central server that tracks lobbies and routes game data
3. **OnlineFix64.dll** — Hooks ISteamMatchmaking to mirror lobbies to relay, intercepts lobby list/join

**How it works:**
- Host creates a lobby normally through Steam → OnlineFix mirrors it to the relay server
- Other players browse public lobbies via relay (filtered by real AppID, not Spacewar)
- When joining, the client joins the host's **real** Steam lobby for native P2P networking
- Game data (password exchange, gameplay packets) flows through Steam's real infrastructure

## Requirements

- **Windows 10/11** (x64)
- **Python 3.10+** with `pefile` package (`pip install pefile`)
- **Visual Studio 2022+** (Build Tools with C++ workload for compiling DLLs)
- **Steam** (running, for multiplayer features)

## Quick Start

```powershell
pip install pefile
python gui.py
```

1. Click **Browse** to select the game directory
2. The tool auto-detects architecture, injection method, DRM, and AppID
3. Click **Build** to compile all needed DLLs
4. Click **Deploy to Game** to install the patch
5. Launch the game

### Running the Relay Server

```powershell
python relay_server.py
```

Listens on `0.0.0.0:1337` by default. Games connect via `OnlineFix.ini` config:

```ini
[Relay]
Server=YOUR_SERVER_IP
Port=1337
Enabled=1
```

## Project Structure

```
├── gui.py                    # Main GUI application
├── build_winmm_proxy.py      # winmm.dll proxy builder (hook mode loader)
├── build_onlinefix.py        # OnlineFix DLL builder (Steam API hooks + relay)
├── build_relay_client.py     # RelayClient DLL builder (TCP relay connection)
├── build_steamapi_proxy.py   # Steam API proxy DLL builder (proxy mode)
├── build_stubdrm.py          # StubDRM bypass DLL builder
├── build_overlay.py          # Steam overlay loader DLL
├── build_version_proxy.py    # version.dll proxy (alt loader)
├── build_emu_mode.py         # GBE emulator mode
├── build_eos_proxy.py        # EOS SDK proxy DLL builder (725 exports)
├── build_playfab_proxy.py    # PlayFab auth bypass builder (managed C#)
├── build_photon_proxy.py     # Photon proxy builder (skeleton)
├── build_gdk_proxy.py        # GDK/Xbox xsapi.dll proxy builder (47 exports)
├── build_unity_auth_proxy.py # Unity Cloud Auth bypass (winhttp.dll proxy, 92 exports)
├── build_system_native.py    # System.Native.dll stub for Unity 6 games
├── build_photon_auth_bypass.py # Photon Auth bypass for Mono games (R.E.P.O, PEAK)
├── build_playfab_bypass.py   # PlayFab auth bypass (native Mono hook, LoginWithSteam→LoginWithCustomID)
├── build_playfab_harmony.py  # PlayFab Harmony bypass (managed C# DLL, requires 0Harmony.dll)
├── deploy_game.py            # CLI deployment automation (scan/status/clean/kill/log/all)
├── check_game_health.py      # Game directory health scanner
├── test_all_games.py         # Automated batch test for all 32 games
├── build_all.py              # Build all DLLs at once
├── relay_server.py           # Relay multiplayer server
├── tools/
│   ├── relay_server.py       # Local relay server (TCP, port 1337)
│   └── Steamless/            # Steamless CLI for DRM unpacking
├── docs/
│   ├── TECHNICAL_REFERENCE.md
│   ├── CONTINUATION_GUIDE.md
│   ├── THIRD_PARTY_BYPASS.md
│   ├── RELAY_SERVER.md
│   ├── PLAYFAB_BYPASS.md
│   ├── GAME_STATUS.md
│   ├── REFERENCE_PATCH_ANALYSIS.md
│   ├── REFERENCE_PATCH_COMPARISON.md
│   ├── GAME_RESULTS.md
│   ├── GDK_BYPASS.md
│   ├── UNITY_AUTH_BYPASS.md
│   ├── UNITY6_SYSTEM_NATIVE.md
│   ├── PHOTON_AUTH_BYPASS.md
│   ├── DRG_ANALYSIS.md
│   └── ONLINEFIX_DECOMPILATION_GUIDE.md
├── other-ofme-games/         # Reference OnlineFix patches (16 games)
└── build/                    # Compiled DLLs (gitignored)
```

## Game Status (23 verified working)

### ✅ MP confirmed (2 players tested) — 4 games

| # | Game | Mode | Arch |
|---|------|------|------|
| 1 | Lethal Company | Hook | x64 |
| 2 | Stardew Valley | Hook | x64 |
| 3 | Gamble With Friends | Hook | x64 |
| 4 | Necesse | Hook | x64 |

### 🟢 Lobby works (host + Shift+Tab verified) — 19 games

| # | Game | Mode | Arch | Notes |
|---|------|------|------|-------|
| 5 | Teardown | Hook | x64 | StubDRM bypass |
| 6 | The Forest | Proxy | x64 | Old steam_api |
| 7 | Valheim | Hook | x64 | |
| 8 | R.E.P.O | Hook | x64 | |
| 9 | Project Zomboid | Hook | x64 | |
| 10 | Stick Fight | Proxy | x64 | Old steam_api, Unity Plugins path |
| 11 | Bread & Fred | Hook | x64 | EOS proxy needed for multiplayer |
| 12 | Cuphead | Proxy | x64 | Old steam_api |
| 13 | Moon Sweepers | Hook | x64 | |
| 14 | Core Keeper | Hook | x64 | Unity Mono, uses family-share license |
| 15 | Dome Keeper | Hook | x64 | Godot, DelayFakeAppId=1 |
| 16 | PlateUp | Hook | x64 | Unity Mono, DelayFakeAppId=1 |
| 17 | Ravenswatch | Hook | x64 | Custom engine, StubDRM + EOS |
| 18 | Risk of Rain 2 | Hook | x64 | Unity Mono, DelayFakeAppId=1, no Shift+Tab |
| 19 | RV There Yet | Hook | x64 | UE5, RedpointEOS, DelayFakeAppId=1 |
| 20 | Satisfactory | Hook (version.dll) | x64 | UE5, EOS proxy, DelayFakeAppId=1, MP confirmed |
| 21 | Defilade | Hook | x64 | Godot 4.7, DelayFakeAppId=1, can join servers |
| 22 | Deep Rock Galactic | Hook | x64 | UE4, DisableLLHooks=1, SpoofGetAppID=0 |
| 23 | Bodycam | Hook | x64 | UE5, EOS proxy, EAC bypass via shipping exe |

### 🔴 Blocked — server-side auth validates Steam tickets

| Game | Arch | Issue |
|------|------|-------|
| Phasmophobia | x64 | Unity Cloud auth rejects Spacewar token server-side |
| PEAK | x64 | Photon server-side auth — original OnlineFix is for MS Store version, not Steam |
| Raft | x64 | PlayFab server-side auth rejects Spacewar tickets (partially working, timing issue) |
| Payday 2 | x64 | version.dll proxy loads, needs further testing |

### 🔴 Not working — client-side issues

| Game | Arch | Issue |
|------|------|-------|
| Castle Crashers | x86 | SteamStub DRM exits before SteamAPI_Init is reached |
| Overcooked | x86 | Old CSteamworks P/Invoke path, hooks never trigger |
| Human Fall Flat | x86 | Crashes during ISteamMatchmaking vtable patching |
| Moving Out 2 | x64 | Game exits without ever calling SteamAPI_Init |
| Noita | x86 | Doesn't open with patch applied |

### 🟡 Untested

| Game | Arch | Issue |
|------|------|-------|
| Palworld | x64 | UE5 + SteamStub + EOS, untested |
| Hearts of Iron IV | x64 | Not installed (empty directory) |

## Third-Party Backend Support

Beyond Steam API hooks, OpenOnlineFix includes proxy DLLs for games that use third-party online services:

| Backend | Proxy DLL | Status | Games |
|---------|-----------|--------|-------|
| **EOS** (Epic Online Services) | `EOSSDK-Win64-Shipping.dll` | Built, tested | Bread & Fred, Bodycam, Ravenswatch, RV There Yet, PEAK, Risk of Rain 2, Satisfactory |
| **Photon** (Exit Games) | `PhotonAuthBypass.dll` (native Mono hook) | Working | R.E.P.O, PEAK |
| **PlayFab** (Microsoft) | `PlayFabBypass.dll` (native Mono hook) + `Custom.dll` (managed C#) | Built | Raft, Valheim, Dome Keeper |
| **EAC** (Easy Anti-Cheat) | Launcher bypass + stubs | Partial | Bodycam |
| **Unity 6** (System.Native) | `System.Native.dll` (POSIX-to-Win32 stub) | Working | Core Keeper |
| **Unity Auth** (Unity Cloud) | `winhttp.dll` proxy (92 exports) | Skeleton | Phasmophobia |

## Patching Patterns

- **Hook Mode (winmm.dll)**: Default for most games. Loads OnlineFix via dlllist.txt chain.
- **Proxy Mode**: For .NET games or when hook mode fails. Replaces steam_api DLL directly.
- **StubDRM**: For games with Steamstub DRM protection. Bypasses integrity checks.
- **DelayFakeAppId**: For Unity Mono games that check AppID before our hooks are ready.
- **PE Import Patching**: For games that don't naturally load winmm.dll.
- **ManualDispatch**: For modern Steamworks.NET games using SteamAPI_ManualDispatch_*.

## Technical Details

See [TECHNICAL_REFERENCE.md](docs/TECHNICAL_REFERENCE.md) for in-depth documentation on:
- Inline hooking mechanisms (14-byte and 5-byte short JMP)
- Vtable hooking for ISteamMatchmaking, ISteamNetworking, ISteamUser, ISteamFriends
- GetProcAddress trampoline system
- ManualDispatch callback injection
- Relay protocol (TCP framing, control/gamedata messages)
- Hidden return parameter handling for MSVC x64 ABI

## License

Educational and research purposes only.
