/*
 * mono_interop.h — Reusable C header for hooking Unity Mono managed methods
 * from native code. Loads Mono embedding API from the game's mono DLL and
 * provides helpers to find classes, methods, and apply inline hooks.
 *
 * Usage:
 *   #include "mono_interop.h"
 *   // In a background thread (NOT DllMain):
 *   if (mono_interop_init()) {
 *       MonoClass* klass = mono_find_class("PhotonRealtime", "Photon.Realtime", "AuthenticationValues");
 *       MonoMethod* method = mono_find_method(klass, "set_AuthType", 1);
 *       void* native = mono_jit_compile(method);
 *       mono_hook_method(native, my_replacement, original_bytes, sizeof(original_bytes));
 *   }
 */

#ifndef MONO_INTEROP_H
#define MONO_INTEROP_H

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>

/* Mono opaque types */
typedef void* MonoDomain;
typedef void* MonoAssembly;
typedef void* MonoImage;
typedef void* MonoClass;
typedef void* MonoMethod;
typedef void* MonoObject;
typedef void* MonoClassField;
typedef void* MonoProperty;
typedef void* MonoType;
typedef void* MonoString;

/* Mono API function typedefs */
typedef MonoDomain*    (*fn_mono_get_root_domain)(void);
typedef MonoDomain*    (*fn_mono_domain_get)(void);
typedef void           (*fn_mono_thread_attach)(MonoDomain*);
typedef MonoImage*     (*fn_mono_assembly_get_image)(MonoAssembly*);
typedef void           (*fn_mono_assembly_foreach)(void (*func)(MonoAssembly*, void*), void*);
typedef const char*    (*fn_mono_image_get_name)(MonoImage*);
typedef MonoClass*     (*fn_mono_class_from_name)(MonoImage*, const char*, const char*);
typedef MonoMethod*    (*fn_mono_class_get_method_from_name)(MonoClass*, const char*, int);
typedef void*          (*fn_mono_compile_method)(MonoMethod*);
typedef MonoClassField*(*fn_mono_class_get_field_from_name)(MonoClass*, const char*);
typedef void           (*fn_mono_field_get_value)(MonoObject*, MonoClassField*, void*);
typedef void           (*fn_mono_field_set_value)(MonoObject*, MonoClassField*, void*);
typedef MonoProperty*  (*fn_mono_class_get_property_from_name)(MonoClass*, const char*);
typedef MonoMethod*    (*fn_mono_property_get_get_method)(MonoProperty*);
typedef MonoMethod*    (*fn_mono_property_get_set_method)(MonoProperty*);
typedef MonoString*    (*fn_mono_string_new)(MonoDomain*, const char*);
typedef char*          (*fn_mono_string_to_utf8)(MonoString*);
typedef void           (*fn_mono_free)(void*);
typedef MonoClass*     (*fn_mono_method_get_class)(MonoMethod*);
typedef const char*    (*fn_mono_method_get_name)(MonoMethod*);
typedef const char*    (*fn_mono_class_get_name)(MonoClass*);
typedef const char*    (*fn_mono_class_get_namespace)(MonoClass*);

/* Global function pointers */
static fn_mono_get_root_domain          mi_mono_get_root_domain;
static fn_mono_domain_get               mi_mono_domain_get;
static fn_mono_thread_attach            mi_mono_thread_attach;
static fn_mono_assembly_get_image       mi_mono_assembly_get_image;
static fn_mono_assembly_foreach         mi_mono_assembly_foreach;
static fn_mono_image_get_name           mi_mono_image_get_name;
static fn_mono_class_from_name          mi_mono_class_from_name;
static fn_mono_class_get_method_from_name mi_mono_class_get_method_from_name;
static fn_mono_compile_method           mi_mono_compile_method;
static fn_mono_class_get_field_from_name mi_mono_class_get_field_from_name;
static fn_mono_field_get_value          mi_mono_field_get_value;
static fn_mono_field_set_value          mi_mono_field_set_value;
static fn_mono_class_get_property_from_name mi_mono_class_get_property_from_name;
static fn_mono_property_get_get_method  mi_mono_property_get_get_method;
static fn_mono_property_get_set_method  mi_mono_property_get_set_method;
static fn_mono_string_new               mi_mono_string_new;
static fn_mono_string_to_utf8           mi_mono_string_to_utf8;
static fn_mono_free                     mi_mono_free;
static fn_mono_method_get_class         mi_mono_method_get_class;
static fn_mono_method_get_name          mi_mono_method_get_name;
static fn_mono_class_get_name           mi_mono_class_get_name;
static fn_mono_class_get_namespace      mi_mono_class_get_namespace;

static HMODULE g_mono_module = NULL;
static int g_mono_initialized = 0;

/* Try to find and load the Mono runtime DLL */
static HMODULE mono_interop_load_runtime(void) {
    if (g_mono_module) return g_mono_module;

    /* Try already-loaded modules first */
    const char* names[] = {
        "mono-2.0-bdwgc.dll", "mono-2.0-sgen.dll", "mono.dll", NULL
    };
    for (int i = 0; names[i]; i++) {
        g_mono_module = GetModuleHandleA(names[i]);
        if (g_mono_module) return g_mono_module;
    }

    /* Search game directory */
    char exe[MAX_PATH];
    GetModuleFileNameA(NULL, exe, MAX_PATH);
    char* s = strrchr(exe, '\\');
    if (s) *s = 0;

    const char* subdirs[] = {
        "\\MonoBleedingEdge\\EmbedRuntime\\mono-2.0-bdwgc.dll",
        "\\Mono\\EmbedRuntime\\mono-2.0-bdwgc.dll",
        "\\MonoBleedingEdge\\EmbedRuntime\\mono.dll",
        NULL
    };
    for (int i = 0; subdirs[i]; i++) {
        char path[MAX_PATH * 2];
        snprintf(path, sizeof(path), "%s%s", exe, subdirs[i]);
        g_mono_module = LoadLibraryA(path);
        if (g_mono_module) return g_mono_module;
    }
    return NULL;
}

/* Resolve all Mono API function pointers. Returns 1 on success. */
static int mono_interop_init(void) {
    if (g_mono_initialized) return 1;
    if (!mono_interop_load_runtime()) return 0;

    #define MI_RESOLVE(name) \
        mi_##name = (fn_##name)GetProcAddress(g_mono_module, #name); \
        if (!mi_##name) return 0;

    MI_RESOLVE(mono_get_root_domain);
    MI_RESOLVE(mono_domain_get);
    MI_RESOLVE(mono_thread_attach);
    MI_RESOLVE(mono_assembly_get_image);
    MI_RESOLVE(mono_assembly_foreach);
    MI_RESOLVE(mono_image_get_name);
    MI_RESOLVE(mono_class_from_name);
    MI_RESOLVE(mono_class_get_method_from_name);
    MI_RESOLVE(mono_compile_method);
    MI_RESOLVE(mono_class_get_field_from_name);
    MI_RESOLVE(mono_field_get_value);
    MI_RESOLVE(mono_field_set_value);
    MI_RESOLVE(mono_class_get_property_from_name);
    MI_RESOLVE(mono_property_get_get_method);
    MI_RESOLVE(mono_property_get_set_method);
    MI_RESOLVE(mono_string_new);
    MI_RESOLVE(mono_string_to_utf8);
    MI_RESOLVE(mono_free);
    MI_RESOLVE(mono_method_get_class);
    MI_RESOLVE(mono_method_get_name);
    MI_RESOLVE(mono_class_get_name);
    MI_RESOLVE(mono_class_get_namespace);
    #undef MI_RESOLVE

    g_mono_initialized = 1;
    return 1;
}

/* Assembly search context */
typedef struct {
    const char* target_name;
    MonoImage* result;
} MonoAssemblySearchCtx;

static void mono_assembly_search_cb(MonoAssembly* assembly, void* user_data) {
    MonoAssemblySearchCtx* ctx = (MonoAssemblySearchCtx*)user_data;
    if (ctx->result) return;
    MonoImage* img = mi_mono_assembly_get_image(assembly);
    if (!img) return;
    const char* name = mi_mono_image_get_name(img);
    if (name && strstr(name, ctx->target_name))
        ctx->result = img;
}

/*
 * Find a Mono class by assembly name, namespace, and class name.
 * assembly_name is a substring match (e.g., "PhotonRealtime").
 * Returns NULL if not found.
 */
static MonoClass* mono_find_class(const char* assembly_name,
                                   const char* namespace_name,
                                   const char* class_name) {
    MonoAssemblySearchCtx ctx = { assembly_name, NULL };
    mi_mono_assembly_foreach(mono_assembly_search_cb, &ctx);
    if (!ctx.result) return NULL;
    return mi_mono_class_from_name(ctx.result, namespace_name, class_name);
}

/*
 * Find a method on a class by name and parameter count.
 * param_count = -1 to match any overload.
 */
static MonoMethod* mono_find_method(MonoClass* klass, const char* name, int param_count) {
    if (!klass) return NULL;
    return mi_mono_class_get_method_from_name(klass, name, param_count);
}

/*
 * JIT compile a method to get its native code address.
 */
static void* mono_jit_compile(MonoMethod* method) {
    if (!method) return NULL;
    return mi_mono_compile_method(method);
}

/*
 * Inline hook a native method address.
 * Saves `save_len` bytes from `target` into `save_buf`, then writes
 * `patch`, `patch_len` bytes at `target`.
 * Returns 1 on success.
 */
static int mono_hook_method(void* target, const unsigned char* patch,
                             int patch_len, unsigned char* save_buf, int save_len) {
    if (!target || !patch || patch_len <= 0) return 0;
    if (save_buf && save_len > 0)
        memcpy(save_buf, target, save_len);

    DWORD old_protect;
    if (!VirtualProtect(target, patch_len, PAGE_EXECUTE_READWRITE, &old_protect))
        return 0;
    memcpy(target, patch, patch_len);
    VirtualProtect(target, patch_len, old_protect, &old_protect);
    FlushInstructionCache(GetCurrentProcess(), target, patch_len);
    return 1;
}

/*
 * Unhook: restore saved bytes at `target`.
 */
static int mono_unhook_method(void* target, const unsigned char* saved, int len) {
    return mono_hook_method(target, saved, len, NULL, 0);
}

/*
 * Read a managed field value from an object.
 * Writes the value into `out_value` (must be large enough for the field type).
 */
static int mono_get_field_value(MonoObject* obj, MonoClass* klass,
                                 const char* field_name, void* out_value) {
    if (!obj || !klass || !field_name || !out_value) return 0;
    MonoClassField* field = mi_mono_class_get_field_from_name(klass, field_name);
    if (!field) return 0;
    mi_mono_field_get_value(obj, field, out_value);
    return 1;
}

/*
 * Set a managed field value on an object.
 */
static int mono_set_field_value(MonoObject* obj, MonoClass* klass,
                                 const char* field_name, void* value) {
    if (!obj || !klass || !field_name) return 0;
    MonoClassField* field = mi_mono_class_get_field_from_name(klass, field_name);
    if (!field) return 0;
    mi_mono_field_set_value(obj, field, value);
    return 1;
}

/*
 * Attach the current thread to the Mono runtime.
 * Must be called from any non-main thread before using Mono API.
 */
static void mono_interop_attach_thread(void) {
    MonoDomain* domain = mi_mono_get_root_domain();
    if (domain) mi_mono_thread_attach(domain);
}

#endif /* MONO_INTEROP_H */
