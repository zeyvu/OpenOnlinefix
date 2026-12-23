# Game Compatibility Summary

Updated: 2026-12-23 (user-verified)

## Overview

- **Total tested**: 38 games
- **MP confirmed** (2 players tested): 5 games
- **Lobby works** (can make a public match, no 2nd player connected): 11 games
- **Runs but network issues**: 4 games
- **Not personally tested**: 4 games (worker logs only)
- **Game broken**: 9 games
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

| # | Game | Mode | Arch | Notes |
|---|------|------|------|-------|
| 6 | Teardown | hook | x64 | |
| 7 | The Forest | hook | x64 | |
| 8 | Valheim | hook | x64 | |
| 9 | R.E.P.O | hook | x64 | |
| 10 | Project Zomboid | proxy | x64 | |
| 11 | Terraria | proxy | x86 | |
| 12 | Stick Fight | hook | x64 | |
| 13 | Bread and Fred | hook | x64 | EOS proxy |
| 14 | Cuphead | hook | x64 | |
| 15 | Deep Rock Galactic | hook | x64 | Spacewar invites work |
| 16 | RV There Yet | hook | x64 | Relay lobby created, EOS+Steam crossplay |

## Runs But Network Issues

| # | Game | Mode | Arch | Issue |
|---|------|------|------|-------|
| 17 | Golf With Your Friends | hook | x64 | Network issues |
| 18 | Barotrauma | hook | x64 | "Error starting Steam client" — MP disabled |
| 19 | Factorio | hook | x64 | Server-side ticket verification |
| 20 | Raft | hook | x64 | PlayFab server blocks auth |

## Runs But MP Unclear

| # | Game | Mode | Arch | Notes |
|---|------|------|------|-------|
| 21 | Ravenswatch | hook | x64 | Game works, MP navigation unclear (may need tutorial) |

## Not Personally Tested (worker logs only)

| # | Game | Mode | Arch | Worker log status |
|---|------|------|------|-------------------|
| 22 | Noita | hook | x86 | Needs DisableGPAHook=1 |
| 23 | Phasmophobia | hook | x64 | Needs VR runtime |
| 24 | Risk of Rain 2 | hook | x64 | Relay connected |

## Game Broken (user-verified)

| # | Game | Arch | Problem |
|---|------|------|---------|
| 25 | Castle Crashers | x86 | Exits after init |
| 26 | Core Keeper | x64 | Stuck on loading screen |
| 27 | Defilade | x64 | Uses Steam library license (not patched properly) |
| 28 | Dome Keeper | x64 | "ConnectToGlobalUser failed" — ownership check |
| 29 | Hearts of Iron 4 | x64 | Paradox launcher crash (null exit code) |
| 30 | Human Fall Flat | x86 | Blank screen |
| 31 | Moving Out 2 | x64 | Exits after 20s |
| 32 | Overcooked 1 | x86 | Exits after 15s |
| 33 | PlateUp | x64 | Crashed on screen |
| 34 | Satisfactory | x64 | Uses legit Steam license, not Spacewar |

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

### Defilade / Satisfactory — Steam license leak
Patch uses real Steam library license instead of Spacewar.

### Raft — PlayFab server block
Server rejects `LoginWithCustomID` for TitleId 475A1. No client-side fix.

### Factorio — Server-side ticket verification
Server validates Steam auth tickets, blocks Spacewar.

### RV There Yet — Outdated version warning
Shows "Versión desactualizada" but game still runs and lobby creation works.
