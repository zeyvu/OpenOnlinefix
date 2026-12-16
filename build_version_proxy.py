"""
build_version_proxy.py - Genera version.dll proxy (DLL loader from dlllist.txt)

Alternative injection point for .NET games that don't import winmm.dll.
version.dll is loaded by virtually every Windows process.

Supports --x86 for 32-bit games.
"""
import subprocess, pathlib, pefile, textwrap, sys

BUILD_DIR = pathlib.Path(__file__).parent / "build"
BUILD_DIR.mkdir(exist_ok=True)


def get_version_exports(arch="x64"):
    dll_path = r"C:\Windows\System32\version.dll" if arch == "x64" else r"C:\Windows\SysWOW64\version.dll"
    pe = pefile.PE(dll_path)
    exports = []
    for exp in pe.DIRECTORY_ENTRY_EXPORT.symbols:
        if exp.name:
            exports.append(exp.name.decode())
    pe.close()
    return sorted(exports)


def generate_c_source(arch="x64"):
    exports = get_version_exports(arch)

    fwd_decls = "\n".join(
        f"static FARPROC p_{name} = NULL;" for name in exports
    )

    fwd_funcs = "\n".join(textwrap.dedent(f"""\
    __declspec(naked) void fwd_{name}(void) {{
        __asm {{ jmp [p_{name}] }}
    }}""") if arch == "x86" else textwrap.dedent(f"""\
    void fwd_{name}(void) {{
        if (p_{name}) ((void(*)(void))p_{name})();
    }}""")
    for name in exports)

    load_originals = "\n".join(
        f'    p_{name} = GetProcAddress(g_real_version, "{name}");'
        for name in exports
    )

    src = textwrap.dedent(f"""\
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>

static HMODULE g_real_version = NULL;
static FILE* g_log = NULL;
static HMODULE g_loaded_dlls[32];
static int g_loaded_count = 0;

static void dlog(const char* fmt, ...) {{
    if (!g_log) return;
    va_list args;
    va_start(args, fmt);
    fprintf(g_log, "[VERSION] ");
    vfprintf(g_log, fmt, args);
    fprintf(g_log, "\\n");
    fflush(g_log);
    va_end(args);
}}

{fwd_decls}

{fwd_funcs}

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

__declspec(dllexport) void OnlineFix(void) {{ }}

BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {{
    if (reason == DLL_PROCESS_ATTACH) {{
        DisableThreadLibraryCalls(hInst);

        char dir[MAX_PATH];
        GetModuleFileNameA(hInst, dir, MAX_PATH);
        char* slash = strrchr(dir, '\\\\');
        if (slash) *slash = 0;

        char logpath[MAX_PATH];
        snprintf(logpath, MAX_PATH, "%s\\\\version_proxy.log", dir);
        g_log = fopen(logpath, "w");
        dlog("version.dll proxy loaded from %s", dir);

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

        // Load real version.dll
        char real_path[MAX_PATH];
        snprintf(real_path, MAX_PATH, "%s\\\\version_o.dll", dir);
        g_real_version = LoadLibraryA(real_path);
        if (!g_real_version) {{
            GetSystemDirectoryA(real_path, MAX_PATH);
            strcat(real_path, "\\\\version.dll");
            g_real_version = LoadLibraryA(real_path);
        }}
        if (g_real_version) {{
            dlog("Real version.dll loaded from %s", real_path);
{load_originals}
        }} else {{
            dlog("WARNING: Could not load real version.dll!");
        }}

        load_dll_list(dir);
    }}
    return TRUE;
}}
""")
    return src


def build(arch="x64"):
    src = generate_c_source(arch)
    suffix = "_x64" if arch == "x64" else "_x86"
    src_path = BUILD_DIR / f"version_proxy{suffix}.c"
    src_path.write_text(src, encoding='utf-8')
    print(f"[+] Generated {src_path} ({len(src)} bytes)")

    vcvars_name = "vcvars64.bat" if arch == "x64" else "vcvars32.bat"
    vcvars = rf"C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\{vcvars_name}"
    obj_path = BUILD_DIR / f"version_proxy{suffix}.obj"
    dll_name = f"version{suffix}.dll"
    dll_path = BUILD_DIR / dll_name

    cmd = f'"{vcvars}" >nul 2>&1 && cl /nologo /O2 /LD /GS- /Fe:"{dll_path}" /Fo:"{obj_path}" "{src_path}" /link /DLL /NODEFAULTLIB:MSVCRT kernel32.lib user32.lib'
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
