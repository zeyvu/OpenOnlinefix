# R31 Results — Re-patch Raft + Fix Broken Games

**Date**: 2026-12-23

## Summary

| # | Game | Before | After | Hooks | Relay | Running? |
|---|------|--------|-------|-------|-------|----------|
| 1 | **Raft** (PRIORITY) | Goldberg, Proxy 8 | REAL VALVE, Hook 32 | 32 + MM17 + Net6 | CONNECTED | YES (1.0GB) |
| 2 | Barotrauma | Goldberg, Proxy 8 | REAL VALVE, Hook 32 | 32 | CONNECTED | YES (1.0GB) |
| 3 | Valheim | Goldberg, Proxy 8 | REAL VALVE, Hook 31 | 31 | CONNECTED | YES |
| 4 | Stick Fight | Goldberg, Proxy 4 | REAL VALVE, Hook 23 | 23 | CONNECTED | YES (658MB) |
| 5 | Teardown | Goldberg, Proxy 8 | REAL VALVE, Hook 31 | 31 | CONNECTED | YES (677MB) |
| 6 | Cuphead | Goldberg, Proxy 4 | REAL VALVE, Hook 23 | 23 + MM | CONNECTED | YES (422MB) |
| 7 | Factorio | Goldberg, Proxy 8 | REAL VALVE, Hook 32 | 32 | CONNECTED | YES |

**All 7 games fixed**: Proxy mode → Hook mode. All relay connected. All running.

## Already Fixed (from R28/R29)
- Moving Out 2: REAL VALVE, 31 hooks (already fixed)
- PlateUp: REAL VALVE, 31 hooks (already fixed)

## Detailed Results

### 1. Raft (648800) — PRIORITY
- **Before**: `Goldberg steam_api detected` → Proxy mode: 8 callback hooks
- **After**: `REAL VALVE` (SizeOfImage=320KB, 1089 exports)
- **Hooks**: Hook mode: 32 hooked + ISteamMatchmaking 17 lobby hooks + ISteamNetworking 6 P2P hooks
- **Relay**: CONNECTED and registered (AppID=648800)
- **Process**: Running at 1.0GB
- **Config**: FakeAppId=480, Relay Enabled=1
- **Note**: Raft uses PlayFab backend — Steam matchmaking hooks may need testing for lobby creation

### 2. Barotrauma (602960)
- **Before**: `Goldberg steam_api detected` → Proxy mode: 8 callback hooks
- **After**: `REAL VALVE` → Hook mode: 32 hooked
- **Relay**: CONNECTED (AppID=602960)
- **Process**: Running at 1.0GB

### 3. Valheim (892970)
- **Before**: `Goldberg steam_api detected` → Proxy mode: 8 callback hooks
- **After**: `REAL VALVE` (SizeOfImage=308KB, 1069 exports) → Hook mode: 31 hooked
- **Relay**: CONNECTED (AppID=892970)

### 4. Stick Fight (674940)
- **Before**: `Goldberg steam_api detected` → Proxy mode: 4 callback hooks
- **After**: `REAL VALVE` (SizeOfImage=256KB, 822 exports) → Hook mode: 23 hooked
- **Relay**: CONNECTED (AppID=674940)
- **Process**: Running at 658MB

### 5. Teardown (1167630)
- **Before**: `REAL VALVE` but `Proxy mode detected` — caused by `steam_api64.of` backup file from old OnlineFix proxy mode
- **Fix**: Renamed `steam_api64.of` → `steam_api64.of.bak` to prevent `is_proxy_mode()` from triggering
- **After**: `REAL VALVE` → Hook mode: 31 hooked
- **Relay**: CONNECTED (AppID=1167630)
- **Process**: Running at 677MB
- **Root cause**: `is_proxy_mode()` checks for `steam_api64_o.dll` or `steam_api64.of` — these are backup files from proxy mode deployment that shouldn't be present in hook mode

### 6. Cuphead (268910)
- **Before**: `Goldberg steam_api detected` → Proxy mode: 4 callback hooks
- **After**: `REAL VALVE` (SizeOfImage=220KB, 690 exports) → Hook mode: 23 hooked
- **Matchmaking**: ISteamMatchmaking vtable patching initiated
- **Relay**: CONNECTED (AppID=268910)
- **Process**: Running at 422MB

### 7. Factorio (427520)
- **Before**: `Goldberg steam_api detected` → Proxy mode: 8 callback hooks
- **After**: `REAL VALVE` (SizeOfImage=324KB, 1064 exports) → Hook mode: 32 hooked
- **Note**: Patch at `bin/x64/` (not game root)
- **Relay**: CONNECTED (AppID=427520)
- **Re-installed**: inline hooks removed by steamclient

## Games Not Needing Fix
- **The Forest**: No game directory found (not installed?)
- **Project Zomboid**: No game directory found
- **Meccha Chameleon**: No game directory found (EOS-only, can't patch)
- **Moving Out 2**: Already fixed in R28 (REAL VALVE, 31 hooks)
- **PlateUp**: Already fixed in R28 (REAL VALVE, 31 hooks)

## Key Finding: `is_proxy_mode()` False Positive
Teardown had a `steam_api64.of` file (backup from the original OnlineFix proxy mode deployment).
Our `is_proxy_mode()` function checks for `_o.dll` and `.of` suffixed files — if present, it enters
proxy mode even when detection says REAL VALVE. This was the cause of Teardown's proxy mode despite
correct detection. **Any game with leftover `.of` or `_o.dll` files will have this issue.**
