# Game Status Report

Generated: 2026-12-22 (Round 15)

## Summary

- **Total games installed**: 36 directories in `C:\Games\`
- **Steam games patched**: 32
- **Multiplayer confirmed**: 9
- **Hooks work, needs MP test**: 19
- **Needs work**: 2
- **Blocked**: 2
- **Not Steam games**: 1 (SM64 Coop DX)
- **Not deployed**: 2 (Human Fall Flat, Minecraft Dungeons I & II need investigation)

## Full Status Table

| # | Game | Engine | Arch | Mode | Status | Notes |
|---|------|--------|------|------|--------|-------|
| 1 | Lethal Company | Unity Mono | x64 | Hook | Confirmed MP | Public lobby joinable, Facepunch.Steamworks + Goldberg |
| 2 | Moon Sweepers | Unity IL2CPP | x64 | Hook | Confirmed MP | Relay MP, ManualDispatch, 2 players tested |
| 3 | Stardew Valley | .NET 6 | x64 | Hook | Confirmed MP | Relay MP, Spacewar invites + LAN both work |
| 4 | Teardown | Custom | x64 | Proxy | Confirmed MP | Relay MP, Steamstub DRM, public matches work |
| 5 | Gamble With Your Friends | Unity | x64 | Hook | Confirmed MP | Spacewar invites confirmed |
| 6 | Necesse | Java | x64 | Hook | Confirmed MP | P2P LAN + Spacewar invites |
| 7 | Defilade | Godot 4.7 | x64 | Hook | Confirmed MP | GodotSteam, relay lobbies working |
| 8 | The Forest | Unity Mono | x64 | Hook | Confirmed MP | CSteamworks hook, public lobby works. 172 log lines, 3 Mono temp DLL load fails (normal) |
| 9 | Hearts of Iron IV | Clausewitz | x64 | Hook | Confirmed MP | Launches via hoi4.exe, relay connected, vtable patched |
| 10 | R.E.P.O | Unity Mono | x64 | Hook | Hooks work | Photon CustomAuth, PhotonAuthBypass.dll installed |
| 11 | Core Keeper | Unity 6 | x64 | Hook | Hooks work | System.Native stub, loads to menu, 2 non-fatal NullRefs |
| 12 | Ravenswatch | Custom (FMOD) | x64 | Hook | Hooks work | EOS proxy (651 exports), relay configured |
| 13 | RV There Yet | UE5 | x64 | Hook | Hooks work | EOS proxy (RedpointEOS), no Steam API |
| 14 | Bread & Fred | Unity + EOS | x64 | Hook | Hooks work | EOS proxy, rebuilt with short-jmp, config fixed |
| 15 | Overcooked 2 | Unity | x86 | Hook | Hooks work | x86, hooks installed, needs MP test |
| 16 | Phasmophobia | Unity IL2CPP | x64 | Hook | Hooks work | Unity Cloud auth blocks online |
| 17 | Project Zomboid | Java | x64 | Proxy | Hooks work | Must launch via .bat, relay loaded |
| 18 | Terraria | .NET | x86 | Hook | Hooks work | ManualDispatch patching, relay loaded |
| 19 | Factorio | Custom | x64 | Hook | Hooks work | Server-side ticket verification blocks relay MP |
| 20 | PEAK | Unity Mono | x64 | Hook | Hooks work | Photon + EOS + Steamworks.NET, PhotonAuthBypass deployed |
| 21 | Risk of Rain 2 | Unity Mono | x64 | Hook | Hooks work | Facepunch + EOS + PlayFab + Discord |
| 22 | Deep Rock Galactic | UE4 | x64 | Hook | Hooks work | Pure Steam, Goldberg (1019 exp) |
| 23 | Barotrauma | .NET 8 | x64 | Hook | Hooks work | Facepunch.Steamworks, Goldberg (1089 exp) |
| 24 | Castle Crashers | Custom (D3D9) | x86 | Hook | Hooks work | Pure Steam co-op, may need alt proxy (no winmm import) |
| 25 | Noita | Lua+SDL2+FMOD | x86 | Hook | Hooks work | Imports WINMM, hook mode works, limited native MP |
| 26 | Satisfactory | UE5 | x64 | Hook | Hooks work | EOS proxy deployed, dedicated server support |
| 27 | Human Fall Flat | Unity Mono | x86 | Hook | Hooks work | Pure Steam P2P, Goldberg (842 exp) |
| 28 | Golf With Your Friends | Unity IL2CPP | x64 | Hook | Hooks work | Pure Steam, Steamworks.NET, Goldberg (1069 exp) |
| 29 | Valheim | Unity | x64 | Hook | Needs work | PlayFab Party + Xbox GDK, 16 hooks skipped |
| 30 | Dome Keeper | Godot | x64 | Hook | Needs work | Native PlayFab (not managed), needs PlayFab bypass |
| 31 | Bodycam | UE5 | x64 | Hook | Blocked (EAC) | EAC bypass needed + EOS auth |
| 32 | Raft | Unity Mono | x64 | Hook | Blocked (PlayFab) | PlayFabBypass.dll deployed, needs test |

## Non-Patched Games

| Game | Reason |
|------|--------|
| SM64 Coop DX | N64 ROM co-op mod, uses Discord SDK, not a Steam game |
| Human Fall Flat | Not downloaded / empty directory |
| Minecraft Dungeons | UE4, no steam_api DLLs found, needs investigation |
| Minecraft Dungeons II | UE4, no steam_api DLLs found, needs investigation |

## Log Analysis

Most games have no logs (logs were cleared in R13 mass redeploy). Two games have logs from previous runs:

### The Forest (172 lines)
- Goldberg detected, proxy mode
- 12 hooks installed
- 3 "errors": Mono temp DLL loads failing (err=126) - normal behavior, not actual errors
- Status: **Working**

### Bodycam (7102 lines)
- 40 hooks installed via GPA
- Extremely verbose due to GPA tick logging (thousands of lines)
- No actual errors, just excessive vlog output
- R14-Task 2 release build will fix this
- Status: **Blocked by EAC** (not a logging issue)

## Games Missing DLLs

| Game | Issue | Action |
|------|-------|--------|
| Human Fall Flat | Empty directory, game not downloaded | Need to download |
| SM64 Coop DX | Not a Steam game | No action needed |
| Minecraft Dungeons | No steam_api DLLs, may use Xbox/PlayFab only | Investigate |
| Minecraft Dungeons II | No steam_api DLLs | Investigate |
