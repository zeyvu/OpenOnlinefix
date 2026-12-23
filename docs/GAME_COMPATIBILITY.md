# Game Compatibility Summary

Updated: 2026-12-23 (R25)

## Overview

- **Total tested**: 36 games
- **Multiplayer confirmed** (tested with 2+ players): 9 games
- **Relay connected + matchmaking hooked** (strong MP indicators, needs 2nd player): 7 games
- **Patch loads, game runs** (MP not yet tested): 15 games
- **Exits after init**: 1 game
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

## Relay Connected + Matchmaking Hooked (R25 verified)

Patch loads, relay server connected, ISteamMatchmaking vtable patched. Strong indicators MP would work with a second player:

| # | Game | Mode | Arch | R25 findings |
|---|------|------|------|--------------|
| 10 | Deep Rock Galactic | hook | x64 | Relay connected, heartbeat_ack, ISteamMatchmaking 17 hooks |
| 11 | Gamble With Friends | hook | x64 | Relay connected, player_joined, ISteamMatchmaking 17 hooks |
| 12 | Golf With Your Friends | hook | x64 | ISteamMatchmaking 17 hooks, ManualDispatch ticking (relay was disabled) |
| 13 | Necesse | hook | x64 | Relay connected, ISteamMatchmaking 17 hooks, Java steamworks4j |
| 14 | Project Zomboid | proxy | x64 | Relay connected, ISteamMatchmaking 17 hooks, Java Azul JVM |
| 15 | R.E.P.O | hook | x64 | ISteamMatchmaking 17 hooks, ManualDispatch ticking (uses Photon) |
| 16 | Terraria | proxy | x86 | Relay connected, ISteamMatchmaking 17 hooks, .NET DisableGPAHook |

## Patch Loads, Game Runs (MP not tested)

Patch injects successfully and game runs. No ISteamMatchmaking activity observed on startup — needs manual GUI interaction or second player to verify:

| # | Game | Mode | Arch | Notes |
|---|------|------|------|-------|
| 17 | Barotrauma | hook | x64 | 8 hooks, relay pump active, no matchmaking yet |
| 18 | Castle Crashers | dinput8 | x86 | dinput8 proxy, game exits after init |
| 19 | Core Keeper | hook | x64 | 8 hooks loaded, no RunCallbacks ticks observed |
| 20 | Defilade | hook | x64 | Godot 4.7, relay waiting for pump calls |
| 21 | Dome Keeper | hook | x64 | Godot, 8 hooks, relay waiting (may be single-player focused) |
| 22 | Factorio | hook | x64 | Server-side ticket verification may block MP |
| 23 | Hearts of Iron 4 | proxy | x64 | Paradox, Lua crash is game-specific |
| 24 | Human Fall Flat | hook | x86 | Needs DisableGPAHook=1 + `-no-vr` flag |
| 25 | Noita | hook | x86 | Needs DisableGPAHook=1 + real AppID |
| 26 | Phasmophobia | hook | x64 | 17 matchmaking hooks, needs VR runtime |
| 27 | PlateUp | hook | x64 | Unity co-op, 8 proxy hooks, relay pump active |
| 28 | Ravenswatch | hook | x64 | EOS proxy deployed |
| 29 | RV There Yet | hook | x64 | UE5, EOS (RedpointEOS) |
| 30 | Satisfactory | hook | x64 | UE5, 1.4GB loaded |
| 31 | Stick Fight | hook | x64 | Unity PvP, 4 proxy hooks, RunCallbacks ticking |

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
