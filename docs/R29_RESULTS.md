# R29 Results — Re-verify 8 games + Test Payday 2

**Date**: 2026-12-23

## Summary

All 8 previously broken games were already re-patched in R28 with the fixed Goldberg detection.
Folder renames (dunekeeper→domekeeper, overcooked2→overcooked) verified — patches intact at new paths.

| # | Game | Detection | Hooks | FakeAppId | Relay | Running? |
|---|------|-----------|-------|-----------|-------|----------|
| 1 | Castle Crashers | REAL VALVE | 30 | 480 | CONNECTED | Exits |
| 2 | Overcooked 1 | REAL VALVE | 23 | 480 | Waiting | Exits |
| 3 | Moving Out 2 | REAL VALVE | 31 | 480 | CONNECTED | Exits (Init FAIL) |
| 4 | PlateUp | REAL VALVE | 31 | 480 | CONNECTED | Segfault |
| 5 | Core Keeper | REAL VALVE | 31 + MM17 | 480 | CONNECTED | Segfault |
| 6 | Dome Keeper | REAL VALVE | 32 | 480 | CONNECTED | YES (1.1GB) |
| 7 | Defilade | REAL VALVE | 32 | 480 | CONNECTED | YES (2.8GB) |
| 8 | Human Fall Flat | REAL VALVE | 23 | 480 | Waiting | YES (needs DisableGPAHook=1) |
| 9 | **Payday 2** (NEW) | REAL VALVE | 32 + MM17 | 480 | CONNECTED | Exits after full hook |

## Verification of 8 Existing Games

All 8 games confirmed at their new folder paths with:
- Detection: REAL VALVE (not Goldberg)
- FakeAppId=480 (not real AppID)
- Relay Enabled=1
- Full hook mode (23-32 hooks, not 7-8 proxy)

No re-patching needed — R28 patches carry forward correctly through the folder renames.

## Payday 2 (218620) — NEW

- **Path**: `C:\Games\payday2\steamapps\common\PAYDAY_2`
- **Engine**: Diesel Engine (custom), x64
- **Imports**: winmm.dll (hook proxy works), steam_api64.dll (309KB, 1054 exports = REAL VALVE)
- **Also has**: EOSSDK-Win64-Shipping.dll (EOS), discord_partner_sdk.dll, openvr_api.dll
- **Detection**: `REAL VALVE` — 32 hooks installed
- **Matchmaking**: ISteamMatchmaking vtable patched (17 hooks)
- **Additional hooks**: ISteamApps vtable patched (slots 0,2,3,4,6,7,10,12), ISteamUtils GetAppID → 218620
- **Relay**: CONNECTED and registered (AppID=218620)
- **Issue**: Game exits after full hook installation (85 log lines). No RunCallbacks ticks.
  - RelayClient notes "Flat API GetSteamID crashed, using fallback"
  - ISteamUtils::GetAppID() returns 218620 (correct)
  - Re-installs inline hooks removed by steamclient
  - Game appears to exit cleanly (no crash dump), possibly an authentication/ownership check failure
- **Status**: Hooks and relay work perfectly but game won't stay running. May need Goldberg steam_settings or delayed hook installation.

## Worker Limitation Reminder

Cannot interact with game GUIs — cannot navigate menus, click buttons, or verify lobby creation.
Can only: launch games, check if process stays alive, read onlinefix.log and relay_client.log.
