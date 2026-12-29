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
#include <intrin.h>

#pragma comment(lib, "advapi32.lib")

static FILE* g_log = NULL;
static DWORD g_real_appid = 4001890;
static DWORD g_fake_appid = 480;
static BOOL g_delay_fake_appid = FALSE;
static BOOL g_force_proxy = FALSE;
static BOOL g_skip_steam_hooks = FALSE;
static BOOL g_force_hook = FALSE;
static BOOL g_spoof_getappid = TRUE;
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

#ifdef RELEASE_BUILD
#define vlog(...) ((void)0)
#else
#define vlog dlog
#endif

static int pmem(BYTE* addr, const BYTE* data, DWORD len) {{
    DWORD old;
    if (!VirtualProtect(addr, len, PAGE_EXECUTE_READWRITE, &old)) return 0;
    memcpy(addr, data, len);
    VirtualProtect(addr, len, old, &old);
    FlushInstructionCache(GetCurrentProcess(), addr, len);
    return 1;
}}

// Check if function has enough space for an inline hook without bleeding into
// the next function. Detects JMP/CALL thunks (FF 25, E9, etc.) that are only
// 5-6 bytes, packed back-to-back with no CC padding — these MUST use short hooks.
static int fn_size_ok(BYTE* fn, int need) {{
    // Detect JMP thunks: FF 25 (JMP [rip+disp32]) = exactly 6 bytes
    if (fn[0] == 0xFF && fn[1] == 0x25) return (need <= 6) ? 1 : 0;
    // Detect E9 (JMP rel32) thunks = exactly 5 bytes
    if (fn[0] == 0xE9) return (need <= 5) ? 1 : 0;
    // Detect short JMP thunks: EB (JMP rel8) = 2 bytes
    if (fn[0] == 0xEB) return (need <= 2) ? 1 : 0;
    // For normal functions: use fn_actual_size (scans for CC padding = function end)
    return (fn_actual_size(fn, 128) >= need) ? 1 : 0;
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

// Get actual function size (bytes until 0xCC int3 padding)
static int fn_actual_size(BYTE* fn, int max) {{
    for (int i = 0; i < max; i++) {{
        if (fn[i] == 0xCC) return i;
    }}
    return max;
}}

// Estimate function boundary by scanning for common function-end patterns.
// Looks for RET (C3/C2), INT3 padding (CC), or another function prologue.
static int fn_size_estimate(BYTE* fn, int max_scan) {{
    int i;
    for (i = 1; i < max_scan; i++) {{
        // RET instruction followed by INT3 padding or next function prologue
        if ((fn[i-1] == 0xC3 || (fn[i-1] == 0xC2 && i >= 3)) &&
            (fn[i] == 0xCC || fn[i] == 0x55 || fn[i] == 0x48 || fn[i] == 0x40)) {{
            return i;
        }}
        // INT3 padding
        if (fn[i] == 0xCC && (i == 0 || fn[i-1] != 0xE9)) return i;
    }}
    return max_scan;
}}

#ifdef _WIN64
// Allocate executable memory within +/- 2GB of target (for 5-byte E9 rel32 JMP)
static BYTE* alloc_near(BYTE* target, SIZE_T size) {{
    SYSTEM_INFO si;
    GetSystemInfo(&si);
    UINT_PTR gran = (UINT_PTR)si.dwAllocationGranularity;
    UINT_PTR base = (UINT_PTR)target;
    UINT_PTR lo = (base > 0x7FFF0000ULL) ? (base - 0x7FFF0000ULL) : 0x10000ULL;
    UINT_PTR hi = base + 0x7FFF0000ULL;
    UINT_PTR a;
    for (a = (base & ~(gran-1)) - gran; a >= lo && a < base; a -= gran) {{
        BYTE* p = (BYTE*)VirtualAlloc((void*)a, size, MEM_COMMIT|MEM_RESERVE, PAGE_EXECUTE_READWRITE);
        if (p) return p;
    }}
    for (a = (base & ~(gran-1)) + gran; a <= hi; a += gran) {{
        BYTE* p = (BYTE*)VirtualAlloc((void*)a, size, MEM_COMMIT|MEM_RESERVE, PAGE_EXECUTE_READWRITE);
        if (p) return p;
    }}
    return NULL;
}}

// Install a 5-byte JMP hook on a function too small for 14-byte inline hook.
// Allocates relay+trampoline within +/-2GB of target.
// Returns trampoline pointer (call it to invoke original), or NULL on failure.
static BYTE* install_short_hook(BYTE* target, void* hook_fn) {{
    int size = fn_actual_size(target, 32);
    if (size < 2) {{ dlog("short_hook: function only %d bytes, need 2", size); return NULL; }}
    // For functions 2-4 bytes: try to find CC padding after the function to place a 5-byte relay
    if (size < 5) {{
        // Check if we can use INT3 padding after the function for the full 5-byte JMP
        int total = size;
        while (total < 5 && target[total] == 0xCC) total++;
        if (total < 5) {{
            dlog("short_hook: function only %d bytes (+%d CC), need 5 total", size, total - size);
            return NULL;
        }}
        // We can overwrite the function + CC padding to fit 5 bytes
        dlog("short_hook: using %d code + %d CC padding = %d bytes for E9 JMP", size, total - size, total);
        size = total;
    }}
    BYTE* mem = alloc_near(target, 128);
    if (!mem) {{ dlog("short_hook: alloc_near FAILED for %p", target); return NULL; }}
    dlog("short_hook: target=%p size=%d nearby_mem=%p (delta=%lld)", target, size, mem, (long long)(mem - target));
    BYTE* relay = mem;        // [0..15]  = absolute JMP to hook function
    BYTE* tramp = mem + 16;   // [16..63] = trampoline to call original
    // Relay: mov rax, hook_fn; jmp rax
    relay[0] = 0x48; relay[1] = 0xB8;
    *(UINT64*)(relay + 2) = (UINT64)hook_fn;
    relay[10] = 0xFF; relay[11] = 0xE0;
    relay[12] = 0x90; relay[13] = 0x90; relay[14] = 0x90; relay[15] = 0x90;
    // Build trampoline: must fixup any RIP-relative instructions (E9 JMP, FF 25 JMP, E8 CALL)
    dlog("short_hook: bytes: %02X %02X %02X %02X %02X %02X %02X",
         target[0], target[1], target[2], target[3], target[4],
         size > 5 ? target[5] : 0, size > 6 ? target[6] : 0);
    if (target[0] == 0xFF && target[1] == 0x25 && size >= 6) {{
        // JMP [rip+disp32] — 6-byte RIP-relative indirect JMP
        INT32 disp = *(INT32*)(target + 2);
        UINT64 dest = *(UINT64*)(target + 6 + disp);
        dlog("short_hook: FF25 JMP [rip+%d] -> %p", disp, (void*)dest);
        tramp[0] = 0x48; tramp[1] = 0xB8;
        *(UINT64*)(tramp + 2) = dest;
        tramp[10] = 0xFF; tramp[11] = 0xE0;
    }} else {{
        // Scan for E9 (JMP rel32) anywhere in the function — MUST fixup relative offset
        int jmp_at = -1;
        for (int i = 0; i < size; i++) {{
            if (target[i] == 0xE9 && i + 5 <= size) {{ jmp_at = i; break; }}
        }}
        if (jmp_at >= 0) {{
            // Copy bytes BEFORE the JMP verbatim (position-independent instructions)
            if (jmp_at > 0) memcpy(tramp, target, jmp_at);
            // Compute absolute destination of the E9 JMP
            INT32 rel = *(INT32*)(target + jmp_at + 1);
            BYTE* dest = target + jmp_at + 5 + rel;
            dlog("short_hook: E9 at offset %d -> absolute %p (rel=0x%08X)", jmp_at, dest, (unsigned)rel);
            // Write absolute JMP to destination (replaces the relative JMP)
            int p = jmp_at;
            tramp[p+0] = 0x48; tramp[p+1] = 0xB8;
            *(UINT64*)(tramp + p + 2) = (UINT64)dest;
            tramp[p+10] = 0xFF; tramp[p+11] = 0xE0;
        }} else {{
            // No relative JMP found — copy verbatim + absolute JMP back
            int copy = (size > 14) ? 14 : size;
            dlog("short_hook: plain copy %d bytes (no rel JMP)", copy);
            memcpy(tramp, target, copy);
            tramp[copy+0] = 0x48; tramp[copy+1] = 0xB8;
            *(UINT64*)(tramp + copy + 2) = (UINT64)(target + copy);
            tramp[copy+10] = 0xFF; tramp[copy+11] = 0xE0;
        }}
    }}
    FlushInstructionCache(GetCurrentProcess(), mem, 128);
    // Write 5-byte E9 relative JMP from target to relay
    INT32 jmp_rel = (INT32)(relay - target - 5);
    BYTE jmp5[5];
    jmp5[0] = 0xE9;
    *(INT32*)(jmp5 + 1) = jmp_rel;
    pmem(target, jmp5, 5);
    // Don't NOP remaining bytes — the E9 JMP takes execution away before they run,
    // and NOPing could overwrite the next function if fn_actual_size was too generous
    return tramp;
}}

// Try 14-byte inline hook first, fall back to 5-byte short-jmp trampoline.
// Returns 1 if hooked, 0 if skipped. Sets *func_ptr to trampoline or target.
static int try_hook_any(BYTE* target, void* hook_fn, BYTE* save_buf, BYTE** func_ptr, const char* label) {{
    if (fn_size_ok(target, HOOK_SIZE)) {{
        ihook(target, hook_fn, save_buf, func_ptr);
        dlog("Hooked %s", label);
        return 1;
    }}
    BYTE* tramp = install_short_hook(target, hook_fn);
    if (tramp) {{
        *func_ptr = tramp;
        dlog("Hooked %s (short-jmp trampoline)", label);
        return 1;
    }}
    dlog("SKIPPED %s (function too small for any hook)", label);
    return 0;
}}
#else
// x86: 5-byte E9 JMP hook for functions too small for 6-byte inline hook.
// No need for alloc_near on x86 (E9 rel32 covers full 4GB address space).
static BYTE* install_short_hook_x86(BYTE* target, void* hook_fn) {{
    int size = fn_actual_size(target, 32);
    if (size < 5) {{
        int total = size;
        while (total < 5 && target[total] == 0xCC) total++;
        if (total < 5) {{
            dlog("short_hook_x86: function only %d bytes (+%d CC), need 5", size, total - size);
            return NULL;
        }}
        dlog("short_hook_x86: using %d code + %d CC padding = %d bytes", size, total - size, total);
        size = total;
    }}
    // Allocate trampoline
    BYTE* tramp = (BYTE*)VirtualAlloc(NULL, 64, MEM_COMMIT|MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!tramp) {{ dlog("short_hook_x86: VirtualAlloc FAILED"); return NULL; }}
    // Copy original bytes to trampoline
    memcpy(tramp, target, size);
    // Check if copied bytes contain E9 JMP that needs fixup
    int i;
    for (i = 0; i < size; i++) {{
        if (tramp[i] == 0xE9 && i + 5 <= size) {{
            INT32 rel = *(INT32*)(tramp + i + 1);
            BYTE* dest = target + i + 5 + rel;
            INT32 new_rel = (INT32)(dest - (tramp + i + 5));
            *(INT32*)(tramp + i + 1) = new_rel;
            break;
        }}
    }}
    // JMP back to original + size
    tramp[size] = 0xE9;
    *(INT32*)(tramp + size + 1) = (INT32)((target + size) - (tramp + size + 5));
    FlushInstructionCache(GetCurrentProcess(), tramp, 64);
    // Write 5-byte E9 JMP at target
    BYTE jmp5[5];
    jmp5[0] = 0xE9;
    *(INT32*)(jmp5 + 1) = (INT32)((BYTE*)hook_fn - target - 5);
    pmem(target, jmp5, 5);
    return tramp;
}}

static int try_hook_any(BYTE* target, void* hook_fn, BYTE* save_buf, BYTE** func_ptr, const char* label) {{
    if (fn_size_ok(target, HOOK_SIZE)) {{
        ihook(target, hook_fn, save_buf, func_ptr);
        dlog("Hooked %s", label);
        return 1;
    }}
    // Try 5-byte short JMP for smaller functions
    BYTE* tramp = install_short_hook_x86(target, hook_fn);
    if (tramp) {{
        *func_ptr = tramp;
        dlog("Hooked %s (short-jmp trampoline)", label);
        return 1;
    }}
    dlog("SKIPPED %s (function too small for any hook)", label);
    return 0;
}}
#endif


// Forward declarations for hooks used in proxy functions
static BYTE g_regA_orig[HOOK_SIZE]; static BYTE* g_regA_func = NULL;
static BYTE g_regW_orig[HOOK_SIZE]; static BYTE* g_regW_func = NULL;
static BYTE g_loadA_orig[HOOK_SIZE]; static BYTE* g_loadA_func = NULL;
static BYTE g_loadW_orig[HOOK_SIZE]; static BYTE* g_loadW_func = NULL;
static BYTE g_loadExW_orig[HOOK_SIZE]; static BYTE* g_loadExW_func = NULL;
static BYTE g_gpa_orig[HOOK_SIZE]; static BYTE* g_gpa_func = NULL;
static LONG WINAPI hk_RegQueryValueExA(HKEY, LPCSTR, LPDWORD, LPDWORD, LPBYTE, LPDWORD);
static HMODULE WINAPI hk_LoadLibraryA(LPCSTR);
static HMODULE WINAPI hk_LoadLibraryW(LPCWSTR);
static HMODULE WINAPI hk_LoadLibraryExW(LPCWSTR, HANDLE, DWORD);
static FARPROC WINAPI hk_GetProcAddress(HMODULE hModule, LPCSTR lpProcName);
static void hook_steam_api(HMODULE steam_api);
static BYTE* g_steam_api_base = NULL;
static DWORD g_steam_api_size = 0;
static int _is_tramp(BYTE* func) {{
    return (g_steam_api_base && func && (func < g_steam_api_base || func >= g_steam_api_base + g_steam_api_size));
}}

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
typedef void (__cdecl *fn_relay_pump)(void);

static fn_relay_is_connected  pfn_relay_connected  = NULL;
static fn_relay_get_steam_id  pfn_relay_steamid    = NULL;
static fn_relay_send_p2p      pfn_relay_send       = NULL;
static fn_relay_p2p_available pfn_relay_available   = NULL;
static fn_relay_recv_p2p      pfn_relay_recv        = NULL;
static fn_relay_send_control  pfn_relay_control     = NULL;
static fn_relay_recv_control  pfn_relay_recv_ctrl   = NULL;
static fn_relay_pump          pfn_relay_pump        = NULL;

static void resolve_relay_exports(HMODULE hRelay) {{
    pfn_relay_connected = (fn_relay_is_connected)GetProcAddress(hRelay, "relay_is_connected");
    pfn_relay_steamid   = (fn_relay_get_steam_id)GetProcAddress(hRelay, "relay_get_steam_id");
    pfn_relay_send      = (fn_relay_send_p2p)GetProcAddress(hRelay, "relay_send_p2p");
    pfn_relay_available = (fn_relay_p2p_available)GetProcAddress(hRelay, "relay_p2p_available");
    pfn_relay_recv      = (fn_relay_recv_p2p)GetProcAddress(hRelay, "relay_recv_p2p");
    pfn_relay_control   = (fn_relay_send_control)GetProcAddress(hRelay, "relay_send_control");
    pfn_relay_recv_ctrl = (fn_relay_recv_control)GetProcAddress(hRelay, "relay_recv_control");
    pfn_relay_pump      = (fn_relay_pump)GetProcAddress(hRelay, "relay_pump");
    dlog("Relay exports: connected=%p send=%p recv=%p pump=%p",
         pfn_relay_connected, pfn_relay_send, pfn_relay_recv, pfn_relay_pump);
}}

// ============ MATCHMAKING STATE + FAKE CALLBACK INFRASTRUCTURE ============
#define MAX_RELAY_LOBBIES 32
#define MAX_LOBBY_MEMBERS 16
#define MAX_LOBBY_DATA 32

typedef struct {{ char key[64]; char value[256]; }} LobbyDataPair;

typedef struct {{
    UINT64 lobby_id;
    UINT64 real_lobby_id; // host's real Steam lobby CSteamID (0 if relay-only)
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
static int g_in_real_lobby = 0; // 1 when joined a real Steam lobby (P2P goes through Steam)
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

// Deferred relay lobby creation (when relay connects after game creates lobby)
static int g_pending_relay_lobby = 0;
static int g_pending_set_steam_id = 0;
static int g_pending_lobby_max = 8;
static char g_my_relay_id[16] = {{0}}; // relay mirror lobby ID for host
static UINT64 g_my_real_lobby_id = 0; // host's real Spacewar lobby ID
static int g_sent_real_lid = 0; // whether we sent the real lobby ID to relay

// Forward decl for real SteamID (resolved in GetISteamUser hook)
static UINT64 g_real_steam_id = 0;

// Pending regular callbacks (LobbyEnter_t, etc.)
#define MAX_PENDING_CBS 8
static struct {{ int callback_id; BYTE data[32]; int data_size; int pending; }} g_pending_cbs[MAX_PENDING_CBS];
static int g_pending_cb_count = 0;

static void queue_regular_callback(int cb_id, void* data, int size) {{
    if (size > 32) size = 32;
    for (int i = 0; i < MAX_PENDING_CBS; i++) {{
        if (!g_pending_cbs[i].pending) {{
            g_pending_cbs[i].callback_id = cb_id;
            memcpy(g_pending_cbs[i].data, data, size);
            g_pending_cbs[i].data_size = size;
            g_pending_cbs[i].pending = 1;
            g_pending_cb_count++;
            dlog("Queued regular callback %d (size=%d)", cb_id, size);
            break;
        }}
    }}
}}

// Process incoming relay control messages (lobby responses)
static volatile LONG g_prc_calls = 0;
static void process_relay_control(void) {{
    LONG n = InterlockedIncrement(&g_prc_calls);
    if (n == 1) dlog("process_relay_control FIRST CALL pump=%p recv=%p connected=%p",
        pfn_relay_pump, pfn_relay_recv_ctrl, pfn_relay_connected);
    if (pfn_relay_pump) pfn_relay_pump();
    if (!pfn_relay_recv_ctrl) return;
    if (n <= 5 || (n % 1000) == 0)
        vlog("process_relay_control poll #%ld (connected=%d)", n,
             pfn_relay_connected ? pfn_relay_connected() : -1);
    // Check for deferred set_steam_id (sent before relay was connected)
    if (g_pending_set_steam_id && g_real_steam_id && pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        g_pending_set_steam_id = 0;
        char id_msg[128];
        _snprintf(id_msg, sizeof(id_msg), "{{\\\"type\\\":\\\"set_steam_id\\\",\\\"steam_id\\\":\\\"%llu\\\"}}", g_real_steam_id);
        pfn_relay_control(id_msg);
        dlog("Deferred set_steam_id sent: %llu", g_real_steam_id);
    }}
    // Check for deferred relay lobby creation
    if (g_pending_relay_lobby && pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        g_pending_relay_lobby = 0;
        char json[256];
        _snprintf(json, sizeof(json), "{{\\\"type\\\":\\\"lobby_create\\\",\\\"max_players\\\":%d}}", g_pending_lobby_max);
        pfn_relay_control(json);
        dlog("Deferred relay lobby_create sent (max=%d)", g_pending_lobby_max);
    }}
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
            // Store relay mirror (real lobby handles all game logic)
            strncpy(g_my_relay_id, lid, 15);
            dlog("Relay mirror lobby created: relay_id=%s name=%s", lid, lname);
            // Set rich presence so friends can join
            {{
                char connect_str[128];
                snprintf(connect_str, sizeof(connect_str), "+relay_lobby %s", lid);
                set_rich_presence("connect", connect_str);
                set_rich_presence("status", "In Lobby");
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
                    l->num_members = (np > 0) ? np : 1;
                    l->max_players = (mp > 0) ? mp : 8;
                    l->members[0] = host;
                    // Parse lobby metadata (flattened at top level by relay server)
                    {{
                        char val[256];
                        // Parse real lobby CSteamID from host
                        if (jget(p, "_real_lid", val, sizeof(val))) {{
                            l->real_lobby_id = _strtoui64(val, NULL, 10);
                            dlog("Lobby %s has real Steam lobby ID: %llu", lid2, l->real_lobby_id);
                        }}
                        static const char* dkeys[] = {{"game","version","mode","lockowner","access","privacy","state"}};
                        for (int k = 0; k < 7 && l->num_data < MAX_LOBBY_DATA; k++) {{
                            if (jget(p, dkeys[k], val, sizeof(val))) {{
                                strncpy(l->data[l->num_data].key, dkeys[k], 63);
                                strncpy(l->data[l->num_data].value, val, 255);
                                l->num_data++;
                            }}
                        }}
                        // Also store name as lobby data
                        if (ln2[0] && l->num_data < MAX_LOBBY_DATA) {{
                            strncpy(l->data[l->num_data].key, "name", 63);
                            strncpy(l->data[l->num_data].value, ln2, 255);
                            l->num_data++;
                        }}
                        dlog("Parsed %d data entries for lobby %s", l->num_data, lid2);
                    }}
                    g_lobby_count++;
                }}
                p++;
            }}
            #pragma pack(push, 1)
            struct {{ UINT32 m_nLobbiesMatching; }} lml;
            #pragma pack(pop)
            lml.m_nLobbiesMatching = g_lobby_count;
            // Log all parsed lobbies for debugging
            for (int li = 0; li < g_lobby_count; li++) {{
                dlog("Lobby[%d]: fake_id=%llu relay=%s name='%s' host=%llu members=%d max=%d data_count=%d",
                    li, g_lobbies[li].lobby_id, g_lobbies[li].relay_id, g_lobbies[li].name,
                    g_lobbies[li].host_steam_id, g_lobbies[li].num_members, g_lobbies[li].max_players, g_lobbies[li].num_data);
                for (int di = 0; di < g_lobbies[li].num_data; di++) {{
                    dlog("  data[%d]: '%s' = '%s'", di, g_lobbies[li].data[di].key, g_lobbies[li].data[di].value);
                }}
            }}
            for (int i = 0; i < MAX_FAKE_CALLS; i++) {{
                if (g_fake_calls[i].used && !g_fake_calls[i].ready && g_fake_calls[i].callback_id == 510) {{
                    complete_fake_call(g_fake_calls[i].handle, &lml, sizeof(lml));
                    dlog("LobbyMatchList callback queued: %d lobbies, call=%llu", g_lobby_count, g_fake_calls[i].handle);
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

// Forward declarations for vtable wrappers used before their definitions
#ifdef _WIN64
static int wrapped_UserHasLicenseForApp(void* self, UINT64 steamID, unsigned int appID);
static int wrapped_BeginAuthSession(void* self, const void* pAuthTicket, int cbAuthTicket, UINT64 steamID);
static void wrapped_EndAuthSession(void* self, UINT64 steamID);
#else
static int __fastcall wrapped_UserHasLicenseForApp(void* self, void* edx_unused, UINT64 steamID, unsigned int appID);
static int __fastcall wrapped_BeginAuthSession(void* self, void* edx_unused, const void* pAuthTicket, int cbAuthTicket, UINT64 steamID);
static void __fastcall wrapped_EndAuthSession(void* self, void* edx_unused, UINT64 steamID);
#endif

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
        __try {{
        void** vtable = *(void***)user;
        dlog("ISteamUser vtable at %p, slot[0]=%p slot[1]=%p slot[2]=%p", vtable, vtable[0], vtable[1], vtable[2]);
        // Get real SteamID via flat API (vtable call has ABI issues with CSteamID return)
        {{
            HMODULE hApi = GetModuleHandleA("steam_api64.dll");
            if (!hApi) hApi = GetModuleHandleA("steam_api.dll");
            if (hApi) {{
                typedef UINT64 (*fn_flat_t)(void*);
                fn_flat_t pFn = (fn_flat_t)GetProcAddress(hApi, "SteamAPI_ISteamUser_GetSteamID");
                if (pFn) {{
                    dlog("Calling SteamAPI_ISteamUser_GetSteamID at %p with user=%p", pFn, user);
                    g_real_steam_id = pFn(user);
                    dlog("Real SteamID (flat API): %llu", g_real_steam_id);
                }} else {{
                    dlog("SteamAPI_ISteamUser_GetSteamID not found in steam_api DLL");
                }}
            }}
            if (!g_real_steam_id) {{
                dlog("Trying vtable[2] GetSteamID at %p", vtable[2]);
                typedef UINT64 (*fn_GetSteamID)(void*);
                g_real_steam_id = ((fn_GetSteamID)vtable[2])(user);
                dlog("Real SteamID (vtable fallback): %llu", g_real_steam_id);
            }}
        }}
        dlog("Real SteamID: %llu", g_real_steam_id);
        // Pass real SteamID to relay server (deferred if not connected yet)
        if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
            char id_msg[128];
            snprintf(id_msg, sizeof(id_msg), "{{\\\"type\\\":\\\"set_steam_id\\\",\\\"steam_id\\\":\\\"%llu\\\"}}", g_real_steam_id);
            pfn_relay_control(id_msg);
            dlog("Sent real SteamID to relay: %llu", g_real_steam_id);
        }} else {{
            g_pending_set_steam_id = 1;
            dlog("Deferred set_steam_id (relay not connected yet): %llu", g_real_steam_id);
        }}
        DWORD old;
        if (VirtualProtect(vtable, 24 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
            vtable[1] = (void*)vt_User_BLoggedOn;
            vtable[12] = (void*)wrapped_BeginAuthSession;
            vtable[13] = (void*)wrapped_EndAuthSession;
            vtable[15] = (void*)wrapped_UserHasLicenseForApp;
            VirtualProtect(vtable, 24 * sizeof(void*), old, &old);
            dlog("ISteamUser vtable patched: BLoggedOn(1), BeginAuth(12), EndAuth(13), UserHasLicense(15)");
        }}
        }} __except(EXCEPTION_EXECUTE_HANDLER) {{
            dlog("CRASH in ISteamUser vtable patching! Exception=0x%08X", GetExceptionCode());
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
// Slot 2: BIsLowViolence -> false
static int wrapped_BIsLowViolence(void* self) {{ return 0; }}
// Slot 3: BIsCybercafe -> false
static int wrapped_BIsCybercafe(void* self) {{ return 0; }}
// Slot 3: BIsVACBanned -> false
static int wrapped_BIsVACBanned(void* self) {{ return 0; }}
// Slot 4: GetCurrentGameLanguage -> "english"
static const char* wrapped_GetCurrentGameLanguage(void* self) {{ return "english"; }}
// Slot 5: GetAvailableGameLanguages -> "english"
static const char* wrapped_GetAvailableGameLanguages(void* self) {{ return "english"; }}
// Slot 10: BIsSubscribedFromFamilySharing -> false
static int wrapped_BIsSubscribedFromFamilySharing(void* self) {{ return 0; }}
// Slot 12: BIsTimedTrial -> false (pUnSecondsAllowed, pUnSecondsPlayed are output params)
static int wrapped_BIsTimedTrial(void* self, unsigned int* pUnSecondsAllowed, unsigned int* pUnSecondsPlayed) {{
    if (pUnSecondsAllowed) *pUnSecondsAllowed = 0;
    if (pUnSecondsPlayed) *pUnSecondsPlayed = 0;
    return 0;
}}
// ISteamUser slot 15: UserHasLicenseForApp -> k_EUserHasLicenseResultHasLicense (0)
static int wrapped_UserHasLicenseForApp(void* self, UINT64 steamID, unsigned int appID) {{
    dlog("ISteamUser::UserHasLicenseForApp(%llu, %u) -> HasLicense (0)", steamID, appID);
    return 0;
}}
// ISteamUser slot 12: BeginAuthSession -> k_EBeginAuthSessionResultOK (0)
static int wrapped_BeginAuthSession(void* self, const void* pAuthTicket, int cbAuthTicket, UINT64 steamID) {{
    dlog("ISteamUser::BeginAuthSession(ticket=%p, len=%d, steamID=%llu) -> OK (forced)", pAuthTicket, cbAuthTicket, steamID);
    return 0;
}}
// ISteamUser slot 13: EndAuthSession -> no-op
static void wrapped_EndAuthSession(void* self, UINT64 steamID) {{
    dlog("ISteamUser::EndAuthSession(%llu) -> no-op", steamID);
}}
static unsigned int wrapped_Utils_GetAppID(void* self) {{
    DWORD id = g_spoof_getappid ? g_fake_appid : g_real_appid;
    dlog("ISteamUtils::GetAppID() -> %u (vtable)", id);
    return id;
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
static int __fastcall wrapped_BIsLowViolence(void* self, void* edx_unused) {{ (void)edx_unused; return 0; }}
static int __fastcall wrapped_BIsCybercafe(void* self, void* edx_unused) {{ (void)edx_unused; return 0; }}
static int __fastcall wrapped_BIsVACBanned(void* self, void* edx_unused) {{ (void)edx_unused; return 0; }}
static const char* __fastcall wrapped_GetCurrentGameLanguage(void* self, void* edx_unused) {{ (void)edx_unused; return "english"; }}
static const char* __fastcall wrapped_GetAvailableGameLanguages(void* self, void* edx_unused) {{ (void)edx_unused; return "english"; }}
static int __fastcall wrapped_BIsSubscribedFromFamilySharing(void* self, void* edx_unused) {{ (void)edx_unused; return 0; }}
static int __fastcall wrapped_BIsTimedTrial(void* self, void* edx_unused, unsigned int* pUnSecondsAllowed, unsigned int* pUnSecondsPlayed) {{
    (void)edx_unused;
    if (pUnSecondsAllowed) *pUnSecondsAllowed = 0;
    if (pUnSecondsPlayed) *pUnSecondsPlayed = 0;
    return 0;
}}
static int __fastcall wrapped_UserHasLicenseForApp(void* self, void* edx_unused, UINT64 steamID, unsigned int appID) {{
    (void)edx_unused;
    dlog("ISteamUser::UserHasLicenseForApp(%llu, %u) -> HasLicense (0)", steamID, appID);
    return 0;
}}
static int __fastcall wrapped_BeginAuthSession(void* self, void* edx_unused, const void* pAuthTicket, int cbAuthTicket, UINT64 steamID) {{
    (void)edx_unused;
    dlog("ISteamUser::BeginAuthSession(ticket=%p, len=%d, steamID=%llu) -> OK (forced)", pAuthTicket, cbAuthTicket, steamID);
    return 0;
}}
static void __fastcall wrapped_EndAuthSession(void* self, void* edx_unused, UINT64 steamID) {{
    (void)edx_unused;
    dlog("ISteamUser::EndAuthSession(%llu) -> no-op", steamID);
}}
static unsigned int __fastcall wrapped_Utils_GetAppID(void* self, void* edx_unused) {{
    (void)edx_unused;
    DWORD id = g_spoof_getappid ? g_fake_appid : g_real_appid;
    dlog("ISteamUtils::GetAppID() -> %u (vtable)", id);
    return id;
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
            vtable[1] = (void*)wrapped_BIsLowViolence;
            vtable[2] = (void*)wrapped_BIsCybercafe;
            vtable[3] = (void*)wrapped_BIsVACBanned;
            vtable[4] = (void*)wrapped_GetCurrentGameLanguage;
            vtable[5] = (void*)wrapped_GetAvailableGameLanguages;
            vtable[6] = (void*)wrapped_BIsSubscribedApp;
            vtable[7] = (void*)wrapped_BIsSubscribedApp;
            vtable[10] = (void*)wrapped_BIsSubscribedFromFamilySharing;
            vtable[12] = (void*)wrapped_BIsTimedTrial;
            VirtualProtect(vtable, 64 * sizeof(void*), old, &old);
            dlog("ISteamApps vtable patched: slots 0-7,10,12");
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
    if (!g_in_real_lobby && pfn_relay_send && pfn_relay_connected && pfn_relay_connected()) {{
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
    if (!g_in_real_lobby && pfn_relay_available && pfn_relay_connected && pfn_relay_connected()) {{
        return pfn_relay_available(nChannel, pcubMsgSize);
    }}
    typedef int (*fn_t)(void*, UINT32*, int);
    return ((fn_t)g_real_vt_IsP2PPacketAvailable)(self, pcubMsgSize, nChannel);
}}

static int vt_ReadP2PPacket(void* self, void* pubDest, UINT32 cubDest,
    UINT32* pcubMsgSize, UINT64* psteamIDRemote, int nChannel)
{{
    if (!g_in_real_lobby && pfn_relay_recv && pfn_relay_connected && pfn_relay_connected()) {{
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
    if (!g_in_real_lobby && pfn_relay_connected && pfn_relay_connected()) {{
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
    if (!g_in_real_lobby && pfn_relay_send && pfn_relay_connected && pfn_relay_connected()) {{
        int ok = pfn_relay_send(steamIDRemote, pubData, cubData, nChannel);
        return ok;
    }}
    typedef int (__fastcall *fn_t)(void*, void*, UINT64, const void*, UINT32, int, int);
    return ((fn_t)g_real_vt_SendP2PPacket)(self, NULL, steamIDRemote, pubData, cubData, eP2PSendType, nChannel);
}}

static int __fastcall vt_IsP2PPacketAvailable(void* self, void* edx, UINT32* pcubMsgSize, int nChannel)
{{
    (void)edx;
    if (!g_in_real_lobby && pfn_relay_available && pfn_relay_connected && pfn_relay_connected()) {{
        return pfn_relay_available(nChannel, pcubMsgSize);
    }}
    typedef int (__fastcall *fn_t)(void*, void*, UINT32*, int);
    return ((fn_t)g_real_vt_IsP2PPacketAvailable)(self, NULL, pcubMsgSize, nChannel);
}}

static int __fastcall vt_ReadP2PPacket(void* self, void* edx, void* pubDest, UINT32 cubDest,
    UINT32* pcubMsgSize, UINT64* psteamIDRemote, int nChannel)
{{
    (void)edx;
    if (!g_in_real_lobby && pfn_relay_recv && pfn_relay_connected && pfn_relay_connected()) {{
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
    if (!g_in_real_lobby && pfn_relay_connected && pfn_relay_connected()) {{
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
static void* g_real_mm_GetLobbyDataCount = NULL;
static void* g_real_mm_GetLobbyDataByIndex = NULL;
static void* g_real_mm_GetLobbyMemberLimit = NULL;
static void* g_real_mm_RequestLobbyData = NULL;
static void* g_real_mm_InviteUserToLobby = NULL;
static void* g_real_mm_SetLobbyType = NULL;
static void* g_real_mm_SetLobbyJoinable = NULL;
static volatile LONG g_mm_vtable_patched = 0;

#ifdef _WIN64
static UINT64 vt_mm_CreateLobby(void* self, int eLobbyType, int cMaxMembers) {{
    // Always call original (real Spacewar lobby) so all internal checks pass
    typedef UINT64 (*fn_t)(void*, int, int);
    UINT64 h = ((fn_t)g_real_mm_CreateLobby)(self, eLobbyType, cMaxMembers);
    dlog("CreateLobby: original handle=%llu, max=%d", h, cMaxMembers);
    g_sent_real_lid = 0; // reset so we send the new real lobby ID
    // Leave old relay mirror if exists, then create new one
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        if (g_my_relay_id[0]) {{
            pfn_relay_control("{{\\\"type\\\":\\\"lobby_leave\\\"}}");
            g_my_relay_id[0] = 0;
            dlog("CreateLobby: left old relay mirror");
        }}
        char json[256];
        _snprintf(json, sizeof(json), "{{\\\"type\\\":\\\"lobby_create\\\",\\\"max_players\\\":%d}}", cMaxMembers);
        pfn_relay_control(json);
        dlog("CreateLobby: relay mirror sent");
    }} else {{
        g_pending_relay_lobby = 1;
        g_pending_lobby_max = cMaxMembers;
        dlog("CreateLobby: relay not ready, queued mirror");
    }}
    return h;
}}

static UINT64 vt_mm_RequestLobbyList(void* self) {{
    process_relay_control(); // ensure relay messages are processed
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        UINT64 h = alloc_fake_call(510);
        pfn_relay_control("{{\\\"type\\\":\\\"lobby_list\\\"}}");
        dlog("RequestLobbyList via relay: call=%llu", h);
        return h;
    }}
    typedef UINT64 (*fn_t)(void*);
    return ((fn_t)g_real_mm_RequestLobbyList)(self);
}}

// Vtable hook for GetLobbyByIndex: CSteamID return uses hidden first param on MSVC x64
// ABI: RCX=this, RDX=&retCSteamID, R8D=iLobby → writes *retCSteamID, returns retCSteamID
static void* vt_mm_GetLobbyByIndex(void* self, UINT64* ret_ptr, int iLobby) {{
    dlog("GetLobbyByIndex ENTER self=%p ret_ptr=%p iLobby=%d g_lobby_count=%d relay=%d",
         self, ret_ptr, iLobby, g_lobby_count, (pfn_relay_connected ? pfn_relay_connected() : -1));
    __try {{
        if (pfn_relay_connected && pfn_relay_connected()) {{
            UINT64 lid = 0;
            if (iLobby >= 0 && iLobby < g_lobby_count && g_lobbies[iLobby].valid)
                lid = g_lobbies[iLobby].lobby_id;
            dlog("GetLobbyByIndex(%d) = %llu (relay)", iLobby, lid);
            if (ret_ptr) *ret_ptr = lid;
            return ret_ptr;
        }}
    }} __except(EXCEPTION_EXECUTE_HANDLER) {{
        dlog("GetLobbyByIndex CRASHED for iLobby=%d", iLobby);
    }}
    typedef void* (*fn_t)(void*, UINT64*, int);
    return ((fn_t)g_real_mm_GetLobbyByIndex)(self, ret_ptr, iLobby);
}}
// Flat API hook for GPA redirect: normal (self, iLobby) → uint64 in RAX
static UINT64 flat_mm_GetLobbyByIndex(void* self, int iLobby) {{
    if (pfn_relay_connected && pfn_relay_connected()) {{
        UINT64 lid = 0;
        if (iLobby >= 0 && iLobby < g_lobby_count && g_lobbies[iLobby].valid)
            lid = g_lobbies[iLobby].lobby_id;
        return lid;
    }}
    UINT64 result = 0;
    typedef void* (*fn_t)(void*, UINT64*, int);
    ((fn_t)g_real_mm_GetLobbyByIndex)(self, &result, iLobby);
    return result;
}}

static UINT64 vt_mm_JoinLobby(void* self, UINT64 steamIDLobby) {{
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
            if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
                // Notify relay server of the join (for tracking)
                char json[256];
                _snprintf(json, sizeof(json), "{{\\\"type\\\":\\\"lobby_join\\\",\\\"lobby_id\\\":\\\"%s\\\"}}", g_lobbies[i].relay_id);
                pfn_relay_control(json);

                if (g_lobbies[i].real_lobby_id) {{
                    // Join the REAL Steam lobby — game networking works natively
                    g_in_real_lobby = 1;
                    typedef UINT64 (*fn_t)(void*, UINT64);
                    UINT64 h = ((fn_t)g_real_mm_JoinLobby)(self, g_lobbies[i].real_lobby_id);
                    dlog("JoinLobby REAL Steam lobby: relay=%s real_lid=%llu handle=%llu",
                         g_lobbies[i].relay_id, g_lobbies[i].real_lobby_id, h);
                    return h;
                }} else {{
                    // No real lobby ID — use relay-only join with fake callback
                    UINT64 h = alloc_fake_call(504);
                    dlog("JoinLobby relay-only: %s call=%llu", g_lobbies[i].relay_id, h);
                    return h;
                }}
            }}
        }}
    }}
    typedef UINT64 (*fn_t)(void*, UINT64);
    return ((fn_t)g_real_mm_JoinLobby)(self, steamIDLobby);
}}

static void vt_mm_LeaveLobby(void* self, UINT64 steamIDLobby) {{
    dlog("LeaveLobby(%llu) - relay mirror kept alive", steamIDLobby);
    g_my_lobby = 0;
    g_in_real_lobby = 0;
    // Always call original but do NOT destroy relay mirror
    // The relay mirror stays for public visibility
    typedef void (*fn_t)(void*, UINT64);
    ((fn_t)g_real_mm_LeaveLobby)(self, steamIDLobby);
}}

static int vt_mm_GetNumLobbyMembers(void* self, UINT64 steamIDLobby) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            dlog("GetNumLobbyMembers(%llu) = %d (relay)", steamIDLobby, g_lobbies[i].num_members);
            return g_lobbies[i].num_members;
        }}
    }}
    typedef int (*fn_t)(void*, UINT64);
    return ((fn_t)g_real_mm_GetNumLobbyMembers)(self, steamIDLobby);
}}

// Vtable hook: CSteamID return uses hidden param (RCX=this, RDX=ret_ptr, R8=steamIDLobby, R9=iMember)
static void* vt_mm_GetLobbyMemberByIndex(void* self, UINT64* ret_ptr, UINT64 steamIDLobby, int iMember) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            UINT64 r = (iMember >= 0 && iMember < g_lobbies[i].num_members) ? g_lobbies[i].members[iMember] : 0;
            if (ret_ptr) *ret_ptr = r;
            return ret_ptr;
        }}
    }}
    typedef void* (*fn_t)(void*, UINT64*, UINT64, int);
    return ((fn_t)g_real_mm_GetLobbyMemberByIndex)(self, ret_ptr, steamIDLobby, iMember);
}}
// Flat API hook for GPA redirect
static UINT64 flat_mm_GetLobbyMemberByIndex(void* self, UINT64 steamIDLobby, int iMember) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            if (iMember >= 0 && iMember < g_lobbies[i].num_members)
                return g_lobbies[i].members[iMember];
            return 0;
        }}
    }}
    UINT64 result = 0;
    typedef void* (*fn_t)(void*, UINT64*, UINT64, int);
    ((fn_t)g_real_mm_GetLobbyMemberByIndex)(self, &result, steamIDLobby, iMember);
    return result;
}}

static const char* vt_mm_GetLobbyData(void* self, UINT64 steamIDLobby, const char* pchKey) {{
    __try {{
        for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
            if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
                for (int j = 0; j < g_lobbies[i].num_data; j++) {{
                    if (strcmp(g_lobbies[i].data[j].key, pchKey) == 0) {{
                        dlog("GetLobbyData(%llu, '%s') = '%s' (relay)", steamIDLobby, pchKey, g_lobbies[i].data[j].value);
                        return g_lobbies[i].data[j].value;
                    }}
                }}
                dlog("GetLobbyData(%llu, '%s') = '' (relay, key not found)", steamIDLobby, pchKey);
                return "";
            }}
        }}
    }} __except(EXCEPTION_EXECUTE_HANDLER) {{
        dlog("GetLobbyData CRASHED lobby=%llu key=%p", steamIDLobby, pchKey);
        return "";
    }}
    typedef const char* (*fn_t)(void*, UINT64, const char*);
    return ((fn_t)g_real_mm_GetLobbyData)(self, steamIDLobby, pchKey);
}}

static int vt_mm_SetLobbyData(void* self, UINT64 steamIDLobby, const char* pchKey, const char* pchValue) {{
    dlog("SetLobbyData(%llu, '%s', '%s')", steamIDLobby, pchKey, pchValue);
    // Forward to relay mirror if we have one
    if (g_my_relay_id[0] && pfn_relay_control) {{
        // Send real lobby ID to relay once (so joiners can use it directly)
        if (!g_sent_real_lid && steamIDLobby != 0) {{
            g_my_real_lobby_id = steamIDLobby;
            g_sent_real_lid = 1;
            char json[256];
            _snprintf(json, sizeof(json), "{{\\\"type\\\":\\\"lobby_data\\\",\\\"lobby_id\\\":\\\"%s\\\",\\\"key\\\":\\\"_real_lid\\\",\\\"value\\\":\\\"%llu\\\"}}", g_my_relay_id, steamIDLobby);
            pfn_relay_control(json);
            dlog("Sent real lobby ID %llu to relay mirror %s", steamIDLobby, g_my_relay_id);
        }}
        char json[512];
        _snprintf(json, sizeof(json), "{{\\\"type\\\":\\\"lobby_data\\\",\\\"lobby_id\\\":\\\"%s\\\",\\\"key\\\":\\\"%s\\\",\\\"value\\\":\\\"%s\\\"}}", g_my_relay_id, pchKey, pchValue);
        pfn_relay_control(json);
    }}
    // Always call original
    typedef int (*fn_t)(void*, UINT64, const char*, const char*);
    return ((fn_t)g_real_mm_SetLobbyData)(self, steamIDLobby, pchKey, pchValue);
}}

// --- Additional hooks to prevent fake relay lobby IDs from reaching Steam ---
static int vt_mm_GetLobbyDataCount(void* self, UINT64 steamIDLobby) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            dlog("GetLobbyDataCount(%llu) = %d (relay)", steamIDLobby, g_lobbies[i].num_data);
            return g_lobbies[i].num_data;
        }}
    }}
    typedef int (*fn_t)(void*, UINT64);
    return ((fn_t)g_real_mm_GetLobbyDataCount)(self, steamIDLobby);
}}

static int vt_mm_GetLobbyDataByIndex(void* self, UINT64 steamIDLobby, int iData, char* pchKey, int cchKeyLen, char* pchValue, int cchValueLen) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            if (iData >= 0 && iData < g_lobbies[i].num_data) {{
                strncpy(pchKey, g_lobbies[i].data[iData].key, cchKeyLen - 1);
                pchKey[cchKeyLen - 1] = 0;
                strncpy(pchValue, g_lobbies[i].data[iData].value, cchValueLen - 1);
                pchValue[cchValueLen - 1] = 0;
                dlog("GetLobbyDataByIndex(%llu, %d) = '%s'='%s'", steamIDLobby, iData, pchKey, pchValue);
                return 1;
            }}
            dlog("GetLobbyDataByIndex(%llu, %d) = out of range (num=%d)", steamIDLobby, iData, g_lobbies[i].num_data);
            return 0;
        }}
    }}
    typedef int (*fn_t)(void*, UINT64, int, char*, int, char*, int);
    return ((fn_t)g_real_mm_GetLobbyDataByIndex)(self, steamIDLobby, iData, pchKey, cchKeyLen, pchValue, cchValueLen);
}}

static int vt_mm_GetLobbyMemberLimit(void* self, UINT64 steamIDLobby) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby)
            return g_lobbies[i].max_players;
    }}
    typedef int (*fn_t)(void*, UINT64);
    return ((fn_t)g_real_mm_GetLobbyMemberLimit)(self, steamIDLobby);
}}

static int vt_mm_RequestLobbyData(void* self, UINT64 steamIDLobby) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby)
            return 1; // data already cached from relay
    }}
    typedef int (*fn_t)(void*, UINT64);
    return ((fn_t)g_real_mm_RequestLobbyData)(self, steamIDLobby);
}}

static int vt_mm_InviteUserToLobby(void* self, UINT64 steamIDLobby, UINT64 steamIDInvitee) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            dlog("InviteUserToLobby: relay lobby, returning true");
            return 1;
        }}
    }}
    typedef int (*fn_t)(void*, UINT64, UINT64);
    return ((fn_t)g_real_mm_InviteUserToLobby)(self, steamIDLobby, steamIDInvitee);
}}

static int vt_mm_SetLobbyType(void* self, UINT64 steamIDLobby, int eLobbyType) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby)
            return 1; // success for relay lobbies
    }}
    typedef int (*fn_t)(void*, UINT64, int);
    return ((fn_t)g_real_mm_SetLobbyType)(self, steamIDLobby, eLobbyType);
}}

static int vt_mm_SetLobbyJoinable(void* self, UINT64 steamIDLobby, int bJoinable) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby)
            return 1; // success for relay lobbies
    }}
    typedef int (*fn_t)(void*, UINT64, int);
    return ((fn_t)g_real_mm_SetLobbyJoinable)(self, steamIDLobby, bJoinable);
}}

// Vtable hook: CSteamID return uses hidden param (RCX=this, RDX=ret_ptr, R8=steamIDLobby)
static void* vt_mm_GetLobbyOwner(void* self, UINT64* ret_ptr, UINT64 steamIDLobby) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            dlog("GetLobbyOwner(%llu) = %llu (relay)", steamIDLobby, g_lobbies[i].host_steam_id);
            if (ret_ptr) *ret_ptr = g_lobbies[i].host_steam_id;
            return ret_ptr;
        }}
    }}
    typedef void* (*fn_t)(void*, UINT64*, UINT64);
    return ((fn_t)g_real_mm_GetLobbyOwner)(self, ret_ptr, steamIDLobby);
}}
// Flat API hook for GPA redirect
static UINT64 flat_mm_GetLobbyOwner(void* self, UINT64 steamIDLobby) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++) {{
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            return g_lobbies[i].host_steam_id;
        }}
    }}
    UINT64 result = 0;
    typedef void* (*fn_t)(void*, UINT64*, UINT64);
    ((fn_t)g_real_mm_GetLobbyOwner)(self, &result, steamIDLobby);
    return result;
}}

static void* wrapped_GetISteamMatchmaking(void* self, int hUser, int hPipe, const char* ver) {{
    typedef void* (*fn_t)(void*, int, int, const char*);
    void* mm = ((fn_t)g_real_GetISteamMatchmaking)(self, hUser, hPipe, ver);
#else
// x86 matchmaking wrappers
static UINT64 __fastcall vt_mm_CreateLobby(void* self, void* edx, int eLobbyType, int cMaxMembers) {{
    (void)edx;
    typedef UINT64 (__fastcall *fn_t)(void*, void*, int, int);
    UINT64 h = ((fn_t)g_real_mm_CreateLobby)(self, NULL, eLobbyType, cMaxMembers);
    dlog("CreateLobby: original handle=%llu, max=%d", h, cMaxMembers);
    if (pfn_relay_connected && pfn_relay_connected() && pfn_relay_control) {{
        if (g_my_relay_id[0]) {{
            pfn_relay_control("{{\\\"type\\\":\\\"lobby_leave\\\"}}");
            g_my_relay_id[0] = 0;
        }}
        char json[256];
        _snprintf(json, sizeof(json), "{{\\\"type\\\":\\\"lobby_create\\\",\\\"max_players\\\":%d}}", cMaxMembers);
        pfn_relay_control(json);
        dlog("CreateLobby: relay mirror sent");
    }} else {{
        g_pending_relay_lobby = 1;
        g_pending_lobby_max = cMaxMembers;
        dlog("CreateLobby: relay not ready, queued mirror");
    }}
    return h;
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
    g_my_lobby = 0;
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
                if (strcmp(g_lobbies[i].data[j].key, pchKey) == 0) {{ strncpy(g_lobbies[i].data[j].value, pchValue, 255); break; }}
            if (g_lobbies[i].num_data < MAX_LOBBY_DATA) {{
                strncpy(g_lobbies[i].data[g_lobbies[i].num_data].key, pchKey, 63);
                strncpy(g_lobbies[i].data[g_lobbies[i].num_data].value, pchValue, 255);
                g_lobbies[i].num_data++;
            }}
        }}
    if (g_my_relay_id[0] && pfn_relay_control) {{
        char json[512];
        _snprintf(json, sizeof(json), "{{\\\"type\\\":\\\"lobby_data\\\",\\\"lobby_id\\\":\\\"%s\\\",\\\"key\\\":\\\"%s\\\",\\\"value\\\":\\\"%s\\\"}}", g_my_relay_id, pchKey, pchValue);
        pfn_relay_control(json);
    }}
    typedef int (__fastcall *fn_t)(void*, void*, UINT64, const char*, const char*);
    return ((fn_t)g_real_mm_SetLobbyData)(self, NULL, steamIDLobby, pchKey, pchValue);
}}

static int __fastcall vt_mm_GetLobbyDataCount(void* self, void* edx, UINT64 steamIDLobby) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) return g_lobbies[i].num_data;
    typedef int (__fastcall *fn_t)(void*, void*, UINT64);
    return ((fn_t)g_real_mm_GetLobbyDataCount)(self, NULL, steamIDLobby);
}}

static int __fastcall vt_mm_GetLobbyDataByIndex(void* self, void* edx, UINT64 steamIDLobby, int iData, char* pchKey, int cchKeyLen, char* pchValue, int cchValueLen) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) {{
            if (iData >= 0 && iData < g_lobbies[i].num_data) {{
                strncpy(pchKey, g_lobbies[i].data[iData].key, cchKeyLen - 1);
                pchKey[cchKeyLen - 1] = 0;
                strncpy(pchValue, g_lobbies[i].data[iData].value, cchValueLen - 1);
                pchValue[cchValueLen - 1] = 0;
                return 1;
            }}
            return 0;
        }}
    typedef int (__fastcall *fn_t)(void*, void*, UINT64, int, char*, int, char*, int);
    return ((fn_t)g_real_mm_GetLobbyDataByIndex)(self, NULL, steamIDLobby, iData, pchKey, cchKeyLen, pchValue, cchValueLen);
}}

static int __fastcall vt_mm_GetLobbyMemberLimit(void* self, void* edx, UINT64 steamIDLobby) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) return g_lobbies[i].max_players;
    typedef int (__fastcall *fn_t)(void*, void*, UINT64);
    return ((fn_t)g_real_mm_GetLobbyMemberLimit)(self, NULL, steamIDLobby);
}}

static int __fastcall vt_mm_RequestLobbyData(void* self, void* edx, UINT64 steamIDLobby) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) return 1;
    typedef int (__fastcall *fn_t)(void*, void*, UINT64);
    return ((fn_t)g_real_mm_RequestLobbyData)(self, NULL, steamIDLobby);
}}

static int __fastcall vt_mm_InviteUserToLobby(void* self, void* edx, UINT64 steamIDLobby, UINT64 steamIDInvitee) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) return 1;
    typedef int (__fastcall *fn_t)(void*, void*, UINT64, UINT64);
    return ((fn_t)g_real_mm_InviteUserToLobby)(self, NULL, steamIDLobby, steamIDInvitee);
}}

static int __fastcall vt_mm_SetLobbyType(void* self, void* edx, UINT64 steamIDLobby, int eLobbyType) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) return 1;
    typedef int (__fastcall *fn_t)(void*, void*, UINT64, int);
    return ((fn_t)g_real_mm_SetLobbyType)(self, NULL, steamIDLobby, eLobbyType);
}}

static int __fastcall vt_mm_SetLobbyJoinable(void* self, void* edx, UINT64 steamIDLobby, int bJoinable) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) return 1;
    typedef int (__fastcall *fn_t)(void*, void*, UINT64, int);
    return ((fn_t)g_real_mm_SetLobbyJoinable)(self, NULL, steamIDLobby, bJoinable);
}}

static UINT64 __fastcall vt_mm_GetLobbyOwner(void* self, void* edx, UINT64 steamIDLobby) {{
    (void)edx;
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby) return g_lobbies[i].host_steam_id;
    typedef UINT64 (__fastcall *fn_t)(void*, void*, UINT64);
    return ((fn_t)g_real_mm_GetLobbyOwner)(self, NULL, steamIDLobby);
}}

// x86 flat API hooks (no hidden return pointer on x86 — CSteamID returned in EDX:EAX)
static UINT64 flat_mm_GetLobbyByIndex(void* self, int iLobby) {{
    if (pfn_relay_connected && pfn_relay_connected() && iLobby >= 0 && iLobby < g_lobby_count && g_lobbies[iLobby].valid)
        return g_lobbies[iLobby].lobby_id;
    typedef UINT64 (__fastcall *fn_t)(void*, void*, int);
    return ((fn_t)g_real_mm_GetLobbyByIndex)(self, NULL, iLobby);
}}

static UINT64 flat_mm_GetLobbyMemberByIndex(void* self, UINT64 steamIDLobby, int iMember) {{
    for (int i = 0; i < MAX_RELAY_LOBBIES; i++)
        if (g_lobbies[i].valid && g_lobbies[i].lobby_id == steamIDLobby && iMember >= 0 && iMember < g_lobbies[i].num_members)
            return g_lobbies[i].members[iMember];
    typedef UINT64 (__fastcall *fn_t)(void*, void*, UINT64, int);
    return ((fn_t)g_real_mm_GetLobbyMemberByIndex)(self, NULL, steamIDLobby, iMember);
}}

static UINT64 flat_mm_GetLobbyOwner(void* self, UINT64 steamIDLobby) {{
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
            if (!g_real_mm_GetLobbyDataCount)   g_real_mm_GetLobbyDataCount = vtable[21];
            if (!g_real_mm_GetLobbyDataByIndex) g_real_mm_GetLobbyDataByIndex = vtable[22];
            if (!g_real_mm_GetLobbyMemberLimit)  g_real_mm_GetLobbyMemberLimit = vtable[32];
            if (!g_real_mm_RequestLobbyData)     g_real_mm_RequestLobbyData = vtable[28];
            if (!g_real_mm_InviteUserToLobby)    g_real_mm_InviteUserToLobby = vtable[16];
            if (!g_real_mm_SetLobbyType)         g_real_mm_SetLobbyType = vtable[33];
            if (!g_real_mm_SetLobbyJoinable)     g_real_mm_SetLobbyJoinable = vtable[34];
            vtable[4]  = (void*)vt_mm_RequestLobbyList;
            vtable[12] = (void*)vt_mm_GetLobbyByIndex;
            vtable[13] = (void*)vt_mm_CreateLobby;
            vtable[14] = (void*)vt_mm_JoinLobby;
            vtable[15] = (void*)vt_mm_LeaveLobby;
            vtable[16] = (void*)vt_mm_InviteUserToLobby;
            vtable[17] = (void*)vt_mm_GetNumLobbyMembers;
            vtable[18] = (void*)vt_mm_GetLobbyMemberByIndex;
            vtable[19] = (void*)vt_mm_GetLobbyData;
            vtable[20] = (void*)vt_mm_SetLobbyData;
            vtable[21] = (void*)vt_mm_GetLobbyDataCount;
            vtable[22] = (void*)vt_mm_GetLobbyDataByIndex;
            vtable[28] = (void*)vt_mm_RequestLobbyData;
            vtable[32] = (void*)vt_mm_GetLobbyMemberLimit;
            vtable[33] = (void*)vt_mm_SetLobbyType;
            vtable[34] = (void*)vt_mm_SetLobbyJoinable;
            vtable[35] = (void*)vt_mm_GetLobbyOwner;
            VirtualProtect(vtable, 128 * sizeof(void*), old, &old);
            InterlockedExchange(&g_mm_vtable_patched, 1);
            dlog("ISteamMatchmaking vtable patched (17 lobby hooks)");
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
static BYTE g_bloggedon_orig[HOOK_SIZE]; static BYTE* g_bloggedon_func = NULL;
static BYTE g_bissub_orig[HOOK_SIZE]; static BYTE* g_bissub_func = NULL;
static BYTE g_bissubapp_orig[HOOK_SIZE]; static BYTE* g_bissubapp_func = NULL;
static BYTE g_getpname_orig[HOOK_SIZE]; static BYTE* g_getpname_func = NULL;
static volatile LONG g_steam_api_hooked = 0;

static char g_persona_name[256] = "Player";
static volatile LONG g_persona_fetched = 0;

static unsigned int hooked_GetAppID(void* iface) {{
    DWORD id = g_spoof_getappid ? g_fake_appid : g_real_appid;
    dlog("GetAppID() -> %u", id);
    return id;
}}

static int hooked_BLoggedOn(void* iface) {{ return 1; }}

static int hooked_BIsSubscribed(void* iface) {{ return 1; }}

static int hooked_BIsSubscribedApp(void* iface, unsigned int appID) {{
    return 1;
}}

static int hooked_flat_BeginAuthSession(void* iface, const void* pAuthTicket, int cbAuthTicket, UINT64 steamID) {{
    dlog("FLAT BeginAuthSession(ticket=%p, len=%d, steamID=%llu) -> OK (forced)", pAuthTicket, cbAuthTicket, steamID);
    return 0;
}}

static void hooked_flat_EndAuthSession(void* iface, UINT64 steamID) {{
    dlog("FLAT EndAuthSession(%llu) -> no-op", steamID);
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
        strcpy(public_dir, "C:\\\\Users\\\\Public");
    snprintf(g_stats_dir, MAX_PATH, "%s\\\\Documents\\\\OnlineFix\\\\%u\\\\Stats",
             public_dir, g_real_appid);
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

// Hook SteamAPI_RestartAppIfNecessary - call real with fake AppID to register as Spacewar
static BYTE g_restart_orig[HOOK_SIZE]; static BYTE* g_restart_func = NULL;
static int __cdecl hooked_RestartAppIfNecessary(unsigned int appId) {{
    dlog("SteamAPI_RestartAppIfNecessary(%u) -> forced 0 (no restart)", appId);
    if (g_delay_fake_appid) apply_fake_appid();
    return 0; // Never restart — don't call real function (Goldberg may return true)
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
static CRITICAL_SECTION g_hook_cs;
static int g_hook_cs_init = 0;
static void hook_cs_init(void) {{ if (!g_hook_cs_init) {{ InitializeCriticalSection(&g_hook_cs); g_hook_cs_init = 1; }} }}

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
    if (_is_tramp(g_regcr_func)) {{
        ((fn_t)g_regcr_func)(pCallback, hAPICall);
    }} else {{
        hook_cs_init();
        EnterCriticalSection(&g_hook_cs);
        pmem(g_regcr_func, g_regcr_orig, HOOK_SIZE);
        ((fn_t)g_regcr_func)(pCallback, hAPICall);
        ihook(g_regcr_func, hooked_RegisterCallResult, g_regcr_orig, &g_regcr_func);
        LeaveCriticalSection(&g_hook_cs);
    }}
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
static volatile LONG g_steam_inited;  // defined later, forward decl for RunCallbacks fallback
static void post_steam_init(void);    // defined later, forward decl for RunCallbacks fallback
static void try_patch_mm_vtable(void); // forward decl for pump thread
static void dispatch_fake_callbacks(void); // forward decl for pump thread

// Background thread: waits for Steam to initialize, then forces post_steam_init
// if Init/RunCallbacks hooks never fired (proxy mode bypass).
static DWORD WINAPI proxy_init_watchdog(LPVOID param) {{
    (void)param;
    // Wait for game to settle after startup
    Sleep(3000);
    if (g_steam_inited) {{
        dlog("Watchdog: g_steam_inited=1 at 3s, skipping init");
        goto pump_loop;
    }}
    // Find the real DLL to call Init on
    HMODULE sapi = GetModuleHandleA(STEAMAPI_DLL_BASE "_o.dll");
    if (!sapi) sapi = GetModuleHandleA(STEAMAPI_DLL);
    if (!sapi) {{
        dlog("Watchdog: no steam_api module found, cannot init");
        return 0;
    }}
    // Check if Steam is already initialized
    typedef INT32 (__cdecl *pipe_t)(void);
    pipe_t pGetPipe = (pipe_t)GetProcAddress(sapi, "SteamAPI_GetHSteamPipe");
    INT32 pipe = pGetPipe ? pGetPipe() : 0;
    dlog("Watchdog: 3s check — sapi=%p pipe=%d g_steam_inited=%d", sapi, pipe, g_steam_inited);
    if (pipe == 0) {{
        // Steam not initialized — load steamclient64.dll and call Init ourselves
        // Init needs steamclient64.dll to establish IPC with the Steam client
        dlog("Watchdog: loading steamclient64.dll from %s", g_real_sc_path);
        HMODULE sc = GetModuleHandleA(STEAMCLIENT_DLL);
        if (!sc && g_real_sc_path[0]) {{
            // Add Steam dir to DLL search path so steamclient's dependencies resolve
            char dir[MAX_PATH];
            strcpy(dir, g_real_sc_path);
            char* sl = strrchr(dir, '\\\\');
            if (sl) *sl = 0;
            SetDllDirectoryA(dir);
            sc = LoadLibraryA(g_real_sc_path);
            SetDllDirectoryA(NULL);
        }}
        dlog("Watchdog: steamclient64.dll = %p", sc);
        // Use Spacewar AppID (480) — free for all Steam users
        dlog("Watchdog: setting SteamAppId=480 for Init");
        SetEnvironmentVariableA("SteamAppId", "480");
        SetEnvironmentVariableA("SteamGameId", "480");
        SetEnvironmentVariableA("SteamOverlayGameId", "480");
        // Temporarily unhook registry so Init can read real Steam paths
        if (g_regA_func) {{ pmem(g_regA_func, g_regA_orig, HOOK_SIZE); dlog("Watchdog: unhooked registry"); }}
        typedef int (__cdecl *init_t)(void);
        init_t pInit = (init_t)GetProcAddress(sapi, "SteamAPI_Init");
        if (pInit) {{
            dlog("Watchdog: calling SteamAPI_Init with AppID=480");
            int r = pInit();
            dlog("Watchdog: SteamAPI_Init returned %d", r);
            pipe = pGetPipe ? pGetPipe() : 0;
            dlog("Watchdog: pipe after Init = %d", pipe);
        }}
        // If Init failed, try manual steamclient connection
        if (pipe == 0 && sc) {{
            dlog("Watchdog: Init failed, trying manual steamclient...");
            typedef void* (__cdecl *ci_t)(const char*, int*);
            ci_t pCI = (ci_t)GetProcAddress(sc, "CreateInterface");
            if (pCI) {{
                int err = 0;
                void* client = pCI("SteamClient021", &err);
                if (!client) client = pCI("SteamClient020", &err);
                if (!client) client = pCI("SteamClient019", &err);
                dlog("Watchdog: CreateInterface -> client=%p err=%d", client, err);
                if (client) {{
                    void** vtbl = *(void***)client;
                    typedef INT32 (__cdecl *CreatePipe_t)(void*);
                    typedef INT32 (__cdecl *ConnectUser_t)(void*, INT32);
                    INT32 p = ((CreatePipe_t)vtbl[0])(client);
                    dlog("Watchdog: CreateSteamPipe -> %d", p);
                    if (p) {{
                        INT32 user = ((ConnectUser_t)vtbl[2])(client, p);
                        dlog("Watchdog: ConnectToGlobalUser(480) -> %d", user);
                        if (user > 0) {{
                            pipe = p;
                            dlog("Watchdog: Steam connected! pipe=%d user=%d. Retrying Init...", p, user);
                            // Now try Init again — steamclient has an active connection
                            int r2 = pInit ? pInit() : 0;
                            INT32 pipe2 = pGetPipe ? pGetPipe() : 0;
                            dlog("Watchdog: Init retry returned %d, pipe=%d", r2, pipe2);
                            if (pipe2 > 0) pipe = pipe2;
                            // Get sub-interfaces via ISteamClient vtable
                            // vtable[5]=GetISteamUser, [8]=GetISteamFriends, [9]=GetISteamUtils, [10]=GetISteamMatchmaking
                            typedef void* (__cdecl *GetIface4_t)(void*, INT32, INT32, const char*);
                            typedef void* (__cdecl *GetIface3_t)(void*, INT32, const char*);
                            void* iuser = ((GetIface4_t)vtbl[5])(client, user, p, "SteamUser023");
                            if (!iuser) iuser = ((GetIface4_t)vtbl[5])(client, user, p, "SteamUser022");
                            if (!iuser) iuser = ((GetIface4_t)vtbl[5])(client, user, p, "SteamUser021");
                            void* ifriends = ((GetIface4_t)vtbl[8])(client, user, p, "SteamFriends017");
                            if (!ifriends) ifriends = ((GetIface4_t)vtbl[8])(client, user, p, "SteamFriends015");
                            void* iutils = ((GetIface3_t)vtbl[9])(client, p, "SteamUtils010");
                            if (!iutils) iutils = ((GetIface3_t)vtbl[9])(client, p, "SteamUtils009");
                            void* imm = ((GetIface4_t)vtbl[10])(client, user, p, "SteamMatchMaking009");
                            if (!imm) imm = ((GetIface4_t)vtbl[10])(client, user, p, "SteamMatchMaking008");
                            dlog("Watchdog: ISteamUser=%p ISteamFriends=%p ISteamUtils=%p ISteamMatchmaking=%p",
                                 iuser, ifriends, iutils, imm);
                            // Init retry created new interfaces — but do NOT re-patch vtables
                            // Re-patching conflicts with GameOverlayRenderer64 hooks (UE4 crash)
                            dlog("Watchdog: Init retry got new interfaces (skipping re-patch to avoid overlay conflict)");
                        }}
                    }}
                }}
            }}
        }}
        // Re-hook registry
        if (g_regA_func) ihook(g_regA_func, hk_RegQueryValueExA, g_regA_orig, &g_regA_func);
    }}
    if (!g_steam_inited) {{
        dlog("Watchdog: forcing post_steam_init (pipe=%d)", pipe);
        post_steam_init();
    }}
pump_loop:
    // Become the callback pump thread — game's RunCallbacks bypasses our hooks
    // Use REAL DLL directly to avoid recursion through our hook
    dlog("Watchdog: entering callback pump loop (50ms interval)");
    LONG pump_count = 0;
    typedef void (__cdecl *rcb_t)(void);
    rcb_t pRealRCB = NULL;
    if (pipe > 0) {{
        HMODULE real_sa = GetModuleHandleA(STEAMAPI_DLL_BASE "_o.dll");
        if (!real_sa) real_sa = GetModuleHandleA(STEAMAPI_DLL);
        if (real_sa) pRealRCB = (rcb_t)GetProcAddress(real_sa, "SteamAPI_RunCallbacks");
        dlog("Watchdog: real RunCallbacks at %p (module %p)", pRealRCB, real_sa);
    }}
    for (;;) {{
        Sleep(50);
        pump_count++;
        // Pump relay network
        if (pfn_relay_pump) pfn_relay_pump();
        process_relay_control();
        // Dispatch fake callbacks (lobby results etc.)
        if (g_mm_vtable_patched) dispatch_fake_callbacks();
        // Also try patching vtables if not done yet
        try_patch_mm_vtable();
        // Call real RunCallbacks directly (NOT through our hook)
        if (pRealRCB) pRealRCB();
        if (pump_count <= 5 || (pump_count % 600) == 0)
            dlog("Pump tick #%ld (mm_patched=%d relay_pump=%p pipe=%d)", pump_count, g_mm_vtable_patched, pfn_relay_pump, pipe);
    }}
    return 0;
}}
static void try_patch_mm_vtable(void) {{
    if (g_mm_vtable_patched) return;
    HMODULE sa = GetModuleHandleA(STEAMAPI_DLL);
    if (!sa) return;
    typedef void* (*fn_mm_t)();
    fn_mm_t pMM = (fn_mm_t)GetProcAddress(sa, "SteamAPI_SteamMatchmaking_v009");
    void* mm = pMM ? pMM() : NULL;
    if (!mm) {{
        typedef void* (*fn_find_t)(int, const char*);
        typedef int (*fn_hsu_t)();
        fn_find_t pFind = (fn_find_t)GetProcAddress(sa, "SteamInternal_FindOrCreateUserInterface");
        fn_hsu_t pHSU = (fn_hsu_t)GetProcAddress(sa, "SteamAPI_GetHSteamUser");
        if (pFind && pHSU) {{ int hUser = pHSU(); if (hUser) mm = pFind(hUser, "SteamMatchmaking009"); }}
    }}
    if (!mm) return;
    if (InterlockedCompareExchange(&g_mm_vtable_patched, 1, 0) != 0) return;
    void** vtable = *(void***)mm;
    DWORD old;
    if (VirtualProtect(vtable, 128 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
        if (!g_real_mm_RequestLobbyList)    g_real_mm_RequestLobbyList = vtable[4];
        if (!g_real_mm_GetLobbyByIndex)     g_real_mm_GetLobbyByIndex = vtable[12];
        if (!g_real_mm_CreateLobby)         g_real_mm_CreateLobby = vtable[13];
        if (!g_real_mm_JoinLobby)           g_real_mm_JoinLobby = vtable[14];
        if (!g_real_mm_LeaveLobby)          g_real_mm_LeaveLobby = vtable[15];
        if (!g_real_mm_InviteUserToLobby)   g_real_mm_InviteUserToLobby = vtable[16];
        if (!g_real_mm_GetNumLobbyMembers)  g_real_mm_GetNumLobbyMembers = vtable[17];
        if (!g_real_mm_GetLobbyMemberByIndex) g_real_mm_GetLobbyMemberByIndex = vtable[18];
        if (!g_real_mm_GetLobbyData)        g_real_mm_GetLobbyData = vtable[19];
        if (!g_real_mm_SetLobbyData)        g_real_mm_SetLobbyData = vtable[20];
        if (!g_real_mm_GetLobbyDataCount)   g_real_mm_GetLobbyDataCount = vtable[21];
        if (!g_real_mm_GetLobbyDataByIndex) g_real_mm_GetLobbyDataByIndex = vtable[22];
        if (!g_real_mm_GetLobbyOwner)       g_real_mm_GetLobbyOwner = vtable[35];
        if (!g_real_mm_GetLobbyMemberLimit)  g_real_mm_GetLobbyMemberLimit = vtable[32];
        if (!g_real_mm_RequestLobbyData)     g_real_mm_RequestLobbyData = vtable[28];
        if (!g_real_mm_SetLobbyType)         g_real_mm_SetLobbyType = vtable[33];
        if (!g_real_mm_SetLobbyJoinable)     g_real_mm_SetLobbyJoinable = vtable[34];
        vtable[4]  = (void*)vt_mm_RequestLobbyList;
        vtable[12] = (void*)vt_mm_GetLobbyByIndex;
        vtable[13] = (void*)vt_mm_CreateLobby;
        vtable[14] = (void*)vt_mm_JoinLobby;
        vtable[15] = (void*)vt_mm_LeaveLobby;
        vtable[16] = (void*)vt_mm_InviteUserToLobby;
        vtable[17] = (void*)vt_mm_GetNumLobbyMembers;
        vtable[18] = (void*)vt_mm_GetLobbyMemberByIndex;
        vtable[19] = (void*)vt_mm_GetLobbyData;
        vtable[20] = (void*)vt_mm_SetLobbyData;
        vtable[21] = (void*)vt_mm_GetLobbyDataCount;
        vtable[22] = (void*)vt_mm_GetLobbyDataByIndex;
        vtable[28] = (void*)vt_mm_RequestLobbyData;
        vtable[32] = (void*)vt_mm_GetLobbyMemberLimit;
        vtable[33] = (void*)vt_mm_SetLobbyType;
        vtable[34] = (void*)vt_mm_SetLobbyJoinable;
        vtable[35] = (void*)vt_mm_GetLobbyOwner;
        VirtualProtect(vtable, 128 * sizeof(void*), old, &old);
        dlog("ISteamMatchmaking vtable patched (17 hooks) mm=%p", mm);
    }} else {{
        dlog("VirtualProtect failed for mm vtable");
    }}
}}
static volatile LONG g_managed_loaded = 0;
static void try_trigger_managed_loading(void) {{
    if (g_managed_loaded) return;
    if (InterlockedCompareExchange(&g_managed_loaded, 1, 0) != 0) return;
    HMODULE hWinmm = GetModuleHandleA("winmm.dll");
    if (hWinmm) {{
        typedef void (__cdecl *fn_lma)(void);
        fn_lma pLoadManaged = (fn_lma)GetProcAddress(hWinmm, "LoadManagedAssemblies");
        if (pLoadManaged) {{
            dlog("Triggering deferred managed assembly loading from RunCallbacks...");
            pLoadManaged();
        }}
    }}
}}

static void __cdecl hooked_RunCallbacks(void) {{
    LONG c = InterlockedIncrement(&g_runcb_count);
    if (c <= 3 || (c % 3000) == 0) dlog("RunCallbacks tick #%ld", c);
    // Trigger managed assembly loading on first callback tick
    if (c == 1) try_trigger_managed_loading();
    // Fallback: if Init hook never fired, run post_steam_init on first RunCallbacks
    // This handles proxy mode where the game calls Init through a path we can't hook
    if (!g_steam_inited && c == 1) {{
        dlog("Init hook never fired — running post_steam_init from RunCallbacks fallback");
        post_steam_init();
    }}
    try_patch_mm_vtable();
    // Pump relay on every RunCallbacks tick (games that don't use ManualDispatch)
    if (pfn_relay_pump) pfn_relay_pump();
    process_relay_control();
    dispatch_fake_callbacks();
    typedef void (__cdecl *fn_t)(void);
    if (_is_tramp(g_runcb_func)) {{
        ((fn_t)g_runcb_func)();
    }} else {{
        hook_cs_init();
        EnterCriticalSection(&g_hook_cs);
        pmem(g_runcb_func, g_runcb_orig, HOOK_SIZE);
        ((fn_t)g_runcb_func)();
        ihook(g_runcb_func, hooked_RunCallbacks, g_runcb_orig, &g_runcb_func);
        LeaveCriticalSection(&g_hook_cs);
    }}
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
    if (c <= 3 || (c % 3000) == 0) dlog("ManualDispatch_RunFrame tick #%ld pipe=%d", c, hSteamPipe);
    if (c == 1) try_trigger_managed_loading();
    try_patch_mm_vtable();
    process_relay_control();
    typedef void (__cdecl *fn_t)(INT32);
    if (_is_tramp(g_mdrf_func)) {{
        ((fn_t)g_mdrf_func)(hSteamPipe);
    }} else {{
        hook_cs_init();
        EnterCriticalSection(&g_hook_cs);
        pmem(g_mdrf_func, g_mdrf_orig, HOOK_SIZE);
        ((fn_t)g_mdrf_func)(hSteamPipe);
        ihook(g_mdrf_func, hooked_ManualDispatch_RunFrame, g_mdrf_orig, &g_mdrf_func);
        LeaveCriticalSection(&g_hook_cs);
    }}
}}

static SteamAPICallCompleted_t g_inject_completed;
static int g_injecting_fake = 0;

static int g_injecting_regular = 0;
static int g_injecting_regular_idx = -1;

static int __cdecl hooked_ManualDispatch_GetNextCallback(INT32 hSteamPipe, CallbackMsg_t* pCallbackMsg) {{
    typedef int (__cdecl *fn_gn_t)(INT32, CallbackMsg_t*);
    int r;
    if (_is_tramp(g_mdgn_func)) {{
        r = ((fn_gn_t)g_mdgn_func)(hSteamPipe, pCallbackMsg);
    }} else {{
        hook_cs_init();
        EnterCriticalSection(&g_hook_cs);
        pmem(g_mdgn_func, g_mdgn_orig, HOOK_SIZE);
        r = ((fn_gn_t)g_mdgn_func)(hSteamPipe, pCallbackMsg);
        ihook(g_mdgn_func, hooked_ManualDispatch_GetNextCallback, g_mdgn_orig, &g_mdgn_func);
        LeaveCriticalSection(&g_hook_cs);
    }}
    if (r) {{
        // Intercept ValidateAuthTicketResponse_t (callback 143) — force OK
        if (pCallbackMsg->m_iCallback == 143 && pCallbackMsg->m_cubParam >= 20) {{
            INT32* pResponse = (INT32*)(pCallbackMsg->m_pubParam + 8);
            if (*pResponse != 0) {{
                dlog("ValidateAuthTicketResponse: forcing %d -> OK (0)", *pResponse);
                *pResponse = 0;
            }}
        }}
        // Also intercept GSValidateAuthTicketResponse (callback 207 = gameserver version)
        if (pCallbackMsg->m_iCallback == 207 && pCallbackMsg->m_cubParam >= 20) {{
            INT32* pResponse = (INT32*)(pCallbackMsg->m_pubParam + 8);
            if (*pResponse != 0) {{
                dlog("GSValidateAuthTicketResponse: forcing %d -> OK (0)", *pResponse);
                *pResponse = 0;
            }}
        }}
        return r;
    }}
    // Real queue empty - inject pending regular callbacks first
    mm_init();
    EnterCriticalSection(&g_mm_cs);
    for (int i = 0; i < MAX_PENDING_CBS; i++) {{
        if (g_pending_cbs[i].pending) {{
            pCallbackMsg->m_hSteamUser = 0;
            pCallbackMsg->m_iCallback = g_pending_cbs[i].callback_id;
            pCallbackMsg->m_pubParam = g_pending_cbs[i].data;
            pCallbackMsg->m_cubParam = g_pending_cbs[i].data_size;
            g_injecting_regular = 1;
            g_injecting_regular_idx = i;
            LeaveCriticalSection(&g_mm_cs);
            dlog("Injecting regular callback %d", g_pending_cbs[i].callback_id);
            return 1;
        }}
    }}
    // Then inject fake SteamAPICall callbacks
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
            dlog("Injecting fake SteamAPICallCompleted: call=%llu cb_id=%d size=%d g_injecting_fake=%d",
                g_inject_completed.m_hAsyncCall, g_inject_completed.m_iCallback, g_inject_completed.m_cubParam, g_injecting_fake);
            return 1;
        }}
    }}
    LeaveCriticalSection(&g_mm_cs);
    return 0;
}}

static BYTE g_mdfl_orig[HOOK_SIZE]; static BYTE* g_mdfl_func = NULL;
static void __cdecl hooked_ManualDispatch_FreeLastCallback(INT32 hSteamPipe) {{
    if (g_injecting_regular) {{
        g_injecting_regular = 0;
        if (g_injecting_regular_idx >= 0 && g_injecting_regular_idx < MAX_PENDING_CBS) {{
            g_pending_cbs[g_injecting_regular_idx].pending = 0;
            g_pending_cb_count--;
        }}
        g_injecting_regular_idx = -1;
        return;
    }}
    if (g_injecting_fake) {{
        dlog("FreeLastCallback: handled fake callback, skipping real call");
        g_injecting_fake = 0;
        return;
    }}
    typedef void (__cdecl *fn_fl_t)(INT32);
    if (_is_tramp(g_mdfl_func)) {{
        ((fn_fl_t)g_mdfl_func)(hSteamPipe);
    }} else {{
        hook_cs_init();
        EnterCriticalSection(&g_hook_cs);
        pmem(g_mdfl_func, g_mdfl_orig, HOOK_SIZE);
        ((fn_fl_t)g_mdfl_func)(hSteamPipe);
        ihook(g_mdfl_func, hooked_ManualDispatch_FreeLastCallback, g_mdfl_orig, &g_mdfl_func);
        LeaveCriticalSection(&g_hook_cs);
    }}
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
            g_pending_fake_idx = -1;
            LeaveCriticalSection(&g_mm_cs);
            dlog("GetAPICallResult: delivered fake call=%llu cb_id=%d size=%d cubCB=%d g_injecting_fake=%d", hSteamAPICall, iCallbackExpected, sz, cubCallback, g_injecting_fake);
            if (iCallbackExpected == 510 && sz >= 4) {{
                UINT32 nLobbies = *(UINT32*)pCallback;
                dlog("  LobbyMatchList written: m_nLobbiesMatching=%u (bytes: %02X %02X %02X %02X)",
                    nLobbies, ((BYTE*)pCallback)[0], ((BYTE*)pCallback)[1], ((BYTE*)pCallback)[2], ((BYTE*)pCallback)[3]);
            }}
            return 1;
        }}
    }}
    LeaveCriticalSection(&g_mm_cs);
    typedef int (__cdecl *fn_ga_t)(INT32, UINT64, void*, int, int, int*);
    int r2;
    if (_is_tramp(g_mdga_func)) {{
        r2 = ((fn_ga_t)g_mdga_func)(hSteamPipe, hSteamAPICall, pCallback, cubCallback, iCallbackExpected, pbFailed);
    }} else {{
        hook_cs_init();
        EnterCriticalSection(&g_hook_cs);
        pmem(g_mdga_func, g_mdga_orig, HOOK_SIZE);
        r2 = ((fn_ga_t)g_mdga_func)(hSteamPipe, hSteamAPICall, pCallback, cubCallback, iCallbackExpected, pbFailed);
        ihook(g_mdga_func, hooked_ManualDispatch_GetAPICallResult, g_mdga_orig, &g_mdga_func);
        LeaveCriticalSection(&g_hook_cs);
    }}
    return r2;
}}

// Forward declarations for variables defined later (SteamAPI_Init hook + GPA hook)
static BYTE g_init_orig[HOOK_SIZE]; static BYTE* g_init_func = NULL;
static BYTE* g_init_trampoline = NULL; // non-NULL when using 5-byte short hook
static BYTE g_sint_orig[HOOK_SIZE]; static BYTE* g_sint_func = NULL;
static BYTE* g_sint_trampoline = NULL;
static BYTE g_isr_orig[HOOK_SIZE]; static BYTE* g_isr_func = NULL;
static BYTE g_bauth_orig[HOOK_SIZE]; static BYTE* g_bauth_func = NULL;
static BYTE g_eauth_orig[HOOK_SIZE]; static BYTE* g_eauth_func = NULL;
static volatile LONG g_skip_gpa_redirect = 0;
static int __cdecl hooked_SteamAPI_Init(void);
static int __cdecl hooked_SteamInternal_Init(const char* versions, void* errMsg);
static int __cdecl hooked_IsSteamRunning(void);
static void post_steam_init(void);
static void reapply_hook_if_removed(BYTE* func, void* hook_fn, const char* name);

static int _addr_already_hooked(BYTE** list, int count, BYTE* addr) {{
    int i;
    for (i = 0; i < count; i++) {{ if (list[i] == addr) return 1; }}
    return 0;
}}

static void hook_steam_api(HMODULE steam_api) {{
    if (InterlockedCompareExchange(&g_steam_api_hooked, 1, 0) != 0) return;

    // Prevent GPA redirect from returning our hook addresses while we're
    // resolving the original function addresses via GetProcAddress
    InterlockedExchange(&g_skip_gpa_redirect, 1);

    // Detect Goldberg: check DLL file size. Real Goldberg is 5-13MB, real Valve is <500KB.
    // Export count is unreliable: real Valve steam_api64.dll has 690-1096 exports (varies by version),
    // overlapping with Goldberg's ~1000-2000. File size is definitive.
    int is_goldberg_api = 0;
    {{
        PIMAGE_DOS_HEADER dos = (PIMAGE_DOS_HEADER)steam_api;
        PIMAGE_NT_HEADERS nt = (PIMAGE_NT_HEADERS)((BYTE*)steam_api + dos->e_lfanew);
        DWORD image_size = nt->OptionalHeader.SizeOfImage;
        if (image_size > 2 * 1024 * 1024) is_goldberg_api = 1;
        DWORD exp_rva = nt->OptionalHeader.DataDirectory[0].VirtualAddress;
        DWORD num_exports = 0;
        if (exp_rva) {{
            PIMAGE_EXPORT_DIRECTORY exp_dir = (PIMAGE_EXPORT_DIRECTORY)((BYTE*)steam_api + exp_rva);
            num_exports = exp_dir->NumberOfNames;
        }}
        g_steam_api_base = (BYTE*)steam_api;
        g_steam_api_size = image_size;
        dlog("steam_api detection: SizeOfImage=%u (%u KB), exports=%u -> %s",
             image_size, image_size/1024, num_exports, is_goldberg_api ? "GOLDBERG" : "REAL VALVE");
    }}

    // Default: full hook mode for all games. fn_size_ok now properly detects JMP thunks
    // and routes them to 5-byte short hooks, so no more adjacent function corruption.
    // Goldberg APIs use lightweight mode (Goldberg handles ownership internally).
    int use_proxy = 0;  // hook mode is default
    if (is_goldberg_api) use_proxy = 1;  // Goldberg handles its own ownership checks
    if (g_force_proxy) use_proxy = 1;    // explicit ForceProxy overrides

    if (use_proxy) {{
        if (is_goldberg_api)
            dlog("Goldberg steam_api detected (%s) - hooking only callbacks (Goldberg handles the rest)", STEAMAPI_DLL);
        else if (g_force_hook)
            dlog("BUG: ForceHookMode and ForceProxy both set - proxy wins");
        else
            dlog("Enhanced proxy mode (safe flat API hooks + callbacks)");
        // init_stats_paths() deferred to first use — CreateDirectoryA crashes on x86 during DllMain
        BYTE* fn;
        int hooked = 0;
        // In proxy/Goldberg mode, skip flat API hooks — Goldberg or proxy DLL handles Init/AppID/etc.
        // But we still need RestartAppIfNecessary (Goldberg returns true = "restart needed")
        // and callback dispatch hooks for relay lobby callbacks.
        fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_RestartAppIfNecessary");
        if (fn) hooked += try_hook_any(fn, hooked_RestartAppIfNecessary, g_restart_orig, &g_restart_func, "RestartAppIfNecessary (Goldberg/proxy)");
        // Also hook CSteamworks.dll wrapper (The Forest uses this instead of steam_api64 directly)
        {{
            HMODULE hCS = GetModuleHandleA("CSteamworks.dll");
            if (!hCS) hCS = GetModuleHandleA("CSteamworks");
            if (hCS) {{
                BYTE* csfn = (BYTE*)GetProcAddress(hCS, "RestartAppIfNecessary");
                if (csfn && csfn != fn) {{
                    static BYTE g_csrestart_orig[HOOK_SIZE]; static BYTE* g_csrestart_func = NULL;
                    hooked += try_hook_any(csfn, hooked_RestartAppIfNecessary, g_csrestart_orig, &g_csrestart_func, "CSteamworks RestartAppIfNecessary");
                }}
                BYTE* csisr = (BYTE*)GetProcAddress(hCS, "IsSteamRunning");
                if (csisr) {{
                    static BYTE g_csisr_orig[HOOK_SIZE]; static BYTE* g_csisr_func = NULL;
                    hooked += try_hook_any(csisr, hooked_IsSteamRunning, g_csisr_orig, &g_csisr_func, "CSteamworks IsSteamRunning");
                }}
            }}
        }}
        fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_IsSteamRunning");
        if (fn) hooked += try_hook_any(fn, hooked_IsSteamRunning, g_isr_orig, &g_isr_func, "IsSteamRunning (Goldberg/proxy)");
        fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_RegisterCallResult");
        if (fn) hooked += try_hook_any(fn, hooked_RegisterCallResult, g_regcr_orig, &g_regcr_func, "RegisterCallResult (proxy)");
        fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_RunCallbacks");
        if (fn) hooked += try_hook_any(fn, hooked_RunCallbacks, g_runcb_orig, &g_runcb_func, "RunCallbacks (proxy)");
        fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_ManualDispatch_RunFrame");
        if (fn) hooked += try_hook_any(fn, hooked_ManualDispatch_RunFrame, g_mdrf_orig, &g_mdrf_func, "ManualDispatch_RunFrame (proxy)");
        fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_ManualDispatch_GetNextCallback");
        if (fn) hooked += try_hook_any(fn, hooked_ManualDispatch_GetNextCallback, g_mdgn_orig, &g_mdgn_func, "ManualDispatch_GetNextCallback (proxy)");
        fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_ManualDispatch_GetAPICallResult");
        if (fn) hooked += try_hook_any(fn, hooked_ManualDispatch_GetAPICallResult, g_mdga_orig, &g_mdga_func, "ManualDispatch_GetAPICallResult (proxy)");
        fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_ManualDispatch_FreeLastCallback");
        if (fn) hooked += try_hook_any(fn, hooked_ManualDispatch_FreeLastCallback, g_mdfl_orig, &g_mdfl_func, "ManualDispatch_FreeLastCallback (proxy)");
        // NOTE: Do NOT hook flat API functions (BLoggedOn, GetAppID, BIsSubscribed etc) in proxy mode.
        // Real Valve flat API exports are tiny thunks (~7 bytes) and our 14-byte inline hook
        // overwrites adjacent functions (e.g. IsSteamRunningOnSteamDeck), causing crashes.
        // The real Steam API already handles these correctly when Steam is running.
        // Hook ALL Init variants in proxy mode — post_steam_init() patches ISteamMatchmaking,
        // ISteamApps, ISteamUtils vtables which are REQUIRED for multiplayer/lobby/ownership.
        // Games use different Init functions depending on SDK version.
        fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_Init");
        if (fn) hooked += try_hook_any(fn, hooked_SteamAPI_Init, g_init_orig, &g_init_func, "SteamAPI_Init (proxy)");
        if (!g_init_func) {{
            fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_InitFlat");
            if (fn) hooked += try_hook_any(fn, hooked_SteamAPI_Init, g_init_orig, &g_init_func, "SteamAPI_InitFlat (proxy)");
        }}
        fn = (BYTE*)GetProcAddress(steam_api, "SteamInternal_SteamAPI_Init");
        if (fn) hooked += try_hook_any(fn, hooked_SteamInternal_Init, g_sint_orig, &g_sint_func, "SteamInternal_Init (proxy)");
        dlog("Proxy mode: %d hooks on proxy DLL (callbacks + Init, no flat API hooks)", hooked);
        // CRITICAL FIX: Also hook the REAL steam_api DLL (steam_api64_o.dll).
        // The proxy DLL forwards calls to the real DLL, but the game may bypass our
        // proxy hooks entirely (IAT resolves to asm stubs, not C functions).
        // Hooking the real DLL catches everything regardless of call path.
        {{
            char real_name[MAX_PATH];
            snprintf(real_name, MAX_PATH, STEAMAPI_DLL_BASE "_o.dll");
            HMODULE real_api = GetModuleHandleA(real_name);
            if (!real_api) {{
                // Try full path
                char real_path[MAX_PATH];
                char dir[MAX_PATH];
                strcpy(dir, g_our_path);
                char* sl = strrchr(dir, '\\\\');
                if (sl) *sl = 0;
                snprintf(real_path, MAX_PATH, "%s\\\\" STEAMAPI_DLL_BASE "_o.dll", dir);
                real_api = LoadLibraryA(real_path);
            }}
            if (real_api && real_api != steam_api) {{
                int rh = 0;
                BYTE* rfn;
                // Update steam_api base/size to real DLL for _is_tramp checks
                PIMAGE_DOS_HEADER rdos = (PIMAGE_DOS_HEADER)real_api;
                PIMAGE_NT_HEADERS rnt = (PIMAGE_NT_HEADERS)((BYTE*)real_api + rdos->e_lfanew);
                g_steam_api_base = (BYTE*)real_api;
                g_steam_api_size = rnt->OptionalHeader.SizeOfImage;
                rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_RestartAppIfNecessary");
                if (rfn) rh += try_hook_any(rfn, hooked_RestartAppIfNecessary, g_restart_orig, &g_restart_func, "RestartAppIfNecessary (real)");
                rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_RegisterCallResult");
                if (rfn) rh += try_hook_any(rfn, hooked_RegisterCallResult, g_regcr_orig, &g_regcr_func, "RegisterCallResult (real)");
                rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_RunCallbacks");
                if (rfn) rh += try_hook_any(rfn, hooked_RunCallbacks, g_runcb_orig, &g_runcb_func, "RunCallbacks (real)");
                rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_ManualDispatch_RunFrame");
                if (rfn) rh += try_hook_any(rfn, hooked_ManualDispatch_RunFrame, g_mdrf_orig, &g_mdrf_func, "ManualDispatch_RunFrame (real)");
                rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_ManualDispatch_GetNextCallback");
                if (rfn) rh += try_hook_any(rfn, hooked_ManualDispatch_GetNextCallback, g_mdgn_orig, &g_mdgn_func, "ManualDispatch_GetNextCallback (real)");
                rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_ManualDispatch_GetAPICallResult");
                if (rfn) rh += try_hook_any(rfn, hooked_ManualDispatch_GetAPICallResult, g_mdga_orig, &g_mdga_func, "ManualDispatch_GetAPICallResult (real)");
                rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_ManualDispatch_FreeLastCallback");
                if (rfn) rh += try_hook_any(rfn, hooked_ManualDispatch_FreeLastCallback, g_mdfl_orig, &g_mdfl_func, "ManualDispatch_FreeLastCallback (real)");
                rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_IsSteamRunning");
                if (rfn) rh += try_hook_any(rfn, hooked_IsSteamRunning, g_isr_orig, &g_isr_func, "IsSteamRunning (real)");
                rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_Init");
                if (rfn) rh += try_hook_any(rfn, hooked_SteamAPI_Init, g_init_orig, &g_init_func, "SteamAPI_Init (real)");
                if (!g_init_func) {{
                    rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_InitFlat");
                    if (rfn) rh += try_hook_any(rfn, hooked_SteamAPI_Init, g_init_orig, &g_init_func, "SteamAPI_InitFlat (real)");
                }}
                rfn = (BYTE*)GetProcAddress(real_api, "SteamInternal_SteamAPI_Init");
                if (rfn) rh += try_hook_any(rfn, hooked_SteamInternal_Init, g_sint_orig, &g_sint_func, "SteamInternal_Init (real)");
                rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_ISteamUser_BeginAuthSession");
                if (rfn) rh += try_hook_any(rfn, hooked_flat_BeginAuthSession, g_bauth_orig, &g_bauth_func, "BeginAuthSession (real)");
                rfn = (BYTE*)GetProcAddress(real_api, "SteamAPI_ISteamUser_EndAuthSession");
                if (rfn) rh += try_hook_any(rfn, hooked_flat_EndAuthSession, g_eauth_orig, &g_eauth_func, "EndAuthSession (real)");
                dlog("Proxy mode: %d additional hooks on real DLL (%s) at %p", rh, real_name, real_api);
            }} else if (!real_api) {{
                dlog("WARNING: real DLL " STEAMAPI_DLL_BASE "_o.dll not found for proxy hooks");
            }}
        }}
        // Remove LoadLibrary hooks in proxy mode — not needed (steam_api already loaded)
        // and they cause stack overflow on .NET Core games (hundreds of DLL loads)
        if (g_loadA_func) {{ pmem(g_loadA_func, g_loadA_orig, HOOK_SIZE); g_loadA_func = NULL; dlog("Removed LoadLibraryA hook (proxy mode)"); }}
        if (g_loadW_func) {{ pmem(g_loadW_func, g_loadW_orig, HOOK_SIZE); g_loadW_func = NULL; dlog("Removed LoadLibraryW hook (proxy mode)"); }}
        if (g_loadExW_func) {{ pmem(g_loadExW_func, g_loadExW_orig, HOOK_SIZE); g_loadExW_func = NULL; dlog("Removed LoadLibraryExW hook (proxy mode)"); }}
        // Start watchdog/pump thread — also retries Steam init if Init hook doesn't fire
        CreateThread(NULL, 0, proxy_init_watchdog, NULL, 0, NULL);
        dlog("Started proxy pump thread");
        InterlockedExchange(&g_skip_gpa_redirect, 0);
        return;
    }}

    dlog("Hooking steam_api at %p (full hook mode)", steam_api);
    BYTE* fn;
    int hooked = 0, skipped = 0, short_jmp = 0;
    // Track hooked addresses to avoid double-hooking aliased exports
    // (Valve's steam_api exports multiple names pointing to the same thunk)
    BYTE* hooked_addrs[64]; int n_hooked_addrs = 0;
    {{ int _i; for (_i = 0; _i < 64; _i++) hooked_addrs[_i] = NULL; }}
    #define ADDR_ALREADY_HOOKED(a) _addr_already_hooked(hooked_addrs, n_hooked_addrs, (a))
    #define ADDR_RECORD(a) do {{ if (n_hooked_addrs < 64) hooked_addrs[n_hooked_addrs++] = (a); }} while(0)

#ifdef _WIN64
#define TRY_HOOK(export_name, hook_fn, orig_buf, func_ptr, label) \\
    fn = (BYTE*)GetProcAddress(steam_api, export_name); \\
    if (fn) {{ \\
        if (ADDR_ALREADY_HOOKED(fn)) {{ \\
            dlog("SKIPPED %s (address %p already hooked by another export)", label, fn); skipped++; \\
        }} else if (fn_size_ok(fn, HOOK_SIZE)) {{ \\
            ihook(fn, hook_fn, orig_buf, &func_ptr); \\
            ADDR_RECORD(fn); \\
            dlog("Hooked %s", label); hooked++; \\
        }} else {{ \\
            BYTE* _tramp = install_short_hook(fn, hook_fn); \\
            if (_tramp) {{ \\
                func_ptr = _tramp; ADDR_RECORD(fn); \\
                dlog("Hooked %s (short-jmp trampoline)", label); hooked++; short_jmp++; \\
            }} else {{ \\
                dlog("SKIPPED %s (function too small for any hook)", label); skipped++; \\
            }} \\
        }} \\
    }}
#define TRY_SHORT_HOOK(export_name, hook_fn, orig_buf, func_ptr, label) \\
    fn = (BYTE*)GetProcAddress(steam_api, export_name); \\
    if (fn) {{ \\
        if (ADDR_ALREADY_HOOKED(fn)) {{ \\
            dlog("SKIPPED %s (address %p already hooked by another export)", label, fn); skipped++; \\
        }} else {{ \\
            BYTE* _tramp = install_short_hook(fn, hook_fn); \\
            if (_tramp) {{ \\
                func_ptr = _tramp; ADDR_RECORD(fn); \\
                dlog("Hooked %s (safe 5-byte)", label); hooked++; short_jmp++; \\
            }} else {{ \\
                dlog("SKIPPED %s (short hook failed)", label); skipped++; \\
            }} \\
        }} \\
    }}
#else
#define TRY_HOOK(export_name, hook_fn, orig_buf, func_ptr, label) \\
    fn = (BYTE*)GetProcAddress(steam_api, export_name); \\
    if (fn) {{ \\
        if (ADDR_ALREADY_HOOKED(fn)) {{ \\
            dlog("SKIPPED %s (address %p already hooked by another export)", label, fn); skipped++; \\
        }} else if (fn_size_ok(fn, HOOK_SIZE)) {{ \\
            ihook(fn, hook_fn, orig_buf, &func_ptr); \\
            ADDR_RECORD(fn); \\
            dlog("Hooked %s", label); hooked++; \\
        }} else {{ \\
            BYTE* _tramp = install_short_hook_x86(fn, hook_fn); \\
            if (_tramp) {{ \\
                func_ptr = _tramp; ADDR_RECORD(fn); \\
                dlog("Hooked %s (short-jmp trampoline)", label); hooked++; short_jmp++; \\
            }} else {{ \\
                dlog("SKIPPED %s (function too small for any hook)", label); skipped++; \\
            }} \\
        }} \\
    }}
#define TRY_SHORT_HOOK(export_name, hook_fn, orig_buf, func_ptr, label) \\
    fn = (BYTE*)GetProcAddress(steam_api, export_name); \\
    if (fn) {{ \\
        if (ADDR_ALREADY_HOOKED(fn)) {{ \\
            dlog("SKIPPED %s (address %p already hooked by another export)", label, fn); skipped++; \\
        }} else {{ \\
            BYTE* _tramp = install_short_hook_x86(fn, hook_fn); \\
            if (_tramp) {{ \\
                func_ptr = _tramp; ADDR_RECORD(fn); \\
                dlog("Hooked %s (safe 5-byte)", label); hooked++; short_jmp++; \\
            }} else {{ \\
                dlog("SKIPPED %s (short hook failed)", label); skipped++; \\
            }} \\
        }} \\
    }}
#endif

    TRY_HOOK("SteamAPI_RestartAppIfNecessary", hooked_RestartAppIfNecessary, g_restart_orig, g_restart_func, "RestartAppIfNecessary")
    // NO flat API thunks hooked here (ISteamUser_*, ISteamApps_*, ISteamUserStats_*, ISteamNetworking_*).
    // Valve's linker uses ICF (Identical COMDAT Folding) — merges thunks with identical machine code
    // into a single address. Hooking one flat API thunk silently hooks ALL functions with the same bytes.
    // All per-interface functions are handled safely via vtable patching after SteamAPI_Init.

    // Callback dispatch hooks (needed for lobby callback delivery)
    TRY_HOOK("SteamAPI_RegisterCallResult", hooked_RegisterCallResult, g_regcr_orig, g_regcr_func, "RegisterCallResult")
    TRY_HOOK("SteamAPI_RunCallbacks", hooked_RunCallbacks, g_runcb_orig, g_runcb_func, "RunCallbacks")

    // ManualDispatch hooks (Steamworks.NET uses this instead of RunCallbacks)
    TRY_HOOK("SteamAPI_ManualDispatch_RunFrame", hooked_ManualDispatch_RunFrame, g_mdrf_orig, g_mdrf_func, "ManualDispatch_RunFrame")
    TRY_HOOK("SteamAPI_ManualDispatch_GetNextCallback", hooked_ManualDispatch_GetNextCallback, g_mdgn_orig, g_mdgn_func, "ManualDispatch_GetNextCallback")
    TRY_HOOK("SteamAPI_ManualDispatch_GetAPICallResult", hooked_ManualDispatch_GetAPICallResult, g_mdga_orig, g_mdga_func, "ManualDispatch_GetAPICallResult")
    TRY_HOOK("SteamAPI_ManualDispatch_FreeLastCallback", hooked_ManualDispatch_FreeLastCallback, g_mdfl_orig, g_mdfl_func, "ManualDispatch_FreeLastCallback")

#undef TRY_HOOK

    // Hook SteamAPI_Init — the KEY hook. After SteamAPI_Init returns, steamclient
    // has done its integrity checks (removing our inline hooks). We re-install them
    // and patch the ISteamMatchmaking vtable in heap memory.
    fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_Init");
    if (fn && fn_size_ok(fn, HOOK_SIZE)) {{
        ihook(fn, hooked_SteamAPI_Init, g_init_orig, &g_init_func);
        dlog("Hooked SteamAPI_Init (14-byte inline)");
        hooked++;
    }} else if (fn) {{
#ifdef _WIN64
        // Function too small for 14-byte hook — try 5-byte short JMP with nearby trampoline
        g_init_trampoline = install_short_hook(fn, (void*)hooked_SteamAPI_Init);
        if (g_init_trampoline) {{
            g_init_func = fn; // save for reference
            dlog("Hooked SteamAPI_Init (5-byte short JMP, trampoline=%p)", g_init_trampoline);
            hooked++;
        }} else {{
            dlog("FAILED SteamAPI_Init hook (14-byte too big, 5-byte short JMP also failed)");
            skipped++;
        }}
#else
        dlog("SKIPPED SteamAPI_Init (function too small for %d-byte hook)", HOOK_SIZE);
        skipped++;
#endif
    }}
    // Also try SteamAPI_InitFlat (newer Steamworks versions)
    fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_InitFlat");
    if (fn && !g_init_func) {{
        if (fn_size_ok(fn, HOOK_SIZE)) {{
            ihook(fn, hooked_SteamAPI_Init, g_init_orig, &g_init_func);
            dlog("Hooked SteamAPI_InitFlat (14-byte inline)");
            hooked++;
        }}
#ifdef _WIN64
        else if (!g_init_trampoline) {{
            g_init_trampoline = install_short_hook(fn, (void*)hooked_SteamAPI_Init);
            if (g_init_trampoline) {{
                g_init_func = fn;
                dlog("Hooked SteamAPI_InitFlat (5-byte short JMP, trampoline=%p)", g_init_trampoline);
                hooked++;
            }}
        }}
#endif
    }}

    // Hook SteamInternal_SteamAPI_Init (GodotSteam and newer engines call this instead of InitFlat)
    fn = (BYTE*)GetProcAddress(steam_api, "SteamInternal_SteamAPI_Init");
    if (fn) {{
        if (fn_size_ok(fn, HOOK_SIZE)) {{
            ihook(fn, hooked_SteamInternal_Init, g_sint_orig, &g_sint_func);
            dlog("Hooked SteamInternal_SteamAPI_Init (14-byte inline)");
            hooked++;
        }}
#ifdef _WIN64
        else {{
            g_sint_trampoline = install_short_hook(fn, (void*)hooked_SteamInternal_Init);
            if (g_sint_trampoline) {{
                g_sint_func = fn;
                dlog("Hooked SteamInternal_SteamAPI_Init (5-byte short JMP, trampoline=%p)", g_sint_trampoline);
                hooked++;
            }} else {{
                dlog("FAILED SteamInternal_SteamAPI_Init hook");
                skipped++;
            }}
        }}
#endif
    }}

    // Hook SteamAPI_IsSteamRunning — always return true (games check this before init)
    fn = (BYTE*)GetProcAddress(steam_api, "SteamAPI_IsSteamRunning");
    if (fn) {{
        if (fn_size_ok(fn, HOOK_SIZE)) {{
            ihook(fn, hooked_IsSteamRunning, g_isr_orig, &g_isr_func);
            dlog("Hooked SteamAPI_IsSteamRunning (14-byte inline)");
            hooked++;
        }}
#ifdef _WIN64
        else {{
            BYTE* tramp = install_short_hook(fn, (void*)hooked_IsSteamRunning);
            if (tramp) {{
                g_isr_func = fn;
                dlog("Hooked SteamAPI_IsSteamRunning (5-byte short JMP)");
                hooked++;
            }} else {{
                dlog("FAILED SteamAPI_IsSteamRunning hook");
                skipped++;
            }}
        }}
#endif
    }}

    InterlockedExchange(&g_skip_gpa_redirect, 0);
    dlog("Hook mode: %d hooked (%d via short-jmp), %d skipped (too small). Stats dir: %s", hooked, short_jmp, skipped, g_stats_dir);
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

    vlog("steamclient CreateInterface('%s') -> %p", name, result);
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
        // Proactively get ISteamClient in case CreateInterface was already called
        // Try common version strings
        {{
            typedef void* (__cdecl *fn_ci_t)(const char*, int*);
            static const char* versions[] = {{"SteamClient021","SteamClient020","SteamClient019","SteamClient018","SteamClient017",NULL}};
            for (int v = 0; versions[v]; v++) {{
                // Unhook briefly to call original
                if (g_ci_func) pmem(g_ci_func, g_ci_orig, HOOK_SIZE);
                void* client = ((fn_ci_t)g_ci_func)(versions[v], NULL);
                if (g_ci_func) ihook(g_ci_func, hk_real_CreateInterface, g_ci_orig, &g_ci_func);
                if (client) {{
                    dlog("Proactively got ISteamClient via %s -> %p", versions[v], client);
                    hook_steamclient_vtable(client);
                    break;
                }}
            }}
        }}
    }}
    // Block Steam_TerminateGameConnection (crashes in gethostbyname->strncpy on shutdown)
    fn = (BYTE*)GetProcAddress(sc, "Steam_TerminateGameConnection");
    if (fn) {{
        ihook(fn, hk_Steam_TerminateGameConnection, g_tgc_orig, &g_tgc_func);
        dlog("Hooked steamclient64.dll Steam_TerminateGameConnection at %p (crash prevention)", fn);
    }}
    // Also store for lazy loading
    g_real_sc = sc;
    // Trigger managed assembly loading early (before game's PlayFab auth)
    try_trigger_managed_loading();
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
        // Also try Plugins/ without arch subfolder (some Unity games put it there)
        snprintf(path, MAX_PATH, "%s\\\\%s\\\\Plugins\\\\" STEAMAPI_DLL, dir, fd.cFileName);
        r = LoadLibraryA(path);
        if (r) {{ dlog("Fallback loaded %s from Unity Plugins (no arch subfolder)", STEAMAPI_DLL); return r; }}
    }}

    return NULL;
}}

static volatile LONG g_lla_count = 0;
static volatile int g_lla_depth = 0;
static HMODULE WINAPI hk_LoadLibraryA(LPCSTR lpFileName) {{
    if (g_lla_depth > 0) {{
        if (g_loadA_func) pmem(g_loadA_func, g_loadA_orig, HOOK_SIZE);
        HMODULE r = LoadLibraryA(lpFileName);
        if (g_loadA_func) ihook(g_loadA_func, hk_LoadLibraryA, g_loadA_orig, &g_loadA_func);
        return r;
    }}
    g_lla_depth++;
    if (lpFileName && (strstr(lpFileName, "steam") || strstr(lpFileName, "Steam"))) {{
        LONG n = InterlockedIncrement(&g_lla_count);
        if (n <= 20) dlog("LoadLibraryA: '%s'", lpFileName);
        else if (n == 21) dlog("LoadLibraryA: (suppressing further steam load logs)");
    }}
    if (g_loadA_func) pmem(g_loadA_func, g_loadA_orig, HOOK_SIZE);
    HMODULE r = LoadLibraryA(lpFileName);
    // Fallback: if steam_api DLL not found, search common paths
    if (!r && lpFileName && is_steam_api(lpFileName)) {{
        dlog("LoadLibraryA: %s not found, trying fallback paths", lpFileName);
        r = try_load_steam_api_fallback();
    }}
    if (g_loadA_func) ihook(g_loadA_func, hk_LoadLibraryA, g_loadA_orig, &g_loadA_func);
    if (!g_skip_steam_hooks) {{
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
    }}
    // Fallback: check if steamclient appeared (might be loaded by another thread)
    if (g_delay_fake_appid && !g_fake_appid_applied) {{
        HMODULE sc = GetModuleHandleA(STEAMCLIENT_DLL);
        if (sc && !g_real_sc) {{
            dlog("steamclient64.dll detected at %p (missed load)", sc);
            g_real_sc = sc;
            if (!g_skip_steam_hooks) hook_steamclient_ci(sc);
        }}
    }}
    g_lla_depth--;
    return r;
}}

static volatile LONG g_llw_count = 0;
static volatile int g_llw_depth = 0;
static HMODULE WINAPI hk_LoadLibraryW(LPCWSTR lpFileName) {{
    if (g_llw_depth > 0) {{
        if (g_loadW_func) pmem(g_loadW_func, g_loadW_orig, HOOK_SIZE);
        HMODULE r = LoadLibraryW(lpFileName);
        if (g_loadW_func) ihook(g_loadW_func, hk_LoadLibraryW, g_loadW_orig, &g_loadW_func);
        return r;
    }}
    g_llw_depth++;
    if (lpFileName) {{
        char narrow[512];
        WideCharToMultiByte(CP_ACP, 0, lpFileName, -1, narrow, sizeof(narrow), NULL, NULL);
        if (strstr(narrow, "steam") || strstr(narrow, "Steam") || strstr(narrow, "godot")) {{
            LONG n = InterlockedIncrement(&g_llw_count);
            if (n <= 20) dlog("LoadLibraryW: '%s'", narrow);
            else if (n == 21) dlog("LoadLibraryW: (suppressing further steam/godot load logs)");
        }}
    }}
    if (g_loadW_func) pmem(g_loadW_func, g_loadW_orig, HOOK_SIZE);
    HMODULE r = LoadLibraryW(lpFileName);
    // Fallback: if steam_api DLL not found, search common paths
    if (!r && lpFileName && is_steam_api_w(lpFileName)) {{
        dlog("LoadLibraryW: %S not found, trying fallback paths", lpFileName);
        r = try_load_steam_api_fallback();
    }}
    if (g_loadW_func) ihook(g_loadW_func, hk_LoadLibraryW, g_loadW_orig, &g_loadW_func);
    if (!g_skip_steam_hooks) {{
    if (r && is_steam_api_w(lpFileName)) hook_steam_api(r);
    if (r && !g_steam_api_hooked) {{
        HMODULE sa = GetModuleHandleA(STEAMAPI_DLL);
        if (sa) {{ dlog("LoadLibraryW: dep-check found %s!", STEAMAPI_DLL); hook_steam_api(sa); }}
    }}
    }}
    if (!r && lpFileName) {{
        char narrow[512];
        WideCharToMultiByte(CP_ACP, 0, lpFileName, -1, narrow, sizeof(narrow), NULL, NULL);
        if ((strstr(narrow, "steam") || strstr(narrow, "Steam") || strstr(narrow, "godot")) && !strstr(narrow, ".dll.dll"))
            dlog("LoadLibraryW FAILED: '%s' err=%lu", narrow, GetLastError());
    }}
    if (!g_skip_steam_hooks && r && is_steamclient_w(lpFileName)) {{
        dlog("steamclient64.dll loaded at %p (passthrough W)", r);
        g_real_sc = r;
        hook_steamclient_ci(r);
    }}
    g_llw_depth--;
    return r;
}}

static volatile LONG g_llexw_count = 0;
static volatile int g_llexw_depth = 0;
static HMODULE WINAPI hk_LoadLibraryExW(LPCWSTR lpFileName, HANDLE hFile, DWORD dwFlags) {{
    // Recursion guard: if already inside this hook on this thread, call real directly
    if (g_llexw_depth > 0) {{
        if (g_loadExW_func) pmem(g_loadExW_func, g_loadExW_orig, HOOK_SIZE);
        HMODULE r = LoadLibraryExW(lpFileName, hFile, dwFlags);
        if (g_loadExW_func) ihook(g_loadExW_func, hk_LoadLibraryExW, g_loadExW_orig, &g_loadExW_func);
        return r;
    }}
    g_llexw_depth++;
    if (lpFileName && !(dwFlags & (LOAD_LIBRARY_AS_DATAFILE | LOAD_LIBRARY_AS_IMAGE_RESOURCE))) {{
        char narrow[512];
        WideCharToMultiByte(CP_ACP, 0, lpFileName, -1, narrow, sizeof(narrow), NULL, NULL);
        if (strstr(narrow, "steam") || strstr(narrow, "Steam") || strstr(narrow, "godot")) {{
            LONG n = InterlockedIncrement(&g_llexw_count);
            if (n <= 20) dlog("LoadLibraryExW: '%s' flags=0x%lx", narrow, dwFlags);
            else if (n == 21) dlog("LoadLibraryExW: (suppressing further steam/godot load logs)");
        }}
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
        if (!g_skip_steam_hooks) {{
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
    }}
    g_llexw_depth--;
    return r;
}}

// ============ SteamAPI_Init HOOK (patches vtable AFTER steamclient integrity checks) ============
// g_steam_inited forward-declared above (near g_runcb_count); initialized here
// g_init_orig, g_init_func, g_skip_gpa_redirect declared as forward decls above hook_steam_api

// Shared post-init work: re-install hooks and patch vtables
static void post_steam_init(void) {{
    InterlockedExchange(&g_steam_inited, 1);
    dlog("Re-installing inline hooks removed by steamclient...");
    reapply_hook_if_removed(g_runcb_func, (void*)hooked_RunCallbacks, "RunCallbacks");
    reapply_hook_if_removed(g_mdrf_func, (void*)hooked_ManualDispatch_RunFrame, "ManualDispatch_RunFrame");
    reapply_hook_if_removed(g_mdgn_func, (void*)hooked_ManualDispatch_GetNextCallback, "ManualDispatch_GetNextCallback");
    reapply_hook_if_removed(g_mdga_func, (void*)hooked_ManualDispatch_GetAPICallResult, "ManualDispatch_GetAPICallResult");
    reapply_hook_if_removed(g_mdfl_func, (void*)hooked_ManualDispatch_FreeLastCallback, "ManualDispatch_FreeLastCallback");
    reapply_hook_if_removed(g_regcr_func, (void*)hooked_RegisterCallResult, "RegisterCallResult");
    dlog("Patching ISteamMatchmaking vtable...");
    try_patch_mm_vtable();

    // Directly patch ISteamApps vtable via global accessor
    // Games using SteamCorePro call SteamApps()->BIsSubscribed() through vtable,
    // not through flat API stubs. Our ISteamClient vtable hook only fires if the
    // game calls ISteamClient::GetISteamApps(), which SteamCorePro doesn't.
    {{
        HMODULE sapi = GetModuleHandleA(STEAMAPI_DLL);
        if (sapi) {{
            // Try versioned accessors (v008 is current, v007 for older games)
            const char* accessors[] = {{
                "SteamAPI_SteamApps_v009", "SteamAPI_SteamApps_v008",
                "SteamAPI_SteamApps_v007", "SteamApps", NULL
            }};
            for (int i = 0; accessors[i]; i++) {{
                typedef void* (__cdecl *acc_t)(void);
                acc_t fn = (acc_t)GetProcAddress(sapi, accessors[i]);
                if (fn) {{
                    void* apps = fn();
                    if (apps) {{
                        dlog("Got ISteamApps via %s = %p", accessors[i], apps);
                        void** vtable = *(void***)apps;
                        DWORD old;
                        if (VirtualProtect(vtable, 64 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
                            if (!g_real_BIsSubscribed) g_real_BIsSubscribed = vtable[0];
                            if (!g_real_BIsSubscribedApp) g_real_BIsSubscribedApp = vtable[6];
                            vtable[0] = (void*)wrapped_BIsSubscribed;
                            vtable[1] = (void*)wrapped_BIsLowViolence;
                            vtable[2] = (void*)wrapped_BIsCybercafe;
                            vtable[3] = (void*)wrapped_BIsVACBanned;
                            vtable[4] = (void*)wrapped_GetCurrentGameLanguage;
                            vtable[5] = (void*)wrapped_GetAvailableGameLanguages;
                            vtable[6] = (void*)wrapped_BIsSubscribedApp;
                            vtable[7] = (void*)wrapped_BIsSubscribedApp;
                            vtable[10] = (void*)wrapped_BIsSubscribedFromFamilySharing;
                            vtable[12] = (void*)wrapped_BIsTimedTrial;
                            VirtualProtect(vtable, 64 * sizeof(void*), old, &old);
                            dlog("ISteamApps vtable patched directly: slots 0-7,10,12");
                        }}
                        break;
                    }}
                }}
            }}
            // Also patch ISteamUtils for GetAppID
            const char* utils_acc[] = {{
                "SteamAPI_SteamUtils_v010", "SteamAPI_SteamUtils_v009",
                "SteamAPI_SteamUtils_v008", "SteamUtils", NULL
            }};
            for (int i = 0; utils_acc[i]; i++) {{
                typedef void* (__cdecl *acc_t)(void);
                acc_t fn = (acc_t)GetProcAddress(sapi, utils_acc[i]);
                if (fn) {{
                    void* utils = fn();
                    if (utils) {{
                        dlog("Got ISteamUtils via %s = %p", utils_acc[i], utils);
                        void** vtable = *(void***)utils;
                        DWORD old;
                        // GetAppID is slot 9 in ISteamUtils
                        if (VirtualProtect(vtable, 64 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
                            vtable[9] = (void*)wrapped_Utils_GetAppID;
                            VirtualProtect(vtable, 64 * sizeof(void*), old, &old);
                            dlog("ISteamUtils vtable patched directly: GetAppID -> %u", g_spoof_getappid ? g_fake_appid : g_real_appid);
                        }}
                        break;
                    }}
                }}
            }}
            // Patch ISteamUser vtable for auth bypass
            const char* user_acc[] = {{
                "SteamAPI_SteamUser_v023", "SteamAPI_SteamUser_v022",
                "SteamAPI_SteamUser_v021", "SteamAPI_SteamUser_v020",
                "SteamUser", NULL
            }};
            for (int i = 0; user_acc[i]; i++) {{
                typedef void* (__cdecl *acc_t)(void);
                acc_t fn = (acc_t)GetProcAddress(sapi, user_acc[i]);
                if (fn) {{
                    void* user = fn();
                    if (user) {{
                        dlog("Got ISteamUser via %s = %p", user_acc[i], user);
                        void** vtable = *(void***)user;
                        DWORD old;
                        if (VirtualProtect(vtable, 24 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {{
                            vtable[1] = (void*)wrapped_BIsSubscribed;  // BLoggedOn -> true (reuses bool wrapper)
                            vtable[12] = (void*)wrapped_BeginAuthSession;
                            vtable[13] = (void*)wrapped_EndAuthSession;
                            vtable[15] = (void*)wrapped_UserHasLicenseForApp;
                            VirtualProtect(vtable, 24 * sizeof(void*), old, &old);
                            dlog("ISteamUser vtable patched directly: BLoggedOn(1), BeginAuth(12), EndAuth(13), UserHasLicense(15)");
                        }}
                        break;
                    }}
                }}
            }}
        }}
    }}
}}

static int __cdecl hooked_SteamAPI_Init(void) {{
    dlog("=== SteamAPI_Init called ===");
    // Switch to fake AppID BEFORE real Init reads the env var
    if (g_delay_fake_appid) apply_fake_appid();
    typedef int (__cdecl *fn_t)(void);
    int r;
    if (g_init_trampoline) {{
        r = ((fn_t)g_init_trampoline)();
    }} else if (_is_tramp(g_init_func)) {{
        r = ((fn_t)g_init_func)();
    }} else {{
        hook_cs_init();
        EnterCriticalSection(&g_hook_cs);
        pmem(g_init_func, g_init_orig, HOOK_SIZE);
        r = ((fn_t)g_init_func)();
        LeaveCriticalSection(&g_hook_cs);
    }}
    dlog("=== SteamAPI_Init returned %d ===", r);
    if (r == 0) {{
        // Init failed — retry with manual steamclient connection
        // Block the game thread until Steam is connected, then retry Init
        dlog("SteamAPI_Init FAILED -> retrying with manual steamclient connection");
        HMODULE sc = GetModuleHandleA(STEAMCLIENT_DLL);
        if (!sc && g_real_sc_path[0]) {{
            char dir[MAX_PATH];
            strcpy(dir, g_real_sc_path);
            char* sl = strrchr(dir, '\\\\');
            if (sl) *sl = 0;
            SetDllDirectoryA(dir);
            sc = LoadLibraryA(g_real_sc_path);
            SetDllDirectoryA(NULL);
            dlog("Init retry: loaded steamclient64.dll = %p", sc);
        }}
        if (sc) {{
            SetEnvironmentVariableA("SteamAppId", "480");
            SetEnvironmentVariableA("SteamGameId", "480");
            // Temporarily unhook registry
            if (g_regA_func) pmem(g_regA_func, g_regA_orig, HOOK_SIZE);
            typedef void* (__cdecl *ci_t)(const char*, int*);
            ci_t pCI = (ci_t)GetProcAddress(sc, "CreateInterface");
            if (pCI) {{
                int err = 0;
                void* client = pCI("SteamClient021", &err);
                if (!client) client = pCI("SteamClient020", &err);
                if (client) {{
                    void** vtbl = *(void***)client;
                    typedef INT32 (__cdecl *CreatePipe_t)(void*);
                    typedef INT32 (__cdecl *ConnectUser_t)(void*, INT32);
                    // Retry loop — wait for Steam IPC to be ready (up to 10 seconds)
                    for (int attempt = 0; attempt < 50; attempt++) {{
                        INT32 p = ((CreatePipe_t)vtbl[0])(client);
                        INT32 u = p ? ((ConnectUser_t)vtbl[2])(client, p) : 0;
                        if (u > 0) {{
                            dlog("Init retry: Steam connected after %d attempts (pipe=%d user=%d)", attempt+1, p, u);
                            // Retry Init — connection is ready
                            typedef int (__cdecl *fn_t)(void);
                            int r2;
                            if (g_init_trampoline) {{
                                r2 = ((fn_t)g_init_trampoline)();
                            }} else if (_is_tramp(g_init_func)) {{
                                r2 = ((fn_t)g_init_func)();
                            }} else {{
                                hook_cs_init();
                                EnterCriticalSection(&g_hook_cs);
                                pmem(g_init_func, g_init_orig, HOOK_SIZE);
                                r2 = ((fn_t)g_init_func)();
                                LeaveCriticalSection(&g_hook_cs);
                            }}
                            dlog("Init retry: SteamAPI_Init returned %d", r2);
                            if (r2 != 0) {{
                                r = r2;
                                // Verify pipe
                                HMODULE sapi2 = GetModuleHandleA(STEAMAPI_DLL_BASE "_o.dll");
                                if (!sapi2) sapi2 = GetModuleHandleA(STEAMAPI_DLL);
                                if (sapi2) {{
                                    typedef INT32 (__cdecl *pipe_fn_t)(void);
                                    pipe_fn_t pGP = (pipe_fn_t)GetProcAddress(sapi2, "SteamAPI_GetHSteamPipe");
                                    INT32 rp = pGP ? pGP() : 0;
                                    dlog("Init retry: pipe=%d after successful Init", rp);
                                }}
                            }}
                            break;
                        }}
                        // Release pipe if we got one but no user
                        if (p) {{
                            typedef void (__cdecl *ReleasePipe_t)(void*, INT32);
                            ((ReleasePipe_t)vtbl[1])(client, p);
                        }}
                        if (attempt < 49) Sleep(200);
                    }}
                }}
            }}
            // Re-hook registry
            if (g_regA_func) ihook(g_regA_func, hk_RegQueryValueExA, g_regA_orig, &g_regA_func);
        }}
        if (r == 0) {{
            dlog("SteamAPI_Init FAILED after retries -> forcing success (1)");
            r = 1;
        }}
    }}
    // Timing fix: some games check BIsSubscribed BEFORE post_steam_init patches vtables.
    // Try to patch ISteamApps vtable RIGHT HERE if SteamApps accessor returns non-NULL.
    {{
        HMODULE sapi = GetModuleHandleA(STEAMAPI_DLL);
        if (sapi) {{
            const char* acc_names[] = {{
                "SteamAPI_SteamApps_v009", "SteamAPI_SteamApps_v008",
                "SteamAPI_SteamApps_v007", "SteamApps", NULL
            }};
            for (int i = 0; acc_names[i]; i++) {{
                typedef void* (__cdecl *acc_t)(void);
                acc_t fn = (acc_t)GetProcAddress(sapi, acc_names[i]);
                if (fn) {{
                    __try {{
                        void* apps = fn();
                        if (apps) {{
                            dlog("Early ISteamApps patch via %s = %p", acc_names[i], apps);
                            void** vtable = *(void***)apps;
                            DWORD old2;
                            if (VirtualProtect(vtable, 64 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old2)) {{
                                if (!g_real_BIsSubscribed) g_real_BIsSubscribed = vtable[0];
                                if (!g_real_BIsSubscribedApp) g_real_BIsSubscribedApp = vtable[6];
                                vtable[0] = (void*)wrapped_BIsSubscribed;
                                vtable[1] = (void*)wrapped_BIsLowViolence;
                                vtable[2] = (void*)wrapped_BIsCybercafe;
                                vtable[3] = (void*)wrapped_BIsVACBanned;
                                vtable[4] = (void*)wrapped_GetCurrentGameLanguage;
                                vtable[5] = (void*)wrapped_GetAvailableGameLanguages;
                                vtable[6] = (void*)wrapped_BIsSubscribedApp;
                                vtable[7] = (void*)wrapped_BIsSubscribedApp;
                                vtable[10] = (void*)wrapped_BIsSubscribedFromFamilySharing;
                                vtable[12] = (void*)wrapped_BIsTimedTrial;
                                VirtualProtect(vtable, 64 * sizeof(void*), old2, &old2);
                                dlog("Early ISteamApps vtable patched (timing fix)");
                            }}
                        }}
                    }} __except(EXCEPTION_EXECUTE_HANDLER) {{ }}
                    break;
                }}
            }}
        }}
    }}
    post_steam_init();

    // Trigger deferred managed assembly loading (Custom.dll etc.)
    {{
        HMODULE hWinmm = GetModuleHandleA("winmm.dll");
        if (hWinmm) {{
            typedef void (__cdecl *fn_lma)(void);
            fn_lma pLoadManaged = (fn_lma)GetProcAddress(hWinmm, "LoadManagedAssemblies");
            if (pLoadManaged) {{
                dlog("Triggering deferred managed assembly loading...");
                pLoadManaged();
            }}
        }}
    }}

    return r;
}}

static int __cdecl hooked_SteamInternal_Init(const char* versions, void* errMsg) {{
    dlog("=== SteamInternal_SteamAPI_Init called ===");
    if (g_delay_fake_appid) apply_fake_appid();
    typedef int (__cdecl *fn_t)(const char*, void*);
    int r;
    if (g_sint_trampoline) {{
        r = ((fn_t)g_sint_trampoline)(versions, errMsg);
    }} else if (_is_tramp(g_sint_func)) {{
        r = ((fn_t)g_sint_func)(versions, errMsg);
    }} else {{
        hook_cs_init();
        EnterCriticalSection(&g_hook_cs);
        pmem(g_sint_func, g_sint_orig, HOOK_SIZE);
        r = ((fn_t)g_sint_func)(versions, errMsg);
        LeaveCriticalSection(&g_hook_cs);
    }}
    dlog("=== SteamInternal_SteamAPI_Init returned %d ===", r);
    // ESteamAPIInitResult: 0 = OK, non-zero = failure (opposite of bool SteamAPI_Init)
    if (r != 0) {{
        if (errMsg) ((char*)errMsg)[0] = 0;
        dlog("SteamInternal_SteamAPI_Init FAILED (%d) -> forcing OK (0)", r);
        r = 0;
    }}
    // Same timing fix as hooked_SteamAPI_Init
    {{
        HMODULE sapi = GetModuleHandleA(STEAMAPI_DLL);
        if (sapi) {{
            const char* acc_names[] = {{
                "SteamAPI_SteamApps_v009", "SteamAPI_SteamApps_v008",
                "SteamAPI_SteamApps_v007", "SteamApps", NULL
            }};
            for (int i = 0; acc_names[i]; i++) {{
                typedef void* (__cdecl *acc_t)(void);
                acc_t fn = (acc_t)GetProcAddress(sapi, acc_names[i]);
                if (fn) {{
                    __try {{
                        void* apps = fn();
                        if (apps) {{
                            void** vtable = *(void***)apps;
                            DWORD old2;
                            if (VirtualProtect(vtable, 64 * sizeof(void*), PAGE_EXECUTE_READWRITE, &old2)) {{
                                if (!g_real_BIsSubscribed) g_real_BIsSubscribed = vtable[0];
                                if (!g_real_BIsSubscribedApp) g_real_BIsSubscribedApp = vtable[6];
                                vtable[0] = (void*)wrapped_BIsSubscribed;
                                vtable[1] = (void*)wrapped_BIsLowViolence;
                                vtable[2] = (void*)wrapped_BIsCybercafe;
                                vtable[3] = (void*)wrapped_BIsVACBanned;
                                vtable[4] = (void*)wrapped_GetCurrentGameLanguage;
                                vtable[5] = (void*)wrapped_GetAvailableGameLanguages;
                                vtable[6] = (void*)wrapped_BIsSubscribedApp;
                                vtable[7] = (void*)wrapped_BIsSubscribedApp;
                                vtable[10] = (void*)wrapped_BIsSubscribedFromFamilySharing;
                                vtable[12] = (void*)wrapped_BIsTimedTrial;
                                VirtualProtect(vtable, 64 * sizeof(void*), old2, &old2);
                                dlog("Early ISteamApps vtable patched (SteamInternal timing fix)");
                            }}
                        }}
                    }} __except(EXCEPTION_EXECUTE_HANDLER) {{ }}
                    break;
                }}
            }}
        }}
    }}
    post_steam_init();
    return r;
}}

static int __cdecl hooked_IsSteamRunning(void) {{
    return 1;
}}

// ============ GetProcAddress HOOK (trampoline-based, zero overhead for non-steam calls) ============
#define GPA_TRAMP_SIZE 32
static BYTE* g_gpa_trampoline = NULL;
static volatile LONG g_in_gpa = 0;
static volatile LONG g_gpa_ready = 0; // set to 1 after DllMain completes
// g_skip_gpa_redirect declared as forward decl above hook_steam_api
static DWORD g_gpa_last_work = 0;
static volatile LONG g_gpa_total = 0;

static HMODULE g_steam_api_mod = NULL; // cached steam_api module handle

static FARPROC WINAPI hk_GetProcAddress(HMODULE hModule, LPCSTR lpProcName) {{
    typedef FARPROC (WINAPI *fn_t)(HMODULE, LPCSTR);
    FARPROC result = ((fn_t)g_gpa_trampoline)(hModule, lpProcName);

    if (!lpProcName || (UINT_PTR)lpProcName < 0x10000) return result;
    if (!result) return result;

    // === FAST PATH: Redirect steam_api function resolution to our hooks ===
    // This runs EVEN during DllMain (before g_gpa_ready), because IL2CPP may
    // resolve Steam functions very early. g_skip_gpa_redirect prevents redirecting
    // during our own hook_steam_api (where we need the real addresses).
    if (!g_steam_api_mod) g_steam_api_mod = GetModuleHandleA(STEAMAPI_DLL);
    if (g_steam_api_mod && hModule == g_steam_api_mod && !g_skip_gpa_redirect) {{
        // Log Steam function lookups (verbose only — these fire hundreds of times)
        if (strncmp(lpProcName, "SteamAPI_", 9) == 0 || strncmp(lpProcName, "SteamInternal_", 14) == 0)
            vlog("GPA STEAM: %s (ready=%d, inited=%d)", lpProcName, (int)g_gpa_ready, (int)g_steam_inited);
        // SteamAPI_Init — intercept via GPA in case inline hook missed it
        if (strcmp(lpProcName, "SteamAPI_Init") == 0 && !g_steam_inited) {{
            dlog("GPA REDIRECT: SteamAPI_Init -> hooked");
            return (FARPROC)(void*)hooked_SteamAPI_Init;
        }}
        if (strcmp(lpProcName, "SteamAPI_InitFlat") == 0 && !g_steam_inited) {{
            dlog("GPA REDIRECT: SteamAPI_InitFlat -> hooked");
            return (FARPROC)(void*)hooked_SteamAPI_Init;
        }}
        // RunCallbacks / ManualDispatch — resolved once, cached by the game
        if (strcmp(lpProcName, "SteamAPI_RunCallbacks") == 0) {{
            vlog("GPA REDIRECT: SteamAPI_RunCallbacks -> hooked");
            return (FARPROC)(void*)hooked_RunCallbacks;
        }}
        if (strcmp(lpProcName, "SteamAPI_ManualDispatch_RunFrame") == 0) {{
            vlog("GPA REDIRECT: ManualDispatch_RunFrame -> hooked");
            return (FARPROC)(void*)hooked_ManualDispatch_RunFrame;
        }}
        if (strcmp(lpProcName, "SteamAPI_RegisterCallResult") == 0) {{
            vlog("GPA REDIRECT: RegisterCallResult -> hooked");
            return (FARPROC)(void*)hooked_RegisterCallResult;
        }}
        if (strcmp(lpProcName, "SteamAPI_ManualDispatch_GetNextCallback") == 0) {{
            vlog("GPA REDIRECT: ManualDispatch_GetNextCallback -> hooked");
            return (FARPROC)(void*)hooked_ManualDispatch_GetNextCallback;
        }}
        if (strcmp(lpProcName, "SteamAPI_ManualDispatch_GetAPICallResult") == 0) {{
            vlog("GPA REDIRECT: ManualDispatch_GetAPICallResult -> hooked");
            return (FARPROC)(void*)hooked_ManualDispatch_GetAPICallResult;
        }}
        if (strcmp(lpProcName, "SteamAPI_ManualDispatch_FreeLastCallback") == 0) {{
            vlog("GPA REDIRECT: ManualDispatch_FreeLastCallback -> hooked");
            return (FARPROC)(void*)hooked_ManualDispatch_FreeLastCallback;
        }}

        // === Flat API ownership/status redirects (safe via GPA, no inline hook) ===
        // These tiny thunk functions can't be inline-hooked (14 bytes overwrites neighbors),
        // so we redirect them here via GetProcAddress instead.
        if (strcmp(lpProcName, "SteamAPI_ISteamUser_BLoggedOn") == 0) {{
            vlog("GPA REDIRECT: ISteamUser_BLoggedOn -> always true");
            return (FARPROC)(void*)hooked_BLoggedOn;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamUtils_GetAppID") == 0) {{
            vlog("GPA REDIRECT: ISteamUtils_GetAppID -> %u", g_spoof_getappid ? g_fake_appid : g_real_appid);
            return (FARPROC)(void*)hooked_GetAppID;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamApps_BIsSubscribed") == 0) {{
            vlog("GPA REDIRECT: ISteamApps_BIsSubscribed -> always true");
            return (FARPROC)(void*)hooked_BIsSubscribed;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamApps_BIsSubscribedApp") == 0) {{
            vlog("GPA REDIRECT: ISteamApps_BIsSubscribedApp -> always true");
            return (FARPROC)(void*)hooked_BIsSubscribedApp;
        }}

        // === Flat API auth redirects ===
        if (strcmp(lpProcName, "SteamAPI_ISteamUser_BeginAuthSession") == 0) {{
            vlog("GPA REDIRECT: ISteamUser_BeginAuthSession -> always OK");
            return (FARPROC)(void*)hooked_flat_BeginAuthSession;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamUser_EndAuthSession") == 0) {{
            vlog("GPA REDIRECT: ISteamUser_EndAuthSession -> no-op");
            return (FARPROC)(void*)hooked_flat_EndAuthSession;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamUser_UserHasLicenseForApp") == 0) {{
            vlog("GPA REDIRECT: ISteamUser_UserHasLicenseForApp -> HasLicense");
            return (FARPROC)(void*)hooked_BLoggedOn;
        }}

        // === Flat API matchmaking redirects ===
        // IL2CPP/Steamworks.NET uses these instead of vtable calls
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_RequestLobbyList") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_RequestLobbyList");
            return (FARPROC)(void*)vt_mm_RequestLobbyList;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_GetLobbyByIndex") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_GetLobbyByIndex");
            return (FARPROC)(void*)flat_mm_GetLobbyByIndex;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_CreateLobby") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_CreateLobby");
            return (FARPROC)(void*)vt_mm_CreateLobby;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_JoinLobby") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_JoinLobby");
            return (FARPROC)(void*)vt_mm_JoinLobby;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_LeaveLobby") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_LeaveLobby");
            return (FARPROC)(void*)vt_mm_LeaveLobby;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_GetNumLobbyMembers") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_GetNumLobbyMembers");
            return (FARPROC)(void*)vt_mm_GetNumLobbyMembers;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_GetLobbyMemberByIndex") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_GetLobbyMemberByIndex");
            return (FARPROC)(void*)flat_mm_GetLobbyMemberByIndex;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_GetLobbyData") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_GetLobbyData");
            return (FARPROC)(void*)vt_mm_GetLobbyData;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_SetLobbyData") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_SetLobbyData");
            return (FARPROC)(void*)vt_mm_SetLobbyData;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_GetLobbyDataCount") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_GetLobbyDataCount");
            return (FARPROC)(void*)vt_mm_GetLobbyDataCount;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_GetLobbyDataByIndex") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_GetLobbyDataByIndex");
            return (FARPROC)(void*)vt_mm_GetLobbyDataByIndex;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_GetLobbyMemberLimit") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_GetLobbyMemberLimit");
            return (FARPROC)(void*)vt_mm_GetLobbyMemberLimit;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_RequestLobbyData") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_RequestLobbyData");
            return (FARPROC)(void*)vt_mm_RequestLobbyData;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_InviteUserToLobby") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_InviteUserToLobby");
            return (FARPROC)(void*)vt_mm_InviteUserToLobby;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_SetLobbyType") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_SetLobbyType");
            return (FARPROC)(void*)vt_mm_SetLobbyType;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_SetLobbyJoinable") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_SetLobbyJoinable");
            return (FARPROC)(void*)vt_mm_SetLobbyJoinable;
        }}
        if (strcmp(lpProcName, "SteamAPI_ISteamMatchmaking_GetLobbyOwner") == 0) {{
            vlog("GPA REDIRECT: ISteamMatchmaking_GetLobbyOwner");
            return (FARPROC)(void*)flat_mm_GetLobbyOwner;
        }}
    }}

    // === SLOW PATH: Rate-limited maintenance work ===
    if (InterlockedExchange(&g_in_gpa, 1) != 0) return result;

    LONG gc = InterlockedIncrement(&g_gpa_total);
    if (gc <= 5 || (gc % 5000) == 0)
        vlog("GPA tick #%ld func=%s", gc, lpProcName);

    DWORD now = GetTickCount();
    DWORD elapsed = now - g_gpa_last_work;
    if (gc <= 3)
        vlog("GPA slow #%ld: now=%lu last=%lu elapsed=%lu relay_pump=%p", gc, now, g_gpa_last_work, elapsed, pfn_relay_pump);
    if (elapsed >= 200) {{
        g_gpa_last_work = now;
        if (gc <= 3) vlog("GPA heavy work ENTERING (tick %ld)", gc);
        __try {{
            // (proxy init fallback handled by watchdog thread)
            // Detect steamclient load when LoadLibrary hooks are disabled
            if (g_delay_fake_appid && !g_fake_appid_applied) {{
                HMODULE sc = GetModuleHandleA(STEAMCLIENT_DLL);
                if (sc && !g_real_sc) {{
                    dlog("steamclient64.dll detected via GPA at %p", sc);
                    g_real_sc = sc;
                    if (!g_skip_steam_hooks) hook_steamclient_ci(sc);
                }}
            }}
            try_patch_mm_vtable();
            process_relay_control();
            if (g_mm_vtable_patched) dispatch_fake_callbacks();
        }} __except(EXCEPTION_EXECUTE_HANDLER) {{
            dlog("GPA: exception in heavy work (code=0x%08X)", GetExceptionCode());
        }}
        if (gc <= 3) vlog("GPA heavy work DONE (tick %ld)", gc);
    }}

    InterlockedExchange(&g_in_gpa, 0);
    return result;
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

// Thread to patch ISteamMatchmaking vtable using flat API
// Steamworks.NET gets ISteamMatchmaking via SteamAPI_SteamMatchmaking_v009()
// not through ISteamClient::GetISteamMatchmaking, so our ISteamClient hook misses it
// ============ HOOK MAINTENANCE TIMER ============
// steamclient64.dll integrity checks REMOVE our inline hooks from steam_api64.dll.
// This timer periodically: (1) re-applies hooks if removed, (2) patches MM vtable,
// (3) processes relay messages so they work even if RunCallbacks hook doesn't stick.
static HANDLE g_maint_timer = NULL;
static HANDLE g_timer_queue = NULL;
static volatile LONG g_maint_tick = 0;

static void reapply_hook_if_removed(BYTE* func, void* hook_fn, const char* name) {{
    if (!func) return;
    // If func points OUTSIDE steam_api, it's a trampoline from install_short_hook — never reapply to it.
    // Trampolines hold original function bytes and would be destroyed by writing hook bytes into them.
    if (g_steam_api_base && (func < g_steam_api_base || func >= g_steam_api_base + g_steam_api_size)) return;
    // Check if first 2 bytes match our hook signature (48 B8 = mov rax, imm64)
    if (func[0] == 0x48 && func[1] == 0xB8) return; // 14-byte hook still intact
    // Also check for 5-byte E9 JMP (from install_short_hook)
    if (func[0] == 0xE9) return; // short hook still intact
    BYTE jmp[HOOK_SIZE];
    jmp[0] = 0x48; jmp[1] = 0xB8;
    *(UINT64*)(jmp + 2) = (UINT64)hook_fn;
    jmp[10] = 0xFF; jmp[11] = 0xE0; jmp[12] = 0x90; jmp[13] = 0x90;
    if (pmem(func, jmp, HOOK_SIZE)) {{
        dlog("Re-applied %s hook (was removed by steamclient)", name);
    }}
}}

static VOID CALLBACK hook_maintenance_callback(PVOID lpParam, BOOLEAN TimerOrWaitFired) {{
    (void)lpParam; (void)TimerOrWaitFired;
    LONG tick = InterlockedIncrement(&g_maint_tick);
    if (tick <= 5 || (tick % 50) == 0) dlog("Maintenance tick #%ld (vtable=%d)", tick, (int)g_mm_vtable_patched);

    // 1. Try to patch ISteamMatchmaking vtable (data patch, not affected by integrity checks)
    try_patch_mm_vtable();

    // 2. Process relay control messages (since RunCallbacks hook may be removed)
    process_relay_control();

    // 3. Re-apply steam_api64.dll inline hooks if steamclient removed them
    reapply_hook_if_removed(g_runcb_func, (void*)hooked_RunCallbacks, "RunCallbacks");
    reapply_hook_if_removed(g_mdrf_func, (void*)hooked_ManualDispatch_RunFrame, "ManualDispatch_RunFrame");
    reapply_hook_if_removed(g_mdgn_func, (void*)hooked_ManualDispatch_GetNextCallback, "ManualDispatch_GetNextCallback");
    reapply_hook_if_removed(g_mdga_func, (void*)hooked_ManualDispatch_GetAPICallResult, "ManualDispatch_GetAPICallResult");
    reapply_hook_if_removed(g_mdfl_func, (void*)hooked_ManualDispatch_FreeLastCallback, "ManualDispatch_FreeLastCallback");
    reapply_hook_if_removed(g_regcr_func, (void*)hooked_RegisterCallResult, "RegisterCallResult");

    // 4. Dispatch fake callbacks (for async relay operations like lobby list)
    if (g_mm_vtable_patched) {{
        dispatch_fake_callbacks();
    }}

    // After 150 ticks (~30s at 200ms), slow down to 1s
    if (tick == 150 && g_timer_queue && g_maint_timer) {{
        HANDLE old_timer = g_maint_timer;
        g_maint_timer = NULL;
        DeleteTimerQueueTimer(g_timer_queue, old_timer, NULL);
        CreateTimerQueueTimer(&g_maint_timer, g_timer_queue,
            hook_maintenance_callback, NULL, 1000, 1000, WT_EXECUTEDEFAULT);
        dlog("Maintenance timer -> 1s interval");
    }}
}}

BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {{
    if (reason == DLL_PROCESS_ATTACH) {{
        DisableThreadLibraryCalls(hInst);

        // Check if Steam is running (skip if using Goldberg emulator)
        {{
            // Detect Goldberg by DLL file size (>2MB = Goldberg, <500KB = real Valve)
            HMODULE test_sapi = GetModuleHandleA(STEAMAPI_DLL);
            int is_goldberg = 0;
            if (test_sapi) {{
                PIMAGE_DOS_HEADER dos = (PIMAGE_DOS_HEADER)test_sapi;
                PIMAGE_NT_HEADERS nt = (PIMAGE_NT_HEADERS)((BYTE*)test_sapi + dos->e_lfanew);
                if (nt->OptionalHeader.SizeOfImage > 2 * 1024 * 1024) is_goldberg = 1;
            }}
            if (is_goldberg) {{
                dlog("Goldberg emulator detected (%d exports), skipping Steam check", 1);
            }} else {{
                HANDLE hMutex = OpenMutexA(SYNCHRONIZE, FALSE, "Global\\\\SteamClientMutex");
                if (!hMutex) {{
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
        int disable_gpa_hook = GetPrivateProfileIntA("Misc", "DisableGPAHook", 0, ini_path);
        int disable_ll_hooks = GetPrivateProfileIntA("Misc", "DisableLLHooks", 0, ini_path);
        g_force_proxy = GetPrivateProfileIntA("Misc", "ForceProxy", 0, ini_path);
        g_force_hook = GetPrivateProfileIntA("Misc", "ForceHookMode", 0, ini_path);
        g_spoof_getappid = GetPrivateProfileIntA("Misc", "SpoofGetAppID", 1, ini_path);
        dlog("Config: RealAppId=%u, FakeAppId=%u, DelayFakeAppId=%d, ForceProxy=%d, SpoofGetAppID=%d", g_real_appid, g_fake_appid, g_delay_fake_appid, (int)g_force_proxy, (int)g_spoof_getappid);
        if (disable_gpa_hook) dlog("DisableGPAHook=1: skipping GetProcAddress hook");
        if (disable_ll_hooks) dlog("DisableLLHooks=1: skipping LoadLibrary hooks");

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
            if (!disable_ll_hooks) {{
            BYTE* llA = (BYTE*)GetProcAddress(kbase, "LoadLibraryA");
            BYTE* llW = (BYTE*)GetProcAddress(kbase, "LoadLibraryW");
            BYTE* llExW = (BYTE*)GetProcAddress(kbase, "LoadLibraryExW");
            if (llA) {{ ihook(llA, hk_LoadLibraryA, g_loadA_orig, &g_loadA_func); dlog("Hooked LoadLibraryA (kernelbase)"); }}
            if (llW) {{ ihook(llW, hk_LoadLibraryW, g_loadW_orig, &g_loadW_func); dlog("Hooked LoadLibraryW (kernelbase)"); }}
            if (llExW) {{ ihook(llExW, hk_LoadLibraryExW, g_loadExW_orig, &g_loadExW_func); dlog("Hooked LoadLibraryExW (kernelbase)"); }}
            }}
            // Hook GetProcAddress to intercept matchmaking function resolution (IL2CPP/P/Invoke)
            if (!disable_gpa_hook) {{
            BYTE* gpa = (BYTE*)GetProcAddress(kbase, "GetProcAddress");
            // GetProcAddress hook uses a TRAMPOLINE (not unhook-rehook) for zero overhead
            if (gpa && fn_size_ok(gpa, 18)) {{
                // Build trampoline: copy first 18 bytes + jmp to original+18
                g_gpa_trampoline = (BYTE*)VirtualAlloc(NULL, 64, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
                if (g_gpa_trampoline) {{
                    memcpy(g_gpa_trampoline, gpa, 18);
                    // mov rax, original+18; jmp rax
                    g_gpa_trampoline[18] = 0x48; g_gpa_trampoline[19] = 0xB8;
                    *(UINT64*)(g_gpa_trampoline + 20) = (UINT64)(gpa + 18);
                    g_gpa_trampoline[28] = 0xFF; g_gpa_trampoline[29] = 0xE0;
                    FlushInstructionCache(GetCurrentProcess(), g_gpa_trampoline, 64);
                    // Now install 14-byte jmp on original
                    BYTE jmp[HOOK_SIZE];
                    jmp[0] = 0x48; jmp[1] = 0xB8;
                    *(UINT64*)(jmp + 2) = (UINT64)(void*)hk_GetProcAddress;
                    jmp[10] = 0xFF; jmp[11] = 0xE0; jmp[12] = 0x90; jmp[13] = 0x90;
                    pmem(gpa, jmp, HOOK_SIZE);
                    g_gpa_func = gpa;
                    dlog("Hooked GetProcAddress (trampoline at %p)", g_gpa_trampoline);
                }}
            }}
            }} // end disable_gpa_hook check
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

        g_skip_steam_hooks = GetPrivateProfileIntA("Misc", "SkipSteamAPIHooks", 0, ini_path);
        if (g_skip_steam_hooks) dlog("SkipSteamAPIHooks=1: skipping ALL steam_api/steamclient hooks");

        // Try multiple ways to find steam_api DLL
        // Hook steamclient if already loaded (e.g. by SteamOverlay64.dll)
        if (!g_skip_steam_hooks) {{
        HMODULE sc = GetModuleHandleA(STEAMCLIENT_DLL);
        if (sc) {{
            dlog("%s already loaded at %p", STEAMCLIENT_DLL, sc);
            g_real_sc = sc;
            hook_steamclient_ci(sc);
        }}
        }}

        // Try multiple ways to find steam_api DLL
        if (!g_skip_steam_hooks) {{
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
            // steamclient may have loaded while LoadLibrary was unhooked
            if (!g_real_sc) {{
                HMODULE sc2 = GetModuleHandleA(STEAMCLIENT_DLL);
                if (sc2) {{
                    dlog("%s appeared during steam_api load at %p", STEAMCLIENT_DLL, sc2);
                    g_real_sc = sc2;
                    hook_steamclient_ci(sc2);
                }}
            }}
        }} else {{
            dlog("Starting watcher thread for %s", STEAMAPI_DLL);
            CreateThread(NULL, 0, steam_api_watcher_thread, NULL, 0, NULL);
        }}
        }} // end skip_steam_hooks check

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

        dlog("Init complete (patch v3)");

        // Enable GPA heavy work now that DllMain is done
        if (g_gpa_func) {{
            InterlockedExchange(&g_gpa_ready, 1);
            dlog("GetProcAddress hook active - vtable patching + relay pump on game thread");
        }} else {{
            dlog("GPA hook disabled - vtable patching will happen on first callback tick");
        }}
    }}
    if (reason == DLL_PROCESS_DETACH) {{
    }}
    return TRUE;
}}
"""), "\n".join(f"    {name}=fwd_{name}" for name in STEAMCLIENT_EXPORTS)


def build(arch="x64", release=False):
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

    defines = "/DRELEASE_BUILD " if release else ""
    cmd = f'"{vcvars}" >nul 2>&1 && cl /nologo /O2 /LD /GS- {defines}/Fe:"{dll_path}" /Fo:"{obj_path}" "{src_path}" /link /DLL /DEF:"{def_path}" /NODEFAULTLIB:MSVCRT kernel32.lib user32.lib advapi32.lib'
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
    debug = "--debug" in sys.argv
    release = not debug
    if debug:
        print("[*] Debug build: verbose logging enabled")
    else:
        print("[*] Release build: verbose logging suppressed (use --debug for full logs)")
    build(arch, release=release)
