# Custom Steam Emulator Architecture

## Overview

`build_custom_emu.py` is a Python code generator that produces a complete `steam_api64.dll` replacement. It generates ~530KB of C source code implementing all Steam interfaces, which MSVC compiles into a 305KB DLL with 1337 exports.

## Code Generation

The generator uses Python f-strings to produce C code, with architecture-conditional sections (`is_x64` flag controls x64 vs x86 paths). The generated code includes:

- Interface vtables (ISteamUser, ISteamFriends, ISteamApps, ISteamMatchmaking, ISteamNetworking, ISteamUserStats, ISteamRemoteStorage, ISteamUGC, ISteamInput, ISteamClient, ISteamNetworkingSockets, ISteamNetworkingUtils, ISteamNetworkingMessages, ISteamAppTicket, ISteamGameServer, ISteamInventory, ISteamHTTP, etc.)
- 1337 exports via stristr name matching (smart stubs for unimplemented exports)
- Callback system (regular + ManualDispatch)
- Auth ticket generation
- WinHTTP and Curl hooking
- Mono JIT patching
- Relay DLL integration

## Export Matching

Real `steam_api64.dll` exports 1337 functions. Our emulator implements ~188 as full functions (the main API surface). The remaining ~1149 are auto-generated smart stubs based on name analysis (e.g., functions containing "GetResult" return a valid handle, "IsValid" returns true, etc.).

## Steam IPC Connection

The emulator connects to the real Steam client for overlay and P2P networking:

1. Loads `steam_api64_valve.dll` (renamed real Valve DLL) or `steamclient64.dll` from Steam install
2. Calls `CreateInterface("SteamClient021")` to get ISteamClient
3. Calls `CreateSteamPipe()` + `ConnectToGlobalUser()` for IPC
4. Gets real interfaces: ISteamUser (persona name, SteamID), ISteamFriends (overlay), ISteamNetworking (P2P)
5. Registers as AppID 480 (Spacewar) so Steam overlay shows Spacewar

## Callback System

Two callback paths:

### Regular Callbacks (SteamAPI_RunCallbacks)
- Games register callbacks via `SteamAPI_RegisterCallback(pCallback, iCallback)`
- Our emulator maintains a callback array (`g_callbacks[]`)
- `SteamAPI_RunCallbacks()` dispatches queued callbacks to registered handlers
- Also forwards to Valve DLL's RunCallbacks for real Steam events

### ManualDispatch Callbacks
- Used by Steamworks.NET / .NET games
- `SteamAPI_ManualDispatch_RunFrame(pipe)` → queues callbacks
- `SteamAPI_ManualDispatch_GetNextCallback(pipe, &msg)` → retrieves next
- `SteamAPI_ManualDispatch_FreeLastCallback(pipe)` → frees

## Auth Ticket Generation

Generates fake auth tickets that pass common validation:

```
Offset 0x00: Ticket length (4 bytes)
Offset 0x04: RealAppId (4 bytes)
Offset 0x08: SteamID (8 bytes)
Offset 0x10: Timestamp (4 bytes)
Offset 0x14: Token data (zeros)
```

Games that validate tickets server-side (Facepunch, EAC) will reject these.

## WinHTTP Hooking

For C++ games using WinHTTP for backend auth (PlayFab QoS queries, etc.):

1. Hooks 6 WinHTTP functions: Connect, OpenRequest, SendRequest, ReceiveResponse, ReadData, QueryDataAvailable
2. Uses unhook-call-rehook method: save original bytes → restore to call real function → re-patch
3. Detects auth servers (playfab, photon, exitgames, etc.) and auth paths (LoginWithSteam, authenticate, etc.)
4. Returns fake success JSON responses for intercepted auth requests

## Mono JIT Patching

For Unity Mono games where auth goes through C# HttpWebRequest (not WinHTTP):

### PlayFab Bypass (Valheim)
1. Background thread detects `mono-2.0-bdwgc.dll` loaded
2. Resolves Mono embedding API (mono_get_root_domain, mono_compile_method, etc.)
3. Opens "PlayFab" assembly, finds `PlayFabClientAPI.LoginWithSteam`
4. JIT-compiles to get native address
5. Patches with 14-byte absolute JMP (`mov rax, addr; jmp rax`) to our replacement
6. Replacement creates `LoginWithCustomIDRequest` with SteamID as CustomId
7. Calls `LoginWithCustomID` instead — bypasses Steam ticket validation

### Photon Bypass (REPO, PlateUp)
1. Same Mono detection and API resolution
2. Finds `Photon.Realtime.AuthenticationValues.set_AuthType` via assembly_foreach
3. JIT-compiles the setter method
4. Patches first 2 bytes with `xor edx, edx` (forces value = 0 = CustomAuthenticationType.None)
5. Original setter body runs with value=0, forcing anonymous auth

## Relay Integration

All 10 RelayClient DLL exports are loaded and wired:

| Export | Wired Into |
|--------|-----------|
| relay_pump | SteamAPI_RunCallbacks |
| relay_send_p2p | ISteamNetworking::SendP2PPacket (fallback) |
| relay_recv_p2p | ISteamNetworking::ReadP2PPacket (fallback) |
| relay_p2p_available | ISteamNetworking::IsP2PPacketAvailable (fallback) |
| relay_is_connected | Networking status checks |
| relay_get_steam_id | Remote player identification |
| relay_send_control | Lobby control messages |
| relay_recv_control | Lobby control messages |

Path resolution checks both DLL directory and exe directory (for Unity games where DLL is in `Plugins/x86_64/` but relay DLL is in game root).

## Configuration

Reads `OnlineFix.ini` from the DLL's directory:

```ini
[Main]
RealAppId=GAME_APPID    ; Real Steam AppID for auth/validation
FakeAppId=480            ; Spacewar (for overlay/MP invites)
Language=english
SteamId=...              ; Override SteamID (default: from Steam client)

[Relay]
Server=127.0.0.1
Port=1337
Enabled=1

[DLC]
; AppID list for BIsDlcInstalled

[Misc]
DisableLLHooks=0         ; UE4 games need 1 to avoid GameOverlayRenderer64 crash
PhotonIntegration=0
ForceProxy=0
```
