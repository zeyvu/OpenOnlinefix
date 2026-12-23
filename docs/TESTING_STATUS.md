# Testing Status

Updated: 2026-12-23 (R20)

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

## Crashes / Issues
| Game | Proxy | Arch | Issue | Round | Notes |
|------|-------|------|-------|-------|-------|
| paalworld | winmm | x64 | UE5+EOS crash | R19 | Hooks install OK, crash in UE5 engine init after |
| terraria | winmm | x86 | .NET crash | R20 | .NET game (mscoree only), crash on steamclient.dll load |
| raft | winmm | x64 | PlayFab blocked | R18 | Server rejects LoginWithCustomID (TitleId 475A1) |

## Patched but NOT Launch-Tested
| Game | Proxy | Arch | Complexity | Notes |
|------|-------|------|------------|-------|
| barotrauma | winmm | x64 | simple | No reference, our patch only |
| bodycam | winmm | x86 | EOS | Has EOS integration |
| corekeeper | winmm | x64 | simple | No reference |
| deeprockgalactic | winmm | x64 | simple | Has reference, easy to test |
| dunekeeper | winmm | x64 | simple | No reference |
| gamblewithyourfriends | winmm | x64 | simple | No reference |
| golfwithyourfriends | winmm | x64 | simple | No reference |
| heartsofiron4 | winmm | x64 | simple | Has reference, easy to test |
| humanfallflat | winmm | x86 | simple | No reference |
| necesse | — | x64 | no-steam | Java game, no Steam API |
| noita | winmm | x86 | simple | No reference |
| overcooked2 | winmm | x86 | simple | No reference |
| peak | winmm | x64 | simple | Xbox GDK — completely different |
| phasmophobia | winmm | x64 | simple | No reference |
| projectzomboid | winmm | x64 | simple | Has reference, easy to test |
| ravenswatch | winmm | x64 | simple | No reference |
| repo | winmm | x64 | simple | No reference |
| riskofrain2 | winmm | x64 | simple | No reference |
| A Little To The Left | winmm | x64 | simple | Puzzle, limited MP |
| Yunyun_Syndrome | winmm | x64 | simple | Rhythm game |

## Summary

- **Total patched**: 35 games
- **Confirmed working**: 12 games (5 worker-tested + 4 coordinator-confirmed + 3 worker R20)
- **Crashes/issues**: 3 games (Palworld, Terraria, Raft)
- **Untested**: 20 games

## Priority Testing Candidates

### Tier 1: Simple winmm, has reference, untested
1. **Deep Rock Galactic** — popular co-op, x64
2. **Project Zomboid** — popular MP, x64
3. **Hearts of Iron 4** — grand strategy MP, x64

### Tier 2: Simple winmm, no reference, untested
4. **Phasmophobia** — popular co-op, x64
5. **Risk of Rain 2** — popular co-op, x64
6. **Barotrauma** — popular co-op, x64
7. **Core Keeper** — popular co-op, x64
8. **REPO** — x64

### Tier 3: Complex / blocked
9. **Palworld** — UE5+EOS crash after hook init
10. **Terraria** — .NET game, steamclient load crash
11. **Bodycam** — EOS integration, x86
12. **Raft** — PlayFab server blocks CustomID (blocked at server level)
13. **PEAK** — Xbox GDK (completely different from Steam)
