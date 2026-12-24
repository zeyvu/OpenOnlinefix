"""
build_winmm_proxy.py - Genera winmm.dll proxy (DLL loader from dlllist.txt)

Replica del winmm.dll de OnlineFix:
  - Proxea todas las funciones de winmm.dll al original
  - Lee dlllist.txt y carga cada DLL listada
  - Lee AppID de steam_appid.txt

Supports --x86 for 32-bit games
"""
import subprocess, pathlib, pefile, textwrap, sys

BUILD_DIR = pathlib.Path(__file__).parent / "build"
BUILD_DIR.mkdir(exist_ok=True)
def get_winmm_exports(arch="x64"):
    dll_path = r"C:\Windows\System32\winmm.dll" if arch == "x64" else r"C:\Windows\SysWOW64\winmm.dll"
    pe = pefile.PE(dll_path)
    exports = []
    for exp in pe.DIRECTORY_ENTRY_EXPORT.symbols:
        if exp.name:
            exports.append(exp.name.decode())
    pe.close()
    return sorted(exports)

def generate_c_source(arch="x64"):
    exports = get_winmm_exports(arch)

    # Generate function pointer declarations (non-static so asm stubs can reference them)
    fp_decls = "\n".join(f"FARPROC p_{name} = NULL;" for name in exports)

    # Generate resolver lines
    resolve_lines = "\n".join(
        f'    p_{name} = GetProcAddress(g_real_winmm, "{name}");'
        for name in exports
    )

    # Generate .def file content for proper export names
    def_exports = "\n".join(f"    {name}=proxy_{name}" for name in exports)

    # Generate assembly stubs that do a proper jmp (preserves all args + return values)
    asm_stubs = []
    for name in exports:
        asm_stubs.append(f"EXTERN p_{name}:QWORD" if arch == "x64" else f"EXTERN _p_{name}:DWORD")
    asm_stubs.append("")
    asm_stubs.append(".code")
    for name in exports:
        if arch == "x64":
            asm_stubs.append(f"proxy_{name} PROC")
            asm_stubs.append(f"    jmp QWORD PTR [p_{name}]")
            asm_stubs.append(f"proxy_{name} ENDP")
        else:
            asm_stubs.append(f"_proxy_{name}@0 PROC")
            asm_stubs.append(f"    jmp DWORD PTR [_p_{name}]")
            asm_stubs.append(f"_proxy_{name}@0 ENDP")
    asm_stubs.append("END")
    asm_content = "\n".join(asm_stubs)

    return textwrap.dedent(f"""\
// winmm.dll proxy - loads real winmm from System32, DLL loader from dlllist.txt
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>

static FILE* g_log = NULL;
static HMODULE g_real_winmm = NULL;
static HMODULE g_loaded_dlls[32];
static int g_loaded_count = 0;
static char g_game_dir[MAX_PATH] = {{0}};

// Deferred managed assembly loading
static char g_pending_net_assemblies[8][MAX_PATH];
static int g_pending_net_count = 0;

{fp_decls}

static void dlog(const char* fmt, ...) {{
    if (!g_log) return;
    va_list args;
    va_start(args, fmt);
    fprintf(g_log, "[WINMM] ");
    vfprintf(g_log, fmt, args);
    fprintf(g_log, "\\n");
    fflush(g_log);
    va_end(args);
}}

// Mono API for managed assembly loading + initialization
typedef void* (*fn_mono_domain_get)(void);
typedef void* (*fn_mono_domain_assembly_open)(void* domain, const char* name);
typedef void* (*fn_mono_assembly_get_image)(void* assembly);
typedef void* (*fn_mono_class_from_name)(void* image, const char* ns, const char* name);
typedef void  (*fn_mono_runtime_class_init)(void* vtable);
typedef void* (*fn_mono_class_vtable)(void* domain, void* klass);
typedef void* (*fn_mono_method_desc_new)(const char* name, int include_ns);
typedef void* (*fn_mono_method_desc_search_in_image)(void* desc, void* image);
typedef void  (*fn_mono_method_desc_free)(void* desc);
typedef void* (*fn_mono_runtime_invoke)(void* method, void* obj, void** params, void** exc);

static fn_mono_domain_get p_mono_domain_get = NULL;
static fn_mono_domain_assembly_open p_mono_domain_assembly_open = NULL;
static fn_mono_assembly_get_image p_mono_assembly_get_image = NULL;
static fn_mono_class_from_name p_mono_class_from_name = NULL;
static fn_mono_runtime_class_init p_mono_runtime_class_init = NULL;
static fn_mono_class_vtable p_mono_class_vtable = NULL;
static fn_mono_method_desc_new p_mono_method_desc_new = NULL;
static fn_mono_method_desc_search_in_image p_mono_method_desc_search_in_image = NULL;
static fn_mono_method_desc_free p_mono_method_desc_free = NULL;
static fn_mono_runtime_invoke p_mono_runtime_invoke = NULL;

static void try_invoke_assembly_init(void* domain, void* assembly, const char* base_name) {{
    if (!p_mono_assembly_get_image) return;
    void* image = p_mono_assembly_get_image(assembly);
    if (!image) {{ dlog("  Could not get image from assembly"); return; }}

    // Try known init class names: OnlineFix, Plugin, Loader, Patcher
    const char* try_classes[] = {{ "OnlineFix", "Plugin", "Loader", "Patcher", "Main", NULL }};
    // Also try with empty namespace and common namespaces
    const char* try_ns[] = {{ "", "OnlineFix", NULL }};

    for (int ni = 0; try_ns[ni]; ni++) {{
        for (int ci = 0; try_classes[ci]; ci++) {{
            void* klass = p_mono_class_from_name(image, try_ns[ni], try_classes[ci]);
            if (klass) {{
                dlog("  Found class: %s%s%s", try_ns[ni], try_ns[ni][0] ? "." : "", try_classes[ci]);
                // Trigger static constructor by initializing the vtable
                if (p_mono_class_vtable && p_mono_runtime_class_init) {{
                    void* vt = p_mono_class_vtable(domain, klass);
                    if (vt) {{
                        dlog("  Running static constructor...");
                        p_mono_runtime_class_init(vt);
                        dlog("  Static constructor executed");
                    }}
                }}
            }}
        }}
    }}

    // Also search for and invoke specific init methods
    if (p_mono_method_desc_new && p_mono_method_desc_search_in_image && p_mono_runtime_invoke) {{
        const char* try_methods[] = {{ ":InitWithBeepInEx()", ":Initialize()", ":Init()", ":Awake()", ":Start()", NULL }};
        for (int mi = 0; try_methods[mi]; mi++) {{
            void* desc = p_mono_method_desc_new(try_methods[mi], 0);
            if (desc) {{
                void* method = p_mono_method_desc_search_in_image(desc, image);
                p_mono_method_desc_free(desc);
                if (method) {{
                    dlog("  Found method %s, invoking...", try_methods[mi]);
                    void* exc = NULL;
                    p_mono_runtime_invoke(method, NULL, NULL, &exc);
                    if (exc) dlog("  Method invocation threw exception");
                    else dlog("  Method invoked successfully");
                }}
            }}
        }}
    }}

    dlog("  Assembly init complete");
}}

static void try_load_managed_assemblies(void) {{
    if (g_pending_net_count == 0) return;

    HMODULE hMono = GetModuleHandleA("mono-2.0-bdwgc.dll");
    if (!hMono) hMono = GetModuleHandleA("mono.dll");
    if (!hMono) {{
        dlog("Mono runtime not found, cannot load managed assemblies");
        return;
    }}

    p_mono_domain_get = (fn_mono_domain_get)GetProcAddress(hMono, "mono_domain_get");
    p_mono_domain_assembly_open = (fn_mono_domain_assembly_open)GetProcAddress(hMono, "mono_domain_assembly_open");
    p_mono_assembly_get_image = (fn_mono_assembly_get_image)GetProcAddress(hMono, "mono_assembly_get_image");
    p_mono_class_from_name = (fn_mono_class_from_name)GetProcAddress(hMono, "mono_class_from_name");
    p_mono_runtime_class_init = (fn_mono_runtime_class_init)GetProcAddress(hMono, "mono_runtime_class_init");
    p_mono_class_vtable = (fn_mono_class_vtable)GetProcAddress(hMono, "mono_class_vtable");
    p_mono_method_desc_new = (fn_mono_method_desc_new)GetProcAddress(hMono, "mono_method_desc_new");
    p_mono_method_desc_search_in_image = (fn_mono_method_desc_search_in_image)GetProcAddress(hMono, "mono_method_desc_search_in_image");
    p_mono_method_desc_free = (fn_mono_method_desc_free)GetProcAddress(hMono, "mono_method_desc_free");
    p_mono_runtime_invoke = (fn_mono_runtime_invoke)GetProcAddress(hMono, "mono_runtime_invoke");

    if (!p_mono_domain_get || !p_mono_domain_assembly_open) {{
        dlog("Mono API functions not found");
        return;
    }}

    void* domain = p_mono_domain_get();
    if (!domain) {{
        dlog("Mono domain not ready");
        return;
    }}

    dlog("Mono API loaded: image=%p class=%p vtable=%p clinit=%p desc=%p search=%p invoke=%p",
         p_mono_assembly_get_image, p_mono_class_from_name, p_mono_class_vtable,
         p_mono_runtime_class_init, p_mono_method_desc_new,
         p_mono_method_desc_search_in_image, p_mono_runtime_invoke);

    for (int i = 0; i < g_pending_net_count; i++) {{
        char dll_path[MAX_PATH];
        char base[MAX_PATH];
        strncpy(base, g_pending_net_assemblies[i], MAX_PATH - 1);
        base[MAX_PATH - 1] = 0;
        int blen = (int)strlen(base);
        if (blen > 4 && strcmp(base + blen - 4, ".net") == 0)
            base[blen - 4] = 0;
        snprintf(dll_path, MAX_PATH, "%s\\\\%s.dll", g_game_dir, base);

        dlog("Loading managed assembly: %s", dll_path);
        void* assembly = p_mono_domain_assembly_open(domain, dll_path);
        if (assembly) {{
            dlog("  Managed assembly loaded: %s", base);
            try_invoke_assembly_init(domain, assembly, base);
        }} else
            dlog("  FAILED to load managed assembly: %s", base);
    }}
    g_pending_net_count = 0;
}}

static void load_real_winmm(void) {{
    char sys_path[MAX_PATH];
    GetSystemDirectoryA(sys_path, MAX_PATH);
    strcat(sys_path, "\\\\winmm.dll");
    g_real_winmm = LoadLibraryA(sys_path);
    if (!g_real_winmm) {{
        dlog("FATAL: Cannot load real winmm.dll from %s", sys_path);
        return;
    }}
    dlog("Loaded real winmm.dll from %s", sys_path);
{resolve_lines}
}}

static void load_dll_list(const char* dir) {{
    char path[MAX_PATH];
    snprintf(path, MAX_PATH, "%s\\\\dlllist.txt", dir);

    FILE* f = fopen(path, "r");
    if (!f) {{
        dlog("dlllist.txt not found at %s", path);
        return;
    }}

    dlog("Reading dlllist.txt from %s", path);

    char line[256];
    while (fgets(line, sizeof(line), f)) {{
        // Trim whitespace and newlines
        int len = (int)strlen(line);
        while (len > 0 && (line[len-1] == '\\n' || line[len-1] == '\\r' || line[len-1] == ' '))
            line[--len] = 0;
        if (len == 0) continue;

        // Handle .net.org entries: rename managed DLL to .org backup
        // e.g. "Raft_Data\\Managed\\PlayFab.net.org" means:
        //   rename PlayFab.dll -> PlayFab.dll.org (backup original)
        //   The modified replacement is already deployed as PlayFab.dll
        if (len > 8 && strcmp(line + len - 8, ".net.org") == 0) {{
            // Extract base path: strip ".net.org", add ".dll"
            char managed_path[MAX_PATH];
            char backup_path[MAX_PATH];
            strncpy(managed_path, line, len - 8);
            managed_path[len - 8] = 0;

            char full_managed[MAX_PATH], full_backup[MAX_PATH];
            snprintf(full_managed, MAX_PATH, "%s\\\\%s.dll", dir, managed_path);
            snprintf(full_backup, MAX_PATH, "%s\\\\%s.dll.org", dir, managed_path);

            // Only rename if .org backup doesn't exist yet
            if (GetFileAttributesA(full_backup) == INVALID_FILE_ATTRIBUTES &&
                GetFileAttributesA(full_managed) != INVALID_FILE_ATTRIBUTES) {{
                if (MoveFileA(full_managed, full_backup)) {{
                    dlog("Managed backup: %s -> .org", managed_path);
                }} else {{
                    dlog("Managed backup FAILED: %s (err %d)", managed_path, GetLastError());
                }}
            }} else {{
                dlog("Managed skip: %s (already backed up or missing)", managed_path);
            }}
            continue;
        }}

        // Handle .net entries: queue managed assembly for deferred Mono loading
        // e.g. "Custom.net" means load Custom.dll as managed assembly after Mono init
        if (len > 4 && strcmp(line + len - 4, ".net") == 0) {{
            if (g_pending_net_count < 8) {{
                strncpy(g_pending_net_assemblies[g_pending_net_count], line, MAX_PATH - 1);
                g_pending_net_count++;
                dlog("Queued managed assembly: %s", line);
            }}
            continue;
        }}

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
__declspec(dllexport) void LoadManagedAssemblies(void) {{ try_load_managed_assemblies(); }}

BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved) {{
    if (reason == DLL_PROCESS_ATTACH) {{
        DisableThreadLibraryCalls(hInst);

        // Get our directory
        char dir[MAX_PATH];
        GetModuleFileNameA(hInst, dir, MAX_PATH);
        char* slash = strrchr(dir, '\\\\');
        if (slash) *slash = 0;

        // Open log
        char logpath[MAX_PATH];
        snprintf(logpath, MAX_PATH, "%s\\\\winmm_proxy.log", dir);
        g_log = fopen(logpath, "w");
        dlog("winmm.dll proxy loaded from %s", dir);

        // Load real winmm.dll from System32
        load_real_winmm();

        // Set SteamAppId - read from steam_appid.txt if present, else default 480
        char appid[32] = "480";
        char appid_path[MAX_PATH];
        snprintf(appid_path, MAX_PATH, "%s\\\\steam_appid.txt", dir);
        FILE* af = fopen(appid_path, "r");
        if (af) {{
            if (fgets(appid, sizeof(appid), af)) {{
                // trim newline
                char* nl = strchr(appid, '\\n'); if (nl) *nl = 0;
                nl = strchr(appid, '\\r'); if (nl) *nl = 0;
            }}
            fclose(af);
        }}
        SetEnvironmentVariableA("SteamAppId", appid);
        SetEnvironmentVariableA("SteamGameId", appid);
        dlog("Set SteamAppId=%s", appid);

        // Store game directory for managed assembly loading
        strncpy(g_game_dir, dir, MAX_PATH - 1);

        // Load DLLs from dlllist.txt
        load_dll_list(dir);

        if (g_pending_net_count > 0) {{
            dlog("Queued %d managed assemblies for deferred loading", g_pending_net_count);
        }}

        dlog("winmm proxy init complete");
    }}
    return TRUE;
}}
"""), def_exports, asm_content

def build(arch="x64"):
    src, def_exports, asm_content = generate_c_source(arch)
    suffix = "_x86" if arch == "x86" else "_x64"
    src_path = BUILD_DIR / f"winmm_proxy{suffix}.c"
    src_path.write_text(src, encoding='utf-8')
    print(f"[+] Generated {src_path} ({len(src)} bytes)")

    # Write .asm file with proper jmp stubs
    asm_path = BUILD_DIR / f"winmm_stubs{suffix}.asm"
    asm_path.write_text(asm_content, encoding='utf-8')
    print(f"[+] Generated {asm_path}")

    # Write .def file for proper export names
    def_path = BUILD_DIR / f"winmm_proxy{suffix}.def"
    def_content = f"LIBRARY winmm{suffix}\nEXPORTS\n{def_exports}\n    OnlineFix\n"
    def_path.write_text(def_content, encoding='utf-8')
    print(f"[+] Generated {def_path}")

    vcvars_name = "vcvars64.bat" if arch == "x64" else "vcvars32.bat"
    vcvars = rf"C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\{vcvars_name}"
    obj_path = BUILD_DIR / f"winmm_proxy{suffix}.obj"
    asm_obj_path = BUILD_DIR / f"winmm_stubs{suffix}.obj"
    dll_name = f"winmm{suffix}.dll"
    dll_path = BUILD_DIR / dll_name

    # Assemble the .asm stubs then compile and link together
    ml_name = "ml64" if arch == "x64" else "ml"
    cmd = f'"{vcvars}" >nul 2>&1 && {ml_name} /nologo /c /Fo"{asm_obj_path}" "{asm_path}" && cl /nologo /O2 /LD /GS- /Fe:"{dll_path}" /Fo:"{obj_path}" "{src_path}" "{asm_obj_path}" /link /DLL /DEF:"{def_path}" /NODEFAULTLIB:MSVCRT kernel32.lib user32.lib'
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
