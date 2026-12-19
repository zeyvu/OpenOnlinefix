# OnlineFix Patch Builder — Technical Reference

> Full documentation of the reconstructed Steam patch system.
> Last updated: 2026-12-19

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [Modes of Operation](#2-modes-of-operation)
3. [DLL Components](#3-dll-components)
4. [Detection System](#4-detection-system)
5. [Build Pipeline](#5-build-pipeline)
6. [Deploy Pipeline](#6-deploy-pipeline)
7. [DRM Bypass (StubDRM)](#7-drm-bypass-stubdrm)
8. [Steam API Hooking (OnlineFix)](#8-steam-api-hooking-onlinefix)
9. [Steam API Proxy](#9-steam-api-proxy)
10. [Relay Multiplayer](#10-relay-multiplayer)
11. [Architecture Support (x86/x64)](#11-architecture-support-x86x64)
12. [Known Issues & Edge Cases](#12-known-issues--edge-cases)
13. [Tools & Dependencies](#13-tools--dependencies)
14. [File Reference](#14-file-reference)
15. [Game Compatibility Matrix](#15-game-compatibility-matrix)

---

## 1. System Overview

The OnlineFix Patch Builder reconstructs the OnlineFix Steam patching system. It allows games to run with Steam multiplayer features (friends, lobby, overlay) by intercepting Steam API calls and redirecting them through the real Steam client under a different AppID (Spacewar, 480).

**Core principle**: The game runs as Spacewar (AppID 480) on Steam, but our DLLs intercept `ISteamApps::GetAppId()` and similar calls to return the game's real AppID. This lets Steam handle networking, friends, and overlay while the game thinks it's running legitimately.

**Relay multiplayer**: For public lobby discovery, a custom relay server filters lobbies by real AppID (since all patched games share Spacewar's lobbies). Players discover each other via relay, then join the host's real Steam lobby for native P2P networking.

### How it reaches the game

```
Hook Mode:                              Proxy Mode:
  Game.exe                                Game.exe
    └─ imports winmm.dll (our proxy)        └─ imports steam_api64.dll (our proxy)
         └─ DllMain reads dlllist.txt            └─ PE import table has:
              └─ LoadLibrary:                         ├─ OnlineFix64.dll
                   ├─ SteamOverlay64.dll               ├─ StubDRM64.dll (if DRM)
                   ├─ OnlineFix64.dll                  └─ forwards calls to steam_api64_o.dll
                   ├─ RelayClient64.dll
                   └─ StubDRM64.dll (if DRM)
```

---

## 2. Modes of Operation

### Hook Mode (real Steam)
- **Injection**: `winmm.dll` proxy in game directory
- **How it works**: Our `winmm.dll` replaces the system one. Windows loads it because it's in the game directory (DLL search order). Its `DllMain` reads `dlllist.txt` and `LoadLibrary`s each DLL listed.
- **When to use**: Game imports `winmm.dll` directly OR indirectly (most games via DirectSound/Unity)
- **Steam API**: The real `steam_api64.dll` is untouched. OnlineFix hooks `GetProcAddress` to intercept Steam API function resolution at runtime.
- **Requires**: Steam running, game launched through Steam (or with `steam_appid.txt`)

### Proxy Mode (real Steam)
- **Injection**: Our DLL replaces `steam_api64.dll` (or `steam_api.dll` for x86)
- **How it works**: Our proxy DLL exports all 1000+ Steam API functions. Each export is a `jmp` stub to the real DLL (renamed to `steam_api64_o.dll`). The proxy's PE import table includes `OnlineFix64.dll` and `StubDRM64.dll` as fake imports.
- **When to use**: Game has Steamstub DRM, or game is .NET (doesn't load `winmm.dll`), or hook mode fails
- **Requires**: Steam running

### Emulator Mode (no Steam, LAN)
- **Injection**: Same as hook mode but loads GBE (Goldberg Steam Emulator) instead
- **How it works**: GBE replaces Steam entirely. No Steam client needed. LAN multiplayer only.
- **Requires**: Nothing (fully offline)

---

## 3. DLL Components

### winmm.dll — Hook Injector
- **Source**: `build_winmm_proxy.py`
- **Purpose**: Proxy for the system `winmm.dll`. Forwards all winmm functions to the real DLL.
- **DllMain**: Writes `steam_appid.txt`, reads `dlllist.txt`, `LoadLibrary`s each DLL listed.

### steam_api64.dll — Steam API Proxy
- **Source**: `build_steamapi_proxy.py`
- **Purpose**: Drop-in replacement for the game's Steam API DLL (proxy mode only).
- **PE import trick**: Import table includes fake imports for OnlineFix64.dll and StubDRM64.dll so Windows loads them automatically.

### OnlineFix64.dll — Steam API Interceptor
- **Source**: `build_onlinefix.py`
- **Purpose**: The core patching DLL. Hooks Steam API functions, manages relay integration, provides multiplayer support.
- See [Section 8](#8-steam-api-hooking-onlinefix) for full details.

### RelayClient64.dll — Relay Network Client
- **Source**: `build_relay_client.py`
- **Purpose**: Connects to the relay server over TCP, handles registration, heartbeats, lobby queries, and game data forwarding.
- See [Section 10](#10-relay-multiplayer) for details.

### SteamOverlay64.dll — Overlay Marker
- **Source**: `build_overlay.py`
- **Purpose**: Placeholder DLL that signals to the Steam overlay that our patch is active.

### StubDRM64.dll — Steamstub DRM Bypass
- **Source**: `build_stubdrm.py`
- **Purpose**: Bypasses Steamstub DRM by proactively decrypting `.text` section.
- See [Section 7](#7-drm-bypass-stubdrm) for details.

---

## 4. Detection System

The GUI auto-detects game configuration when you browse to a game directory.

### Detection flow (`_full_detect` in gui.py)

```
1. Find game EXE (largest .exe, skip installers)
2. detect_pe_arch(exe) → x86 or x64
3. detect_pe_imports(exe) → list of imported DLLs
4. detect_has_bind_section(exe) → Steamstub DRM check
5. detect_injection_method(exe) → hook or proxy
6. Background: search_steam_appid(game_name) → real AppID
7. Background: run_steamless(exe) → OEP + text_section.bin
```

### Injection method detection

Priority order:
1. **has_steam AND has_steamstub** → proxy (DRM games need proxy)
2. **is_dotnet AND has_steam** → proxy (.NET games)
3. **imports_winmm** → hook (guaranteed to work)
4. **has_steam** → hook (winmm.dll loaded indirectly by most games)
5. **default** → hook

---

## 5. Build Pipeline

Each DLL is compiled from generated C source code using MSVC (`cl.exe`).

### Build flow

```
Python script generates C source code
  → Writes .c file + .def file to build/ directory
  → Calls cl.exe: cl /LD /Fe:DLL source.c /link /DEF:exports.def
  → Verifies output DLL
```

### Compiler: MSVC

Auto-detected from Visual Studio install paths. Requires Visual Studio 2022+ Build Tools with C++ workload.

---

## 6. Deploy Pipeline

### Hook mode deploy

```
game_dir/
  winmm.dll              ← our proxy (loads other DLLs)
  winmm_o.dll            ← backup of system winmm.dll
  SteamOverlay64.dll     ← overlay marker
  OnlineFix64.dll        ← Steam API interceptor + relay hooks
  RelayClient64.dll      ← relay network client
  StubDRM64.dll          ← DRM bypass (if Steamstub detected)
  text_section.bin       ← decrypted .text section (if DRM)
  dlllist.txt            ← list of DLLs for winmm to load
  OnlineFix.ini          ← config (AppIDs, relay settings)
  steam_appid.txt        ← "480" (Spacewar)
```

### Proxy mode deploy

```
game_dir/
  steam_api64.dll        ← our proxy (replaces original)
  steam_api64_o.dll      ← backup of original
  SteamOverlay64.dll
  OnlineFix64.dll        ← loaded via PE import in proxy
  RelayClient64.dll      ← loaded via dlllist.txt or PE import
  OnlineFix.ini
  steam_appid.txt
```

---

## 7. DRM Bypass (StubDRM)

### What is Steamstub DRM

Steamstub is Valve's basic DRM protection:
- Adds a `.bind` section to the game EXE
- Encrypts the `.text` section (game code)
- Sets the PE entry point to code in `.bind`
- At runtime, `.bind` contacts Steam to verify ownership, then decrypts `.text`

### Our bypass: Proactive decryption

StubDRM64.dll runs in `DllMain` (before the game's entry point):
1. `GetModuleHandle(NULL)` → get game EXE base address
2. Read `text_section.bin` from game directory
3. `VirtualProtect` .text to `PAGE_EXECUTE_READWRITE`
4. `memcpy` decrypted bytes over `.text`
5. Restore protection, `FlushInstructionCache`
6. Patch entry point with `jmp` to real OEP

---

## 8. Steam API Hooking (OnlineFix)

### Hooking Mechanisms

OnlineFix uses multiple hooking techniques, chosen based on what's possible for each target:

#### 1. GetProcAddress Hook (Primary)

The main interception mechanism. Hooks `GetProcAddress` in `kernel32.dll` using an **executable trampoline** for zero overhead on non-Steam calls:

```
1. Allocate executable memory
2. Copy first 18 bytes of real GetProcAddress to trampoline
3. Append absolute JMP back to GetProcAddress+18
4. Write 14-byte absolute JMP from GetProcAddress to our hook
5. Our hook checks if the call is for steam_api64.dll
   → Yes: redirect to our function
   → No: call trampoline (zero overhead)
```

**GPA redirects** cover all Steam API functions we need to intercept:
- All 17 ISteamMatchmaking flat API functions
- SteamAPI_Init, SteamAPI_RunCallbacks
- ManualDispatch functions (RunFrame, GetNextCallback, GetAPICallResult, FreeLastCallback)
- ISteamUser, ISteamFriends, ISteamApps, ISteamUtils functions
- ISteamNetworking P2P functions

#### 2. Inline Hooking (14-byte absolute JMP)

For functions that need to be intercepted before GPA is ready:

**x64**: `mov rax, addr; jmp rax` (14 bytes: `48 B8 xx xx xx xx xx xx xx xx FF E0 90 90`)
**x86**: `push addr; ret` (6 bytes: `68 xx xx xx xx C3`)

Uses `fn_size_ok(fn, N)` to verify the function has N bytes before the first `0xCC` (int3 padding).

#### 3. 5-byte Short JMP Hook

For functions too small for 14-byte hooks (like `SteamAPI_Init` which is only 7 bytes):

```
1. alloc_near(target, size) — allocate executable memory within ±2GB
2. Write relay: absolute JMP to our hook function
3. Write trampoline: copy original bytes + JMP back to original+N
4. Fix up E9 rel32 instructions in trampoline (relative offsets change)
5. Write 5-byte E9 rel32 JMP from target to relay
```

#### 4. Vtable Hooking

For Steam interfaces where flat API functions are unavailable or too small. Replaces function pointers in the C++ vtable:

**Currently vtable-hooked interfaces**:
- **ISteamMatchmaking** (17 hooks): CreateLobby, JoinLobby, LeaveLobby, GetLobbyByIndex, GetLobbyData, SetLobbyData, GetLobbyOwner, GetNumLobbyMembers, GetLobbyMemberByIndex, RequestLobbyList, RequestLobbyData, GetLobbyDataCount, GetLobbyDataByIndex, InviteUserToLobby, GetLobbyMemberLimit, SetLobbyType, SetLobbyJoinable
- **ISteamNetworking** (6 hooks): SendP2PPacket, IsP2PPacketAvailable, ReadP2PPacket, AcceptP2PSessionWithUser, GetP2PSessionState, AllowP2PPacketRelay
- **ISteamUser** (1 hook): BLoggedOn → always returns true
- **ISteamFriends** (1 hook): GetPersonaState → always returns Online
- **ISteamUtils** (3 hooks): GetAppID → returns real AppID, IsAPICallCompleted, GetAPICallResult
- **ISteamApps** (2 hooks): BIsSubscribed, BIsSubscribedApp → always true

### MSVC x64 ABI: Hidden Return Parameter

**Critical**: On MSVC x64, functions returning structs with constructors (like `CSteamID`) use a **hidden return parameter**:

```
Normal call:   RCX=this, RDX=first_param
Hidden return: RCX=this, RDX=&return_value, R8=first_param
```

Affected functions (vtable versions receive hidden `ret_ptr`, flat API versions return in RAX):
- `GetLobbyByIndex` — vtable: `(self, ret_ptr, iLobby)`, flat: `(self, iLobby) → uint64`
- `GetLobbyMemberByIndex` — vtable: `(self, ret_ptr, lobby, iMember)`, flat: `(self, lobby, iMember) → uint64`
- `GetLobbyOwner` — vtable: `(self, ret_ptr, lobby)`, flat: `(self, lobby) → uint64`

**Note**: CSteamID as a *parameter* (not return value) is passed by value as uint64 in registers. Only *return values* use the hidden pointer.

### SteamAPI_Init Re-hooking

`steamclient64.dll` performs integrity checks that **remove** inline hooks from `steam_api64.dll` after initialization. Solution: hook `SteamAPI_Init` and re-install all inline hooks after it returns:

```
hooked_SteamAPI_Init():
  1. Call real SteamAPI_Init via trampoline
  2. Re-install all 6 inline hooks (they may have been removed)
  3. Patch ISteamClient vtable (GetISteamUser, GetISteamFriends, GetISteamNetworking)
  4. Resolve real SteamID via flat API
  5. Send real SteamID to relay server
  6. Return result
```

### ManualDispatch Callback System

Modern Steamworks.NET (especially Unity IL2CPP) uses ManualDispatch instead of `SteamAPI_RunCallbacks`:

```
Game loop:
  SteamAPI_ManualDispatch_RunFrame(pipe)
  while SteamAPI_ManualDispatch_GetNextCallback(pipe, &msg):
    if msg.iCallback == 703 (SteamAPICallCompleted):
      SteamAPI_ManualDispatch_GetAPICallResult(pipe, call, buf, size, expected, &failed)
    SteamAPI_ManualDispatch_FreeLastCallback(pipe)
```

OnlineFix hooks all four functions to inject fake callbacks for relay lobbies:
- **RunFrame**: Also calls `relay_pump()` and `process_relay_control()`
- **GetNextCallback**: Injects `SteamAPICallCompleted_t` for pending fake calls
- **GetAPICallResult**: Delivers `LobbyMatchList_t`, `LobbyEnter_t`, `LobbyCreated_t` from fake calls
- **FreeLastCallback**: Skips real call when freeing an injected callback

### Real SteamID Resolution

Must use the flat API with the ISteamUser pointer:
```c
SteamAPI_ISteamUser_GetSteamID(ISteamUser* self) → CSteamID (as uint64)
```
The vtable version has ABI issues (hidden return parameter for CSteamID). The ISteamUser pointer is obtained from `GetISteamUser` during `SteamAPI_Init` hooking.

### Rich Presence

After creating a relay lobby, OnlineFix sets:
```
SetRichPresence("connect", "+relay_lobby <id>")
SetRichPresence("status", "In Lobby")
```
This enables the "Join Game" button on Steam friends list.

---

## 9. Steam API Proxy

### Export forwarding

The proxy DLL exports every function from `steam_api64.dll` (1000+). Most are pure assembly stubs:

```asm
jmp qword ptr [rip + offset]    ; FF 25 xx xx xx xx
```

A subset of exports (`ALL_HOOKABLE` set) are wrapped with C functions that OnlineFix can intercept.

### PE import patching

The proxy DLL's import table includes fake imports for OnlineFix64.dll and StubDRM64.dll to trigger auto-loading by the Windows PE loader.

---

## 10. Relay Multiplayer

### Architecture

```
┌──────────────────┐          TCP :1337          ┌──────────────────┐
│   Game Process   │◄───────────────────────────►│   Relay Server   │
│                  │                              │ (relay_server.py)│
│  OnlineFix64.dll │   register / heartbeat       │                  │
│  RelayClient64   │   lobby create/list/join      │  Rooms by AppID  │
│    .dll          │   game data relay (fallback)  │  Lobby system    │
└──────────────────┘                              │  Player tracking │
                                                  └──────────────────┘
```

### How Multiplayer Works (Real Lobby Join)

1. **Host creates lobby**: Game calls `CreateLobby()` → real Steam lobby created → OnlineFix mirrors it to relay server with the real lobby CSteamID (`_real_lid`)
2. **Client browses lobbies**: Game calls `RequestLobbyList()` → OnlineFix queries relay server → relay returns lobbies filtered by real AppID (not Spacewar) → fake `LobbyMatchList_t` callback delivered
3. **Client joins**: Game calls `JoinLobby(fake_id)` → OnlineFix looks up the relay lobby, finds `real_lobby_id` → calls **real** Steam `JoinLobby(real_lobby_id)` → game joins the host's actual Steam lobby
4. **P2P networking**: Since both players are in the same real Steam lobby, all P2P traffic flows through Steam's native infrastructure (NAT traversal, relay, etc.)

**Key insight**: The relay is used for **discovery only** (finding lobbies by real AppID among all Spacewar lobbies). Actual joining and gameplay go through real Steam APIs.

### Relay Protocol (Wire Format)

Every message over TCP:
```
[4 bytes: payload length (uint32 LE)] [1 byte: type] [payload]
```

| Type | Value | Payload |
|------|-------|---------|
| Control | `0x00` | JSON string (registration, lobbies, heartbeats) |
| Game Data | `0x01` | 8-byte target SteamID (uint64 LE) + raw game packet |

### Control Messages

| Client → Server | Fields | Purpose |
|----------------|--------|---------|
| `register` | `steam_id`, `app_id`, `name` | Register player |
| `set_steam_id` | `steam_id` | Update with real SteamID (after resolution) |
| `lobby_create` | `max_players` | Create relay lobby mirror |
| `lobby_list` | — | List lobbies for your AppID |
| `lobby_join` | `lobby_id` | Join lobby (for tracking) |
| `lobby_leave` | — | Leave current lobby |
| `lobby_data` | `lobby_id`, `key`, `value` | Set lobby metadata (mirrored from Steam) |
| `heartbeat` | — | Keep-alive (every 25s) |

| Server → Client | Fields | Purpose |
|----------------|--------|---------|
| `registered` | `status` | Registration confirmed |
| `lobby_created` | `lobby_id`, `lobby_name` | Lobby created with relay ID |
| `lobby_list` | `lobbies[]` | Lobby list with metadata including `_real_lid` |
| `lobby_joined` | `lobby_id`, `players[]` | Join confirmed with player list |
| `lobby_player_joined` | `steam_id`, `name`, `lobby_id` | Player joined notification |
| `lobby_player_left` | `steam_id`, `name` | Player left notification |

### RelayClient64.dll

Standalone DLL that handles TCP connection to relay server:

**Exported functions** (called by OnlineFix via GetProcAddress):
- `relay_connected()` → returns 1 if connected
- `relay_send_control(json)` → send JSON control message
- `relay_recv_control(buf, size)` → receive next control message
- `relay_send(target_id, data, len, channel)` → send game data
- `relay_recv(channel, &from_id, buf, size, &len)` → receive game data
- `relay_available(channel, &size)` → check if game data available
- `relay_pump()` → tick the network (connect, recv, heartbeat)

**Startup sequence** (loader-lock safe):
1. DllMain: read config, open log — no networking
2. First `relay_pump()` call: WSAStartup, TCP connect, register
3. Subsequent pumps: recv, heartbeat, auto-reconnect

### P2P Fallback

When `g_in_real_lobby == 0` (no real Steam lobby available), P2P hooks route packets through the relay server instead of Steam P2P. When `g_in_real_lobby == 1` (joined a real lobby), all P2P goes through Steam natively.

### Configuration

```ini
[Main]
RealAppId=1167630    ; Game's real Steam AppID
FakeAppId=480        ; Spacewar

[Relay]
Server=127.0.0.1     ; Relay server IP
Port=1337            ; Relay server port
Enabled=1            ; 1 = connect, 0 = disabled
```

---

## 11. Architecture Support (x86/x64)

| Component | x64 | x86 |
|---|---|---|
| winmm.dll | From System32 | From SysWOW64 |
| steam_api DLL | steam_api64.dll | steam_api.dll |
| Suffix | 64 (OnlineFix64.dll) | none (OnlineFix.dll) |
| Inline hook size | 14 bytes (mov rax; jmp rax) | 6 bytes (push; ret) |
| Vtable calling convention | normal | __fastcall (self, edx, ...) |

---

## 12. Known Issues & Edge Cases

### steamclient64.dll integrity checks
Steamclient removes inline hooks from steam_api64.dll after initialization. Fixed by re-installing hooks in `hooked_SteamAPI_Init` after the real init returns.

### SteamAPI_Init too small for 14-byte hook
`SteamAPI_Init` is only 7 bytes (`xor ecx, ecx; jmp rel32`). Uses 5-byte short JMP hook with `alloc_near()` for relay within ±2GB.

### Trampoline relative JMP fixup
When copying function bytes to a trampoline, `E9 rel32` instructions must be converted to absolute JMPs (the relative offset is wrong at the new address).

### Deferred set_steam_id
Real SteamID resolution happens during `SteamAPI_Init` (via `wrapped_GetISteamUser`). If the relay isn't connected yet, the message is deferred via `g_pending_set_steam_id` and sent on the next `process_relay_control` tick.

### GPA reentrancy
The GetProcAddress hook uses `InterlockedExchange(&g_in_gpa, 1)` to prevent reentrancy. Heavy work (vtable patching, relay processing) is rate-limited to every 200ms.

### Stale relay lobbies
Relay server keeps lobbies until heartbeat timeout (60s) or TCP disconnect. Restart the relay server between test sessions to clear stale entries.

### Relay client SteamID crash
`resolve_steam_id` in RelayClient64.dll calls `SteamAPI_ISteamUser_GetSteamID()` without the ISteamUser pointer, causing a crash. Falls back to a pseudo-unique ID. Not critical since OnlineFix sends the real SteamID via `set_steam_id` after initialization.

---

## 13. Tools & Dependencies

| Tool | Location | Purpose |
|---|---|---|
| MSVC (cl.exe) | Visual Studio 2022+ | C compiler for all DLLs |
| Steamless CLI | tools/Steamless/ | Steamstub unpacker |
| pefile | Python package | PE file analysis |
| Python 3.10+ | System | GUI and build scripts |

### Python files

| File | Purpose |
|---|---|
| `gui.py` | Main GUI application |
| `build_onlinefix.py` | OnlineFix DLL (Steam API hooks + relay integration) |
| `build_relay_client.py` | RelayClient DLL (TCP relay connection) |
| `build_steamapi_proxy.py` | Steam API proxy DLL |
| `build_winmm_proxy.py` | winmm.dll proxy (DLL loader) |
| `build_overlay.py` | SteamOverlay placeholder DLL |
| `build_stubdrm.py` | StubDRM DRM bypass DLL |
| `build_all.py` | Build all DLLs at once |
| `relay_server.py` | Custom TCP relay server |

---

## 14. File Reference

### Build artifacts

```
build/
  OnlineFix64.dll / OnlineFix.dll      ← Core hooks + relay integration
  RelayClient64.dll / RelayClient.dll  ← TCP relay client
  winmm_x64.dll / winmm_x86.dll       ← DLL loader proxy
  steamapi_proxy_x64.dll               ← Steam API proxy
  StubDRM64.dll / StubDRM.dll          ← DRM bypass
  SteamOverlay64.dll                   ← Overlay marker
  *.c, *.def                           ← Generated source files
```

### Log files (in game directory)

```
onlinefix.log            ← OnlineFix hook/intercept log
relay_client.log         ← Relay client connection log
winmm_proxy.log          ← winmm proxy loading log
stubdrm.log              ← StubDRM DRM bypass log
```

---

## 15. Game Compatibility Matrix

| Game | Arch | Mode | DRM | Patching Notes |
|------|------|------|-----|---------------|
| Moon Sweepers | x64 | Hook | None | IL2CPP, ManualDispatch, relay multiplayer confirmed |
| Stardew Valley | x64 | Hook | None | Standard hook mode |
| Factorio | x64 | Hook | None | Standard hook mode |
| Teardown | x64 | Hook | Steamstub | PE import patching needed |
| Bread & Fred | x64 | Hook | None | Standard hook mode |
| Terraria | x86 | Proxy | None | .NET game, ManualDispatch callback patching |
| Project Zomboid | x64 | Hook | None | Java game, standard hook mode |
| Raft | x64 | Proxy | None | Unity Mono, StubDRM bypass |
| Valheim | x64 | Hook | None | Unity Mono, DelayFakeAppId timing |

### Patching patterns

- **Standard Hook**: winmm.dll proxy → OnlineFix64.dll → GetProcAddress hook + vtable hooking
- **Proxy Mode**: Replace steam_api64.dll → PE import auto-loads OnlineFix64.dll
- **StubDRM**: Proactive .text decryption + OEP redirect for Steamstub games
- **DelayFakeAppId**: For Unity Mono games that check AppID before hooks are ready. Delays `ISteamApps::GetAppId()` spoofing until Steam is fully initialized.
- **ManualDispatch**: For Steamworks.NET games using `SteamAPI_ManualDispatch_*`. Hooks RunFrame, GetNextCallback, GetAPICallResult, FreeLastCallback.
- **PE Import Patching**: For games that don't naturally import winmm.dll. Adds winmm.dll to the game EXE's import table.
