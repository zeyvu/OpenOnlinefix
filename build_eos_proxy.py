"""
build_eos_proxy.py - Generates an EOS SDK proxy DLL (EOSSDK-Win64-Shipping.dll)

Replaces the EOS SDK with a proxy that:
1. Forwards all EOS calls to original SDK (renamed _o.dll) via asm jmp trampolines
2. Intercepts Auth/Connect login to use DeviceId instead of Steam tickets
3. Stubs anti-cheat to return success
4. Reads [EOSAuthWrapper] from OnlineFix.ini

Based on how real OnlineFix patches EOS games (analyzed from Bodycam patch).
"""

import os
import sys
import subprocess
import argparse
import shutil


def find_msvc():
    vswhere = r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"
    if os.path.exists(vswhere):
        result = subprocess.run(
            [vswhere, "-latest", "-property", "installationPath"],
            capture_output=True, text=True
        )
        vs_path = result.stdout.strip()
        if vs_path:
            vcvars = os.path.join(vs_path, "VC", "Auxiliary", "Build", "vcvars64.bat")
            if os.path.exists(vcvars):
                return vcvars
    for year in ["2022", "2019", "2017"]:
        for edition in ["Community", "Professional", "Enterprise", "BuildTools"]:
            for pf in [r"C:\Program Files", r"C:\Program Files (x86)"]:
                vcvars = rf"{pf}\Microsoft Visual Studio\{year}\{edition}\VC\Auxiliary\Build\vcvars64.bat"
                if os.path.exists(vcvars):
                    return vcvars
    return None


def read_eos_exports(game_dir):
    exports_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eos_exports.txt")

    if game_dir:
        try:
            import pefile
        except ImportError:
            pefile = None

        if pefile:
            # Prefer _o.dll (original backup), then .dll (might still be original)
            candidates = []
            for root, dirs, files in os.walk(game_dir):
                for f in files:
                    fl = f.lower()
                    if fl == "eossdk-win64-shipping_o.dll":
                        candidates.insert(0, os.path.join(root, f))  # priority
                    elif fl == "eossdk-win64-shipping.dll":
                        candidates.append(os.path.join(root, f))
            for dll_path in candidates:
                try:
                    pe = pefile.PE(dll_path)
                    if hasattr(pe, 'DIRECTORY_ENTRY_EXPORT'):
                        exports = [exp.name.decode() for exp in pe.DIRECTORY_ENTRY_EXPORT.symbols if exp.name]
                        if len(exports) > 100:  # Real SDK has 600+, our proxy would too but _o is preferred
                            return sorted(exports), dll_path
                except:
                    pass

    if os.path.exists(exports_file):
        with open(exports_file) as f:
            return [line.strip() for line in f if line.strip()], None

    print("[-] No EOS SDK found")
    sys.exit(1)


HOOKED_FUNCTIONS = {
    "EOS_Auth_Login",
    "EOS_Auth_Logout",
    "EOS_Auth_CopyUserAuthToken",
    "EOS_Auth_GetLoggedInAccountsCount",
    "EOS_Auth_GetLoggedInAccountByIndex",
    "EOS_Auth_GetLoginStatus",
    "EOS_Connect_Login",
    "EOS_Connect_CreateDeviceId",
    "EOS_Connect_CreateUser",
    "EOS_Connect_GetLoggedInUsersCount",
    "EOS_Connect_GetLoggedInUserByIndex",
    "EOS_Connect_GetLoginStatus",
    "EOS_Platform_Create",
    "EOS_Platform_Tick",
    "EOS_AntiCheatClient_BeginSession",
    "EOS_AntiCheatClient_EndSession",
    "EOS_AntiCheatClient_AddExternalIntegrityCatalog",
    "EOS_AntiCheatClient_PollStatus",
    "EOS_AntiCheatClient_AddNotifyClientIntegrityViolated",
    "EOS_AntiCheatClient_RemoveNotifyClientIntegrityViolated",
    "EOS_AntiCheatClient_AddNotifyMessageToPeer",
    "EOS_AntiCheatClient_AddNotifyMessageToServer",
    "EOS_AntiCheatClient_AddNotifyPeerActionRequired",
    "EOS_AntiCheatClient_AddNotifyPeerAuthStatusChanged",
    "EOS_AntiCheatClient_GetModuleBuildId",
    "EOS_AntiCheatClient_GetProtectMessageOutputLength",
    "EOS_AntiCheatClient_ProtectMessage",
    "EOS_AntiCheatClient_ReceiveMessageFromPeer",
    "EOS_AntiCheatClient_ReceiveMessageFromServer",
    "EOS_AntiCheatClient_RegisterPeer",
    "EOS_AntiCheatClient_RemoveNotifyMessageToPeer",
    "EOS_AntiCheatClient_RemoveNotifyMessageToServer",
    "EOS_AntiCheatClient_RemoveNotifyPeerActionRequired",
    "EOS_AntiCheatClient_RemoveNotifyPeerAuthStatusChanged",
    "EOS_AntiCheatClient_UnprotectMessage",
    "EOS_AntiCheatClient_UnregisterPeer",
    "EOS_AntiCheatClient_Reserved01",
    "EOS_AntiCheatClient_Reserved02",
    "EOS_Platform_GetAntiCheatClientInterface",
    "EOS_Platform_GetAntiCheatServerInterface",
}


def generate_asm(forwarded):
    """Generate MASM x64 jmp trampolines for forwarded exports.

    Each forwarded function is:
        EXTERN g_pfn_NNN:QWORD   ; function pointer resolved in C init
        FuncName PROC
            jmp QWORD PTR [g_pfn_NNN]
        FuncName ENDP
    """
    lines = [
        "; EOS Proxy - forwarding trampolines (generated)",
        "; Each stub is an indirect jmp through a function pointer table",
        "",
        ".DATA",
        "",
    ]

    # Declare the function pointer externs
    for i, exp in enumerate(forwarded):
        lines.append(f"EXTERN g_pfn_{i}:QWORD")

    lines.append("")
    lines.append(".CODE")
    lines.append("")

    for i, exp in enumerate(forwarded):
        lines.append(f"{exp} PROC")
        lines.append(f"    jmp QWORD PTR [g_pfn_{i}]")
        lines.append(f"{exp} ENDP")
        lines.append("")

    lines.append("END")
    return "\n".join(lines)


def generate_c_source(exports):
    forwarded = [e for e in exports if e not in HOOKED_FUNCTIONS]

    # Generate function pointer declarations and init code
    pfn_decls = ""
    pfn_init = ""
    for i, exp in enumerate(forwarded):
        pfn_decls += f'__declspec(dllexport) FARPROC g_pfn_{i} = NULL; // {exp}\n'
        pfn_init += f'    g_pfn_{i} = GetProcAddress(g_real_eos, "{exp}");\n'

    return f"""// EOS SDK Proxy - Generated by build_eos_proxy.py
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>

#pragma comment(lib, "advapi32.lib")

static FILE* g_log = NULL;
static HMODULE g_real_eos = NULL;
static HMODULE g_our_dll = NULL;
static int g_device_id_auth = 1;

#define EOS_Success 0
#define EOS_NotFound 7
#define EOS_ELoginStatus_NotLoggedIn 0
#define EOS_ELoginStatus_LoggedIn 2

static void* g_fake_epic_handle = (void*)0xE0510001;
static void* g_fake_product_handle = (void*)0xE0520001;
static void* g_fake_platform = (void*)0xE0530001;
static volatile int g_auth_logged_in = 0;
static volatile int g_connect_logged_in = 0;
static volatile int g_device_id_created = 0;
static volatile int g_device_id_pending = 0;
static volatile int g_connect_login_pending = 0;
static void* g_real_product_user_id = NULL;

// Saved game callback for deferred Connect login
static void* g_game_connect_client_data = NULL;
static void* g_game_connect_callback = NULL;

typedef void (*EOS_Callback_t)(void* data);

// EOS struct layouts (from SDK headers analysis)
// EOS_Connect_Credentials
typedef struct {{
    int ApiVersion;     // 1
    const char* Token;
    int Type;           // EOS_EExternalCredentialType
}} EOS_Connect_Credentials_t;

// EOS_Connect_LoginOptions
typedef struct {{
    int ApiVersion;     // 2
    EOS_Connect_Credentials_t* Credentials;
    void* UserLoginInfo;
}} EOS_Connect_LoginOptions_t;

// EOS_Connect_CreateDeviceIdOptions
typedef struct {{
    int ApiVersion;     // 1
    const char* DeviceModel;
}} EOS_Connect_CreateDeviceIdOptions_t;

#define EOS_ECT_DEVICEID_ACCESS_TOKEN 11
#define EOS_EResult_DuplicateNotAllowed 30

// Function pointer table for forwarded exports (resolved in init)
{pfn_decls}

static void dlog(const char* fmt, ...) {{
    if (!g_log) {{
        char p[MAX_PATH];
        GetModuleFileNameA(NULL, p, MAX_PATH);
        char* s = strrchr(p, '\\\\');
        if (s) *(s + 1) = 0;
        strcat(p, "eos_proxy.log");
        g_log = fopen(p, "a");
    }}
    if (!g_log) return;
    va_list ap;
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fprintf(g_log, "\\n");
    fflush(g_log);
}}

static HMODULE load_real_eos(void) {{
    if (g_real_eos) return g_real_eos;
    char path[MAX_PATH];
    GetModuleFileNameA(NULL, path, MAX_PATH);
    char* s = strrchr(path, '\\\\');

    const char* names[] = {{ "EOSSDK-Win64-Shipping_o.dll", "EOSSDK-Win64-Shipping.of", NULL }};

    // Search OUR DLL's directory first (most reliable - _o is next to us)
    if (g_our_dll) {{
        char dlldir[MAX_PATH];
        GetModuleFileNameA(g_our_dll, dlldir, MAX_PATH);
        char* ds = strrchr(dlldir, '\\\\');
        if (ds) *(ds + 1) = 0;
        for (int i = 0; names[i]; i++) {{
            char full[MAX_PATH];
            strcpy(full, dlldir);
            strcat(full, names[i]);
            g_real_eos = LoadLibraryA(full);
            if (g_real_eos) {{ dlog("Loaded original EOS (own dir): %s", full); return g_real_eos; }}
        }}
    }}

    // Search game exe dir
    for (int i = 0; names[i]; i++) {{
        char full[MAX_PATH];
        strcpy(full, path);
        s = strrchr(full, '\\\\');
        if (s) *(s + 1) = 0;
        strcat(full, names[i]);
        g_real_eos = LoadLibraryA(full);
        if (g_real_eos) {{ dlog("Loaded original EOS: %s", full); return g_real_eos; }}
    }}

    // Search in Plugins/x86_64 (Unity) and Engine/Binaries/Win64 (UE)
    char gamedir[MAX_PATH];
    strcpy(gamedir, path);
    s = strrchr(gamedir, '\\\\');
    if (s) *s = 0;

    const char* subdirs[] = {{
        "\\\\Plugins\\\\x86_64\\\\",
        "\\\\Engine\\\\Binaries\\\\Win64\\\\",
        NULL
    }};

    for (int d = 0; subdirs[d]; d++) {{
        for (int i = 0; names[i]; i++) {{
            char full[MAX_PATH * 2];
            // Walk up directories looking for the subdir
            char base[MAX_PATH];
            strcpy(base, gamedir);
            for (int depth = 0; depth < 4; depth++) {{
                sprintf(full, "%s%s%s", base, subdirs[d], names[i]);
                g_real_eos = LoadLibraryA(full);
                if (g_real_eos) {{ dlog("Loaded original EOS: %s", full); return g_real_eos; }}
                s = strrchr(base, '\\\\');
                if (!s) break;
                *s = 0;
            }}
        }}
    }}

    dlog("WARNING: Could not load original EOS SDK");
    return NULL;
}}

static void* get_real(const char* name) {{
    HMODULE eos = load_real_eos();
    if (!eos) return NULL;
    return (void*)GetProcAddress(eos, name);
}}

static void resolve_forwards(void) {{
    HMODULE eos = load_real_eos();
    if (!eos) return;
{pfn_init}
    dlog("Resolved %d forwarded exports", {len(forwarded)});
}}

// ============ HOOKED FUNCTIONS ============

typedef struct {{ int ResultCode; void* ClientData; void* LocalUserId; }} EOS_Auth_LoginCallbackInfo;

__declspec(dllexport) void EOS_Auth_Login(void* handle, void* options, void* client_data, void* callback) {{
    dlog("EOS_Auth_Login intercepted (DeviceIdAuth=%d)", g_device_id_auth);
    if (g_device_id_auth) {{
        g_auth_logged_in = 1;
        if (callback) {{
            EOS_Auth_LoginCallbackInfo info = {{0}};
            info.ResultCode = EOS_Success;
            info.ClientData = client_data;
            info.LocalUserId = g_fake_epic_handle;
            ((EOS_Callback_t)callback)(&info);
        }}
    }} else {{
        typedef void (*fn_t)(void*, void*, void*, void*);
        fn_t fn = (fn_t)get_real("EOS_Auth_Login");
        if (fn) fn(handle, options, client_data, callback);
    }}
}}

__declspec(dllexport) void EOS_Auth_Logout(void* handle, void* options, void* client_data, void* callback) {{
    g_auth_logged_in = 0;
    if (callback) {{
        EOS_Auth_LoginCallbackInfo info = {{0}};
        info.ClientData = client_data;
        ((EOS_Callback_t)callback)(&info);
    }}
}}

__declspec(dllexport) int EOS_Auth_CopyUserAuthToken(void* h, void* o, void* u, void** t) {{
    if (t) *t = NULL;
    if (!g_device_id_auth) {{
        typedef int (*fn_t)(void*, void*, void*, void**);
        fn_t fn = (fn_t)get_real("EOS_Auth_CopyUserAuthToken");
        if (fn) return fn(h, o, u, t);
    }}
    return EOS_NotFound;
}}

__declspec(dllexport) int EOS_Auth_GetLoggedInAccountsCount(void* h) {{
    if (g_device_id_auth) return g_auth_logged_in ? 1 : 0;
    typedef int (*fn_t)(void*);
    fn_t fn = (fn_t)get_real("EOS_Auth_GetLoggedInAccountsCount");
    return fn ? fn(h) : (g_auth_logged_in ? 1 : 0);
}}

__declspec(dllexport) void* EOS_Auth_GetLoggedInAccountByIndex(void* h, int i) {{
    if (g_device_id_auth && g_auth_logged_in && i == 0) return g_fake_epic_handle;
    typedef void* (*fn_t)(void*, int);
    fn_t fn = (fn_t)get_real("EOS_Auth_GetLoggedInAccountByIndex");
    return fn ? fn(h, i) : g_fake_epic_handle;
}}

__declspec(dllexport) int EOS_Auth_GetLoginStatus(void* h, void* u) {{
    if (g_device_id_auth && g_auth_logged_in) return EOS_ELoginStatus_LoggedIn;
    typedef int (*fn_t)(void*, void*);
    fn_t fn = (fn_t)get_real("EOS_Auth_GetLoginStatus");
    return fn ? fn(h, u) : (g_auth_logged_in ? EOS_ELoginStatus_LoggedIn : 0);
}}

// --- Connect: REAL DeviceId login flow ---
// Instead of faking the login, we do a REAL login through the SDK using
// DeviceId auth. This way all subsequent SDK calls (lobbies, sessions, etc.)
// work because the SDK has a valid session.
typedef struct {{ int ResultCode; void* ClientData; void* LocalUserId; void* ContinuanceToken; }} EOS_Connect_LoginCB;
typedef struct {{ int ResultCode; void* ClientData; }} EOS_GenericCB;
typedef struct {{ int ResultCode; void* ClientData; void* LocalUserId; }} EOS_CreateUserCB;

// Connect handle (obtained from platform)
static void* g_connect_handle = NULL;

static void* get_connect_handle(void) {{
    if (g_connect_handle) return g_connect_handle;
    typedef void* (*fn_t)(void*);
    fn_t fn = (fn_t)get_real("EOS_Platform_GetConnectInterface");
    if (fn && g_fake_platform) {{
        g_connect_handle = fn(g_fake_platform);
        dlog("Got Connect interface: %p", g_connect_handle);
    }}
    return g_connect_handle;
}}

// Callback for our internal CreateDeviceId call
static void __cdecl on_device_id_created(void* data) {{
    EOS_GenericCB* info = (EOS_GenericCB*)data;
    // EOS_EResult_DuplicateNotAllowed (30) means device ID already exists — that's fine
    if (info->ResultCode == EOS_Success || info->ResultCode == EOS_EResult_DuplicateNotAllowed) {{
        g_device_id_created = 1;
        dlog("DeviceId created (result=%d)", info->ResultCode);
    }} else {{
        dlog("DeviceId creation failed (result=%d)", info->ResultCode);
    }}
    g_device_id_pending = 0;
}}

// Callback for our internal Connect login with DeviceId
static void __cdecl on_connect_device_login(void* data) {{
    EOS_Connect_LoginCB* info = (EOS_Connect_LoginCB*)data;
    dlog("DeviceId Connect login result=%d, user=%p, continuance=%p",
         info->ResultCode, info->LocalUserId, info->ContinuanceToken);

    if (info->ResultCode == EOS_Success && info->LocalUserId) {{
        g_real_product_user_id = info->LocalUserId;
        g_connect_logged_in = 1;
        dlog("DeviceId login SUCCESS, ProductUserId=%p", g_real_product_user_id);
    }} else if (info->ContinuanceToken) {{
        // Need to create a new user with this continuance token
        dlog("DeviceId login needs CreateUser (continuance token present)");
        typedef void (*fn_cu)(void*, void*, void*, void*);
        fn_cu fn = (fn_cu)get_real("EOS_Connect_CreateUser");
        if (fn && g_connect_handle) {{
            // EOS_Connect_CreateUserOptions: ApiVersion=1, ContinuanceToken
            struct {{ int ApiVersion; void* ContinuanceToken; }} opts;
            opts.ApiVersion = 1;
            opts.ContinuanceToken = info->ContinuanceToken;
            fn(g_connect_handle, &opts, NULL, on_connect_device_login);
            return; // Will callback again with the actual user
        }}
    }} else {{
        dlog("DeviceId login FAILED (result=%d), falling back to fake", info->ResultCode);
        g_connect_logged_in = 1; // fake it as fallback
        g_real_product_user_id = g_fake_product_handle;
    }}

    // Forward to game's original callback
    g_connect_login_pending = 0;
    if (g_game_connect_callback) {{
        EOS_Connect_LoginCB game_info;
        game_info.ResultCode = EOS_Success;
        game_info.ClientData = g_game_connect_client_data;
        game_info.LocalUserId = g_real_product_user_id ? g_real_product_user_id : g_fake_product_handle;
        game_info.ContinuanceToken = NULL;
        ((EOS_Callback_t)g_game_connect_callback)(&game_info);
    }}
}}

// Tick the platform to process async operations
static void tick_platform(int max_ms) {{
    typedef void (*fn_t)(void*);
    fn_t fn = (fn_t)get_real("EOS_Platform_Tick");
    if (!fn || !g_fake_platform) return;
    for (int i = 0; i < max_ms; i++) {{
        fn(g_fake_platform);
        Sleep(1);
    }}
}}

__declspec(dllexport) void EOS_Connect_Login(void* handle, void* options, void* client_data, void* callback) {{
    dlog("EOS_Connect_Login intercepted (DeviceIdAuth=%d)", g_device_id_auth);

    if (g_device_id_auth) {{
        void* connect = get_connect_handle();
        if (!connect) connect = handle; // fallback to game's handle

        // Step 1: Create DeviceId if not done
        if (!g_device_id_created && !g_device_id_pending) {{
            dlog("Creating DeviceId...");
            g_device_id_pending = 1;
            typedef void (*fn_cdi)(void*, void*, void*, void*);
            fn_cdi fn_create = (fn_cdi)get_real("EOS_Connect_CreateDeviceId");
            if (fn_create) {{
                EOS_Connect_CreateDeviceIdOptions_t opts;
                opts.ApiVersion = 1;
                opts.DeviceModel = "PC";
                fn_create(connect, &opts, NULL, on_device_id_created);
                // Tick until callback fires (usually < 100ms)
                for (int i = 0; i < 3000 && g_device_id_pending; i++) {{
                    typedef void (*tick_t)(void*);
                    tick_t tick = (tick_t)get_real("EOS_Platform_Tick");
                    if (tick && g_fake_platform) tick(g_fake_platform);
                    Sleep(1);
                }}
            }} else {{
                dlog("EOS_Connect_CreateDeviceId not found in real SDK");
                g_device_id_created = 1; // proceed anyway
            }}
        }}

        // Step 2: Login with DeviceId credentials through REAL SDK
        if (g_device_id_created) {{
            dlog("Logging in with DeviceId credentials via real SDK...");
            g_game_connect_client_data = client_data;
            g_game_connect_callback = callback;
            g_connect_login_pending = 1;

            // Build DeviceId credentials
            EOS_Connect_Credentials_t creds;
            creds.ApiVersion = 1;
            creds.Token = NULL;
            creds.Type = EOS_ECT_DEVICEID_ACCESS_TOKEN;

            EOS_Connect_LoginOptions_t opts;
            opts.ApiVersion = 2;
            opts.Credentials = &creds;
            opts.UserLoginInfo = NULL;

            typedef void (*fn_cl)(void*, void*, void*, void*);
            fn_cl fn_login = (fn_cl)get_real("EOS_Connect_Login");
            if (fn_login) {{
                fn_login(connect, &opts, NULL, on_connect_device_login);
                // Tick until callback fires
                for (int i = 0; i < 5000 && g_connect_login_pending; i++) {{
                    typedef void (*tick_t)(void*);
                    tick_t tick = (tick_t)get_real("EOS_Platform_Tick");
                    if (tick && g_fake_platform) tick(g_fake_platform);
                    Sleep(1);
                }}
                return; // callback already forwarded
            }}
        }}

        // Fallback: fake it like before
        dlog("DeviceId login flow failed, falling back to fake login");
        g_connect_logged_in = 1;
        if (callback) {{
            EOS_Connect_LoginCB info = {{0}};
            info.ResultCode = EOS_Success;
            info.ClientData = client_data;
            info.LocalUserId = g_fake_product_handle;
            ((EOS_Callback_t)callback)(&info);
        }}
    }} else {{
        typedef void (*fn_t)(void*, void*, void*, void*);
        fn_t fn = (fn_t)get_real("EOS_Connect_Login");
        if (fn) fn(handle, options, client_data, callback);
    }}
}}

__declspec(dllexport) void EOS_Connect_CreateDeviceId(void* h, void* o, void* cd, void* cb) {{
    // If DeviceIdAuth mode, we already created one internally
    if (g_device_id_auth && g_device_id_created) {{
        if (cb) {{ EOS_GenericCB info = {{0}}; info.ResultCode = EOS_EResult_DuplicateNotAllowed; info.ClientData = cd; ((EOS_Callback_t)cb)(&info); }}
        return;
    }}
    // Forward to real SDK
    typedef void (*fn_t)(void*, void*, void*, void*);
    fn_t fn = (fn_t)get_real("EOS_Connect_CreateDeviceId");
    if (fn) fn(h, o, cd, cb);
    else if (cb) {{ EOS_GenericCB info = {{0}}; info.ClientData = cd; ((EOS_Callback_t)cb)(&info); }}
}}

__declspec(dllexport) void EOS_Connect_CreateUser(void* h, void* o, void* cd, void* cb) {{
    // Forward to real SDK
    typedef void (*fn_t)(void*, void*, void*, void*);
    fn_t fn = (fn_t)get_real("EOS_Connect_CreateUser");
    if (fn) {{ fn(h, o, cd, cb); return; }}
    // Fallback: fake
    g_connect_logged_in = 1;
    if (cb) {{ EOS_CreateUserCB info = {{0}}; info.ClientData = cd; info.LocalUserId = g_fake_product_handle; ((EOS_Callback_t)cb)(&info); }}
}}

__declspec(dllexport) int EOS_Connect_GetLoggedInUsersCount(void* h) {{
    // Forward to real SDK (it knows about our real DeviceId login)
    typedef int (*fn_t)(void*);
    fn_t fn = (fn_t)get_real("EOS_Connect_GetLoggedInUsersCount");
    int r = fn ? fn(h) : 0;
    // If real SDK says 0 but we think we're logged in, return 1
    if (r == 0 && g_connect_logged_in) return 1;
    return r;
}}

__declspec(dllexport) void* EOS_Connect_GetLoggedInUserByIndex(void* h, int i) {{
    typedef void* (*fn_t)(void*, int);
    fn_t fn = (fn_t)get_real("EOS_Connect_GetLoggedInUserByIndex");
    void* r = fn ? fn(h, i) : NULL;
    if (!r && g_connect_logged_in && i == 0)
        return g_real_product_user_id ? g_real_product_user_id : g_fake_product_handle;
    return r;
}}

__declspec(dllexport) int EOS_Connect_GetLoginStatus(void* h, void* u) {{
    typedef int (*fn_t)(void*, void*);
    fn_t fn = (fn_t)get_real("EOS_Connect_GetLoginStatus");
    int r = fn ? fn(h, u) : 0;
    if (r != EOS_ELoginStatus_LoggedIn && g_connect_logged_in) return EOS_ELoginStatus_LoggedIn;
    return r;
}}

// --- Platform ---
__declspec(dllexport) void* EOS_Platform_Create(void* options) {{
    dlog("EOS_Platform_Create intercepted");
    typedef void* (*fn_t)(void*);
    fn_t fn = (fn_t)get_real("EOS_Platform_Create");
    if (fn) {{
        void* p = fn(options);
        dlog("Real EOS platform: %p", p);
        g_fake_platform = p ? p : (void*)0xE0530001;
    }}
    return g_fake_platform;
}}

__declspec(dllexport) void EOS_Platform_Tick(void* h) {{
    typedef void (*fn_t)(void*);
    fn_t fn = (fn_t)get_real("EOS_Platform_Tick");
    if (fn) fn(h);
}}

// --- Anti-Cheat Client Stubs (return success for all) ---
static char g_fake_ac_client[64] = {{1}};
static char g_fake_ac_server[64] = {{1}};

__declspec(dllexport) void* EOS_Platform_GetAntiCheatClientInterface(void* h) {{
    dlog("EOS_Platform_GetAntiCheatClientInterface -> fake handle");
    return (void*)g_fake_ac_client;
}}
__declspec(dllexport) void* EOS_Platform_GetAntiCheatServerInterface(void* h) {{
    dlog("EOS_Platform_GetAntiCheatServerInterface -> fake handle");
    return (void*)g_fake_ac_server;
}}
__declspec(dllexport) int EOS_AntiCheatClient_BeginSession(void* h, void* o) {{ dlog("EOS_AntiCheatClient_BeginSession -> success"); return EOS_Success; }}
__declspec(dllexport) int EOS_AntiCheatClient_EndSession(void* h, void* o) {{ return EOS_Success; }}
__declspec(dllexport) int EOS_AntiCheatClient_AddExternalIntegrityCatalog(void* h, void* o) {{ dlog("EOS_AntiCheatClient_AddExternalIntegrityCatalog -> success"); return EOS_Success; }}
__declspec(dllexport) int EOS_AntiCheatClient_PollStatus(void* h, void* o, int* v) {{ if (v) *v = 0; return EOS_Success; }}
__declspec(dllexport) void* EOS_AntiCheatClient_AddNotifyClientIntegrityViolated(void* h, void* o, void* cd, void* cb) {{ return (void*)0xAC000001; }}
__declspec(dllexport) void EOS_AntiCheatClient_RemoveNotifyClientIntegrityViolated(void* h, void* n) {{ }}
__declspec(dllexport) void* EOS_AntiCheatClient_AddNotifyMessageToPeer(void* h, void* o, void* cd, void* cb) {{ return (void*)0xAC000002; }}
__declspec(dllexport) void* EOS_AntiCheatClient_AddNotifyMessageToServer(void* h, void* o, void* cd, void* cb) {{ return (void*)0xAC000003; }}
__declspec(dllexport) void* EOS_AntiCheatClient_AddNotifyPeerActionRequired(void* h, void* o, void* cd, void* cb) {{ return (void*)0xAC000004; }}
__declspec(dllexport) void* EOS_AntiCheatClient_AddNotifyPeerAuthStatusChanged(void* h, void* o, void* cd, void* cb) {{ return (void*)0xAC000005; }}
__declspec(dllexport) int EOS_AntiCheatClient_GetModuleBuildId(void* h, void* o) {{ return 0; }}
__declspec(dllexport) int EOS_AntiCheatClient_GetProtectMessageOutputLength(void* h, void* o, unsigned int* len) {{ if (len) *len = 0; return EOS_Success; }}
__declspec(dllexport) int EOS_AntiCheatClient_ProtectMessage(void* h, void* o) {{ return EOS_Success; }}
__declspec(dllexport) int EOS_AntiCheatClient_ReceiveMessageFromPeer(void* h, void* o) {{ return EOS_Success; }}
__declspec(dllexport) int EOS_AntiCheatClient_ReceiveMessageFromServer(void* h, void* o) {{ return EOS_Success; }}
__declspec(dllexport) int EOS_AntiCheatClient_RegisterPeer(void* h, void* o) {{ return EOS_Success; }}
__declspec(dllexport) void EOS_AntiCheatClient_RemoveNotifyMessageToPeer(void* h, void* n) {{ }}
__declspec(dllexport) void EOS_AntiCheatClient_RemoveNotifyMessageToServer(void* h, void* n) {{ }}
__declspec(dllexport) void EOS_AntiCheatClient_RemoveNotifyPeerActionRequired(void* h, void* n) {{ }}
__declspec(dllexport) void EOS_AntiCheatClient_RemoveNotifyPeerAuthStatusChanged(void* h, void* n) {{ }}
__declspec(dllexport) int EOS_AntiCheatClient_UnprotectMessage(void* h, void* o) {{ return EOS_Success; }}
__declspec(dllexport) int EOS_AntiCheatClient_UnregisterPeer(void* h, void* o) {{ return EOS_Success; }}
__declspec(dllexport) int EOS_AntiCheatClient_Reserved01(void* h, void* o) {{ return EOS_Success; }}
__declspec(dllexport) int EOS_AntiCheatClient_Reserved02(void* h, void* o) {{ return EOS_Success; }}

// ============ DllMain ============
BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {{
        g_our_dll = hInst;
        // Read config - try game exe dir first, then DLL's dir
        char ini[MAX_PATH];
        GetModuleFileNameA(NULL, ini, MAX_PATH);
        char* s = strrchr(ini, '\\\\');
        if (s) *(s + 1) = 0;
        strcat(ini, "OnlineFix.ini");
        if (GetFileAttributesA(ini) == INVALID_FILE_ATTRIBUTES && g_our_dll) {{
            GetModuleFileNameA(g_our_dll, ini, MAX_PATH);
            s = strrchr(ini, '\\\\');
            if (s) *(s + 1) = 0;
            strcat(ini, "OnlineFix.ini");
        }}
        g_device_id_auth = GetPrivateProfileIntA("EOSAuthWrapper", "DeviceIdAuth", 1, ini);
        dlog("EOS Proxy loaded, DeviceIdAuth=%d", g_device_id_auth);
        resolve_forwards();
    }} else if (reason == DLL_PROCESS_DETACH) {{
        if (g_real_eos) FreeLibrary(g_real_eos);
        if (g_log) fclose(g_log);
    }}
    return TRUE;
}}
"""


def build(game_dir=None):
    vcvars = find_msvc()
    if not vcvars:
        print("[-] MSVC not found")
        return False

    exports, eos_path = read_eos_exports(game_dir)
    print(f"[+] Found {len(exports)} EOS exports")

    build_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "build")
    os.makedirs(build_dir, exist_ok=True)

    forwarded = [e for e in exports if e not in HOOKED_FUNCTIONS]

    # Generate files
    c_source = generate_c_source(exports)
    asm_source = generate_asm(forwarded)

    # .def file - all exports from our DLL
    def_lines = ['LIBRARY "EOSSDK-Win64-Shipping"', "EXPORTS"]
    for exp in exports:
        def_lines.append(f"    {exp}")
    def_content = "\n".join(def_lines)

    c_path = os.path.join(build_dir, "eos_proxy.c")
    asm_path = os.path.join(build_dir, "eos_fwd.asm")
    def_path = os.path.join(build_dir, "eos_proxy.def")
    dll_path = os.path.join(build_dir, "EOSSDK-Win64-Shipping.dll")

    with open(c_path, "w", encoding="ascii", errors="replace") as f:
        f.write(c_source)
    with open(asm_path, "w", encoding="ascii") as f:
        f.write(asm_source)
    with open(def_path, "w", encoding="ascii") as f:
        f.write(def_content)

    print(f"[+] Generated C ({os.path.getsize(c_path):,}B), ASM ({os.path.getsize(asm_path):,}B), DEF")

    # Compile: cl + ml64
    cmd = (
        f'"{vcvars}" >nul 2>&1 && '
        f'ml64 /nologo /c /Fo"{build_dir}\\eos_fwd.obj" "{asm_path}" && '
        f'cl /nologo /O2 /c /Fo"{build_dir}\\eos_proxy.obj" "{c_path}" && '
        f'link /nologo /DLL /DEF:"{def_path}" '
        f'"{build_dir}\\eos_proxy.obj" "{build_dir}\\eos_fwd.obj" '
        f'advapi32.lib kernel32.lib '
        f'/OUT:"{dll_path}"'
    )
    print("[*] Compiling EOSSDK-Win64-Shipping.dll (x64)...")

    result = subprocess.run(cmd, shell=True, capture_output=True, cwd=build_dir)

    if not os.path.exists(dll_path) or os.path.getsize(dll_path) == 0:
        print("[-] Build failed")
        try:
            out = result.stdout.decode("utf-8", errors="replace")
            err = result.stderr.decode("utf-8", errors="replace")
            print(out[:2000])
            print(err[:2000])
        except:
            pass
        return False

    size = os.path.getsize(dll_path)
    print(f"[+] Built EOSSDK-Win64-Shipping.dll ({size:,} bytes)")
    return True


def deploy(game_dir):
    build_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "build")
    proxy_dll = os.path.join(build_dir, "EOSSDK-Win64-Shipping.dll")

    if not os.path.exists(proxy_dll):
        print("[-] Proxy DLL not built yet")
        return False

    # Find EOS SDK in game
    eos_found = None
    for root, dirs, files in os.walk(game_dir):
        for f in files:
            if f.lower() == "eossdk-win64-shipping.dll":
                eos_found = os.path.join(root, f)
                break
        if eos_found:
            break

    if not eos_found:
        # Check if already deployed (look for _o)
        for root, dirs, files in os.walk(game_dir):
            for f in files:
                if f.lower() == "eossdk-win64-shipping_o.dll":
                    eos_found = os.path.join(root, f.replace("_o.dll", ".dll"))
                    break
            if eos_found:
                break

    if not eos_found:
        print("[-] EOSSDK-Win64-Shipping.dll not found in game directory")
        return False

    eos_dir = os.path.dirname(eos_found)
    original = os.path.join(eos_dir, "EOSSDK-Win64-Shipping_o.dll")

    if not os.path.exists(original):
        if os.path.exists(eos_found):
            shutil.copy2(eos_found, original)
            print(f"[+] Backed up original to {original}")
    else:
        print(f"[*] Original backup exists: {original}")

    shutil.copy2(proxy_dll, eos_found)
    print(f"[+] Deployed proxy to {eos_found}")

    # Add EOSAuthWrapper to OnlineFix.ini
    # Find OnlineFix.ini in game root
    ini_path = os.path.join(game_dir, "OnlineFix.ini")
    if os.path.exists(ini_path):
        with open(ini_path, "r") as f:
            content = f.read()
        if "[EOSAuthWrapper]" not in content:
            content += "\n[EOSAuthWrapper]\nDeviceIdAuth=1\n"
            with open(ini_path, "w", encoding="ascii", errors="replace") as f:
                f.write(content)
            print("[+] Added [EOSAuthWrapper] to OnlineFix.ini")
    else:
        with open(ini_path, "w", encoding="ascii") as f:
            f.write("[EOSAuthWrapper]\nDeviceIdAuth=1\n")
        print("[+] Created OnlineFix.ini")

    return True


def main():
    parser = argparse.ArgumentParser(description="Build EOS SDK Proxy DLL")
    parser.add_argument("--game-dir", help="Game directory")
    parser.add_argument("--deploy", action="store_true", help="Deploy after building")
    args = parser.parse_args()

    if build(args.game_dir):
        if args.deploy and args.game_dir:
            deploy(args.game_dir)


if __name__ == "__main__":
    main()
