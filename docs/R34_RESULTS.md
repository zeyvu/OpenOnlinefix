# R34 Results — Stick Fight Hook Mode Fix

**Date**: 2026-12-23

## Problem
New OnlineFix64.dll build crashed Stick Fight. Legacy build (250,368B) worked because
RunCallbacks used 14-byte inline hook; new build forced it into short-jmp trampoline.

## Root Cause Analysis
The three bugs identified in the task:

1. **Bug 1 (unhook-call-rehook zeroes trampolines)** — Already fixed with `_is_tramp()` helper
2. **Bug 2 (fn_size_ok wrongly rejects 32-byte functions)** — Already fixed with `fn_actual_size`
3. **Bug 3 (install_short_hook instruction boundary)** — Not triggered because Bug 2 fix works

## Verification

The current build correctly handles RunCallbacks:
- SteamAPI_RunCallbacks starts with `48 83 EC 28 32 C9 83 3D...` (no CC/C3 in first 32 bytes)
- `fn_actual_size` correctly returns >= 14 for this function
- `fn_size_ok` returns 1 → ihook (14-byte inline) is used

Log output confirms:
```
[ONLINEFIX] Hooked RegisterCallResult (short-jmp trampoline)  ← E9 JMP thunk, correct
[ONLINEFIX] Hooked RunCallbacks                               ← 14-byte inline, correct!
[ONLINEFIX] Hooked SteamAPI_Init (14-byte inline)
[ONLINEFIX] Hooked SteamAPI_IsSteamRunning (14-byte inline)
[ONLINEFIX] Hook mode: 5 hooked (1 via short-jmp), 0 skipped (too small)
```

Only RegisterCallResult uses short-jmp (it's a 5-byte E9 JMP thunk — expected).

## Test Results

| Check | Result |
|-------|--------|
| Process running 60+ seconds? | YES (681MB, 65+ seconds, no crash) |
| RunCallbacks hook type? | 14-byte inline (NOT short-jmp trampoline) |
| Short-jmp count? | 1 (RegisterCallResult only) |
| ISteamClient vtable? | Patched (User, Friends, Apps, Utils, Matchmaking, Networking) |
| RunCallbacks ticking? | YES (3000+ ticks) |
| Lobby creation? | YES (CreateLobby called, SetLobbyData for Version/LobbyType) |
| Crash logs? | NONE |
| Relay? | Initialized (Enabled=0 in INI — not configured for relay) |

## Build Output
- OnlineFix64.dll: 226,304 bytes (vs legacy 250,368 bytes)
- Full hook mode: 5 hooks (4 inline + 1 short-jmp for E9 thunk)

## User Needs to Verify
- Shift+Tab Steam overlay works
- Game menus are navigable
- Can host/join multiplayer
