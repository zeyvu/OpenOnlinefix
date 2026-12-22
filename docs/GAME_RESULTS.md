# Game Test Results

Comprehensive results from all games tested with OpenOnlineFix.

## Summary

- **Online multiplayer confirmed**: 8 games
- **Launches and hooks work** (needs MP test): 8 games
- **Single-player patched**: 5 games
- **Crashes / needs investigation**: 0 games
- **Not compatible**: 1 game

**Total: 22 games tested**

## Full Results Table

| Game | AppID | Engine | Arch | Mode | Third-Party | Hooks | Status | Issues |
|------|-------|--------|------|------|-------------|-------|--------|--------|
| Moon Sweepers | 5335510 | Unity IL2CPP | x64 | Hook | - | 32/0 | Online confirmed | Relay MP, ManualDispatch, 2 players tested |
| How to Fish | 4001890 | Unity Mono | x64 | Hook | - | 32/0 | Online confirmed | Relay MP, StubDRM bypass, 2 players tested |
| Stardew Valley | 413150 | .NET 6 | x64 | Proxy | - | ManualDispatch | Online confirmed | Relay MP, Spacewar invites + LAN both work |
| Teardown | 1167630 | Custom | x64 | Proxy | - | Callback | Online confirmed | Relay MP, Steamstub DRM, public matches work |
| Gamble With Friends | 3892270 | Unity | x64 | Hook | - | - | Online confirmed | Spacewar invites, online confirmed |
| Necesse | 1169040 | Java | x64 | Hook | - | - | Online confirmed | P2P LAN + Spacewar invites, online confirmed |
| Defilade | 5246700 | Godot 4.7 | x64 | Hook | GodotSteam | 10/22 skip | Online confirmed | Relay lobbies work (CreateLobby/RequestLobbyList) |
| Content Warning | 2881650 | Unity | x64 | Hook | Photon | - | Online confirmed | Photon PUN networking |
| Lethal Company | 1966720 | Unity Mono | x64 | Hook | Facepunch | 31/0 | Hooks work | Netcode for GameObjects, DelayFakeAppId=1 |
| R.E.P.O | 3241660 | Unity Mono | x64 | Hook | Photon PUN | 32/0 | Hooks work | DelayFakeAppId=1, all vtable patches |
| Ravenswatch | 2071280 | Custom (FMOD) | x64 | Proxy | EOS | 6 callback | Hooks work | EOS proxy (651 exports), Goldberg, vtable patched |
| RV There Yet | 3949040 | UE5 | x64 | Hook | EOS (RedpointEOS) | 32/0 | Hooks work | EOS proxy, 4 vtable patches |
| The Forest | 242760 | Unity Mono | x64 | Hook | - | 23/0 | Hooks work | Pure Steam, Goldberg (745 exports) |
| Core Keeper | 1621690 | Unity Mono | x64 | Hook | PlayFab, PlayFabParty | 31/0 | Hooks work | Facepunch + PlayFab triple stack, DelayFakeAppId=0 |
| Terraria | 105600 | .NET/Mono | x86 | Proxy | - | ManualDispatch | SP patched | Spacewar 480, callback patching |
| Overcooked 2 | 728880 | Unity | x86 | Hook | - | 23/0 | Hooks work | Fixed x86 DllMain crash, init_stats_paths deferred to lazy init |
| Bread & Fred | 1607680 | Unity + EOS | x86 | Hook | EOS | - | SP patched | EOS proxy built, reaches MP lobby |
| Factorio | 427520 | Custom | x64 | Hook | - | - | SP patched | Server-side ticket verification blocks relay |
| Project Zomboid | 108600 | Java | x64 | Proxy | - | - | SP patched | Must launch via .bat, not EXE |
| Hearts of Iron IV | 394360 | Clausewitz | x64 | Proxy | Paradox | - | SP patched | Paradox launcher required |
| Phasmophobia | 739630 | Unity IL2CPP | x64 | Hook | Photon, Vivox | 6 callback | Hooks work | Goldberg auto-detected (690+ exports), Unity Cloud auth rejects Goldberg tickets (server-side) |
| PEAK | (GDK) | UE5 | x64 | GDK | Xbox GDK | N/A | Incompatible | Xbox GDK (not Steam), needs GDK proxy |

## Per-Game Details

### Online Multiplayer Confirmed

**Moon Sweepers** (5335510) — Unity IL2CPP, hook mode. 32 hooks, ManualDispatch callback patching. Relay multiplayer tested with 2 players. First game to confirm relay lobbies work end-to-end.

**How to Fish** (4001890) — Unity Mono, hook mode. 32 hooks, StubDRM bypass required. Relay multiplayer confirmed with 2 players. Steamstub DRM unpacked automatically.

**Stardew Valley** (413150) — .NET 6, proxy mode. ManualDispatch callback patching for Steamworks.NET. Relay MP and Spacewar invites both work. LAN play also functional.

**Teardown** (1167630) — Custom engine, proxy mode. Steamstub DRM with EXE-swap. Relay MP with public match browsing confirmed working.

**Gamble With Your Friends** (3892270) — Unity, hook mode. Spacewar invites work for online play.

**Necesse** (1169040) — Java game, hook mode. P2P LAN play and Spacewar invites confirmed.

**Defilade** (5246700) — Godot 4.7 + GodotSteam, hook mode. Only 10/32 hooks apply (22 Goldberg stubs too small for 14-byte inline hook). Relay lobbies work: CreateLobby, RequestLobbyList, LobbyMatchList all functional. Previously reported as "incompatible" but relay fixed it.

**Content Warning** (2881650) — Unity + Photon PUN, hook mode. Online multiplayer confirmed.

### Launches and Hooks Work (Needs MP Test)

**Lethal Company** (1966720) — Unity Mono x64, Facepunch.Steamworks, Netcode for GameObjects. 31 hooks, 0 skipped. DelayFakeAppId=1 required for Unity Mono timing. Clean 67-line log.

**R.E.P.O** (3241660) — Unity Mono x64, Photon PUN. 32 hooks, 0 skipped. DelayFakeAppId=1, all ISteam vtable patches applied (User, Matchmaking, Friends, Utils). Clean 69-line log.

**Ravenswatch** (2071280) — Custom engine (FMOD + EOS), proxy mode. 6 callback hooks, ISteamClient vtable hooked. EOS proxy deployed (651 exports, EOS_Platform_Create intercepted). Fixed in R3 from broken proxy DLL to real Goldberg.

**RV There Yet** (3949040) — UE5 x64, EOS (RedpointEOS). 32 hooks, 0 skipped. EOS proxy deployed (651 exports). 4 vtable patches applied.

**The Forest** (242760) — Unity Mono x64, pure Steam networking. 23 hooks, 0 skipped. Goldberg already at root (745 exports). Game runs and hooks work. Deployed via deploy_game.py.

**Core Keeper** (1621690) — Unity Mono x64, Facepunch.Steamworks + PlayFab + PlayFabParty (triple stack). 31 hooks, 0 skipped. DelayFakeAppId must be 0 (=1 causes heap corruption). PlayFab auth bypass not yet tested for MP. 128-line clean log.

### Single-Player Patched

**Terraria** (105600) — .NET/Mono x86, proxy mode. ManualDispatch callback patching. Spacewar 480 AppID. x86 build.

**Overcooked 2** (728880) — Unity x86, pure Steam networking. Previously crashed with STATUS_DLL_INIT_FAILED due to x86 DllMain crash in `init_stats_paths()`. Fixed by deferring stats directory creation to lazy init on first use. Now gets 23 hooks, 0 skipped, init complete. Game runs.

**Phasmophobia** (739630) — Unity IL2CPP x64, Photon + Vivox voice. Goldberg auto-detected (steam_api64.dll has 690+ exports), so flat API hooks are skipped — only 6 callback hooks applied. Game launches without crashing. Unity Cloud Authentication Service rejects Goldberg-generated tickets (server-side validation failure, not our patch). Needs Unity Auth bypass for multiplayer.

**Bread & Fred** (1607680) — Unity x86 + EOS, hook mode. EOS proxy built. Reaches multiplayer lobby but EOS auth may block full MP.

**Factorio** (427520) — Custom engine x64, hook mode. Server-side ticket verification blocks relay multiplayer. Single-player works fine.

**Project Zomboid** (108600) — Java game, proxy mode. Must launch via .bat file, not the EXE directly.

**Hearts of Iron IV** (394360) — Clausewitz engine, proxy mode. Paradox launcher integration required.

### Not Compatible

**PEAK** (GDK) — Uses Xbox GDK (Game Development Kit), not Steam API at all. Has `ProductId` instead of `AppID`, requires Windows Developer Mode. Uses `wdapp.exe` to register as development package. Completely different architecture from Steam-based patches. Would need a dedicated GDK proxy (`xsapi.dll`).

## Engine Breakdown

| Engine | Games | Hook Mode | Proxy Mode |
|--------|-------|-----------|------------|
| Unity Mono | 7 | 7 | 0 |
| Unity IL2CPP | 2 | 2 | 0 |
| .NET / Mono | 2 | 0 | 2 |
| UE5 | 2 | 1 | 0 |
| Custom | 3 | 1 | 2 |
| Godot | 1 | 1 | 0 |
| Java | 2 | 1 | 1 |
| Clausewitz | 1 | 0 | 1 |
| Xbox GDK | 1 | N/A | N/A |

## Third-Party Backend Breakdown

| Backend | Games | Status |
|---------|-------|--------|
| None (pure Steam) | 12 | All work |
| EOS | 3 | Proxy built, intercepting EOS_Platform_Create |
| Photon PUN | 3 | All hook, R.E.P.O has CustomAuthenticationFailed, Phasmophobia has Unity Cloud auth failure |
| PlayFab | 3 | Managed bypass built, auth rejection on Spacewar tickets |
| GodotSteam | 1 | Works via relay lobbies |
| Vivox | 1 | Voice chat in Phasmophobia, not yet tested |
| Xbox GDK | 1 | Not compatible, needs dedicated proxy |

## Automated Test Results (Round 7)

Run via `python -I test_all_games.py --log-only` on 2026-12-22:

| Game | Installed | Log Status | Goldberg | Hooks |
|------|-----------|------------|----------|-------|
| Moon Sweepers | Yes | OK | No | 8 |
| Stardew Valley | Yes | No log | - | - |
| Teardown | Yes | No log | - | - |
| Terraria | Yes | OK | Yes (6cb) | 10 |
| Lethal Company | Yes | OK | Yes (6cb) | 10 |
| R.E.P.O | Yes | OK | Yes (6cb) | 10 |
| Defilade | Yes | OK | No | 10 |
| Core Keeper | Yes | OK | Yes (6cb) | 10 |
| Phasmophobia | Yes | OK | Yes (6cb) | 14 |
| Ravenswatch | Yes | OK | No | 17 |
| RV There Yet | Yes | OK | No | 32 |
| Gamble With Friends | Yes | OK | No | 10 |
| Necesse | Yes | OK | No | 10 |
| Factorio | Yes | OK | No | 10 |
| Project Zomboid | Yes | OK | No | 3 |
| Hearts of Iron IV | Yes | OK | No | 9 |
| The Forest | Yes | OK | Yes (2cb) | 6 |

**15/17 installed games show OK status with working hooks.**
Stardew Valley and Teardown: no log (need redeploy or proxy mode doesn't generate onlinefix.log).

## Known Issues

1. **DelayFakeAppId=1 causes heap corruption** on some games (Core Keeper) — use =0 when Goldberg handles AppID
2. **Unity Cloud Authentication** rejects Goldberg tickets (Phasmophobia) — server-side, needs auth bypass
3. **22/32 Goldberg stubs too small** for 14-byte inline hook (Defilade) — need 5-byte JMP+trampoline
4. **Server-side ticket verification** blocks relay MP (Factorio)
5. **PlayFab auth rejects** Spacewar tickets (Raft, Valheim, Core Keeper MP)
6. **x86 SteamOverlay** tries to load 64-bit GameOverlayRenderer (cosmetic)
7. ~~**x86 DllMain crash**~~ — FIXED: init_stats_paths deferred to lazy init
8. ~~**IL2CPP/Goldberg crash**~~ — FIXED: Goldberg auto-detected, flat API hooks skipped
