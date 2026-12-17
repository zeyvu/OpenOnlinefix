"""
build_steamapi_proxy.py - Genera steam_api.dll / steam_api64.dll proxy

For .NET games where winmm.dll/version.dll proxies don't load.
Replaces steam_api[64].dll, proxying all exports to the renamed original
(steam_api_o.dll / steam_api64_o.dll) while:
  - Forcing SteamAPI_RestartAppIfNecessary to return false
  - Loading DLLs from dlllist.txt (OnlineFix, SteamOverlay, etc.)
  - Setting SteamAppId environment variable

Supports --x86 for 32-bit games.
"""
import subprocess, pathlib, pefile, textwrap, sys

BUILD_DIR = pathlib.Path(__file__).parent / "build"
BUILD_DIR.mkdir(exist_ok=True)

# Default steam_api.dll paths for export reading
STEAMAPI_X64 = None  # Set via --steamapi flag or use a default
STEAMAPI_X86 = None


def get_steamapi_exports(dll_path):
    pe = pefile.PE(dll_path)
    exports = []
    for exp in pe.DIRECTORY_ENTRY_EXPORT.symbols:
        if exp.name:
            exports.append(exp.name.decode())
    pe.close()
    return sorted(exports)


ALL_HOOKABLE = {"SteamAPI_RestartAppIfNecessary", "SteamAPI_Init",
                 "SteamAPI_InitFlat", "SteamAPI_InitSafe",
                 "SteamInternal_SteamAPI_Init", "SteamAPI_IsSteamRunning",
                 "SteamAPI_ISteamApps_BIsSubscribed",
                 "SteamAPI_ISteamApps_BIsSubscribedApp",
                 "SteamAPI_ISteamApps_GetAppOwner",
                 "SteamAPI_ISteamUser_GetSteamID",
                 "SteamAPI_ISteamUser_TerminateGameConnection_DEPRECATED",
                 "SteamAPI_ISteamUser_InitiateGameConnection_DEPRECATED",
                 "SteamAPI_ISteamUserStats_RequestCurrentStats",
                 "SteamAPI_RunCallbacks",
                 "SteamAPI_GetHSteamUser", "SteamAPI_GetHSteamPipe",
                 "SteamInternal_FindOrCreateUserInterface",
                 "SteamInternal_CreateInterface",
                 "SteamAPI_ManualDispatch_Init",
                 "SteamAPI_ManualDispatch_RunFrame",
                 "SteamAPI_ManualDispatch_GetNextCallback",
                 "SteamAPI_ManualDispatch_FreeLastCallback",
                 "SteamAPI_ManualDispatch_GetAPICallResult"}


def generate_c_source(exports, arch="x64"):
    orig_dll = "steam_api64_o.dll" if arch == "x64" else "steam_api_o.dll"
    orig_dll_base = orig_dll.rsplit(".", 1)[0]  # "steam_api64_o" or "steam_api_o"

    hooked_names = ALL_HOOKABLE & set(exports)

    # On x64, asm stubs reference these so they can't be static
    storage = "" if arch == "x64" else "static "
    # Declare pointers for all exports
    fwd_decl_lines = [f"{storage}FARPROC p_{name} = NULL;" for name in exports]
    # Also declare pointers for hookable names not in exports (so hook functions compile)
    for hname in ALL_HOOKABLE:
        if hname not in exports:
            fwd_decl_lines.append(f"static FARPROC p_{hname} = NULL;  // not in this SDK")
    fwd_decls = "\n".join(fwd_decl_lines)
    # For x86 use naked asm forwarding, for x64 generate .asm with jmp stubs
    if arch == "x86":
        fwd_funcs = "\n".join(
            f"__declspec(naked) void __cdecl fwd_{name}(void) {{ __asm {{ jmp [p_{name}] }} }}"
            for name in exports
            if name not in hooked_names
        )
    else:
        fwd_funcs = "// x64: non-hooked exports forwarded via assembly jmp stubs (steamapi_fwd_x64.asm)"

    load_procs = "\n".join(
        f'    p_{name} = GetProcAddress(g_real, "{name}");'
        for name in exports
    )

    # .def file exports
    def_lines = []
    for name in exports:
        if name in hooked_names:
            if name == "SteamAPI_RestartAppIfNecessary":
                def_lines.append(f"    {name}=hooked_RestartAppIfNecessary")
            else:
                def_lines.append(f"    {name}=hooked_{name}")
        else:
            def_lines.append(f"    {name}=fwd_{name}")

    def_content = "\n".join(def_lines)

    src = textwrap.dedent(f"""\
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>

static HMODULE g_real = NULL;
static FILE* g_log = NULL;
static HMODULE g_loaded_dlls[32];
static int g_loaded_count = 0;
static DWORD g_real_appid = 0;

static void dlog(const char* fmt, ...) {{
    if (!g_log) return;
    va_list args;
    va_start(args, fmt);
    fprintf(g_log, "[STEAMAPI_PROXY] ");
    vfprintf(g_log, fmt, args);
    fprintf(g_log, "\\n");
    fflush(g_log);
    va_end(args);
}}

{fwd_decls}

{fwd_funcs}

// Hook: never call real with the game's AppID (Steam would try to take over launch)
// Just return false so the game continues without restarting through Steam
__declspec(dllexport) int __cdecl hooked_RestartAppIfNecessary(unsigned int appId) {{
    dlog("SteamAPI_RestartAppIfNecessary(%u) - returning false (blocked)", appId);
    if (appId && !g_real_appid) {{ g_real_appid = appId; dlog("Captured real AppID = %u", appId); }}
    return 0;
}}

static void init_relay_network(void);

// Hook Init functions: call real, force success if it fails
typedef int (__cdecl *InitFunc_t)(void);
typedef void* (__cdecl *InitFlat_t)(const char*);
typedef int (__cdecl *SteamInternal_Init_t)(const char*, char*);

// SteamAPI_Init (older SDK, returns bool: 1=success, 0=fail)
__declspec(dllexport) int __cdecl hooked_SteamAPI_Init(void) {{
    dlog("SteamAPI_Init called");
    if (p_SteamAPI_Init) {{
        int result = ((InitFunc_t)p_SteamAPI_Init)();
        dlog("SteamAPI_Init real result = %d (1=ok, 0=fail)", result);
        if (result) {{
            init_relay_network();
            return 1;
        }}
        dlog("SteamAPI_Init FAILED - forcing success");
    }}
    init_relay_network();
    return 1;  // success
}}

// SteamAPI_InitFlat (newer SDK, returns NULL=success or error string)
__declspec(dllexport) void* __cdecl hooked_SteamAPI_InitFlat(const char* pszInternalCheckInterfaceVersions) {{
    dlog("SteamAPI_InitFlat called (versions=%s)", pszInternalCheckInterfaceVersions ? pszInternalCheckInterfaceVersions : "NULL");
    void* result = NULL;
    if (p_SteamAPI_InitFlat) {{
        result = ((InitFlat_t)p_SteamAPI_InitFlat)(pszInternalCheckInterfaceVersions);
        dlog("SteamAPI_InitFlat real result = %p", result);
        if (result == NULL) {{
            dlog("SteamAPI_InitFlat succeeded (NULL = no error)");
            init_relay_network();
            return NULL;
        }}
        dlog("SteamAPI_InitFlat FAILED: %s - forcing success", (const char*)result);
    }} else {{
        dlog("SteamAPI_InitFlat not resolved");
    }}
    init_relay_network();
    return NULL;  // NULL = success (no error string)
}}

// SteamAPI_InitSafe (older SDK, returns bool)
__declspec(dllexport) int __cdecl hooked_SteamAPI_InitSafe(void) {{
    dlog("SteamAPI_InitSafe called");
    if (p_SteamAPI_InitSafe) {{
        int result = ((InitFunc_t)p_SteamAPI_InitSafe)();
        dlog("SteamAPI_InitSafe real result = %d", result);
        if (result) {{
            init_relay_network();
            return result;
        }}
        dlog("SteamAPI_InitSafe FAILED - forcing success");
    }}
    init_relay_network();
    return 1;
}}

// SteamInternal_SteamAPI_Init (newer SDK, returns ESteamAPIInitResult: 0=OK)
__declspec(dllexport) int __cdecl hooked_SteamInternal_SteamAPI_Init(const char* versions, char* errMsg) {{
    dlog("SteamInternal_SteamAPI_Init called (versions=%s)", versions ? versions : "NULL");
    if (p_SteamInternal_SteamAPI_Init) {{
        int result = ((SteamInternal_Init_t)p_SteamInternal_SteamAPI_Init)(versions, errMsg);
        dlog("SteamInternal_SteamAPI_Init real result = %d (0=OK,1=fail,2=nosteam,3=vermismatch)", result);
        if (result == 0) {{
            init_relay_network();
            return 0;
        }}
        dlog("SteamInternal_SteamAPI_Init FAILED (%d) - forcing OK (0)", result);
    }} else {{
        dlog("SteamInternal_SteamAPI_Init not resolved - returning OK");
    }}
    init_relay_network();
    return 0;  // 0 = k_ESteamAPIInitResult_OK
}}

// Always report Steam as running
__declspec(dllexport) int __cdecl hooked_SteamAPI_IsSteamRunning(void) {{
    dlog("SteamAPI_IsSteamRunning -> true");
    return 1;
}}

// Init relay network access for lobbies/matchmaking
static void init_relay_network(void) {{
    // Try SteamNetworkingUtils via flat API
    typedef void* (__cdecl *GetUtils_t)(void);
    typedef void (__cdecl *InitRelay_t)(void*);

    FARPROC pGetUtils = GetProcAddress(g_real, "SteamAPI_SteamNetworkingUtils_v004");
    if (!pGetUtils) pGetUtils = GetProcAddress(g_real, "SteamAPI_SteamNetworkingUtils_v003");
    if (pGetUtils) {{
        void* utils = ((GetUtils_t)pGetUtils)();
        if (utils) {{
            FARPROC pInitRelay = GetProcAddress(g_real, "SteamAPI_ISteamNetworkingUtils_InitRelayNetworkAccess");
            if (pInitRelay) {{
                ((InitRelay_t)pInitRelay)(utils);
                dlog("InitRelayNetworkAccess called OK");
            }} else {{
                dlog("InitRelayNetworkAccess not found in DLL");
            }}
        }} else {{
            dlog("SteamNetworkingUtils returned NULL");
        }}
    }} else {{
        dlog("SteamNetworkingUtils not found (older SDK)");
    }}
}}

// App ownership hooks - always return true/valid
__declspec(dllexport) int __cdecl hooked_SteamAPI_ISteamApps_BIsSubscribed(void* self) {{
    dlog("BIsSubscribed -> true");
    return 1;
}}
__declspec(dllexport) int __cdecl hooked_SteamAPI_ISteamApps_BIsSubscribedApp(void* self, unsigned int appId) {{
    dlog("BIsSubscribedApp(%u) -> true", appId);
    return 1;
}}
// GetAppOwner returns a CSteamID (uint64) - forward to real
__declspec(dllexport) unsigned __int64 __cdecl hooked_SteamAPI_ISteamApps_GetAppOwner(void* self) {{
    if (p_SteamAPI_ISteamApps_GetAppOwner) {{
        unsigned __int64 r = ((unsigned __int64 (__cdecl*)(void*))p_SteamAPI_ISteamApps_GetAppOwner)(self);
        dlog("GetAppOwner -> %llu (real)", r);
        return r;
    }}
    dlog("GetAppOwner -> 0 (not resolved)");
    return 0;
}}
// GetSteamID returns CSteamID (uint64) - forward to real
__declspec(dllexport) unsigned __int64 __cdecl hooked_SteamAPI_ISteamUser_GetSteamID(void* self) {{
    if (p_SteamAPI_ISteamUser_GetSteamID) {{
        unsigned __int64 r = ((unsigned __int64 (__cdecl*)(void*))p_SteamAPI_ISteamUser_GetSteamID)(self);
        dlog("GetSteamID -> %llu (real)", r);
        return r;
    }}
    dlog("GetSteamID -> 0 (not resolved)");
    return 0;
}}

// Stub: prevent crash in Steam_TerminateGameConnection (DNS lookup crash on shutdown)
__declspec(dllexport) void __cdecl hooked_SteamAPI_ISteamUser_TerminateGameConnection_DEPRECATED(void* self, unsigned int gameIPAddress, unsigned short gamePort) {{
    dlog("TerminateGameConnection(%u, %u) - STUBBED (no-op)", gameIPAddress, gamePort);
}}

__declspec(dllexport) int __cdecl hooked_SteamAPI_ISteamUser_InitiateGameConnection_DEPRECATED(void* self, void* pAuthBlob, int cbMaxAuthBlob, unsigned __int64 steamIDGameServer, unsigned int gameIPAddress, unsigned short gamePort, int bSecure) {{
    dlog("InitiateGameConnection(server=%llu, ip=%u, port=%u) - STUBBED (return 0)", steamIDGameServer, gameIPAddress, gamePort);
    return 0;
}}

// RequestCurrentStats: forward to real Steam so UserStatsReceived_t callback fires
// Games busy-wait (spin on GetHSteamPipe) until this callback arrives
__declspec(dllexport) int __cdecl hooked_SteamAPI_ISteamUserStats_RequestCurrentStats(void* self) {{
    dlog("RequestCurrentStats(iface=%p) - forwarding to real", self);
    int r = 0;
    if (p_SteamAPI_ISteamUserStats_RequestCurrentStats) {{
        typedef int (__cdecl *fn_t)(void*);
        r = ((fn_t)p_SteamAPI_ISteamUserStats_RequestCurrentStats)(self);
    }}
    dlog("RequestCurrentStats() real result = %d", r);
    return r;
}}

__declspec(dllexport) int __cdecl hooked_SteamAPI_GetHSteamUser(void) {{
    if (p_SteamAPI_GetHSteamUser) {{ typedef int (__cdecl *fn_t)(void); return ((fn_t)p_SteamAPI_GetHSteamUser)(); }}
    return 0;
}}

__declspec(dllexport) int __cdecl hooked_SteamAPI_GetHSteamPipe(void) {{
    if (p_SteamAPI_GetHSteamPipe) {{ typedef int (__cdecl *fn_t)(void); return ((fn_t)p_SteamAPI_GetHSteamPipe)(); }}
    return 0;
}}

__declspec(dllexport) void* __cdecl hooked_SteamInternal_FindOrCreateUserInterface(int hUser, const char* ver) {{
    if (p_SteamInternal_FindOrCreateUserInterface) {{
        typedef void* (__cdecl *fn_t)(int, const char*);
        return ((fn_t)p_SteamInternal_FindOrCreateUserInterface)(hUser, ver);
    }}
    return NULL;
}}

__declspec(dllexport) void* __cdecl hooked_SteamInternal_CreateInterface(const char* ver) {{
    if (p_SteamInternal_CreateInterface) {{
        typedef void* (__cdecl *fn_t)(const char*);
        return ((fn_t)p_SteamInternal_CreateInterface)(ver);
    }}
    return NULL;
}}

__declspec(dllexport) void __cdecl hooked_SteamAPI_ManualDispatch_Init(void) {{
    if (p_SteamAPI_ManualDispatch_Init) {{ typedef void (__cdecl *fn_t)(void); ((fn_t)p_SteamAPI_ManualDispatch_Init)(); }}
}}

__declspec(dllexport) void __cdecl hooked_SteamAPI_ManualDispatch_RunFrame(int hPipe) {{
    if (p_SteamAPI_ManualDispatch_RunFrame) {{ typedef void (__cdecl *fn_t)(int); ((fn_t)p_SteamAPI_ManualDispatch_RunFrame)(hPipe); }}
}}

__declspec(dllexport) int __cdecl hooked_SteamAPI_ManualDispatch_GetNextCallback(int hPipe, void* pCallbackMsg) {{
    int r = 0;
    if (p_SteamAPI_ManualDispatch_GetNextCallback) {{
        typedef int (__cdecl *fn_t)(int, void*);
        r = ((fn_t)p_SteamAPI_ManualDispatch_GetNextCallback)(hPipe, pCallbackMsg);
    }}
    if (r) {{
        // CallbackMsg_t: int m_hSteamUser(4), int m_iCallback(4), BYTE* m_pubParam(4), int m_cubParam(4)
        int* cb = (int*)pCallbackMsg;
        int cbId = cb[1];
        BYTE* param = (BYTE*)(size_t)cb[2];
        // Patch stats callbacks: fix m_nGameID from FakeAppId to RealAppId
        // UserStatsReceived_t (1101), UserStatsStored_t (1102), UserStatsUnloaded_t (1108)
        // All have uint64 m_nGameID as first field
        if (param && (cbId == 1101 || cbId == 1102 || cbId == 1108)) {{
            unsigned __int64* gameId = (unsigned __int64*)param;
            if (*gameId != (unsigned __int64)g_real_appid) {{
                dlog("Callback %d: patching m_nGameID %llu -> %u", cbId, *gameId, g_real_appid);
                *gameId = (unsigned __int64)g_real_appid;
            }}
            if (cbId == 1101 && cb[3] >= 12) {{
                // UserStatsReceived_t: also force m_eResult to k_EResultOK (1)
                int* eResult = (int*)(param + 8);
                if (*eResult != 1) {{
                    dlog("Callback 1101: patching m_eResult %d -> 1 (OK)", *eResult);
                    *eResult = 1;
                }}
            }}
        }}
    }}
    return r;
}}

__declspec(dllexport) void __cdecl hooked_SteamAPI_ManualDispatch_FreeLastCallback(int hPipe) {{
    if (p_SteamAPI_ManualDispatch_FreeLastCallback) {{ typedef void (__cdecl *fn_t)(int); ((fn_t)p_SteamAPI_ManualDispatch_FreeLastCallback)(hPipe); }}
}}

__declspec(dllexport) int __cdecl hooked_SteamAPI_ManualDispatch_GetAPICallResult(int hPipe, unsigned __int64 hCall, void* pCallback, int cubCallback, int iCallbackExpected, int* pbFailed) {{
    if (p_SteamAPI_ManualDispatch_GetAPICallResult) {{
        typedef int (__cdecl *fn_t)(int, unsigned __int64, void*, int, int, int*);
        return ((fn_t)p_SteamAPI_ManualDispatch_GetAPICallResult)(hPipe, hCall, pCallback, cubCallback, iCallbackExpected, pbFailed);
    }}
    return 0;
}}

__declspec(dllexport) void __cdecl hooked_SteamAPI_RunCallbacks(void) {{
    if (p_SteamAPI_RunCallbacks) {{ typedef void (__cdecl *fn_t)(void); ((fn_t)p_SteamAPI_RunCallbacks)(); }}
}}

__declspec(dllexport) void OnlineFix(void) {{ }}

static void load_dll_list(const char* dir) {{
    char list_path[MAX_PATH];
    snprintf(list_path, MAX_PATH, "%s\\\\dlllist.txt", dir);
    FILE* f = fopen(list_path, "r");
    if (!f) {{
        dlog("No dlllist.txt found");
        return;
    }}
    dlog("Reading dlllist.txt");
    char line[256];
    while (fgets(line, sizeof(line), f)) {{
        char* nl = strchr(line, '\\n'); if (nl) *nl = 0;
        char* cr = strchr(line, '\\r'); if (cr) *cr = 0;
        if (line[0] == 0 || line[0] == '#') continue;
        char dll_path[MAX_PATH];
        snprintf(dll_path, MAX_PATH, "%s\\\\%s", dir, line);

        dlog("Loading: %s", line);
        HMODULE hMod = LoadLibraryA(dll_path);
        if (hMod) {{
            dlog("  Loaded at %p", hMod);
            if (g_loaded_count < 32)
                g_loaded_dlls[g_loaded_count++] = hMod;
        }} else {{
            dlog("  FAILED to load: error %d", GetLastError());
        }}
    }}
    fclose(f);
    dlog("Loaded %d DLLs from dlllist.txt", g_loaded_count);
}}

BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {{
    if (reason == DLL_PROCESS_ATTACH) {{
        DisableThreadLibraryCalls(hInst);

        char dir[MAX_PATH];
        GetModuleFileNameA(hInst, dir, MAX_PATH);
        char* slash = strrchr(dir, '\\\\');
        if (slash) *slash = 0;

        char logpath[MAX_PATH];
        snprintf(logpath, MAX_PATH, "%s\\\\steamapi_proxy.log", dir);
        g_log = fopen(logpath, "w");
        dlog("steam_api proxy loaded from %s", dir);

        // Set SteamAppId from steam_appid.txt
        char appid[32] = "480";
        char appid_path[MAX_PATH];
        snprintf(appid_path, MAX_PATH, "%s\\\\steam_appid.txt", dir);
        FILE* af = fopen(appid_path, "r");
        if (af) {{
            if (fgets(appid, sizeof(appid), af)) {{
                char* nl = strchr(appid, '\\n'); if (nl) *nl = 0;
                char* cr = strchr(appid, '\\r'); if (cr) *cr = 0;
            }}
            fclose(af);
        }}
        SetEnvironmentVariableA("SteamAppId", appid);
        SetEnvironmentVariableA("SteamGameId", appid);
        dlog("SteamAppId=%s", appid);

        // Load real steam_api DLL
        char real_path[MAX_PATH];
        snprintf(real_path, MAX_PATH, "%s\\\\{orig_dll}", dir);
        g_real = LoadLibraryA(real_path);
        if (g_real) {{
            dlog("Real {orig_dll} loaded");
{load_procs}
            dlog("Resolved %d exports", {len(exports)});
        }} else {{
            dlog("WARNING: Could not load {orig_dll}! error=%d", GetLastError());
        }}

        load_dll_list(dir);
    }}
    return TRUE;
}}
""")
    return src, def_content


def add_dll_imports(dll_path, import_dlls):
    """Add fake import entries to the built DLL so Windows loader loads them automatically.
    This ensures OnlineFix64.dll and StubDRM64.dll are loaded before DllMain runs,
    which is critical for StubDRM to patch the .bind section early enough."""
    pe = pefile.PE(str(dll_path))

    for dll_name, func_name in import_dlls:
        # Add import by creating a new import entry
        pe.OPTIONAL_HEADER.DATA_DIRECTORY[1].Size  # just ensure it exists

    # Use pefile's import adding capability
    try:
        new_imports = []
        for dll_name, func_name in import_dlls:
            new_imports.append(
                pefile.ImportData(
                    struct_iat=None, struct_table=None,
                    import_by_ordinal=False,
                    ordinal=None, ordinal_offset=None,
                    hint=0, name=func_name.encode(),
                    bound=None, address=None, hint_name_table_rva=None,
                ))
        # pefile doesn't natively support adding imports, use a different approach
        pe.close()
        return False
    except Exception:
        pe.close()
        return False


def patch_imports_with_lief(dll_path, import_dlls):
    """Use LIEF library to add import entries to the DLL."""
    try:
        import lief
    except ImportError:
        print("[!] LIEF not available, using manual import patching")
        return patch_imports_manual(dll_path, import_dlls)

    binary = lief.parse(str(dll_path))
    for dll_name, func_name in import_dlls:
        lib = binary.add_library(dll_name)
        lib.add_entry(func_name)

    builder = lief.PE.Builder(binary)
    builder.build_imports(True)
    builder.patch_imports(True)
    builder.build()
    builder.write(str(dll_path))
    return True


def patch_imports_manual(dll_path, import_dlls):
    """Manually patch PE to add import entries by appending a new section."""
    import struct as st

    with open(dll_path, 'rb') as f:
        data = bytearray(f.read())

    # Parse PE header
    pe_off = st.unpack_from('<I', data, 0x3C)[0]
    machine = st.unpack_from('<H', data, pe_off + 4)[0]
    num_sections = st.unpack_from('<H', data, pe_off + 6)[0]
    opt_off = pe_off + 24
    opt_size = st.unpack_from('<H', data, pe_off + 20)[0]
    is64 = machine == 0x8664
    ptr_size = 8 if is64 else 4

    # Import directory RVA and size are at offset 104 (x64) or 96 (x86) in optional header
    import_dir_off = opt_off + (120 if is64 else 104)  # offset to import dir entry
    old_import_rva = st.unpack_from('<I', data, import_dir_off)[0]
    old_import_size = st.unpack_from('<I', data, import_dir_off + 4)[0]

    # Get section alignment and file alignment
    section_align = st.unpack_from('<I', data, opt_off + 32)[0]
    file_align = st.unpack_from('<I', data, opt_off + 36)[0]
    image_size = st.unpack_from('<I', data, opt_off + 56)[0]

    # Find last section to calculate new section placement
    sec_start = pe_off + 24 + opt_size
    last_sec_off = sec_start + (num_sections - 1) * 40
    last_va = st.unpack_from('<I', data, last_sec_off + 12)[0]
    last_vsize = st.unpack_from('<I', data, last_sec_off + 8)[0]
    last_raw_off = st.unpack_from('<I', data, last_sec_off + 20)[0]
    last_raw_size = st.unpack_from('<I', data, last_sec_off + 16)[0]

    # New section VA and raw offset
    new_va = (last_va + last_vsize + section_align - 1) & ~(section_align - 1)
    new_raw = (last_raw_off + last_raw_size + file_align - 1) & ~(file_align - 1)

    # Build the new section data:
    # 1. Copy old import directory entries (each 20 bytes, terminated by null entry)
    # 2. Add new import entries for our DLLs
    # 3. Add ILT/IAT entries
    # 4. Add DLL name strings and hint/name entries

    # Read old import entries from raw file data
    old_import_raw = 0
    for i in range(num_sections):
        s_off = sec_start + i * 40
        s_va = st.unpack_from('<I', data, s_off + 12)[0]
        s_vsize = st.unpack_from('<I', data, s_off + 8)[0]
        s_raw = st.unpack_from('<I', data, s_off + 20)[0]
        s_rawsize = st.unpack_from('<I', data, s_off + 16)[0]
        if s_va <= old_import_rva < s_va + s_vsize:
            old_import_raw = s_raw + (old_import_rva - s_va)
            break

    if old_import_raw == 0:
        print("[-] Could not locate import directory in file")
        return False

    # Count existing import entries
    num_old_imports = 0
    pos = old_import_raw
    while True:
        entry = data[pos:pos+20]
        if len(entry) < 20 or entry == b'\x00' * 20:
            break
        num_old_imports += 1
        pos += 20

    # Total entries: old + new + null terminator
    total_entries = num_old_imports + len(import_dlls) + 1
    idt_size = total_entries * 20

    # Build new section content
    section_data = bytearray()

    # Reserve space for IDT (import directory table)
    idt_offset = 0
    section_data.extend(b'\x00' * idt_size)

    # For each new import, we need: ILT entry, IAT entry, DLL name string, hint/name entry
    new_import_infos = []
    for dll_name, func_name in import_dlls:
        # ILT (Import Lookup Table) - one entry + null terminator
        ilt_rva_in_sec = len(section_data)
        section_data.extend(b'\x00' * (ptr_size * 2))  # entry + null

        # IAT (Import Address Table) - one entry + null terminator
        iat_rva_in_sec = len(section_data)
        section_data.extend(b'\x00' * (ptr_size * 2))  # entry + null

        # DLL name string
        dll_name_rva_in_sec = len(section_data)
        section_data.extend(dll_name.encode('ascii') + b'\x00')

        # Align to 2 bytes for hint/name
        if len(section_data) % 2:
            section_data.extend(b'\x00')

        # Hint/Name entry: 2-byte hint + name string + null
        hint_name_rva_in_sec = len(section_data)
        section_data.extend(st.pack('<H', 0))  # hint = 0
        section_data.extend(func_name.encode('ascii') + b'\x00')

        # Align
        if len(section_data) % 2:
            section_data.extend(b'\x00')

        new_import_infos.append({
            'ilt': ilt_rva_in_sec,
            'iat': iat_rva_in_sec,
            'dll_name': dll_name_rva_in_sec,
            'hint_name': hint_name_rva_in_sec,
        })

    # Now fill in the IDT entries
    # First copy old entries
    for i in range(num_old_imports):
        old_entry = data[old_import_raw + i*20 : old_import_raw + (i+1)*20]
        section_data[idt_offset + i*20 : idt_offset + (i+1)*20] = old_entry

    # Add new entries
    for j, info in enumerate(new_import_infos):
        idx = num_old_imports + j
        entry_off = idt_offset + idx * 20
        # OriginalFirstThunk (ILT RVA)
        st.pack_into('<I', section_data, entry_off + 0, new_va + info['ilt'])
        # TimeDateStamp
        st.pack_into('<I', section_data, entry_off + 4, 0)
        # ForwarderChain
        st.pack_into('<I', section_data, entry_off + 8, 0)
        # Name RVA
        st.pack_into('<I', section_data, entry_off + 12, new_va + info['dll_name'])
        # FirstThunk (IAT RVA)
        st.pack_into('<I', section_data, entry_off + 16, new_va + info['iat'])

        # Fill ILT and IAT with pointer to hint/name
        hint_name_rva = new_va + info['hint_name']
        if is64:
            st.pack_into('<Q', section_data, info['ilt'], hint_name_rva)
            st.pack_into('<Q', section_data, info['iat'], hint_name_rva)
        else:
            st.pack_into('<I', section_data, info['ilt'], hint_name_rva)
            st.pack_into('<I', section_data, info['iat'], hint_name_rva)

    # Null terminator entry already zeroed

    # Align section data to file alignment
    while len(section_data) % file_align:
        section_data.append(0)

    # Check if there's room for a new section header
    new_sec_header_off = sec_start + num_sections * 40
    # Usually there's space between section headers and first section data
    first_raw = st.unpack_from('<I', data, sec_start + 20)[0]
    if new_sec_header_off + 40 > first_raw:
        print("[-] No room for new section header")
        return False

    # Write new section header
    sec_header = bytearray(40)
    sec_header[0:6] = b'.ofpat'  # section name
    st.pack_into('<I', sec_header, 8, len(section_data))   # VirtualSize
    st.pack_into('<I', sec_header, 12, new_va)              # VirtualAddress
    st.pack_into('<I', sec_header, 16, len(section_data))   # SizeOfRawData
    st.pack_into('<I', sec_header, 20, new_raw)             # PointerToRawData
    st.pack_into('<I', sec_header, 36, 0xC0000040)          # Characteristics: read+initialized data

    data[new_sec_header_off:new_sec_header_off+40] = sec_header

    # Update number of sections
    st.pack_into('<H', data, pe_off + 6, num_sections + 1)

    # Update SizeOfImage
    new_image_size = (new_va + len(section_data) + section_align - 1) & ~(section_align - 1)
    st.pack_into('<I', data, opt_off + 56, new_image_size)

    # Update import directory to point to our new IDT
    st.pack_into('<I', data, import_dir_off, new_va + idt_offset)
    st.pack_into('<I', data, import_dir_off + 4, idt_size)

    # Pad file to new_raw
    while len(data) < new_raw:
        data.append(0)

    # Append section data
    data.extend(section_data)

    with open(dll_path, 'wb') as f:
        f.write(data)

    return True


def build(arch="x64", steamapi_path=None, needs_stubdrm=False, no_import_patch=False):
    if not steamapi_path:
        print("[-] ERROR: --steamapi <path> required (path to the game's real steam_api[64].dll)")
        return False

    exports = get_steamapi_exports(steamapi_path)
    print(f"[+] Read {len(exports)} exports from {steamapi_path}")

    src, def_content = generate_c_source(exports, arch)
    suffix = "_x64" if arch == "x64" else "_x86"
    src_path = BUILD_DIR / f"steamapi_proxy{suffix}.c"
    src_path.write_text(src, encoding='utf-8')
    print(f"[+] Generated {src_path} ({len(src):,} bytes)")

    def_path = BUILD_DIR / f"steamapi_proxy{suffix}.def"
    def_text = "EXPORTS\n" + def_content + "\n    OnlineFix\n"
    def_path.write_text(def_text, encoding='utf-8')
    print(f"[+] Generated {def_path}")

    vcvars_name = "vcvars64.bat" if arch == "x64" else "vcvars32.bat"
    vcvars = rf"C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\{vcvars_name}"
    obj_path = BUILD_DIR / f"steamapi_proxy{suffix}.obj"
    out_name = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
    dll_path = BUILD_DIR / f"steamapi_proxy{suffix}.dll"

    asm_obj_part = ""
    if arch == "x64":
        # Generate x64 asm forwarding stubs: each is a jmp through the function pointer
        asm_hooked = ALL_HOOKABLE & set(exports)
        fwd_exports = [name for name in exports if name not in asm_hooked]
        asm_lines = [".code"]
        for name in fwd_exports:
            asm_lines.append(f"EXTERN p_{name}:QWORD")
            asm_lines.append(f"fwd_{name} PROC")
            asm_lines.append(f"    jmp QWORD PTR [p_{name}]")
            asm_lines.append(f"fwd_{name} ENDP")
        asm_lines.append("END")
        asm_path = BUILD_DIR / f"steamapi_fwd{suffix}.asm"
        asm_path.write_text("\n".join(asm_lines), encoding='utf-8')
        asm_obj = BUILD_DIR / f"steamapi_fwd{suffix}.obj"
        print(f"[+] Generated {asm_path} ({len(fwd_exports)} forwarding stubs)")
        asm_obj_part = f' "{asm_obj}"'
        # Assemble first
        asm_cmd = f'"{vcvars}" >nul 2>&1 && ml64 /nologo /c /Fo"{asm_obj}" "{asm_path}"'
        r_asm = subprocess.run(asm_cmd, shell=True, capture_output=True, text=True, cwd=str(BUILD_DIR))
        if r_asm.returncode != 0:
            print(f"[-] ASM compile failed:\n{r_asm.stdout}\n{r_asm.stderr}")
            return False
        print(f"[+] Assembled {asm_obj}")

    cmd = f'"{vcvars}" >nul 2>&1 && cl /nologo /O2 /LD /GS- /Fe:"{dll_path}" /Fo:"{obj_path}" "{src_path}" /link /DLL /DEF:"{def_path}"{asm_obj_part} /NODEFAULTLIB:MSVCRT kernel32.lib user32.lib'
    print(f"[*] Compiling steamapi_proxy ({arch})...")
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=str(BUILD_DIR))
    if r.returncode != 0:
        print(f"[-] Compile failed:\n{r.stdout}\n{r.stderr}")
        return False

    if not dll_path.exists():
        print(f"[-] DLL not found after build")
        return False

    print(f"[+] Built {dll_path} ({dll_path.stat().st_size:,} bytes)")

    # Patch DLL to add import dependencies for OnlineFix and StubDRM
    # This makes Windows loader auto-load them when steam_api is loaded
    # Skip when --no-import-patch is set (some games get 0xc000007b from patched PE)
    if not no_import_patch:
        s = "64" if arch == "x64" else ""
        import_dlls = [(f"OnlineFix{s}.dll", "ShellExecuteW")]
        import_dlls.append((f"RelayClient{s}.dll", "CreateThread"))
        if needs_stubdrm:
            import_dlls.append((f"StubDRM{s}.dll", "OnlineFix"))
        print(f"[*] Patching imports: adding {[d[0] for d in import_dlls]}...")
        if patch_imports_with_lief(str(dll_path), import_dlls):
            print(f"[+] Import dependencies added to {dll_path.name}")
            print(f"[+] Final size: {dll_path.stat().st_size:,} bytes")
        else:
            print(f"[!] Could not add import deps (DLLs will load via dlllist.txt instead)")
    else:
        print(f"[*] Skipping import patching (--no-import-patch). DLLs load via dlllist.txt")

    return True


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--arch", default="x64", choices=["x64", "x86"])
    parser.add_argument("--steamapi", required=True)
    parser.add_argument("--stubdrm", action="store_true")
    parser.add_argument("--no-import-patch", action="store_true",
                        help="Skip PE import patching (use dlllist.txt instead)")
    args = parser.parse_args()
    build(args.arch, args.steamapi, args.stubdrm, args.no_import_patch)
