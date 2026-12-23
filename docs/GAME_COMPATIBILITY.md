# Game Compatibility Summary

Updated: 2026-12-23 (R26)

## Overview

- **Total tested**: 38 games (Cuphead, Moving Out 2 added in R26)
- **Multiplayer confirmed** (tested with 2+ players): 9 games
- **Relay connected** (strong MP indicators, needs 2nd player to verify): 12 games
- **Patch loads, game runs** (MP not yet tested): 9 games
- **Exits after init**: 3 games (Castle Crashers, Moving Out 2, Overcooked 1)
- **Crashes / blocked**: 5 games

## Multiplayer Confirmed

These games have been tested with 2+ players and online play works:

| # | Game | Mode | Arch | How confirmed |
|---|------|------|------|---------------|
| 1 | Bread and Fred | hook | x64 | Tested with 2 players |
| 2 | Lethal Company | hook | x64 | Public lobby joinable |
| 3 | Moon Sweepers | hook | x64 | Relay player_joined received |
| 4 | Risk of Rain 2 | hook | x64 | Relay player_joined received |
| 5 | Stardew Valley | hook | x64 | Relay MP + Spacewar invites |
| 6 | Teardown | hook | x64 | Relay player_joined + RunCallbacks |
| 7 | The Forest | hook | x64 | Public lobby joinable |
| 8 | Valheim | hook | x64 | Server hosting works |
| 9 | R.E.P.O | hook | x64 | Online play confirmed (Photon auth bypass) |

## Relay Connected (R25/R26 verified)

Patch loads, relay server connected. Some also have ISteamMatchmaking patched. Needs a second player to fully verify MP:

| # | Game | Mode | Arch | Relay | Matchmaking | Notes |
|---|------|------|------|-------|-------------|-------|
| 10 | Barotrauma | hook | x64 | connected | on menu nav | R26: relay connected after enabling |
| 11 | Cuphead | hook | x64 | connected | on menu nav | R26: NEW, 422MB, RunCallbacks ticking |
| 12 | Core Keeper | hook | x64 | waiting* | **17 hooks auto** | ISteamMatchmaking patched on startup, relay pump timing issue |
| 13 | Deep Rock Galactic | hook | x64 | connected | **17 hooks auto** | heartbeat_ack received |
| 14 | Dome Keeper | hook | x64 | connected | on menu nav | R26: relay connected after enabling |
| 15 | Gamble With Friends | hook | x64 | connected | **17 hooks auto** | player_joined received |
| 16 | Golf With Your Friends | hook | x64 | connected | **17 hooks auto** | ManualDispatch ticking |
| 17 | Necesse | hook | x64 | connected | **17 hooks auto** | Java steamworks4j |
| 18 | PlateUp | hook | x64 | connected | on menu nav | R26: player_joined received |
| 19 | Project Zomboid | proxy | x64 | connected | **17 hooks auto** | Java Azul JVM |
| 20 | Stick Fight | hook | x64 | connected | on menu nav | R26: relay connected after enabling |
| 21 | Terraria | proxy | x86 | connected | **17 hooks auto** | .NET DisableGPAHook |

\* Core Keeper: relay enabled and ISteamMatchmaking patched, but relay pump not triggered (timing)

## Patch Loads, Game Runs (MP not tested)

Patch injects, game runs. Relay not yet tested or needs manual GUI interaction:

| # | Game | Mode | Arch | Notes |
|---|------|------|------|-------|
| 22 | Defilade | hook | x64 | Godot 4.7, relay waiting — no pump calls on startup |
| 23 | Factorio | hook | x64 | Server-side ticket verification may block MP |
| 24 | Hearts of Iron 4 | proxy | x64 | Paradox, Lua crash is game-specific |
| 25 | Human Fall Flat | hook | x86 | DisableGPAHook=1 + `-no-vr`, no relay test |
| 26 | Noita | hook | x86 | DisableGPAHook=1 + real AppID, no relay test |
| 27 | Phasmophobia | hook | x64 | 17 matchmaking hooks, needs VR runtime |
| 28 | Ravenswatch | hook | x64 | EOS proxy deployed |
| 29 | RV There Yet | hook | x64 | UE5, EOS (RedpointEOS) |
| 30 | Satisfactory | hook | x64 | UE5, 1.4GB loaded |

## Init OK but Exits Quickly

| Game | Mode | Arch | Notes |
|------|------|------|-------|
| Castle Crashers | dinput8 | x86 | Hooks load, relay enabled, exits before connection |
| Moving Out 2 | hook | x64 | R26: NEW, relay connected but game exits (Goldberg config) |
| Overcooked 1 | hook | x86 | Actually OC1 (AppID 448510), hooks OK, exits (Goldberg config) |

## Crashes / Blocked

| Game | Mode | Arch | Issue | Notes |
|------|------|------|-------|-------|
| Bodycam | — | x64 | EOS + EAC | No Steam API — uses EOSSDK, needs EAC bypass |
| Meccha Chameleon | — | x64 | EOS only | UE5, RedpointEOS only, no Steam API |
| Palworld | hook | x64 | UE5+EOS crash | Patch loads but game crashes during EOS auth flow |
| PEAK | — | x64 | Xbox GDK | Not a Steam game — uses Xbox GDK, incompatible |
| Raft | hook | x64 | PlayFab blocked | Server rejects LoginWithCustomID — no client-side fix |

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

- **x64 hook mode**: 26 games (Cuphead, Moving Out 2 added R26)
- **x64 proxy mode**: 2 games (Project Zomboid, Hearts of Iron 4)
- **x86 hook mode**: 5 games (Castle Crashers, Human Fall Flat, Noita, Overcooked 1, Terraria)
- **dinput8 proxy**: 1 game (Castle Crashers)
- **EOS only**: 2 games (Bodycam, Meccha Chameleon)
