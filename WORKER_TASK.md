# Worker Task R33 — Fix Terraria Proxy Mode Patch

## DO NOT MODIFY: gui.py
## ⚠️ CRITICAL RULE: DO NOT RE-PATCH WORKING GAMES
Only work on Terraria. Do not touch any other game.

## Problem
Terraria is an x86 .NET game that needs proxy mode (steam_api.dll replacement). It crashes silently on launch:
```
System.DllNotFoundException: Unable to load DLL 'steam_api'
at Steamworks.NativeMethods.SteamAPI_RestartAppIfNecessary(AppId_t unOwnAppID)
```
The .NET runtime can't load our proxy `steam_api.dll` at all.

## Game Location
`C:\Games\terraria\steamapps\common\Terraria\`

## Current Files
- `steam_api.dll` (284,160B) — our proxy, built by `build_steamapi_proxy.py`
- `steam_api_o.dll` (265,064B) — original Valve backup
- `steam_api.of` (265,064B) — another backup
- `OnlineFix.dll` (203,264B) — x86 OnlineFix hook
- `SteamOverlay.dll` (126,464B) — x86 overlay
- `RelayClient.dll` (134,656B) — x86 relay
- `winmm.dll` (154,624B) — x86 winmm proxy
- `steam_appid.txt` = `105600` ← **BUG: should be `480`**
- `OnlineFix.ini` has `DisableGPAHook=1`, `DisableLLHooks=1`

## Reference OnlineFix Patch
Check `D:\ooo\decompiled\python_reconstruction\other-ofme-games\terraria\` — this is a WORKING reference patch from the real OnlineFix. Compare every file (sizes, imports, structure) with what we have deployed.

## Investigation Steps
1. Fix `steam_appid.txt` to `480` first
2. Check our proxy `steam_api.dll` dependencies: `python -I -c "import pefile; pe=pefile.PE(r'path'); [print(e.dll.decode()) for e in pe.DIRECTORY_ENTRY_IMPORT]"`
3. Verify ALL DLLs are x86 (Terraria is 32-bit): check with pefile `pe.FILE_HEADER.Machine == 0x14c`
4. Compare our proxy steam_api.dll with the reference OnlineFix's steam_api.dll from `other-ofme-games/terraria/`
5. The DllNotFoundException means Windows can't load our DLL — could be missing dependency, arch mismatch, or corrupt PE
6. Check if the x86 OnlineFix.dll build has the same flat-API-thunk inline hook crash we fixed in x64. If ISteamUtils functions are hooked with 6-byte hooks on tiny thunks, they corrupt adjacent functions. The fix in x64 was: remove inline hooks on GetAppID/BIsSubscribed/BIsSubscribedApp and use GPA redirects instead. Apply same to x86 in `build_onlinefix.py` (look for `#else` x86 section and similar TRY_HOOK calls)
7. Build scripts: `build_steamapi_proxy.py` and `build_onlinefix.py`

## Done When
- Terraria launches without crash
- Main menu is reachable
- Shift+Tab Steam overlay works
- Can host/join multiplayer
- Push changes when done
