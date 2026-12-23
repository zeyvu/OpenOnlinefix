# Game Compatibility Summary

Updated: 2026-12-23 (post-R26, user-verified)

## Overview

- **Total tested**: 38 games
- **MP confirmed** (played with others): 6 games
- **Functional** (game works, lobby creation works, MP untested with 2nd player): 5 games
- **Patch loads but MP broken or untested**: 16 games
- **Game broken** (crashes, errors, exits): 6 games
- **Can't patch** (no Steam API): 5 games

## MP Confirmed (played with others)

| # | Game | Mode | Arch | How confirmed |
|---|------|------|------|---------------|
| 1 | Bread and Fred | hook | x64 | 2 players tested |
| 2 | Lethal Company | hook | x64 | Public lobby joinable |
| 3 | R.E.P.O | hook | x64 | Online play works (Photon bypass) |
| 4 | Stardew Valley | hook | x64 | Relay MP + Spacewar invites |
| 5 | The Forest | hook | x64 | Public lobby joinable |
| 6 | Valheim | hook | x64 | Server hosting works |

## Functional (game works, needs 2nd player to fully verify)

User confirmed the game runs and you can interact with online features:

| # | Game | Mode | Arch | User notes |
|---|------|------|------|------------|
| 7 | Cuphead | hook | x64 | Works, relay connected |
| 8 | Stick Fight | hook | x64 | Can make a lobby |
| 9 | Moon Sweepers | hook | x64 | Relay player_joined received |
| 10 | Teardown | hook | x64 | Relay player_joined received |
| 11 | Risk of Rain 2 | hook | x64 | Relay player_joined received |

## Patch Loads, MP Not User-Tested

Worker logs show hooks installed and relay connected, but user hasn't personally tested these:

| # | Game | Mode | Arch | Worker log status |
|---|------|------|------|-------------------|
| 12 | Deep Rock Galactic | hook | x64 | Relay connected, 17 matchmaking hooks |
| 13 | Factorio | hook | x64 | Hooks work, server-side ticket check may block |
| 14 | Gamble With Friends | hook | x64 | Relay connected, player_joined |
| 15 | Golf With Your Friends | hook | x64 | 17 matchmaking hooks, ManualDispatch ticking |
| 16 | Hearts of Iron 4 | proxy | x64 | Hooks work, Lua crash is game-specific |
| 17 | Human Fall Flat | hook | x86 | Needs DisableGPAHook=1 + `-no-vr` |
| 18 | Necesse | hook | x64 | Relay connected, Java |
| 19 | Noita | hook | x86 | Needs DisableGPAHook=1 + real AppID |
| 20 | Phasmophobia | hook | x64 | 17 matchmaking hooks, needs VR runtime |
| 21 | Project Zomboid | proxy | x64 | Relay connected, Java |
| 22 | Ravenswatch | hook | x64 | EOS proxy deployed |
| 23 | RV There Yet | hook | x64 | UE5, EOS (RedpointEOS) |
| 24 | Satisfactory | hook | x64 | UE5, 1.4GB loaded |
| 25 | Terraria | proxy | x86 | Relay connected, .NET DisableGPAHook fix |

## Game Broken (user-verified issues)

| # | Game | Arch | Problem |
|---|------|------|---------|
| 26 | Barotrauma | x64 | "Error starting Steam client" — MP features disabled |
| 27 | Core Keeper | x64 | Stuck on loading screen |
| 28 | Defilade | x64 | Uses Steam library license (shows as playing your copy) |
| 29 | Dome Keeper | x64 | "ConnectToGlobalUser failed" — ownership check fails |
| 30 | PlateUp | x64 | Crashed on screen |
| 31 | Castle Crashers | x86 | Exits after init |
| 32 | Moving Out 2 | x64 | Exits after 20s |
| 33 | Overcooked 1 | x86 | Exits after 15s |

## Can't Patch (no Steam API)

| # | Game | Arch | Reason |
|---|------|------|--------|
| 34 | Bodycam | x64 | EOS + EAC — no Steam API |
| 35 | Meccha Chameleon | x64 | EOS only (RedpointEOS) |
| 36 | Palworld | x64 | EOS SDK crash during auth |
| 37 | PEAK | x64 | Xbox GDK — not Steam |
| 38 | Raft | x64 | PlayFab server blocks auth |

## Known Issues

### Barotrauma — Steam init failure
Game detects our hook isn't a real Steam client and disables all online features. Needs better Steam client emulation.

### Dome Keeper — Ownership verification
Game calls `ConnectToGlobalUser` which our patch doesn't handle. The game checks if you own it on Steam before launching.

### Defilade — Steam license leak
Patch somehow uses the real Steam library license instead of Spacewar. Game shows as "playing" on your real account.

### Core Keeper — Loading screen hang
Game gets stuck on loading screen. May be related to System.Native stub or NullRef errors.
