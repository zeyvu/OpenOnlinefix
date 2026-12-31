"""
P2P Relay Server for OpenOnlineFix.
Simple TCP+UDP relay for game discovery — clients register and receive player lists.

Protocol (TCP, newline-delimited JSON):
  -> {"cmd":"register","game":"GameName","player":"PlayerName"}
  <- {"cmd":"players","game":"GameName","players":[{"name":"...","ip":"...","port":...},...]}
  -> {"cmd":"heartbeat"}
  <- {"cmd":"ok"}

UDP: same JSON messages, one per datagram.

Usage:
  python relay_server.py [--port 1337] [--host 0.0.0.0]
"""
import argparse
import json
import logging
import select
import socket
import threading
import time

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("relay")

HEARTBEAT_TIMEOUT = 30


class RelayServer:
    def __init__(self, host="0.0.0.0", port=1337):
        self.host = host
        self.port = port
        self.running = False
        self._clients = {}   # (ip, port) -> {"game": str, "player": str, "last_seen": float, "tcp_sock": socket|None}
        self._lock = threading.Lock()
        self._tcp_sock = None
        self._udp_sock = None
        self._threads = []

    @property
    def client_count(self):
        with self._lock:
            return len(self._clients)

    def start(self):
        if self.running:
            return
        self.running = True

        self._tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._tcp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._tcp_sock.bind((self.host, self.port))
        self._tcp_sock.listen(32)
        self._tcp_sock.settimeout(1.0)

        self._udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._udp_sock.bind((self.host, self.port))
        self._udp_sock.settimeout(1.0)

        t1 = threading.Thread(target=self._tcp_accept_loop, daemon=True)
        t2 = threading.Thread(target=self._udp_loop, daemon=True)
        t3 = threading.Thread(target=self._cleanup_loop, daemon=True)
        self._threads = [t1, t2, t3]
        for t in self._threads:
            t.start()

        log.info(f"Relay server listening on {self.host}:{self.port} (TCP+UDP)")

    def stop(self):
        self.running = False
        if self._tcp_sock:
            try:
                self._tcp_sock.close()
            except Exception:
                pass
        if self._udp_sock:
            try:
                self._udp_sock.close()
            except Exception:
                pass
        with self._lock:
            for key, info in self._clients.items():
                sock = info.get("tcp_sock")
                if sock:
                    try:
                        sock.close()
                    except Exception:
                        pass
            self._clients.clear()
        log.info("Relay server stopped")

    def _tcp_accept_loop(self):
        while self.running:
            try:
                conn, addr = self._tcp_sock.accept()
                conn.settimeout(5.0)
                threading.Thread(target=self._handle_tcp_client, args=(conn, addr), daemon=True).start()
            except socket.timeout:
                continue
            except OSError:
                break

    def _handle_tcp_client(self, conn, addr):
        log.info(f"TCP client connected: {addr[0]}:{addr[1]}")
        buf = b""
        try:
            while self.running:
                try:
                    data = conn.recv(4096)
                except socket.timeout:
                    continue
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    self._process_message(line.strip(), addr, conn)
        except (ConnectionResetError, BrokenPipeError, OSError):
            pass
        finally:
            with self._lock:
                if addr in self._clients:
                    del self._clients[addr]
            try:
                conn.close()
            except Exception:
                pass
            log.info(f"TCP client disconnected: {addr[0]}:{addr[1]}")

    def _udp_loop(self):
        while self.running:
            try:
                data, addr = self._udp_sock.recvfrom(4096)
                if data:
                    self._process_message(data.strip(), addr, None)
            except socket.timeout:
                continue
            except OSError:
                break

    def _process_message(self, raw, addr, tcp_sock):
        try:
            msg = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return

        cmd = msg.get("cmd", "")
        if cmd == "register":
            game = msg.get("game", "Unknown")
            player = msg.get("player", "Player")
            with self._lock:
                self._clients[addr] = {
                    "game": game,
                    "player": player,
                    "last_seen": time.time(),
                    "tcp_sock": tcp_sock,
                }
            log.info(f"Registered: {player} playing '{game}' from {addr[0]}:{addr[1]}")
            self._send_player_list(game, addr, tcp_sock)

        elif cmd == "heartbeat":
            with self._lock:
                if addr in self._clients:
                    self._clients[addr]["last_seen"] = time.time()
            resp = json.dumps({"cmd": "ok"}) + "\n"
            self._send(resp.encode(), addr, tcp_sock)

        elif cmd == "list":
            game = msg.get("game", "")
            self._send_player_list(game, addr, tcp_sock)

    def _send_player_list(self, game, addr, tcp_sock):
        with self._lock:
            players = []
            for (ip, port), info in self._clients.items():
                if info["game"] == game:
                    players.append({"name": info["player"], "ip": ip, "port": port})
        resp = json.dumps({"cmd": "players", "game": game, "players": players}) + "\n"
        self._send(resp.encode(), addr, tcp_sock)

    def _send(self, data, addr, tcp_sock):
        try:
            if tcp_sock:
                tcp_sock.sendall(data)
            elif self._udp_sock:
                self._udp_sock.sendto(data, addr)
        except Exception:
            pass

    def _cleanup_loop(self):
        while self.running:
            time.sleep(10)
            now = time.time()
            with self._lock:
                expired = [k for k, v in self._clients.items()
                           if now - v["last_seen"] > HEARTBEAT_TIMEOUT and v["tcp_sock"] is None]
                for k in expired:
                    log.info(f"Expired UDP client: {k[0]}:{k[1]}")
                    del self._clients[k]


def main():
    parser = argparse.ArgumentParser(description="OpenOnlineFix P2P Relay Server")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=1337, help="Port (default: 1337)")
    args = parser.parse_args()

    server = RelayServer(args.host, args.port)
    server.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
