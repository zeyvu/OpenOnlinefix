# Steam Relay Server — Design & Implementation

## What Is Steam Relay?

Steam's networking relay (ISteamNetworkingSockets / ISteamNetworkingUtils) provides NAT traversal and packet relay for multiplayer games. When two players can't connect directly (NAT, firewalls), Steam routes packets through Valve's relay servers.

Games show "Steam Relay Status: Connected/Not Connected" based on whether `InitRelayNetworkAccess()` succeeded and the client connected to relay infrastructure.

## Why We Need Our Own

- **Valve's relay doesn't work with Spacewar (480)**: Calling `InitRelayNetworkAccess()` with AppID 480 causes an ACCESS_VIOLATION crash. Valve doesn't provision relay infrastructure for Spacewar.
- **Real OnlineFix uses `online-fix.me:1337`**: Their client DLL connects to this custom relay server instead of Valve's. The server is VMProtect-protected and cannot be decompiled.
- **Without relay**: Games show "Not Connected", lobby creation fails, multiplayer matchmaking doesn't work (error 7000 on some games).

## How Steam Networking Relay Works

### Normal Flow (Valve's Relay)
```
1. Game calls SteamAPI_Init()
2. Game calls InitRelayNetworkAccess()
3. Steam client fetches network config from Valve (SDR = Steam Datagram Relay)
4. Client connects to nearest Valve relay node
5. Game creates ISteamNetworkingSockets listen socket
6. Other players connect via relay
7. Packets: Player A → Relay → Player B
```

### What We Need To Replicate
```
1. Game calls SteamAPI_Init() → runs as Spacewar (480)
2. Our hook intercepts InitRelayNetworkAccess() → connects to OUR relay
3. Our relay server handles:
   - Player registration (SteamID + game AppID)
   - NAT traversal / hole punching
   - Packet relay when direct connection fails
   - Lobby listing / matchmaking
4. Game creates listen socket → our hook redirects to our relay
5. Other players connect via our relay
```

## Architecture

### Option A: Simple WebSocket Relay (Recommended First Step)

A lightweight relay server that patches games can connect to for basic multiplayer.

```
┌─────────────┐     WebSocket      ┌──────────────────┐     WebSocket      ┌─────────────┐
│  Player A   │ ←────────────────→ │   Relay Server   │ ←────────────────→ │  Player B   │
│ (patched    │    (port 1337)     │  (Python/Node)   │    (port 1337)     │ (patched    │
│  game)      │                    │                  │                    │  game)      │
└─────────────┘                    │  - Room mgmt     │                    └─────────────┘
                                   │  - Packet relay  │
                                   │  - Player list   │
                                   └──────────────────┘
```

**Server** (Python with asyncio + websockets):
- Listens on port 1337 (same as online-fix.me)
- Rooms keyed by `RealAppId` (all players with same AppId see each other)
- Simple packet forwarding between room members
- Heartbeat/keepalive to detect disconnects

**Client Hook** (in OnlineFix64.dll):
- After SteamAPI_Init, connect to relay server via TCP/WebSocket
- Register with SteamID + RealAppId
- Hook ISteamNetworkingSockets to route traffic through relay
- Report "Connected" status to game

### Option B: Full SDR Replacement (Advanced)

Replace Valve's SDR (Steam Datagram Relay) entirely with our own DTLS-based relay. This is what online-fix.me likely does. Much more complex but provides true NAT traversal.

### Option C: Direct P2P with STUN/TURN (Most Robust)

Use standard WebRTC-style NAT traversal:
- STUN server for hole punching (free, many public servers)
- TURN server for relay fallback
- Our server only handles signaling + matchmaking

## Implementation Plan — Option A

### Phase 1: Relay Server (Python)

```python
# relay_server.py — Simple game relay server
import asyncio
import websockets
import json
import struct

# Room = all players with same RealAppId
rooms = {}  # {app_id: {steam_id: websocket}}

async def handle_client(ws, path):
    steam_id = None
    app_id = None
    try:
        # First message: registration
        msg = await ws.recv()
        data = json.loads(msg)
        steam_id = data['steam_id']
        app_id = data['app_id']
        
        if app_id not in rooms:
            rooms[app_id] = {}
        rooms[app_id][steam_id] = ws
        
        # Notify others in room
        for sid, other_ws in rooms[app_id].items():
            if sid != steam_id:
                await other_ws.send(json.dumps({
                    'type': 'player_joined',
                    'steam_id': steam_id
                }))
        
        # Send room state to new player
        await ws.send(json.dumps({
            'type': 'room_state',
            'players': list(rooms[app_id].keys()),
            'status': 'connected'
        }))
        
        # Relay loop
        async for message in ws:
            if isinstance(message, bytes):
                # Binary = game data packet, relay to target
                target_id = struct.unpack('<Q', message[:8])[0]
                payload = message[8:]
                if target_id in rooms.get(app_id, {}):
                    target_ws = rooms[app_id][target_id]
                    # Prepend sender ID
                    await target_ws.send(
                        struct.pack('<Q', steam_id) + payload
                    )
            else:
                # JSON = control message
                data = json.loads(message)
                if data['type'] == 'lobby_list':
                    # Return all lobbies for this app
                    await ws.send(json.dumps({
                        'type': 'lobby_list',
                        'lobbies': get_lobbies(app_id)
                    }))
    except websockets.ConnectionClosed:
        pass
    finally:
        if app_id and steam_id and app_id in rooms:
            rooms[app_id].pop(steam_id, None)
            # Notify others
            for sid, other_ws in rooms.get(app_id, {}).items():
                try:
                    await other_ws.send(json.dumps({
                        'type': 'player_left',
                        'steam_id': steam_id
                    }))
                except:
                    pass

async def main():
    async with websockets.serve(handle_client, "0.0.0.0", 1337):
        print("Relay server running on port 1337")
        await asyncio.Future()  # run forever

asyncio.run(main())
```

### Phase 2: Client-Side Hook (C, in build_onlinefix.py)

Add to OnlineFix64.dll:

```c
// Connect to relay server after SteamAPI_Init
static SOCKET g_relay_socket = INVALID_SOCKET;
static volatile LONG g_relay_connected = 0;

// Called from a timer callback (safe, no loader lock)
static void CALLBACK relay_connect_timer(PVOID param, BOOLEAN fired) {
    WSADATA wsa;
    WSAStartup(MAKEWORD(2,2), &wsa);
    
    // Read relay server from OnlineFix.ini
    char server[256] = "127.0.0.1";  // default: localhost
    int port = 1337;
    GetPrivateProfileStringA("Relay", "Server", "127.0.0.1",
        server, sizeof(server), g_ini_path);
    port = GetPrivateProfileIntA("Relay", "Port", 1337, g_ini_path);
    
    // TCP connect
    struct addrinfo hints = {0}, *result;
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    char port_str[16];
    sprintf(port_str, "%d", port);
    
    if (getaddrinfo(server, port_str, &hints, &result) == 0) {
        g_relay_socket = socket(result->ai_family, 
                                result->ai_socktype,
                                result->ai_protocol);
        if (connect(g_relay_socket, result->ai_addr, 
                    (int)result->ai_addrlen) == 0) {
            InterlockedExchange(&g_relay_connected, 1);
            dlog("Connected to relay server %s:%d", server, port);
            // Send registration
            // ...
        }
        freeaddrinfo(result);
    }
}
```

### Phase 3: ISteamNetworkingSockets Hooks

Hook the networking interface so games use our relay:

```c
// Key functions to hook in ISteamNetworkingSockets:
// - CreateListenSocketP2P → register as host on relay
// - ConnectP2P → connect via relay
// - SendMessageToConnection → send via relay
// - ReceiveMessagesOnConnection → receive from relay
// - GetConnectionInfo → report "connected" status
// - CloseConnection → disconnect from relay

// Key functions to hook in ISteamNetworkingUtils:
// - InitRelayNetworkAccess → connect to our relay instead of Valve's
// - GetRelayNetworkStatus → report connected if our relay is up
```

### Phase 4: OnlineFix.ini Relay Config

```ini
[Relay]
Server=your-server.com    ; Relay server address
Port=1337                 ; Relay port (default: 1337, same as online-fix.me)
Enabled=1                 ; Enable relay (0 to disable)
```

## Hosting Options

1. **Local (testing)**: Run `relay_server.py` on your machine, use `127.0.0.1`
2. **LAN**: Run on any machine on the LAN, use its IP
3. **Internet**: 
   - VPS (DigitalOcean, Vultr, etc.) — $5/month
   - Free tier (Oracle Cloud free VPS, Fly.io free tier)
   - Home server with port forwarding (port 1337)

## Testing Plan

1. Start relay server locally
2. Patch a game with relay config pointing to localhost
3. Launch two instances (or two machines on LAN)
4. Verify: "Steam Relay Status: Connected" in game
5. Verify: lobby creation works
6. Verify: players can join each other's lobby
7. Test with How to Fish, Bread & Fred, Teardown

## Comparison with online-fix.me

| Feature | online-fix.me | Our Relay |
|---------|--------------|-----------|
| Protocol | Custom TCP (VMProtected) | WebSocket/TCP |
| Port | 1337 | 1337 (compatible) |
| NAT traversal | Yes (custom) | Phase 1: relay only, Phase 2: STUN |
| Encryption | Unknown | TLS (wss://) |
| Matchmaking | Per-game rooms | Per-AppId rooms |
| Auth | Unknown | SteamID-based |
| Self-hostable | No | Yes |
| Open source | No | Yes |

## Priority

**HIGH** — Without a relay server, multiplayer doesn't work on most games. This is the single biggest missing piece. Games that show "Steam Relay Status: Not Connected" or "Error 7000" need this.

## Files To Create

- `relay_server.py` — The relay server (Python asyncio)
- `relay_server_config.json` — Server configuration
- Add relay connection code to `build_onlinefix.py`
- Add relay config to `OnlineFix.ini` template in `gui.py`
- Update `build_steamapi_proxy.py` with relay hooks too
