# R32 Results — Bodycam/Rust EOS Testing + Documentation

**Date**: 2026-12-23

## Honest Assessment

**Worker limitation**: Cannot interact with game GUIs. Cannot see menus, error dialogs, or
whether a game gets past loading screens. Can only verify: process alive, memory usage, log contents.

## Bodycam (2406770)

| Check | Result |
|-------|--------|
| Process running? | YES (2.2GB, Bodycam-Win64-Shipping.exe) |
| Steam hooks? | REAL VALVE, Hook mode: 32 hooks |
| ISteamMatchmaking? | 17 hooks patched |
| RunCallbacks ticking? | YES (4 ticks in 60s) |
| Relay connected? | YES (AppID=2406770) |
| EOS proxy loaded? | YES |
| EOS exports forwarded? | 685 |
| AntiCheat stubbed? | YES (fake handle returned) |
| EOS_Connect_Login? | NOT CALLED this session (was called in R30) |
| DeviceId login SUCCESS? | NOT OBSERVED (login not triggered yet) |
| Main menu reached? | UNKNOWN (cannot see GUI) |
| "Connection to Steam FAILED"? | UNKNOWN (cannot see GUI) |

**EOS Proxy Log**:
```
EOS Proxy loaded, DeviceIdAuth=1
Loaded original EOS (own dir): ...EOSSDK-Win64-Shipping_o.dll
Resolved 685 forwarded exports
EOS_Platform_Create intercepted
Real EOS platform: 0000023919007B50
EOS_Platform_GetAntiCheatClientInterface -> fake handle
```

**Notes**: The game loads and runs at 2.2GB. EOS platform is created and anti-cheat is stubbed.
However, `EOS_Connect_Login` was not intercepted in this 60-second test — the game may be stuck
at a loading screen or showing an error dialog before reaching the EOS login phase. The user
previously reported "Connection to Steam FAILED" — this test cannot confirm whether that's resolved.

## Rust (252490)

| Check | Result |
|-------|--------|
| Process running? | YES (3.4GB, RustClient.exe) |
| EAC bypass? | YES (launched via stub) |
| Steam hooks? | REAL VALVE, Hook mode: 32 hooks |
| ISteamMatchmaking? | Patching initiated |
| Relay connected? | YES (AppID=252490) |
| EOS proxy loaded? | NO LOG (EOS SDK not called during startup) |
| Main menu reached? | UNKNOWN (cannot see GUI) |

**Notes**: Rust launches through our EAC bypass stub and runs at 3.4GB with all Steam hooks working.
The EOS SDK proxy is in place but was never called — Rust may only load EOS when connecting to a
server, not at startup. The user needs to manually test if the main menu appears.

## Raft (648800)

| Check | Result |
|-------|--------|
| Process running? | YES (1.0GB, Raft.exe) |
| Steam hooks? | REAL VALVE, Hook mode: 32 hooks |
| ISteamMatchmaking? | 17 lobby hooks |
| ISteamNetworking? | 6 P2P hooks |
| Relay connected? | YES (AppID=648800) |
| Main menu reached? | UNKNOWN (cannot see GUI) |
| Can create lobby? | UNKNOWN (cannot interact with GUI) |

**Notes**: Raft runs at 1.0GB with the full hook suite — 32 Steam hooks, 17 matchmaking hooks,
6 P2P networking hooks. This is the most hooks of any game tested. The relay is connected. The
user needs to manually test if they can navigate to multiplayer and create/join worlds.

## Documentation Created

- `docs/EOS_BYPASS_TECHNIQUE.md` — full documentation of EOS proxy architecture, DeviceId auth
  flow, anti-cheat stubbing, configuration, and deployment
