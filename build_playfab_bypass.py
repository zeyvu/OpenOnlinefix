#!/usr/bin/env python3
"""Build PlayFab Auth Bypass DLL using Mono embedding API.

Hooks PlayFabClientAPI.LoginWithSteam at the JIT level to redirect to
LoginWithCustomID, bypassing server-side Steam ticket validation.

Same approach as build_photon_auth_bypass.py but for PlayFab games
(Raft, Valheim, Risk of Rain 2).
"""

import os
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
BUILD_DIR = SCRIPT_DIR / "build"


C_SOURCE = r"""
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>

typedef void* MonoDomain;
typedef void* MonoAssembly;
typedef void* MonoImage;
typedef void* MonoClass;
typedef void* MonoMethod;
typedef void* MonoObject;
typedef void* MonoString;

static MonoDomain  (*mono_get_root_domain)(void);
static void        (*mono_thread_attach)(MonoDomain);
static MonoAssembly* (*mono_domain_assembly_open)(MonoDomain, const char*);
static MonoImage*  (*mono_assembly_get_image)(MonoAssembly);
static const char* (*mono_image_get_name)(MonoImage);
static void        (*mono_assembly_foreach)(void (*func)(MonoAssembly*, void*), void*);
static MonoClass*  (*mono_class_from_name)(MonoImage, const char*, const char*);
static MonoMethod* (*mono_class_get_method_from_name)(MonoClass, const char*, int);
static void*       (*mono_compile_method)(MonoMethod);
static MonoString* (*mono_string_new)(MonoDomain, const char*);
static MonoObject* (*mono_runtime_invoke)(MonoMethod, void*, void**, MonoObject**);
static MonoObject* (*mono_object_new)(MonoDomain, MonoClass);
static void*       (*mono_class_get_field_from_name)(MonoClass, const char*);
static void        (*mono_field_set_value)(MonoObject*, void*, void*);
static void*       (*mono_domain_get)(void);

static FILE* g_log = NULL;
static HMODULE g_mono = NULL;
static BYTE g_login_orig[14];
static void* g_login_jit_addr = NULL;
static MonoMethod* g_loginCustom_method = NULL;
static MonoDomain* g_domain = NULL;

static void dlog(const char* fmt, ...) {
    va_list ap;
    if (!g_log) {
        char p[MAX_PATH];
        char* s;
        GetModuleFileNameA(NULL, p, MAX_PATH);
        s = strrchr(p, '\\');
        if (s) *(s + 1) = 0;
        strcat(p, "playfab_bypass.log");
        g_log = fopen(p, "a");
    }
    if (!g_log) return;
    va_start(ap, fmt);
    fprintf(g_log, "[PlayFabBypass] ");
    vfprintf(g_log, fmt, ap);
    fprintf(g_log, "\n");
    fflush(g_log);
    va_end(ap);
}

typedef struct {
    const char* target_name;
    MonoImage* found_image;
} PlayFabSearchCtx;

static void pf_assembly_search_cb(MonoAssembly* assembly, void* user_data) {
    PlayFabSearchCtx* ctx = (PlayFabSearchCtx*)user_data;
    MonoImage* image;
    const char* name;
    if (ctx->found_image) return;
    image = (MonoImage*)mono_assembly_get_image(assembly);
    if (!image) return;
    name = mono_image_get_name(image);
    if (name && strcmp(name, ctx->target_name) == 0) {
        ctx->found_image = image;
        dlog("Found assembly: %s", name);
    }
}

static int load_mono(void) {
    const char* names[] = {
        "mono-2.0-bdwgc.dll", "mono-2.0-sgen.dll", "mono.dll", NULL
    };
    char base[MAX_PATH];
    char try_path[MAX_PATH];
    char* slash;
    int i;

    GetModuleFileNameA(NULL, base, MAX_PATH);
    slash = strrchr(base, '\\');
    if (slash) *(slash + 1) = 0;

    for (i = 0; names[i]; i++) {
        snprintf(try_path, MAX_PATH, "%sMonoBleedingEdge\\EmbedRuntime\\%s", base, names[i]);
        g_mono = LoadLibraryA(try_path);
        if (g_mono) { dlog("Loaded Mono: %s", try_path); break; }
        snprintf(try_path, MAX_PATH, "%s%s", base, names[i]);
        g_mono = LoadLibraryA(try_path);
        if (g_mono) { dlog("Loaded Mono: %s", try_path); break; }
        g_mono = GetModuleHandleA(names[i]);
        if (g_mono) { dlog("Mono already loaded: %s", names[i]); break; }
    }
    if (!g_mono) return 0;

#define RESOLVE(name) *(void**)&name = (void*)GetProcAddress(g_mono, #name); \
    if (!name) { dlog("Missing: " #name); return 0; }

    RESOLVE(mono_get_root_domain)
    RESOLVE(mono_thread_attach)
    RESOLVE(mono_domain_assembly_open)
    RESOLVE(mono_assembly_get_image)
    RESOLVE(mono_image_get_name)
    RESOLVE(mono_assembly_foreach)
    RESOLVE(mono_class_from_name)
    RESOLVE(mono_class_get_method_from_name)
    RESOLVE(mono_compile_method)
    RESOLVE(mono_string_new)
    RESOLVE(mono_runtime_invoke)
    RESOLVE(mono_object_new)
    RESOLVE(mono_class_get_field_from_name)
    RESOLVE(mono_field_set_value)
    RESOLVE(mono_domain_get)
#undef RESOLVE

    dlog("All Mono API functions resolved");
    return 1;
}

static void __stdcall hooked_LoginWithSteam(void* request, void* onSuccess,
    void* onError, void* customData, void* extraHeaders)
{
    MonoDomain* domain;
    MonoImage* pfImg;
    MonoClass* reqClass;
    MonoMethod* ctor;
    MonoMethod* setCustomId;
    MonoMethod* setCreateAccount;
    MonoObject* exc = NULL;
    MonoObject* reqObj;
    MonoString* customId;
    void* args[5];
    char hwid[64];
    DWORD sz;

    dlog("LoginWithSteam intercepted! Redirecting to LoginWithCustomID");

    if (!g_loginCustom_method || !g_domain) {
        dlog("No LoginWithCustomID method available, cannot redirect");
        return;
    }

    domain = (MonoDomain*)mono_domain_get();
    if (!domain) {
        dlog("No mono domain");
        return;
    }
    mono_thread_attach(domain);

    {
        PlayFabSearchCtx ctx = { "PlayFab", NULL };
        mono_assembly_foreach(pf_assembly_search_cb, &ctx);
        pfImg = ctx.found_image;
    }
    if (!pfImg) {
        dlog("Cannot find PlayFab assembly in hook");
        return;
    }

    reqClass = (MonoClass*)mono_class_from_name(pfImg,
        "PlayFab.ClientModels", "LoginWithCustomIDRequest");
    if (!reqClass) {
        dlog("LoginWithCustomIDRequest class not found");
        return;
    }

    reqObj = (MonoObject*)mono_object_new(domain, reqClass);
    if (!reqObj) {
        dlog("Failed to allocate LoginWithCustomIDRequest");
        return;
    }
    ctor = (MonoMethod*)mono_class_get_method_from_name(reqClass, ".ctor", 0);
    if (ctor) {
        mono_runtime_invoke(ctor, reqObj, NULL, &exc);
        if (exc) {
            dlog("LoginWithCustomIDRequest .ctor threw exception");
            exc = NULL;
        }
    }
    dlog("Created LoginWithCustomIDRequest object");

    /* Generate a device-unique ID from computer name */
    sz = sizeof(hwid);
    if (!GetComputerNameA(hwid, &sz)) {
        strcpy(hwid, "OnlineFix_User");
    }
    strncat(hwid, "_OFBypass", sizeof(hwid) - strlen(hwid) - 1);

    customId = (MonoString*)mono_string_new(domain, hwid);

    /* Try property setter first, fall back to direct field set */
    setCustomId = (MonoMethod*)mono_class_get_method_from_name(reqClass,
        "set_CustomId", 1);
    if (setCustomId) {
        args[0] = customId;
        mono_runtime_invoke(setCustomId, reqObj, args, &exc);
        dlog("Set CustomId via setter = %s (exc=%d)", hwid, exc ? 1 : 0);
        exc = NULL;
    } else {
        void* field = mono_class_get_field_from_name(reqClass, "<CustomId>k__BackingField");
        if (!field) field = mono_class_get_field_from_name(reqClass, "CustomId");
        if (field) {
            mono_field_set_value(reqObj, field, customId);
            dlog("Set CustomId via field = %s", hwid);
        } else {
            dlog("WARNING: Could not find CustomId field!");
        }
    }

    setCreateAccount = (MonoMethod*)mono_class_get_method_from_name(reqClass,
        "set_CreateAccount", 1);
    if (setCreateAccount) {
        int bTrue = 1;
        args[0] = &bTrue;
        mono_runtime_invoke(setCreateAccount, reqObj, args, &exc);
        dlog("Set CreateAccount via setter (exc=%d)", exc ? 1 : 0);
        exc = NULL;
    } else {
        /* Nullable<bool> backing field — try auto-property pattern first */
        void* field = mono_class_get_field_from_name(reqClass, "<CreateAccount>k__BackingField");
        if (!field) field = mono_class_get_field_from_name(reqClass, "CreateAccount");
        if (field) {
            /* Nullable<bool> is { bool hasValue; bool value; } = { 1, 1 } for true */
            unsigned char nbool[2] = { 1, 1 };
            mono_field_set_value(reqObj, field, nbool);
            dlog("Set CreateAccount via field (Nullable<bool>)");
        } else {
            dlog("WARNING: Could not find CreateAccount field!");
        }
    }

    /* Call LoginWithCustomID(request, onSuccess, onError, customData, extraHeaders) */
    args[0] = reqObj;
    args[1] = onSuccess;
    args[2] = onError;
    args[3] = customData;
    args[4] = extraHeaders;
    mono_runtime_invoke(g_loginCustom_method, NULL, args, &exc);
    if (exc) {
        dlog("LoginWithCustomID threw an exception");
    } else {
        dlog("LoginWithCustomID called successfully");
    }
}

static DWORD WINAPI bypass_thread(LPVOID param) {
    int waited;
    MonoDomain* domain = NULL;
    MonoImage* pfImg = NULL;
    MonoClass* clientApiClass;
    MonoMethod* loginSteam;
    void* jit_addr;
    DWORD old;
    BYTE hook[14];

    (void)param;
    dlog("PlayFab auth bypass thread started");
    Sleep(5000);
    dlog("Initial 5s delay done, starting Mono detection");

    if (!load_mono()) {
        dlog("Failed to load Mono API");
        return 1;
    }

    waited = 0;
    while (waited < 90) {
        domain = (MonoDomain*)mono_get_root_domain();
        if (domain) break;
        Sleep(1000);
        waited++;
        if (waited % 10 == 0) dlog("No root domain after %d seconds", waited);
    }
    if (!domain) {
        dlog("Failed to get root domain after 60s");
        return 1;
    }

    mono_thread_attach(domain);
    g_domain = domain;
    dlog("Attached to Mono domain");

    waited = 0;
    pfImg = NULL;
    while (waited < 120) {
        PlayFabSearchCtx ctx = { "PlayFab", NULL };
        mono_assembly_foreach(pf_assembly_search_cb, &ctx);
        if (ctx.found_image) { pfImg = ctx.found_image; break; }
        Sleep(1000);
        waited++;
        if (waited % 15 == 0) dlog("PlayFab assembly not loaded yet (%ds)", waited);
    }
    if (!pfImg) {
        dlog("PlayFab assembly not found after 120s");
        return 1;
    }
    dlog("Found PlayFab assembly image");

    clientApiClass = (MonoClass*)mono_class_from_name(pfImg, "PlayFab", "PlayFabClientAPI");
    if (!clientApiClass) {
        dlog("PlayFabClientAPI class not found");
        return 1;
    }
    dlog("Found PlayFabClientAPI class");

    loginSteam = (MonoMethod*)mono_class_get_method_from_name(
        clientApiClass, "LoginWithSteam", -1);
    if (!loginSteam) {
        dlog("LoginWithSteam not found, trying LoginWithSteamAsync");
        loginSteam = (MonoMethod*)mono_class_get_method_from_name(
            clientApiClass, "LoginWithSteamAsync", -1);
    }
    if (!loginSteam) {
        dlog("No LoginWithSteam method found in PlayFabClientAPI");
        return 1;
    }
    dlog("Found LoginWithSteam method");

    g_loginCustom_method = (MonoMethod*)mono_class_get_method_from_name(
        clientApiClass, "LoginWithCustomID", -1);
    if (g_loginCustom_method) {
        dlog("Found LoginWithCustomID method");
    } else {
        dlog("LoginWithCustomID not found, hook will log but not redirect");
    }

    jit_addr = mono_compile_method(loginSteam);
    if (!jit_addr) {
        dlog("Failed to JIT compile LoginWithSteam");
        return 1;
    }
    g_login_jit_addr = jit_addr;
    dlog("LoginWithSteam JIT address: %p", jit_addr);

    memcpy(g_login_orig, jit_addr, sizeof(g_login_orig));

    VirtualProtect(jit_addr, 14, PAGE_EXECUTE_READWRITE, &old);
    hook[0] = 0x48; hook[1] = 0xB8;
    *(uint64_t*)(hook + 2) = (uint64_t)hooked_LoginWithSteam;
    hook[10] = 0xFF; hook[11] = 0xE0;
    hook[12] = 0x90; hook[13] = 0x90;
    memcpy(jit_addr, hook, 14);
    VirtualProtect(jit_addr, 14, old, &old);
    FlushInstructionCache(GetCurrentProcess(), jit_addr, 14);

    dlog("HOOKED LoginWithSteam -> LoginWithCustomID (native JIT hook)");

    /* Also try to load Harmony-based managed bypass if available */
    {
        MonoAssembly* hbAsm;
        MonoImage* hbImg;
        MonoClass* patcherClass;
        MonoMethod* initMethod;
        char hbPath[MAX_PATH];
        char* s2;

        GetModuleFileNameA(NULL, hbPath, MAX_PATH);
        s2 = strrchr(hbPath, '\\');
        if (s2) *(s2 + 1) = 0;

        /* Try game root first, then Managed subfolder patterns */
        strncat(hbPath, "PlayFabHarmonyBypass.dll", sizeof(hbPath) - strlen(hbPath) - 1);
        hbAsm = (MonoAssembly*)mono_domain_assembly_open(domain, hbPath);
        if (!hbAsm) {
            /* Try *_Data/Managed/ path */
            GetModuleFileNameA(NULL, hbPath, MAX_PATH);
            s2 = strrchr(hbPath, '\\');
            if (s2) *(s2 + 1) = 0;
            strncat(hbPath, "PlayFabHarmonyBypass", sizeof(hbPath) - strlen(hbPath) - 1);
            hbAsm = (MonoAssembly*)mono_domain_assembly_open(domain, hbPath);
        }
        if (hbAsm) {
            hbImg = (MonoImage*)mono_assembly_get_image(hbAsm);
            patcherClass = (MonoClass*)mono_class_from_name(hbImg,
                "PlayFabHarmonyBypass", "PlayFabPatcher");
            if (patcherClass) {
                initMethod = (MonoMethod*)mono_class_get_method_from_name(
                    patcherClass, "Init", 0);
                if (initMethod) {
                    MonoObject* exc2 = NULL;
                    mono_runtime_invoke(initMethod, NULL, NULL, &exc2);
                    dlog("PlayFabHarmonyBypass.Init() called %s",
                         exc2 ? "(threw exception)" : "successfully");
                } else {
                    dlog("PlayFabHarmonyBypass: Init method not found");
                }
            } else {
                dlog("PlayFabHarmonyBypass: PlayFabPatcher class not found");
            }
        } else {
            dlog("PlayFabHarmonyBypass.dll not found (Harmony bypass not available, using native hook)");
        }
    }

    return 0;
}

__declspec(dllexport) int PlayFabBypass_GetVersion(void) { return 2; }

static HANDLE g_bypass_mutex = NULL;

BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {
    (void)hInst; (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DWORD old;
        DisableThreadLibraryCalls(hInst);
        g_bypass_mutex = CreateMutexA(NULL, FALSE, "Local\\PlayFabBypassGuard");
        if (GetLastError() == ERROR_ALREADY_EXISTS) {
            dlog("PlayFab Bypass DLL loaded (duplicate, skipping)");
            if (g_bypass_mutex) CloseHandle(g_bypass_mutex);
            g_bypass_mutex = NULL;
            return TRUE;
        }
        dlog("PlayFab Bypass DLL loaded");
        CreateThread(NULL, 0, bypass_thread, NULL, 0, NULL);
    } else if (reason == DLL_PROCESS_DETACH) {
        if (g_login_jit_addr) {
            DWORD old;
            VirtualProtect(g_login_jit_addr, 14, PAGE_EXECUTE_READWRITE, &old);
            memcpy(g_login_jit_addr, g_login_orig, 14);
            VirtualProtect(g_login_jit_addr, 14, old, &old);
        }
        if (g_bypass_mutex) CloseHandle(g_bypass_mutex);
        if (g_log) fclose(g_log);
    }
    return TRUE;
}
"""


def build():
    BUILD_DIR.mkdir(exist_ok=True)

    c_path = BUILD_DIR / "playfab_bypass.c"
    c_path.write_text(C_SOURCE, encoding="utf-8")
    print(f"[+] Generated {c_path} ({len(C_SOURCE):,} bytes)")

    dll_path = BUILD_DIR / "PlayFabBypass.dll"
    vcvars = r"C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat"
    obj_path = BUILD_DIR / "playfab_bypass.obj"

    cmd = (
        f'"{vcvars}" >nul 2>&1 && '
        f'cl /nologo /O2 /LD /GS- /TC '
        f'/Fe:"{dll_path}" /Fo:"{obj_path}" "{c_path}" '
        f'/link /DLL kernel32.lib user32.lib advapi32.lib'
    )

    print("[*] Compiling PlayFabBypass.dll (x64)...")
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=str(BUILD_DIR))
    if r.returncode != 0:
        print(f"[-] Compile failed:\n{r.stdout}\n{r.stderr}")
        return False

    if dll_path.exists():
        print(f"[+] Built {dll_path} ({dll_path.stat().st_size:,} bytes)")
        return True
    else:
        print("[-] DLL not found after compile")
        return False


if __name__ == "__main__":
    build()
