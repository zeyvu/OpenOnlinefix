"""
build_gdk_proxy.py - Build xsapi.dll proxy for GDK (Xbox) games

Creates a proxy DLL that forwards all 47 XVD exports to the renamed
original xsapi_o.dll, with logging for analysis.

Usage:
  python -I build_gdk_proxy.py
"""
import os
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
BUILD_DIR = SCRIPT_DIR / "build"
REF_DIR = SCRIPT_DIR / "other-ofme-games" / "peak"

XSAPI_EXPORTS = [
    "XsCloseXVDContext",
    "XsCreateConvertVhd2XVD",
    "XsCreateConvertXVD2Vhd",
    "XsCreateXVD",
    "XsMarkReadOnlyXVD",
    "XsOpenXVDContext",
    "XsReadDataXVD",
    "XsReadEmbeddedXVD",
    "XsReadHeaderXVD",
    "XsReadIdentifierXVD",
    "XsReadMutableXvcInfoXVD",
    "XsReadUserDataXVD",
    "XsReadXvcInfoXVD",
    "XsSetTraceFlags",
    "XsStripKeyMaterialXVD",
    "XsUpdateMutableXvcInfoXVD",
    "XsUpdateXvcInfoXVD",
    "XsWriteDataXVD",
    "XsWriteXVDContext",
    "XvdChkdskRequest",
    "XvdCloseAdapter",
    "XvdCreateXvdPointer",
    "XvdDeleteMountName",
    "XvdDisableCrashDump",
    "XvdFindCloseXvd",
    "XvdFindFirstXvd",
    "XvdFindNextXvd",
    "XvdFirmwareRequest",
    "XvdFreeBuffer",
    "XvdMount",
    "XvdMountContentType",
    "XvdOpenAdapter",
    "XvdQueryHmbInfo",
    "XvdQueryPerformanceCounters",
    "XvdQueryPerformanceCountersBackend",
    "XvdQueryPerformanceCountersEx",
    "XvdReadBatInfo",
    "XvdSetDispatcherConfig",
    "XvdTraceRequest",
    "XvdUnmount",
    "XvdUnmountDiskNumber",
    "XvdUnmountFile",
    "XvdVmMount",
    "XvdVmMountContentType",
    "XvdVmUnmountFile",
    "XvdXIoBalQuerySetState",
    "XvdXIoBalQuerySetThrottle",
]


def find_msvc():
    vswhere = r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"
    if not os.path.exists(vswhere):
        return None, None
    result = subprocess.run(
        [vswhere, "-latest", "-property", "installationPath"],
        capture_output=True, text=True
    )
    vs_path = result.stdout.strip()
    if not vs_path:
        return None, None
    vcvars = os.path.join(vs_path, r"VC\Auxiliary\Build\vcvars64.bat")
    return vs_path, vcvars


def build():
    vs_path, vcvars = find_msvc()
    if not vcvars or not os.path.exists(vcvars):
        print("[-] Visual Studio not found")
        return False

    BUILD_DIR.mkdir(exist_ok=True)

    # Generate MASM trampoline
    asm_lines = [
        "; xsapi.dll proxy - JMP trampolines to xsapi_o.dll",
        ".data",
        "EXTERN g_real_xsapi : QWORD",
    ]
    for exp in XSAPI_EXPORTS:
        asm_lines.append(f"EXTERN p_{exp} : QWORD")

    asm_lines.append("")
    asm_lines.append(".code")
    for exp in XSAPI_EXPORTS:
        asm_lines.append(f"proxy_{exp} PROC")
        asm_lines.append(f"    jmp QWORD PTR [p_{exp}]")
        asm_lines.append(f"proxy_{exp} ENDP")
        asm_lines.append("")

    asm_lines.append("END")

    asm_path = BUILD_DIR / "xsapi_proxy.asm"
    asm_path.write_text("\n".join(asm_lines), encoding="ascii")

    # Generate C source
    c_lines = [
        '#include <windows.h>',
        '#include <stdio.h>',
        '',
        'HMODULE g_real_xsapi = NULL;',
        'static FILE* g_logfile = NULL;',
        '',
    ]

    for exp in XSAPI_EXPORTS:
        c_lines.append(f'UINT_PTR p_{exp} = 0;')

    c_lines.extend([
        '',
        'static void dlog(const char* fmt, ...) {',
        '    if (!g_logfile) return;',
        '    va_list ap;',
        '    va_start(ap, fmt);',
        '    fprintf(g_logfile, "[XSAPI_PROXY] ");',
        '    vfprintf(g_logfile, fmt, ap);',
        '    fprintf(g_logfile, "\\n");',
        '    fflush(g_logfile);',
        '    va_end(ap);',
        '}',
        '',
        'static void load_real_xsapi(void) {',
        '    char path[MAX_PATH];',
        '    GetModuleFileNameA(NULL, path, MAX_PATH);',
        "    char* slash = strrchr(path, '\\\\');",
        '    if (slash) *(slash + 1) = 0;',
        '    strcat(path, "xsapi_o.dll");',
        '    g_real_xsapi = LoadLibraryA(path);',
        '    if (!g_real_xsapi) {',
        '        dlog("FAILED to load xsapi_o.dll (error %lu)", GetLastError());',
        '        return;',
        '    }',
        '    dlog("Loaded real xsapi_o.dll at %p", g_real_xsapi);',
    ])

    for exp in XSAPI_EXPORTS:
        c_lines.append(f'    p_{exp} = (UINT_PTR)GetProcAddress(g_real_xsapi, "{exp}");')

    c_lines.extend([
        '',
        f'    dlog("Resolved {len(XSAPI_EXPORTS)} exports");',
        '}',
        '',
        'BOOL APIENTRY DllMain(HMODULE hModule, DWORD reason, LPVOID reserved) {',
        '    if (reason == DLL_PROCESS_ATTACH) {',
        '        DisableThreadLibraryCalls(hModule);',
        '        g_logfile = fopen("xsapi_proxy.log", "a");',
        '        dlog("xsapi.dll proxy loaded");',
        '        load_real_xsapi();',
        '    } else if (reason == DLL_PROCESS_DETACH) {',
        '        if (g_real_xsapi) FreeLibrary(g_real_xsapi);',
        '        if (g_logfile) fclose(g_logfile);',
        '    }',
        '    return TRUE;',
        '}',
    ])

    c_path = BUILD_DIR / "xsapi_proxy.c"
    c_path.write_text("\n".join(c_lines), encoding="ascii")

    # Generate DEF file
    def_lines = ["LIBRARY xsapi", "EXPORTS"]
    for exp in XSAPI_EXPORTS:
        def_lines.append(f"    {exp}=proxy_{exp}")

    def_path = BUILD_DIR / "xsapi_proxy.def"
    def_path.write_text("\n".join(def_lines), encoding="ascii")

    # Build
    print(f"[*] Building xsapi.dll proxy ({len(XSAPI_EXPORTS)} exports)...")

    cmd = (
        f'call "{vcvars}" >nul 2>&1 && '
        f'ml64 /c /nologo /Fo"{BUILD_DIR}\\xsapi_proxy.obj" "{asm_path}" && '
        f'cl /nologo /O2 /LD /Fe:"{BUILD_DIR}\\xsapi.dll" '
        f'"{c_path}" "{BUILD_DIR}\\xsapi_proxy.obj" '
        f'kernel32.lib user32.lib '
        f'/link /DEF:"{def_path}" '
        f'/OUT:"{BUILD_DIR}\\xsapi.dll"'
    )

    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    dll_path = BUILD_DIR / "xsapi.dll"
    if dll_path.exists():
        print(f"[+] Built xsapi.dll ({dll_path.stat().st_size:,} bytes)")
        return True

    print("[-] Build failed")
    if result.stdout:
        print(result.stdout[-1000:])
    if result.stderr:
        print(result.stderr[-1000:])
    return False


if __name__ == "__main__":
    if not build():
        sys.exit(1)
