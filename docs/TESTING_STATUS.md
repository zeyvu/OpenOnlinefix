# Testing Status

Updated: 2026-12-23 (R21)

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

## Init OK but Exited (hooks installed, game exited quickly)
| Game | Proxy | Arch | Hooks | Round | Notes |
|------|-------|------|-------|-------|-------|
| humanfallflat | winmm | x86 | 4 | R21 | Init OK, exited (may need launcher or specific startup) |
| noita | winmm | x86 | 8 | R21 | Init OK, exited quickly |
| overcooked2 | winmm | x86 | 8 | R21 | Init OK, exited (may need launcher) |

## Crashes / Issues
| Game | Proxy | Arch | Issue | Round | Notes |
|------|-------|------|-------|-------|-------|
| paalworld | winmm | x64 | UE5+EOS crash | R19 | Hooks install OK, crash in UE5 engine init after |
| terraria | winmm | x86 | .NET crash | R20/R21 | Rebuilt x86 DLL with LL removal — still crashes. GPA hook conflicts with .NET CLR |
| raft | winmm | x64 | PlayFab blocked | R18 | Server rejects LoginWithCustomID (TitleId 475A1) |

## Patched but NOT Launch-Tested
| Game | Proxy | Arch | Complexity | Notes |
|------|-------|------|------------|-------|
| bodycam | winmm | x86 | EOS | Has EOS integration |
| necesse | — | x64 | no-steam | Java game, no Steam API |
| peak | winmm | x64 | simple | Xbox GDK — completely different |
| A Little To The Left | winmm | x64 | simple | Puzzle, limited MP |
| Yunyun_Syndrome | winmm | x64 | simple | Rhythm game |

## Summary

- **Total patched**: 35 games
- **Confirmed working**: 24 games (12 R20 + 12 R21)
- **Init OK / exited**: 3 games (Human Fall Flat, Noita, Overcooked 2)
- **Crashes/issues**: 3 games (Palworld, Terraria, Raft)
- **Untested**: 5 games (Bodycam, Necesse, PEAK, A Little To The Left, Yunyun Syndrome)
