"""
relay_server.py - OpenOnlineFix Steam Relay Server

Replaces online-fix.me:1337 for multiplayer relay between patched games.
Players running the same game (same RealAppId) are grouped into rooms.
The server relays game packets between players who can't connect directly.

Usage:
    python relay_server.py                    # Run on default port 1337
    python relay_server.py --port 1337        # Custom port
    python relay_server.py --host 0.0.0.0     # Bind to all interfaces

Protocol:
    - TCP socket on port 1337
    - First 4 bytes of each message: uint32 message length (little-endian)
    - Messages are JSON (control) or binary (game data)
    - Control messages have a 1-byte type prefix: 0x00
    - Game data messages have a 1-byte type prefix: 0x01

Control Message Types (JSON after type byte):
    - register: {type: "register", steam_id: uint64, app_id: uint32, name: str}
    - lobby_create: {type: "lobby_create", max_players: int, lobby_name: str}
    - lobby_list: {type: "lobby_list"}
    - lobby_join: {type: "lobby_join", lobby_id: str}
    - lobby_leave: {type: "lobby_leave"}
    - heartbeat: {type: "heartbeat"}
    - relay_status: {type: "relay_status"}

Game Data Messages (binary after type byte):
    - 8 bytes: target steam_id (uint64, little-endian), 0 = broadcast to room
    - remaining: raw game packet data
"""

import asyncio
import struct
import json
import time
import argparse
import logging
import uuid
from dataclasses import dataclass, field
from typing import Optional

logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s: %(message)s',
    datefmt='%H:%M:%S'
)
log = logging.getLogger('relay')

MSG_CONTROL = 0x00
MSG_GAMEDATA = 0x01

@dataclass
class Player:
    steam_id: int
    app_id: int
    name: str
    writer: asyncio.StreamWriter
    reader: asyncio.StreamReader
    lobby_id: Optional[str] = None
    last_heartbeat: float = field(default_factory=time.time)
    addr: str = ""

@dataclass
class Lobby:
    lobby_id: str
    app_id: int
    host_steam_id: int
    name: str
    max_players: int
    players: dict = field(default_factory=dict)  # steam_id -> Player
    created_at: float = field(default_factory=time.time)


class RelayServer:
    def __init__(self, host='0.0.0.0', port=1337):
        self.host = host
        self.port = port
        self.players: dict[int, Player] = {}  # steam_id -> Player
        self.lobbies: dict[str, Lobby] = {}   # lobby_id -> Lobby
        self.rooms: dict[int, set] = {}        # app_id -> set of steam_ids

    async def start(self):
        server = await asyncio.start_server(
            self.handle_client, self.host, self.port
        )
        log.info(f"Relay server running on {self.host}:{self.port}")
        log.info("Waiting for players...")

        # Start cleanup task
        asyncio.create_task(self.cleanup_loop())

        async with server:
            await server.serve_forever()

    async def cleanup_loop(self):
        while True:
            await asyncio.sleep(30)
            now = time.time()
            stale = [
                sid for sid, p in self.players.items()
                if now - p.last_heartbeat > 60
            ]
            for sid in stale:
                log.warning(f"Player {sid} timed out")
                await self.remove_player(sid)

    async def handle_client(self, reader: asyncio.StreamReader,
                            writer: asyncio.StreamWriter):
        addr = writer.get_extra_info('peername')
        log.info(f"Connection from {addr}")

        player = None
        try:
            while True:
                # Read message: 4-byte length + 1-byte type + payload
                header = await reader.readexactly(5)
                msg_len = struct.unpack('<I', header[:4])[0]
                msg_type = header[4]

                if msg_len > 1024 * 1024:  # 1MB max
                    log.warning(f"Message too large from {addr}: {msg_len}")
                    break

                payload = await reader.readexactly(msg_len)

                if msg_type == MSG_CONTROL:
                    data = json.loads(payload.decode('utf-8'))
                    player = await self.handle_control(data, reader, writer,
                                                       player, addr)
                elif msg_type == MSG_GAMEDATA:
                    if player:
                        await self.handle_gamedata(payload, player)
                    else:
                        log.warning(f"Game data from unregistered client {addr}")

        except asyncio.IncompleteReadError:
            pass
        except ConnectionResetError:
            pass
        except Exception as e:
            log.error(f"Error from {addr}: {e}")
        finally:
            if player:
                log.info(f"Player {player.name} ({player.steam_id}) disconnected")
                await self.remove_player(player.steam_id)
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def handle_control(self, data, reader, writer, player, addr):
        msg_type = data.get('type', '')

        if msg_type == 'register':
            steam_id = data['steam_id']
            app_id = data['app_id']
            name = data.get('name', f'Player_{steam_id}')

            # Remove existing connection for this steam_id
            if steam_id in self.players:
                await self.remove_player(steam_id)

            player = Player(
                steam_id=steam_id,
                app_id=app_id,
                name=name,
                writer=writer,
                reader=reader,
                addr=f"{addr[0]}:{addr[1]}"
            )
            self.players[steam_id] = player

            # Add to room
            if app_id not in self.rooms:
                self.rooms[app_id] = set()
            self.rooms[app_id].add(steam_id)

            log.info(f"Player registered: {name} (SteamID: {steam_id}, "
                     f"AppID: {app_id})")

            # Send confirmation
            await self.send_control(writer, {
                'type': 'registered',
                'status': 'connected',
                'steam_id': steam_id,
                'players_online': len(self.rooms.get(app_id, set()))
            })

            # Notify room
            await self.broadcast_room(app_id, {
                'type': 'player_joined',
                'steam_id': steam_id,
                'name': name
            }, exclude=steam_id)

            return player

        elif msg_type == 'heartbeat':
            if player:
                player.last_heartbeat = time.time()
                await self.send_control(writer, {
                    'type': 'heartbeat_ack',
                    'time': int(time.time())
                })

        elif msg_type == 'relay_status':
            if player:
                room_players = len(self.rooms.get(player.app_id, set()))
                await self.send_control(writer, {
                    'type': 'relay_status',
                    'status': 'connected',
                    'players_in_room': room_players,
                    'total_players': len(self.players),
                    'total_lobbies': len(self.lobbies)
                })

        elif msg_type == 'set_steam_id':
            if player:
                new_id = int(data.get('steam_id', 0))
                if new_id:
                    old_id = player.steam_id
                    if old_id != new_id:
                        # Update player registry with real SteamID
                        if old_id in self.players:
                            del self.players[old_id]
                        player.steam_id = new_id
                        self.players[new_id] = player
                        # Update room membership
                        if player.app_id in self.rooms:
                            self.rooms[player.app_id].discard(old_id)
                            self.rooms[player.app_id].add(new_id)
                        # Update lobby host_steam_id and players dict
                        if player.lobby_id and player.lobby_id in self.lobbies:
                            lobby = self.lobbies[player.lobby_id]
                            if old_id in lobby.players:
                                del lobby.players[old_id]
                                lobby.players[new_id] = player
                            if lobby.host_steam_id == old_id:
                                lobby.host_steam_id = new_id
                        log.info(f"Player {player.name} SteamID updated: "
                                 f"{old_id} -> {new_id}")

        elif msg_type == 'lobby_create':
            if player:
                lobby_id = str(uuid.uuid4())[:8]
                lobby = Lobby(
                    lobby_id=lobby_id,
                    app_id=player.app_id,
                    host_steam_id=player.steam_id,
                    name=data.get('lobby_name', f"{player.name}'s game"),
                    max_players=data.get('max_players', 8)
                )
                lobby.players[player.steam_id] = player
                player.lobby_id = lobby_id
                self.lobbies[lobby_id] = lobby

                log.info(f"Lobby created: {lobby.name} ({lobby_id}) "
                         f"by {player.name}")

                await self.send_control(writer, {
                    'type': 'lobby_created',
                    'lobby_id': lobby_id,
                    'lobby_name': lobby.name
                })

        elif msg_type == 'lobby_list':
            if player:
                lobbies = []
                for lid, lobby in self.lobbies.items():
                    if lobby.app_id == player.app_id:
                        entry = {
                            'lobby_id': lid,
                            'name': lobby.name,
                            'host': lobby.host_steam_id,
                            'players': len(lobby.players),
                            'max_players': lobby.max_players
                        }
                        # Flatten metadata into top-level for simpler C parsing
                        if hasattr(lobby, 'metadata'):
                            for mk, mv in lobby.metadata.items():
                                if mk not in entry:
                                    entry[mk] = mv
                        lobbies.append(entry)
                await self.send_control(writer, {
                    'type': 'lobby_list',
                    'lobbies': lobbies
                })

        elif msg_type == 'lobby_join':
            if player:
                lobby_id = data.get('lobby_id')
                lobby = self.lobbies.get(lobby_id)
                if lobby and len(lobby.players) < lobby.max_players:
                    lobby.players[player.steam_id] = player
                    player.lobby_id = lobby_id

                    log.info(f"{player.name} joined lobby {lobby.name}")

                    # Notify lobby members
                    for sid, p in lobby.players.items():
                        if sid != player.steam_id:
                            await self.send_control(p.writer, {
                                'type': 'lobby_player_joined',
                                'steam_id': player.steam_id,
                                'name': player.name,
                                'lobby_id': lobby_id
                            })

                    await self.send_control(writer, {
                        'type': 'lobby_joined',
                        'lobby_id': lobby_id,
                        'players': [
                            {'steam_id': s, 'name': p.name}
                            for s, p in lobby.players.items()
                        ]
                    })
                else:
                    await self.send_control(writer, {
                        'type': 'lobby_join_failed',
                        'reason': 'full' if lobby else 'not_found'
                    })

        elif msg_type == 'lobby_data':
            lobby_id = data.get('lobby_id', '')
            key = data.get('key', '')
            value = data.get('value', '')
            if lobby_id in self.lobbies and key:
                if not hasattr(self.lobbies[lobby_id], 'metadata'):
                    self.lobbies[lobby_id].metadata = {}
                self.lobbies[lobby_id].metadata[key] = value
                if key == 'name':
                    self.lobbies[lobby_id].name = value

        elif msg_type == 'lobby_leave':
            if player and player.lobby_id:
                await self.remove_from_lobby(player)

        return player

    async def handle_gamedata(self, payload, sender: Player):
        if len(payload) < 8:
            return

        target_id = struct.unpack('<Q', payload[:8])[0]
        game_data = payload[8:]

        # Prepend sender's steam_id
        relay_packet = struct.pack('<Q', sender.steam_id) + game_data

        if target_id == 0:
            # Broadcast to lobby or room
            if sender.lobby_id and sender.lobby_id in self.lobbies:
                lobby = self.lobbies[sender.lobby_id]
                for sid, p in lobby.players.items():
                    if sid != sender.steam_id:
                        await self.send_gamedata(p.writer, relay_packet)
            else:
                # Broadcast to room (same app_id)
                for sid in self.rooms.get(sender.app_id, set()):
                    if sid != sender.steam_id and sid in self.players:
                        p = self.players[sid]
                        await self.send_gamedata(p.writer, relay_packet)
        else:
            # Direct send to target
            target = self.players.get(target_id)
            if target:
                await self.send_gamedata(target.writer, relay_packet)

    async def send_control(self, writer: asyncio.StreamWriter, data: dict):
        payload = json.dumps(data).encode('utf-8')
        header = struct.pack('<I', len(payload)) + bytes([MSG_CONTROL])
        try:
            writer.write(header + payload)
            await writer.drain()
        except Exception:
            pass

    async def send_gamedata(self, writer: asyncio.StreamWriter, data: bytes):
        header = struct.pack('<I', len(data)) + bytes([MSG_GAMEDATA])
        try:
            writer.write(header + data)
            await writer.drain()
        except Exception:
            pass

    async def broadcast_room(self, app_id: int, data: dict,
                             exclude: int = None):
        for sid in list(self.rooms.get(app_id, set())):
            if sid != exclude and sid in self.players:
                await self.send_control(self.players[sid].writer, data)

    async def remove_from_lobby(self, player: Player):
        if not player.lobby_id:
            return
        lobby = self.lobbies.get(player.lobby_id)
        if lobby:
            lobby.players.pop(player.steam_id, None)
            # Notify remaining
            for sid, p in lobby.players.items():
                await self.send_control(p.writer, {
                    'type': 'lobby_player_left',
                    'steam_id': player.steam_id,
                    'name': player.name
                })
            # Remove empty lobby
            if not lobby.players:
                del self.lobbies[player.lobby_id]
                log.info(f"Lobby {lobby.name} removed (empty)")
            # Transfer host
            elif lobby.host_steam_id == player.steam_id:
                new_host = next(iter(lobby.players))
                lobby.host_steam_id = new_host
                log.info(f"Lobby {lobby.name} host transferred to "
                         f"{lobby.players[new_host].name}")
        player.lobby_id = None

    async def remove_player(self, steam_id: int):
        player = self.players.pop(steam_id, None)
        if not player:
            return

        # Remove from lobby
        await self.remove_from_lobby(player)

        # Remove from room
        if player.app_id in self.rooms:
            self.rooms[player.app_id].discard(steam_id)
            if not self.rooms[player.app_id]:
                del self.rooms[player.app_id]

        # Notify room
        await self.broadcast_room(player.app_id, {
            'type': 'player_left',
            'steam_id': steam_id,
            'name': player.name
        })

        try:
            player.writer.close()
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser(
        description='OpenOnlineFix Relay Server'
    )
    parser.add_argument('--host', default='0.0.0.0',
                        help='Bind address (default: 0.0.0.0)')
    parser.add_argument('--port', type=int, default=1337,
                        help='Port (default: 1337)')
    parser.add_argument('--debug', action='store_true',
                        help='Enable debug logging')
    args = parser.parse_args()

    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)

    server = RelayServer(host=args.host, port=args.port)

    print(f"""
==============================================
   OpenOnlineFix Relay Server v1.0
   Port: {args.port}  Host: {args.host}
   Waiting for players to connect...
==============================================
""")

    try:
        asyncio.run(server.start())
    except KeyboardInterrupt:
        print("\nServer stopped.")


if __name__ == '__main__':
    main()
