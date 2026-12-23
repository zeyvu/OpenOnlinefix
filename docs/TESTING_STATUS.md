# Testing Status

Generated: 2026-12-23

## Games with Reference Patches — Testing Status

### Confirmed Working (launch tested, hooks installed)
| Game | Proxy | Arch | Complexity | Test Round | Notes |
|------|-------|------|------------|------------|-------|
| moonsweepers | winmm | x64 | simple | R12 | Relay MP confirmed |
| stardewvalley | winmm | x64 | simple | R12 | Relay MP confirmed |
| teardown | winmm | x64 | simple | R12 | Relay MP confirmed |
| breadandfred | winmm | x64 | simple | R18 | Hooks working, overlay OK |
| castlecrashers | dinput8 | x86 | simple | R19 | First dinput8 game, hooks OK |
| rvthereyet | winmm | x64 | simple | R19 | UE5, matchmaking hooked |
| satisfactory | winmm | x64 | simple | R19 | UE5, matchmaking hooked, 1.4GB loaded |

### Patched but NOT Launch-Tested
| Game | Proxy | Arch | Complexity | Notes |
|------|-------|------|------------|-------|
| barotrauma | winmm | x64 | simple | No reference, our patch only |
| bodycam | winmm | x86 | EOS | Has EOS integration |
| corekeeper | winmm | x64 | simple | No reference |
| deeprockgalactic | winmm | x64 | simple | Has reference, easy to test |
| defilade | winmm | x64 | simple | Has reference, easy to test |
| dunekeeper | winmm | x64 | simple | No reference |
| factorio | winmm | x64 | simple | Has reference, easy to test |
| gamblewithyourfriends | winmm | x64 | simple | No reference |
| golfwithyourfriends | winmm | x64 | simple | No reference |
| heartsofiron4 | winmm | x64 | simple | Has reference, easy to test |
| humanfallflat | winmm | x86 | simple | No reference |
| lethalcompany | winmm | x64 | simple | Has reference, easy to test |
| necesse | — | x64 | no-steam | Java game, no Steam API |
| noita | winmm | x86 | simple | No reference |
| overcooked2 | winmm | x86 | simple | No reference |
| paalworld | winmm | x64 | EOS | UE5+EOS, crashed on launch |
| peak | winmm | x64 | simple | Has reference, Xbox GDK |
| phasmophobia | winmm | x64 | simple | No reference |
| projectzomboid | winmm | x64 | simple | Has reference, easy to test |
| repo | winmm | x64 | simple | No reference |
| riskofrain2 | winmm | x64 | simple | No reference |
| terraria | winmm | x86 | simple | Has reference, easy to test |
| theforest | winmm | x64 | simple | No reference |
| valheim | winmm | x64 | PlayFab | Has reference, needs Harmony bypass |
| raft | winmm | x64 | PlayFab | Server blocks CustomID login |
| A Little To The Left | winmm | x64 | simple | Puzzle, limited MP |
| Yunyun_Syndrome | winmm | x64 | simple | Rhythm game |

## Priority Testing Candidates

### Tier 1: Simple HOOK(winmm), has reference, NOT yet tested
These are the easiest to validate — simple winmm proxy, no PlayFab/EOS/custom:

1. **Deep Rock Galactic** — popular co-op, x64, simple reference
2. **Lethal Company** — popular co-op, x64, simple reference
3. **Terraria** — popular MP, x86, simple reference
4. **Factorio** — popular MP, x64, simple reference
5. **Project Zomboid** — popular MP, x64, simple reference
6. **Hearts of Iron 4** — grand strategy MP, x64, simple reference
7. **Defilade** — x64, simple reference

### Tier 2: Simple HOOK(winmm), no reference, NOT yet tested
8. **Phasmophobia** — popular co-op, x64
9. **Risk of Rain 2** — popular co-op, x64
10. **The Forest** — popular co-op, x64
11. **REPO** — x64
12. **Barotrauma** — popular co-op, x64
13. **Core Keeper** — popular co-op, x64

### Tier 3: Complex / blocked
14. **Palworld** — UE5+EOS, crashed (needs steam_api64 path fix)
15. **Bodycam** — EOS integration, x86
16. **Valheim** — PlayFab Harmony bypass needed
17. **Raft** — PlayFab server blocks CustomID (blocked)
18. **PEAK** — Xbox GDK (completely different)
