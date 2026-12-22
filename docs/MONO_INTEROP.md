# Mono Interop — Native-to-Managed Hooking

## Overview

`mono_interop.h` provides a reusable C header for hooking Unity Mono managed methods
from native DLLs. It loads the game's Mono runtime (`mono-2.0-bdwgc.dll`) and uses
the Mono embedding API to find classes, methods, and fields at runtime.

## API Reference

### Initialization

```c
int mono_interop_init(void);
```
Finds and loads the Mono runtime DLL, resolves all API functions.
Call from a background thread, not DllMain. Returns 1 on success.

```c
void mono_interop_attach_thread(void);
```
Attaches the current thread to Mono. Required for any non-main thread.

### Finding Types

```c
MonoClass* mono_find_class(const char* assembly_name,
                           const char* namespace_name,
                           const char* class_name);
```
Finds a class by assembly (substring match), namespace, and name.
Example: `mono_find_class("PhotonRealtime", "Photon.Realtime", "AuthenticationValues")`

### Finding Methods

```c
MonoMethod* mono_find_method(MonoClass* klass, const char* name, int param_count);
```
Finds a method by name and parameter count (-1 for any overload).

```c
void* mono_jit_compile(MonoMethod* method);
```
JIT compiles a method and returns its native code address.

### Hooking

```c
int mono_hook_method(void* target, const unsigned char* patch,
                     int patch_len, unsigned char* save_buf, int save_len);
```
Writes `patch_len` bytes at `target`. Saves original bytes to `save_buf`.

```c
int mono_unhook_method(void* target, const unsigned char* saved, int len);
```
Restores original bytes at `target`.

### Field Access

```c
int mono_get_field_value(MonoObject* obj, MonoClass* klass,
                         const char* field_name, void* out_value);
int mono_set_field_value(MonoObject* obj, MonoClass* klass,
                         const char* field_name, void* value);
```

## Mono Runtime Search Order

1. Already loaded: `mono-2.0-bdwgc.dll`, `mono-2.0-sgen.dll`, `mono.dll`
2. `<game_dir>\MonoBleedingEdge\EmbedRuntime\mono-2.0-bdwgc.dll`
3. `<game_dir>\Mono\EmbedRuntime\mono-2.0-bdwgc.dll`
4. `<game_dir>\MonoBleedingEdge\EmbedRuntime\mono.dll`

## Usage Example

```c
#include "mono_interop.h"

DWORD WINAPI hook_thread(LPVOID param) {
    // Wait for Mono
    for (int i = 0; i < 30; i++) {
        Sleep(1000);
        if (mono_interop_init()) break;
    }
    if (!g_mono_initialized) return 1;

    mono_interop_attach_thread();

    // Find target
    MonoClass* klass = mono_find_class("PhotonRealtime",
        "Photon.Realtime", "AuthenticationValues");
    MonoMethod* method = mono_find_method(klass, "set_AuthType", 1);
    void* native = mono_jit_compile(method);

    // Hook: xor edx, edx (force param to 0)
    unsigned char patch[] = { 0x31, 0xD2 };
    unsigned char saved[2];
    mono_hook_method(native, patch, 2, saved, 2);
    return 0;
}
```

## Limitations

- Only works with Unity Mono games (not IL2CPP)
- Assemblies must be loaded before they can be found (use polling loop)
- JIT compiled addresses may change if the method is recompiled
- Thread safety: Mono API calls must happen on an attached thread
- Some Unity versions use different Mono DLL names or embed paths

## Supported Games

Any Unity game using `MonoBleedingEdge\EmbedRuntime\mono-2.0-bdwgc.dll`:
- R.E.P.O, Lethal Company, The Forest, Core Keeper, How to Fish, etc.

NOT supported for IL2CPP games (Phasmophobia, Moon Sweepers).
