# Task: Improve DLC Unlock, Friends/Invite, and ISteamApps Coverage

## Overview
The proxy has basic ISteamApps overrides (BIsSubscribed, BIsDlcInstalled return true) but is missing several functions games actually call. DLC unlock is brute-force (always true) but games also call GetDLCCount, GetDLCDataByIndex, etc. and get wrong answers. Friends/invite functions are forwarded via thunks which mostly works, but some need AppID remapping.

## Project Context
- Repo: `D:\ooo\decompiled\python_reconstruction`
- Builder: `build_custom_emu.py` generates C + ASM, compiles with MSVC
- C code is a Python f-string in `generate_c_source()`
- Globals: `g_app_id` (480), `g_real_app_id` (real game AppID), `g_valve_dll` (valve DLL handle)
- Pattern: override exports with `__declspec(dllexport)`, resolve valve functions with `GetProcAddress(g_valve_dll, "name")`

## Task 1: Better DLC Support

### Current state (line ~650 in build_custom_emu.py)
- `BIsSubscribed` → always true
- `BIsSubscribedApp` → always true (for any AppID)
- `BIsDlcInstalled` → always true (for any DLC ID)
- `BIsSubscribedFromFreeWeekend` → always false
- `GetAppID` → returns `g_real_app_id`

### Missing ISteamApps functions to override
These are forwarded to valve via thunks but return wrong data (Spacewar has no DLCs):

```c
// GetDLCCount — valve returns 0 for Spacewar. We need to forward to valve 
// but with the real AppID context. Since ISteamApps is per-app and we're 
// running as Spacewar, this will always return 0.
// Solution: return a large number (like 400) so games think all DLCs exist,
// since BIsDlcInstalled already returns true for everything.
SteamAPI_ISteamApps_GetDLCCount(void* self)

// GetDLCDataByIndex — returns DLC AppID, available flag, and name for index i.
// Valve returns nothing for Spacewar. 
// Solution: return true with appID = index+1, available = true, name = "DLC"
SteamAPI_ISteamApps_GetDLCDataByIndex(void* self, int iDLC, UINT32* pAppID, int* pbAvailable, char* pchName, int cchNameBufferSize)

// GetEarliestPurchaseUnixTime — games check this for purchase validation
// Return a reasonable timestamp (e.g., 1577836800 = Jan 1 2020)
SteamAPI_ISteamApps_GetEarliestPurchaseUnixTime(void* self, UINT32 nAppID)

// GetInstalledDepots — some games check installed depots
// Return 1 depot with the real AppID as depot ID
SteamAPI_ISteamApps_GetInstalledDepots(void* self, UINT32 appID, UINT32* pvecDepots, UINT32 cMaxDepots)

// GetLaunchQueryParam — sometimes used for DLC launch params
// Forward to valve or return empty string
SteamAPI_ISteamApps_GetLaunchQueryParam(void* self, const char* pchKey)

// BIsAppInstalled — similar to BIsSubscribedApp, return true
SteamAPI_ISteamApps_BIsAppInstalled(void* self, UINT32 appID)

// GetAppInstallDir — forward to valve but log it
SteamAPI_ISteamApps_GetAppInstallDir(void* self, UINT32 appID, char* pchFolder, UINT32 cchFolderBufferSize)

// GetCurrentBetaName — return false (no beta)
SteamAPI_ISteamApps_GetCurrentBetaName(void* self, char* pchName, int cchNameBufferSize)

// GetAppOwner — return the user's SteamID
SteamAPI_ISteamApps_GetAppOwner(void* self)
```

### Add UnlockAllDLC toggle
Read `UnlockAllDLC=0/1` from `[Main]` in OnlineFix.ini. When 0, forward all ISteamApps DLC calls to valve normally. When 1 (default), use the forced "everything unlocked" behavior. This lets users disable DLC unlock for games where it causes issues.

## Task 2: ISteamUtils Improvements

Add these missing ISteamUtils overrides:
```c
// GetSteamUILanguage — return the language from OnlineFix.ini config
SteamAPI_ISteamUtils_GetSteamUILanguage(void* self)

// GetIPCountry — forward to valve (works fine since Steam is running)
// Just add logging
SteamAPI_ISteamUtils_GetIPCountry(void* self)

// IsSteamRunningOnSteamDeck — return false
SteamAPI_ISteamUtils_IsSteamRunningOnSteamDeck(void* self)

// IsOverlayEnabled — return true (we want games to think overlay works)
SteamAPI_ISteamUtils_IsOverlayEnabled(void* self)
```

## Task 3: ISteamFriends Logging

Friends functions are forwarded via thunks and mostly work. But add logging-only intercepts for debugging invite/multiplayer issues:
```c
// These should forward to valve but log what's happening:
SteamAPI_ISteamFriends_ActivateGameOverlay(void* self, const char* pchDialog)
SteamAPI_ISteamFriends_ActivateGameOverlayToUser(void* self, const char* pchDialog, UINT64 steamID)
SteamAPI_ISteamFriends_ActivateGameOverlayInviteDialog(void* self, UINT64 steamIDLobby)
SteamAPI_ISteamFriends_GetPersonaName(void* self)  // log what name Steam returns
SteamAPI_ISteamFriends_SetRichPresence(void* self, const char* pchKey, const char* pchValue)
SteamAPI_ISteamFriends_InviteUserToGame(void* self, UINT64 steamID, const char* pchConnectString)
```

## Done Looks Like
1. All ISteamApps DLC functions overridden — games see DLCs as installed
2. `UnlockAllDLC` toggle in OnlineFix.ini works
3. ISteamUtils language/overlay overrides added
4. ISteamFriends key functions logged (forwarded to valve with emu_log)
5. Build succeeds, DLL works
6. Commit and push to GitHub
