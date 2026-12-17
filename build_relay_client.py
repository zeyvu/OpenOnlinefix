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
static HANDLE g_relay_thread = NULL;
static CRITICAL_SECTION g_relay_cs;
static volatile LONG g_relay_cs_inited = 0;
static UINT64 g_my_steam_id = 0;
static char g_persona_name[128] = "Player";

static void relay_cs_init(void) {
    if (InterlockedCompareExchange(&g_relay_cs_inited, 1, 0) == 0)
        InitializeCriticalSection(&g_relay_cs);
}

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
    relay_cs_init();
    EnterCriticalSection(&g_relay_cs);
    BYTE hdr[5];
    *(DWORD*)hdr = (DWORD)payload_len;
    hdr[4] = msg_type;
    int ok = relay_send_raw(hdr, 5) && relay_send_raw(payload, payload_len);
    LeaveCriticalSection(&g_relay_cs);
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

    // Non-blocking connect with 5s timeout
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

    // Back to blocking with recv timeout
    nonblock = 0;
    ioctlsocket(g_relay_sock, FIONBIO, &nonblock);
    DWORD recv_timeout = 10000;
    setsockopt(g_relay_sock, SOL_SOCKET, SO_RCVTIMEO, (const char*)&recv_timeout, sizeof(recv_timeout));

    rlog("TCP connected to %s:%d", g_relay_host, g_relay_port);
    return 1;
}

static void resolve_steam_id(void) {
    if (g_my_steam_id != 0) return;

    // Try flat API from steam_api64.dll / steam_api.dll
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
        // Try to get persona name too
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

    // Fallback: pseudo-unique ID
    g_my_steam_id = (UINT64)GetCurrentProcessId() ^ ((UINT64)GetTickCount() << 32);
    rlog("Using fallback SteamID: %llu", g_my_steam_id);
}

static int relay_register(void) {
    char json[512];
    snprintf(json, sizeof(json),
        "{\"type\":\"register\",\"steam_id\":%llu,\"app_id\":%u,\"name\":\"%s\"}",
        g_my_steam_id, g_real_appid, g_persona_name);
    if (!relay_send_json(json)) return 0;

    // Read response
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

                // Heartbeat loop
                while (g_relay_connected && g_relay_enabled) {
                    Sleep(25000);
                    if (!g_relay_connected || !g_relay_enabled) break;
                    if (!relay_send_json("{\"type\":\"heartbeat\"}")) {
                        rlog("Heartbeat send failed, reconnecting...");
                        relay_disconnect();
                        break;
                    }
                    BYTE hdr[5];
                    if (relay_recv_full(hdr, 5)) {
                        DWORD plen = *(DWORD*)hdr;
                        if (plen <= 4096) {
                            char* buf = (char*)malloc(plen + 1);
                            if (buf) {
                                relay_recv_full((BYTE*)buf, plen);
                                free(buf);
                            }
                        }
                    } else {
                        rlog("Heartbeat ack timeout, reconnecting...");
                        relay_disconnect();
                        break;
                    }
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
    relay_cs_init();
    rlog("Starting relay worker...");
    g_relay_thread = CreateThread(NULL, 0, relay_worker_thread, NULL, 0, NULL);
    if (!g_relay_thread) rlog("Failed to create worker thread");
}

__declspec(dllexport) HANDLE WINAPI relay_dummy_export(void) { return NULL; }

BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {
    (void)hInst; (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hInst);

        // Find our path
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

        // Open log
        snprintf(g_log_path, MAX_PATH, "%s\\relay_client.log", dir);
        g_log = fopen(g_log_path, "w");
        rlog("RelayClient DLL loaded");
        rlog("Path: %s", dll_path);

        // Read config from OnlineFix.ini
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

        // Schedule relay init after 10s delay (let game + Steam init first)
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
    def_path.write_text("EXPORTS\n    CreateThread=relay_dummy_export\n", encoding="utf-8")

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
