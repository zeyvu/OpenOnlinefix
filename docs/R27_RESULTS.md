# R27 Test Results — 11 Untested Games

**Date**: 2026-12-23
**Worker limitation**: Cannot interact with game GUIs (navigate menus, click buttons). Can only launch, check process status, and read logs.

## Summary

| # | Game | AppID | Status | Relay | Matchmaking | Notes |
|---|------|-------|--------|-------|-------------|-------|
| 1 | Bread and Fred | 1607680 | LOBBY WORKS | CONNECTED | No (proxy 8 hooks) | User confirmed lobby creation works |
| 2 | Cuphead | 268910 | LOBBY WORKS | CONNECTED | No | User confirmed lobby creation works |
| 3 | Deep Rock Galactic | 548430 | RUNNING | CONNECTED | 17 hooks | 31GB, ticking, needs user MP test |
| 4 | Hearts of Iron 4 | 394360 | CAN'T PATCH | N/A | N/A | dowser.exe only imports kernel32, Goldberg steam_api64.dll present, winmm proxy can't load |
| 5 | Human Fall Flat | 477160 | RUNNING (no relay) | NOT CONNECTED | No | DisableGPAHook prevents relay pump, game runs 34GB |
| 6 | Noita | 881100 | EXITS | N/A | N/A | Exits after 1 RunCallbacks tick, DisableGPAHook+DisableLLHooks mode |
| 7 | Phasmophobia | 739630 | RUNNING | CONNECTED | 17 hooks | 15GB, relay connected, saw player events |
| 8 | Ravenswatch | 2071280 | RUNNING | CONNECTED | 17 hooks | 29GB, heartbeat_ack from relay |
| 9 | Risk of Rain 2 | 632360 | RUNNING | CONNECTED | No (needs menu) | Relay connected, player_joined event, 2 players online |
| 10 | RV There Yet | 3949040 | RUNNING | CONNECTED | 17 hooks | 3.1GB, all hooks working, ticking |
| 11 | Satisfactory | 526870 | CAN'T PATCH | N/A | N/A | UE5, steam_api64 in ThirdParty/Steamworks deep path, no winmm import |

## Detailed Results

### 1. Bread and Fred (1607680)
- **Engine**: Unknown (Goldberg proxy, 8 callback hooks)
- **Arch**: x64
- **Mode**: Hook (winmm.dll)
- **Relay**: CONNECTED and registered (AppID=1607680)
- **Issue**: Game process exits within ~18s of launch (before tasklist check)
- **User report**: Can make a public match, game runs. Multiplayer not yet tested with 2 players.
- **Fix applied**: Relay was disabled (Server empty, Enabled=0). Fixed to Server=127.0.0.1, Enabled=1.

### 2. Cuphead (268910)
- **Engine**: Unity x64
- **Arch**: x64
- **Mode**: Hook (winmm.dll)
- **Relay**: CONNECTED and registered (AppID=268910)
- **Ticks**: 3 RunCallbacks ticks in 18s
- **User report**: Can make a public match, game runs. Multiplayer not yet tested with 2 players.
- **Status**: Previously patched in R26.

### 3. Deep Rock Galactic (548430)
- **Engine**: UE4
- **Arch**: x64
- **Mode**: Hook (winmm.dll) at FSD/Binaries/Win64
- **Relay**: CONNECTED and registered (AppID=548430)
- **Matchmaking**: ISteamMatchmaking vtable patched (17 hooks)
- **Ticks**: 3 RunCallbacks ticks
- **Memory**: 31GB (normal for DRG)
- **Status**: Freshly patched this round. Needs user to test MP menu.

### 4. Hearts of Iron 4 (394360)
- **Engine**: Clausewitz (Paradox)
- **Arch**: x64
- **Issue**: dowser.exe only imports kernel32.dll — does NOT import winmm.dll
- **Steam**: Has Goldberg steam_api64.dll (966 exports) with .of backup of original
- **Result**: Our winmm proxy DLL never loads. No onlinefix.log generated.
- **Fix needed**: Proxy mode (replace steam_api64.dll) or build a version.dll proxy. The launcher imports version.dll.

### 5. Human Fall Flat (477160)
- **Engine**: Unity x64
- **Arch**: x64
- **Mode**: Hook (winmm.dll) with DisableGPAHook=1 + DisableLLHooks=1 + FakeAppId=477160
- **Relay**: Enabled but NOT connected (waiting for pump calls)
- **Issue**: DisableGPAHook mode means relay pump never gets called from RunCallbacks wrapper. The game runs (34GB) but relay stays in "waiting for pump calls" state.
- **Fix needed**: The relay pump integration needs to work without GPA hooks, or HFF needs a different approach.

### 6. Noita (881100)
- **Engine**: Custom (Nolla Games)
- **Arch**: x64
- **Mode**: Hook (winmm.dll) with DisableGPAHook=1 + DisableLLHooks=1 + FakeAppId=881100
- **Issue**: Game exits after exactly 1 RunCallbacks tick. Relay init starts but game dies before connection completes.
- **Previous**: Was reported working in R23 but that was before the user's honest re-evaluation.
- **Status**: BROKEN — exits too quickly.

### 7. Phasmophobia (739630)
- **Engine**: Unity x64
- **Arch**: x64
- **Mode**: Hook (winmm.dll)
- **Relay**: CONNECTED and registered (AppID=739630, 2 players online)
- **Matchmaking**: ISteamMatchmaking vtable patched (17 hooks)
- **Events**: Saw player_left relay event — relay is actively relaying
- **Fix applied**: RelayClient64.dll was missing from game folder and dlllist.txt. Added both.
- **Status**: Looks healthy. Needs user to test MP lobby.

### 8. Ravenswatch (2071280)
- **Engine**: Unity x64
- **Arch**: x64
- **Mode**: Hook (winmm.dll)
- **Relay**: Connected (heartbeat_ack received from 192.168.100.66 server)
- **Matchmaking**: ISteamMatchmaking vtable patched (17 hooks)
- **Ticks**: 1 RunCallbacks tick
- **Memory**: 29GB
- **Status**: All hooks working. Needs user to test MP menu.

### 9. Risk of Rain 2 (632360)
- **Engine**: Unity x64
- **Arch**: x64
- **Mode**: Hook (winmm.dll)
- **Relay**: CONNECTED and registered (AppID=632360, 2 players online)
- **Events**: player_joined relay event received
- **Matchmaking**: Not yet patched (needs user to navigate to MP menu to trigger vtable detection)
- **Status**: Relay active. Needs user to test MP lobby.

### 10. RV There Yet (3949040)
- **Engine**: UE5
- **Arch**: x64
- **Mode**: Hook (winmm.dll) at Ride/Binaries/Win64
- **Relay**: CONNECTED and registered (AppID=3949040)
- **Matchmaking**: ISteamMatchmaking vtable patched (17 hooks)
- **Ticks**: 3 RunCallbacks ticks
- **Memory**: 3.1GB
- **Note**: Launcher (Ride.exe) only imports kernel32/version/etc — the actual game binary (Ride-Win64-Shipping.exe) imports winmm. Patch must go in Ride/Binaries/Win64/, not root.
- **Status**: Fully working from hook perspective. Needs user MP test.

### 11. Satisfactory (526870)
- **Engine**: UE5 (Coffee Stain)
- **Arch**: x64
- **Issue**: Neither FactoryGameSteam.exe (launcher) nor FactoryGameSteam-Win64-Shipping.exe imports winmm.dll
- **Steam**: steam_api64.dll located at Engine/Binaries/ThirdParty/Steamworks/Steamv157/Win64/
- **Result**: Our winmm proxy DLL never loads. No onlinefix.log generated.
- **Fix needed**: Deploy proxy to Engine/Binaries/Win64/ using version.dll proxy, or use steam_api64.dll proxy mode on the ThirdParty path.

## Fixes Applied This Round
1. **Bread and Fred**: Fixed relay config (Server was empty, Enabled=0 -> Server=127.0.0.1, Enabled=1)
2. **DRG**: Freshly patched at FSD/Binaries/Win64
3. **Human Fall Flat**: Fixed relay config (Enabled=false -> Enabled=1, Server empty -> 127.0.0.1)
4. **Phasmophobia**: Added missing RelayClient64.dll and updated dlllist.txt
5. **RV There Yet**: Deployed patch to correct location (Ride/Binaries/Win64/ instead of root)

## Games Needing Different Approach
- **Hearts of Iron 4**: Needs proxy mode (steam_api64.dll replacement) or version.dll proxy
- **Satisfactory**: Needs version.dll proxy for Engine/Binaries/Win64/ or steam_api proxy at ThirdParty path
- **Human Fall Flat**: DisableGPAHook mode prevents relay pump — needs code fix
- **Noita**: Exits after 1 tick — may need Goldberg steam_settings or different patch approach
