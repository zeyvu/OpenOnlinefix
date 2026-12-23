# Game Compatibility Summary

Updated: 2026-12-23 (R24)

## Overview

- **Total tested**: 36 games
- **Confirmed working**: 30 games
- **Init OK / exits quickly**: 1 game (Overcooked 1)
- **Crashes / blocked**: 5 games (Palworld, Meccha Chameleon, Raft, Bodycam, PEAK)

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
| 15 | Noita | hook | x86 | no | loaded | Lua+SDL2, DisableGPAHook=1 + real AppID needed |
| 16 | Phasmophobia | hook | x64 | yes | loaded | 17 matchmaking hooks, needs VR runtime |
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
| 29 | PlateUp | hook | x64 | no | loaded | Unity co-op, Goldberg, 8 proxy hooks, 992MB |
| 30 | Stick Fight | hook | x64 | no | loaded | Unity PvP, Goldberg, 4 proxy hooks, RunCallbacks ticking |
| 31 | Human Fall Flat | hook | x86 | no | loaded | FIXED R24! DisableGPAHook + real AppID + -no-vr, 1.77GB |

## Init OK but Exits Quickly

| Game | Mode | Arch | Notes |
|------|------|------|-------|
| Overcooked 1 | hook | x86 | Actually OC1 (AppID 448510), hooks OK, exits (Goldberg config) |

## Crashes / Blocked

| Game | Mode | Arch | Issue | Notes |
|------|------|------|-------|-------|
| Bodycam | — | x64 | EOS + EAC | No Steam API — uses EOSSDK, needs EAC bypass |
| Meccha Chameleon | — | x64 | EOS only | UE5, RedpointEOS only, no Steam API |
| Palworld | hook | x64 | UE5+EOS crash | Patch loads but game crashes during EOS auth flow |
| PEAK | — | x64 | Xbox GDK | Not a Steam game — uses Xbox GDK, incompatible |
| Raft | hook | x64 | PlayFab blocked | Server rejects LoginWithCustomID — no client-side fix |

## Not Part of Project

These games were patched by the worker without being requested — not part of the test plan:
- A Little To The Left
- Yunyun Syndrome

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

## Known Blockers

### PlayFab Server-Side Block (Raft)
Server rejects `LoginWithCustomID` for TitleId 475A1. No client-side fix possible.

### UE5 + EOS (Palworld)
OnlineFix hooks install correctly (8 hooks, ISteamMatchmaking patched, RunCallbacks ticking). Game crashes 14-19s after start with `EXCEPTION_ACCESS_VIOLATION` in `EOSSDK-Win64-Shipping + 0x1703`. The EOS auth flow fails because Goldberg can't provide valid Steam auth tickets for EOS SDK. Needs EOS auth bypass.

### .NET CLR Conflict (Terraria — FIXED)
GetProcAddress hook conflicts with .NET CLR's internal DLL loading. Fixed with `DisableGPAHook=1` and `DisableLLHooks=1` INI options. Proxy callback hooks still work without GPA/LL hooks.

### EOS-Only Games (Bodycam, Meccha Chameleon)
No Steam API — uses Epic Online Services SDK exclusively. Meccha Chameleon uses RedpointEOS. Needs EOS-specific patching approach.

## Architecture Distribution

- **x64 hook mode**: 24 games
- **x64 proxy mode**: 2 games (Project Zomboid, Hearts of Iron 4)
- **x86 hook mode**: 5 games (Castle Crashers, Human Fall Flat, Noita, Overcooked 1, Terraria)
- **dinput8 proxy**: 1 game (Castle Crashers)
- **EOS only**: 2 games (Bodycam, Meccha Chameleon)
