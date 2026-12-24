"""
build_version_proxy.py - Genera version.dll proxy (DLL loader from dlllist.txt)

Alternative injection point for games that don't import winmm.dll.
version.dll is loaded by virtually every Windows process.

x64: uses MASM jmp trampolines + DEF file for correct argument forwarding.
x86: uses __declspec(naked) jmp stubs.

Supports --x86 for 32-bit games.
"""
import subprocess, pathlib, pefile, textwrap, sys, os

BUILD_DIR = pathlib.Path(__file__).parent / "build"
BUILD_DIR.mkdir(exist_ok=True)


def find_vcvars(arch="x64"):
    vcvars_name = "vcvars64.bat" if arch == "x64" else "vcvars32.bat"
    vswhere = r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"
    if os.path.exists(vswhere):
        result = subprocess.run(
            [vswhere, "-latest", "-property", "installationPath"],
            capture_output=True, text=True
        )
        vs_path = result.stdout.strip()
        if vs_path:
            vcvars = os.path.join(vs_path, "VC", "Auxiliary", "Build", vcvars_name)
            if os.path.exists(vcvars):
                return vcvars
    for year in ["2022", "2019", "2017"]:
        for edition in ["Community", "Professional", "Enterprise", "BuildTools"]:
            for pf in [r"C:\Program Files", r"C:\Program Files (x86)"]:
                vcvars = rf"{pf}\Microsoft Visual Studio\{year}\{edition}\VC\Auxiliary\Build\{vcvars_name}"
                if os.path.exists(vcvars):
                    return vcvars
    return None


def get_version_exports(arch="x64"):
    dll_path = r"C:\Windows\System32\version.dll" if arch == "x64" else r"C:\Windows\SysWOW64\version.dll"
    pe = pefile.PE(dll_path)
    exports = []
    for exp in pe.DIRECTORY_ENTRY_EXPORT.symbols:
        if exp.name:
            exports.append(exp.name.decode())
    pe.close()
    return sorted(exports)


def generate_asm_x64(exports):
    """Generate MASM x64 jmp trampolines for forwarded exports."""
    lines = [
        "; version.dll proxy - forwarding trampolines (generated)",
        ".DATA",
        "",
    ]
    for i, name in enumerate(exports):
        lines.append(f"EXTERN g_pfn_{i}:QWORD")
    lines.append("")
    lines.append(".CODE")
    lines.append("")
    for i, name in enumerate(exports):
        lines.append(f"fwd_{name} PROC")
        lines.append(f"    jmp QWORD PTR [g_pfn_{i}]")
        lines.append(f"fwd_{name} ENDP")
        lines.append("")
    lines.append("END")
    return "\n".join(lines)


def generate_def(exports):
    """Generate DEF file mapping real export names to fwd_ stubs."""
    lines = ["LIBRARY version", "EXPORTS"]
    for name in exports:
        lines.append(f"    {name}=fwd_{name}")
    return "\n".join(lines)


def generate_c_source(exports, arch="x64"):
    if arch == "x64":
        pfn_decls = "\n".join(
            f'__declspec(dllexport) FARPROC g_pfn_{i} = NULL; // {name}'
            for i, name in enumerate(exports)
        )
        load_originals = "\n".join(
            f'    g_pfn_{i} = GetProcAddress(g_real_version, "{name}");'
            for i, name in enumerate(exports)
        )
    else:
        pfn_decls = "\n".join(
            f"static FARPROC p_{name} = NULL;" for name in exports
        )
        fwd_funcs_x86 = "\n".join(textwrap.dedent(f"""\
        __declspec(naked) void __stdcall fwd_{name}(void) {{
            __asm {{ jmp [p_{name}] }}
        }}""") for name in exports)
        load_originals = "\n".join(
            f'    p_{name} = GetProcAddress(g_real_version, "{name}");'
            for name in exports
        )

    fwd_section = pfn_decls if arch == "x64" else f"{pfn_decls}\n\n{fwd_funcs_x86}"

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

{fwd_section}

static void load_dll_list(const char* dir) {{
    char list_path[MAX_PATH];
    snprintf(list_path, MAX_PATH, "%s\\\\dlllist.txt", dir);
    FILE* f = fopen(list_path, "r");
    if (!f) {{
        dlog("No dlllist.txt found");
        return;
    }}
    dlog("Reading dlllist.txt from %s", list_path);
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
        dlog("Set SteamAppId=%s", appid);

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
            dlog("Loaded real version.dll from %s", real_path);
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
    exports = get_version_exports(arch)
    suffix = "_x64" if arch == "x64" else "_x86"

    # Generate C source
    src = generate_c_source(exports, arch)
    src_path = BUILD_DIR / f"version_proxy{suffix}.c"
    src_path.write_text(src, encoding='utf-8')
    print(f"[+] Generated {src_path}")

    vcvars = find_vcvars(arch)
    if not vcvars:
        print("[-] Could not find Visual Studio")
        return False

    obj_path = BUILD_DIR / f"version_proxy{suffix}.obj"
    dll_name = f"version{suffix}.dll"
    dll_path = BUILD_DIR / dll_name

    if arch == "x64":
        # Generate MASM assembly for jmp trampolines
        asm_src = generate_asm_x64(exports)
        asm_path = BUILD_DIR / f"version_fwd{suffix}.asm"
        asm_path.write_text(asm_src, encoding='utf-8')
        print(f"[+] Generated {asm_path}")

        # Generate DEF file
        def_src = generate_def(exports)
        def_path = BUILD_DIR / f"version{suffix}.def"
        def_path.write_text(def_src, encoding='utf-8')
        print(f"[+] Generated {def_path}")

        asm_obj = BUILD_DIR / f"version_fwd{suffix}.obj"
        cmd = (
            f'"{vcvars}" >nul 2>&1 && '
            f'ml64 /nologo /c /Fo"{asm_obj}" "{asm_path}" && '
            f'cl /nologo /O2 /LD /GS- /Fe:"{dll_path}" /Fo:"{obj_path}" "{src_path}" '
            f'"{asm_obj}" /link /DLL /DEF:"{def_path}" /NODEFAULTLIB:MSVCRT kernel32.lib user32.lib'
        )
    else:
        # x86: naked jmp stubs in C, DEF file for exports
        def_src = generate_def(exports)
        def_path = BUILD_DIR / f"version{suffix}.def"
        def_path.write_text(def_src, encoding='utf-8')
        print(f"[+] Generated {def_path}")

        cmd = (
            f'"{vcvars}" >nul 2>&1 && '
            f'cl /nologo /O2 /LD /GS- /Fe:"{dll_path}" /Fo:"{obj_path}" "{src_path}" '
            f'/link /DLL /DEF:"{def_path}" /NODEFAULTLIB:MSVCRT kernel32.lib user32.lib'
        )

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
