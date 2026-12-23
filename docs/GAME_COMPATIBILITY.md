# Game Compatibility Summary

Updated: 2026-12-23 (R22)

## Overview

- **Total patched**: 35 games
- **Confirmed working**: 28 games (80%)
- **Init OK / exits quickly**: 3 games (need Goldberg config tuning)
- **Crashes / blocked**: 2 games
- **Not installed**: 2 games

## Working Games

| # | Game | Mode | Arch | Matchmaking | Relay MP | Notes |
|---|------|------|------|-------------|----------|-------|
| 1 | Barotrauma | hook | x64 | no | loaded | 12 hooks |
| 2 | Bread and Fred | hook | x64 | yes | confirmed | Coordinator confirmed MP |
| 3 | Castle Crashers | dinput8 | x86 | yes | — | First dinput8 game, overlay verified |
| 4 | Core Keeper | hook | x64 | yes | loaded | ManualDispatch ticking |
| 5 | Deep Rock Galactic | hook | x64 | yes | loaded | UE4, 8 proxy hooks |
| 6 | Defilade | hook | x64 | yes | loaded | Godot 4.7 |
| 7 | Dome Keeper | hook | x64 | no | loaded | 12 hooks |
| 8 | Factorio | hook | x64 | yes | loaded | Factorio 2.1.25 |
| 9 | Gamble With Friends | hook | x64 | yes | loaded | ManualDispatch ticking |
| 10 | Golf With Friends | hook | x64 | yes | loaded | ManualDispatch ticking |
| 11 | Hearts of Iron 4 | proxy | x64 | no | loaded | Paradox, Lua crash is game-specific |
| 12 | Lethal Company | hook | x64 | yes | confirmed | Coordinator confirmed MP |
| 13 | Moon Sweepers | hook | x64 | yes | confirmed | Relay player_joined received |
| 14 | Necesse | hook | x64 | yes | loaded | Java (steamworks4j), 2GB loaded |
| 15 | Palworld | hook | x64 | yes | loaded | UE5+EOS, 1.1GB loaded, RunCallbacks ticking |
| 16 | PEAK | hook | x64 | no | confirmed | Relay player_joined received |
| 16 | Phasmophobia | hook | x64 | yes | loaded | 17 matchmaking hooks |
| 17 | Project Zomboid | proxy | x64 | yes | loaded | Java (Azul JVM 25) |
| 18 | Ravenswatch | hook | x64 | yes | loaded | Deferred assembly loading |
| 19 | REPO | hook | x64 | no | loaded | 12 hooks |
| 20 | Risk of Rain 2 | hook | x64 | no | confirmed | Relay player_joined received |
| 21 | RV There Yet | hook | x64 | yes | loaded | UE5, 17 matchmaking hooks |
| 22 | Satisfactory | hook | x64 | yes | loaded | UE5, 1.4GB loaded |
| 23 | Stardew Valley | hook | x64 | yes | confirmed | Coordinator confirmed relay MP |
| 24 | Teardown | hook | x64 | yes | confirmed | Relay player_joined, RunCallbacks ticking |
| 25 | Terraria | proxy | x86 | yes | loaded | .NET — requires DisableGPAHook=1 + DisableLLHooks=1 |
| 26 | The Forest | hook | x64 | yes | confirmed | Coordinator confirmed MP |
| 28 | Valheim | hook | x64 | yes | confirmed | Coordinator confirmed MP |

## Init OK but Exits Quickly

| Game | Mode | Arch | Notes |
|------|------|------|-------|
| Human Fall Flat | hook | x86 | Unity, steam_api.dll in Plugins/ not Plugins/x86/ — needs Goldberg config |
| Noita | hook | x86 | Custom engine (Lua+SDL2), all hooks installed, exits quickly |
| Overcooked 2 | hook | x86 | Unity, all hooks installed, exits quickly — needs Goldberg config |

## Crashes / Blocked

| Game | Mode | Arch | Issue | Notes |
|------|------|------|-------|-------|
| Bodycam | — | x86 | EOS only | No Steam API — uses EOSSDK-Win64-Shipping.dll, needs EOS-specific patching |
| Raft | hook | x64 | PlayFab blocked | Server rejects LoginWithCustomID — no client-side fix |

## Not Installed / Untested

| Game | Mode | Arch | Notes |
|------|------|------|-------|
| A Little To The Left | hook | x64 | Puzzle, limited MP — not installed |
| Yunyun Syndrome | hook | x64 | Rhythm game — not installed |

## Confirmed Multiplayer

These games have confirmed working multiplayer (relay connection or coordinator verification):

1. Moon Sweepers — relay player_joined
2. Stardew Valley — relay MP confirmed
3. Teardown — relay player_joined + RunCallbacks
4. Bread and Fred — coordinator confirmed
5. Lethal Company — coordinator confirmed
6. The Forest — coordinator confirmed
7. Valheim — coordinator confirmed
8. Risk of Rain 2 — relay player_joined
9. PEAK — relay player_joined

## Known Blockers

### PlayFab Server-Side Block (Raft)
Server rejects `LoginWithCustomID` for TitleId 475A1. No client-side fix possible.

### UE5 + EOS (Palworld — FIXED)
Previously crashed during R19 testing. With the latest build (R22, with LL hook removal fix), Palworld now runs successfully: 1.1GB loaded, ISteamMatchmaking patched, RunCallbacks ticking.

### .NET CLR Conflict (Terraria — FIXED)
GetProcAddress hook conflicts with .NET CLR's internal DLL loading. Fixed with `DisableGPAHook=1` and `DisableLLHooks=1` INI options. Proxy callback hooks still work without GPA/LL hooks.

### EOS-Only Games (Bodycam)
No Steam API — uses Epic Online Services SDK exclusively. Needs EOS-specific patching approach.

## Architecture Distribution

- **x64 hook mode**: 22 games
- **x64 proxy mode**: 2 games (Project Zomboid, Hearts of Iron 4)
- **x86 hook mode**: 5 games (Castle Crashers, Human Fall Flat, Noita, Overcooked 2, Terraria)
- **dinput8 proxy**: 1 game (Castle Crashers)
- **EOS only**: 1 game (Bodycam)
