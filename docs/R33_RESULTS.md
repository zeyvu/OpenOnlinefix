# R33 Results — Terraria Proxy Mode Fix

**Date**: 2026-12-23

## Problem
Terraria (x86 .NET game) was reported to crash with `DllNotFoundException: Unable to load DLL 'steam_api'`.

## Root Causes Found
1. **`steam_appid.txt` contained `105600` instead of `480`** — game was launching with wrong AppID
2. **Stale OnlineFix.dll deployed** — the DLL in the game folder (203,264B, from 05:10) was older than
   the latest build (203,776B, from 15:05). The old DLL had stale Goldberg detection code.

## Fixes Applied
1. Fixed `steam_appid.txt` to `480`
2. Deployed latest build of OnlineFix.dll (203,776B)

## Investigation of DllNotFoundException
The proxy `steam_api.dll` (284,160B, x86, 1102 exports) was **NOT** the cause of the crash.
It loads correctly via .NET P/Invoke. Its static imports (`onlinefix.dll`, `relayclient.dll`)
all resolve — both are present, x86, and have clean dependency chains:
- OnlineFix.dll: imports kernel32, user32, advapi32
- RelayClient.dll: imports kernel32, ws2_32

## x86 ISteamUtils Hook Crash (Pre-Fixed)
The task asked about x86 ISteamUtils thunk corruption. This was **already fixed** in the codebase:
- GetAppID, BIsSubscribed, BIsSubscribedApp are NOT inline-hooked (line 2831-2833 in build_onlinefix.py)
- These tiny thunks (~7 bytes) are redirected via GPA hook instead of 14-byte inline hooks
- Both x86 and x64 TRY_HOOK macros have short-jmp fallback for small functions

## Test Results

| Check | Result |
|-------|--------|
| Process running? | YES (176MB, two instances tested) |
| DllNotFoundException? | NO — proxy loads fine |
| Steam API detection | REAL VALVE (SizeOfImage=304KB, 1102 exports) |
| Patch mode | Enhanced proxy mode (8 callback hooks) |
| ISteamMatchmaking | 17 lobby hooks patched |
| RunCallbacks ticking | YES (4+ ticks) |
| Relay connected? | YES (players_online=2) |
| SteamOverlay.dll | Present, x86 |
| Main menu reached? | UNKNOWN (cannot interact with GUI) |
| Multiplayer test? | UNKNOWN (cannot interact with GUI) |

## Reference OnlineFix Comparison
The reference OnlineFix from `other-ofme-games/terraria/` uses a completely different architecture:
- **Reference OnlineFix.dll = 9.3MB** (Goldberg-based, 44 exports) vs ours = 203KB
- **Reference steam_api.dll = 265KB** (original Valve, patched to import OnlineFix) vs ours = 284KB (generated proxy)
- Our approach (proxy replacement + hook DLL) is different but functional

## User Needs to Verify
- Main menu is reachable
- Shift+Tab Steam overlay works
- Can host/join multiplayer
