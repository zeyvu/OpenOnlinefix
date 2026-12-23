"""
build_overlay.py - Genera SteamOverlay64.dll

Replica exacta del SteamOverlay64.dll de OnlineFix:
  1. Lee HKCU\Software\Valve\Steam\ActiveProcess\SteamClientDll del registro
  2. Cambia el nombre de archivo por GameOverlayRenderer64.dll
  3. Carga esa DLL oficial con LOAD_WITH_ALTERED_SEARCH_PATH

Referencia: D:\ooo\decompiled\steamoverlay\SteamOverlay64_reconstructed.c
"""
import subprocess, pathlib, textwrap

BUILD_DIR = pathlib.Path(__file__).parent / "build"
BUILD_DIR.mkdir(exist_ok=True)

def generate_c_source(arch="x64"):
    renderer_dll = "GameOverlayRenderer64.dll" if arch == "x64" else "GameOverlayRenderer.dll"
    reg_value = "SteamClientDll64" if arch == "x64" else "SteamClientDll"
    dll_label = "SteamOverlay64.dll" if arch == "x64" else "SteamOverlay.dll"
    return textwrap.dedent(f"""\
// {dll_label} - Steam Overlay Loader
// Loads {renderer_dll} from Steam's directory
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>

#pragma comment(lib, "advapi32.lib")

static FILE* g_log = NULL;

static void dlog(const char* fmt, ...) {{
    if (!g_log) return;
    va_list args;
    va_start(args, fmt);
    fprintf(g_log, "[OVERLAY] ");
    vfprintf(g_log, fmt, args);
    fprintf(g_log, "\\n");
    fflush(g_log);
    va_end(args);
}}

// Marker export (like original OnlineFix)
__declspec(dllexport) void OnlineFix(void) {{ }}

BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {{
    if (reason != DLL_PROCESS_ATTACH) return TRUE;
    DisableThreadLibraryCalls(hInst);

    // Open log
    char dir[MAX_PATH];
    GetModuleFileNameA(hInst, dir, MAX_PATH);
    char* slash = strrchr(dir, '\\\\');
    if (slash) *slash = 0;
    char logpath[MAX_PATH];
    snprintf(logpath, MAX_PATH, "%s\\\\steamoverlay.log", dir);
    g_log = fopen(logpath, "w");
    dlog("{dll_label} loaded");

    // 1. Read steamclient path from registry
    HKEY key = NULL;
    LONG r = RegOpenKeyExA(HKEY_CURRENT_USER,
                           "Software\\\\Valve\\\\Steam\\\\ActiveProcess",
                           0, KEY_QUERY_VALUE, &key);
    if (r != ERROR_SUCCESS) {{
        dlog("RegOpenKeyExA failed: %ld (Steam may not be running)", r);
        return TRUE;  // Don't crash - just skip overlay
    }}

    char steamclient_path[1024] = {{0}};
    DWORD size = sizeof(steamclient_path);
    r = RegQueryValueExA(key, "{reg_value}", NULL, NULL,
                         (LPBYTE)steamclient_path, &size);
    RegCloseKey(key);

    if (r != ERROR_SUCCESS) {{
        dlog("RegQueryValueExA {reg_value} failed: %ld", r);
        return TRUE;
    }}

    dlog("SteamClientDll: %s", steamclient_path);

    // 2. Replace filename with {renderer_dll}
    char* last_slash = strrchr(steamclient_path, '\\\\');
    if (!last_slash) {{
        dlog("Invalid steam path (no backslash)");
        return TRUE;
    }}

    strcpy(last_slash + 1, "{renderer_dll}");
    dlog("Loading overlay: %s", steamclient_path);

    // 3. Load the overlay DLL
    // Need to set DLL directory so dependencies resolve from Steam's folder
    char steam_dir[1024];
    strncpy(steam_dir, steamclient_path, sizeof(steam_dir));
    char* dir_slash = strrchr(steam_dir, '\\\\');
    if (dir_slash) *dir_slash = 0;

    SetDllDirectoryA(steam_dir);
    HMODULE hOverlay = LoadLibraryA(steamclient_path);
    SetDllDirectoryA(NULL);

    if (hOverlay) {{
        dlog("Overlay loaded at %p", hOverlay);
    }} else {{
        dlog("Failed to load overlay: error %d", GetLastError());
        // Also try with LOAD_WITH_ALTERED_SEARCH_PATH
        hOverlay = LoadLibraryExA(steamclient_path, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
        if (hOverlay) {{
            dlog("Overlay loaded (alt search path) at %p", hOverlay);
        }} else {{
            dlog("Still failed: error %d", GetLastError());
        }}
    }}

    dlog("{dll_label} init complete");
    return TRUE;
}}
""")

def build(arch="x64"):
    src = generate_c_source(arch)
    suffix = "64" if arch == "x64" else ""
    src_path = BUILD_DIR / f"steamoverlay{suffix}.c"
    src_path.write_text(src, encoding='utf-8')
    print(f"[+] Generated {src_path} ({len(src)} bytes)")

    vcvars_name = "vcvars64.bat" if arch == "x64" else "vcvars32.bat"
    vcvars = rf"C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\{vcvars_name}"
    obj_path = BUILD_DIR / f"steamoverlay{suffix}.obj"
    dll_name = f"SteamOverlay{suffix}.dll"
    dll_path = BUILD_DIR / dll_name

    cmd = f'"{vcvars}" >nul 2>&1 && cl /nologo /O2 /LD /GS- /Fe:"{dll_path}" /Fo:"{obj_path}" "{src_path}" /link /DLL /NODEFAULTLIB:MSVCRT kernel32.lib user32.lib advapi32.lib'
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
    import sys
    arch = "x86" if "--x86" in sys.argv else "x64"
    build(arch)
