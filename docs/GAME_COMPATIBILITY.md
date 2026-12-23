# Game Compatibility Summary

Updated: 2026-12-23 (user-verified)

## Overview

- **Total tested**: 38 games
- **MP confirmed** (2 players tested): 5 games
- **Lobby works** (can make a public match, no 2nd player connected): 7 games
- **Runs but network issues**: 4 games
- **Not personally tested**: 9 games (worker logs only)
- **Game broken**: 8 games
- **Can't patch**: 5 games

## MP Confirmed (2 players tested)

| # | Game | Mode | Arch |
|---|------|------|------|
| 1 | Lethal Company | hook | x64 |
| 2 | Moon Sweepers | hook | x64 |
| 3 | Stardew Valley | hook | x64 |
| 4 | Gamble With Friends | hook | x64 |
| 5 | Necesse | hook | x64 |

## Lobby Works (can make a public match, no 2nd player connected)

| # | Game | Mode | Arch |
|---|------|------|------|
| 6 | Teardown | hook | x64 |
| 7 | The Forest | hook | x64 |
| 8 | Valheim | hook | x64 |
| 9 | R.E.P.O | hook | x64 |
| 10 | Project Zomboid | proxy | x64 |
| 11 | Terraria | proxy | x86 |
| 12 | Stick Fight | hook | x64 |

## Runs But Network Issues

| # | Game | Mode | Arch | Issue |
|---|------|------|------|-------|
| 13 | Golf With Your Friends | hook | x64 | Network issues |
| 14 | Barotrauma | hook | x64 | "Error starting Steam client" — MP disabled |
| 15 | Factorio | hook | x64 | Server-side ticket verification |
| 16 | Raft | hook | x64 | PlayFab server blocks auth |

## Not Personally Tested (worker logs only)

User hasn't opened these games yet — status based only on automated worker testing:

| # | Game | Mode | Arch | Worker log status |
|---|------|------|------|-------------------|
| 17 | Bread and Fred | hook | x64 | Hooks installed |
| 18 | Cuphead | hook | x64 | Relay connected |
| 19 | Deep Rock Galactic | hook | x64 | Relay connected |
| 20 | Hearts of Iron 4 | proxy | x64 | Hooks work |
| 21 | Human Fall Flat | hook | x86 | Needs DisableGPAHook=1 |
| 22 | Noita | hook | x86 | Needs DisableGPAHook=1 |
| 23 | Phasmophobia | hook | x64 | Needs VR runtime |
| 24 | Ravenswatch | hook | x64 | EOS proxy deployed |
| 25 | Risk of Rain 2 | hook | x64 | Relay connected |
| 26 | RV There Yet | hook | x64 | EOS (RedpointEOS) |
| 27 | Satisfactory | hook | x64 | 1.4GB loaded |

## Game Broken (user-verified or exits)

| # | Game | Arch | Problem |
|---|------|------|---------|
| 28 | Castle Crashers | x86 | Exits after init |
| 29 | Core Keeper | x64 | Stuck on loading screen |
| 30 | Defilade | x64 | Uses Steam library license (not patched properly) |
| 31 | Dome Keeper | x64 | "ConnectToGlobalUser failed" — ownership check |
| 32 | Moving Out 2 | x64 | Exits after 20s |
| 33 | Overcooked 1 | x86 | Exits after 15s |
| 34 | PlateUp | x64 | Crashed on screen |

## Can't Patch (no Steam API)

| # | Game | Arch | Reason |
|---|------|------|--------|
| 35 | Bodycam | x64 | EOS + EAC |
| 36 | Meccha Chameleon | x64 | EOS only (RedpointEOS) |
| 37 | Palworld | x64 | EOS SDK crash |
| 38 | PEAK | x64 | Xbox GDK |

## Known Issues

### Barotrauma — Steam init failure
Game detects our hook isn't a real Steam client. Disables all online features.

### Dome Keeper — Ownership verification
Game calls `ConnectToGlobalUser` which our patch doesn't handle.

### Defilade — Steam license leak
Patch uses real Steam library license instead of Spacewar.

### Raft — PlayFab server block
Server rejects `LoginWithCustomID` for TitleId 475A1. No client-side fix.

### Factorio — Server-side ticket verification
Server validates Steam auth tickets, blocks Spacewar.
