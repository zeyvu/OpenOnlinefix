"""
build_stubdrm.py - Genera StubDRM64.dll / StubDRM.dll (Steamstub DRM bypass)

Supports --x86 for 32-bit games.
Requires a Steamless-unpacked EXE to extract the decrypted .text section.
"""
import subprocess, pathlib, textwrap, struct, sys

BUILD_DIR = pathlib.Path(__file__).parent / "build"
BUILD_DIR.mkdir(exist_ok=True)

def extract_text_section(unpacked_exe=None):
    """Extract .text section bytes from a Steamless-unpacked EXE"""
    if unpacked_exe is None:
        unpacked_exe = pathlib.Path(__file__).parent / "steamless_work" / "How to Fish.exe.unpacked.exe"
    else:
        unpacked_exe = pathlib.Path(unpacked_exe)
    if not unpacked_exe.exists():
        raise FileNotFoundError(f"Unpacked EXE not found: {unpacked_exe}")
    print(f"[+] Reading unpacked EXE: {unpacked_exe}")
    data = unpacked_exe.read_bytes()
    pe_off = struct.unpack_from('<I', data, 0x3C)[0]
    num_sections = struct.unpack_from('<H', data, pe_off + 6)[0]
    opt_header_size = struct.unpack_from('<H', data, pe_off + 20)[0]
    section_start = pe_off + 24 + opt_header_size

    for i in range(num_sections):
        off = section_start + i * 40
        name = data[off:off+8].rstrip(b'\x00').decode('ascii', errors='replace')
        vsize = struct.unpack_from('<I', data, off + 8)[0]
        va = struct.unpack_from('<I', data, off + 12)[0]
        raw_size = struct.unpack_from('<I', data, off + 16)[0]
        raw_off = struct.unpack_from('<I', data, off + 20)[0]

        if name == '.text':
            text_bytes = data[raw_off:raw_off + raw_size]
            return va, vsize, raw_size, text_bytes

    raise RuntimeError(".text section not found in unpacked EXE")


def generate_c_source(text_va=0x1000, text_vsize=0, text_raw_size=0, oep_rva=0x1264, preferred_base=0x140000000):
    return textwrap.dedent(f"""\
// StubDRM64.dll - Steamstub DRM handler
// Approach: Let Steamstub DRM run naturally (it passes via AppID 480 / Spacewar).
// If text_section.bin exists, also proactively decrypt .text and redirect EP.
// Blocks steam:// URLs and Steam.exe launches to prevent interference.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>

static FILE* g_log = NULL;
static BYTE* g_exe_base = NULL;
static char g_dir[MAX_PATH] = {{0}};

#define OEP_RVA 0x{oep_rva:X}
#define TEXT_RVA 0x{text_va:X}
#define PREFERRED_BASE 0x{preferred_base:X}ULL

static void dlog(const char* fmt, ...) {{
    if (!g_log) return;
    va_list args;
    va_start(args, fmt);
    fprintf(g_log, "[STUBDRM] ");
    vfprintf(g_log, fmt, args);
    fprintf(g_log, "\\n");
    fflush(g_log);
    va_end(args);
}}

static int pmem(BYTE* addr, const BYTE* data, DWORD len) {{
    DWORD old;
    if (!VirtualProtect(addr, len, PAGE_EXECUTE_READWRITE, &old)) return 0;
    memcpy(addr, data, len);
    VirtualProtect(addr, len, old, &old);
    FlushInstructionCache(GetCurrentProcess(), addr, len);
    return 1;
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
#define STUBDRM_DLL "StubDRM.dll"
#endif
#ifndef STUBDRM_DLL
#define STUBDRM_DLL "StubDRM64.dll"
#endif

// ShellExecute hooks to block steam:// protocol
static BYTE g_shexA_orig[HOOK_SIZE]; static BYTE* g_shexA_func = NULL;
static BYTE g_shexW_orig[HOOK_SIZE]; static BYTE* g_shexW_func = NULL;

// CreateProcess hooks to block steam.exe launch
static BYTE g_cpA_orig[HOOK_SIZE]; static BYTE* g_cpA_func = NULL;
static BYTE g_cpW_orig[HOOK_SIZE]; static BYTE* g_cpW_func = NULL;

static HINSTANCE WINAPI hk_ShellExecuteA(HWND hw, LPCSTR op, LPCSTR file, LPCSTR params, LPCSTR dir, int show) {{
    if (file && (strstr(file, "steam://") || strstr(file, "Steam://"))) {{
        dlog("ShellExecuteA BLOCKED: %s", file);
        return (HINSTANCE)33;
    }}
    if (g_shexA_func) pmem(g_shexA_func, g_shexA_orig, HOOK_SIZE);
    HINSTANCE r = ShellExecuteA(hw, op, file, params, dir, show);
    if (g_shexA_func) ihook(g_shexA_func, hk_ShellExecuteA, g_shexA_orig, &g_shexA_func);
    return r;
}}

static HINSTANCE WINAPI hk_ShellExecuteW(HWND hw, LPCWSTR op, LPCWSTR file, LPCWSTR params, LPCWSTR dir, int show) {{
    if (file && (wcsstr(file, L"steam://") || wcsstr(file, L"Steam://"))) {{
        dlog("ShellExecuteW BLOCKED: steam:// URL");
        return (HINSTANCE)33;
    }}
    if (g_shexW_func) pmem(g_shexW_func, g_shexW_orig, HOOK_SIZE);
    HINSTANCE r = ShellExecuteW(hw, op, file, params, dir, show);
    if (g_shexW_func) ihook(g_shexW_func, hk_ShellExecuteW, g_shexW_orig, &g_shexW_func);
    return r;
}}

static int should_block_process_a(LPCSTR app, LPSTR cmd) {{
    if (app && (strstr(app, "steam.exe") || strstr(app, "Steam.exe"))) return 1;
    if (cmd && (strstr(cmd, "steam.exe") || strstr(cmd, "Steam.exe"))) return 1;
    if (app && strstr(app, "crashpad_handler")) return 2;
    if (cmd && strstr(cmd, "crashpad_handler")) return 2;
    return 0;
}}
static int should_block_process_w(LPCWSTR app, LPWSTR cmd) {{
    if (app && (wcsstr(app, L"steam.exe") || wcsstr(app, L"Steam.exe"))) return 1;
    if (cmd && (wcsstr(cmd, L"steam.exe") || wcsstr(cmd, L"Steam.exe"))) return 1;
    if (app && wcsstr(app, L"crashpad_handler")) return 2;
    if (cmd && wcsstr(cmd, L"crashpad_handler")) return 2;
    return 0;
}}

static BOOL WINAPI hk_CreateProcessA(LPCSTR app, LPSTR cmd, LPSECURITY_ATTRIBUTES pa, LPSECURITY_ATTRIBUTES ta, BOOL inh, DWORD flags, LPVOID env, LPCSTR dir, LPSTARTUPINFOA si, LPPROCESS_INFORMATION pi) {{
    int block = should_block_process_a(app, cmd);
    if (block) {{
        dlog("CreateProcessA BLOCKED (%s): %s", block == 2 ? "crashpad" : "steam", app ? app : cmd);
        if (pi) memset(pi, 0, sizeof(*pi));
        SetLastError(ERROR_ACCESS_DENIED);
        return FALSE;
    }}
    if (g_cpA_func) pmem(g_cpA_func, g_cpA_orig, HOOK_SIZE);
    BOOL r = CreateProcessA(app, cmd, pa, ta, inh, flags, env, dir, si, pi);
    if (g_cpA_func) ihook(g_cpA_func, hk_CreateProcessA, g_cpA_orig, &g_cpA_func);
    return r;
}}

static BOOL WINAPI hk_CreateProcessW(LPCWSTR app, LPWSTR cmd, LPSECURITY_ATTRIBUTES pa, LPSECURITY_ATTRIBUTES ta, BOOL inh, DWORD flags, LPVOID env, LPCWSTR dir, LPSTARTUPINFOW si, LPPROCESS_INFORMATION pi) {{
    int block_w = should_block_process_w(app, cmd);
    if (block_w) {{
        dlog("CreateProcessW BLOCKED (%s)", block_w == 2 ? "crashpad" : "steam");
        if (pi) memset(pi, 0, sizeof(*pi));
        SetLastError(ERROR_ACCESS_DENIED);
        return FALSE;
    }}
    if (g_cpW_func) pmem(g_cpW_func, g_cpW_orig, HOOK_SIZE);
    BOOL r = CreateProcessW(app, cmd, pa, ta, inh, flags, env, dir, si, pi);
    if (g_cpW_func) ihook(g_cpW_func, hk_CreateProcessW, g_cpW_orig, &g_cpW_func);
    return r;
}}

static int try_proactive_decrypt(void) {{
    // If text_section.bin exists, decrypt .text and redirect EP
    char path[MAX_PATH];
    snprintf(path, MAX_PATH, "%s\\\\text_section.bin", g_dir);

    HANDLE hf = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (hf == INVALID_HANDLE_VALUE) {{
        dlog("No text_section.bin - letting Steamstub DRM handle decryption via Steam (AppID 480)");
        return 0;
    }}

    DWORD file_size = GetFileSize(hf, NULL);
    BYTE* buf = (BYTE*)VirtualAlloc(NULL, file_size, MEM_COMMIT, PAGE_READWRITE);
    if (!buf) {{ CloseHandle(hf); return 0; }}

    DWORD rd;
    ReadFile(hf, buf, file_size, &rd, NULL);
    CloseHandle(hf);
    if (rd != file_size) {{ VirtualFree(buf, 0, MEM_RELEASE); return 0; }}

    // Write decrypted .text
    BYTE* text_addr = g_exe_base + TEXT_RVA;
    DWORD old;
    if (!VirtualProtect(text_addr, file_size, PAGE_EXECUTE_READWRITE, &old)) {{
        VirtualFree(buf, 0, MEM_RELEASE);
        return 0;
    }}
    memcpy(text_addr, buf, file_size);
    VirtualFree(buf, 0, MEM_RELEASE);
    dlog("Wrote .text (%d bytes) from text_section.bin", file_size);

    // Apply ASLR relocations to .text section
    // text_section.bin has addresses for preferred ImageBase; fix them for actual base
    IMAGE_DOS_HEADER* dos2 = (IMAGE_DOS_HEADER*)g_exe_base;
    IMAGE_NT_HEADERS* nt2 = (IMAGE_NT_HEADERS*)(g_exe_base + dos2->e_lfanew);
    ULONGLONG actual_base = (ULONGLONG)g_exe_base;
    LONGLONG delta = (LONGLONG)(actual_base - PREFERRED_BASE);
    if (delta != 0) {{
        DWORD reloc_rva = nt2->OptionalHeader.DataDirectory[5].VirtualAddress;
        DWORD reloc_size = nt2->OptionalHeader.DataDirectory[5].Size;
        if (reloc_rva && reloc_size) {{
            BYTE* reloc = g_exe_base + reloc_rva;
            BYTE* reloc_end = reloc + reloc_size;
            int fix_count = 0;
            while (reloc < reloc_end) {{
                DWORD page_rva = *(DWORD*)reloc;
                DWORD block_size = *(DWORD*)(reloc + 4);
                if (block_size == 0) break;
                WORD* entries = (WORD*)(reloc + 8);
                int num_entries = (int)(block_size - 8) / 2;
                for (int i = 0; i < num_entries; i++) {{
                    int type = entries[i] >> 12;
                    int offset = entries[i] & 0xFFF;
                    DWORD target_rva = page_rva + offset;
                    // Only fix relocations within .text section
                    if (target_rva >= TEXT_RVA && target_rva < TEXT_RVA + file_size) {{
                        if (type == 10) {{ // IMAGE_REL_BASED_DIR64
                            ULONGLONG* addr = (ULONGLONG*)(g_exe_base + target_rva);
                            *addr += delta;
                            fix_count++;
                        }} else if (type == 3) {{ // IMAGE_REL_BASED_HIGHLOW (x86)
                            DWORD* addr = (DWORD*)(g_exe_base + target_rva);
                            *addr += (DWORD)delta;
                            fix_count++;
                        }}
                    }}
                }}
                reloc = reloc + block_size;
            }}
            dlog("Applied %d ASLR relocations to .text (delta=0x%llX)", fix_count, delta);
        }}
    }} else {{
        dlog("No ASLR delta - image at preferred base");
    }}

    VirtualProtect(text_addr, file_size, old, &old);
    FlushInstructionCache(GetCurrentProcess(), text_addr, file_size);

    // Redirect EP to OEP (patch current EP, wherever it is)
    IMAGE_DOS_HEADER* dos = (IMAGE_DOS_HEADER*)g_exe_base;
    IMAGE_NT_HEADERS* nt = (IMAGE_NT_HEADERS*)(g_exe_base + dos->e_lfanew);
    DWORD ep_rva = nt->OptionalHeader.AddressOfEntryPoint;

    if (ep_rva != OEP_RVA) {{
        BYTE* ep = g_exe_base + ep_rva;
        BYTE* oep = g_exe_base + OEP_RVA;
        int32_t rel = (int32_t)((intptr_t)oep - (intptr_t)(ep + 5));
        BYTE jmp[5] = {{0xE9, 0, 0, 0, 0}};
        memcpy(jmp + 1, &rel, 4);
        pmem(ep, jmp, 5);
        dlog("Redirected EP (0x%X) -> OEP (0x%X)", ep_rva, OEP_RVA);
    }} else {{
        dlog("EP already at OEP (0x%X), no redirect needed", ep_rva);
    }}
    return 1;
}}

static void nuke_dir_recursive(const char* dir) {{
    char search[MAX_PATH];
    snprintf(search, MAX_PATH, "%s\\\\*", dir);
    WIN32_FIND_DATAA fd;
    HANDLE hf = FindFirstFileA(search, &fd);
    if (hf == INVALID_HANDLE_VALUE) return;
    do {{
        if (fd.cFileName[0] == '.' && (fd.cFileName[1] == 0 || (fd.cFileName[1] == '.' && fd.cFileName[2] == 0))) continue;
        char full[MAX_PATH];
        snprintf(full, MAX_PATH, "%s\\\\%s", dir, fd.cFileName);
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {{
            nuke_dir_recursive(full);
            RemoveDirectoryA(full);
        }} else {{
            SetFileAttributesA(full, FILE_ATTRIBUTE_NORMAL);
            DeleteFileA(full);
        }}
    }} while (FindNextFileA(hf, &fd));
    FindClose(hf);
}}

static void clean_sentry_state(const char* game_dir) {{
    // Nuke .sentry-native entirely so crash reporter starts fresh
    char path[MAX_PATH];
    snprintf(path, MAX_PATH, "%s\\\\.sentry-native", game_dir);
    nuke_dir_recursive(path);
    RemoveDirectoryA(path);

    // Also nuke %LOCALAPPDATA%\\Teardown\\crash to prevent crash upload hangs
    char appdata[MAX_PATH];
    if (GetEnvironmentVariableA("LOCALAPPDATA", appdata, MAX_PATH)) {{
        snprintf(path, MAX_PATH, "%s\\\\Teardown\\\\crash", appdata);
        nuke_dir_recursive(path);
        RemoveDirectoryA(path);
    }}
}}

BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {{
    if (reason == DLL_PROCESS_ATTACH) {{
        DisableThreadLibraryCalls(hInst);

        HMODULE pinned = NULL;
        GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_PIN, STUBDRM_DLL, &pinned);

        GetModuleFileNameA(hInst, g_dir, MAX_PATH);
        char* s = strrchr(g_dir, '\\\\');
        if (s) *s = 0;
        char lp[MAX_PATH];
        snprintf(lp, MAX_PATH, "%s\\\\stubdrm.log", g_dir);
        g_log = fopen(lp, "w");

        // Clean sentry crash reporter state BEFORE game initializes it
        clean_sentry_state(g_dir);

        dlog("%s loaded", STUBDRM_DLL);

        g_exe_base = (BYTE*)GetModuleHandleA(NULL);

        // Check for .bind section (Steamstub DRM)
        IMAGE_DOS_HEADER* dos = (IMAGE_DOS_HEADER*)g_exe_base;
        IMAGE_NT_HEADERS* nt = (IMAGE_NT_HEADERS*)(g_exe_base + dos->e_lfanew);
        DWORD ep_rva = nt->OptionalHeader.AddressOfEntryPoint;
        int has_bind = 0;
        IMAGE_SECTION_HEADER* sec = IMAGE_FIRST_SECTION(nt);
        for (int i = 0; i < nt->FileHeader.NumberOfSections; i++) {{
            if (memcmp(sec[i].Name, ".bind", 5) == 0) has_bind = 1;
        }}
        dlog("EXE base: %p, EP: 0x%X, has .bind: %s", g_exe_base, ep_rva, has_bind ? "YES" : "no");

        if (OEP_RVA != 0) {{
            if (!has_bind) {{
                // TLS callback already ran: .text is decrypted+relocated in memory
                // Let Steamstub's finalizer run (it handles IAT/import fixups)
                dlog("TLS already decrypted .text - letting finalizer at EP 0x%X run", ep_rva);
            }} else if (try_proactive_decrypt()) {{
                dlog("Proactive bypass: .text decrypted + EP redirected (no DRM code runs)");
            }} else {{
                dlog("Passive mode: Steamstub will verify via Steam (AppID 480 = Spacewar)");
            }}
        }} else {{
            dlog("No OEP configured - StubDRM in process-blocker-only mode");
        }}

        // Block steam:// URLs and Steam.exe launches
        HMODULE sh32 = LoadLibraryA("shell32.dll");
        if (sh32) {{
            BYTE* sa = (BYTE*)GetProcAddress(sh32, "ShellExecuteA");
            BYTE* sw = (BYTE*)GetProcAddress(sh32, "ShellExecuteW");
            if (sa) {{ ihook(sa, hk_ShellExecuteA, g_shexA_orig, &g_shexA_func); dlog("Hooked ShellExecuteA"); }}
            if (sw) {{ ihook(sw, hk_ShellExecuteW, g_shexW_orig, &g_shexW_func); dlog("Hooked ShellExecuteW"); }}
        }}
        HMODULE k32 = GetModuleHandleA("kernel32.dll");
        if (k32) {{
            BYTE* cpa = (BYTE*)GetProcAddress(k32, "CreateProcessA");
            BYTE* cpw = (BYTE*)GetProcAddress(k32, "CreateProcessW");
            if (cpa) {{ ihook(cpa, hk_CreateProcessA, g_cpA_orig, &g_cpA_func); dlog("Hooked CreateProcessA"); }}
            if (cpw) {{ ihook(cpw, hk_CreateProcessW, g_cpW_orig, &g_cpW_func); dlog("Hooked CreateProcessW"); }}
        }}
        dlog("Init complete");
    }}
    return TRUE;
}}

__declspec(dllexport) void OnlineFix(void) {{ }}
""")


def build(**kwargs):
    oep_rva = kwargs.get("oep_rva", 0x1264)
    unpacked_exe = kwargs.get("unpacked_exe", None)

    # Extract .text section from unpacked EXE
    text_va, text_vsize, text_raw_size, text_bytes = extract_text_section(unpacked_exe)
    print(f"[+] .text section: VA=0x{text_va:X}, VSize=0x{text_vsize:X}, RawSize=0x{text_raw_size:X}")
    print(f"[+] OEP RVA: 0x{oep_rva:X}")

    # Get preferred ImageBase for ASLR relocation fixups
    preferred_base = 0x140000000
    if unpacked_exe:
        import pefile as _pe
        _p = _pe.PE(unpacked_exe, fast_load=True)
        preferred_base = _p.OPTIONAL_HEADER.ImageBase
        _p.close()
    print(f"[+] Preferred ImageBase: 0x{preferred_base:X}")

    # Write raw .text bytes to text_section.bin
    text_bin_path = BUILD_DIR / "text_section.bin"
    text_bin_path.write_bytes(text_bytes)
    print(f"[+] Wrote {text_bin_path} ({len(text_bytes)} bytes)")

    src = generate_c_source(text_va, text_vsize, text_raw_size, oep_rva, preferred_base)
    src_path = BUILD_DIR / "stubdrm.c"
    src_path.write_text(src, encoding='utf-8')
    print(f"[+] Generated {src_path} ({len(src)} bytes)")

    arch = kwargs.get("arch", "x64")
    vcvars_name = "vcvars64.bat" if arch == "x64" else "vcvars32.bat"
    vcvars = rf"C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\{vcvars_name}"
    suffix = "64" if arch == "x64" else ""
    obj_path = BUILD_DIR / f"stubdrm{suffix}.obj"
    dll_name = f"StubDRM{suffix}.dll"
    dll_path = BUILD_DIR / dll_name

    cmd = f'"{vcvars}" >nul 2>&1 && cl /nologo /O2 /LD /GS- /Fe:"{dll_path}" /Fo:"{obj_path}" "{src_path}" /link /DLL /NODEFAULTLIB:MSVCRT kernel32.lib user32.lib shell32.lib'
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
    oep = 0x1264
    unpacked = None
    for arg in sys.argv:
        if arg.startswith("--oep="):
            oep = int(arg.split("=")[1], 16)
        elif arg.startswith("--unpacked="):
            unpacked = arg.split("=", 1)[1]
    build(arch=arch, oep_rva=oep, unpacked_exe=unpacked)
