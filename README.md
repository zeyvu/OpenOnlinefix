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
├── deploy_game.py            # CLI deployment automation (scan/status/clean/kill/log/all)
├── test_all_games.py         # Automated batch test for all 21 games
├── build_all.py              # Build all DLLs at once
├── relay_server.py           # Relay multiplayer server
├── tools/
│   └── Steamless/            # Steamless CLI for DRM unpacking
├── docs/
│   ├── TECHNICAL_REFERENCE.md
│   ├── CONTINUATION_GUIDE.md
│   ├── THIRD_PARTY_BYPASS.md
│   ├── RELAY_SERVER.md
│   ├── PLAYFAB_BYPASS.md
│   ├── REFERENCE_PATCH_ANALYSIS.md
│   ├── REFERENCE_PATCH_COMPARISON.md
│   ├── GAME_RESULTS.md
│   ├── GDK_BYPASS.md
│   ├── UNITY_AUTH_BYPASS.md
│   └── ONLINEFIX_DECOMPILATION_GUIDE.md
├── other-ofme-games/         # Reference OnlineFix patches (16 games)
└── build/                    # Compiled DLLs (gitignored)
```

## Tested Games

### Online multiplayer confirmed (8 games, 4 relay)

| Game | Mode | Arch | Engine | Notes |
|------|------|------|--------|-------|
| Lethal Company | Hook | x64 | Unity Mono | **MP confirmed** — public lobby joinable, Facepunch.Steamworks + Goldberg |
| Moon Sweepers | Hook | x64 | Unity IL2CPP | Relay MP, ManualDispatch, 2 players tested |
| How to Fish | Hook | x64 | Unity Mono | Relay MP, StubDRM bypass, 2 players tested |
| Stardew Valley | Hook | x64 | .NET 6 | Relay MP, Spacewar invites + LAN both work |
| Teardown | Proxy | x64 | Custom | Relay MP, Steamstub DRM, public matches work |
| Gamble With Your Friends | Hook | x64 | Unity | Spacewar invites, online confirmed |
| Necesse | Hook | x64 | Java | P2P LAN + Spacewar invites, online confirmed |
| Defilade | Hook | x64 | Godot 4.7 | GodotSteam, relay lobbies (CreateLobby/RequestLobbyList) |

### Launches and hooks work (needs MP test)

| Game | Mode | Arch | Engine | Hooks | Notes |
|------|------|------|--------|-------|-------|
| R.E.P.O | Hook | x64 | Unity Mono | Goldberg, 6 cb | Photon PUN + Facepunch, **Photon CustomAuth fails** (server-side Steam ticket validation) |
| Ravenswatch | Proxy | x64 | Custom (FMOD) | 6 callback | EOS proxy (651 exports), Goldberg, vtable patched |
| RV There Yet | Hook | x64 | UE5 | 32/0 skip | EOS proxy (RedpointEOS), 4 vtable patches |
| The Forest | Hook | x64 | Unity Mono | Goldberg, 6 cb | Pure Steam networking, 55-line log, clean |
| Core Keeper | Hook | x64 | Unity 6 | Goldberg, 6 cb | Facepunch + PlayFab, **stuck loading** (missing System.Native.dll — game install issue) |
| Overcooked | Hook | x86 | Unity | Goldberg, 2 cb | x86, 23-line clean log |
| Phasmophobia | Hook | x64 | Unity IL2CPP | 6 callback | Goldberg auto-detected, Unity Cloud auth blocks online |

### Single-player patched (launches and plays)

| Game | Mode | Arch | Engine | Notes |
|------|------|------|--------|-------|
| Terraria | Proxy | x86 | .NET | ManualDispatch callback patching, Spacewar 480 |
| Bread & Fred | Hook | x64 | Unity + EOS | EOS proxy built, reaches multiplayer lobby |
| Factorio | Hook | x64 | Custom | Server-side ticket verification blocks relay MP |
| Project Zomboid | Hook | x64 | Java | Must launch via .bat, not EXE |
| Hearts of Iron IV | Proxy | x64 | Clausewitz | Paradox launcher required |

### Third-party backend games (need proxy DLLs)

| Game | Backend | Status | Notes |
|------|---------|--------|-------|
| Raft | PlayFab | Managed bypass built | PlayFab auth rejects Spacewar tickets |
| Valheim | PlayFab | Managed bypass built | PlayFab auth rejects Spacewar tickets |
| Bodycam | EOS + EAC | EOS proxy built, EAC bypass partial | UE5, "Connection to Steam FAILED" |
| Content Warning | Photon | Skeleton proxy | Unity + Photon PUN |
| Phasmophobia | Photon + Unity Auth | Goldberg, 6 hooks, runs | Unity IL2CPP + Photon + Vivox, Goldberg auto-detected, Unity Cloud auth bypass skeleton built |

### Not compatible

| Game | Arch | Reason |
|------|------|--------|
| PEAK | x64 | Microsoft GDK (Xbox/MS Store), not Steam |

## Third-Party Backend Support

Beyond Steam API hooks, OpenOnlineFix includes proxy DLLs for games that use third-party online services:

| Backend | Proxy DLL | Status | Games |
|---------|-----------|--------|-------|
| **EOS** (Epic Online Services) | `EOSSDK-Win64-Shipping.dll` | Built, tested | Bread & Fred, Bodycam, Ravenswatch, RV There Yet |
| **PlayFab** (Microsoft) | `Custom.dll` (managed C#) | Built | Raft, Valheim |
| **Photon** (Exit Games) | `PhotonCustom.dll` (managed C#) | Skeleton | R.E.P.O, Content Warning, Phasmophobia |
| **EAC** (Easy Anti-Cheat) | Launcher bypass + stubs | Partial | Bodycam |
| **GDK** (Xbox Game Dev Kit) | `xsapi.dll` proxy (47 exports) | Skeleton | PEAK |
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
