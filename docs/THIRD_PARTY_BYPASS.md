# Third-Party Bypass Guide

This document covers how OpenOnlineFix bypasses third-party services (EOS, EAC, PlayFab, GDK, Photon) that games use alongside Steam.

---

## Table of Contents

1. [Overview](#overview)
2. [EOS (Epic Online Services)](#eos-epic-online-services)
3. [EAC (Easy Anti-Cheat)](#eac-easy-anti-cheat)
4. [EOS + EAC Combined](#eos--eac-combined)
5. [PlayFab (Microsoft)](#playfab-microsoft)
6. [GDK (Microsoft Game Development Kit)](#gdk-microsoft-game-development-kit)
7. [Photon](#photon)
8. [Game Registry](#game-registry)
9. [Known Issues](#known-issues)

---

## Overview

Many Steam games use third-party backends for authentication, matchmaking, or anti-cheat. When we run as Spacewar (AppID 480), these services reject us because:

- **EOS**: Sends Steam session ticket to Epic's cloud → Epic verifies with Valve → sees AppID 480 → rejected
- **EAC**: Requires initialization by the game's launcher → bypassed launcher = no EAC
- **PlayFab**: Microsoft's backend, verifies Steam ticket → sees Spacewar → rejected
- **GDK**: Microsoft's Game Development Kit, similar to PlayFab

### Detection Flow

```
Game starts → loads steam_api64.dll → calls SteamAPI_Init
                                   → loads EOSSDK-Win64-Shipping.dll → EOS_Platform_Create
                                   → EOS_Connect_Login (Steam ticket auth) → REJECTED (Spacewar)
                                   → EOS_AntiCheatClient_BeginSession → FAILS (no EAC bootstrapper)
```

### Our Fix Flow

```
Game starts → winmm.dll loads OnlineFix64.dll → hooks Steam API (Spacewar trick)
           → Our EOSSDK proxy loads → intercepts EOS_Connect_Login → fakes DeviceId auth
                                    → intercepts GetAntiCheatClientInterface → returns fake handle
                                    → stubs all AntiCheatClient functions → return success
```

---

## EOS (Epic Online Services)

### The Problem

EOS SDK (`EOSSDK-Win64-Shipping.dll`) authenticates players via Steam session tickets. When running as Spacewar (480):

1. Game calls `EOS_Connect_Login` with `EOS_EExternalCredentialType::EOS_ECT_STEAM_SESSION_TICKET`
2. EOS SDK sends the ticket to Epic's cloud servers
3. Epic verifies ticket with Valve's servers
4. Valve sees AppID 480 (Spacewar) → ticket is valid but for wrong game
5. Epic rejects the login → error code 7000

### The Solution: EOS SDK Proxy DLL

We replace `EOSSDK-Win64-Shipping.dll` with our proxy that:

1. **Loads the original SDK** (renamed to `_o.dll` or `.of`) via `GetModuleFileNameA(g_our_dll)` to find our own directory
2. **Forwards 650+ exports** via MASM x64 `jmp QWORD PTR [g_pfn_N]` trampolines (resolved via GetProcAddress in DllMain)
3. **Intercepts key functions** in C code:

#### Intercepted Functions

| Function | What We Do |
|----------|-----------|
| `EOS_Platform_Create` | Call real function, save platform handle |
| `EOS_Platform_Tick` | Forward to real SDK |
| `EOS_Connect_Login` | If DeviceIdAuth=1: fake DeviceId login success via callback |
| `EOS_Connect_CreateDeviceId` | Fake success callback |
| `EOS_Connect_CreateUser` | Fake success callback |
| `EOS_Connect_GetLoggedInUsersCount` | Return 1 |
| `EOS_Connect_GetLoggedInUserByIndex` | Return fake ProductUserId |
| `EOS_Connect_GetLoginStatus` | Return LoggedIn (1) |
| `EOS_Auth_Login` | Fake success callback |
| `EOS_Auth_GetLoginStatus` | Return LoggedIn (1) |
| `EOS_Auth_GetLoggedInAccountsCount` | Return 1 |

#### How Connect_Login Bypass Works

```c
// Instead of sending Steam ticket to Epic:
// 1. Skip real EOS_Connect_Login entirely
// 2. Create a fake ProductUserId
// 3. Fire the CompletionDelegate callback with:
//    - ResultCode = EOS_Success (0)
//    - LocalUserId = our fake ID
// The game thinks login succeeded
```

#### Build System

- **Builder**: `build_eos_proxy.py`
- **Output**: `EOSSDK-Win64-Shipping.dll` (~248KB)
- **Architecture**: x64 only (EOS SDK is always x64)
- **Exports**: 691 (superset of Bread&Fred 672 + Bodycam 679)
- **Config**: Reads `[EOSAuthWrapper] DeviceIdAuth=1` from `OnlineFix.ini`

#### Deployment

1. Find `EOSSDK-Win64-Shipping.dll` in game directory (varies by engine):
   - Unity: `GameName_Data/Plugins/x86_64/`
   - Unreal Engine: `Engine/Binaries/Win64/`
   - Root: game directory
2. Rename original to `EOSSDK-Win64-Shipping_o.dll`
3. Copy our proxy as `EOSSDK-Win64-Shipping.dll`
4. Add `[EOSAuthWrapper] DeviceIdAuth=1` to `OnlineFix.ini`

#### Games Using EOS

| Game | Engine | EOS Location | Status |
|------|--------|-------------|--------|
| Bread & Fred | Unity | `Bread&Fred_Data/Plugins/x86_64/` | WORKING |
| Bodycam | Unreal Engine 5 | `Engine/Binaries/Win64/` | PARTIAL (needs EAC bypass too) |

---

## EAC (Easy Anti-Cheat)

### The Problem

EAC games use a bootstrapper/launcher that initializes the anti-cheat before starting the game:

```
Steam → EasyAntiCheat_EOS_Setup.exe → initializes EAC → launches game EXE
```

When we bypass the launcher (to avoid EAC checking our modified DLLs), the game detects EAC wasn't initialized:

1. Game calls `EOS_Platform_GetAntiCheatClientInterface` → returns NULL (not initialized)
2. Game sees NULL → shows "Failed to initialize Easy Anti-Cheat"
3. Game refuses to continue

### The Solution: Two-Part Bypass

#### Part 1: EAC-Bypass Launcher

Replace the game's launcher (`Bodycam.exe`) with a simple exe that:
- Reads `launch_data.of` for the path to the real game EXE
- Calls `CreateProcessW` to start the game directly
- **Does NOT initialize EAC** — that's the whole point

```
Original: Steam → Bodycam.exe (3.9MB, initializes EAC) → game
Patched:  Steam → Bodycam.exe (327KB, our launcher) → game (no EAC)
```

The original launcher is backed up as `Bodycam.of`.

#### Part 2: EOS SDK Proxy AntiCheat Stubs

Our EOS proxy intercepts ALL AntiCheat-related functions:

| Function | What We Return |
|----------|---------------|
| `EOS_Platform_GetAntiCheatClientInterface` | **Fake non-NULL handle** (critical!) |
| `EOS_Platform_GetAntiCheatServerInterface` | Fake non-NULL handle |
| `EOS_AntiCheatClient_BeginSession` | `EOS_Success` |
| `EOS_AntiCheatClient_EndSession` | `EOS_Success` |
| `EOS_AntiCheatClient_PollStatus` | `EOS_Success`, status=0 |
| `EOS_AntiCheatClient_AddExternalIntegrityCatalog` | `EOS_Success` |
| `EOS_AntiCheatClient_ProtectMessage` | `EOS_Success` |
| `EOS_AntiCheatClient_UnprotectMessage` | `EOS_Success` |
| `EOS_AntiCheatClient_RegisterPeer` | `EOS_Success` |
| `EOS_AntiCheatClient_UnregisterPeer` | `EOS_Success` |
| `EOS_AntiCheatClient_ReceiveMessageFromPeer` | `EOS_Success` |
| `EOS_AntiCheatClient_ReceiveMessageFromServer` | `EOS_Success` |
| All `AddNotify*` functions | Return fake notification ID |
| All `RemoveNotify*` functions | No-op |
| `EOS_AntiCheatClient_GetModuleBuildId` | Return 0 |
| `EOS_AntiCheatClient_Reserved01/02` | `EOS_Success` |

**The critical function is `EOS_Platform_GetAntiCheatClientInterface`** — if this returns NULL, the game knows EAC wasn't initialized. By returning a fake non-NULL handle, the game proceeds to call the other AntiCheat functions, which all return success.

#### How Games Check EAC

```
UE5 game startup:
  1. FEasyAntiCheatModule::Initialize()
  2. EOS_Platform_GetAntiCheatClientInterface(platform) → handle
  3. if (handle == NULL) → "Failed to initialize Easy Anti-Cheat" error
  4. EOS_AntiCheatClient_BeginSession(handle, options)
  5. if (result != EOS_Success) → error
  6. Game proceeds normally
```

#### EAC File Structure

```
GameRoot/
├── EasyAntiCheat/
│   ├── EasyAntiCheat_EOS_Setup.exe  (EAC bootstrapper)
│   ├── Settings.json                 (product/sandbox/deployment IDs)
│   ├── SplashScreen.png
│   └── Certificates/
├── Bodycam.exe                       (original launcher → Bodycam.of)
├── Bodycam.exe                       (OUR bypass launcher, 327KB)
└── launch_data.of                    (path to game exe)
```

---

## EOS + EAC Combined

Some games (like Bodycam) use BOTH EOS for authentication AND EAC for anti-cheat. These need the full treatment:

### Full Deployment for EOS + EAC Games

```
GameRoot/
├── Bodycam.exe              ← EAC-bypass launcher (327KB)
├── Bodycam.of               ← Original launcher backup (3.9MB)
├── launch_data.of           ← "Bodycam\Binaries\Win64\Bodycam-Win64-Shipping.exe"
│
├── Engine/Binaries/Win64/
│   ├── EOSSDK-Win64-Shipping.dll      ← Our EOS proxy (248KB)
│   └── EOSSDK-Win64-Shipping_o.dll    ← Original EOS SDK backup (19MB)
│
├── Bodycam/Binaries/Win64/
│   ├── Bodycam-Win64-Shipping.exe     ← Real game EXE (untouched)
│   ├── winmm.dll                      ← Our proxy loader
│   ├── OnlineFix64.dll                ← Our hook DLL
│   ├── SteamOverlay64.dll             ← Our overlay
│   ├── dlllist.txt                    ← "SteamOverlay64.dll\nOnlineFix64.dll"
│   ├── OnlineFix.ini                  ← Config (RealAppId, FakeAppId, EOSAuthWrapper)
│   ├── steam_appid.txt                ← "480"
│   └── steam_api64.dll                ← Copy of real Valve SDK (for OnlineFix to find)
│
└── Bodycam/Plugins/SteamCorePro/.../
    └── steam_api64.dll                ← Real Valve SDK (game loads from here)
```

### Load Order

```
1. Our launcher starts game EXE directly (no EAC)
2. Game EXE loads winmm.dll (import) → loads OnlineFix64.dll + SteamOverlay64.dll
3. OnlineFix64.dll hooks LoadLibrary, GetProcAddress, finds steam_api64.dll
4. Game's UE plugin system loads EOSSDK-Win64-Shipping.dll (our proxy)
5. Our EOS proxy loads original SDK, stubs AntiCheat, intercepts auth
6. Game calls EOS_Platform_GetAntiCheatClientInterface → gets fake handle → OK
7. Game calls EOS_Connect_Login → DeviceId auth → OK
8. Game calls SteamAPI functions → OnlineFix hooks → Spacewar trick → OK
```

### Games vs Bypass Requirements

| Game | EOS | EAC | Hook Mode | EOS Proxy | EAC Launcher | Steam API Copy |
|------|-----|-----|-----------|-----------|-------------|----------------|
| Bread & Fred | Yes | No | Yes (winmm) | Yes | No | No (Unity path) |
| Bodycam | Yes | Yes | Yes (winmm) | Yes | Yes | Yes (UE deep path) |
| Teardown | No | No | Yes (winmm) | No | No | No |
| How to Fish | No | No | Yes (winmm) | No | No | No |
| Terraria | No | No | Yes (proxy) | No | No | No |

---

## PlayFab (Microsoft)

### Status: NOT YET IMPLEMENTED

### The Problem

PlayFab is Microsoft's backend for multiplayer, leaderboards, and player data. Games like Raft and Valheim use it.

PlayFab authenticates via Steam session tickets:
1. Game gets Steam session ticket (from steam_api64.dll)
2. Sends ticket to PlayFab's `LoginWithSteam` API
3. PlayFab verifies ticket with Valve
4. Valve sees AppID 480 → PlayFab may accept or reject depending on configuration

### Potential Solution: PlayFab SDK Proxy

Similar to EOS proxy approach:
1. Find PlayFab DLL (varies: `PlayFabClientSDK.dll`, linked statically, or HTTP API calls)
2. Intercept `LoginWithSteam` → replace with `LoginWithCustomID` (anonymous)
3. Or intercept HTTP calls to `playfabapi.com` and modify the auth request

### Challenges

- PlayFab SDK is often statically linked (no separate DLL to proxy)
- May use HTTP REST API directly (need to hook HTTP calls)
- Each game's integration is different

### Games Using PlayFab

| Game | Status |
|------|--------|
| Raft | INCOMPATIBLE (needs PlayFab bypass) |
| Valheim | INCOMPATIBLE (needs PlayFab bypass) |

---

## GDK (Microsoft Game Development Kit)

### Status: NOT YET IMPLEMENTED

### The Problem

GDK (formerly Xbox Live SDK) is used by some games for Xbox/PC cross-play authentication. Games using GDK have Xbox-integrated multiplayer.

Similar to PlayFab, GDK verifies Steam identity and may reject Spacewar.

### Potential Solution

- Hook `XGameRuntimeInitialize` and related functions
- Fake Xbox Live authentication
- Or use anonymous/device-based auth if supported

---

## Photon

### Status: NOT YET IMPLEMENTED  

### The Problem

Photon is a third-party networking/matchmaking service (Exit Games). Used by some Unity games for real-time multiplayer.

Photon typically doesn't verify Steam tickets — it has its own auth. But some games tie Photon auth to Steam identity.

### Potential Solution

- If Photon uses its own auth: may work without changes
- If tied to Steam: hook Photon SDK's auth functions
- Photon usually operates as a Unity plugin: `Photon3Unity3D.dll`

### Configuration

OnlineFix.ini has `PhotonIntegration=false` — when true, enables Photon-specific hooks.

---

## Game Registry

### Working Games

| Game | Third-Party | Bypass Method | Notes |
|------|------------|--------------|-------|
| Teardown | None | Hook mode (winmm) | Clean Steam game |
| How to Fish | None | Hook mode (winmm) | Unity, Steamstub DRM (auto-unpack) |
| Terraria | None | Proxy mode | .NET game, x86 |
| Necesse | None | Hook mode | P2P LAN + Spacewar invites |
| Gamble With Your Friends | None | Hook mode | Spacewar invites |
| Bread & Fred | EOS | Hook + EOS proxy | Unity, DeviceId auth bypass |

### Partially Working

| Game | Third-Party | Issue | What Works |
|------|------------|-------|-----------|
| Bodycam | EOS + EAC | Steam connection check + anti-cheat verify | Launches, renders, Steam overlay works |

### Incompatible (Need Future Work)

| Game | Third-Party | What's Needed |
|------|------------|--------------|
| Raft | PlayFab | PlayFab auth bypass |
| Valheim | PlayFab | PlayFab auth bypass |
| Defilade | Unknown | Investigation needed |

---

## Known Issues

### Bodycam-Specific

1. **"Could not verify anti-cheat status"**: Our EAC stubs return success but the game may verify EAC status through a deeper check (callback-based verification or server-side check)
2. **"Connection to Steam FAILED"**: OnlineFix log shows `SKIPPED BIsSubscribed (function too small for 14-byte hook)` — the game's SteamCorePro plugin calls `BIsSubscribed()` which returns false because we can't hook it (function is <14 bytes)
3. **Small function hooking**: x64 inline hooks need 14 bytes (`mov rax, addr; jmp rax`). Some steam_api64.dll functions are tiny stubs (<14 bytes). Possible fixes:
   - Use shorter 5-byte `jmp rel32` hooks (limited range)
   - Use INT3 breakpoint hooks (1 byte)
   - Replace the entire steam_api64.dll instead of hooking (Goldberg approach)

### General EOS Issues

1. **Different EOS SDK versions**: Games ship different SDK versions with different export counts. Our proxy uses a merged 691-export superset. Missing exports get NULL function pointers (safe — game won't call functions not in its SDK version).
2. **EOS callbacks are complex**: Some EOS functions use async callbacks with specific struct layouts. Our fake callbacks may not match what the game expects for all functions.

---

## Architecture Notes

### Why MASM Trampolines (Not .def Forwarding)

Initial approach used `.def` module forwarding:
```
EOS_Func=EOSSDK-Win64-Shipping_o.EOS_Func
```

This failed because hyphens in `EOSSDK-Win64-Shipping_o` confused the MSVC linker → produced 0-byte DLL.

Solution: MASM x64 assembly with jmp trampolines:
```asm
g_pfn_42 QWORD 0          ; resolved via GetProcAddress in DllMain
EOS_Func PROC
    jmp QWORD PTR [g_pfn_42]
EOS_Func ENDP
```

### Why Not __declspec(naked) or Inline ASM

MSVC x64 doesn't support `__declspec(naked)` or inline assembly. The only way to write raw assembly on x64 is a separate `.asm` file compiled with `ml64.exe`.

### Finding the Original SDK

The proxy needs to find and load the original SDK. Search order:
1. DLL's own directory (via `GetModuleFileNameA(g_our_dll)` saved from DllMain hInst)
2. Game EXE directory
3. Unity path: `Plugins/x86_64/`
4. UE path: `Engine/Binaries/Win64/`

Checks both `_o.dll` and `.of` filename conventions.
