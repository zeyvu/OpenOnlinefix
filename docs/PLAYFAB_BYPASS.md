# PlayFab Auth Bypass

## Overview

PlayFab is Microsoft's game backend service used by games like Raft and Valheim. When a game authenticates through PlayFab, the server verifies the Steam session ticket and sees AppID 480 (Spacewar) instead of the real game AppID — causing authentication to fail.

## How Original OnlineFix Handles PlayFab

Based on analysis of Raft and Valheim reference patches in `other-ofme-games/`:

### Key Discovery: Managed Code Injection

PlayFab in Unity games is a **managed (.NET) assembly**, not a native DLL. The `PlayFab.dll` found in `Raft_Data/Managed/` imports only `mscoree.dll` and has zero native exports. This means a native proxy DLL approach (like our EOS proxy) **cannot work**.

The original OnlineFix uses managed code injection via `dlllist.txt`:

```
SteamOverlay64.dll
OnlineFix64.dll
MonoBleedingEdge\EmbedRuntime\mono-2.0-bdwgc.dll
Raft_Data\Managed\com.rlabrecque.steamworks.net.net.org
Raft_Data\Managed\PlayFab.net.org
Custom.net
StubDRM64.dll
```

**How it works:**
1. Load Mono runtime (`mono-2.0-bdwgc.dll`)
2. The `.net.org` entries signal the original DLL was renamed (`.dll` → `.net.org`)
3. A patched replacement DLL takes its place
4. `Custom.net` loads `Custom.dll` (2.2MB managed assembly) that patches PlayFab auth
5. `Custom.dll` is identical across Raft and Valheim (same 2,202,624 bytes)

### Why Server-Side Auth Cannot Be Bypassed Client-Side

PlayFab auth flow:
1. Game gets Steam session ticket (via `ISteamUser::GetAuthSessionTicket`)
2. Game sends ticket to PlayFab servers
3. PlayFab verifies ticket with Valve's servers
4. Valve responds: "This ticket is for AppID 480 (Spacewar)"
5. PlayFab rejects: expected Raft (648800) or Valheim (892970)

No client-side hook can change what Valve tells PlayFab's servers. The original OnlineFix `Custom.dll` likely works by either:
- Skipping PlayFab auth entirely and faking a local session
- Using a modified PlayFab endpoint
- Patching the managed PlayFab SDK to accept offline mode

## Our Implementation

### Build Script: `build_playfab_proxy.py`

Generates two components:

1. **Custom.dll** (managed C# assembly) — PlayFab auth bypass loaded via Mono injection
2. **PlayFabHelper64.dll** (native DLL) — Optional helper, loaded via dlllist.txt

### Usage

```bash
# Build only
python -I build_playfab_proxy.py

# Build + scan game
python -I build_playfab_proxy.py --game-dir "C:\Games\Raft"

# Build + deploy
python -I build_playfab_proxy.py --game-dir "C:\Games\Raft" --deploy
```

### Build Output

```
build/Custom.dll            — Managed PlayFab bypass assembly
build/PlayFabHelper64.dll   — Native helper DLL
build/PlayFabBypass.cs      — Generated C# source
build/playfab_helper.c      — Generated C source
```

### Deployment

When deployed to a game directory:

1. `PlayFab.dll` backed up as `PlayFab.dll.bak`
2. `Steamworks.NET.dll` backed up as `.bak` (if present)
3. `Custom.dll` copied to Managed folder
4. `[PlayFabWrapper]` section added to `OnlineFix.ini`
5. `dlllist.txt` entries printed for manual addition

### OnlineFix.ini Config

```ini
[PlayFabWrapper]
BypassAuth=1
```

## Affected Games

| Game | AppID | PlayFab DLLs | Custom.dll Size | Status |
|------|-------|-------------|-----------------|--------|
| Raft | 648800 | PlayFab.dll (966KB) | 2,202,624 | Server-side auth blocks online |
| Valheim | 892970 | (via BepInEx/mods) | 2,202,624 | Server-side auth blocks online |

## Technical Notes

- The `.net.org` extension in dlllist.txt is a convention: original DLL renamed, patched version takes its place
- `Custom.net` entry loads `Custom.dll` into the Mono runtime
- Both Raft and Valheim use the **exact same** `Custom.dll` binary (2,202,624 bytes)
- The original OnlineFix `Custom.dll` is a managed assembly (imports only `mscoree.dll`)
- Our generated `Custom.dll` is much smaller (~5KB) as it's a minimal bypass framework
- Full PlayFab auth bypass would require reverse-engineering the original `Custom.dll`

## Limitations

1. **Online multiplayer will NOT work** — PlayFab server-side auth rejects Spacewar tickets
2. Our `Custom.dll` provides the bypass framework but not the full PlayFab API shim
3. The original OnlineFix `Custom.dll` (2.2MB) contains much more comprehensive patches
4. Games using IL2CPP (compiled to native) instead of Mono cannot use managed injection
