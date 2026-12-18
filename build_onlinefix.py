"""
build_onlinefix.py - Genera OnlineFix64.dll / OnlineFix.dll

Estrategia:
  1. Redirige registry SteamClientDll -> nuestra DLL
  2. Cuando Steamstub carga steamclient, carga nuestra DLL
  3. Nuestra DLL exporta las funciones de steamclient(64).dll
  4. Cada export es un JMP directo a la función real (cero overhead)
  5. Hookea steam_api(64).dll para AppId spoofing + security

Supports --arch x86|x64 (default: x64)
"""
import subprocess, pathlib, textwrap, sys

BUILD_DIR = pathlib.Path(__file__).parent / "build"
BUILD_DIR.mkdir(exist_ok=True)

# All 41 steamclient64.dll exports
STEAMCLIENT_EXPORTS = [
    "Breakpad_SteamMiniDumpInit",
    "Breakpad_SteamSendMiniDump",
    "Breakpad_SteamSetAppID",
    "Breakpad_SteamSetSteamID",
    "Breakpad_SteamWriteMiniDumpSetComment",
    "Breakpad_SteamWriteMiniDumpUsingExceptionInfoWithBuildId",
    "CreateInterface",
    "Steam_BConnected",
    "Steam_BGetCallback",
    "Steam_BLoggedOn",
    "Steam_BReleaseSteamPipe",
    "Steam_ConnectToGlobalUser",
    "Steam_CreateGlobalUser",
    "Steam_CreateLocalUser",
    "Steam_CreateSteamPipe",
    "Steam_FreeLastCallback",
    "Steam_GSBLoggedOn",
    "Steam_GSBSecure",
    "Steam_GSGetSteam2GetEncryptionKeyToSendToNewClient",
    "Steam_GSGetSteamID",
    "Steam_GSLogOff",
    "Steam_GSLogOn",
    "Steam_GSRemoveUserConnect",
    "Steam_GSSendSteam2UserConnect",
    "Steam_GSSendSteam3UserConnect",
    "Steam_GSSendUserDisconnect",
    "Steam_GSSendUserStatusResponse",
    "Steam_GSSetServerType",
    "Steam_GSSetSpawnCount",
    "Steam_GSUpdateStatus",
    "Steam_GetAPICallResult",
    "Steam_GetGSHandle",
    "Steam_InitiateGameConnection",
    "Steam_IsKnownInterface",
    "Steam_LogOff",
    "Steam_LogOn",
    "Steam_NotifyMissingInterface",
    "Steam_ReleaseThreadLocalMemory",
    "Steam_ReleaseUser",
    "Steam_SetLocalIPBinding",
    "Steam_TerminateGameConnection",
]


def generate_c_source():
    n = len(STEAMCLIENT_EXPORTS)

    # Generate function pointer declarations and exported forwarders
    fwd_ptrs = "\n".join(f"static void* g_sc_{name} = NULL;" for name in STEAMCLIENT_EXPORTS)

    # Generate resolver code
    resolve_lines = "\n".join(
        f'    g_sc_{name} = GetProcAddress(g_real_sc, "{name}");'
        for name in STEAMCLIENT_EXPORTS
    )

    # Generate exported functions (skip CreateInterface - handled specially)
    exports = []
    for name in STEAMCLIENT_EXPORTS:
        if name == "CreateInterface":
            continue
        exports.append(f"""\
void* __cdecl fwd_{name}(
    void* a1, void* a2, void* a3, void* a4,
    void* a5, void* a6, void* a7, void* a8) {{
    load_real_steamclient_lazy();
    typedef void* (__cdecl *fn_t)(void*,void*,void*,void*,void*,void*,void*,void*);
    if (!g_sc_{name}) {{ dlog("WARN: {name} not resolved"); return NULL; }}
    return ((fn_t)g_sc_{name})(a1,a2,a3,a4,a5,a6,a7,a8);
}}""")

    exports_code = "\n\n".join(exports)

    # Generate .def file content for proper export names
    def_entries = "\n".join(f"    {name}=fwd_{name}" for name in STEAMCLIENT_EXPORTS)

    return textwrap.dedent(f"""\
// OnlineFix64.dll - Steam API interceptor + steamclient64.dll proxy + relay client
// Registry redirect makes Steamstub load us instead of real steamclient
// We forward all 41 exports to the real steamclient64.dll transparently
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <tlhelp32.h>

#pragma comment(lib, "advapi32.lib")

static FILE* g_log = NULL;
static DWORD g_real_appid = 4001890;
static DWORD g_fake_appid = 480;
static BOOL g_delay_fake_appid = FALSE;
static BOOL g_fake_appid_applied = FALSE;
static HMODULE g_real_sc = NULL;
static char g_our_path[MAX_PATH] = {{0}};
static char g_real_sc_path[MAX_PATH] = {{0}};

#ifdef _WIN64
#define STEAMCLIENT_DLL "steamclient64.dll"
#define STEAMAPI_DLL "steam_api64.dll"
#define STEAMAPI_DLL_BASE "steam_api64"
#define REGKEY_STEAMCLIENT "SteamClientDll64"
#define REGKEY_STEAMCLIENT_W L"SteamClientDll64"
#define ONLINEFIX_DLL "OnlineFix64.dll"
#else
#define STEAMCLIENT_DLL "steamclient.dll"
#define STEAMAPI_DLL "steam_api.dll"
#define STEAMAPI_DLL_BASE "steam_api"
#define REGKEY_STEAMCLIENT "SteamClientDll"
#define REGKEY_STEAMCLIENT_W L"SteamClientDll"
#define ONLINEFIX_DLL "OnlineFix.dll"
#endif

static void dlog(const char* fmt, ...) {{
    if (!g_log) return;
    va_list args;
    va_start(args, fmt);
    fprintf(g_log, "[ONLINEFIX] ");
    vfprintf(g_log, fmt, args);
    fprintf(g_log, "\\n");
    fflush(g_log);
    va_end(args);
}}

static int pmem(BYTE* addr, const BYTE* data, DWORD len) {{
    DWORD old;
    if (!VirtualProtect(addr, len, PAGE_EXECUTE_READWRITE, &old)) return 0;
    memcpy(addr, data, len);
    VirtualProtect(addr, len, old, &old);
    FlushInstructionCache(GetCurrentProcess(), addr, len);
    return 1;
}}

// Check if function is large enough for inline hook (scan for CC padding = function end)
static int fn_size_ok(BYTE* fn, int need) {{
    for (int i = 0; i < need; i++) {{
        if (fn[i] == 0xCC) return 0;  // hit int3 padding = function ended
    }}
    return 1;
}}

#ifdef _WIN64
#define HOOK_SIZE 14
static void ihook(BYTE* target, void* hook, BYTE* save, BYTE** ptr) {{
    *ptr = target;
    memcpy(save, target, HOOK_SIZE);
    BYTE jmp[14];
    jmp[0] = 0x48; jmp[1] = 0xB8;
    *(UINT64*)(jmp + 2) = (UINT64)hook;
    jmp[10] = 0xFF; jmp[11] = 0xE0; jmp[12] = 0x90; jmp[13] = 0x90;
    pmem(target, jmp, HOOK_SIZE);
}}
#else
#define HOOK_SIZE 6
static void ihook(BYTE* target, void* hook, BYTE* save, BYTE** ptr) {{
    *ptr = target;
    memcpy(save, target, HOOK_SIZE);
    BYTE jmp[6];
    jmp[0] = 0x68;
    *(DWORD*)(jmp + 1) = (DWORD)(UINT_PTR)hook;
    jmp[5] = 0xC3;
    pmem(target, jmp, HOOK_SIZE);
}}
#endif

// Forward declarations for hooks used in proxy functions
static BYTE g_regA_orig[HOOK_SIZE]; static BYTE* g_regA_func = NULL;
static BYTE g_regW_orig[HOOK_SIZE]; static BYTE* g_regW_func = NULL;
static BYTE g_loadA_orig[HOOK_SIZE]; static BYTE* g_loadA_func = NULL;
static BYTE g_loadW_orig[HOOK_SIZE]; static BYTE* g_loadW_func = NULL;
static BYTE g_loadExW_orig[HOOK_SIZE]; static BYTE* g_loadExW_func = NULL;
static LONG WINAPI hk_RegQueryValueExA(HKEY, LPCSTR, LPDWORD, LPDWORD, LPBYTE, LPDWORD);
static HMODULE WINAPI hk_LoadLibraryA(LPCSTR);
static HMODULE WINAPI hk_LoadLibraryW(LPCWSTR);
static HMODULE WINAPI hk_LoadLibraryExW(LPCWSTR, HANDLE, DWORD);
static void hook_steam_api(HMODULE steam_api);

// ============ STEAMCLIENT64.DLL PROXY ============

// Function pointers to real steamclient64.dll exports
{fwd_ptrs}

static void find_real_steamclient_path(void) {{
    // Find real steamclient64.dll path from Steam registry (unhook to read real value)
    if (g_regA_func) pmem(g_regA_func, g_regA_orig, HOOK_SIZE);
    HKEY key = NULL;
    if (RegOpenKeyExA(HKEY_CURRENT_USER, "Software\\\\Valve\\\\Steam\\\\ActiveProcess",
                      0, KEY_QUERY_VALUE, &key) == ERROR_SUCCESS) {{
        DWORD sz = sizeof(g_real_sc_path);
        RegQueryValueExA(key, REGKEY_STEAMCLIENT, NULL, NULL, (LPBYTE)g_real_sc_path, &sz);
        RegCloseKey(key);
    }}
    if (g_regA_func) ihook(g_regA_func, hk_RegQueryValueExA, g_regA_orig, &g_regA_func);

    if (!g_real_sc_path[0]) {{
        strcpy(g_real_sc_path, "C:\\\\Program Files (x86)\\\\Steam\\\\" STEAMCLIENT_DLL);
    }}
    dlog("Real steamclient path: %s", g_real_sc_path);
}}

static void load_real_steamclient_lazy(void) {{
    if (g_real_sc) return;
    dlog("Lazy-loading real steamclient...");

    char dir[MAX_PATH];
    strcpy(dir, g_real_sc_path);
    char* sl = strrchr(dir, '\\\\');
    if (sl) *sl = 0;
    SetDllDirectoryA(dir);

    // Unhook ALL LoadLibrary hooks to avoid self-redirect
    if (g_loadA_func) pmem(g_loadA_func, g_loadA_orig, HOOK_SIZE);
    if (g_loadW_func) pmem(g_loadW_func, g_loadW_orig, HOOK_SIZE);
    if (g_loadExW_func) pmem(g_loadExW_func, g_loadExW_orig, HOOK_SIZE);
    g_real_sc = LoadLibraryA(g_real_sc_path);
    if (g_loadA_func) ihook(g_loadA_func, hk_LoadLibraryA, g_loadA_orig, &g_loadA_func);
    if (g_loadW_func) ihook(g_loadW_func, hk_LoadLibraryW, g_loadW_orig, &g_loadW_func);
    if (g_loadExW_func) ihook(g_loadExW_func, hk_LoadLibraryExW, g_loadExW_orig, &g_loadExW_func);
    SetDllDirectoryA(NULL);

    if (!g_real_sc) {{
        dlog("FAILED to load real steamclient: %d", GetLastError());
        return;
    }}
    dlog("Loaded real steamclient at %p", g_real_sc);

    // Resolve all exports
{resolve_lines}
    dlog("Resolved all %d exports", {n});
}}

// ============ RELAY CLIENT FUNCTION POINTERS (forward decl) ============
static HMODULE g_relay_dll = NULL;

typedef int  (__cdecl *fn_relay_is_connected)(void);
typedef UINT64 (__cdecl *fn_relay_get_steam_id)(void);
typedef int  (__cdecl *fn_relay_send_p2p)(UINT64, const void*, UINT32, int);
typedef int  (__cdecl *fn_relay_p2p_available)(int, UINT32*);
typedef int  (__cdecl *fn_relay_recv_p2p)(int, UINT64*, void*, UINT32, UINT32*);
typedef int  (__cdecl *fn_relay_send_control)(const char*);
typedef int  (__cdecl *fn_relay_recv_control)(char*, UINT32);

static fn_relay_is_connected  pfn_relay_connected  = NULL;
static fn_relay_get_steam_id  pfn_relay_steamid    = NULL;
static fn_relay_send_p2p      pfn_relay_send       = NULL;
static fn_relay_p2p_available pfn_relay_available   = NULL;
static fn_relay_recv_p2p      pfn_relay_recv        = NULL;
static fn_relay_send_control  pfn_relay_control     = NULL;
static fn_relay_recv_control  pfn_relay_recv_ctrl   = NULL;

static void resolve_relay_exports(HMODULE hRelay) {{
    pfn_relay_connected = (fn_relay_is_connected)GetProcAddress(hRelay, "relay_is_connected");
    pfn_relay_steamid   = (fn_relay_get_steam_id)GetProcAddress(hRelay, "relay_get_steam_id");
    pfn_relay_send      = (fn_relay_send_p2p)GetProcAddress(hRelay, "relay_send_p2p");
    pfn_relay_available = (fn_relay_p2p_available)GetProcAddress(hRelay, "relay_p2p_available");
    pfn_relay_recv      = (fn_relay_recv_p2p)GetProcAddress(hRelay, "relay_recv_p2p");
    pfn_relay_control   = (fn_relay_send_control)GetProcAddress(hRelay, "relay_send_control");
    pfn_relay_recv_ctrl = (fn_relay_recv_control)GetProcAddress(hRelay, "relay_recv_control");
    dlog("Relay exports: connected=%p send=%p recv=%p recv_ctrl=%p",
         pfn_relay_connected, pfn_relay_send, pfn_relay_recv, pfn_relay_recv_ctrl);
}}

// ============ MATCHMAKING STATE + FAKE CALLBACK INFRASTRUCTURE ============
#define MAX_RELAY_LOBBIES 32
#define MAX_LOBBY_MEMBERS 16
#define MAX_LOBBY_DATA 32

typedef struct {{ char key[64]; char value[256]; }} LobbyDataPair;

typedef struct {{
    UINT64 lobby_id;
    char   relay_id[16];
    char   name[128];
    UINT64 host_steam_id;
    int    num_members;
    UINT64 members[MAX_LOBBY_MEMBERS];
    int    max_players;
    int    valid;
    int    num_data;
    LobbyDataPair data[MAX_LOBBY_DATA];
}} RelayLobby;

static RelayLobby g_lobbies[MAX_RELAY_LOBBIES];
static int g_lobby_count = 0;
static UINT64 g_my_lobby = 0;
static UINT64 g_next_lobby_steamid = 0x0186A00000000001ULL;

#define MAX_FAKE_CALLS 16
typedef struct {{
    UINT64 handle;
    int    callback_id;
    BYTE   result[64];
    int    result_size;
    int    ready;
    int    used;
    void*  callback_obj;
}} FakeCall;

static FakeCall g_fake_calls[MAX_FAKE_CALLS];
static UINT64 g_next_fake_call = 0xFF00000000000001ULL;
static CRITICAL_SECTION g_mm_cs;
static int g_mm_cs_inited = 0;

static void mm_init(void) {{
    if (!g_mm_cs_inited) {{ InitializeCriticalSection(&g_mm_cs); g_mm_cs_inited = 1; }}
}}

static UINT64 alloc_fake_call(int cb_id) {{
    mm_init();
    EnterCriticalSection(&g_mm_cs);
    for (int i = 0; i < MAX_FAKE_CALLS; i++) {{
        if (!g_fake_calls[i].used) {{
            g_fake_calls[i].handle = g_next_fake_call++;
            g_fake_calls[i].callback_id = cb_id;
            g_fake_calls[i].ready = 0;
            g_fake_calls[i].used = 1;
            g_fake_calls[i].result_size = 0;
            UINT64 h = g_fake_calls[i].handle;
            LeaveCriticalSection(&g_mm_cs);
            return h;
        }}
    }}
    LeaveCriticalSection(&g_mm_cs);
    return 0;
}}

static void complete_fake_call(UINT64 handle, void* data, int size) {{
    mm_init();
    EnterCriticalSection(&g_mm_cs);
    for (int i = 0; i < MAX_FAKE_CALLS; i++) {{
        if (g_fake_calls[i].used && g_fake_calls[i].handle == handle) {{
            if (size > 64) size = 64;
            memcpy(g_fake_calls[i].result, data, size);
            g_fake_calls[i].result_size = size;
            g_fake_calls[i].ready = 1;
            break;
        }}
    }}
    LeaveCriticalSection(&g_mm_cs);
}}

static FakeCall* find_fake_call(UINT64 handle) {{
    for (int i = 0; i < MAX_FAKE_CALLS; i++) {{
        if (g_fake_calls[i].used && g_fake_calls[i].handle == handle)
            return &g_fake_calls[i];
    }}
    return NULL;
}}

// Simple JSON helpers for relay messages
static const char* jget(const char* json, const char* key, char* out, int out_sz) {{
    char search[128];
    _snprintf(search, sizeof(search), "\\\"%s\\\":", key);
    const char* p = strstr(json, search);
    if (!p) return NULL;
    p += strlen(search);
    while (*p == ' ') p++;
    if (*p == '"') {{
        p++;
        int i = 0;
        while (*p && *p != '"' && i < out_sz - 1) out[i++] = *p++;
        out[i] = 0;
        return out;
    }}
    int i = 0;
    while (*p && *p != ',' && *p != '}}' && *p != ']' && i < out_sz - 1)
        out[i++] = *p++;
    out[i] = 0;
    return out;
}}

static int jget_int(const char* json, const char* key) {{
    char buf[32]; return jget(json, key, buf, sizeof(buf)) ? atoi(buf) : -1;
}}

static UINT64 jget_u64(const char* json, const char* key) {{
    char buf[32]; return jget(json, key, buf, sizeof(buf)) ? strtoull(buf, NULL, 10) : 0;
}}

static void set_rich_presence(const char* key, const char* value);  // forward decl

// Process incoming relay control messages (lobby responses)
static int g_prc_calls = 0;
static void process_relay_control(void) {{
    if (!pfn_relay_recv_ctrl) return;
    g_prc_calls++;
    if (g_prc_calls <= 5 || (g_prc_calls % 100) == 0)
        dlog("process_relay_control poll #%d", g_prc_calls);
    char buf[4096];
    while (pfn_relay_recv_ctrl(buf, sizeof(buf))) {{
        char tstr[64];
        dlog("Relay ctrl raw: %.200s", buf);
        if (!jget(buf, "type", tstr, sizeof(tstr))) continue;
        dlog("Relay control: %s", tstr);

        if (strcmp(tstr, "lobby_created") == 0) {{
            char lid[16], lname[128];
            jget(buf, "lobby_id", lid, sizeof(lid));
            jget(buf, "lobby_name", lname, sizeof(lname));
            UINT64 fake_lid = g_next_lobby_steamid++;
            for (int j = 0; j < MAX_RELAY_LOBBIES; j++) {{
                if (!g_lobbies[j].valid) {{
                    memset(&g_lobbies[j], 0, sizeof(g_lobbies[j]));
                    g_lobbies[j].valid = 1;
                    g_lobbies[j].lobby_id = fake_lid;
                    strncpy(g_lobbies[j].relay_id, lid, 15);
                    strncpy(g_lobbies[j].name, lname, 127);
                    g_lobbies[j].host_steam_id = pfn_relay_steamid ? pfn_relay_steamid() : 0;
                    g_lobbies[j].num_members = 1;
                    g_lobbies[j].members[0] = g_lobbies[j].host_steam_id;
                    g_lobbies[j].max_players = 8;
                    g_my_lobby = fake_lid;
                    break;
                }}
            }}
            #pragma pack(push, 1)
            struct {{ int m_eResult; int _pad; UINT64 m_ulSteamIDLobby; }} lcr;
            #pragma pack(pop)
            lcr.m_eResult = 1; lcr._pad = 0; lcr.m_ulSteamIDLobby = fake_lid;
            for (int i = 0; i < MAX_FAKE_CALLS; i++) {{
                if (g_fake_calls[i].used && !g_fake_calls[i].ready && g_fake_calls[i].callback_id == 513) {{
                    complete_fake_call(g_fake_calls[i].handle, &lcr, sizeof(lcr));
                    dlog("LobbyCreated callback queued: lid=%llu", fake_lid);
                    // Set Steam rich presence so friends can "Join Game"
                    char connect_str[128];
                    snprintf(connect_str, sizeof(connect_str), "+relay_lobby %s", lid);
                    set_rich_presence("connect", connect_str);
                    set_rich_presence("status", "In Lobby");
                    break;
                }}
            }}
        }}
        else if (strcmp(tstr, "lobby_list") == 0) {{
            g_lobby_count = 0;
            const char* p = buf;
            while ((p = strstr(p, "\\\"lobby_id\\\"")) != NULL) {{
                char lid2[16], ln2[128];
                jget(p, "lobby_id", lid2, sizeof(lid2));
                UINT64 host = jget_u64(p, "host");
                int np = jget_int(p, "players");
                int mp = jget_int(p, "max_players");
                jget(p, "name", ln2, sizeof(ln2));
                if (g_lobby_count < MAX_RELAY_LOBBIES) {{
                    RelayLobby* l = &g_lobbies[g_lobby_count];
                    memset(l, 0, sizeof(*l));
                    l->valid = 1;
                    l->lobby_id = g_next_lobby_steamid++;
                    strncpy(l->relay_id, lid2, 15);
                    strncpy(l->name, ln2, 127);
                    l->host_steam_id = host;
                    l->num_members = (np > 0) ? np : 0;
                    l->max_players = (mp > 0) ? mp : 8;
                    g_lobby_count++;
                }}
                p++;
            }}
            #pragma pack(push, 1)
            struct {{ UINT32 m_nLobbiesMatching; }} lml;
            #pragma pack(pop)
            lml.m_nLobbiesMatching = g_lobby_count;
            for (int i = 0; i < MAX_FAKE_CALLS; i++) {{
                if (g_fake_calls[i].used && !g_fake_calls[i].ready && g_fake_calls[i].callback_id == 510) {{
                    complete_fake_call(g_fake_calls[i].handle, &lml, sizeof(lml));
                    dlog("LobbyMatchList callback queued: %d lobbies", g_lobby_count);
                    break;
                }}
            }}
        }}
        else if (strcmp(tstr, "lobby_joined") == 0) {{
            char lid3[16];
            jget(buf, "lobby_id", lid3, sizeof(lid3));
            for (int j = 0; j < MAX_RELAY_LOBBIES; j++) {{
                if (g_lobbies[j].valid && strcmp(g_lobbies[j].relay_id, lid3) == 0) {{
                    g_my_lobby = g_lobbies[j].lobby_id;
                    break;
                }}
            }}
            #pragma pack(push, 1)
            struct {{ UINT64 m_ulSteamIDLobby; UINT32 m_rgfChatPermissions; int m_bLocked; UINT32 m_EChatRoomEnterResponse; }} ler;
            #pragma pack(pop)
            ler.m_ulSteamIDLobby = g_my_lobby;
            ler.m_rgfChatPermissions = 0xFFFFFFFF;
            ler.m_bLocked = 0;
            ler.m_EChatRoomEnterResponse = 1;
            for (int i = 0; i < MAX_FAKE_CALLS; i++) {{
                if (g_fake_calls[i].used && !g_fake_calls[i].ready && g_fake_calls[i].callback_id == 504) {{
                    complete_fake_call(g_fake_calls[i].handle, &ler, sizeof(ler));
                    dlog("LobbyEnter callback queued: lid=%llu", g_my_lobby);
                    break;
                }}
            }}
        }}
        else if (strcmp(tstr, "lobby_join_failed") == 0) {{
            #pragma pack(push, 1)
            struct {{ UINT64 m_ulSteamIDLobby; UINT32 m_rgfChatPermissions; int m_bLocked; UINT32 m_EChatRoomEnterResponse; }} ler2;
            #pragma pack(pop)
            ler2.m_ulSteamIDLobby = 0;
            ler2.m_rgfChatPermissions = 0;
            ler2.m_bLocked = 0;
            ler2.m_EChatRoomEnterResponse = 5;
            for (int i = 0; i < MAX_FAKE_CALLS; i++) {{
                if (g_fake_calls[i].used && !g_fake_calls[i].ready && g_fake_calls[i].callback_id == 504) {{
                    complete_fake_call(g_fake_calls[i].handle, &ler2, sizeof(ler2));
                    break;
                }}
            }}
        }}
        else if (strcmp(tstr, "lobby_player_joined") == 0) {{
            UINT64 sid = jget_u64(buf, "steam_id");
            char ljid[16];
            jget(buf, "lobby_id", ljid, sizeof(ljid));
            for (int j = 0; j < MAX_RELAY_LOBBIES; j++) {{
                if (g_lobbies[j].valid && strcmp(g_lobbies[j].relay_id, ljid) == 0) {{
                    if (g_lobbies[j].num_members < MAX_LOBBY_MEMBERS) {{
                        g_lobbies[j].members[g_lobbies[j].num_members++] = sid;
                        dlog("Player %llu joined lobby %s", sid, ljid);
                    }}
                    break;
                }}
            }}
        }}
    }}
}}

// ============ VTABLE HOOKS FOR STEAMSTUB BYPASS ============
// ISteamClient vtable: slot 5 = GetISteamUser, slot 8 = GetISteamFriends
// ISteamUser vtable: slot 1 = BLoggedOn, slot 2 = GetSteamID
// ISteamFriends vtable: slot 3 = GetPersonaState, slot 43 = SetRichPresence
static void* g_real_GetISteamUser = NULL;
static void* g_real_GetISteamFriends = NULL;
static int g_user_vtable_patched = 0;
static int g_friends_vtable_patched = 0;
static void* g_iface_user = NULL;
static void* g_iface_friends = NULL;
static UINT64 g_real_steam_id = 0;

#ifdef _WIN64
static int vt_User_BLoggedOn(void* self) {{
    return 1;
}}
static void* wrapped_GetISteamUser(void* self, int hUser, int hPipe, const char* ver) {{
    typedef void* (*fn_t)(void*, int, int, const char*);
    void* user = ((fn_t)g_real_GetISteamUser)(self, hUser, hPipe, ver);
#else
static int __fastcall vt_User_BLoggedOn(void* self, void* edx) {{
    (void)edx;
    return 1;
}}
static void* __fastcall wrapped_GetISteamUser(void* self, void* edx, int hUser, int hPipe, const char* ver) {{
    (void)edx;
    typedef void* (__fastcall *fn_t)(void*, void*, int, int, const char*);
    void* user = ((fn_t)g_real_GetISteamUser)(self, NULL, hUser, hPipe, ver);
#endif
    if (user && !g_user_vtable_patched) {{
        g_user_vtable_patched = 1;
        g_iface_user = user;
        dlog("GetISteamUser(%s) = %p - patching vtable", ver, user);
        void** vtable = *(void***)user;
        // Get real SteamID via vtable slot 2 (GetSteamID)
#ifdef _WIN64
        typedef UINT64 (*fn_GetSteamID)(void*);
        g_real_steam_id = ((fn_GetSteamID)vtable[2])(user);
#else
        typedef UINT64 (__fastcall *fn_GetSteamID)(void*, void*);
        g_real_steam_id = ((fn_GetSteamID)vtable[2])(user, NULL);
#endif
        dlog("Real SteamID: %llu", g_real_steam_id);
        // Pass real SteamID to relay client
        if (pfn_relay_control) {{
            char id_msg[128];
            snprintf(id_msg, sizeof(id_msg), "{{\\\"type\\\":\\\"set_steam_id\\\",\\\"steam_id\\\":\\\"%llu\\\"}}", g_real_steam_id);
            pfn_relay_control(id_msg);
            dlog("Sent real SteamID to relay: %llu", g_real_steam_id);
        }}
        DWORD old;
        if (VirtualProtect(vtable, 16 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
            vtable[1] = (void*)vt_User_BLoggedOn;
            VirtualProtect(vtable, 16 * sizeof(void*), old, &old);
            dlog("ISteamUser vtable patched: BLoggedOn -> always true");
        }}
    }}
    return user;
}}

// ISteamFriends vtable: slot 3 = GetPersonaState -> return k_EPersonaStateOnline (1)
#ifdef _WIN64
static int vt_Friends_GetPersonaState(void* self) {{
    return 1;
}}
static void* wrapped_GetISteamFriends(void* self, int hUser, int hPipe, const char* ver) {{
    typedef void* (*fn_t)(void*, int, int, const char*);
    void* friends = ((fn_t)g_real_GetISteamFriends)(self, hUser, hPipe, ver);
#else
static int __fastcall vt_Friends_GetPersonaState(void* self, void* edx) {{
    (void)edx;
    return 1;
}}
static void* __fastcall wrapped_GetISteamFriends(void* self, void* edx, int hUser, int hPipe, const char* ver) {{
    (void)edx;
    typedef void* (__fastcall *fn_t)(void*, void*, int, int, const char*);
    void* friends = ((fn_t)g_real_GetISteamFriends)(self, NULL, hUser, hPipe, ver);
#endif
    if (friends && !g_friends_vtable_patched) {{
        g_friends_vtable_patched = 1;
        g_iface_friends = friends;
        dlog("GetISteamFriends(%s) = %p - patching vtable", ver, friends);
        void** vtable = *(void***)friends;
        DWORD old;
        if (VirtualProtect(vtable, 16 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
            vtable[3] = (void*)vt_Friends_GetPersonaState;
            VirtualProtect(vtable, 16 * sizeof(void*), old, &old);
            dlog("ISteamFriends vtable patched: GetPersonaState -> Online");
        }}
    }}
    return friends;
}}

// Set Steam rich presence via ISteamFriends vtable (slot 43)
static void set_rich_presence(const char* key, const char* value) {{
    if (!g_iface_friends) return;
    void** vtable = *(void***)g_iface_friends;
#ifdef _WIN64
    typedef int (*fn_t)(void*, const char*, const char*);
    int r = ((fn_t)vtable[43])(g_iface_friends, key, value);
#else
    typedef int (__fastcall *fn_t)(void*, void*, const char*, const char*);
    int r = ((fn_t)vtable[43])(g_iface_friends, NULL, key, value);
#endif
    dlog("SetRichPresence('%s', '%s') = %d", key, value, r);
}}

// ISteamClient vtable: slot 15 = GetISteamApps
// ISteamApps vtable: slot 0 = BIsSubscribed, slot 6 = BIsSubscribedApp

static void* g_real_GetISteamApps = NULL;
static void* g_real_BIsSubscribed = NULL;
static void* g_real_BIsSubscribedApp = NULL;
static void* g_real_GetISteamUtils = NULL;
static void* g_real_Utils_GetAppID = NULL;

#ifdef _WIN64
static int wrapped_BIsSubscribed(void* self) {{
    dlog("ISteamApps::BIsSubscribed -> true (vtable)");
    return 1;
}}
static int wrapped_BIsSubscribedApp(void* self, unsigned int appID) {{
    dlog("ISteamApps::BIsSubscribedApp(%u) -> true (vtable)", appID);
    return 1;
}}
static unsigned int wrapped_Utils_GetAppID(void* self) {{
    dlog("ISteamUtils::GetAppID() -> %u (vtable)", g_real_appid);
    return g_real_appid;
}}
static void* wrapped_GetISteamApps(void* self, int hUser, int hPipe, const char* ver) {{
    typedef void* (*fn_t)(void*, int, int, const char*);
    void* apps = ((fn_t)g_real_GetISteamApps)(self, hUser, hPipe, ver);
#else
// x86: COM vtable methods use __thiscall (this in ECX)
// __fastcall puts first arg in ECX, second in EDX — matches __thiscall
static int __fastcall wrapped_BIsSubscribed(void* self, void* edx_unused) {{
    (void)edx_unused;
    dlog("ISteamApps::BIsSubscribed -> true (vtable)");
    return 1;
}}
static int __fastcall wrapped_BIsSubscribedApp(void* self, void* edx_unused, unsigned int appID) {{
    (void)edx_unused;
    dlog("ISteamApps::BIsSubscribedApp(%u) -> true (vtable)", appID);
    return 1;
}}
static unsigned int __fastcall wrapped_Utils_GetAppID(void* self, void* edx_unused) {{
    (void)edx_unused;
    dlog("ISteamUtils::GetAppID() -> %u (vtable)", g_real_appid);
    return g_real_appid;
}}
static void* __fastcall wrapped_GetISteamApps(void* self, void* edx_unused, int hUser, int hPipe, const char* ver) {{
    (void)edx_unused;
    typedef void* (__fastcall *fn_t)(void*, void*, int, int, const char*);
    void* apps = ((fn_t)g_real_GetISteamApps)(self, NULL, hUser, hPipe, ver);
#endif
    if (apps) {{
        dlog("GetISteamApps(%s) = %p - patching vtable", ver, apps);
        void** vtable = *(void***)apps;
        DWORD old;
        if (VirtualProtect(vtable, 64 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
            g_real_BIsSubscribed = vtable[0];
            g_real_BIsSubscribedApp = vtable[6];
            vtable[0] = (void*)wrapped_BIsSubscribed;
            vtable[6] = (void*)wrapped_BIsSubscribedApp;
            VirtualProtect(vtable, 64 * sizeof(void*), old, &old);
            dlog("ISteamApps vtable patched: BIsSubscribed=%p->%p, BIsSubscribedApp=%p->%p",
                 g_real_BIsSubscribed, vtable[0], g_real_BIsSubscribedApp, vtable[6]);
        }}
    }}
    return apps;
}}

// ISteamClient vtable: slot 16 = GetISteamNetworking
// ISteamNetworking vtable: 0=SendP2PPacket, 1=IsP2PPacketAvailable, 2=ReadP2PPacket,
//   3=AcceptP2PSessionWithUser, 4=CloseP2PSessionWithUser, 5=CloseP2PChannelWithUser,
//   6=GetP2PSessionState, 7=AllowP2PPacketRelay

static void* g_real_GetISteamNetworking = NULL;
static void* g_real_vt_SendP2PPacket = NULL;
static void* g_real_vt_IsP2PPacketAvailable = NULL;
static void* g_real_vt_ReadP2PPacket = NULL;
static void* g_real_vt_AcceptP2PSessionWithUser = NULL;
static void* g_real_vt_GetP2PSessionState = NULL;
static void* g_real_vt_AllowP2PPacketRelay = NULL;

#ifdef _WIN64
// ISteamNetworking vtable wrappers (x64: __thiscall = first arg in RCX)
static int vt_SendP2PPacket(void* self, UINT64 steamIDRemote, const void* pubData,
    UINT32 cubData, int eP2PSendType, int nChannel)
{{
    if (pfn_relay_send && pfn_relay_connected && pfn_relay_connected()) {{
        int ok = pfn_relay_send(steamIDRemote, pubData, cubData, nChannel);
        dlog("vt_SendP2PPacket(to=%llu, len=%u, ch=%d) -> relay: %s",
             steamIDRemote, cubData, nChannel, ok ? "ok" : "fail");
        return ok;
    }}
    typedef int (*fn_t)(void*, UINT64, const void*, UINT32, int, int);
    return ((fn_t)g_real_vt_SendP2PPacket)(self, steamIDRemote, pubData, cubData, eP2PSendType, nChannel);
}}

static int vt_IsP2PPacketAvailable(void* self, UINT32* pcubMsgSize, int nChannel)
{{
    if (pfn_relay_available && pfn_relay_connected && pfn_relay_connected()) {{
        return pfn_relay_available(nChannel, pcubMsgSize);
    }}
    typedef int (*fn_t)(void*, UINT32*, int);
    return ((fn_t)g_real_vt_IsP2PPacketAvailable)(self, pcubMsgSize, nChannel);
}}

static int vt_ReadP2PPacket(void* self, void* pubDest, UINT32 cubDest,
    UINT32* pcubMsgSize, UINT64* psteamIDRemote, int nChannel)
{{
    if (pfn_relay_recv && pfn_relay_connected && pfn_relay_connected()) {{
        UINT32 out_len = 0;
        UINT64 from_id = 0;
        int ok = pfn_relay_recv(nChannel, &from_id, pubDest, cubDest, &out_len);
        if (ok) {{
            if (pcubMsgSize) *pcubMsgSize = out_len;
            if (psteamIDRemote) *psteamIDRemote = from_id;
        }}
        return ok;
    }}
    typedef int (*fn_t)(void*, void*, UINT32, UINT32*, UINT64*, int);
    return ((fn_t)g_real_vt_ReadP2PPacket)(self, pubDest, cubDest, pcubMsgSize, psteamIDRemote, nChannel);
}}

static int vt_AcceptP2PSessionWithUser(void* self, UINT64 steamIDRemote)
{{
    dlog("vt_AcceptP2PSessionWithUser(%llu) -> true", steamIDRemote);
    return 1;
}}

static int vt_GetP2PSessionState(void* self, UINT64 steamIDRemote, void* pState)
{{
    if (pfn_relay_connected && pfn_relay_connected()) {{
        if (pState) {{
            memset(pState, 0, 32);
            *(BYTE*)pState = 1; // bConnectionActive
            *((BYTE*)pState + 4) = 1; // bUsingRelay
        }}
        return 1;
    }}
    typedef int (*fn_t)(void*, UINT64, void*);
    return ((fn_t)g_real_vt_GetP2PSessionState)(self, steamIDRemote, pState);
}}

static int vt_AllowP2PPacketRelay(void* self, int bAllow)
{{
    dlog("vt_AllowP2PPacketRelay(%d) -> true", bAllow);
    return 1;
}}

static void* wrapped_GetISteamNetworking(void* self, int hUser, int hPipe, const char* ver) {{
    typedef void* (*fn_t)(void*, int, int, const char*);
    void* net = ((fn_t)g_real_GetISteamNetworking)(self, hUser, hPipe, ver);
#else
// x86 versions
static int __fastcall vt_SendP2PPacket(void* self, void* edx, UINT64 steamIDRemote,
    const void* pubData, UINT32 cubData, int eP2PSendType, int nChannel)
{{
    (void)edx;
    if (pfn_relay_send && pfn_relay_connected && pfn_relay_connected()) {{
        int ok = pfn_relay_send(steamIDRemote, pubData, cubData, nChannel);
        return ok;
    }}
    typedef int (__fastcall *fn_t)(void*, void*, UINT64, const void*, UINT32, int, int);
    return ((fn_t)g_real_vt_SendP2PPacket)(self, NULL, steamIDRemote, pubData, cubData, eP2PSendType, nChannel);
}}

static int __fastcall vt_IsP2PPacketAvailable(void* self, void* edx, UINT32* pcubMsgSize, int nChannel)
{{
    (void)edx;
    if (pfn_relay_available && pfn_relay_connected && pfn_relay_connected()) {{
        return pfn_relay_available(nChannel, pcubMsgSize);
    }}
    typedef int (__fastcall *fn_t)(void*, void*, UINT32*, int);
    return ((fn_t)g_real_vt_IsP2PPacketAvailable)(self, NULL, pcubMsgSize, nChannel);
}}

static int __fastcall vt_ReadP2PPacket(void* self, void* edx, void* pubDest, UINT32 cubDest,
    UINT32* pcubMsgSize, UINT64* psteamIDRemote, int nChannel)
{{
    (void)edx;
    if (pfn_relay_recv && pfn_relay_connected && pfn_relay_connected()) {{
        UINT32 out_len = 0;
        UINT64 from_id = 0;
        int ok = pfn_relay_recv(nChannel, &from_id, pubDest, cubDest, &out_len);
        if (ok) {{
            if (pcubMsgSize) *pcubMsgSize = out_len;
            if (psteamIDRemote) *psteamIDRemote = from_id;
        }}
        return ok;
    }}
    typedef int (__fastcall *fn_t)(void*, void*, void*, UINT32, UINT32*, UINT64*, int);
    return ((fn_t)g_real_vt_ReadP2PPacket)(self, NULL, pubDest, cubDest, pcubMsgSize, psteamIDRemote, nChannel);
}}

static int __fastcall vt_AcceptP2PSessionWithUser(void* self, void* edx, UINT64 steamIDRemote)
{{
    (void)edx;
    return 1;
}}

static int __fastcall vt_GetP2PSessionState(void* self, void* edx, UINT64 steamIDRemote, void* pState)
{{
    (void)edx;
    if (pfn_relay_connected && pfn_relay_connected()) {{
        if (pState) {{
            memset(pState, 0, 32);
            *(BYTE*)pState = 1;
            *((BYTE*)pState + 4) = 1;
        }}
        return 1;
    }}
    typedef int (__fastcall *fn_t)(void*, void*, UINT64, void*);
    return ((fn_t)g_real_vt_GetP2PSessionState)(self, NULL, steamIDRemote, pState);
}}

static int __fastcall vt_AllowP2PPacketRelay(void* self, void* edx, int bAllow)
{{
    (void)edx;
    return 1;
}}

static void* __fastcall wrapped_GetISteamNetworking(void* self, void* edx, int hUser, int hPipe, const char* ver) {{
    (void)edx;
    typedef void* (__fastcall *fn_t)(void*, void*, int, int, const char*);
    void* net = ((fn_t)g_real_GetISteamNetworking)(self, NULL, hUser, hPipe, ver);
#endif
    if (net) {{
        dlog("GetISteamNetworking(%s) = %p - patching vtable", ver, net);
        void** vtable = *(void***)net;
        DWORD old;
        if (VirtualProtect(vtable, 64 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
            if (!g_real_vt_SendP2PPacket) g_real_vt_SendP2PPacket = vtable[0];
            if (!g_real_vt_IsP2PPacketAvailable) g_real_vt_IsP2PPacketAvailable = vtable[1];
            if (!g_real_vt_ReadP2PPacket) g_real_vt_ReadP2PPacket = vtable[2];
            if (!g_real_vt_AcceptP2PSessionWithUser) g_real_vt_AcceptP2PSessionWithUser = vtable[3];
            if (!g_real_vt_GetP2PSessionState) g_real_vt_GetP2PSessionState = vtable[6];
            if (!g_real_vt_AllowP2PPacketRelay) g_real_vt_AllowP2PPacketRelay = vtable[7];
            vtable[0] = (void*)vt_SendP2PPacket;
            vtable[1] = (void*)vt_IsP2PPacketAvailable;
            vtable[2] = (void*)vt_ReadP2PPacket;
            vtable[3] = (void*)vt_AcceptP2PSessionWithUser;
            vtable[6] = (void*)vt_GetP2PSessionState;
            vtable[7] = (void*)vt_AllowP2PPacketRelay;
            VirtualProtect(vtable, 64 * sizeof(void*), old, &old);
            dlog("ISteamNetworking vtable patched (6 P2P hooks)");
        }}
    }}
    return net;
}}

// ============ ISteamUtils CALLBACK HOOKS (slots 11, 13) ============
// slot 11: IsAPICallCompleted, slot 13: GetAPICallResult
static void* g_real_Utils_IsAPICallCompleted = NULL;
static void* g_real_Utils_GetAPICallResult = NULL;

#ifdef _WIN64
static int g_api_check_count = 0;
static int vt_Utils_IsAPICallCompleted(void* self, UINT64 hCall, int* pbFailed) {{
    process_relay_control();
    FakeCall* fc = find_fake_call(hCall);
    if (fc) {{
        g_api_check_count++;
        if (g_api_check_count <= 10 || fc->ready)
            dlog("IsAPICallCompleted(fake %llu) ready=%d", hCall, fc->ready);
        if (pbFailed) *pbFailed = 0;
        return fc->ready;
    }}
    typedef int (*fn_t)(void*, UINT64, int*);
    return ((fn_t)g_real_Utils_IsAPICallCompleted)(self, hCall, pbFailed);
}}

static int vt_Utils_GetAPICallResult(void* self, UINT64 hCall,
    void* pCallback, int cubCallback, int iCallbackExpected, int* pbFailed) {{
    FakeCall* fc = find_fake_call(hCall);
    if (fc && fc->ready) {{
        int cp = fc->result_size < cubCallback ? fc->result_size : cubCallback;
        memcpy(pCallback, fc->result, cp);
        if (pbFailed) *pbFailed = 0;
        fc->used = 0;
        dlog("Fake GetAPICallResult: call=%llu cb=%d delivered %d bytes", hCall, iCallbackExpected, cp);
        return 1;
    }}
    typedef int (*fn_t)(void*, UINT64, void*, int, int, int*);
    return ((fn_t)g_real_Utils_GetAPICallResult)(self, hCall, pCallback, cubCallback, iCallbackExpected, pbFailed);
}}
#else
static int __fastcall vt_Utils_IsAPICallCompleted(void* self, void* edx, UINT64 hCall, int* pbFailed) {{
    (void)edx;
    process_relay_control();
    FakeCall* fc = find_fake_call(hCall);
    if (fc) {{ if (pbFailed) *pbFailed = 0; return fc->ready; }}
    typedef int (__fastcall *fn_t)(void*, void*, UINT64, int*);
    return ((fn_t)g_real_Utils_IsAPICallCompleted)(self, NULL, hCall, pbFailed);
}}

static int __fastcall vt_Utils_GetAPICallResult(void* self, void* edx, UINT64 hCall,
    void* pCallback, int cubCallback, int iCallbackExpected, int* pbFailed) {{
    (void)edx;
    FakeCall* fc = find_fake_call(hCall);
    if (fc && fc->ready) {{
        int cp = fc->result_size < cubCallback ? fc->result_size : cubCallback;
        memcpy(pCallback, fc->result, cp);
        if (pbFailed) *pbFailed = 0;
        fc->used = 0;
        return 1;
    }}
    typedef int (__fastcall *fn_t)(void*, void*, UINT64, void*, int, int, int*);
    return ((fn_t)g_real_Utils_GetAPICallResult)(self, NULL, hCall, pCallback, cubCallback, iCallbackExpected, pbFailed);
}}
#endif

// ============ ISteamMatchmaking VTABLE HOOKS ============
static void* g_real_GetISteamMatchmaking = NULL;
static void* g_real_mm_CreateLobby = NULL;
static void* g_real_mm_RequestLobbyList = NULL;
static void* g_real_mm_GetLobbyByIndex = NULL;
static void* g_real_mm_JoinLobby = NULL;
static void* g_real_mm_LeaveLobby = NULL;
static void* g_real_mm_GetNumLobbyMembers = NULL;
static void* g_real_mm_GetLobbyMemberByIndex = NULL;
static void* g_real_mm_GetLobbyData = NULL;
static void* g_real_mm_SetLobbyData = NULL;
static void* g_real_mm_GetLobbyOwner = NULL;

#ifdef _WIN64
static UINT64 vt_mm_CreateLobby(void* self, int eLobbyType, int cMaxMembers) {{
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        UINT64 h = alloc_fake_call(513);
        char json[256];
        _snprintf(json, sizeof(json), "{{\\\"type\\\":\\\"lobby_create\\\",\\\"max_players\\\":%d}}", cMaxMembers);
        pfn_relay_control(json);
        dlog("CreateLobby via relay: max=%d call=%llu", cMaxMembers, h);
        return h;
    }}
    typedef UINT64 (*fn_t)(void*, int, int);
    return ((fn_t)g_real_mm_CreateLobby)(self, eLobbyType, cMaxMembers);
}}

static UINT64 vt_mm_RequestLobbyList(void* self) {{
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        UINT64 h = alloc_fake_call(510);
        pfn_relay_control("{{\\\"type\\\":\\\"lobby_list\\\"}}");
        dlog("RequestLobbyList via relay: call=%llu", h);
        return h;
    }}
    typedef UINT64 (*fn_t)(void*);
    return ((fn_t)g_real_mm_RequestLobbyList)(self);
}}

static UINT64 vt_mm_GetLobbyByIndex(void* self, int iLobby) {{
    if (pfn_relay_connected && pfn_relay_connected()) {{
        if (iLobby >= 0 && iLobby < g_lobby_count && g_lobbies[iLobby].valid) {{
            dlog("GetLobbyByIndex(%d) = %llu (relay)", iLobby, g_lobbies[iLobby].lobby_id);
            return g_lobbies[iLobby].lobby_id;
        }}
        return 0;
    }}
    typedef UINT64 (*fn_t)(void*, int);
    return ((fn_t)g_real_mm_GetLobbyByIndex)(self, iLobby);
}}

static UINT64 vt_mm_JoinLobby(void* self, UINT64 steamIDLobby) {{
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
            if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
                UINT64 h = alloc_fake_call(504);
                char json[256];
                _snprintf(json, sizeof(json), "{{\\\"type\\\":\\\"lobby_join\\\",\\\"lobby_id\\\":\\\"%s\\\"}}", g_lobbies[i].relay_id);
                pfn_relay_control(json);
                dlog("JoinLobby via relay: %s call=%llu", g_lobbies[i].relay_id, h);
                return h;
            }}
        }}
    }}
    typedef UINT64 (*fn_t)(void*, UINT64);
    return ((fn_t)g_real_mm_JoinLobby)(self, steamIDLobby);
}}

static void vt_mm_LeaveLobby(void* self, UINT64 steamIDLobby) {{
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        pfn_relay_control("{{\\\"type\\\":\\\"lobby_leave\\\"}}");
        g_my_lobby = 0;
        dlog("LeaveLobby via relay");
        return;
    }}
    typedef void (*fn_t)(void*, UINT64);
    ((fn_t)g_real_mm_LeaveLobby)(self, steamIDLobby);
}}

static int vt_mm_GetNumLobbyMembers(void* self, UINT64 steamIDLobby) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby)
            return g_lobbies[i].num_members;
    }}
    typedef int (*fn_t)(void*, UINT64);
    return ((fn_t)g_real_mm_GetNumLobbyMembers)(self, steamIDLobby);
}}

static UINT64 vt_mm_GetLobbyMemberByIndex(void* self, UINT64 steamIDLobby, int iMember) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            if (iMember >= 0 && iMember < g_lobbies[i].num_members)
                return g_lobbies[i].members[iMember];
            return 0;
        }}
    }}
    typedef UINT64 (*fn_t)(void*, UINT64, int);
    return ((fn_t)g_real_mm_GetLobbyMemberByIndex)(self, steamIDLobby, iMember);
}}

static const char* vt_mm_GetLobbyData(void* self, UINT64 steamIDLobby, const char* pchKey) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            for (int j = 0; j < g_lobbies[i].num_data; j++) {{
                if (strcmp(g_lobbies[i].data[j].key, pchKey) == 0)
                    return g_lobbies[i].data[j].value;
            }}
            return "";
        }}
    }}
    typedef const char* (*fn_t)(void*, UINT64, const char*);
    return ((fn_t)g_real_mm_GetLobbyData)(self, steamIDLobby, pchKey);
}}

static int vt_mm_SetLobbyData(void* self, UINT64 steamIDLobby, const char* pchKey, const char* pchValue) {{
    dlog("SetLobbyData(%llu, '%s', '%s')", steamIDLobby, pchKey, pchValue);
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            for (int j = 0; j < g_lobbies[i].num_data; j++) {{
                if (strcmp(g_lobbies[i].data[j].key, pchKey) == 0) {{
                    strncpy(g_lobbies[i].data[j].value, pchValue, 255);
                    return 1;
                }}
            }}
            if (g_lobbies[i].num_data < MAX_LOBBY_DATA) {{
                strncpy(g_lobbies[i].data[g_lobbies[i].num_data].key, pchKey, 63);
                strncpy(g_lobbies[i].data[g_lobbies[i].num_data].value, pchValue, 255);
                g_lobbies[i].num_data++;
            }}
            return 1;
        }}
    }}
    typedef int (*fn_t)(void*, UINT64, const char*, const char*);
    return ((fn_t)g_real_mm_SetLobbyData)(self, steamIDLobby, pchKey, pchValue);
}}

static UINT64 vt_mm_GetLobbyOwner(void* self, UINT64 steamIDLobby) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby)
            return g_lobbies[i].host_steam_id;
    }}
    typedef UINT64 (*fn_t)(void*, UINT64);
    return ((fn_t)g_real_mm_GetLobbyOwner)(self, steamIDLobby);
}}

static void* wrapped_GetISteamMatchmaking(void* self, int hUser, int hPipe, const char* ver) {{
    typedef void* (*fn_t)(void*, int, int, const char*);
    void* mm = ((fn_t)g_real_GetISteamMatchmaking)(self, hUser, hPipe, ver);
#else
// x86 matchmaking wrappers
static UINT64 __fastcall vt_mm_CreateLobby(void* self, void* edx, int eLobbyType, int cMaxMembers) {{
    (void)edx;
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        UINT64 h = alloc_fake_call(513);
        char json[256];
        _snprintf(json, sizeof(json), "{{\\\"type\\\":\\\"lobby_create\\\",\\\"max_players\\\":%d}}", cMaxMembers);
        pfn_relay_control(json);
        return h;
    }}
    typedef UINT64 (__fastcall *fn_t)(void*, void*, int, int);
    return ((fn_t)g_real_mm_CreateLobby)(self, NULL, eLobbyType, cMaxMembers);
}}

static UINT64 __fastcall vt_mm_RequestLobbyList(void* self, void* edx) {{
    (void)edx;
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        UINT64 h = alloc_fake_call(510);
        pfn_relay_control("{{\\\"type\\\":\\\"lobby_list\\\"}}");
        return h;
    }}
    typedef UINT64 (__fastcall *fn_t)(void*, void*);
    return ((fn_t)g_real_mm_RequestLobbyList)(self, NULL);
}}

static UINT64 __fastcall vt_mm_GetLobbyByIndex(void* self, void* edx, int iLobby) {{
    (void)edx;
    if (pfn_relay_connected && pfn_relay_connected() && iLobby >= 0 && iLobby < g_lobby_count && g_lobbies[iLobby].valid)
        return g_lobbies[iLobby].lobby_id;
    typedef UINT64 (__fastcall *fn_t)(void*, void*, int);
    return ((fn_t)g_real_mm_GetLobbyByIndex)(self, NULL, iLobby);
}}

static UINT64 __fastcall vt_mm_JoinLobby(void* self, void* edx, UINT64 steamIDLobby) {{
    (void)edx;
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
            if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
                UINT64 h = alloc_fake_call(504);
                char json[256];
                _snprintf(json, sizeof(json), "{{\\\"type\\\":\\\"lobby_join\\\",\\\"lobby_id\\\":\\\"%s\\\"}}", g_lobbies[i].relay_id);
                pfn_relay_control(json);
                return h;
            }}
        }}
    }}
    typedef UINT64 (__fastcall *fn_t)(void*, void*, UINT64);
    return ((fn_t)g_real_mm_JoinLobby)(self, NULL, steamIDLobby);
}}

static void __fastcall vt_mm_LeaveLobby(void* self, void* edx, UINT64 steamIDLobby) {{
    (void)edx;
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        pfn_relay_control("{{\\\"type\\\":\\\"lobby_leave\\\"}}");
        g_my_lobby = 0;
        return;
    }}
    typedef void (__fastcall *fn_t)(void*, void*, UINT64);
    ((fn_t)g_real_mm_LeaveLobby)(self, NULL, steamIDLobby);
}}

static int __fastcall vt_mm_GetNumLobbyMembers(void* self, void* edx, UINT64 steamIDLobby) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) return g_lobbies[i].num_members;
    typedef int (__fastcall *fn_t)(void*, void*, UINT64);
    return ((fn_t)g_real_mm_GetNumLobbyMembers)(self, NULL, steamIDLobby);
}}

static UINT64 __fastcall vt_mm_GetLobbyMemberByIndex(void* self, void* edx, UINT64 steamIDLobby, int iMember) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby && iMember >= 0 && iMember < g_lobbies[i].num_members)
            return g_lobbies[i].members[iMember];
    typedef UINT64 (__fastcall *fn_t)(void*, void*, UINT64, int);
    return ((fn_t)g_real_mm_GetLobbyMemberByIndex)(self, NULL, steamIDLobby, iMember);
}}

static const char* __fastcall vt_mm_GetLobbyData(void* self, void* edx, UINT64 steamIDLobby, const char* pchKey) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            for (int j = 0; j < g_lobbies[i].num_data; j++)
                if (strcmp(g_lobbies[i].data[j].key, pchKey) == 0) return g_lobbies[i].data[j].value;
            return "";
        }}
    typedef const char* (__fastcall *fn_t)(void*, void*, UINT64, const char*);
    return ((fn_t)g_real_mm_GetLobbyData)(self, NULL, steamIDLobby, pchKey);
}}

static int __fastcall vt_mm_SetLobbyData(void* self, void* edx, UINT64 steamIDLobby, const char* pchKey, const char* pchValue) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            for (int j = 0; j < g_lobbies[i].num_data; j++)
                if (strcmp(g_lobbies[i].data[j].key, pchKey) == 0) {{ strncpy(g_lobbies[i].data[j].value, pchValue, 255); return 1; }}
            if (g_lobbies[i].num_data < MAX_LOBBY_DATA) {{
                strncpy(g_lobbies[i].data[g_lobbies[i].num_data].key, pchKey, 63);
                strncpy(g_lobbies[i].data[g_lobbies[i].num_data].value, pchValue, 255);
                g_lobbies[i].num_data++;
            }}
            return 1;
        }}
    typedef int (__fastcall *fn_t)(void*, void*, UINT64, const char*, const char*);
    return ((fn_t)g_real_mm_SetLobbyData)(self, NULL, steamIDLobby, pchKey, pchValue);
}}

static UINT64 __fastcall vt_mm_GetLobbyOwner(void* self, void* edx, UINT64 steamIDLobby) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) return g_lobbies[i].host_steam_id;
    typedef UINT64 (__fastcall *fn_t)(void*, void*, UINT64);
    return ((fn_t)g_real_mm_GetLobbyOwner)(self, NULL, steamIDLobby);
}}

static void* __fastcall wrapped_GetISteamMatchmaking(void* self, void* edx, int hUser, int hPipe, const char* ver) {{
    (void)edx;
    typedef void* (__fastcall *fn_t)(void*, void*, int, int, const char*);
    void* mm = ((fn_t)g_real_GetISteamMatchmaking)(self, NULL, hUser, hPipe, ver);
#endif
    if (mm) {{
        dlog("GetISteamMatchmaking(%s) = %p - patching vtable", ver, mm);
        void** vtable = *(void***)mm;
        DWORD old;
        if (VirtualProtect(vtable, 128 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
            if (!g_real_mm_RequestLobbyList)    g_real_mm_RequestLobbyList = vtable[4];
            if (!g_real_mm_GetLobbyByIndex)     g_real_mm_GetLobbyByIndex = vtable[12];
            if (!g_real_mm_CreateLobby)         g_real_mm_CreateLobby = vtable[13];
            if (!g_real_mm_JoinLobby)           g_real_mm_JoinLobby = vtable[14];
            if (!g_real_mm_LeaveLobby)          g_real_mm_LeaveLobby = vtable[15];
            if (!g_real_mm_GetNumLobbyMembers)  g_real_mm_GetNumLobbyMembers = vtable[17];
            if (!g_real_mm_GetLobbyMemberByIndex) g_real_mm_GetLobbyMemberByIndex = vtable[18];
            if (!g_real_mm_GetLobbyData)        g_real_mm_GetLobbyData = vtable[19];
            if (!g_real_mm_SetLobbyData)        g_real_mm_SetLobbyData = vtable[20];
            if (!g_real_mm_GetLobbyOwner)       g_real_mm_GetLobbyOwner = vtable[35];
            vtable[4]  = (void*)vt_mm_RequestLobbyList;
            vtable[12] = (void*)vt_mm_GetLobbyByIndex;
            vtable[13] = (void*)vt_mm_CreateLobby;
            vtable[14] = (void*)vt_mm_JoinLobby;
            vtable[15] = (void*)vt_mm_LeaveLobby;
            vtable[17] = (void*)vt_mm_GetNumLobbyMembers;
            vtable[18] = (void*)vt_mm_GetLobbyMemberByIndex;
            vtable[19] = (void*)vt_mm_GetLobbyData;
            vtable[20] = (void*)vt_mm_SetLobbyData;
            vtable[35] = (void*)vt_mm_GetLobbyOwner;
            VirtualProtect(vtable, 128 * sizeof(void*), old, &old);
            dlog("ISteamMatchmaking vtable patched (10 lobby hooks)");
        }}
    }}
    return mm;
}}

// ISteamClient vtable: slot 9 = GetISteamUtils
// ISteamUtils vtable: slot 9 = GetAppID, slot 11 = IsAPICallCompleted, slot 13 = GetAPICallResult
#ifdef _WIN64
static void* wrapped_GetISteamUtils(void* self, int hPipe, const char* ver) {{
    typedef void* (*fn_t)(void*, int, const char*);
    void* utils = ((fn_t)g_real_GetISteamUtils)(self, hPipe, ver);
#else
static void* __fastcall wrapped_GetISteamUtils(void* self, void* edx_unused, int hPipe, const char* ver) {{
    (void)edx_unused;
    typedef void* (__fastcall *fn_t)(void*, void*, int, const char*);
    void* utils = ((fn_t)g_real_GetISteamUtils)(self, NULL, hPipe, ver);
#endif
    if (utils) {{
        dlog("GetISteamUtils(%s) = %p - patching vtable", ver, utils);
        void** vtable = *(void***)utils;
        DWORD old;
        if (VirtualProtect(vtable, 64 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
            g_real_Utils_GetAppID = vtable[9];
            vtable[9] = (void*)wrapped_Utils_GetAppID;
            if (!g_real_Utils_IsAPICallCompleted) g_real_Utils_IsAPICallCompleted = vtable[11];
            if (!g_real_Utils_GetAPICallResult) g_real_Utils_GetAPICallResult = vtable[13];
            vtable[11] = (void*)vt_Utils_IsAPICallCompleted;
            vtable[13] = (void*)vt_Utils_GetAPICallResult;
            VirtualProtect(vtable, 64 * sizeof(void*), old, &old);
            dlog("ISteamUtils vtable patched: GetAppID + IsAPICallCompleted + GetAPICallResult");
        }}
    }}
    return utils;
}}

static void hook_steamclient_vtable(void* client) {{
    if (!client) return;
    void** vtable = *(void***)client;
    dlog("ISteamClient vtable at %p", vtable);

    // Skip if already hooked
    if (vtable[15] == (void*)wrapped_GetISteamApps) {{
        dlog("ISteamClient vtable already hooked, skipping");
        return;
    }}

    DWORD old;
    if (VirtualProtect(vtable, 64 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
        if (!g_real_GetISteamUser) g_real_GetISteamUser = vtable[5];
        vtable[5] = (void*)wrapped_GetISteamUser;
        if (!g_real_GetISteamFriends) g_real_GetISteamFriends = vtable[8];
        vtable[8] = (void*)wrapped_GetISteamFriends;
        if (!g_real_GetISteamApps) g_real_GetISteamApps = vtable[15];
        vtable[15] = (void*)wrapped_GetISteamApps;
        if (!g_real_GetISteamUtils) g_real_GetISteamUtils = vtable[9];
        vtable[9] = (void*)wrapped_GetISteamUtils;
        if (!g_real_GetISteamMatchmaking) g_real_GetISteamMatchmaking = vtable[10];
        vtable[10] = (void*)wrapped_GetISteamMatchmaking;
        if (!g_real_GetISteamNetworking) g_real_GetISteamNetworking = vtable[16];
        vtable[16] = (void*)wrapped_GetISteamNetworking;
        VirtualProtect(vtable, 64 * sizeof(void*), old, &old);
        dlog("Hooked ISteamClient: User(5) Friends(8) Apps(15) Utils(9) Matchmaking(10) Networking(16)");
    }}
}}

// ============ EXPORTED FORWARDERS ============

// Special CreateInterface that wraps the result
void* __cdecl fwd_CreateInterface(const char* name, int* returnCode) {{
    // Lazy-load real steamclient on first call
    load_real_steamclient_lazy();

    typedef void* (*fn_t)(const char*, int*);
    if (!g_sc_CreateInterface) {{ dlog("CreateInterface not resolved!"); if (returnCode) *returnCode = 1; return NULL; }}
    void* result = ((fn_t)g_sc_CreateInterface)(name, returnCode);
    dlog("CreateInterface('%s') -> %p", name, result);

    // Hook ISteamClient vtable for ownership bypass
    if (result && name && strstr(name, "SteamClient")) {{
        hook_steamclient_vtable(result);
    }}

    HMODULE sa = GetModuleHandleA(STEAMAPI_DLL);
    if (sa) hook_steam_api(sa);

    return result;
}}

// Generic forwarders for all other exports
{exports_code}

// ============ REGISTRY REDIRECT ============

static LONG WINAPI hk_RegQueryValueExA(HKEY hKey, LPCSTR name, LPDWORD res,
    LPDWORD type, LPBYTE data, LPDWORD cbData) {{
    // Unhook to call original
    if (g_regA_func) pmem(g_regA_func, g_regA_orig, HOOK_SIZE);
    LONG r = RegQueryValueExA(hKey, name, res, type, data, cbData);
    if (g_regA_func) ihook(g_regA_func, hk_RegQueryValueExA, g_regA_orig, &g_regA_func);

    if (r == ERROR_SUCCESS && name && _stricmp(name, REGKEY_STEAMCLIENT) == 0 && data) {{
        dlog("RegQuery " REGKEY_STEAMCLIENT " = '%s' (passthrough)", (char*)data);
    }}
    return r;
}}

static LONG WINAPI hk_RegQueryValueExW(HKEY hKey, LPCWSTR name, LPDWORD res,
    LPDWORD type, LPBYTE data, LPDWORD cbData) {{
    if (g_regW_func) pmem(g_regW_func, g_regW_orig, HOOK_SIZE);
    LONG r = RegQueryValueExW(hKey, name, res, type, data, cbData);
    if (g_regW_func) ihook(g_regW_func, hk_RegQueryValueExW, g_regW_orig, &g_regW_func);

    if (r == ERROR_SUCCESS && name && _wcsicmp(name, REGKEY_STEAMCLIENT_W) == 0 && data) {{
        dlog("RegQueryW " REGKEY_STEAMCLIENT " (passthrough)");
    }}
    return r;
}}

// ============ STEAM_API64.DLL HOOKS ============

static BYTE g_getappid_orig[HOOK_SIZE]; static BYTE* g_getappid_func = NULL;
static BYTE g_bissub_orig[HOOK_SIZE]; static BYTE* g_bissub_func = NULL;
static BYTE g_bissubapp_orig[HOOK_SIZE]; static BYTE* g_bissubapp_func = NULL;
static BYTE g_getpname_orig[HOOK_SIZE]; static BYTE* g_getpname_func = NULL;
static volatile LONG g_steam_api_hooked = 0;

static char g_persona_name[256] = "Player";
static volatile LONG g_persona_fetched = 0;

static unsigned int hooked_GetAppID(void* iface) {{
    dlog("GetAppID() -> %u", g_real_appid);
    return g_real_appid;
}}

static int hooked_BIsSubscribed(void* iface) {{ return 1; }}

static int hooked_BIsSubscribedApp(void* iface, unsigned int appID) {{
    return 1;
}}

static void try_fetch_persona_name(void) {{
    if (!g_real_sc) return;
    typedef void* (*CI_t)(const char*, int*);
    CI_t pCI = (CI_t)GetProcAddress(g_real_sc, "CreateInterface");
    if (!pCI) return;

    int rc = 0;
    void* client = pCI("SteamClient021", &rc);
    if (!client) client = pCI("SteamClient020", &rc);
    if (!client) return;

    void** cv = *(void***)client;
    typedef int (*CSP_t)(void*);
    typedef int (*CTGU_t)(void*, int);
    int pipe = ((CSP_t)cv[0])(client);
    if (!pipe) return;
    int user = ((CTGU_t)cv[2])(client, pipe);
    if (!user) return;

    typedef void* (*GISF_t)(void*, int, int, const char*);
    void* friends = ((GISF_t)cv[8])(client, user, pipe, "SteamFriends017");
    if (!friends) return;

    void** fv = *(void***)friends;
    typedef const char* (*GPN_t)(void*);
    const char* name = ((GPN_t)fv[1])(friends);
    if (name && (UINT_PTR)name > 0x10000 && name[0]) {{
        strncpy(g_persona_name, name, 255);
        g_persona_name[255] = 0;
        dlog("Persona: '%s'", g_persona_name);
    }}
}}

static const char* hooked_GetPersonaName(void* iface) {{
    // Forward to real Steam function
    if (g_getpname_func) {{
        pmem(g_getpname_func, g_getpname_orig, HOOK_SIZE);
        typedef const char* (*fn_t)(void*);
        const char* result = ((fn_t)g_getpname_func)(iface);
        ihook(g_getpname_func, hooked_GetPersonaName, g_getpname_orig, &g_getpname_func);
        if (result && (UINT_PTR)result > 0x10000 && result[0]) {{
            strncpy(g_persona_name, result, 255);
            g_persona_name[255] = 0;
            return g_persona_name;
        }}
    }}
    if (g_persona_name[0]) return g_persona_name;
    return "Player";
}}

// ============ LOCAL ACHIEVEMENTS/STATS STORAGE ============
// Stores achievements and stats locally per game in INI files
// Path: %PUBLIC%\\Documents\\OnlineFix\\<AppID>\\Stats\\

static char g_stats_dir[MAX_PATH] = {{0}};
static char g_ach_path[MAX_PATH] = {{0}};
static char g_stats_path[MAX_PATH] = {{0}};
static volatile LONG g_stats_loaded = 0;

static void init_stats_paths(void) {{
    if (g_stats_dir[0]) return;
    char public_dir[MAX_PATH];
    if (!GetEnvironmentVariableA("PUBLIC", public_dir, MAX_PATH))
        strcpy(public_dir, "C:\\Users\\Public");
    snprintf(g_stats_dir, MAX_PATH, "%s\\\\Documents\\\\OnlineFix\\\\%u\\\\Stats",
             public_dir, g_real_appid);
    // Create directory tree
    char tmp[MAX_PATH];
    snprintf(tmp, MAX_PATH, "%s\\\\Documents\\\\OnlineFix", public_dir);
    CreateDirectoryA(tmp, NULL);
    snprintf(tmp, MAX_PATH, "%s\\\\Documents\\\\OnlineFix\\\\%u", public_dir, g_real_appid);
    CreateDirectoryA(tmp, NULL);
    CreateDirectoryA(g_stats_dir, NULL);
    snprintf(g_ach_path, MAX_PATH, "%s\\\\achievements.ini", g_stats_dir);
    snprintf(g_stats_path, MAX_PATH, "%s\\\\stats.ini", g_stats_dir);
    dlog("Stats dir: %s", g_stats_dir);
}}

static BYTE g_setach_orig[HOOK_SIZE]; static BYTE* g_setach_func = NULL;
static BYTE g_clearach_orig[HOOK_SIZE]; static BYTE* g_clearach_func = NULL;
// g_storestats and g_reqstats removed: not hooked (let real Steam handle callbacks)
static BYTE g_getach_orig[HOOK_SIZE]; static BYTE* g_getach_func = NULL;
static BYTE g_setstat_orig[HOOK_SIZE]; static BYTE* g_setstat_func = NULL;
static BYTE g_getstat_orig[HOOK_SIZE]; static BYTE* g_getstat_func = NULL;
static BYTE g_setstatf_orig[HOOK_SIZE]; static BYTE* g_setstatf_func = NULL;
static BYTE g_getstatf_orig[HOOK_SIZE]; static BYTE* g_getstatf_func = NULL;
static BYTE g_getachname_orig[HOOK_SIZE]; static BYTE* g_getachname_func = NULL;
static BYTE g_getnumach_orig[HOOK_SIZE]; static BYTE* g_getnumach_func = NULL;
static BYTE g_getachdisplay_orig[HOOK_SIZE]; static BYTE* g_getachdisplay_func = NULL;
static BYTE g_getachachievedpct_orig[HOOK_SIZE]; static BYTE* g_getachachievedpct_func = NULL;
static BYTE g_indicateach_orig[HOOK_SIZE]; static BYTE* g_indicateach_func = NULL;

static int hooked_SetAchievement(void* iface, const char* name) {{
    init_stats_paths();
    if (!name) return 0;
    WritePrivateProfileStringA("Achievements", name, "1", g_ach_path);
    dlog("SetAchievement('%s') -> saved locally", name);
    return 1;
}}

static int hooked_ClearAchievement(void* iface, const char* name) {{
    init_stats_paths();
    if (!name) return 0;
    WritePrivateProfileStringA("Achievements", name, "0", g_ach_path);
    dlog("ClearAchievement('%s') -> cleared locally", name);
    return 1;
}}

// StoreStats: flush local INI then forward to real (not hooked - called from SetAchievement etc.)
static void flush_local_stats(void) {{
    if (g_stats_dir[0]) {{
        WritePrivateProfileStringA(NULL, NULL, NULL, g_ach_path);
        WritePrivateProfileStringA(NULL, NULL, NULL, g_stats_path);
    }}
}}

static int hooked_GetAchievement(void* iface, const char* name, int* achieved) {{
    init_stats_paths();
    if (!name) {{ if (achieved) *achieved = 0; return 1; }}
    int val = GetPrivateProfileIntA("Achievements", name, 0, g_ach_path);
    if (achieved) *achieved = val;
    dlog("GetAchievement('%s') -> %d (local)", name, val);
    return 1;
}}

static int hooked_SetStat(void* iface, const char* name, int value) {{
    init_stats_paths();
    if (!name) return 0;
    char buf[32];
    snprintf(buf, sizeof(buf), "%d", value);
    WritePrivateProfileStringA("StatsInt", name, buf, g_stats_path);
    dlog("SetStat('%s', %d) -> saved locally", name, value);
    return 1;
}}

static int hooked_GetStat(void* iface, const char* name, int* data) {{
    init_stats_paths();
    if (!name || !data) return 0;
    *data = GetPrivateProfileIntA("StatsInt", name, 0, g_stats_path);
    dlog("GetStat('%s') -> %d (local)", name, *data);
    return 1;
}}

static int hooked_SetStatFloat(void* iface, const char* name, float value) {{
    init_stats_paths();
    if (!name) return 0;
    char buf[64];
    snprintf(buf, sizeof(buf), "%f", (double)value);
    WritePrivateProfileStringA("StatsFloat", name, buf, g_stats_path);
    dlog("SetStatFloat('%s', %f) -> saved locally", name, (double)value);
    return 1;
}}

static int hooked_GetStatFloat(void* iface, const char* name, float* data) {{
    init_stats_paths();
    if (!name || !data) return 0;
    char buf[64] = {{0}};
    GetPrivateProfileStringA("StatsFloat", name, "0.0", buf, sizeof(buf), g_stats_path);
    *data = (float)atof(buf);
    dlog("GetStatFloat('%s') -> %f (local)", name, (double)*data);
    return 1;
}}

static int hooked_IndicateAchievementProgress(void* iface, const char* name,
        unsigned int cur, unsigned int max) {{
    init_stats_paths();
    dlog("IndicateAchievementProgress('%s', %u/%u)", name ? name : "null", cur, max);
    return 1;
}}

static int hooked_GetAchievementAchievedPercent(void* iface, const char* name, float* pct) {{
    if (pct) *pct = 50.0f;
    return 1;
}}

// Forward these to real Steam if available, else return safe defaults
static unsigned int hooked_GetNumAchievements(void* iface) {{
    if (g_getnumach_func) {{
        pmem(g_getnumach_func, g_getnumach_orig, HOOK_SIZE);
        typedef unsigned int (*fn_t)(void*);
        unsigned int r = ((fn_t)g_getnumach_func)(iface);
        ihook(g_getnumach_func, hooked_GetNumAchievements, g_getnumach_orig, &g_getnumach_func);
        dlog("GetNumAchievements() -> %u (forwarded)", r);
        return r;
    }}
    return 0;
}}

static const char* hooked_GetAchievementName(void* iface, unsigned int idx) {{
    if (g_getachname_func) {{
        pmem(g_getachname_func, g_getachname_orig, HOOK_SIZE);
        typedef const char* (*fn_t)(void*, unsigned int);
        const char* r = ((fn_t)g_getachname_func)(iface, idx);
        ihook(g_getachname_func, hooked_GetAchievementName, g_getachname_orig, &g_getachname_func);
        return r;
    }}
    return "";
}}

static const char* hooked_GetAchievementDisplayAttribute(void* iface,
        const char* name, const char* key) {{
    if (g_getachdisplay_func) {{
        pmem(g_getachdisplay_func, g_getachdisplay_orig, HOOK_SIZE);
        typedef const char* (*fn_t)(void*, const char*, const char*);
        const char* r = ((fn_t)g_getachdisplay_func)(iface, name, key);
        ihook(g_getachdisplay_func, hooked_GetAchievementDisplayAttribute,
              g_getachdisplay_orig, &g_getachdisplay_func);
        return r;
    }}
    return "";
}}

// Forward declaration
static void apply_fake_appid(void);

// Hook SteamAPI_RestartAppIfNecessary - block it
static BYTE g_restart_orig[HOOK_SIZE]; static BYTE* g_restart_func = NULL;
static int __cdecl hooked_RestartAppIfNecessary(unsigned int appId) {{
    dlog("SteamAPI_RestartAppIfNecessary(%u) - blocked", appId);
    // Switch to fake AppID now - game's own check has passed, SteamAPI_Init is next
    if (g_delay_fake_appid) apply_fake_appid();
    return 0;
}}

// ============ P2P NETWORKING HOOKS (flat API — fallback for small-stub DLLs) ============

// SendP2PPacket(ISteamNetworking* self, uint64 steamIDRemote, const void* pubData,
//               uint32 cubData, int eP2PSendType, int nChannel)
static BYTE g_sendp2p_orig[HOOK_SIZE]; static BYTE* g_sendp2p_func = NULL;
static int __cdecl hooked_SendP2PPacket(void* self, UINT64 steamIDRemote,
    const void* pubData, UINT32 cubData, int eP2PSendType, int nChannel)
{{
    if (pfn_relay_send && pfn_relay_connected && pfn_relay_connected()) {{
        int ok = pfn_relay_send(steamIDRemote, pubData, cubData, nChannel);
        dlog("SendP2PPacket(to=%llu, len=%u, ch=%d) -> relay: %s",
             steamIDRemote, cubData, nChannel, ok ? "ok" : "fail");
        return ok;
    }}
    // Fallback to original
    if (g_sendp2p_func) {{
        pmem(g_sendp2p_func, g_sendp2p_orig, HOOK_SIZE);
        typedef int (__cdecl *fn_t)(void*, UINT64, const void*, UINT32, int, int);
        int r = ((fn_t)g_sendp2p_func)(self, steamIDRemote, pubData, cubData, eP2PSendType, nChannel);
        ihook(g_sendp2p_func, hooked_SendP2PPacket, g_sendp2p_orig, &g_sendp2p_func);
        return r;
    }}
    return 0;
}}

// ReadP2PPacket(ISteamNetworking* self, void* pubDest, uint32 cubDest,
//               uint32* pcubMsgSize, uint64* psteamIDRemote, int nChannel)
static BYTE g_readp2p_orig[HOOK_SIZE]; static BYTE* g_readp2p_func = NULL;
static int __cdecl hooked_ReadP2PPacket(void* self, void* pubDest, UINT32 cubDest,
    UINT32* pcubMsgSize, UINT64* psteamIDRemote, int nChannel)
{{
    if (pfn_relay_recv && pfn_relay_connected && pfn_relay_connected()) {{
        UINT32 out_len = 0;
        UINT64 from_id = 0;
        int ok = pfn_relay_recv(nChannel, &from_id, pubDest, cubDest, &out_len);
        if (ok) {{
            if (pcubMsgSize) *pcubMsgSize = out_len;
            if (psteamIDRemote) *psteamIDRemote = from_id;
            dlog("ReadP2PPacket(ch=%d) -> from=%llu len=%u", nChannel, from_id, out_len);
        }}
        return ok;
    }}
    if (g_readp2p_func) {{
        pmem(g_readp2p_func, g_readp2p_orig, HOOK_SIZE);
        typedef int (__cdecl *fn_t)(void*, void*, UINT32, UINT32*, UINT64*, int);
        int r = ((fn_t)g_readp2p_func)(self, pubDest, cubDest, pcubMsgSize, psteamIDRemote, nChannel);
        ihook(g_readp2p_func, hooked_ReadP2PPacket, g_readp2p_orig, &g_readp2p_func);
        return r;
    }}
    return 0;
}}

// IsP2PPacketAvailable(ISteamNetworking* self, uint32* pcubMsgSize, int nChannel)
static BYTE g_isp2p_orig[HOOK_SIZE]; static BYTE* g_isp2p_func = NULL;
static int __cdecl hooked_IsP2PPacketAvailable(void* self, UINT32* pcubMsgSize, int nChannel)
{{
    if (pfn_relay_available && pfn_relay_connected && pfn_relay_connected()) {{
        return pfn_relay_available(nChannel, pcubMsgSize);
    }}
    if (g_isp2p_func) {{
        pmem(g_isp2p_func, g_isp2p_orig, HOOK_SIZE);
        typedef int (__cdecl *fn_t)(void*, UINT32*, int);
        int r = ((fn_t)g_isp2p_func)(self, pcubMsgSize, nChannel);
        ihook(g_isp2p_func, hooked_IsP2PPacketAvailable, g_isp2p_orig, &g_isp2p_func);
        return r;
    }}
    return 0;
}}

// AcceptP2PSessionWithUser(ISteamNetworking* self, uint64 steamIDRemote)
static BYTE g_acceptp2p_orig[HOOK_SIZE]; static BYTE* g_acceptp2p_func = NULL;
static int __cdecl hooked_AcceptP2PSessionWithUser(void* self, UINT64 steamIDRemote)
{{
    dlog("AcceptP2PSessionWithUser(%llu) -> true (auto-accept)", steamIDRemote);
    return 1;
}}

// GetP2PSessionState(ISteamNetworking* self, uint64 steamIDRemote, void* pConnectionState)
static BYTE g_getp2pstate_orig[HOOK_SIZE]; static BYTE* g_getp2pstate_func = NULL;
static int __cdecl hooked_GetP2PSessionState(void* self, UINT64 steamIDRemote, void* pConnectionState)
{{
    if (pfn_relay_connected && pfn_relay_connected()) {{
        // Fake a connected P2P session state
        // P2PSessionState_t: bConnectionActive, bConnecting, eP2PSessionError, bUsingRelay,
        //                    nBytesQueuedForSend, nPacketsQueuedForSend, nRemoteIP, nRemotePort
        if (pConnectionState) {{
            memset(pConnectionState, 0, 32);
            *(BYTE*)pConnectionState = 1; // bConnectionActive = true
            *((BYTE*)pConnectionState + 4) = 1; // bUsingRelay = true
        }}
        return 1;
    }}
    if (g_getp2pstate_func) {{
        pmem(g_getp2pstate_func, g_getp2pstate_orig, HOOK_SIZE);
        typedef int (__cdecl *fn_t)(void*, UINT64, void*);
        int r = ((fn_t)g_getp2pstate_func)(self, steamIDRemote, pConnectionState);
        ihook(g_getp2pstate_func, hooked_GetP2PSessionState, g_getp2pstate_orig, &g_getp2pstate_func);
        return r;
    }}
    return 0;
}}

// AllowP2PPacketRelay(ISteamNetworking* self, bool bAllow)
static BYTE g_allowp2p_orig[HOOK_SIZE]; static BYTE* g_allowp2p_func = NULL;
static int __cdecl hooked_AllowP2PPacketRelay(void* self, int bAllow)
{{
    dlog("AllowP2PPacketRelay(%d) -> true", bAllow);
    return 1;
}}

static int is_proxy_mode(void) {{
    char dir[MAX_PATH];
    strcpy(dir, g_our_path);
    char* sl = strrchr(dir, '\\\\');
    if (sl) *sl = 0;
    char path[MAX_PATH];
    // Check for steam_api64_o.dll or steam_api64.of (proxy mode renames)
    const char* suffixes[] = {{ "_o.dll", ".of" }};
    for (int i = 0; i < 2; i++) {{
        snprintf(path, MAX_PATH, "%s\\\\" STEAMAPI_DLL_BASE "%s", dir, suffixes[i]);
        if (GetFileAttributesA(path) != INVALID_FILE_ATTRIBUTES) return 1;
    }}
    return 0;
}}

// ============ SteamAPI_RegisterCallResult / RunCallbacks hooks ============
static BYTE g_regcr_orig[HOOK_SIZE]; static BYTE* g_regcr_func = NULL;
static BYTE g_runcb_orig[HOOK_SIZE]; static BYTE* g_runcb_func = NULL;

// CCallbackBase vtable slot 1: Run(void* pvParam, bool bIOFailure, SteamAPICall_t hSteamAPICall)
typedef void (__fastcall *fn_CCallbackBase_Run2)(void* self, void* pvParam, int bIOFailure, UINT64 hSteamAPICall);

static void __cdecl hooked_RegisterCallResult(void* pCallback, UINT64 hAPICall) {{
    FakeCall* fc = find_fake_call(hAPICall);
    if (fc) {{
        fc->callback_obj = pCallback;
        dlog("RegisterCallResult: fake call %llu -> callback %p", hAPICall, pCallback);
        return;
    }}
    typedef void (__cdecl *fn_t)(void*, UINT64);
    fn_t orig = (fn_t)(g_regcr_func + HOOK_SIZE);
    // Reconstruct original function: copy original bytes then jump
    // Actually, use the standard trampoline approach
    pmem(g_regcr_func, g_regcr_orig, HOOK_SIZE);
    ((fn_t)g_regcr_func)(pCallback, hAPICall);
    ihook(g_regcr_func, hooked_RegisterCallResult, g_regcr_orig, &g_regcr_func);
}}

static void dispatch_fake_callbacks(void) {{
    process_relay_control();
    mm_init();
    EnterCriticalSection(&g_mm_cs);
    for (int i = 0; i < MAX_FAKE_CALLS; i++) {{
        if (g_fake_calls[i].used && g_fake_calls[i].ready && g_fake_calls[i].callback_obj) {{
            void* cb = g_fake_calls[i].callback_obj;
            void** vtable = *(void***)cb;
            fn_CCallbackBase_Run2 run2 = (fn_CCallbackBase_Run2)vtable[1];
            UINT64 handle = g_fake_calls[i].handle;
            int cb_id = g_fake_calls[i].callback_id;
            BYTE result_copy[64];
            int result_sz = g_fake_calls[i].result_size;
            memcpy(result_copy, g_fake_calls[i].result, result_sz);
            g_fake_calls[i].used = 0;
            g_fake_calls[i].callback_obj = NULL;
            LeaveCriticalSection(&g_mm_cs);
            dlog("Dispatching fake callback: call=%llu cb_id=%d obj=%p", handle, cb_id, cb);
            run2(cb, result_copy, 0, handle);
            EnterCriticalSection(&g_mm_cs);
        }}
    }}
    LeaveCriticalSection(&g_mm_cs);
}}

static volatile LONG g_runcb_count = 0;
static void __cdecl hooked_RunCallbacks(void) {{
    LONG c = InterlockedIncrement(&g_runcb_count);
    if (c <= 3 || (c % 300) == 0) dlog("RunCallbacks tick #%ld", c);
    dispatch_fake_callbacks();
    typedef void (__cdecl *fn_t)(void);
    pmem(g_runcb_func, g_runcb_orig, HOOK_SIZE);
    ((fn_t)g_runcb_func)();
    ihook(g_runcb_func, hooked_RunCallbacks, g_runcb_orig, &g_runcb_func);
}}

// ============ ManualDispatch hooks (Steamworks.NET uses this) ============
#pragma pack(push, 1)
typedef struct {{
    INT32 m_hSteamUser;
    int   m_iCallback;
    BYTE* m_pubParam;
    int   m_cubParam;
}} CallbackMsg_t;

typedef struct {{
    UINT64 m_hAsyncCall;
    int    m_iCallback;
    UINT32 m_cubParam;
}} SteamAPICallCompleted_t;
#pragma pack(pop)

#define k_iSteamAPICallCompleted 703

static BYTE g_mdrf_orig[HOOK_SIZE]; static BYTE* g_mdrf_func = NULL;
static BYTE g_mdgn_orig[HOOK_SIZE]; static BYTE* g_mdgn_func = NULL;
static BYTE g_mdga_orig[HOOK_SIZE]; static BYTE* g_mdga_func = NULL;

static volatile LONG g_mdrf_count = 0;
static int g_pending_fake_idx = -1;

static void __cdecl hooked_ManualDispatch_RunFrame(INT32 hSteamPipe) {{
    LONG c = InterlockedIncrement(&g_mdrf_count);
    if (c <= 3 || (c % 300) == 0) dlog("ManualDispatch_RunFrame tick #%ld pipe=%d", c, hSteamPipe);
    process_relay_control();
    typedef void (__cdecl *fn_t)(INT32);
    pmem(g_mdrf_func, g_mdrf_orig, HOOK_SIZE);
    ((fn_t)g_mdrf_func)(hSteamPipe);
    ihook(g_mdrf_func, hooked_ManualDispatch_RunFrame, g_mdrf_orig, &g_mdrf_func);
}}

static SteamAPICallCompleted_t g_inject_completed;
static int g_injecting_fake = 0;

static int __cdecl hooked_ManualDispatch_GetNextCallback(INT32 hSteamPipe, CallbackMsg_t* pCallbackMsg) {{
    typedef int (__cdecl *fn_t)(INT32, CallbackMsg_t*);
    pmem(g_mdgn_func, g_mdgn_orig, HOOK_SIZE);
    int r = ((fn_t)g_mdgn_func)(hSteamPipe, pCallbackMsg);
    ihook(g_mdgn_func, hooked_ManualDispatch_GetNextCallback, g_mdgn_orig, &g_mdgn_func);
    if (r) return r;
    // Real queue empty - inject our fake callback if one is ready
    mm_init();
    EnterCriticalSection(&g_mm_cs);
    for (int i = 0; i < MAX_FAKE_CALLS; i++) {{
        if (g_fake_calls[i].used && g_fake_calls[i].ready) {{
            g_inject_completed.m_hAsyncCall = g_fake_calls[i].handle;
            g_inject_completed.m_iCallback = g_fake_calls[i].callback_id;
            g_inject_completed.m_cubParam = (UINT32)g_fake_calls[i].result_size;
            g_pending_fake_idx = i;
            g_injecting_fake = 1;
            LeaveCriticalSection(&g_mm_cs);
            pCallbackMsg->m_hSteamUser = 0;
            pCallbackMsg->m_iCallback = k_iSteamAPICallCompleted;
            pCallbackMsg->m_pubParam = (BYTE*)&g_inject_completed;
            pCallbackMsg->m_cubParam = sizeof(SteamAPICallCompleted_t);
            dlog("Injecting fake SteamAPICallCompleted: call=%llu cb_id=%d size=%d",
                g_inject_completed.m_hAsyncCall, g_inject_completed.m_iCallback, g_inject_completed.m_cubParam);
            return 1;
        }}
    }}
    LeaveCriticalSection(&g_mm_cs);
    return 0;
}}

static BYTE g_mdfl_orig[HOOK_SIZE]; static BYTE* g_mdfl_func = NULL;
static void __cdecl hooked_ManualDispatch_FreeLastCallback(INT32 hSteamPipe) {{
    if (g_injecting_fake) {{
        g_injecting_fake = 0;
        return;
    }}
    typedef void (__cdecl *fn_t)(INT32);
    pmem(g_mdfl_func, g_mdfl_orig, HOOK_SIZE);
    ((fn_t)g_mdfl_func)(hSteamPipe);
    ihook(g_mdfl_func, hooked_ManualDispatch_FreeLastCallback, g_mdfl_orig, &g_mdfl_func);
}}

static int __cdecl hooked_ManualDispatch_GetAPICallResult(INT32 hSteamPipe, UINT64 hSteamAPICall,
    void* pCallback, int cubCallback, int iCallbackExpected, int* pbFailed) {{
    // Check if this is our fake call
    mm_init();
    EnterCriticalSection(&g_mm_cs);
    for (int i = 0; i < MAX_FAKE_CALLS; i++) {{
        if (g_fake_calls[i].used && g_fake_calls[i].handle == hSteamAPICall && g_fake_calls[i].ready) {{
            int sz = g_fake_calls[i].result_size;
            if (sz > cubCallback) sz = cubCallback;
            memcpy(pCallback, g_fake_calls[i].result, sz);
            if (pbFailed) *pbFailed = 0;
            g_fake_calls[i].used = 0;
            g_injecting_fake = 0;
            g_pending_fake_idx = -1;
            LeaveCriticalSection(&g_mm_cs);
            dlog("GetAPICallResult: delivered fake call=%llu cb_id=%d size=%d", hSteamAPICall, iCallbackExpected, sz);
            return 1;
        }}
    }}
    LeaveCriticalSection(&g_mm_cs);
    typedef int (__cdecl *fn_t)(INT32, UINT64, void*, int, int, int*);
    pmem(g_mdga_func, g_mdga_orig, HOOK_SIZE);
    int r = ((fn_t)g_mdga_func)(hSteamPipe, hSteamAPICall, pCallback, cubCallback, iCallbackExpected, pbFailed);
    ihook(g_mdga_func, hooked_ManualDispatch_GetAPICallResult, g_mdga_orig, &g_mdga_func);
    return r;
}}

static void hook_steam_api(HMODULE steam_api) {{
    if (InterlockedCompareExchange(&g_steam_api_hooked, 1, 0) != 0) return;

    if (is_proxy_mode()) {{
        dlog("Proxy mode detected - skipping steam_api inline hooks (proxy handles them)");
        init_stats_paths();
        dlog("Local achievement/stats hooks skipped in proxy mode (storage in %s)", g_stats_dir);
        return;
    }}

    dlog("Hooking steam_api at %p (hook mode)", steam_api);
    BYTE* fn;
    int hooked = 0, skipped = 0;

#define TRY_HOOK(export_name, hook_fn, orig_buf, func_ptr, label) \\
    fn = (BYTE*)GetProcAddress(steam_api, export_name); \\
    if (fn) {{ \\
        if (fn_size_ok(fn, HOOK_SIZE)) {{ \\
            ihook(fn, hook_fn, orig_buf, &func_ptr); \\
            dlog("Hooked %s", label); hooked++; \\
        }} else {{ \\
            dlog("SKIPPED %s (function too small for %d-byte hook)", label, HOOK_SIZE); skipped++; \\
        }} \\
    }}

    TRY_HOOK("SteamAPI_RestartAppIfNecessary", hooked_RestartAppIfNecessary, g_restart_orig, g_restart_func, "RestartAppIfNecessary")
    TRY_HOOK("SteamAPI_ISteamUtils_GetAppID", hooked_GetAppID, g_getappid_orig, g_getappid_func, "GetAppID")
    TRY_HOOK("SteamAPI_ISteamApps_BIsSubscribed", hooked_BIsSubscribed, g_bissub_orig, g_bissub_func, "BIsSubscribed")
    TRY_HOOK("SteamAPI_ISteamApps_BIsSubscribedApp", hooked_BIsSubscribedApp, g_bissubapp_orig, g_bissubapp_func, "BIsSubscribedApp")
    TRY_HOOK("SteamAPI_ISteamFriends_GetPersonaName", hooked_GetPersonaName, g_getpname_orig, g_getpname_func, "GetPersonaName")

    init_stats_paths();
    TRY_HOOK("SteamAPI_ISteamUserStats_SetAchievement", hooked_SetAchievement, g_setach_orig, g_setach_func, "SetAchievement (local)")
    TRY_HOOK("SteamAPI_ISteamUserStats_ClearAchievement", hooked_ClearAchievement, g_clearach_orig, g_clearach_func, "ClearAchievement (local)")
    TRY_HOOK("SteamAPI_ISteamUserStats_GetAchievement", hooked_GetAchievement, g_getach_orig, g_getach_func, "GetAchievement (local)")
    TRY_HOOK("SteamAPI_ISteamUserStats_SetStatInt32", hooked_SetStat, g_setstat_orig, g_setstat_func, "SetStatInt32 (local)")
    TRY_HOOK("SteamAPI_ISteamUserStats_GetStatInt32", hooked_GetStat, g_getstat_orig, g_getstat_func, "GetStatInt32 (local)")
    TRY_HOOK("SteamAPI_ISteamUserStats_SetStatFloat", hooked_SetStatFloat, g_setstatf_orig, g_setstatf_func, "SetStatFloat (local)")
    TRY_HOOK("SteamAPI_ISteamUserStats_GetStatFloat", hooked_GetStatFloat, g_getstatf_orig, g_getstatf_func, "GetStatFloat (local)")
    TRY_HOOK("SteamAPI_ISteamUserStats_GetNumAchievements", hooked_GetNumAchievements, g_getnumach_orig, g_getnumach_func, "GetNumAchievements")
    TRY_HOOK("SteamAPI_ISteamUserStats_GetAchievementName", hooked_GetAchievementName, g_getachname_orig, g_getachname_func, "GetAchievementName")
    TRY_HOOK("SteamAPI_ISteamUserStats_GetAchievementDisplayAttribute", hooked_GetAchievementDisplayAttribute, g_getachdisplay_orig, g_getachdisplay_func, "GetAchievementDisplayAttribute")
    TRY_HOOK("SteamAPI_ISteamUserStats_IndicateAchievementProgress", hooked_IndicateAchievementProgress, g_indicateach_orig, g_indicateach_func, "IndicateAchievementProgress")
    TRY_HOOK("SteamAPI_ISteamUserStats_GetAchievementAchievedPercent", hooked_GetAchievementAchievedPercent, g_getachachievedpct_orig, g_getachachievedpct_func, "GetAchievementAchievedPercent")

    // P2P networking hooks (relay multiplayer)
    TRY_HOOK("SteamAPI_ISteamNetworking_SendP2PPacket", hooked_SendP2PPacket, g_sendp2p_orig, g_sendp2p_func, "SendP2PPacket")
    TRY_HOOK("SteamAPI_ISteamNetworking_ReadP2PPacket", hooked_ReadP2PPacket, g_readp2p_orig, g_readp2p_func, "ReadP2PPacket")
    TRY_HOOK("SteamAPI_ISteamNetworking_IsP2PPacketAvailable", hooked_IsP2PPacketAvailable, g_isp2p_orig, g_isp2p_func, "IsP2PPacketAvailable")
    TRY_HOOK("SteamAPI_ISteamNetworking_AcceptP2PSessionWithUser", hooked_AcceptP2PSessionWithUser, g_acceptp2p_orig, g_acceptp2p_func, "AcceptP2PSessionWithUser")
    TRY_HOOK("SteamAPI_ISteamNetworking_GetP2PSessionState", hooked_GetP2PSessionState, g_getp2pstate_orig, g_getp2pstate_func, "GetP2PSessionState")
    TRY_HOOK("SteamAPI_ISteamNetworking_AllowP2PPacketRelay", hooked_AllowP2PPacketRelay, g_allowp2p_orig, g_allowp2p_func, "AllowP2PPacketRelay")

    // Callback dispatch hooks (needed for lobby callback delivery)
    TRY_HOOK("SteamAPI_RegisterCallResult", hooked_RegisterCallResult, g_regcr_orig, g_regcr_func, "RegisterCallResult")
    TRY_HOOK("SteamAPI_RunCallbacks", hooked_RunCallbacks, g_runcb_orig, g_runcb_func, "RunCallbacks")

    // ManualDispatch hooks (Steamworks.NET uses this instead of RunCallbacks)
    TRY_HOOK("SteamAPI_ManualDispatch_RunFrame", hooked_ManualDispatch_RunFrame, g_mdrf_orig, g_mdrf_func, "ManualDispatch_RunFrame")
    TRY_HOOK("SteamAPI_ManualDispatch_GetNextCallback", hooked_ManualDispatch_GetNextCallback, g_mdgn_orig, g_mdgn_func, "ManualDispatch_GetNextCallback")
    TRY_HOOK("SteamAPI_ManualDispatch_GetAPICallResult", hooked_ManualDispatch_GetAPICallResult, g_mdga_orig, g_mdga_func, "ManualDispatch_GetAPICallResult")
    TRY_HOOK("SteamAPI_ManualDispatch_FreeLastCallback", hooked_ManualDispatch_FreeLastCallback, g_mdfl_orig, g_mdfl_func, "ManualDispatch_FreeLastCallback")

#undef TRY_HOOK
    dlog("Hook mode: %d hooked, %d skipped (too small). Stats dir: %s", hooked, skipped, g_stats_dir);
}}

// Hook Steam_TerminateGameConnection in steamclient64.dll (crashes on DNS lookup during shutdown)
static BYTE g_tgc_orig[HOOK_SIZE]; static BYTE* g_tgc_func = NULL;
static void __cdecl hk_Steam_TerminateGameConnection(unsigned int gameIPAddress, unsigned short gamePort) {{
    dlog("Steam_TerminateGameConnection(%u, %u) - BLOCKED (prevents DNS crash)", gameIPAddress, gamePort);
}}

// Switch env to fake AppID (480) right before Steam uses it
static void apply_fake_appid(void) {{
    if (g_fake_appid_applied) return;
    g_fake_appid_applied = TRUE;
    char appid_str[32];
    snprintf(appid_str, sizeof(appid_str), "%u", g_fake_appid);
    SetEnvironmentVariableA("SteamAppId", appid_str);
    SetEnvironmentVariableA("SteamGameId", appid_str);
    SetEnvironmentVariableA("SteamOverlayGameId", appid_str);
    dlog("Delayed AppID switch: now SteamAppId=%s", appid_str);
}}

// Hook CreateInterface in the real steamclient64.dll
static BYTE g_ci_orig[HOOK_SIZE]; static BYTE* g_ci_func = NULL;
static volatile LONG g_ci_hooked = 0;

static void* __cdecl hk_real_CreateInterface(const char* name, int* returnCode) {{
    if (g_ci_func) pmem(g_ci_func, g_ci_orig, HOOK_SIZE);
    typedef void* (__cdecl *fn_t)(const char*, int*);
    void* result = ((fn_t)g_ci_func)(name, returnCode);
    if (g_ci_func) ihook(g_ci_func, hk_real_CreateInterface, g_ci_orig, &g_ci_func);

    dlog("steamclient CreateInterface('%s') -> %p", name, result);
    if (result && name && strstr(name, "SteamClient")) {{
        hook_steamclient_vtable(result);
    }}
    HMODULE sa = GetModuleHandleA(STEAMAPI_DLL);
    if (sa) hook_steam_api(sa);
    return result;
}}

static void hook_steamclient_ci(HMODULE sc) {{
    if (InterlockedCompareExchange(&g_ci_hooked, 1, 0) != 0) return;
    // Switch to fake AppID now (before Steam reads it)
    if (g_delay_fake_appid) apply_fake_appid();
    BYTE* fn = (BYTE*)GetProcAddress(sc, "CreateInterface");
    if (fn) {{
        ihook(fn, hk_real_CreateInterface, g_ci_orig, &g_ci_func);
        dlog("Hooked steamclient64.dll CreateInterface at %p", fn);
    }}
    // Block Steam_TerminateGameConnection (crashes in gethostbyname->strncpy on shutdown)
    fn = (BYTE*)GetProcAddress(sc, "Steam_TerminateGameConnection");
    if (fn) {{
        ihook(fn, hk_Steam_TerminateGameConnection, g_tgc_orig, &g_tgc_func);
        dlog("Hooked steamclient64.dll Steam_TerminateGameConnection at %p (crash prevention)", fn);
    }}
    // Also store for lazy loading
    g_real_sc = sc;
}}

// LoadLibrary hooks
static HINSTANCE g_our_hmodule = NULL;

static const char* basename_a(const char* path) {{
    if (!path) return NULL;
    const char* n = strrchr(path, '\\\\');
    if (!n) n = strrchr(path, '/');
    return n ? n + 1 : path;
}}

static const wchar_t* basename_w(const wchar_t* path) {{
    if (!path) return NULL;
    const wchar_t* n = wcsrchr(path, L'\\\\');
    if (!n) n = wcsrchr(path, L'/');
    return n ? n + 1 : path;
}}

static int is_steamclient(const char* path) {{
    return path && _stricmp(basename_a(path), STEAMCLIENT_DLL) == 0;
}}
static int is_steamclient_w(const wchar_t* path) {{
    return path && _wcsicmp(basename_w(path), L"" STEAMCLIENT_DLL) == 0;
}}
static int is_steam_api(const char* path) {{
    return path && _stricmp(basename_a(path), STEAMAPI_DLL) == 0;
}}
static int is_steam_api_w(const wchar_t* path) {{
    return path && _wcsicmp(basename_w(path), L"" STEAMAPI_DLL) == 0;
}}

static void hook_steamclient_ci(HMODULE sc);

// Try to find steam_api DLL in common Unity plugin paths
static HMODULE try_load_steam_api_fallback(void) {{
    char dir[MAX_PATH];
    GetModuleFileNameA(NULL, dir, MAX_PATH);
    char* sl = strrchr(dir, '\\\\');
    if (sl) *sl = 0;

    // Try game root first
    char path[MAX_PATH];
    snprintf(path, MAX_PATH, "%s\\\\" STEAMAPI_DLL, dir);
    HMODULE r = LoadLibraryA(path);
    if (r) {{ dlog("Fallback loaded %s from game root", STEAMAPI_DLL); return r; }}

    // Try Unity Plugins/x86_64 (x64) or Plugins/x86 (x86)
    // Find *_Data directory
    WIN32_FIND_DATAA fd;
    char pattern[MAX_PATH];
    snprintf(pattern, MAX_PATH, "%s\\\\*_Data", dir);
    HANDLE hFind = FindFirstFileA(pattern, &fd);
    if (hFind != INVALID_HANDLE_VALUE) {{
#ifdef _WIN64
        snprintf(path, MAX_PATH, "%s\\\\%s\\\\Plugins\\\\x86_64\\\\" STEAMAPI_DLL, dir, fd.cFileName);
#else
        snprintf(path, MAX_PATH, "%s\\\\%s\\\\Plugins\\\\x86\\\\" STEAMAPI_DLL, dir, fd.cFileName);
#endif
        FindClose(hFind);
        r = LoadLibraryA(path);
        if (r) {{ dlog("Fallback loaded %s from Unity Plugins", STEAMAPI_DLL); return r; }}
    }}

    return NULL;
}}

static HMODULE WINAPI hk_LoadLibraryA(LPCSTR lpFileName) {{
    // Log steam-related loads
    if (lpFileName && (strstr(lpFileName, "steam") || strstr(lpFileName, "Steam")))
        dlog("LoadLibraryA: '%s'", lpFileName);
    if (g_loadA_func) pmem(g_loadA_func, g_loadA_orig, HOOK_SIZE);
    HMODULE r = LoadLibraryA(lpFileName);
    // Fallback: if steam_api DLL not found, search common paths
    if (!r && lpFileName && is_steam_api(lpFileName)) {{
        dlog("LoadLibraryA: %s not found, trying fallback paths", lpFileName);
        r = try_load_steam_api_fallback();
    }}
    if (g_loadA_func) ihook(g_loadA_func, hk_LoadLibraryA, g_loadA_orig, &g_loadA_func);
    if (r && is_steam_api(lpFileName)) hook_steam_api(r);
    // Check if steam_api loaded as an import dependency of whatever we just loaded
    if (r && !g_steam_api_hooked) {{
        HMODULE sa = GetModuleHandleA(STEAMAPI_DLL);
        if (sa) {{ dlog("LoadLibraryA: %s pulled in %s", lpFileName, STEAMAPI_DLL); hook_steam_api(sa); }}
    }}
    if (r && is_steamclient(lpFileName)) {{
        dlog("steamclient64.dll loaded at %p (passthrough)", r);
        g_real_sc = r;
        hook_steamclient_ci(r);
    }}
    // Fallback: check if steamclient appeared (might be loaded by another thread)
    if (g_delay_fake_appid && !g_fake_appid_applied) {{
        HMODULE sc = GetModuleHandleA(STEAMCLIENT_DLL);
        if (sc && !g_real_sc) {{
            dlog("steamclient64.dll detected at %p (missed load)", sc);
            g_real_sc = sc;
            hook_steamclient_ci(sc);
        }}
    }}
    return r;
}}

static HMODULE WINAPI hk_LoadLibraryW(LPCWSTR lpFileName) {{
    if (lpFileName) {{
        char narrow[512];
        WideCharToMultiByte(CP_ACP, 0, lpFileName, -1, narrow, sizeof(narrow), NULL, NULL);
        if (strstr(narrow, "steam") || strstr(narrow, "Steam") || strstr(narrow, "godot"))
            dlog("LoadLibraryW: '%s'", narrow);
    }}
    if (g_loadW_func) pmem(g_loadW_func, g_loadW_orig, HOOK_SIZE);
    HMODULE r = LoadLibraryW(lpFileName);
    // Fallback: if steam_api DLL not found, search common paths
    if (!r && lpFileName && is_steam_api_w(lpFileName)) {{
        dlog("LoadLibraryW: %S not found, trying fallback paths", lpFileName);
        r = try_load_steam_api_fallback();
    }}
    if (g_loadW_func) ihook(g_loadW_func, hk_LoadLibraryW, g_loadW_orig, &g_loadW_func);
    if (r && is_steam_api_w(lpFileName)) hook_steam_api(r);
    if (r && !g_steam_api_hooked) {{
        HMODULE sa = GetModuleHandleA(STEAMAPI_DLL);
        if (sa) {{ dlog("LoadLibraryW: dep-check found %s!", STEAMAPI_DLL); hook_steam_api(sa); }}
    }}
    if (!r && lpFileName) {{
        char narrow[512];
        WideCharToMultiByte(CP_ACP, 0, lpFileName, -1, narrow, sizeof(narrow), NULL, NULL);
        if (strstr(narrow, "steam") || strstr(narrow, "Steam") || strstr(narrow, "godot"))
            dlog("LoadLibraryW FAILED: '%s' err=%lu", narrow, GetLastError());
    }}
    if (r && is_steamclient_w(lpFileName)) {{
        dlog("steamclient64.dll loaded at %p (passthrough W)", r);
        g_real_sc = r;
        hook_steamclient_ci(r);
    }}
    return r;
}}

static HMODULE WINAPI hk_LoadLibraryExW(LPCWSTR lpFileName, HANDLE hFile, DWORD dwFlags) {{
    if (lpFileName && !(dwFlags & (LOAD_LIBRARY_AS_DATAFILE | LOAD_LIBRARY_AS_IMAGE_RESOURCE))) {{
        char narrow[512];
        WideCharToMultiByte(CP_ACP, 0, lpFileName, -1, narrow, sizeof(narrow), NULL, NULL);
        if (strstr(narrow, "steam") || strstr(narrow, "Steam") || strstr(narrow, "godot"))
            dlog("LoadLibraryExW: '%s' flags=0x%lx", narrow, dwFlags);
    }}
    if (g_loadExW_func) pmem(g_loadExW_func, g_loadExW_orig, HOOK_SIZE);
    HMODULE r = LoadLibraryExW(lpFileName, hFile, dwFlags);
    // Fallback: if steam_api DLL not found and normal load (not datafile/resource), search common paths
    if (!r && lpFileName && !(dwFlags & (LOAD_LIBRARY_AS_DATAFILE | LOAD_LIBRARY_AS_IMAGE_RESOURCE))
        && is_steam_api_w(lpFileName)) {{
        dlog("LoadLibraryExW: %S not found, trying fallback paths", lpFileName);
        r = try_load_steam_api_fallback();
    }}
    if (g_loadExW_func) ihook(g_loadExW_func, hk_LoadLibraryExW, g_loadExW_orig, &g_loadExW_func);
    if (r && !(dwFlags & (LOAD_LIBRARY_AS_DATAFILE | LOAD_LIBRARY_AS_IMAGE_RESOURCE))) {{
        if (is_steam_api_w(lpFileName)) hook_steam_api(r);
        if (!g_steam_api_hooked) {{
            HMODULE sa = GetModuleHandleA(STEAMAPI_DLL);
            if (sa) hook_steam_api(sa);
        }}
        if (is_steamclient_w(lpFileName)) {{
            dlog("steamclient64.dll loaded at %p (passthrough ExW)", r);
            g_real_sc = r;
            hook_steamclient_ci(r);
        }}
    }}
    return r;
}}

void OnlineFix(void) {{ }}

// ShellExecuteA/W forwards - reference OnlineFix64.dll exports these
typedef HINSTANCE (WINAPI *ShellExecuteA_t)(HWND, LPCSTR, LPCSTR, LPCSTR, LPCSTR, INT);
typedef HINSTANCE (WINAPI *ShellExecuteW_t)(HWND, LPCWSTR, LPCWSTR, LPCWSTR, LPCWSTR, INT);
static ShellExecuteA_t g_real_ShellExecuteA = NULL;
static ShellExecuteW_t g_real_ShellExecuteW = NULL;

static void resolve_shell32(void) {{
    HMODULE shell32 = LoadLibraryA("shell32.dll");
    if (shell32) {{
        g_real_ShellExecuteA = (ShellExecuteA_t)GetProcAddress(shell32, "ShellExecuteA");
        g_real_ShellExecuteW = (ShellExecuteW_t)GetProcAddress(shell32, "ShellExecuteW");
    }}
}}

HINSTANCE WINAPI fwd_ShellExecuteA(HWND hwnd, LPCSTR op, LPCSTR file, LPCSTR params, LPCSTR dir, INT show) {{
    if (!g_real_ShellExecuteA) resolve_shell32();
    if (g_real_ShellExecuteA) return g_real_ShellExecuteA(hwnd, op, file, params, dir, show);
    return (HINSTANCE)32;
}}

HINSTANCE WINAPI fwd_ShellExecuteW(HWND hwnd, LPCWSTR op, LPCWSTR file, LPCWSTR params, LPCWSTR dir, INT show) {{
    if (!g_real_ShellExecuteW) resolve_shell32();
    if (g_real_ShellExecuteW) return g_real_ShellExecuteW(hwnd, op, file, params, dir, show);
    return (HINSTANCE)32;
}}

// Search for a module by name, trying multiple approaches
static HMODULE find_steam_api_module(void) {{
    // 1. Standard GetModuleHandle
    HMODULE sa = GetModuleHandleA(STEAMAPI_DLL);
    if (sa) return sa;

    // 2. Enumerate all modules and check filenames (handles Unity Plugins subdir loading)
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE, GetCurrentProcessId());
    if (snap != INVALID_HANDLE_VALUE) {{
        MODULEENTRY32 me;
        me.dwSize = sizeof(me);
        if (Module32First(snap, &me)) {{
            do {{
                if (_stricmp(me.szModule, STEAMAPI_DLL) == 0) {{
                    CloseHandle(snap);
                    dlog("Found %s via snapshot at %p (%s)", STEAMAPI_DLL, me.hModule, me.szExePath);
                    return me.hModule;
                }}
            }} while (Module32Next(snap, &me));
        }}
        CloseHandle(snap);
    }}

    // 3. Try loading from common paths (Unity Plugins, game root)
    // This is for games where DLL isn't loaded yet
    return NULL;
}}

static DWORD WINAPI steam_api_watcher_thread(LPVOID param) {{
    for (int i = 0; i < 1200; i++) {{
        HMODULE sa = find_steam_api_module();
        if (sa) {{
            dlog("Watcher: %s found at %p after %dms", STEAMAPI_DLL, sa, i * 100);
            hook_steam_api(sa);
            return 0;
        }}
        // Every 5 seconds, also try loading it ourselves from known paths
        if (i > 0 && (i % 50) == 0 && !g_steam_api_hooked) {{
            dlog("Watcher: trying fallback load at %dms", i * 100);
            sa = try_load_steam_api_fallback();
            if (sa) {{
                dlog("Watcher: fallback loaded %s at %p", STEAMAPI_DLL, sa);
                hook_steam_api(sa);
                return 0;
            }}
        }}
        Sleep(100);
    }}
    dlog("Watcher: %s not found after 120s", STEAMAPI_DLL);
    return 0;
}}

BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {{
    if (reason == DLL_PROCESS_ATTACH) {{
        DisableThreadLibraryCalls(hInst);

        // Check if Steam is running
        {{
            HANDLE hMutex = OpenMutexA(SYNCHRONIZE, FALSE, "Global\\\\SteamClientMutex");
            if (!hMutex) {{
                // Also try process check
                HANDLE hSnap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
                int found = 0;
                if (hSnap != INVALID_HANDLE_VALUE) {{
                    PROCESSENTRY32 pe; pe.dwSize = sizeof(pe);
                    if (Process32First(hSnap, &pe)) {{
                        do {{
                            if (_stricmp(pe.szExeFile, "steam.exe") == 0) {{ found = 1; break; }}
                        }} while (Process32Next(hSnap, &pe));
                    }}
                    CloseHandle(hSnap);
                }}
                if (!found) {{
                    MessageBoxA(NULL, "Steam is not launched.\\nPlease start Steam before running the game.",
                                "OnlineFix", MB_OK | MB_ICONERROR);
                    ExitProcess(0);
                }}
            }} else {{
                CloseHandle(hMutex);
            }}
        }}

        // Pin ourselves in memory so hooks survive FreeLibrary
        HMODULE pinned = NULL;
        GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_PIN, ONLINEFIX_DLL, &pinned);

        // Get our DLL path
        g_our_hmodule = hInst;
        GetModuleFileNameA(hInst, g_our_path, MAX_PATH);

        char dir[MAX_PATH];
        strcpy(dir, g_our_path);
        char* slash = strrchr(dir, '\\\\');
        if (slash) *slash = 0;

        char logpath[MAX_PATH];
        snprintf(logpath, MAX_PATH, "%s\\\\onlinefix.log", dir);
        g_log = fopen(logpath, "w");
        dlog(ONLINEFIX_DLL " loaded (proxy + registry redirect)");
        dlog("Our path: %s", g_our_path);

        // Load config
        char ini_path[MAX_PATH];
        snprintf(ini_path, MAX_PATH, "%s\\\\OnlineFix.ini", dir);
        g_real_appid = GetPrivateProfileIntA("Main", "RealAppId", 4001890, ini_path);
        g_fake_appid = GetPrivateProfileIntA("Main", "FakeAppId", 480, ini_path);
        g_delay_fake_appid = GetPrivateProfileIntA("Misc", "DelayFakeAppId", 0, ini_path);
        dlog("Config: RealAppId=%u, FakeAppId=%u, DelayFakeAppId=%d", g_real_appid, g_fake_appid, g_delay_fake_appid);

        // Set environment for Steam
        char appid_str[32];
        if (g_delay_fake_appid) {{
            // Set real AppID first so game's own check passes
            // Switch to fake when steamclient loads (before SteamAPI_Init uses it)
            snprintf(appid_str, sizeof(appid_str), "%u", g_real_appid);
            dlog("DelayFakeAppId: setting SteamAppId=%s (real) until steamclient loads", appid_str);
        }} else {{
            snprintf(appid_str, sizeof(appid_str), "%u", g_fake_appid);
        }}
        SetEnvironmentVariableA("SteamAppId", appid_str);
        SetEnvironmentVariableA("SteamGameId", appid_str);
        SetEnvironmentVariableA("SteamOverlayGameId", appid_str);
        dlog("Set SteamAppId=%s", appid_str);

        // Find real steamclient path BEFORE hooking registry
        find_real_steamclient_path();

        // Hook LoadLibrary in kernelbase.dll (where the real implementation lives)
        HMODULE kbase = GetModuleHandleA("kernelbase.dll");
        if (kbase) {{
            BYTE* llA = (BYTE*)GetProcAddress(kbase, "LoadLibraryA");
            BYTE* llW = (BYTE*)GetProcAddress(kbase, "LoadLibraryW");
            BYTE* llExW = (BYTE*)GetProcAddress(kbase, "LoadLibraryExW");
            if (llA) {{ ihook(llA, hk_LoadLibraryA, g_loadA_orig, &g_loadA_func); dlog("Hooked LoadLibraryA (kernelbase)"); }}
            if (llW) {{ ihook(llW, hk_LoadLibraryW, g_loadW_orig, &g_loadW_func); dlog("Hooked LoadLibraryW (kernelbase)"); }}
            if (llExW) {{ ihook(llExW, hk_LoadLibraryExW, g_loadExW_orig, &g_loadExW_func); dlog("Hooked LoadLibraryExW (kernelbase)"); }}
        }}

        // Add Unity Plugins dir to DLL search path so Mono P/Invoke finds steam_api
        {{
            char exe_dir[MAX_PATH];
            GetModuleFileNameA(NULL, exe_dir, MAX_PATH);
            char* esl = strrchr(exe_dir, '\\\\');
            if (esl) *esl = 0;
            WIN32_FIND_DATAA fd2;
            char pat2[MAX_PATH];
            snprintf(pat2, MAX_PATH, "%s\\\\*_Data", exe_dir);
            HANDLE hf2 = FindFirstFileA(pat2, &fd2);
            if (hf2 != INVALID_HANDLE_VALUE) {{
                char plugdir[MAX_PATH];
#ifdef _WIN64
                snprintf(plugdir, MAX_PATH, "%s\\\\%s\\\\Plugins\\\\x86_64", exe_dir, fd2.cFileName);
#else
                snprintf(plugdir, MAX_PATH, "%s\\\\%s\\\\Plugins\\\\x86", exe_dir, fd2.cFileName);
#endif
                FindClose(hf2);
                SetDllDirectoryA(plugdir);
                dlog("Added DLL search path: %s", plugdir);
            }}
        }}

        // Try multiple ways to find steam_api DLL
        // Hook steamclient if already loaded (e.g. by SteamOverlay64.dll)
        HMODULE sc = GetModuleHandleA(STEAMCLIENT_DLL);
        if (sc) {{
            dlog("%s already loaded at %p", STEAMCLIENT_DLL, sc);
            g_real_sc = sc;
            hook_steamclient_ci(sc);
        }}

        // Try multiple ways to find steam_api DLL
        HMODULE steam_api = GetModuleHandleA(STEAMAPI_DLL);
        if (!steam_api) {{
            dlog("GetModuleHandle: %s not found, trying direct load from Plugins...", STEAMAPI_DLL);
            // Unhook LoadLibrary briefly so we don't recurse
            if (g_loadA_func) pmem(g_loadA_func, g_loadA_orig, HOOK_SIZE);
            steam_api = try_load_steam_api_fallback();
            if (g_loadA_func) ihook(g_loadA_func, hk_LoadLibraryA, g_loadA_orig, &g_loadA_func);
        }}
        if (steam_api) {{
            dlog("%s found at %p!", STEAMAPI_DLL, steam_api);
            hook_steam_api(steam_api);
        }} else {{
            dlog("Starting watcher thread for %s", STEAMAPI_DLL);
            CreateThread(NULL, 0, steam_api_watcher_thread, NULL, 0, NULL);
        }}

        // Load RelayClient DLL if present (separate relay networking)
        {{
#ifdef _WIN64
#define RELAY_DLL "RelayClient64.dll"
#else
#define RELAY_DLL "RelayClient.dll"
#endif
            char rc_path[MAX_PATH];
            GetModuleFileNameA(hInst, rc_path, MAX_PATH);
            char* last_slash = strrchr(rc_path, '\\\\');
            if (last_slash) *(last_slash + 1) = 0;
            strcat_s(rc_path, MAX_PATH, RELAY_DLL);
            HMODULE hRelay = LoadLibraryA(rc_path);
            if (hRelay) {{
                g_relay_dll = hRelay;
                resolve_relay_exports(hRelay);
                dlog("Loaded %s with P2P relay support", RELAY_DLL);
            }} else {{
                dlog("%s not found (relay disabled)", RELAY_DLL);
            }}
        }}

        dlog("Init complete");
    }}
    if (reason == DLL_PROCESS_DETACH) {{
    }}
    return TRUE;
}}
"""), "\n".join(f"    {name}=fwd_{name}" for name in STEAMCLIENT_EXPORTS)


def build(arch="x64"):
    src, def_content = generate_c_source()
    suffix = "64" if arch == "x64" else ""
    src_path = BUILD_DIR / f"onlinefix{suffix}.c"
    src_path.write_text(src, encoding='utf-8')
    print(f"[+] Generated {src_path} ({len(src):,} bytes)")

    def_path = BUILD_DIR / f"onlinefix{suffix}.def"
    def_text = "EXPORTS\n" + def_content + "\n    OnlineFix\n    ShellExecuteA=fwd_ShellExecuteA\n    ShellExecuteW=fwd_ShellExecuteW\n"
    def_path.write_text(def_text, encoding='utf-8')
    print(f"[+] Generated {def_path}")

    vcvars_name = "vcvars64.bat" if arch == "x64" else "vcvars32.bat"
    vcvars = rf"C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\{vcvars_name}"
    obj_path = BUILD_DIR / f"onlinefix{suffix}.obj"
    dll_name = f"OnlineFix{suffix}.dll"
    dll_path = BUILD_DIR / dll_name

    cmd = f'"{vcvars}" >nul 2>&1 && cl /nologo /O2 /LD /GS- /Fe:"{dll_path}" /Fo:"{obj_path}" "{src_path}" /link /DLL /DEF:"{def_path}" /NODEFAULTLIB:MSVCRT kernel32.lib user32.lib advapi32.lib'
    print(f"[*] Compiling {dll_name} ({arch})...")
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=str(BUILD_DIR))
    if r.returncode != 0:
        print(f"[-] Compile failed:\n{r.stdout}\n{r.stderr}")
        return False

    if dll_path.exists():
        print(f"[+] Built {dll_path} ({dll_path.stat().st_size:,} bytes)")
        return True
    else:
        print(f"[-] DLL not found after build")
        return False

if __name__ == "__main__":
    arch = "x86" if "--x86" in sys.argv else "x64"
    build(arch)
