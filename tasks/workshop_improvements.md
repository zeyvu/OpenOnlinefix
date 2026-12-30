# Task: Improve Workshop Support

## Overview
Workshop support was added in commit `89c2b8f` with basic AppID remapping (fix_appid). But for workshop to actually work in games, more ISteamUGC functions need interception, and we need to verify it works on a real game.

## What's Already Done
In `build_custom_emu.py` (~line 877+):
- `fix_appid()` remaps AppID 480 → `g_real_app_id` when `WorkshopSupport=1`
- Overridden functions: `CreateQueryAllUGCRequestPage`, `CreateQueryAllUGCRequestCursor`, `CreateQueryAllUGCRequest`, `CreateQueryUserUGCRequest`, `CreateItem`
- Config flag: `WorkshopSupport=0/1` in `[Misc]` of OnlineFix.ini

## What Needs Improvement

### 1. More ISteamUGC functions need AppID remapping
These ISteamUGC exports also take AppID parameters and are forwarded via thunks (not intercepted):
- `SteamAPI_ISteamUGC_AddAppDependency` — appId param
- `SteamAPI_ISteamUGC_RemoveAppDependency` — appId param  
- `SteamAPI_ISteamUGC_GetAppDependencies` — takes nPublishedFileID but results filtered by AppID
- `SteamAPI_ISteamUGC_StartItemUpdate` — takes nConsumerAppId
- `SteamAPI_ISteamUGC_SubmitItemUpdate` — relies on StartItemUpdate having correct AppID
- `SteamAPI_ISteamUGC_SetItemContent` / `SetItemTitle` / `SetItemDescription` / `SetItemTags` etc. — these work on update handles from StartItemUpdate

### 2. Add logging for workshop calls
Add `emu_log()` calls to ALL overridden workshop functions so we can see what's happening in `emu.log`. Current implementation logs some but not all.

### 3. Subscribe/Download functions
These are already forwarded via thunks and should work since they operate on PublishedFileId (not AppID). But add logging to verify:
- `SteamAPI_ISteamUGC_SubscribeItem`
- `SteamAPI_ISteamUGC_UnsubscribeItem`  
- `SteamAPI_ISteamUGC_DownloadItem`
- `SteamAPI_ISteamUGC_GetItemInstallInfo`
- `SteamAPI_ISteamUGC_GetItemState`
- `SteamAPI_ISteamUGC_GetNumSubscribedItems`
- `SteamAPI_ISteamUGC_GetSubscribedItems`

### 4. Test on Factorio
Factorio (AppID 427520) has Steam Workshop (mods). Test:
1. Patch Factorio with `WorkshopSupport=1` in OnlineFix.ini
2. Launch Factorio
3. Check `emu.log` for workshop-related calls
4. See if the mod browser shows Factorio mods (not Spacewar's)

### 5. ISteamRemoteStorage workshop functions (legacy)
Some older games use ISteamRemoteStorage for workshop instead of ISteamUGC:
- `SteamAPI_ISteamRemoteStorage_GetPublishedFileDetails`
- `SteamAPI_ISteamRemoteStorage_EnumerateUserPublishedFiles`
- `SteamAPI_ISteamRemoteStorage_EnumerateUserSubscribedFiles`
- `SteamAPI_ISteamRemoteStorage_SubscribePublishedFile`
- `SteamAPI_ISteamRemoteStorage_UnsubscribePublishedFile`

These may also need AppID remapping for older games.

## Project Context
- Repo: `D:\ooo\decompiled\python_reconstruction`
- Builder: `build_custom_emu.py` generates C + ASM, compiles to DLL
- The C code is a Python f-string inside `generate_c_source()`
- Global vars: `g_app_id` (480, fake), `g_real_app_id` (real game AppID)
- Valve DLL handle: `g_valve_dll` — use `GetProcAddress(g_valve_dll, "FunctionName")` to get valve function pointers
- Pattern for adding overrides: see existing workshop functions around line 900+

## Done Looks Like
1. All ISteamUGC functions that take AppID are intercepted with fix_appid()
2. `StartItemUpdate` intercepted (most important missing one)
3. Logging on all workshop calls
4. Test on Factorio — check emu.log shows real AppID (427520) in workshop queries
5. Commit and push to GitHub
