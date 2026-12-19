# OpenOnlineFix Relay System

## Overview

The relay system enables multiplayer between patched games by providing public lobby discovery filtered by real AppID. Since all patched games run as Spacewar (480), Steam's lobby system mixes all games together. The relay server groups lobbies by their real AppID so players only see lobbies for their game.

**Key design**: Relay is for **discovery only**. Once a player finds a lobby, they join the host's **real** Steam lobby for native P2P networking. Game data flows through Steam's infrastructure, not the relay.

The system has three parts:
- **Relay Server** (`relay_server.py`) — Python async TCP server
- **Relay Client** (`RelayClient64.dll` / `RelayClient.dll`) — C DLL loaded alongside OnlineFix
- **OnlineFix Integration** — Hooks in OnlineFix64.dll that bridge Steam API calls to relay

---

## How Multiplayer Works

### Host Flow
1. Game calls `CreateLobby()` → real Steam lobby created
2. OnlineFix sends `lobby_create` to relay server (mirror)
3. Game calls `SetLobbyData()` → OnlineFix mirrors key/value to relay, including `_real_lid` (the real lobby CSteamID)
4. Host is now visible on both Steam (as Spacewar) and relay (filtered by real AppID)

### Client Flow
1. Game calls `RequestLobbyList()` → OnlineFix sends `lobby_list` to relay
2. Relay returns lobbies for this AppID with metadata including `_real_lid`
3. OnlineFix creates fake lobby entries with the data, injects `LobbyMatchList_t` callback
4. Game displays lobbies normally (GetLobbyData, GetLobbyByIndex work from cached data)
5. Player clicks Join → game calls `JoinLobby(fake_lobby_id)`
6. OnlineFix looks up `real_lobby_id` from the relay lobby entry
7. Calls **real** Steam `JoinLobby(real_lobby_id)` → joins host's actual Steam lobby
8. Steam handles LobbyEnter callback, member lists, P2P — everything native

### P2P Networking
- When joined via real lobby (`g_in_real_lobby = 1`): P2P goes through Steam natively
- When relay-only (no real lobby available): P2P routed through relay server as fallback

---

## Protocol (Wire Format)

Every message over TCP:

```
[4 bytes: payload length (uint32 LE)] [1 byte: type] [payload]
```

| Type | Value | Payload |
|------|-------|---------|
| Control | `0x00` | JSON string |
| Game Data | `0x01` | 8-byte target SteamID (uint64 LE) + raw game packet |

For game data, target SteamID `0` means broadcast to everyone in the lobby/room.

---

## Relay Server (`relay_server.py`)

An async Python server using `asyncio`. Manages players, rooms (by AppID), and lobbies.

### Usage

```bash
python relay_server.py                    # Default: 0.0.0.0:1337
python relay_server.py --port 1337        # Custom port
python relay_server.py --host 0.0.0.0     # Bind to all interfaces
python relay_server.py --debug            # Enable debug logging
```

### Control Messages

| Client → Server | Fields | Description |
|-----------------|--------|-------------|
| `register` | `steam_id`, `app_id`, `name` | Register player |
| `set_steam_id` | `steam_id` | Update with real SteamID (resolved after init) |
| `lobby_create` | `max_players` | Create lobby (auto-named from player name) |
| `lobby_list` | — | List lobbies for your AppID |
| `lobby_join` | `lobby_id` | Join lobby |
| `lobby_leave` | — | Leave current lobby |
| `lobby_data` | `lobby_id`, `key`, `value` | Set lobby metadata |
| `heartbeat` | — | Keep-alive (send every 25s) |

### Server Features

- **Auto-cleanup**: checks every 30s, kicks players silent for 60s+
- **Host transfer**: when lobby host disconnects, next player becomes host
- **Empty lobby removal**: lobbies with no players are auto-deleted
- **1MB message cap**: rejects oversized packets
- **Room broadcast**: game data with target `0` goes to all in lobby (or room)
- **Direct send**: game data with specific SteamID goes to that player only
- **Metadata flattening**: lobby metadata (including `_real_lid`) is flattened into `lobby_list` responses
- **SteamID update propagation**: `set_steam_id` updates player registry, room membership, lobby host, and lobby player dicts

---

## Relay Client DLL (`build_relay_client.py`)

A standalone C DLL compiled with MSVC.

### Build

```bash
python build_relay_client.py              # x64 (RelayClient64.dll)
python build_relay_client.py --arch x86   # x86 (RelayClient.dll)
```

### Exported Functions

| Function | Purpose |
|----------|---------|
| `relay_connected()` | Returns 1 if connected to server |
| `relay_send_control(json)` | Send JSON control message |
| `relay_recv_control(buf, size)` | Receive next control message (non-blocking) |
| `relay_send(target, data, len, ch)` | Send game data packet |
| `relay_recv(ch, &from, buf, size, &len)` | Receive game data (non-blocking) |
| `relay_available(ch, &size)` | Check if game data is available |
| `relay_pump()` | Tick network: connect, recv, heartbeat |

### How It Loads

- **Hook mode**: Listed in `dlllist.txt`, loaded by winmm.dll proxy
- **Proxy mode**: Added to proxy's PE import table, or loaded via `dlllist.txt`

### Startup Sequence (Loader-Lock Safe)

1. **DllMain** (under loader lock): Read config, open log — no networking
2. **First `relay_pump()`** (called from game thread by OnlineFix): WSAStartup, connect, register
3. **Subsequent pumps**: recv, heartbeat every 25s, auto-reconnect every 5s on disconnect

---

## OnlineFix Integration

OnlineFix loads RelayClient64.dll via `LoadLibrary` and resolves its exports via `GetProcAddress`. All relay calls happen on the game thread (via GPA heavy work and ManualDispatch hooks).

### Key Integration Points

| OnlineFix Hook | Relay Action |
|---------------|-------------|
| GPA heavy work (every 200ms) | `relay_pump()`, `process_relay_control()`, `dispatch_fake_callbacks()` |
| `ManualDispatch_RunFrame` | `relay_pump()`, `process_relay_control()` |
| `CreateLobby` | Sends `lobby_create` to mirror the real lobby |
| `SetLobbyData` | Mirrors key/value to relay, sends `_real_lid` on first call |
| `RequestLobbyList` | Sends `lobby_list` to relay, allocates fake call for callback |
| `JoinLobby` | Looks up `real_lobby_id`, joins real Steam lobby |
| `LeaveLobby` | Resets `g_in_real_lobby`, keeps relay mirror alive |

### Fake Callback System

For ManualDispatch games, OnlineFix injects callbacks by:
1. Allocating a fake `SteamAPICall_t` handle with `alloc_fake_call(callback_id)`
2. Completing it with `complete_fake_call(handle, data, size)` when relay responds
3. Injecting `SteamAPICallCompleted_t` into `GetNextCallback`
4. Delivering the result in `GetAPICallResult`
5. Skipping the real `FreeLastCallback` for injected callbacks

---

## Current Status

| Feature | Status |
|---------|--------|
| Player registration & room grouping | ✅ Working |
| Heartbeat & stale cleanup | ✅ Working |
| Lobby create/join/leave/list | ✅ Working |
| Lobby metadata mirroring (SetLobbyData) | ✅ Working |
| Real lobby CSteamID forwarding (_real_lid) | ✅ Working |
| Real Steam lobby join | ✅ Working |
| ISteamMatchmaking vtable hooks (17 functions) | ✅ Working |
| ISteamNetworking vtable hooks (6 P2P functions) | ✅ Working |
| ManualDispatch callback injection | ✅ Working |
| Real SteamID resolution + relay update | ✅ Working |
| Rich presence (Join Game via friends list) | ✅ Working |
| Game data relay (P2P fallback) | ✅ Working |
| Config via OnlineFix.ini | ✅ Working |
| GUI integration (Auto Patch deploys RelayClient) | ✅ Working |

### Confirmed Working

- **Moon Sweepers**: Two players connected via relay public lobby, joined real Steam lobby, gameplay working with 0-1ms ping.
- **How to Fish**: Two players connected via relay public lobby + Spacewar invite. Unity Mono game with StubDRM bypass (reference StubDRM64.dll 101KB).

---

## Deployment Options

- **Local testing**: `python relay_server.py` on your PC, clients connect to `127.0.0.1:1337`
- **LAN party**: Run on one PC, others point to that PC's local IP
- **Internet play**: Run on a VPS with `--host 0.0.0.0`, give friends the public IP
- **Multiple games**: One server handles all games — rooms auto-separate by AppID
