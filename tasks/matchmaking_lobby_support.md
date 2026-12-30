# Task: ISteamMatchmaking & Lobby AppID Remapping

## Overview
Many multiplayer games fail because ISteamMatchmaking lobby functions run under AppID 480 (Spacewar) instead of the real game AppID. Players can't find each other's lobbies because they're looking in Spacewar's lobby space. This task adds AppID-aware intercepts for all lobby/matchmaking functions.

## Project Context
- Repo: `D:\ooo\decompiled\python_reconstruction`
- Builder: `build_custom_emu.py` generates C + ASM, compiles with MSVC
- C code is a Python f-string in `generate_c_source()`
- Globals: `g_app_id` (480), `g_real_app_id` (real game AppID), `g_valve_dll` (valve DLL handle)
- Pattern: override exports with `__declspec(dllexport)`, resolve valve with `GetProcAddress(g_valve_dll, "name")`
- Existing pattern: see how ISteamUGC workshop functions use `fix_appid()` macro and `UGC_RESOLVE` macro

## The Problem
When a game calls `CreateLobby`, `RequestLobbyList`, etc., these go through the real valve DLL which is running as Spacewar (AppID 480). Steam's matchmaking service routes lobbies by AppID, so:
- Player A creates a lobby → it's a Spacewar lobby
- Player B searches for game lobbies → searches in Spacewar space
- They find random Spacewar lobbies, not each other's game lobbies

The lobby metadata (SetLobbyData with "appid" or game-specific keys) might help, but the fundamental routing is wrong.

## Important Caveat
Unlike Workshop where we just remap the AppID parameter, matchmaking is trickier:
- The Steamworks API's `CreateLobby` doesn't take an AppID — it uses the running app's ID
- `RequestLobbyList` uses filters, not direct AppID params
- The AppID routing happens server-side based on what Steam thinks we're running

**Strategy**: We CAN'T fix the AppID routing (that's determined by SteamAppId env var which must stay 480). But we CAN:
1. Log everything for debugging
2. Add lobby data filters so our patched games find each other
3. Auto-set lobby metadata with the real AppID so games can filter

## Task 1: ISteamMatchmaking Logging Intercepts

Add logging-only intercepts for all key matchmaking functions. These forward to valve but log what's happening:

```c
// Lobby creation - log type and max members
SteamAPI_ISteamMatchmaking_CreateLobby(void* self, int eLobbyType, int cMaxMembers)

// Lobby search - log that it's happening  
SteamAPI_ISteamMatchmaking_RequestLobbyList(void* self)

// Lobby filters - log what filters the game sets
SteamAPI_ISteamMatchmaking_AddRequestLobbyListStringFilter(void* self, const char* pchKeyToMatch, const char* pchValueToMatch, int eComparisonType)
SteamAPI_ISteamMatchmaking_AddRequestLobbyListNumericalFilter(void* self, const char* pchKeyToMatch, int nValueToMatch, int eComparisonType)
SteamAPI_ISteamMatchmaking_AddRequestLobbyListFilterSlotsAvailable(void* self, int nSlotsAvailable)
SteamAPI_ISteamMatchmaking_AddRequestLobbyListDistanceFilter(void* self, int eLobbyDistanceFilter)

// Lobby join/leave - log lobby ID
SteamAPI_ISteamMatchmaking_JoinLobby(void* self, UINT64 steamIDLobby)
SteamAPI_ISteamMatchmaking_LeaveLobby(void* self, UINT64 steamIDLobby)

// Lobby data - log key/value pairs (crucial for debugging)
SteamAPI_ISteamMatchmaking_SetLobbyData(void* self, UINT64 steamIDLobby, const char* pchKey, const char* pchValue)
SteamAPI_ISteamMatchmaking_GetLobbyData(void* self, UINT64 steamIDLobby, const char* pchKey)
SteamAPI_ISteamMatchmaking_GetNumLobbyMembers(void* self, UINT64 steamIDLobby)
SteamAPI_ISteamMatchmaking_GetLobbyMemberByIndex(void* self, UINT64 steamIDLobby, int iMember)

// Lobby invites
SteamAPI_ISteamMatchmaking_InviteUserToLobby(void* self, UINT64 steamIDLobby, UINT64 steamIDInvitee)
```

Use the same pattern as workshop: `MATCHMAKING_RESOLVE` macro similar to `UGC_RESOLVE`:
```c
#define MATCHMAKING_RESOLVE(fn_name) \\
    static pfn_##fn_name##_t pfn = NULL; \\
    if (!pfn) pfn = (pfn_##fn_name##_t)GetProcAddress(g_valve_dll, #fn_name); \\
    if (!pfn) {{ emu_log(#fn_name ": not found in valve DLL"); return 0; }}
```

## Task 2: Auto-Set Real AppID in Lobby Data

After `CreateLobby` succeeds (via callback), automatically call `SetLobbyData` with:
- Key: `"onlinefix_appid"`, Value: the real AppID as string

This way, all OpenOnlineFix-patched games tag their lobbies with the real game's AppID. We can then filter by this in `RequestLobbyList`.

Add a config option `LobbyTagging=1` in OnlineFix.ini `[Misc]` section (default on).

## Task 3: ISteamNetworking P2P Logging

Some games use raw P2P instead of lobbies. Add logging intercepts:

```c
SteamAPI_ISteamNetworking_SendP2PPacket(void* self, UINT64 steamIDRemote, const void* pubData, UINT32 cubData, int eP2PSendType, int nChannel)
SteamAPI_ISteamNetworking_IsP2PPacketAvailable(void* self, UINT32* pcubMsgSize, int nChannel)
SteamAPI_ISteamNetworking_ReadP2PPacket(void* self, void* pubDest, UINT32 cubDest, UINT32* pcubMsgSize, UINT64* psteamIDRemote, int nChannel)
SteamAPI_ISteamNetworking_AcceptP2PSessionWithUser(void* self, UINT64 steamIDRemote)
SteamAPI_ISteamNetworking_CloseP2PSessionWithUser(void* self, UINT64 steamIDRemote)
```

These just forward to valve with emu_log — no modification needed. The logging helps debug why multiplayer fails for specific games.

## Task 4: ISteamGameServer AppID Fix

Games that act as listen servers (host+play) create a game server internally. The game server registration uses AppID, which will be wrong (480). Add:

```c
// Log game server creation
SteamAPI_ISteamGameServer_LogOnAnonymous(void* self)
SteamAPI_ISteamGameServer_SetProduct(void* self, const char* pszProduct)
SteamAPI_ISteamGameServer_SetGameDescription(void* self, const char* pszGameDescription)

// This one takes AppID - remap it!
SteamAPI_ISteamGameServer_SetModDir(void* self, const char* pszModDir)
SteamAPI_SteamGameServer_InitSafe(UINT32 unIP, UINT16 usSteamPort, UINT16 usGamePort, UINT16 usQueryPort, int eServerMode, const char* pchVersionString)
```

For `SteamGameServer_Init` and variants, the AppID comes from `SteamAppId` env var, so these will register as Spacewar servers. Log this prominently so we can debug it.

## Done Looks Like
1. All ISteamMatchmaking lobby functions intercepted with logging
2. `MATCHMAKING_RESOLVE` macro works like `UGC_RESOLVE`
3. P2P networking functions logged
4. GameServer functions logged
5. `LobbyTagging` config option added
6. Build succeeds, DLL works
7. Commit and push to GitHub
