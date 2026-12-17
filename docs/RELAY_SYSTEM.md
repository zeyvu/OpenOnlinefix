# OpenOnlineFix Relay System

## Overview

The relay system enables multiplayer between patched games by routing traffic through a custom server you control — replacing the original `online-fix.me:1337`. It has two parts:

- **Relay Server** (`relay_server.py`) — a Python async TCP server you run on any PC or VPS
- **Relay Client** (`RelayClient64.dll` / `RelayClient.dll`) — a C DLL loaded into the game alongside OnlineFix

When two players run the same game (same AppID), the server groups them into a room and forwards game packets between them.

---

## Protocol (Wire Format)

Every message over TCP:

```
[4 bytes: payload length (uint32 LE)] [1 byte: type] [payload]
```

| Type | Value | Payload |
|------|-------|---------|
| Control | `0x00` | JSON string (registration, lobbies, heartbeats) |
| Game Data | `0x01` | 8-byte target SteamID (uint64 LE) + raw game packet |

For game data, target SteamID `0` means broadcast to everyone in the lobby/room.

---

## Relay Server (`relay_server.py`)

An async Python server using `asyncio`. Manages three things:

### Players
Each connected client registers with their SteamID, AppID, and display name.

### Rooms
Automatic grouping by AppID — everyone playing the same game is in the same room.

### Lobbies
Optional sub-groups within a room. Players can create, join, leave, and list lobbies.

### Usage

```bash
python relay_server.py                    # Default: 0.0.0.0:1337
python relay_server.py --port 1337        # Custom port
python relay_server.py --host 0.0.0.0     # Bind to all interfaces
python relay_server.py --debug            # Enable debug logging
```

### Control Messages (JSON)

| Message | Fields | Description |
|---------|--------|-------------|
| `register` | `steam_id`, `app_id`, `name` | Register a player on the server |
| `lobby_create` | `max_players`, `lobby_name` | Create a new lobby |
| `lobby_list` | — | List lobbies for your game |
| `lobby_join` | `lobby_id` | Join an existing lobby |
| `lobby_leave` | — | Leave current lobby |
| `heartbeat` | — | Keep-alive (send every 25s) |
| `relay_status` | — | Get server stats |

### Server Features

- **Auto-cleanup**: checks every 30s, kicks players silent for 60s+
- **Host transfer**: when lobby host disconnects, next player becomes host
- **Empty lobby removal**: lobbies with no players are auto-deleted
- **1MB message cap**: rejects oversized packets
- **Room broadcast**: game data with target `0` goes to all players in lobby (or room if no lobby)
- **Direct send**: game data with a specific SteamID target goes only to that player

### Connection Lifecycle

1. Client connects via TCP to port 1337
2. Client sends `register` → server confirms, notifies room of new player
3. Client sends heartbeats every 25s (server kicks after 60s silence)
4. Game data packets relayed between players in same room/lobby
5. On disconnect: player removed, lobby updated, room notified

---

## Relay Client DLL (`build_relay_client.py`)

A standalone C DLL compiled with MSVC. Runs inside the game process.

### Build

```bash
python build_relay_client.py              # x64 (RelayClient64.dll)
python build_relay_client.py --arch x86   # x86 (RelayClient.dll)
```

### How It Loads

- **Hook mode** (winmm.dll proxy): Listed in `dlllist.txt`, loaded by OnlineFix via `LoadLibrary`
- **Proxy mode** (steam_api replacement): The proxy steam_api DLL patches the game's import table to reference `RelayClient.dll` with a `CreateThread` import

The `CreateThread` export is a dummy function aliased via .def file — it exists only so Windows can resolve the import and load the DLL.

### Startup Sequence (Loader-Lock Safe)

1. **DllMain** (runs under loader lock — no threads, no network):
   - Reads config from `OnlineFix.ini`
   - Opens `relay_client.log` for logging
   - Schedules a 10-second `CreateTimerQueueTimer`

2. **Timer fires** (10s later, outside loader lock):
   - Resolves player's SteamID via flat API (`SteamAPI_ISteamUser_GetSteamID`)
   - Falls back to pseudo-unique ID if API unavailable
   - Gets persona name via `SteamAPI_ISteamFriends_GetPersonaName`
   - Starts background worker thread

3. **Worker thread**:
   - Calls `WSAStartup` (safe outside DllMain)
   - Connects to relay server with 5s timeout (non-blocking connect + select)
   - Sends `register` JSON, waits for confirmation
   - Enters heartbeat loop (25s interval)
   - On disconnect: auto-reconnect after 15s

### Configuration (`OnlineFix.ini`)

```ini
[Main]
RealAppId=1167630    ; The game's real Steam AppID
FakeAppId=480        ; Spacewar (how patched players find each other)

[Relay]
Server=127.0.0.1     ; Relay server IP address
Port=1337            ; Relay server port
Enabled=1            ; 1 = connect to relay, 0 = disabled
```

### Logging

The client writes to `relay_client.log` in the same directory as the DLL. Example output:

```
[RELAY] RelayClient DLL loaded
[RELAY] Config: RealAppId=1167630, FakeAppId=480
[RELAY] Relay: Server=127.0.0.1, Port=1337, Enabled=1
[RELAY] Timer scheduled (10s delay)
[RELAY] Init timer fired, resolving SteamID...
[RELAY] Got SteamID via flat API: 76561198012345678
[RELAY] Starting relay worker...
[RELAY] Worker thread started (server=127.0.0.1:1337)
[RELAY] WSAStartup OK
[RELAY] TCP connected to 127.0.0.1:1337
[RELAY] Register response: {"type":"registered","status":"connected",...}
[RELAY] CONNECTED and registered (SteamID=76561198012345678, AppID=1167630)
```

---

## Current Status

| Feature | Status |
|---------|--------|
| Player registration & room grouping | Working |
| Heartbeat keep-alive & stale cleanup | Working |
| Lobby create/join/leave/list | Working (server-side) |
| Game data relay (broadcast + direct) | Working (server-side) |
| Auto-reconnect on disconnect | Working |
| Config via OnlineFix.ini | Working |
| GUI integration (Auto Patch deploys RelayClient) | Working |

---

## What's NOT Hooked Yet (Phase 3)

The relay infrastructure is built, but game-side networking hooks aren't wired up yet. The DLL connects and registers, but games don't send their multiplayer packets through it yet. To complete multiplayer:

1. **ISteamNetworkingSockets** — hook `SendMessageToConnection`, `ReceiveMessagesOnConnection`, etc. to route traffic through the relay
2. **ISteamMatchmaking** — redirect lobby create/join/list to the relay server instead of Steam matchmaking
3. **ISteamNetworking (legacy P2P)** — for older games using `SendP2PPacket` / `ReadP2PPacket`
4. **NAT traversal** — not needed: the relay server IS the NAT traversal (all traffic goes through it)

---

## Deployment Options

- **Local testing**: run `python relay_server.py` on your PC, clients connect to `127.0.0.1:1337`
- **LAN party**: run on one PC, others point to that PC's local IP
- **Internet play**: run on a VPS with `--host 0.0.0.0`, give friends the public IP
- **Multiple games**: one server handles all games — rooms auto-separate by AppID

---

## Architecture Diagram

```
┌──────────────────┐          TCP :1337          ┌──────────────────┐
│   Game Process   │◄──────────────────────────►│   Relay Server   │
│                  │                             │  (relay_server.py)│
│  OnlineFix64.dll │   register / heartbeat      │                  │
│  RelayClient64   │   game data relay           │  Rooms by AppID  │
│    .dll          │                             │  Lobby system    │
└──────────────────┘                             │  Player tracking │
                                                 └──────────────────┘
┌──────────────────┐          TCP :1337                    ▲
│   Game Process   │◄──────────────────────────────────────┘
│   (Player 2)     │   same AppID = same room
│  OnlineFix64.dll │   game packets relayed
│  RelayClient64   │   between players
│    .dll          │
└──────────────────┘
```
