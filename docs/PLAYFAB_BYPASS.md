# PlayFab Auth Bypass

## Overview

PlayFab is Microsoft's game backend service used by games like Raft and Valheim. When a game authenticates through PlayFab, the server verifies the Steam session ticket and sees AppID 480 (Spacewar) instead of the real game AppID — causing authentication to fail.

## How Original OnlineFix Handles PlayFab

Based on analysis of Raft and Valheim reference patches in `other-ofme-games/`:

### Key Discovery: Managed Code Injection

PlayFab in Unity games is a **managed (.NET) assembly**, not a native DLL. The `PlayFab.dll` found in `Raft_Data/Managed/` imports only `mscoree.dll` and has zero native exports. This means a native proxy DLL approach (like our EOS proxy) **cannot work**.

The original OnlineFix uses managed code injection via `dlllist.txt`:

```
SteamOverlay64.dll
OnlineFix64.dll
MonoBleedingEdge\EmbedRuntime\mono-2.0-bdwgc.dll
Raft_Data\Managed\com.rlabrecque.steamworks.net.net.org
Raft_Data\Managed\PlayFab.net.org
Custom.net
StubDRM64.dll
```

**How it works:**
1. Load Mono runtime (`mono-2.0-bdwgc.dll`)
2. The `.net.org` entries signal the original DLL was renamed (`.dll` → `.net.org`)
3. A patched replacement DLL takes its place
4. `Custom.net` loads `Custom.dll` (2.2MB managed assembly) that patches PlayFab auth
5. `Custom.dll` is identical across Raft and Valheim (same 2,202,624 bytes)

### Why Server-Side Auth Cannot Be Bypassed Client-Side

PlayFab auth flow:
1. Game gets Steam session ticket (via `ISteamUser::GetAuthSessionTicket`)
2. Game sends ticket to PlayFab servers
3. PlayFab verifies ticket with Valve's servers
4. Valve responds: "This ticket is for AppID 480 (Spacewar)"
5. PlayFab rejects: expected Raft (648800) or Valheim (892970)

No client-side hook can change what Valve tells PlayFab's servers. The original OnlineFix `Custom.dll` likely works by either:
- Skipping PlayFab auth entirely and faking a local session
- Using a modified PlayFab endpoint
- Patching the managed PlayFab SDK to accept offline mode

## Our Implementation

### Approach A: Native Mono Hook — `build_playfab_bypass.py` (R12)

Native DLL using Mono embedding API to hook `LoginWithSteam` at JIT level:

1. Waits for Mono domain + PlayFab assembly to load
2. Finds `PlayFabClientAPI.LoginWithSteam` and `LoginWithCustomID` methods
3. JIT-compiles `LoginWithSteam` to get native address
4. Writes 14-byte absolute JMP to our hook function
5. Hook creates `LoginWithCustomIDRequest` with device-unique ID
6. Calls `LoginWithCustomID` instead of `LoginWithSteam`

```bash
python -I build_playfab_bypass.py
# Output: build/PlayFabBypass.dll (156KB)
```

Deploy via dlllist.txt (same as PhotonAuthBypass.dll):
```
SteamOverlay64.dll
OnlineFix64.dll
PlayFabBypass.dll
```

### Approach B: Harmony Managed Patch — `build_playfab_harmony.py` (R15)

Pure C# DLL using Harmony (shipped with many Unity games) to patch `LoginWithSteam`:

1. Uses Harmony `Prefix` to intercept `PlayFabClientAPI.LoginWithSteam`
2. Creates `LoginWithCustomIDRequest` with machine-unique ID via reflection
3. Calls `LoginWithCustomID` and skips original method (returns false)
4. Loaded by PlayFabBypass.dll (native) after JIT hook is installed

```bash
python -I build_playfab_harmony.py
# Output: build/PlayFabHarmonyBypass.dll (7KB)
python -I build_playfab_harmony.py --deploy "C:\Games\corekeeper\steamapps\common\Core_Keeper"
```

**Requires**: `0Harmony.dll` in game's Managed folder (Core Keeper ships it).
**Advantage**: Clean managed-only patch, no JIT byte patching.
**Limitation**: Needs Harmony installed in game; native approach works without it.

### Approach C: Managed C# Assembly — `build_playfab_proxy.py` (R2)

Generates two components:

1. **Custom.dll** (managed C# assembly) — PlayFab auth bypass loaded via Mono injection
2. **PlayFabHelper64.dll** (native DLL) — Optional helper, loaded via dlllist.txt

```bash
python -I build_playfab_proxy.py
# Output: build/Custom.dll + build/PlayFabHelper64.dll
```

### Deployment

When deployed to a game directory:

1. `PlayFab.dll` backed up as `PlayFab.dll.bak`
2. `Steamworks.NET.dll` backed up as `.bak` (if present)
3. `Custom.dll` copied to Managed folder
4. `[PlayFabWrapper]` section added to `OnlineFix.ini`
5. `dlllist.txt` entries printed for manual addition

### OnlineFix.ini Config

```ini
[PlayFabWrapper]
BypassAuth=1
```

## PlayFab.dll Method Inventory (from Raft)

All `LoginWith*` methods confirmed in PlayFab.dll (966KB managed assembly):

| Method | Request Type | Use Case |
|--------|-------------|----------|
| `LoginWithSteam` | `LoginWithSteamRequest` | Current auth (rejected with Goldberg) |
| `LoginWithCustomID` | `LoginWithCustomIDRequest` | **Our target** — anonymous, device-unique ID |
| `LoginWithPlayFab` | `LoginWithPlayFabRequest` | Username/password (not useful) |
| `LoginWithEmailAddress` | `LoginWithEmailAddressRequest` | Email auth (not useful) |
| `LoginWithAndroidDeviceID` | ... | Mobile only |
| `LoginWithIOSDeviceID` | ... | Mobile only |
| `LoginWithXbox` | ... | Console only |
| `LoginWithPSN` | ... | Console only |
| `LoginWithOpenIdConnect` | ... | External IdP |

**Key insight**: `LoginWithCustomID` creates a PlayFab account with an arbitrary string as the identifier. No server-side ticket validation — just creates/logs in with whatever ID we provide. This is the correct bypass target.

## Affected Games

| Game | AppID | PlayFab Type | Bypass Tool | Status |
|------|-------|-------------|-------------|--------|
| Raft | 648800 | Managed (.NET/Mono) | PlayFabBypass.dll | Built, needs test |
| Valheim | 892970 | Managed (.NET/Mono) | PlayFabBypass.dll | Built, needs test |
| Risk of Rain 2 | 632360 | Managed (.NET/Mono) | PlayFabBypass.dll | Built, needs test |
| Dome Keeper | 1637320 | **Native** (not managed!) | Needs native proxy | Not started |
| Grounded | 962130 | Native + Xbox GDK | Needs native proxy | Not started |

## Technical Notes

- The `.net.org` extension in dlllist.txt is a convention: original DLL renamed, patched version takes its place
- `Custom.net` entry loads `Custom.dll` into the Mono runtime
- Both Raft and Valheim use the **exact same** `Custom.dll` binary (2,202,624 bytes)
- The original OnlineFix `Custom.dll` is a managed assembly (imports only `mscoree.dll`)
- Our PlayFabBypass.dll (156KB native) hooks at JIT level — simpler than a full managed replacement
- Dome Keeper uses native PlayFab DLLs (PlayFabCore.Win32.dll etc.) — requires native proxy approach

## Alternative: Harmony Patching

Harmony is a popular .NET library for runtime method patching used by BepInEx, MelonLoader, etc.
It could patch `LoginWithSteam` with a Prefix that redirects to `LoginWithCustomID`.

**Pros**:
- Pure managed code, no native DLL needed
- BepInEx users can install as a standard plugin
- Can patch both Mono and IL2CPP (via MelonLoader/BepInEx Il2Cpp)

**Cons**:
- Requires Harmony/BepInEx to be installed first (additional dependency)
- Our native Mono hook approach (PlayFabBypass.dll) works without any framework
- Harmony patches can conflict with other mods that patch the same method

**Decision**: Our native Mono hook approach is simpler and self-contained. Games that already use BepInEx could use a Harmony plugin as an alternative, but PlayFabBypass.dll is the default.

## LoginWithSteam → LoginWithCustomID Method Signatures

From PlayFab.dll (.NET assembly, 966KB):

```csharp
// What games call (rejected by PlayFab server with Goldberg ticket):
static Task<PlayFabResult<LoginResult>> LoginWithSteam(LoginWithSteamRequest request)
// LoginWithSteamRequest { SteamTicket, CreateAccount, ... }

// What we redirect to (no server-side ticket validation):
static Task<PlayFabResult<LoginResult>> LoginWithCustomID(LoginWithCustomIDRequest request)
// LoginWithCustomIDRequest { CustomId, CreateAccount, ... }
```

Our hook creates a `LoginWithCustomIDRequest` with:
- `CustomId` = machine-unique identifier (from Windows ComputerName + SteamID)
- `CreateAccount` = true (auto-create PlayFab account on first login)

## Limitations

1. `LoginWithCustomID` bypass only works for **managed** (Mono) PlayFab games
2. Native PlayFab games (Dome Keeper, Grounded) need a different approach (DLL proxy or HTTP intercept)
3. The original OnlineFix `Custom.dll` (2.2MB) may do more than just auth redirect
4. Games using IL2CPP (compiled to native) instead of Mono cannot use managed injection
5. Some games may check the auth type server-side and reject CustomID logins
