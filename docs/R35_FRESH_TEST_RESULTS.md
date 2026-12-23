# R35 Results — Fresh Game Tests with New OnlineFix64.dll (226,304B)

**Date**: 2026-12-23

## Test DLL
OnlineFix64.dll 226,304 bytes (new build with fn_size_ok fix, trampoline safety, flat API hook removal)

## Results Summary

| Game | AppID | Result | RunCallbacks Hook | Hooks | Relay | Stable 60s? |
|------|-------|--------|-------------------|-------|-------|-------------|
| Bread & Fred | 1607680 | **FAIL** — EOS auth error | 14-byte inline | 9 (0 short-jmp) | N/A (exited) | NO |
| Stardew Valley | 413150 | **PASS** — hosting works | 14-byte inline | 9 (0 short-jmp) | CONNECTED | YES (355MB) |
| Lethal Company | 1966720 | **PASS** — running stable | 14-byte inline | 9 (0 short-jmp) | CONNECTED | YES (794MB) |

## Bread & Fred (1607680) — FAIL

**Cause**: EOS authentication failure, NOT a hook mode issue.

The game uses Epic Online Services (EOSSDK-Win64-Shipping.dll) for multiplayer. It attempts
Steam ticket authentication to EOS, which fails because we're on Spacewar AppID 480:

```
SteamToken: 14000000...
Error logging in. [ConnectExternalTokenValidationFailed]
Failed to login
```

The game exits after the EOS login failure. The OnlineFix hooks loaded correctly (REAL VALVE,
9 hooks, RunCallbacks 14-byte inline, 0 short-jmp). **Needs EOS proxy deployment** (like Bodycam/Rust)
to bypass EOS auth with DeviceId login.

**User report**: "can't access online features" — confirmed, EOS auth blocks online.

## Stardew Valley (413150) — PASS

Running 355MB, stable 60+ seconds. Full hook suite:
- REAL VALVE detection (SizeOfImage=300KB, 1053 exports)
- Full hook mode: 9 hooks, 0 short-jmp
- RunCallbacks: **14-byte inline** (correct!)
- ISteamClient vtable: User, Friends, Apps, Utils, Matchmaking, Networking
- Relay: CONNECTED (players_online=1)
- 3000+ RunCallbacks ticks

**User report**: "works, can even host a match" — full multiplayer confirmed.

Note: Stardew Valley.exe doesn't import winmm.dll directly, but the winmm proxy still loads
correctly through the runtime dependency chain.

## Lethal Company (1966720) — PASS

Running 794MB, stable 60+ seconds. Full hook suite:
- REAL VALVE detection (SizeOfImage=272KB, 995 exports)
- Full hook mode: 9 hooks, 0 short-jmp
- RunCallbacks: **14-byte inline** (correct!)
- Relay: CONNECTED (players_online=2)
- ISteamClient vtable patching not observed in 60s (game still loading mono assemblies)
- No crash logs

## Key Findings

1. **New DLL hook mode works**: All 3 games correctly use 14-byte inline for RunCallbacks.
   Zero short-jmp trampolines for normal functions — only E9 JMP thunks get short-jmp.

2. **SteamAPI_Init uses 5-byte short JMP**: In all 3 games, SteamAPI_Init is a 7-byte function
   (`33 C9 E9 xx xx xx xx`) — an XOR+JMP thunk. The 5-byte short hook handles this correctly.

3. **Bread & Fred needs EOS proxy**: The game's online features depend on EOS, not just Steam.
   Deploy EOSSDK-Win64-Shipping.dll proxy with DeviceIdAuth=1 to fix.
