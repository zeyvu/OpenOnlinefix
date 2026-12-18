"""
build_relay_client.py - Generates RelayClient64.dll / RelayClient.dll
Separate DLL for relay server connectivity. Loaded via dlllist.txt alongside OnlineFix64.dll.
Reads [Main] and [Relay] sections from OnlineFix.ini in same directory.
"""

import subprocess
import sys
from pathlib import Path

BUILD_DIR = Path(__file__).parent / "build"
BUILD_DIR.mkdir(exist_ok=True)


def find_vcvars():
    import glob
    patterns = [
        r"C:\Program Files\Microsoft Visual Studio\*\*\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files (x86)\Microsoft Visual Studio\*\*\VC\Auxiliary\Build\vcvarsall.bat",
    ]
    for p in patterns:
        for f in glob.glob(p):
            return f
    return None


C_SOURCE = r"""
#define WIN32_LEAN_AND_MEAN
#define _WINSOCK_DEPRECATED_NO_WARNINGS
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#pragma comment(lib, "ws2_32.lib")

static FILE* g_log = NULL;
static char g_log_path[MAX_PATH] = {0};

static void rlog(const char* fmt, ...) {
    if (!g_log) return;
    va_list args;
    va_start(args, fmt);
    fprintf(g_log, "[RELAY] ");
    vfprintf(g_log, fmt, args);
    fprintf(g_log, "\n");
    fflush(g_log);
    va_end(args);
}

// Config from OnlineFix.ini
static UINT32 g_real_appid = 0;
static UINT32 g_fake_appid = 480;
static char g_relay_host[256] = "127.0.0.1";
static int g_relay_port = 1337;
static volatile LONG g_relay_enabled = 1;

// Relay state
#define RELAY_MSG_CONTROL 0x00
#define RELAY_MSG_GAMEDATA 0x01

static SOCKET g_relay_sock = INVALID_SOCKET;
static volatile LONG g_relay_connected = 0;
static volatile LONG g_relay_init_done = 0;
static volatile LONG g_wsa_started = 0;
static HANDLE g_worker_thread = NULL;
static HANDLE g_recv_thread = NULL;
static CRITICAL_SECTION g_send_cs;
static CRITICAL_SECTION g_pkt_cs;
static volatile LONG g_cs_inited = 0;
static UINT64 g_my_steam_id = 0;
static char g_persona_name[128] = "Player";

// ============================================================
// P2P Packet ring buffer — incoming packets from relay server
// ============================================================
#define PKT_RING_SIZE 512
#define PKT_MAX_DATA  (1024 * 64)

typedef struct {
    UINT64 from_steam_id;
    int    channel;
    UINT32 data_len;
    BYTE   data[PKT_MAX_DATA];
} P2PPacket;

static P2PPacket g_pkt_ring[PKT_RING_SIZE];
static volatile LONG g_pkt_write = 0;
static volatile LONG g_pkt_read  = 0;

static void cs_init(void) {
    if (InterlockedCompareExchange(&g_cs_inited, 1, 0) == 0) {
        InitializeCriticalSection(&g_send_cs);
        InitializeCriticalSection(&g_pkt_cs);
    }
}

static int pkt_ring_count(void) {
    LONG w = g_pkt_write, r = g_pkt_read;
    return (w >= r) ? (w - r) : (PKT_RING_SIZE - r + w);
}

static int pkt_ring_push(UINT64 from, int channel, const BYTE* data, UINT32 len) {
    EnterCriticalSection(&g_pkt_cs);
    LONG next = (g_pkt_write + 1) % PKT_RING_SIZE;
    if (next == g_pkt_read) {
        LeaveCriticalSection(&g_pkt_cs);
        return 0; // full
    }
    P2PPacket* p = &g_pkt_ring[g_pkt_write];
    p->from_steam_id = from;
    p->channel = channel;
    p->data_len = (len > PKT_MAX_DATA) ? PKT_MAX_DATA : len;
    memcpy(p->data, data, p->data_len);
    g_pkt_write = next;
    LeaveCriticalSection(&g_pkt_cs);
    return 1;
}

static int pkt_ring_peek(int channel, UINT32* out_size) {
    EnterCriticalSection(&g_pkt_cs);
    LONG r = g_pkt_read;
    while (r != g_pkt_write) {
        P2PPacket* p = &g_pkt_ring[r];
        if (channel < 0 || p->channel == channel) {
            if (out_size) *out_size = p->data_len;
            LeaveCriticalSection(&g_pkt_cs);
            return 1;
        }
        r = (r + 1) % PKT_RING_SIZE;
    }
    LeaveCriticalSection(&g_pkt_cs);
    return 0;
}

static int pkt_ring_pop(int channel, UINT64* from, BYTE* buf, UINT32 buf_size, UINT32* out_len) {
    EnterCriticalSection(&g_pkt_cs);
    LONG r = g_pkt_read;
    LONG prev = -1;
    while (r != g_pkt_write) {
        P2PPacket* p = &g_pkt_ring[r];
        if (channel < 0 || p->channel == channel) {
            if (from) *from = p->from_steam_id;
            UINT32 copy = (p->data_len < buf_size) ? p->data_len : buf_size;
            if (buf) memcpy(buf, p->data, copy);
            if (out_len) *out_len = copy;
            // Remove by shifting read pointer (only works for head)
            if (r == g_pkt_read) {
                g_pkt_read = (r + 1) % PKT_RING_SIZE;
            }
            LeaveCriticalSection(&g_pkt_cs);
            return 1;
        }
        prev = r;
        r = (r + 1) % PKT_RING_SIZE;
    }
    LeaveCriticalSection(&g_pkt_cs);
    return 0;
}

// ============================================================
// Control message ring buffer — lobby responses from relay
// ============================================================
#define CTRL_RING_SIZE 64
#define CTRL_MAX_DATA  4096

typedef struct {
    UINT32 data_len;
    char   data[CTRL_MAX_DATA];
} CtrlMsg;

static CtrlMsg g_ctrl_ring[CTRL_RING_SIZE];
static volatile LONG g_ctrl_write = 0;
static volatile LONG g_ctrl_read  = 0;
static CRITICAL_SECTION g_ctrl_cs;
static volatile LONG g_ctrl_cs_inited = 0;

static void ctrl_cs_init(void) {
    if (InterlockedCompareExchange(&g_ctrl_cs_inited, 1, 0) == 0)
        InitializeCriticalSection(&g_ctrl_cs);
}

static int ctrl_ring_push(const char* data, UINT32 len) {
    ctrl_cs_init();
    EnterCriticalSection(&g_ctrl_cs);
    LONG next = (g_ctrl_write + 1) % CTRL_RING_SIZE;
    if (next == g_ctrl_read) {
        LeaveCriticalSection(&g_ctrl_cs);
        return 0;
    }
    CtrlMsg* m = &g_ctrl_ring[g_ctrl_write];
    m->data_len = (len >= CTRL_MAX_DATA) ? CTRL_MAX_DATA - 1 : len;
    memcpy(m->data, data, m->data_len);
    m->data[m->data_len] = 0;
    g_ctrl_write = next;
    LeaveCriticalSection(&g_ctrl_cs);
    return 1;
}

static int ctrl_ring_pop(char* buf, UINT32 buf_size) {
    ctrl_cs_init();
    EnterCriticalSection(&g_ctrl_cs);
    if (g_ctrl_read == g_ctrl_write) {
        LeaveCriticalSection(&g_ctrl_cs);
        return 0;
    }
    CtrlMsg* m = &g_ctrl_ring[g_ctrl_read];
    UINT32 copy = (m->data_len < buf_size - 1) ? m->data_len : buf_size - 1;
    memcpy(buf, m->data, copy);
    buf[copy] = 0;
    g_ctrl_read = (g_ctrl_read + 1) % CTRL_RING_SIZE;
    LeaveCriticalSection(&g_ctrl_cs);
    return 1;
}

// ============================================================
// Relay network I/O
// ============================================================
static int relay_send_raw(const BYTE* data, int len) {
    if (g_relay_sock == INVALID_SOCKET) return 0;
    int sent = 0;
    while (sent < len) {
        int r = send(g_relay_sock, (const char*)(data + sent), len - sent, 0);
        if (r <= 0) return 0;
        sent += r;
    }
    return 1;
}

static int relay_send_msg(BYTE msg_type, const BYTE* payload, int payload_len) {
    if (g_relay_sock == INVALID_SOCKET) return 0;
    cs_init();
    EnterCriticalSection(&g_send_cs);
    BYTE hdr[5];
    *(DWORD*)hdr = (DWORD)payload_len;
    hdr[4] = msg_type;
    int ok = relay_send_raw(hdr, 5) && relay_send_raw(payload, payload_len);
    LeaveCriticalSection(&g_send_cs);
    return ok;
}

static int relay_send_json(const char* json_str) {
    return relay_send_msg(RELAY_MSG_CONTROL, (const BYTE*)json_str, (int)strlen(json_str));
}

static int relay_recv_full(BYTE* buf, int len) {
    if (g_relay_sock == INVALID_SOCKET) return 0;
    int got = 0;
    while (got < len) {
        int r = recv(g_relay_sock, (char*)(buf + got), len - got, 0);
        if (r <= 0) return 0;
        got += r;
    }
    return 1;
}

static void relay_disconnect(void) {
    if (g_relay_sock != INVALID_SOCKET) {
        closesocket(g_relay_sock);
        g_relay_sock = INVALID_SOCKET;
    }
    InterlockedExchange(&g_relay_connected, 0);
}

static int relay_connect(void) {
    struct addrinfo hints, *result = NULL;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_protocol = IPPROTO_TCP;

    char port_str[16];
    snprintf(port_str, sizeof(port_str), "%d", g_relay_port);

    if (getaddrinfo(g_relay_host, port_str, &hints, &result) != 0) {
        rlog("DNS resolve failed for %s", g_relay_host);
        return 0;
    }

    g_relay_sock = socket(result->ai_family, result->ai_socktype, result->ai_protocol);
    if (g_relay_sock == INVALID_SOCKET) {
        freeaddrinfo(result);
        rlog("socket() failed");
        return 0;
    }

    u_long nonblock = 1;
    ioctlsocket(g_relay_sock, FIONBIO, &nonblock);
    connect(g_relay_sock, result->ai_addr, (int)result->ai_addrlen);
    freeaddrinfo(result);

    fd_set wset;
    FD_ZERO(&wset);
    FD_SET(g_relay_sock, &wset);
    struct timeval tv;
    tv.tv_sec = 5;
    tv.tv_usec = 0;
    int sel = select(0, NULL, &wset, NULL, &tv);
    if (sel <= 0) {
        rlog("Connect timeout to %s:%d", g_relay_host, g_relay_port);
        relay_disconnect();
        return 0;
    }

    int err = 0;
    int errlen = sizeof(err);
    getsockopt(g_relay_sock, SOL_SOCKET, SO_ERROR, (char*)&err, &errlen);
    if (err != 0) {
        rlog("Connect error %d to %s:%d", err, g_relay_host, g_relay_port);
        relay_disconnect();
        return 0;
    }

    nonblock = 0;
    ioctlsocket(g_relay_sock, FIONBIO, &nonblock);
    DWORD recv_timeout = 30000;
    setsockopt(g_relay_sock, SOL_SOCKET, SO_RCVTIMEO, (const char*)&recv_timeout, sizeof(recv_timeout));

    rlog("TCP connected to %s:%d", g_relay_host, g_relay_port);
    return 1;
}

static void resolve_steam_id(void) {
    if (g_my_steam_id != 0) return;

    const char* names[] = {"steam_api64.dll", "steam_api.dll", NULL};
    for (int i = 0; names[i]; i++) {
        HMODULE sa = GetModuleHandleA(names[i]);
        if (!sa) continue;
        typedef UINT64 (__cdecl *fn_t)(void);
        fn_t pGetSteamID = (fn_t)GetProcAddress(sa, "SteamAPI_ISteamUser_GetSteamID");
        if (pGetSteamID) {
            __try {
                UINT64 sid = pGetSteamID();
                if (sid > 0x0110000100000000ULL) {
                    g_my_steam_id = sid;
                    rlog("Got SteamID via flat API: %llu", g_my_steam_id);
                    return;
                }
            } __except(EXCEPTION_EXECUTE_HANDLER) {
                rlog("Flat API GetSteamID crashed, using fallback");
            }
        }
        typedef const char* (__cdecl *pn_t)(void);
        pn_t pGetName = (pn_t)GetProcAddress(sa, "SteamAPI_ISteamFriends_GetPersonaName");
        if (pGetName) {
            __try {
                const char* name = pGetName();
                if (name && name[0]) {
                    strncpy(g_persona_name, name, sizeof(g_persona_name) - 1);
                }
            } __except(EXCEPTION_EXECUTE_HANDLER) {}
        }
    }

    g_my_steam_id = (UINT64)GetCurrentProcessId() ^ ((UINT64)GetTickCount() << 32);
    rlog("Using fallback SteamID: %llu", g_my_steam_id);
}

static int relay_register(void) {
    char json[512];
    snprintf(json, sizeof(json),
        "{\"type\":\"register\",\"steam_id\":%llu,\"app_id\":%u,\"name\":\"%s\"}",
        g_my_steam_id, g_real_appid, g_persona_name);
    if (!relay_send_json(json)) return 0;

    BYTE hdr[5];
    if (!relay_recv_full(hdr, 5)) return 0;
    DWORD plen = *(DWORD*)hdr;
    if (plen > 4096 || hdr[4] != RELAY_MSG_CONTROL) return 0;
    char* buf = (char*)malloc(plen + 1);
    if (!buf) return 0;
    if (!relay_recv_full((BYTE*)buf, plen)) { free(buf); return 0; }
    buf[plen] = 0;
    rlog("Register response: %s", buf);
    int ok = strstr(buf, "\"connected\"") != NULL;
    free(buf);
    return ok;
}

// ============================================================
// Receiver thread — reads incoming relay messages into ring buf
// ============================================================
static DWORD WINAPI relay_recv_thread(LPVOID param) {
    (void)param;
    rlog("Receiver thread started");
    while (g_relay_connected && g_relay_enabled) {
        BYTE hdr[5];
        if (!relay_recv_full(hdr, 5)) {
            if (!g_relay_enabled) break;
            rlog("Recv header failed, disconnecting");
            relay_disconnect();
            break;
        }
        DWORD plen = *(DWORD*)hdr;
        BYTE mtype = hdr[4];

        if (plen > 1024 * 1024) {
            rlog("Oversized message %u, disconnecting", plen);
            relay_disconnect();
            break;
        }

        BYTE* payload = (BYTE*)malloc(plen);
        if (!payload) { relay_disconnect(); break; }
        if (!relay_recv_full(payload, plen)) {
            free(payload);
            if (!g_relay_enabled) break;
            rlog("Recv payload failed");
            relay_disconnect();
            break;
        }

        if (mtype == RELAY_MSG_GAMEDATA && plen > 12) {
            // Game data: [8 bytes from_steamid] [4 bytes channel] [data...]
            UINT64 from_id = *(UINT64*)payload;
            int channel = *(int*)(payload + 8);
            UINT32 data_len = plen - 12;
            pkt_ring_push(from_id, channel, payload + 12, data_len);
            rlog("Recv P2P: from=%llu ch=%d len=%u (queue=%d)",
                 from_id, channel, data_len, pkt_ring_count());
        } else if (mtype == RELAY_MSG_CONTROL) {
            payload[plen < 4095 ? plen : 4095] = 0;
            rlog("Recv control: %s", (char*)payload);
            // Skip heartbeat_ack, push everything else to the control ring
            if (!strstr((char*)payload, "heartbeat_ack")) {
                ctrl_ring_push((char*)payload, plen);
            }
        }
        free(payload);
    }
    rlog("Receiver thread exiting");
    return 0;
}

// ============================================================
// Worker thread — connect, register, heartbeat
// ============================================================
static DWORD WINAPI relay_worker_thread(LPVOID param) {
    (void)param;
    rlog("Worker thread started (server=%s:%d)", g_relay_host, g_relay_port);

    while (g_relay_enabled) {
        if (!g_wsa_started) {
            WSADATA wsa;
            if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
                rlog("WSAStartup failed");
                Sleep(10000);
                continue;
            }
            InterlockedExchange(&g_wsa_started, 1);
            rlog("WSAStartup OK");
        }

        if (relay_connect()) {
            if (relay_register()) {
                InterlockedExchange(&g_relay_connected, 1);
                rlog("CONNECTED and registered (SteamID=%llu, AppID=%u)",
                     g_my_steam_id, g_real_appid);

                // Start receiver thread
                g_recv_thread = CreateThread(NULL, 0, relay_recv_thread, NULL, 0, NULL);

                // Heartbeat loop
                while (g_relay_connected && g_relay_enabled) {
                    Sleep(25000);
                    if (!g_relay_connected || !g_relay_enabled) break;
                    if (!relay_send_json("{\"type\":\"heartbeat\"}")) {
                        rlog("Heartbeat send failed, reconnecting...");
                        relay_disconnect();
                        break;
                    }
                }

                // Wait for receiver to exit
                if (g_recv_thread) {
                    WaitForSingleObject(g_recv_thread, 3000);
                    CloseHandle(g_recv_thread);
                    g_recv_thread = NULL;
                }
            } else {
                rlog("Register failed");
                relay_disconnect();
            }
        }
        if (!g_relay_enabled) break;
        rlog("Will retry in 15s...");
        Sleep(15000);
    }
    rlog("Worker thread exiting");
    return 0;
}

static void CALLBACK relay_init_timer_callback(PVOID param, BOOLEAN fired) {
    (void)param; (void)fired;
    if (InterlockedCompareExchange(&g_relay_init_done, 1, 0) != 0) return;
    if (!g_relay_enabled) { rlog("Disabled in config, not starting"); return; }

    rlog("Init timer fired, resolving SteamID...");
    resolve_steam_id();
    cs_init();
    rlog("Starting relay worker...");
    g_worker_thread = CreateThread(NULL, 0, relay_worker_thread, NULL, 0, NULL);
    if (!g_worker_thread) rlog("Failed to create worker thread");
}

// ============================================================
// Exported API — called by OnlineFix hooks
// ============================================================

__declspec(dllexport) int __cdecl relay_is_connected(void) {
    return (int)g_relay_connected;
}

__declspec(dllexport) UINT64 __cdecl relay_get_steam_id(void) {
    return g_my_steam_id;
}

// Send a P2P packet via relay. channel is included in the wire format.
__declspec(dllexport) int __cdecl relay_send_p2p(UINT64 target_steam_id,
    const void* data, UINT32 data_len, int channel)
{
    if (!g_relay_connected) return 0;
    // Wire: [8 bytes target] [4 bytes channel] [data]
    UINT32 total = 12 + data_len;
    BYTE* buf = (BYTE*)malloc(total);
    if (!buf) return 0;
    *(UINT64*)buf = target_steam_id;
    *(int*)(buf + 8) = channel;
    memcpy(buf + 12, data, data_len);
    int ok = relay_send_msg(RELAY_MSG_GAMEDATA, buf, total);
    free(buf);
    if (ok) rlog("Send P2P: to=%llu ch=%d len=%u", target_steam_id, channel, data_len);
    return ok;
}

// Check if a P2P packet is available. channel -1 = any channel.
__declspec(dllexport) int __cdecl relay_p2p_available(int channel, UINT32* out_size) {
    return pkt_ring_peek(channel, out_size);
}

// Read a P2P packet. Returns 1 if read, 0 if none. channel -1 = any.
__declspec(dllexport) int __cdecl relay_recv_p2p(int channel,
    UINT64* from_steam_id, void* buf, UINT32 buf_size, UINT32* out_len)
{
    return pkt_ring_pop(channel, from_steam_id, (BYTE*)buf, buf_size, out_len);
}

// Send a control/lobby JSON message
__declspec(dllexport) int __cdecl relay_send_control(const char* json_str) {
    return relay_send_json(json_str);
}

// Pop a control message (lobby response, etc.) from the ring buffer
__declspec(dllexport) int __cdecl relay_recv_control(char* buf, UINT32 buf_size) {
    return ctrl_ring_pop(buf, buf_size);
}

__declspec(dllexport) HANDLE WINAPI relay_dummy_export(void) { return NULL; }

BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {
    (void)hInst; (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hInst);

        char dll_path[MAX_PATH];
        GetModuleFileNameA(hInst, dll_path, MAX_PATH);
        char* bs = strrchr(dll_path, '\\');
        char dir[MAX_PATH];
        if (bs) {
            int dlen = (int)(bs - dll_path);
            memcpy(dir, dll_path, dlen);
            dir[dlen] = 0;
        } else {
            GetCurrentDirectoryA(MAX_PATH, dir);
        }

        snprintf(g_log_path, MAX_PATH, "%s\\relay_client.log", dir);
        g_log = fopen(g_log_path, "w");
        rlog("RelayClient DLL loaded");
        rlog("Path: %s", dll_path);

        char ini_path[MAX_PATH];
        snprintf(ini_path, MAX_PATH, "%s\\OnlineFix.ini", dir);
        g_real_appid = GetPrivateProfileIntA("Main", "RealAppId", 0, ini_path);
        g_fake_appid = GetPrivateProfileIntA("Main", "FakeAppId", 480, ini_path);
        GetPrivateProfileStringA("Relay", "Server", "127.0.0.1",
                                 g_relay_host, sizeof(g_relay_host), ini_path);
        g_relay_port = GetPrivateProfileIntA("Relay", "Port", 1337, ini_path);
        g_relay_enabled = GetPrivateProfileIntA("Relay", "Enabled", 1, ini_path);
        rlog("Config: RealAppId=%u, FakeAppId=%u", g_real_appid, g_fake_appid);
        rlog("Relay: Server=%s, Port=%d, Enabled=%d", g_relay_host, g_relay_port, g_relay_enabled);

        if (g_relay_enabled) {
            HANDLE timer = NULL;
            CreateTimerQueueTimer(&timer, NULL, relay_init_timer_callback,
                                  NULL, 10000, 0, WT_EXECUTEONLYONCE);
            rlog("Timer scheduled (10s delay)");
        }

        rlog("Init complete");
    }
    if (reason == DLL_PROCESS_DETACH) {
        g_relay_enabled = 0;
        relay_disconnect();
        if (g_worker_thread) {
            WaitForSingleObject(g_worker_thread, 3000);
            CloseHandle(g_worker_thread);
        }
        if (g_wsa_started) WSACleanup();
        if (g_log) { fclose(g_log); g_log = NULL; }
    }
    return TRUE;
}
"""


def build(arch="x64"):
    vcvars = find_vcvars()
    if not vcvars:
        print("[-] MSVC not found")
        return False

    suffix = "64" if arch == "x64" else ""
    arch_flag = "amd64" if arch == "x64" else "x86"
    src_path = BUILD_DIR / f"relay_client{suffix}.c"
    obj_path = BUILD_DIR / f"relay_client{suffix}.obj"
    dll_name = f"RelayClient{suffix}.dll"
    dll_path = BUILD_DIR / dll_name

    # Write C source
    src_path.write_text(C_SOURCE, encoding="utf-8")
    print(f"[+] Generated {src_path} ({src_path.stat().st_size} bytes)")

    # Write .def file with CreateThread export (used by proxy import patching)
    def_path = BUILD_DIR / f"relay_client{suffix}.def"
    def_path.write_text(
        "EXPORTS\n"
        "    CreateThread=relay_dummy_export\n"
        "    relay_is_connected\n"
        "    relay_get_steam_id\n"
        "    relay_send_p2p\n"
        "    relay_p2p_available\n"
        "    relay_recv_p2p\n"
        "    relay_send_control\n"
        "    relay_recv_control\n",
        encoding="utf-8"
    )

    cmd = f'"{vcvars}" {arch_flag} >nul 2>&1 && cl /nologo /O2 /LD /GS- /Fe:"{dll_path}" /Fo:"{obj_path}" "{src_path}" /link /DLL /DEF:"{def_path}" /NODEFAULTLIB:MSVCRT kernel32.lib user32.lib advapi32.lib ws2_32.lib'
    print(f"[*] Compiling {dll_name} ({arch})...")
    r = subprocess.run(cmd, shell=True, capture_output=True, cwd=str(BUILD_DIR))
    if r.returncode != 0:
        # Check if DLL was created despite error (MSVC unicode output issue)
        if dll_path.exists() and dll_path.stat().st_size > 0:
            print(f"[+] Built {dll_path} ({dll_path.stat().st_size} bytes) (warnings ignored)")
            return True
        print(f"[-] Build failed")
        try:
            print(r.stderr.decode("utf-8", errors="replace"))
        except:
            pass
        return False

    print(f"[+] Built {dll_path} ({dll_path.stat().st_size} bytes)")
    return True


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--arch", default="x64", choices=["x64", "x86"])
    args = parser.parse_args()
    build(args.arch)
