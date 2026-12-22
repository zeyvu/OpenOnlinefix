# Proxy DLL Selection Guide

## Overview

OpenOnlineFix uses proxy DLLs to inject into game processes. The proxy DLL is placed in the game directory, loaded automatically by Windows DLL search order, and then loads OnlineFix + other DLLs from `dlllist.txt`.

Three proxy DLLs are available:

| Proxy | Exports | Build Script | Use Case |
|-------|---------|-------------|----------|
| winmm.dll | ~180 | build_winmm_proxy.py | Default — most games load winmm via system DLL chain |
| dinput8.dll | 6 | build_dinput8_proxy.py | Games that import dinput8 but not winmm (e.g. Castle Crashers) |
| version.dll | 17 | build_version_proxy.py | Fallback — version.dll is loaded by nearly all Windows programs |

## Detection Priority

The GUI auto-detects the best proxy by checking the game EXE's PE import table:

1. **winmm.dll** — If the EXE imports `WINMM.DLL`, use winmm proxy (most common)
2. **dinput8.dll** — If the EXE imports `DINPUT8.DLL`, use dinput8 proxy
3. **version.dll** — If the EXE imports `VERSION.DLL`, use version proxy
4. **winmm.dll (default)** — Fallback; winmm.dll is loaded indirectly by most game runtimes

### Why winmm works as default

Most game EXEs are thin launchers that load a runtime DLL:
- **Unity games**: EXE loads `UnityPlayer.dll`, which imports `WINMM.DLL`
- **UE4/UE5 games**: Engine runtime loads winmm indirectly
- **Godot games**: Runtime loads winmm for audio

The proxy DLL in the game directory takes priority over the system copy (Windows DLL search order).

## Deployment

Each proxy renames the original DLL with an `_o` suffix:
- winmm.dll → loads real from `System32\winmm.dll` (system path, not renamed)
- dinput8.dll → loads real from `dinput8_o.dll` (renamed original in game dir), falls back to System32
- version.dll → loads real from `System32\version.dll` (system path, not renamed)

All three proxies share the same loader logic:
1. Read `steam_appid.txt` → set `SteamAppId` and `SteamGameId` env vars
2. Read `dlllist.txt` → load each DLL listed (OnlineFix, SteamOverlay, RelayClient, etc.)
3. Handle `.net` entries → queue managed assemblies for Mono loading
4. Handle `.net.org` entries → backup managed DLLs before replacement
5. Export `LoadManagedAssemblies()` for deferred Mono assembly loading

## DelayFakeAppId

Controls when the real AppID replaces the fake Spacewar (480) AppID:

| Value | Meaning | When to Use |
|-------|---------|------------|
| 0 | Disabled | Most games — set real AppID immediately |
| 1 | Boolean delay | Unity Mono games that validate AppID before SteamAPI_Init |
| 1500 | Millisecond delay | Games needing longer delay (PEAK: Unity Mono + Photon) |
| (AppID) | Real AppID as value | Alternative format (Barotrauma uses 602960) |

### Games using DelayFakeAppId=1
Bread & Fred, Core Keeper, Gamble With Your Friends, Lethal Company, REPO, The Forest, Valheim

### Notes
- DelayFakeAppId is our invention — reference OnlineFix patches don't use it
- Reference OnlineFix DLLs are 7-13 MB monoliths with `.ofme` packed sections; they handle AppID switching internally
- Our modular approach (248 KB OnlineFix + 150-175 KB proxy) requires explicit config

## Per-Game Proxy Selection

| Game | EXE Imports | Proxy | Notes |
|------|------------|-------|-------|
| Castle Crashers | dinput8 | dinput8.dll | x86, D3D9 game, no winmm import |
| Noita | winmm | winmm.dll | x86, directly imports winmm |
| Human Fall Flat | (none) | winmm.dll | UnityPlayer.dll imports winmm |
| Barotrauma | (none) | winmm.dll | .NET 8/coreclr, winmm loaded indirectly |
| Most Unity games | (none) | winmm.dll | UnityPlayer.dll imports winmm + version |
| Most UE4/UE5 | (none) | winmm.dll | Engine loads winmm indirectly |
