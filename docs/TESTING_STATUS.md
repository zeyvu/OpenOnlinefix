# Testing Status

Updated: 2026-12-23 (R23)

## Confirmed Working (launch tested, hooks installed)
| # | Game | Proxy | Arch | Complexity | Test Round | Notes |
|---|------|-------|------|------------|------------|-------|
| 1 | moonsweepers | winmm | x64 | simple | R12/R20 | Relay MP confirmed, player_joined event received |
| 2 | stardewvalley | winmm | x64 | simple | R12 | Relay MP confirmed (coordinator) |
| 3 | teardown | winmm | x64 | simple | R12/R20 | Relay MP confirmed, player_joined, RunCallbacks ticking |
| 4 | breadandfred | winmm | x64 | simple | R18 | Coordinator confirmed MP working |
| 5 | castlecrashers | dinput8 | x86 | simple | R19/R20 | First dinput8 game, overlay fix verified (x86 renderer) |
| 6 | rvthereyet | winmm | x64 | simple | R19 | UE5, matchmaking hooked (17 hooks), RestartApp intercepted |
| 7 | satisfactory | winmm | x64 | simple | R19 | UE5, matchmaking hooked, 1.4GB loaded |
| 8 | lethalcompany | winmm | x64 | simple | — | Coordinator confirmed MP working |
| 9 | theforest | winmm | x64 | simple | — | Coordinator confirmed MP working |
| 10 | valheim | winmm | x64 | PlayFab | — | Coordinator confirmed MP working |
| 11 | defilade | winmm | x64 | simple | R20 | Godot 4.7, 8 hooks, 1.9GB loaded |
| 12 | factorio | winmm | x64 | simple | R20 | Factorio 2.1.25, matchmaking hooked, 1.6GB loaded |
| 13 | deeprockgalactic | winmm | x64 | simple | R21 | UE4, 8 proxy hooks, ISteamMatchmaking patched, 1GB loaded |
| 14 | projectzomboid | winmm | x64 | simple | R21 | Java (Azul JVM 25), proxy mode, ISteamMatchmaking patched |
| 15 | heartsofiron4 | winmm | x64 | simple | R21 | Paradox, 4 proxy hooks, init OK (Lua crash is game-specific) |
| 16 | barotrauma | winmm | x64 | simple | R21 | 12 hooks, relay loaded, running |
| 17 | corekeeper | winmm | x64 | simple | R21 | 12 hooks, ISteamMatchmaking patched, ManualDispatch ticking |
| 18 | phasmophobia | winmm | x64 | simple | R21 | 12 hooks, ISteamMatchmaking vtable patched (17 hooks) |
| 19 | riskofrain2 | winmm | x64 | simple | R21 | 8 hooks, relay player_joined received |
| 20 | repo | winmm | x64 | simple | R21 | 12 hooks, relay loaded, running |
| 21 | ravenswatch | winmm | x64 | simple | R21 | 12 hooks, ISteamMatchmaking patched, deferred assembly loading |
| 22 | golfwithyourfriends | winmm | x64 | simple | R21 | 12 hooks, ISteamMatchmaking patched, ManualDispatch ticking |
| 23 | domekeeper | winmm | x64 | simple | R21 | 12 hooks, relay loaded, running |
| 24 | gamblewithyourfriends | winmm | x64 | simple | R21 | 12 hooks, ISteamMatchmaking patched, ManualDispatch ticking |
| 25 | terraria | winmm | x86 | .NET | R22 | FIXED! DisableGPAHook=1 + DisableLLHooks=1, 8 hooks, matchmaking patched |
| 26 | necesse | winmm | x64 | simple | R22 | Java (steamworks4j), 2GB loaded, ISteamMatchmaking patched |
| 27 | peak | winmm | x64 | simple | R22 | Unity x64, relay player_joined received |
| 28 | noita | winmm | x86 | simple | R23 | FIXED! DisableGPAHook=1 + DisableLLHooks=1 + real AppID, RunCallbacks ticking |

## Init OK but Exits Quickly
| Game | Proxy | Arch | Hooks | Round | Notes |
|------|-------|------|-------|-------|-------|
| humanfallflat | winmm | x86 | 4 | R23 | Unity, steam_api found via Plugins/ fallback, hooks OK, exits (Goldberg config) |
| overcooked | winmm | x86 | 4 | R23 | Actually Overcooked 1 (AppID 448510), hooks OK, exits (Goldberg config) |

## Crashes / Blocked
| Game | Proxy | Arch | Issue | Round | Notes |
|------|-------|------|-------|-------|-------|
| palworld | winmm | x64 | EOS crash | R23 | OnlineFix hooks OK, crash in EOSSDK auth flow (null ptr at 14-19s) |
| bodycam | — | x86 | EOS only | R22 | No Steam API — uses EOSSDK only, needs EOS-specific patching |
| raft | winmm | x64 | PlayFab blocked | R18 | Server rejects LoginWithCustomID (TitleId 475A1) |

## Not Installed
| Game | Proxy | Arch | Notes |
|------|-------|------|-------|
| A Little To The Left | winmm | x64 | Puzzle, limited MP — not installed |
| Yunyun_Syndrome | winmm | x64 | Rhythm game — not installed |

## Summary

- **Total patched**: 35 games
- **Confirmed working**: 28 games (80%)
- **Init OK / exits quickly**: 2 games (Human Fall Flat, Overcooked 1)
- **Crashes/blocked**: 3 games (Palworld EOS crash, Bodycam EOS-only, Raft PlayFab)
- **Not installed**: 2 games
