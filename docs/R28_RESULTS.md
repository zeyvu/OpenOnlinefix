# R28 Results — Re-patch after Goldberg Detection Fix

**Date**: 2026-12-23
**Fix**: Changed Goldberg detection from export count >500 to DLL file size >2MB.
Real Valve steam_api DLLs are <500KB with 690-1096 exports; Goldberg is 5-13MB.

## Summary

| # | Game | Old Detection | New Detection | Hooks | Relay | Running? |
|---|------|--------------|--------------|-------|-------|----------|
| 1 | Castle Crashers | Goldberg (7 proxy) | REAL VALVE | 30 | CONNECTED | Exits |
| 2 | Overcooked 1 | Goldberg (7 proxy) | REAL VALVE | 23 | Waiting | Exits |
| 3 | Moving Out 2 | Goldberg (8 proxy) | REAL VALVE | 31 | CONNECTED | Exits (Init FAIL) |
| 4 | PlateUp | Goldberg (8 proxy) | REAL VALVE | 31 | CONNECTED | Segfault |
| 5 | Core Keeper | Goldberg (8 proxy) | REAL VALVE | 31 + MM17 | CONNECTED | Segfault |
| 6 | Dome Keeper | Goldberg (8 proxy) | REAL VALVE | 32 | CONNECTED | YES (1.1GB) |
| 7 | Defilade | Goldberg (8 proxy) | REAL VALVE | 32 | CONNECTED | YES (2.8GB) |
| 8 | Human Fall Flat | Goldberg (4 proxy) | REAL VALVE | 23 | Waiting | YES (1.5GB, needs DisableGPAHook=1) |

**Detection fix verified on all 8 games** — every one now says "REAL VALVE" instead of "Goldberg detected".

## Detailed Results

### 1. Castle Crashers (204360)
- **Old**: `Goldberg steam_api detected` → Proxy mode: 7 callback hooks
- **New**: `REAL VALVE` → Hook mode: 30 hooked
- **Relay**: CONNECTED and registered (AppID=204360)
- **Issue**: Game exits before RunCallbacks ticks. Relay loaded and pump initiated but game dies.
- **Status**: Detection FIXED, but game still exits early.

### 2. Overcooked 1 (448510)
- **Old**: `Goldberg steam_api detected` → Proxy mode: 7 callback hooks, DisableGPAHook=1, FakeAppId=448510 (wrong)
- **New**: `REAL VALVE` → Hook mode: 23 hooked, FakeAppId=480
- **Relay**: Enabled, waiting for pump calls (no RunCallbacks before exit)
- **Issue**: Game exits before RunCallbacks ticks. Same pattern as Castle Crashers.
- **Status**: Detection FIXED, config FIXED (FakeAppId=480), but game still exits.

### 3. Moving Out 2 (1641700)
- **Old**: `Goldberg steam_api detected` → Proxy mode: 8 callback hooks, FakeAppId=1641700 (wrong)
- **New**: `REAL VALVE` → Hook mode: 31 hooked, FakeAppId=480
- **Relay**: CONNECTED and registered (AppID=1641700)
- **Matchmaking**: ISteamMatchmaking vtable patching started
- **Issue**: `SteamAPI_Init FAILED -> forcing success (1)` then game tries to reload steam_api64.dll and exits.
- **Status**: Detection FIXED, much further than before. Init failure may need Goldberg steam_settings.

### 4. PlateUp (1599600)
- **Old**: `Goldberg steam_api detected` → Proxy mode: 8 callback hooks
- **New**: `REAL VALVE` → Hook mode: 31 hooked
- **Relay**: CONNECTED and registered (AppID=1599600, 2 players online)
- **Issue**: Segmentation fault after relay connects and pump starts.
- **Status**: Detection FIXED, relay works, but crashes in hook mode. May need specific hook exclusions.

### 5. Core Keeper (1621690)
- **Old**: `Goldberg steam_api detected` → Proxy mode: 8 callback hooks, stuck on loading
- **New**: `REAL VALVE` → Hook mode: 31 hooked
- **Relay**: CONNECTED and registered (AppID=1621690)
- **Matchmaking**: ISteamMatchmaking vtable patched (17 hooks)
- **Issue**: Segmentation fault. Re-installs inline hooks removed by steamclient, then crashes.
- **Status**: Detection FIXED, got much further (matchmaking hooks installed). Crash may be in hook restoration.

### 6. Dome Keeper (1637320)
- **Old**: `Goldberg steam_api detected` → Proxy mode: 8 callback hooks, ConnectToGlobalUser failed
- **New**: `REAL VALVE` → Hook mode: 32 hooked
- **Relay**: CONNECTED and registered (AppID=1637320)
- **Process**: RUNNING at 1.1GB — game reaches main menu
- **Status**: FIXED AND RUNNING. Needs user to test MP menu.

### 7. Defilade (5246700)
- **Old**: `Goldberg steam_api detected` → Proxy mode: 8 callback hooks, leaked Steam library license
- **New**: `REAL VALVE` → Hook mode: 32 hooked
- **Relay**: CONNECTED and registered (AppID=5246700)
- **Process**: RUNNING at 2.8GB — game reaches main menu
- **Status**: FIXED AND RUNNING. Needs user to test MP menu.

### 8. Human Fall Flat (477160)
- **Old**: `Goldberg steam_api detected` → Proxy mode: 4 callback hooks, DisableGPAHook=1, FakeAppId=477160 (wrong)
- **New**: `REAL VALVE` → Hook mode: 23 hooked
- **Config**: FakeAppId=480, still needs DisableGPAHook=1 to prevent crash
- **Relay**: Enabled but NOT connected (DisableGPAHook=1 prevents relay pump from being called)
- **Process**: RUNNING at 1.5GB with DisableGPAHook=1 (crashes without it)
- **Status**: Detection FIXED, game runs. Relay needs code fix for DisableGPAHook mode.

## Key Findings

1. **Detection fix works perfectly** — all 8 games now correctly identified as REAL VALVE
2. **Hook counts jumped dramatically**: 7-8 proxy hooks → 23-32 full hooks
3. **6 of 8 games now relay connected** (was 0 before fix)
4. **3 games now run to main menu**: Dome Keeper, Defilade, Human Fall Flat
5. **2 games segfault in hook mode**: PlateUp, Core Keeper (Unity IL2CPP — may need hook exclusions)
6. **3 games exit before ticking**: Castle Crashers, Overcooked 1, Moving Out 2
7. **HFF still needs DisableGPAHook=1** — won't run without it, but that blocks relay pump

## Next Steps
- Dome Keeper + Defilade: user needs to test MP menu (both running with relay)
- PlateUp/Core Keeper: investigate segfault — may need to exclude specific hooks
- Castle Crashers/Overcooked: investigate early exit — may need delayed init or Goldberg steam_settings
- HFF: relay pump needs to work with DisableGPAHook=1 mode (code change needed)
