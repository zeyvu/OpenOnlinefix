#!/usr/bin/env python3
"""
build_eos_proxy.py - Build an EOS SDK proxy DLL that:
  1. Forwards all EOS exports to the original EOSSDK-Win64-Shipping_o.dll
  2. Intercepts EOS_Platform_GetAntiCheatClientInterface -> fake handle (bypasses EAC)
  3. Intercepts EOS_Connect_Login -> DeviceIdAuth fallback to fake login
  4. Stubs all EOS_AntiCheatClient_* / EOS_AntiCheatServer_* to return success

Usage:
  python build_eos_proxy.py --eossdk <path_to_real_EOSSDK.dll> [--out <output_dir>]
  python build_eos_proxy.py --deploy <game_dir> [--arch x64|x86]
  python build_eos_proxy.py --restore <game_dir>
"""

import argparse
import os
import shutil
import struct
import subprocess
import sys


# ---------------------------------------------------------------------------
# PE export parser (minimal, no pefile dependency)
# ---------------------------------------------------------------------------

def read_exports_from_dll(dll_path):
    """Read all named exports from a PE DLL."""
    with open(dll_path, "rb") as f:
        data = f.read()

    if data[:2] != b"MZ":
        raise ValueError("Not a PE file")

    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_offset:pe_offset+4] != b"PE\0\0":
        raise ValueError("Invalid PE signature")

    machine = struct.unpack_from("<H", data, pe_offset + 4)[0]
    is_64 = machine == 0x8664

    if is_64:
        opt_offset = pe_offset + 24
        export_rva = struct.unpack_from("<I", data, opt_offset + 112)[0]
        num_sections = struct.unpack_from("<H", data, pe_offset + 6)[0]
        sections_offset = pe_offset + 24 + 240
    else:
        opt_offset = pe_offset + 24
        export_rva = struct.unpack_from("<I", data, opt_offset + 96)[0]
        num_sections = struct.unpack_from("<H", data, pe_offset + 6)[0]
        sections_offset = pe_offset + 24 + 224

    if export_rva == 0:
        return []

    sections = []
    for i in range(num_sections):
        s_off = sections_offset + i * 40
        vsize = struct.unpack_from("<I", data, s_off + 8)[0]
        vrva = struct.unpack_from("<I", data, s_off + 12)[0]
        rawsize = struct.unpack_from("<I", data, s_off + 16)[0]
        rawptr = struct.unpack_from("<I", data, s_off + 20)[0]
        sections.append((vrva, vsize, rawptr, rawsize))

    def rva_to_offset(rva):
        for vrva, vsize, rawptr, rawsize in sections:
            if vrva <= rva < vrva + max(vsize, rawsize):
                return rawptr + (rva - vrva)
        return None

    exp_off = rva_to_offset(export_rva)
    if exp_off is None:
        return []

    num_names = struct.unpack_from("<I", data, exp_off + 24)[0]
    names_rva = struct.unpack_from("<I", data, exp_off + 32)[0]
    names_off = rva_to_offset(names_rva)
    if names_off is None:
        return []

    exports = []
    for i in range(num_names):
        name_rva = struct.unpack_from("<I", data, names_off + i * 4)[0]
        name_off = rva_to_offset(name_rva)
        if name_off is None:
            continue
        end = data.index(b"\0", name_off)
        name = data[name_off:end].decode("ascii", errors="replace")
        exports.append(name)

    return sorted(exports)


# ---------------------------------------------------------------------------
# Functions we intercept (not forwarded via DEF)
# ---------------------------------------------------------------------------

INTERCEPTED_FUNCTIONS = {
    "EOS_Initialize",
    "EOS_Platform_Create",
    "EOS_Platform_GetAntiCheatClientInterface",
    "EOS_Platform_GetAntiCheatServerInterface",
    "EOS_Platform_GetConnectInterface",
    "EOS_Platform_Tick",
    "EOS_Connect_Login",
    "EOS_Connect_CreateDeviceId",
    "EOS_Connect_DeleteDeviceId",
    "EOS_Connect_GetLoggedInUsersCount",
    "EOS_Connect_GetLoggedInUserByIndex",
    "EOS_Connect_GetLoginStatus",
    "EOS_Connect_AddNotifyAuthExpiration",
    "EOS_Connect_AddNotifyLoginStatusChanged",
    "EOS_Connect_RemoveNotifyAuthExpiration",
    "EOS_Connect_RemoveNotifyLoginStatusChanged",
    "EOS_Connect_CopyIdToken",
    "EOS_Connect_CopyProductUserInfo",
    "EOS_Connect_CopyProductUserExternalAccountByAccountId",
    "EOS_Connect_CopyProductUserExternalAccountByAccountType",
    "EOS_Connect_CopyProductUserExternalAccountByIndex",
    "EOS_Connect_CreateUser",
    "EOS_Connect_ExternalAccountInfo_Release",
    "EOS_Connect_GetExternalAccountMapping",
    "EOS_Connect_GetProductUserExternalAccountCount",
    "EOS_Connect_GetProductUserIdMapping",
    "EOS_Connect_IdToken_Release",
    "EOS_Connect_LinkAccount",
    "EOS_Connect_Logout",
    "EOS_Connect_QueryExternalAccountMappings",
    "EOS_Connect_QueryProductUserIdMappings",
    "EOS_Connect_TransferDeviceIdAccount",
    "EOS_Connect_UnlinkAccount",
    "EOS_Connect_VerifyIdToken",
    "EOS_AntiCheatClient_AddExternalIntegrityCatalog",
    "EOS_AntiCheatClient_AddNotifyClientIntegrityViolated",
    "EOS_AntiCheatClient_AddNotifyMessageToPeer",
    "EOS_AntiCheatClient_AddNotifyMessageToServer",
    "EOS_AntiCheatClient_AddNotifyPeerActionRequired",
    "EOS_AntiCheatClient_AddNotifyPeerAuthStatusChanged",
    "EOS_AntiCheatClient_BeginSession",
    "EOS_AntiCheatClient_EndSession",
    "EOS_AntiCheatClient_GetModuleBuildId",
    "EOS_AntiCheatClient_GetProtectMessageOutputLength",
    "EOS_AntiCheatClient_PollStatus",
    "EOS_AntiCheatClient_ProtectMessage",
    "EOS_AntiCheatClient_ReceiveMessageFromPeer",
    "EOS_AntiCheatClient_ReceiveMessageFromServer",
    "EOS_AntiCheatClient_RegisterPeer",
    "EOS_AntiCheatClient_RemoveNotifyClientIntegrityViolated",
    "EOS_AntiCheatClient_RemoveNotifyMessageToPeer",
    "EOS_AntiCheatClient_RemoveNotifyMessageToServer",
    "EOS_AntiCheatClient_RemoveNotifyPeerActionRequired",
    "EOS_AntiCheatClient_RemoveNotifyPeerAuthStatusChanged",
    "EOS_AntiCheatClient_Reserved01",
    "EOS_AntiCheatClient_Reserved02",
    "EOS_AntiCheatClient_UnprotectMessage",
    "EOS_AntiCheatClient_UnregisterPeer",
    "EOS_AntiCheatServer_AddNotifyClientActionRequired",
    "EOS_AntiCheatServer_AddNotifyClientAuthStatusChanged",
    "EOS_AntiCheatServer_AddNotifyMessageToClient",
    "EOS_AntiCheatServer_BeginSession",
    "EOS_AntiCheatServer_EndSession",
    "EOS_AntiCheatServer_GetProtectMessageOutputLength",
    "EOS_AntiCheatServer_LogEvent",
    "EOS_AntiCheatServer_LogGameRoundEnd",
    "EOS_AntiCheatServer_LogGameRoundStart",
    "EOS_AntiCheatServer_LogPlayerDespawn",
    "EOS_AntiCheatServer_LogPlayerRevive",
    "EOS_AntiCheatServer_LogPlayerSpawn",
    "EOS_AntiCheatServer_LogPlayerTakeDamage",
    "EOS_AntiCheatServer_LogPlayerTick",
    "EOS_AntiCheatServer_LogPlayerUseAbility",
    "EOS_AntiCheatServer_LogPlayerUseWeapon",
    "EOS_AntiCheatServer_ProtectMessage",
    "EOS_AntiCheatServer_ReceiveMessageFromClient",
    "EOS_AntiCheatServer_RegisterClient",
    "EOS_AntiCheatServer_RegisterEvent",
    "EOS_AntiCheatServer_RemoveNotifyClientActionRequired",
    "EOS_AntiCheatServer_RemoveNotifyClientAuthStatusChanged",
    "EOS_AntiCheatServer_RemoveNotifyMessageToClient",
    "EOS_AntiCheatServer_SetClientDetails",
    "EOS_AntiCheatServer_SetClientNetworkState",
    "EOS_AntiCheatServer_SetGameSessionId",
    "EOS_AntiCheatServer_UnprotectMessage",
    "EOS_AntiCheatServer_UnregisterClient",
}


# ---------------------------------------------------------------------------
# C source template
# ---------------------------------------------------------------------------

C_SOURCE = r"""
/*
 * EOS SDK Proxy DLL - Generated by build_eos_proxy.py
 *
 * Forwards all EOS exports to EOSSDK-Win64-Shipping_o.dll via linker DEF,
 * intercepts anti-cheat and auth to bypass EAC and EOS login.
 */

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>

#pragma comment(lib, "advapi32.lib")

/* ------------------------------------------------------------------ */
/* Logging                                                             */
/* ------------------------------------------------------------------ */

static FILE* g_log = NULL;
static CRITICAL_SECTION g_log_cs;
static char g_our_dir[MAX_PATH];

static void eos_log(const char* fmt, ...) {
    if (!g_log) return;
    EnterCriticalSection(&g_log_cs);
    va_list ap;
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fprintf(g_log, "\n");
    fflush(g_log);
    LeaveCriticalSection(&g_log_cs);
}

/* ------------------------------------------------------------------ */
/* Original DLL + resolved functions                                   */
/* ------------------------------------------------------------------ */

static HMODULE g_original = NULL;

#define EOS_Success              0
#define EOS_NotFound             11
#define EOS_InvalidCredentials   24
#define EOS_AlreadyPending       28

typedef void* EOS_HPlatform;
typedef void* EOS_HConnect;
typedef void* EOS_ProductUserId;
typedef void* EOS_ContinuanceToken;
typedef int32_t EOS_EResult;
typedef uint64_t EOS_NotificationId;

static EOS_HPlatform g_platform = NULL;
static EOS_HConnect g_connect = NULL;
static int g_logged_in = 0;
static int g_cfg_device_id_auth = 1;

static int g_fake_eac_handle = 0xEAC;
static int g_fake_eac_server_handle = 0xEAC5;
static char g_fake_puid_buf[64] = "00000000deadbeef00000000deadbeef";
static EOS_ProductUserId g_fake_puid = NULL;

/* ------------------------------------------------------------------ */
/* Config                                                              */
/* ------------------------------------------------------------------ */

static void load_config(void) {
    char ini_path[MAX_PATH];
    snprintf(ini_path, MAX_PATH, "%s\\OnlineFix.ini", g_our_dir);
    g_cfg_device_id_auth = (int)GetPrivateProfileIntA("EOSAuthWrapper", "DeviceIdAuth", 1, ini_path);
    eos_log("Config: DeviceIdAuth=%d", g_cfg_device_id_auth);
}

/* ------------------------------------------------------------------ */
/* Original DLL loading                                                */
/* ------------------------------------------------------------------ */

static int load_original(void) {
    if (g_original) return 1;
    char path[MAX_PATH];

    /* Look for _o.dll next to us */
    snprintf(path, MAX_PATH, "%s\\EOSSDK-Win64-Shipping_o.dll", g_our_dir);
    g_original = LoadLibraryExA(path, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (g_original) {
        eos_log("Loaded original EOS (own dir): %s", path);
        return 1;
    }

    /* Walk up directories to find it */
    char parent[MAX_PATH];
    strncpy(parent, g_our_dir, MAX_PATH);
    parent[MAX_PATH-1] = '\0';
    for (int depth = 0; depth < 8; depth++) {
        char* last = strrchr(parent, '\\');
        if (!last) break;
        *last = '\0';
        snprintf(path, MAX_PATH, "%s\\EOSSDK-Win64-Shipping_o.dll", parent);
        g_original = LoadLibraryExA(path, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
        if (g_original) {
            eos_log("Loaded original EOS: %s", path);
            return 1;
        }
    }

    /* Recursive search from game root */
    /* (Handled by deploy script placing _o.dll in correct location) */
    eos_log("ERROR: Could not find EOSSDK-Win64-Shipping_o.dll");
    return 0;
}

static FARPROC get_orig(const char* name) {
    if (!g_original && !load_original()) return NULL;
    return GetProcAddress(g_original, name);
}

/* ------------------------------------------------------------------ */
/* Platform interceptors                                               */
/* ------------------------------------------------------------------ */

typedef int32_t       (__stdcall *pfn_Initialize)(const void*);
typedef EOS_HPlatform (__stdcall *pfn_Platform_Create)(const void*);
typedef EOS_HConnect  (__stdcall *pfn_Platform_GetConnectInterface)(EOS_HPlatform);
typedef void          (__stdcall *pfn_Platform_Tick)(EOS_HPlatform);

__declspec(dllexport)
int32_t __stdcall EOS_Initialize(const void* Options) {
    pfn_Initialize real = (pfn_Initialize)get_orig("EOS_Initialize");
    if (!real) { eos_log("EOS_Initialize: original not found!"); return -1; }
    eos_log("EOS_Initialize: calling real at %p with Options=%p", real, Options);
    int32_t result = real(Options);
    eos_log("EOS_Initialize: result=%d", result);
    return result;
}

__declspec(dllexport)
EOS_HPlatform __stdcall EOS_Platform_Create(const void* Options) {
    pfn_Platform_Create real = (pfn_Platform_Create)get_orig("EOS_Platform_Create");
    if (!real) { eos_log("EOS_Platform_Create: original not found!"); return NULL; }

    int32_t api_ver = *(int32_t*)Options;
    eos_log("EOS_Platform_Create: ApiVersion=%d, passing options unchanged", api_ver);

    g_platform = real(Options);
    eos_log("EOS_Platform_Create: real platform: %p", g_platform);
    return g_platform;
}

__declspec(dllexport)
void* __stdcall EOS_Platform_GetAntiCheatClientInterface(EOS_HPlatform h) {
    (void)h;
    eos_log("EOS_Platform_GetAntiCheatClientInterface -> fake handle");
    return &g_fake_eac_handle;
}

__declspec(dllexport)
void* __stdcall EOS_Platform_GetAntiCheatServerInterface(EOS_HPlatform h) {
    (void)h;
    eos_log("EOS_Platform_GetAntiCheatServerInterface -> fake handle");
    return &g_fake_eac_server_handle;
}

__declspec(dllexport)
EOS_HConnect __stdcall EOS_Platform_GetConnectInterface(EOS_HPlatform h) {
    pfn_Platform_GetConnectInterface real =
        (pfn_Platform_GetConnectInterface)get_orig("EOS_Platform_GetConnectInterface");
    if (real) { g_connect = real(h); eos_log("Got Connect interface: %p", g_connect); }
    return g_connect;
}

static int g_tick_count = 0;
__declspec(dllexport)
void __stdcall EOS_Platform_Tick(EOS_HPlatform h) {
    pfn_Platform_Tick real = (pfn_Platform_Tick)get_orig("EOS_Platform_Tick");
    if (real) {
        __try {
            real(h);
        } __except(EXCEPTION_EXECUTE_HANDLER) {
            if (g_tick_count == 0) eos_log("EOS_Platform_Tick CRASHED (code=0x%08X), suppressing future ticks", GetExceptionCode());
            g_tick_count++;
        }
    }
}

/* ------------------------------------------------------------------ */
/* Anti-cheat callback simulation                                      */
/* ------------------------------------------------------------------ */

typedef struct {
    void* ClientData;
    const void* MessageData;
    uint32_t MessageDataSizeBytes;
} EAC_MessageToServerCBInfo;

typedef void (__stdcall *EAC_MessageToServerCB)(const EAC_MessageToServerCBInfo*);

static EAC_MessageToServerCB g_eac_msg_cb = NULL;
static void* g_eac_msg_cd = NULL;
static int g_eac_session_active = 0;

static DWORD WINAPI eac_simulate_thread(LPVOID param) {
    (void)param;
    Sleep(500);
    if (g_eac_msg_cb && g_eac_session_active) {
        /* Send a fake anti-cheat handshake message to simulate EAC startup */
        static unsigned char fake_handshake[] = {
            0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x45, 0x41, 0x43, 0x00
        };
        EAC_MessageToServerCBInfo info;
        memset(&info, 0, sizeof(info));
        info.ClientData = g_eac_msg_cd;
        info.MessageData = fake_handshake;
        info.MessageDataSizeBytes = sizeof(fake_handshake);
        eos_log("EAC simulation: sending fake handshake message to server callback");
        g_eac_msg_cb(&info);
    }
    return 0;
}

/* ------------------------------------------------------------------ */
/* Connect login                                                       */
/* ------------------------------------------------------------------ */

/* IMPORTANT: EOS callback structs always have ClientData as 2nd field */
typedef struct {
    EOS_EResult ResultCode;
    void* ClientData;
    EOS_ProductUserId LocalUserId;
    EOS_ContinuanceToken ContinuanceToken;
} ConnectLoginCBInfo;

typedef void (__stdcall *ConnectLoginCB)(const ConnectLoginCBInfo*);

typedef struct {
    EOS_EResult ResultCode;
    void* ClientData;
} CreateDeviceIdCBInfo;

typedef void (__stdcall *CreateDeviceIdCB)(const CreateDeviceIdCBInfo*);

typedef void (__stdcall *pfn_Connect_Login)(EOS_HConnect, const void*, void*, ConnectLoginCB);
typedef void (__stdcall *pfn_Connect_CreateDeviceId)(EOS_HConnect, const void*, void*, CreateDeviceIdCB);

static ConnectLoginCB g_login_cb = NULL;
static void* g_login_cd = NULL;

static void do_fake_login(void) {
    if (!g_login_cb) return;
    eos_log("Performing fake login (success) ClientData=%p", g_login_cd);
    ConnectLoginCBInfo info;
    memset(&info, 0, sizeof(info));
    info.ResultCode = EOS_Success;
    info.ClientData = g_login_cd;
    info.LocalUserId = g_fake_puid;
    info.ContinuanceToken = NULL;
    g_logged_in = 1;
    g_login_cb(&info);
}

static void __stdcall on_deviceid_created(const CreateDeviceIdCBInfo* Data) {
    eos_log("DeviceId callback (result=%d)", Data->ResultCode);
    if (Data->ResultCode != EOS_Success) {
        eos_log("DeviceId creation failed (result=%d), falling back to fake login", Data->ResultCode);
    }
    do_fake_login();
}

__declspec(dllexport)
void __stdcall EOS_Connect_Login(EOS_HConnect Handle, const void* Options,
    void* ClientData, ConnectLoginCB Callback)
{
    eos_log("EOS_Connect_Login intercepted (DeviceIdAuth=%d) ClientData=%p", g_cfg_device_id_auth, ClientData);
    g_login_cb = Callback;
    g_login_cd = ClientData;

    if (!g_connect) {
        pfn_Platform_GetConnectInterface gc =
            (pfn_Platform_GetConnectInterface)get_orig("EOS_Platform_GetConnectInterface");
        if (gc && g_platform) g_connect = gc(g_platform);
        eos_log("Got Connect interface: %p", g_connect);
    }

    if (g_cfg_device_id_auth && g_connect) {
        eos_log("Creating DeviceId...");
        pfn_Connect_CreateDeviceId create =
            (pfn_Connect_CreateDeviceId)get_orig("EOS_Connect_CreateDeviceId");
        if (create) {
            struct { int32_t ApiVersion; int32_t _pad; const char* DeviceModel; } opts = {1, 0, "PC"};
            create(g_connect, &opts, ClientData, on_deviceid_created);
            return;
        }
    }

    do_fake_login();
}

__declspec(dllexport)
void __stdcall EOS_Connect_CreateDeviceId(EOS_HConnect Handle, const void* Options,
    void* ClientData, CreateDeviceIdCB Callback)
{
    eos_log("EOS_Connect_CreateDeviceId intercepted");
    pfn_Connect_CreateDeviceId real =
        (pfn_Connect_CreateDeviceId)get_orig("EOS_Connect_CreateDeviceId");
    if (real) { real(Handle, Options, ClientData, Callback); }
    else if (Callback) { CreateDeviceIdCBInfo info = { EOS_Success, ClientData }; Callback(&info); }
}

__declspec(dllexport)
void __stdcall EOS_Connect_DeleteDeviceId(void* h, const void* o, void* cd, void* cb) {
    (void)h;(void)o;(void)cd;(void)cb;
    eos_log("EOS_Connect_DeleteDeviceId (stubbed)");
}

__declspec(dllexport) int32_t __stdcall EOS_Connect_GetLoggedInUsersCount(void* h) { (void)h; return g_logged_in ? 1 : 0; }
__declspec(dllexport) EOS_ProductUserId __stdcall EOS_Connect_GetLoggedInUserByIndex(void* h, int32_t i) { (void)h;(void)i; return g_logged_in ? g_fake_puid : NULL; }
__declspec(dllexport) int32_t __stdcall EOS_Connect_GetLoginStatus(void* h, EOS_ProductUserId u) { (void)h;(void)u; return g_logged_in ? 1 : 0; }
__declspec(dllexport) EOS_NotificationId __stdcall EOS_Connect_AddNotifyAuthExpiration(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; return 1; }
__declspec(dllexport) EOS_NotificationId __stdcall EOS_Connect_AddNotifyLoginStatusChanged(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; return 2; }
__declspec(dllexport) void __stdcall EOS_Connect_RemoveNotifyAuthExpiration(void* h, EOS_NotificationId id) { (void)h;(void)id; }
__declspec(dllexport) void __stdcall EOS_Connect_RemoveNotifyLoginStatusChanged(void* h, EOS_NotificationId id) { (void)h;(void)id; }

/* Additional Connect stubs — prevent forwarding to real SDK which has no session */
__declspec(dllexport) int32_t __stdcall EOS_Connect_CopyIdToken(void* h, const void* o, void** out) { (void)h;(void)o; if(out) *out=NULL; eos_log("EOS_Connect_CopyIdToken -> NotFound"); return 7; /* EOS_NotFound */ }
__declspec(dllexport) int32_t __stdcall EOS_Connect_CopyProductUserInfo(void* h, const void* o, void** out) { (void)h;(void)o; if(out) *out=NULL; return 7; }
__declspec(dllexport) int32_t __stdcall EOS_Connect_CopyProductUserExternalAccountByAccountId(void* h, const void* o, void** out) { (void)h;(void)o; if(out) *out=NULL; return 7; }
__declspec(dllexport) int32_t __stdcall EOS_Connect_CopyProductUserExternalAccountByAccountType(void* h, const void* o, void** out) { (void)h;(void)o; if(out) *out=NULL; return 7; }
__declspec(dllexport) int32_t __stdcall EOS_Connect_CopyProductUserExternalAccountByIndex(void* h, const void* o, void** out) { (void)h;(void)o; if(out) *out=NULL; return 7; }
__declspec(dllexport) void __stdcall EOS_Connect_CreateUser(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; eos_log("EOS_Connect_CreateUser (stubbed)"); }
__declspec(dllexport) void __stdcall EOS_Connect_ExternalAccountInfo_Release(void* info) { (void)info; }
__declspec(dllexport) EOS_ProductUserId __stdcall EOS_Connect_GetExternalAccountMapping(void* h, const void* o) { (void)h;(void)o; return g_fake_puid; }
__declspec(dllexport) uint32_t __stdcall EOS_Connect_GetProductUserExternalAccountCount(void* h, const void* o) { (void)h;(void)o; return 0; }
__declspec(dllexport) int32_t __stdcall EOS_Connect_GetProductUserIdMapping(void* h, const void* o, char* buf, int32_t* len) { (void)h;(void)o; if(buf&&len&&*len>0) buf[0]=0; return 7; }
__declspec(dllexport) void __stdcall EOS_Connect_IdToken_Release(void* token) { (void)token; }
__declspec(dllexport) void __stdcall EOS_Connect_LinkAccount(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; eos_log("EOS_Connect_LinkAccount (stubbed)"); }
__declspec(dllexport) void __stdcall EOS_Connect_Logout(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; g_logged_in=0; eos_log("EOS_Connect_Logout"); }
__declspec(dllexport) void __stdcall EOS_Connect_QueryExternalAccountMappings(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; eos_log("EOS_Connect_QueryExternalAccountMappings (stubbed)"); }
__declspec(dllexport) void __stdcall EOS_Connect_QueryProductUserIdMappings(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; eos_log("EOS_Connect_QueryProductUserIdMappings (stubbed)"); }
__declspec(dllexport) void __stdcall EOS_Connect_TransferDeviceIdAccount(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; }
__declspec(dllexport) void __stdcall EOS_Connect_UnlinkAccount(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; }
__declspec(dllexport) int32_t __stdcall EOS_Connect_VerifyIdToken(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; return EOS_Success; }

/* ------------------------------------------------------------------ */
/* AntiCheatClient stubs - all return success                          */
/* ------------------------------------------------------------------ */

__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_AddExternalIntegrityCatalog(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_NotificationId __stdcall EOS_AntiCheatClient_AddNotifyClientIntegrityViolated(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; return 100; }
__declspec(dllexport) EOS_NotificationId __stdcall EOS_AntiCheatClient_AddNotifyMessageToPeer(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; return 101; }
__declspec(dllexport) EOS_NotificationId __stdcall EOS_AntiCheatClient_AddNotifyMessageToServer(void* h, const void* o, void* cd, void* cb) {
    (void)h;(void)o;
    eos_log("EOS_AntiCheatClient_AddNotifyMessageToServer registered cb=%p cd=%p", cb, cd);
    g_eac_msg_cb = (EAC_MessageToServerCB)cb;
    g_eac_msg_cd = cd;
    return 102;
}
__declspec(dllexport) EOS_NotificationId __stdcall EOS_AntiCheatClient_AddNotifyPeerActionRequired(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; return 103; }
__declspec(dllexport) EOS_NotificationId __stdcall EOS_AntiCheatClient_AddNotifyPeerAuthStatusChanged(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; return 104; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_BeginSession(void* h, const void* o) {
    (void)h;(void)o;
    eos_log("EOS_AntiCheatClient_BeginSession -> Success (fake)");
    g_eac_session_active = 1;
    CreateThread(NULL, 0, eac_simulate_thread, NULL, 0, NULL);
    return EOS_Success;
}
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_EndSession(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) const char* __stdcall EOS_AntiCheatClient_GetModuleBuildId(void* h, const void* o) { (void)h;(void)o; return "0"; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_GetProtectMessageOutputLength(void* h, const void* o, uint32_t* out) { (void)h;(void)o; if(out) *out=0; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_PollStatus(void* h, const void* o, int* v) { (void)h;(void)o; if(v) *v=0; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_ProtectMessage(void* h, const void* o, void* out, uint32_t* outlen) { (void)h;(void)o;(void)out; if(outlen) *outlen=0; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_ReceiveMessageFromPeer(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_ReceiveMessageFromServer(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_RegisterPeer(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) void __stdcall EOS_AntiCheatClient_RemoveNotifyClientIntegrityViolated(void* h, EOS_NotificationId id) { (void)h;(void)id; }
__declspec(dllexport) void __stdcall EOS_AntiCheatClient_RemoveNotifyMessageToPeer(void* h, EOS_NotificationId id) { (void)h;(void)id; }
__declspec(dllexport) void __stdcall EOS_AntiCheatClient_RemoveNotifyMessageToServer(void* h, EOS_NotificationId id) { (void)h;(void)id; }
__declspec(dllexport) void __stdcall EOS_AntiCheatClient_RemoveNotifyPeerActionRequired(void* h, EOS_NotificationId id) { (void)h;(void)id; }
__declspec(dllexport) void __stdcall EOS_AntiCheatClient_RemoveNotifyPeerAuthStatusChanged(void* h, EOS_NotificationId id) { (void)h;(void)id; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_Reserved01(void* h) { (void)h; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_Reserved02(void* h) { (void)h; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_UnprotectMessage(void* h, const void* o, void* out, uint32_t* outlen) { (void)h;(void)o;(void)out; if(outlen) *outlen=0; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatClient_UnregisterPeer(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }

/* AntiCheatServer stubs */
__declspec(dllexport) EOS_NotificationId __stdcall EOS_AntiCheatServer_AddNotifyClientActionRequired(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; return 200; }
__declspec(dllexport) EOS_NotificationId __stdcall EOS_AntiCheatServer_AddNotifyClientAuthStatusChanged(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; return 201; }
__declspec(dllexport) EOS_NotificationId __stdcall EOS_AntiCheatServer_AddNotifyMessageToClient(void* h, const void* o, void* cd, void* cb) { (void)h;(void)o;(void)cd;(void)cb; return 202; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_BeginSession(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_EndSession(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_GetProtectMessageOutputLength(void* h, const void* o, uint32_t* out) { (void)h;(void)o; if(out) *out=0; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_LogEvent(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_LogGameRoundEnd(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_LogGameRoundStart(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_LogPlayerDespawn(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_LogPlayerRevive(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_LogPlayerSpawn(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_LogPlayerTakeDamage(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_LogPlayerTick(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_LogPlayerUseAbility(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_LogPlayerUseWeapon(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_ProtectMessage(void* h, const void* o, void* out, uint32_t* outlen) { (void)h;(void)o;(void)out; if(outlen) *outlen=0; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_ReceiveMessageFromClient(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_RegisterClient(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_RegisterEvent(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) void __stdcall EOS_AntiCheatServer_RemoveNotifyClientActionRequired(void* h, EOS_NotificationId id) { (void)h;(void)id; }
__declspec(dllexport) void __stdcall EOS_AntiCheatServer_RemoveNotifyClientAuthStatusChanged(void* h, EOS_NotificationId id) { (void)h;(void)id; }
__declspec(dllexport) void __stdcall EOS_AntiCheatServer_RemoveNotifyMessageToClient(void* h, EOS_NotificationId id) { (void)h;(void)id; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_SetClientDetails(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_SetClientNetworkState(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_SetGameSessionId(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_UnprotectMessage(void* h, const void* o, void* out, uint32_t* outlen) { (void)h;(void)o;(void)out; if(outlen) *outlen=0; return EOS_Success; }
__declspec(dllexport) EOS_EResult __stdcall EOS_AntiCheatServer_UnregisterClient(void* h, const void* o) { (void)h;(void)o; return EOS_Success; }

/* ------------------------------------------------------------------ */
/* DllMain                                                             */
/* ------------------------------------------------------------------ */

BOOL APIENTRY DllMain(HMODULE hModule, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hModule);
        InitializeCriticalSection(&g_log_cs);

        g_fake_puid = (EOS_ProductUserId)g_fake_puid_buf;

        GetModuleFileNameA(hModule, g_our_dir, MAX_PATH);
        char* slash = strrchr(g_our_dir, '\\');
        if (slash) *slash = '\0';

        char log_path[MAX_PATH];
        snprintf(log_path, MAX_PATH, "%s\\eos_proxy.log", g_our_dir);
        g_log = fopen(log_path, "w");

        eos_log("EOS Proxy loaded, DeviceIdAuth=%d", g_cfg_device_id_auth);
        load_config();

        if (!load_original()) {
            eos_log("WARNING: Original EOSSDK not loaded - non-intercepted calls will crash");
        } else {
            eos_log("Original EOSSDK loaded, non-intercepted exports forwarded via linker");
        }
    } else if (reason == DLL_PROCESS_DETACH) {
        if (g_log) { fclose(g_log); g_log = NULL; }
        if (g_original) { FreeLibrary(g_original); g_original = NULL; }
        DeleteCriticalSection(&g_log_cs);
    }
    return TRUE;
}
"""


# ---------------------------------------------------------------------------
# DEF file generation
# ---------------------------------------------------------------------------

def generate_def_file(all_exports, intercepted):
    """Generate .def with forwarders for non-intercepted exports."""
    lines = ["LIBRARY \"EOSSDK-Win64-Shipping\"", "EXPORTS"]
    forwarded = 0
    for name in sorted(all_exports):
        if name in intercepted:
            lines.append(f"    {name}")
        else:
            lines.append(f"    {name}=EOSSDK-Win64-Shipping_o.{name}")
            forwarded += 1
    return "\n".join(lines) + "\n", forwarded


# ---------------------------------------------------------------------------
# MSVC finder
# ---------------------------------------------------------------------------

def find_vcvars():
    search = [
        r"C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files\Microsoft Visual Studio\18\Professional\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files\Microsoft Visual Studio\18\BuildTools\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files\Microsoft Visual Studio\2022\Professional\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files\Microsoft Visual Studio\2022\Enterprise\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files (x86)\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files (x86)\Microsoft Visual Studio\2019\Community\VC\Auxiliary\Build\vcvarsall.bat",
        r"C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\VC\Auxiliary\Build\vcvarsall.bat",
    ]
    for p in search:
        if os.path.exists(p):
            return p
    return None


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def build_proxy(eossdk_path, output_dir=None, arch="x64"):
    if output_dir is None:
        output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "build")
    os.makedirs(output_dir, exist_ok=True)

    print(f"[*] Reading exports from {eossdk_path}")
    exports = read_exports_from_dll(eossdk_path)
    print(f"[*] Found {len(exports)} named exports")

    def_content, fwd_count = generate_def_file(exports, INTERCEPTED_FUNCTIONS)
    hit = len([e for e in exports if e in INTERCEPTED_FUNCTIONS])
    print(f"[*] {fwd_count} forwarded, {hit} intercepted")

    build_tmp = os.path.join(output_dir, "eos_proxy_build")
    os.makedirs(build_tmp, exist_ok=True)

    c_path = os.path.join(build_tmp, "eos_proxy.c")
    def_path = os.path.join(build_tmp, "eos_proxy.def")

    with open(c_path, "w") as f:
        f.write(C_SOURCE)
    with open(def_path, "w") as f:
        f.write(def_content)

    vcvars = find_vcvars()
    if not vcvars:
        print("[!] Visual Studio not found.")
        return None

    out_dll = os.path.join(output_dir, "EOSSDK-Win64-Shipping.dll")
    if os.path.exists(out_dll):
        os.remove(out_dll)
    vc_arch = "amd64" if arch == "x64" else "x86"
    bat_path = os.path.join(build_tmp, "compile.bat")
    build_log = os.path.join(build_tmp, "build.log")
    abs_c = os.path.abspath(c_path)
    abs_def = os.path.abspath(def_path)
    abs_out = os.path.abspath(out_dll)
    abs_log = os.path.abspath(build_log)

    # Generate import lib DEF — only forwarded exports (exclude intercepted ones)
    orig_def_path = os.path.join(build_tmp, "orig_exports.def")
    with open(orig_def_path, "w") as f:
        f.write("LIBRARY EOSSDK-Win64-Shipping_o\nEXPORTS\n")
        for name in exports:
            if name not in INTERCEPTED_FUNCTIONS:
                f.write(f"    {name}\n")
    abs_orig_def = os.path.abspath(orig_def_path)
    abs_orig_lib = os.path.abspath(os.path.join(build_tmp, "EOSSDK-Win64-Shipping_o.lib"))

    with open(bat_path, "w") as bf:
        bf.write('@echo off\n')
        bf.write(f'call "{vcvars}" {vc_arch}\n')
        bf.write(f'lib /nologo /def:"{abs_orig_def}" '
                 f'/out:"{abs_orig_lib}" /machine:{vc_arch} '
                 f'>"{abs_log}" 2>&1\n')
        bf.write(f'cl /nologo /O2 /W3 /LD /D_CRT_SECURE_NO_WARNINGS '
                 f'"{abs_c}" '
                 f'/Fe:"{abs_out}" '
                 f'/link /DEF:"{abs_def}" '
                 f'/OUT:"{abs_out}" '
                 f'"{abs_orig_lib}" '
                 f'>>"{abs_log}" 2>&1\n')

    print(f"[*] Compiling EOS proxy ({arch})...")
    subprocess.run(["cmd.exe", "/c", bat_path], cwd=build_tmp,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if os.path.exists(out_dll) and os.path.getsize(out_dll) > 0:
        size = os.path.getsize(out_dll)
        print(f"[OK] Built {out_dll} ({size:,} bytes)")
        return out_dll
    else:
        print("[!] Build failed:")
        if os.path.exists(build_log):
            with open(build_log) as f:
                print(f.read())
        return None


def deploy_eos_proxy(game_dir, arch="x64"):
    """Deploy EOS proxy: find EOSSDK, back up original, build proxy, place it."""
    eossdk_path = None
    for root, dirs, files in os.walk(game_dir):
        for f in files:
            if f.lower() == "eossdk-win64-shipping.dll":
                eossdk_path = os.path.join(root, f)
                break
        if eossdk_path:
            break

    if not eossdk_path:
        print(f"[!] EOSSDK-Win64-Shipping.dll not found in {game_dir}")
        return False

    eossdk_dir = os.path.dirname(eossdk_path)
    original_path = os.path.join(eossdk_dir, "EOSSDK-Win64-Shipping_o.dll")

    if not os.path.exists(original_path):
        print(f"[*] Backing up original: -> _o.dll")
        shutil.copy2(eossdk_path, original_path)
    else:
        print(f"[*] Original already backed up at _o.dll")
        # Use original for export reading
        eossdk_path = original_path

    proxy_path = build_proxy(eossdk_path if eossdk_path == original_path else original_path, arch=arch)
    if not proxy_path:
        return False

    target = os.path.join(eossdk_dir, "EOSSDK-Win64-Shipping.dll")
    shutil.copy2(proxy_path, target)
    print(f"[OK] Deployed EOS proxy to {target}")
    return True


def restore_eos(game_dir):
    for root, dirs, files in os.walk(game_dir):
        for f in files:
            if f == "EOSSDK-Win64-Shipping_o.dll":
                original = os.path.join(root, f)
                target = os.path.join(root, "EOSSDK-Win64-Shipping.dll")
                shutil.copy2(original, target)
                os.remove(original)
                print(f"[OK] Restored original EOSSDK at {target}")
                log = os.path.join(root, "eos_proxy.log")
                if os.path.exists(log):
                    os.remove(log)
                return True
    print("[!] No EOSSDK backup (_o.dll) found")
    return False


def main():
    parser = argparse.ArgumentParser(description="Build EOS SDK proxy DLL")
    parser.add_argument("--eossdk", help="Path to real EOSSDK DLL to read exports from")
    parser.add_argument("--out", help="Output directory")
    parser.add_argument("--deploy", help="Game directory to deploy proxy to")
    parser.add_argument("--restore", help="Game directory to restore original EOSSDK")
    parser.add_argument("--arch", default="x64", choices=["x64", "x86"])
    args = parser.parse_args()

    if args.restore:
        restore_eos(args.restore)
    elif args.deploy:
        deploy_eos_proxy(args.deploy, arch=args.arch)
    elif args.eossdk:
        build_proxy(args.eossdk, output_dir=args.out, arch=args.arch)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
