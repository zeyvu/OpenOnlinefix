# Photon PUN Steam Auth Bypass

## Problem

Games using Photon PUN with Steam Custom Authentication (e.g., R.E.P.O) fail when
using Goldberg Steam Emulator. The auth flow:

1. Game calls `PhotonNetwork.ConnectUsingSettings()`
2. Photon SDK sets `AuthValues.AuthType = CustomAuthenticationType.Steam`
3. Goldberg generates a fake Steam auth ticket
4. Ticket is sent to Photon servers for validation
5. Photon servers validate against Valve → **CustomAuthenticationFailed**

## Approach: Mono Runtime Hook

Since R.E.P.O uses Unity Mono (not IL2CPP), we can use the Mono embedding API
from native code to hook managed methods at runtime.

### Target

Patch `AuthValues.set_AuthType` to force `CustomAuthenticationType.None` (value 0)
instead of `CustomAuthenticationType.Steam` (value 2). This tells Photon to skip
Steam ticket validation entirely.

### Mono API Functions Used

From `mono-2.0-bdwgc.dll`:
- `mono_get_root_domain()` — get the main Mono domain
- `mono_domain_get()` — get current domain
- `mono_assembly_foreach()` — iterate loaded assemblies
- `mono_assembly_get_image()` — get assembly image
- `mono_class_from_name()` — find class by namespace + name
- `mono_class_get_method_from_name()` — find method by name + param count
- `mono_compile_method()` — JIT compile method, get native address
- `mono_jit_info_table_find()` — find JIT info for a method

### Hook Mechanism

1. Load `mono-2.0-bdwgc.dll` from game's `MonoBleedingEdge/EmbedRuntime/`
2. Resolve Mono API function pointers via `GetProcAddress`
3. Wait for assemblies to load (hook from a background thread, not DllMain)
4. Find `Photon.Realtime.AuthenticationValues` class in `PhotonRealtime.dll`
5. Find `set_AuthType` method (1 parameter)
6. JIT compile it to get native code address
7. Inline hook: replace first bytes with `mov ecx, 0; ret` (force None auth type)

### Alternative: Config File Patch

Some Photon games read auth config from `PhotonServerSettings` ScriptableObject.
If the game stores it in a resource file, we could modify the serialized asset to
set `CustomAuthenticationType = None`. This avoids runtime hooking but requires
per-game asset identification.

## Architecture

```
winmm.dll (our proxy)
  └─ OnlineFix64.dll
       ├─ Steam API hooks (Goldberg auto-detected, 6 callback hooks)
       └─ Photon auth bypass:
            1. LoadLibrary("mono-2.0-bdwgc.dll")
            2. Find AuthValues.set_AuthType via Mono API
            3. Inline hook: force AuthType = None
```

## Games Affected

| Game | Engine | Photon Version | Auth Type | Status |
|------|--------|----------------|-----------|--------|
| R.E.P.O | Unity Mono | PUN 2 | Steam CustomAuth | Hooks work, auth fails |
| Content Warning | Unity | PUN | Unknown | Needs investigation |
| Phasmophobia | Unity IL2CPP | PUN 2 | Unity Cloud | Different approach needed |

## Limitations

- Only works for Unity Mono games (not IL2CPP)
- Mono API addresses may shift between Unity versions
- Some games may check auth result client-side
- Photon may still reject connection without valid auth token
- Anonymous/None auth must be enabled on the Photon dashboard (server-side config)

## Files

- `build_photon_auth_bypass.py` — Generates native DLL for Mono-based Photon auth bypass
- `mono_interop.h` — Reusable Mono interop header (Task 3)
