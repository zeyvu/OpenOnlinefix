"""
build_unity_auth_proxy.py - Generates a winhttp.dll proxy for Unity Auth bypass

Creates a winhttp.dll that:
1. Forwards all WinHTTP exports to real System32\\winhttp.dll via ASM trampolines
2. Intercepts HTTPS requests to *.services.api.unity.com
3. Returns fake successful auth responses with generated player ID
4. Logs all intercepted requests to unity_auth_proxy.log

SKELETON: Structure is correct, auth interception needs per-game tuning.
"""

import os
import sys
import subprocess
import argparse

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

WINHTTP_EXPORTS = [
    "DllCanUnloadNow",
    "DllGetClassObject",
    "Private1",
    "SvchostPushServiceGlobals",
    "WinHttpAddRequestHeaders",
    "WinHttpAddRequestHeadersEx",
    "WinHttpAutoProxySvcMain",
    "WinHttpCheckPlatform",
    "WinHttpCloseHandle",
    "WinHttpConnect",
    "WinHttpConnectionDeletePolicyEntries",
    "WinHttpConnectionDeletePolicyEntriesByAppSid",
    "WinHttpConnectionDeleteProxyInfo",
    "WinHttpConnectionFreeNameList",
    "WinHttpConnectionFreeProxyInfo",
    "WinHttpConnectionFreeProxyList",
    "WinHttpConnectionGetNameList",
    "WinHttpConnectionGetProxyInfo",
    "WinHttpConnectionGetProxyList",
    "WinHttpConnectionOnlyConvert",
    "WinHttpConnectionOnlyReceive",
    "WinHttpConnectionOnlySend",
    "WinHttpConnectionSetPolicyEntries",
    "WinHttpConnectionSetProxyInfo",
    "WinHttpConnectionUpdateIfIndexTable",
    "WinHttpCrackUrl",
    "WinHttpCreateProxyList",
    "WinHttpCreateProxyManager",
    "WinHttpCreateProxyResolver",
    "WinHttpCreateProxyResult",
    "WinHttpCreateUiCompatibleProxyString",
    "WinHttpCreateUrl",
    "WinHttpDetectAutoProxyConfigUrl",
    "WinHttpFreeProxyResult",
    "WinHttpFreeProxyResultEx",
    "WinHttpFreeProxySettings",
    "WinHttpFreeProxySettingsEx",
    "WinHttpFreeQueryConnectionGroupResult",
    "WinHttpGetDefaultProxyConfiguration",
    "WinHttpGetIEProxyConfigForCurrentUser",
    "WinHttpGetProxyForUrl",
    "WinHttpGetProxyForUrlEx",
    "WinHttpGetProxyForUrlEx2",
    "WinHttpGetProxyForUrlHvsi",
    "WinHttpGetProxyResult",
    "WinHttpGetProxyResultEx",
    "WinHttpGetProxySettingsEx",
    "WinHttpGetProxySettingsResultEx",
    "WinHttpGetProxySettingsVersion",
    "WinHttpGetTunnelSocket",
    "WinHttpOpen",
    "WinHttpOpenRequest",
    "WinHttpPacJsWorkerMain",
    "WinHttpProbeConnectivity",
    "WinHttpProtocolCompleteUpgrade",
    "WinHttpProtocolReceive",
    "WinHttpProtocolSend",
    "WinHttpQueryAuthSchemes",
    "WinHttpQueryConnectionGroup",
    "WinHttpQueryDataAvailable",
    "WinHttpQueryHeaders",
    "WinHttpQueryHeadersEx",
    "WinHttpQueryOption",
    "WinHttpReadData",
    "WinHttpReadDataEx",
    "WinHttpReadProxySettings",
    "WinHttpReadProxySettingsHvsi",
    "WinHttpReceiveResponse",
    "WinHttpRefreshProxySettings",
    "WinHttpRegisterProxyChangeNotification",
    "WinHttpResetAutoProxy",
    "WinHttpResolverGetProxyForUrl",
    "WinHttpSaveProxyCredentials",
    "WinHttpSendRequest",
    "WinHttpSetCredentials",
    "WinHttpSetDefaultProxyConfiguration",
    "WinHttpSetOption",
    "WinHttpSetProxySettingsPerUser",
    "WinHttpSetSecureLegacyServersAppCompat",
    "WinHttpSetStatusCallback",
    "WinHttpSetTimeouts",
    "WinHttpTimeFromSystemTime",
    "WinHttpTimeToSystemTime",
    "WinHttpUnregisterProxyChangeNotification",
    "WinHttpWebSocketClose",
    "WinHttpWebSocketCompleteUpgrade",
    "WinHttpWebSocketQueryCloseStatus",
    "WinHttpWebSocketReceive",
    "WinHttpWebSocketSend",
    "WinHttpWebSocketShutdown",
    "WinHttpWriteData",
    "WinHttpWriteProxySettings",
]

HOOKED_EXPORTS = {
    "WinHttpConnect",
    "WinHttpOpenRequest",
    "WinHttpSendRequest",
    "WinHttpReceiveResponse",
    "WinHttpQueryDataAvailable",
    "WinHttpReadData",
    "WinHttpQueryHeaders",
}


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
    return None


def generate_asm(forwarded):
    lines = [
        "; WinHTTP Proxy - forwarding trampolines (generated)",
        "",
        ".DATA",
        "",
    ]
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
    forwarded = [e for e in exports if e not in HOOKED_EXPORTS]

    pfn_decls = ""
    pfn_init = ""
    for i, exp in enumerate(forwarded):
        pfn_decls += f'__declspec(dllexport) FARPROC g_pfn_{i} = NULL; // {exp}\n'
        pfn_init += f'    g_pfn_{i} = GetProcAddress(g_real_winhttp, "{exp}");\n'

    return f"""// Unity Auth Proxy (winhttp.dll) - Generated by build_unity_auth_proxy.py
// SKELETON: intercepts Unity Cloud Auth HTTPS requests
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>

static FILE* g_log = NULL;
static HMODULE g_real_winhttp = NULL;
static HMODULE g_our_dll = NULL;

// Real function pointers for hooked exports
typedef LPVOID (WINAPI *pfnWinHttpConnect)(LPVOID, LPCWSTR, WORD, DWORD);
typedef LPVOID (WINAPI *pfnWinHttpOpenRequest)(LPVOID, LPCWSTR, LPCWSTR, LPCWSTR, LPCWSTR, LPCWSTR*, DWORD);
typedef BOOL (WINAPI *pfnWinHttpSendRequest)(LPVOID, LPCWSTR, DWORD, LPVOID, DWORD, DWORD, DWORD_PTR);
typedef BOOL (WINAPI *pfnWinHttpReceiveResponse)(LPVOID, LPVOID);
typedef BOOL (WINAPI *pfnWinHttpQueryDataAvailable)(LPVOID, LPDWORD);
typedef BOOL (WINAPI *pfnWinHttpReadData)(LPVOID, LPVOID, DWORD, LPDWORD);
typedef BOOL (WINAPI *pfnWinHttpQueryHeaders)(LPVOID, DWORD, LPCWSTR, LPVOID, LPDWORD, LPDWORD);

static pfnWinHttpConnect real_WinHttpConnect;
static pfnWinHttpOpenRequest real_WinHttpOpenRequest;
static pfnWinHttpSendRequest real_WinHttpSendRequest;
static pfnWinHttpReceiveResponse real_WinHttpReceiveResponse;
static pfnWinHttpQueryDataAvailable real_WinHttpQueryDataAvailable;
static pfnWinHttpReadData real_WinHttpReadData;
static pfnWinHttpQueryHeaders real_WinHttpQueryHeaders;

// Function pointer table for forwarded exports
{pfn_decls}

// Track which request handles are intercepted (Unity auth)
#define MAX_TRACKED 64
static LPVOID g_tracked_connects[MAX_TRACKED];
static LPVOID g_tracked_requests[MAX_TRACKED];
static int g_tracked_connect_count = 0;
static int g_tracked_request_count = 0;

static const char g_fake_auth_response[] =
    "{{\\\"idToken\\\":\\\"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJzdWIiOiJvbmxpbmVmaXgtcGxheWVyLTAwMSIsImF1ZCI6InVuaXR5"
    "IiwiZXhwIjo5OTk5OTk5OTk5LCJpYXQiOjE3MDAwMDAwMDB9."
    "fakesig\\\","
    "\\\"userId\\\":\\\"onlinefix-player-001\\\","
    "\\\"sessionToken\\\":\\\"of-session-token-001\\\","
    "\\\"expiresIn\\\":86400}}";

static void dlog(const char* fmt, ...) {{
    if (!g_log) {{
        char p[MAX_PATH];
        GetModuleFileNameA(NULL, p, MAX_PATH);
        char* s = strrchr(p, '\\\\');
        if (s) *(s + 1) = 0;
        strcat(p, "unity_auth_proxy.log");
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

static int is_unity_host(LPCWSTR host) {{
    if (!host) return 0;
    // Check for Unity auth endpoints
    const wchar_t* patterns[] = {{
        L"player-auth.services.api.unity.com",
        L"services.api.unity.com",
        L"cloud.unity.com",
        NULL
    }};
    for (int i = 0; patterns[i]; i++) {{
        if (wcsstr(host, patterns[i])) return 1;
    }}
    return 0;
}}

static int is_tracked_connect(LPVOID h) {{
    for (int i = 0; i < g_tracked_connect_count; i++)
        if (g_tracked_connects[i] == h) return 1;
    return 0;
}}

static int is_tracked_request(LPVOID h) {{
    for (int i = 0; i < g_tracked_request_count; i++)
        if (g_tracked_requests[i] == h) return 1;
    return 0;
}}

static void track_connect(LPVOID h) {{
    if (g_tracked_connect_count < MAX_TRACKED)
        g_tracked_connects[g_tracked_connect_count++] = h;
}}

static void track_request(LPVOID h) {{
    if (g_tracked_request_count < MAX_TRACKED)
        g_tracked_requests[g_tracked_request_count++] = h;
}}

// ============ HOOKED WINHTTP FUNCTIONS ============

__declspec(dllexport) LPVOID WINAPI WinHttpConnect(
    LPVOID hSession, LPCWSTR pswzServerName, WORD nPort, DWORD dwReserved)
{{
    if (is_unity_host(pswzServerName)) {{
        dlog("WinHttpConnect intercepted: Unity auth endpoint");
        // Still connect for real (we intercept at Send/Receive level)
        LPVOID h = real_WinHttpConnect(hSession, pswzServerName, nPort, dwReserved);
        if (h) track_connect(h);
        return h;
    }}
    return real_WinHttpConnect(hSession, pswzServerName, nPort, dwReserved);
}}

__declspec(dllexport) LPVOID WINAPI WinHttpOpenRequest(
    LPVOID hConnect, LPCWSTR pwszVerb, LPCWSTR pwszObjectName,
    LPCWSTR pwszVersion, LPCWSTR pwszReferrer, LPCWSTR* ppwszAcceptTypes, DWORD dwFlags)
{{
    LPVOID h = real_WinHttpOpenRequest(hConnect, pwszVerb, pwszObjectName,
        pwszVersion, pwszReferrer, ppwszAcceptTypes, dwFlags);
    if (h && is_tracked_connect(hConnect)) {{
        dlog("WinHttpOpenRequest for Unity auth");
        track_request(h);
    }}
    return h;
}}

__declspec(dllexport) BOOL WINAPI WinHttpSendRequest(
    LPVOID hRequest, LPCWSTR lpszHeaders, DWORD dwHeadersLength,
    LPVOID lpOptional, DWORD dwOptionalLength,
    DWORD dwTotalLength, DWORD_PTR dwContext)
{{
    if (is_tracked_request(hRequest)) {{
        dlog("WinHttpSendRequest intercepted for Unity auth (faking success)");
        // Don't actually send — we'll fake the response
        return TRUE;
    }}
    return real_WinHttpSendRequest(hRequest, lpszHeaders, dwHeadersLength,
        lpOptional, dwOptionalLength, dwTotalLength, dwContext);
}}

__declspec(dllexport) BOOL WINAPI WinHttpReceiveResponse(LPVOID hRequest, LPVOID lpReserved)
{{
    if (is_tracked_request(hRequest)) {{
        dlog("WinHttpReceiveResponse intercepted for Unity auth (faking 200 OK)");
        return TRUE;
    }}
    return real_WinHttpReceiveResponse(hRequest, lpReserved);
}}

__declspec(dllexport) BOOL WINAPI WinHttpQueryDataAvailable(LPVOID hRequest, LPDWORD lpdwSize)
{{
    if (is_tracked_request(hRequest)) {{
        if (lpdwSize) *lpdwSize = (DWORD)strlen(g_fake_auth_response);
        return TRUE;
    }}
    return real_WinHttpQueryDataAvailable(hRequest, lpdwSize);
}}

__declspec(dllexport) BOOL WINAPI WinHttpReadData(
    LPVOID hRequest, LPVOID lpBuffer, DWORD dwBytesToRead, LPDWORD lpdwBytesRead)
{{
    if (is_tracked_request(hRequest)) {{
        DWORD len = (DWORD)strlen(g_fake_auth_response);
        if (dwBytesToRead < len) len = dwBytesToRead;
        memcpy(lpBuffer, g_fake_auth_response, len);
        if (lpdwBytesRead) *lpdwBytesRead = len;
        dlog("WinHttpReadData: returned %d bytes of fake auth response", len);
        return TRUE;
    }}
    return real_WinHttpReadData(hRequest, lpBuffer, dwBytesToRead, lpdwBytesRead);
}}

#define WINHTTP_QUERY_STATUS_CODE 19
#define WINHTTP_QUERY_FLAG_NUMBER 0x20000000

__declspec(dllexport) BOOL WINAPI WinHttpQueryHeaders(
    LPVOID hRequest, DWORD dwInfoLevel, LPCWSTR pwszName,
    LPVOID lpBuffer, LPDWORD lpdwBufferLength, LPDWORD lpdwIndex)
{{
    if (is_tracked_request(hRequest)) {{
        DWORD level = dwInfoLevel & ~WINHTTP_QUERY_FLAG_NUMBER;
        if (level == WINHTTP_QUERY_STATUS_CODE) {{
            if (dwInfoLevel & WINHTTP_QUERY_FLAG_NUMBER) {{
                if (lpBuffer && *lpdwBufferLength >= sizeof(DWORD)) {{
                    *(DWORD*)lpBuffer = 200;
                    *lpdwBufferLength = sizeof(DWORD);
                    return TRUE;
                }}
            }} else {{
                const wchar_t* code = L"200";
                DWORD need = 3 * sizeof(wchar_t);
                if (lpBuffer && *lpdwBufferLength >= need) {{
                    memcpy(lpBuffer, code, need);
                    *lpdwBufferLength = need;
                    return TRUE;
                }}
            }}
        }}
    }}
    return real_WinHttpQueryHeaders(hRequest, dwInfoLevel, pwszName,
        lpBuffer, lpdwBufferLength, lpdwIndex);
}}

// ============ DllMain ============
BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {{
        g_our_dll = hInst;
        // Load real winhttp.dll from System32
        char sys[MAX_PATH];
        GetSystemDirectoryA(sys, MAX_PATH);
        strcat(sys, "\\\\winhttp.dll");
        g_real_winhttp = LoadLibraryA(sys);
        if (!g_real_winhttp) {{
            dlog("FATAL: Cannot load real winhttp.dll from %s", sys);
            return FALSE;
        }}
        // Resolve hooked function pointers
        real_WinHttpConnect = (pfnWinHttpConnect)GetProcAddress(g_real_winhttp, "WinHttpConnect");
        real_WinHttpOpenRequest = (pfnWinHttpOpenRequest)GetProcAddress(g_real_winhttp, "WinHttpOpenRequest");
        real_WinHttpSendRequest = (pfnWinHttpSendRequest)GetProcAddress(g_real_winhttp, "WinHttpSendRequest");
        real_WinHttpReceiveResponse = (pfnWinHttpReceiveResponse)GetProcAddress(g_real_winhttp, "WinHttpReceiveResponse");
        real_WinHttpQueryDataAvailable = (pfnWinHttpQueryDataAvailable)GetProcAddress(g_real_winhttp, "WinHttpQueryDataAvailable");
        real_WinHttpReadData = (pfnWinHttpReadData)GetProcAddress(g_real_winhttp, "WinHttpReadData");
        real_WinHttpQueryHeaders = (pfnWinHttpQueryHeaders)GetProcAddress(g_real_winhttp, "WinHttpQueryHeaders");
        // Resolve forwarded exports
{pfn_init}
        dlog("Unity Auth Proxy loaded (%d forwarded, %d hooked)", {len(forwarded)}, 7);
    }} else if (reason == DLL_PROCESS_DETACH) {{
        if (g_real_winhttp) FreeLibrary(g_real_winhttp);
        if (g_log) fclose(g_log);
    }}
    return TRUE;
}}
"""


def build():
    vcvars = find_msvc()
    if not vcvars:
        print("[-] MSVC not found")
        return False

    exports = WINHTTP_EXPORTS
    forwarded = [e for e in exports if e not in HOOKED_EXPORTS]

    print(f"[*] Building winhttp.dll proxy ({len(exports)} exports, {len(HOOKED_EXPORTS)} hooked)")

    build_dir = os.path.join(SCRIPT_DIR, "build")
    os.makedirs(build_dir, exist_ok=True)

    c_source = generate_c_source(exports)
    asm_source = generate_asm(forwarded)

    def_lines = ['LIBRARY "winhttp"', "EXPORTS"]
    for exp in exports:
        def_lines.append(f"    {exp}")
    def_content = "\n".join(def_lines)

    c_path = os.path.join(build_dir, "unity_auth_proxy.c")
    asm_path = os.path.join(build_dir, "unity_auth_fwd.asm")
    def_path = os.path.join(build_dir, "unity_auth_proxy.def")
    dll_path = os.path.join(build_dir, "winhttp.dll")

    with open(c_path, "w", encoding="ascii", errors="replace") as f:
        f.write(c_source)
    with open(asm_path, "w", encoding="ascii") as f:
        f.write(asm_source)
    with open(def_path, "w", encoding="ascii") as f:
        f.write(def_content)

    cmd = (
        f'"{vcvars}" >nul 2>&1 && '
        f'ml64 /nologo /c /Fo"{build_dir}\\unity_auth_fwd.obj" "{asm_path}" && '
        f'cl /nologo /O2 /c /Fo"{build_dir}\\unity_auth_proxy.obj" "{c_path}" && '
        f'link /nologo /DLL /DEF:"{def_path}" '
        f'"{build_dir}\\unity_auth_proxy.obj" "{build_dir}\\unity_auth_fwd.obj" '
        f'kernel32.lib user32.lib '
        f'/OUT:"{dll_path}"'
    )
    print("[*] Compiling winhttp.dll (x64)...")

    result = subprocess.run(cmd, shell=True, capture_output=True, cwd=build_dir)

    if not os.path.exists(dll_path) or os.path.getsize(dll_path) == 0:
        print("[-] Build failed")
        try:
            out = result.stdout.decode("utf-8", errors="replace")
            err = result.stderr.decode("utf-8", errors="replace")
            print(out[:3000])
            print(err[:3000])
        except:
            pass
        return False

    size = os.path.getsize(dll_path)
    print(f"[+] Built winhttp.dll ({size:,} bytes)")
    return True


def main():
    parser = argparse.ArgumentParser(description="Build Unity Auth Proxy (winhttp.dll)")
    parser.add_argument("--deploy", help="Game directory to deploy to")
    args = parser.parse_args()

    if build():
        if args.deploy:
            build_dir = os.path.join(SCRIPT_DIR, "build")
            src = os.path.join(build_dir, "winhttp.dll")
            dst = os.path.join(args.deploy, "winhttp.dll")
            import shutil
            shutil.copy2(src, dst)
            print(f"[+] Deployed to {dst}")


if __name__ == "__main__":
    main()
