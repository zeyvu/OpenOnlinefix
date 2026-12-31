# Third-Party Service Bypasses

Some games use third-party networking/auth services on top of Steam. Even with our Steam proxy working, these services reject Spacewar users. This documents our bypass DLLs for each service.

---

## Table of Contents

1. [Overview](#1-overview)
2. [Photon Auth Bypass](#2-photon-auth-bypass)
3. [PlayFab Auth Bypass](#3-playfab-auth-bypass)
4. [Relay Client (Lobby Discovery)](#4-relay-client-lobby-discovery)
5. [Steam Overlay Loader](#5-steam-overlay-loader)
6. [EOS (Epic Online Services)](#6-eos-epic-online-services)
7. [How to Add a New Bypass](#7-how-to-add-a-new-bypass)

---

## 1. Overview

```
Game ──→ Steam API (our proxy) ──→ Works (Spacewar trick)
  │
  └──→ Third-party service ──→ REJECTS Spacewar tickets
         │
         ├── Photon (Unity multiplayer)
         ├── PlayFab (Microsoft backend)
         ├── EOS (Epic Online Services)
         └── Custom game servers
```

Our bypass DLLs intercept the game's calls to these services and modify the auth method so they don't require valid Steam tickets.

All bypass DLLs are loaded via `dlllist.txt` (Hook Mode) or the proxy's extra DLL loading (Universal Proxy).

---

## 2. Photon Auth Bypass

**File:** `PhotonAuthBypass.dll`
**Builder:** `build_photon_bypass.py`
**For:** Unity Mono games using Photon PUN/Fusion with Steam auth

### The Problem

Photon Networking (by Exit Games) is used by many Unity multiplayer games. When configured with `CustomAuthenticationType.Steam`, the game sends a Steam auth ticket to Photon's servers. Photon validates it with Valve and rejects Spacewar tickets.

### How the Bypass Works

We use the **Mono embedding API** to hook Photon's auth at the C# level:

```
1. DllMain runs → finds mono-2.0-bdwgc.dll (Unity's Mono runtime)
2. Resolves Mono API: mono_get_root_domain, mono_class_from_name, etc.
3. Waits for Photon assemblies to load
4. Finds AuthValues.set_AuthType method
5. Hooks it to force AuthType = None (instead of Steam)
```

```c
// Pseudo-code of the hook
void hooked_AuthValues_set_AuthType(MonoObject* self, int authType) {
    // authType would be 1 (Steam) — force it to 0 (None)
    original_set_AuthType(self, 0);  // CustomAuthenticationType.None
}
```

### Which Games Need It

| Game | Status |
|------|--------|
| Lethal Company | Uses Photon, but works without bypass (Steam relay) |
| Stick Fight | Uses Photon PUN |
| Gang Beasts | Uses Photon (Coatsink platform SDK complicates things) |

### Build & Deploy

```powershell
python build_photon_bypass.py           # builds PhotonAuthBypass.dll (x64)
python build_photon_bypass.py --x86     # 32-bit version
```

Add `PhotonAuthBypass.dll` to `dlllist.txt` or place alongside the proxy DLL.

### Limitations

- Only works for Unity **Mono** games (not IL2CPP)
- Requires the game's Mono runtime DLL (`mono-2.0-bdwgc.dll`)
- Each game's Photon setup may differ — the hook target class/method may need adjustment
- Marked as **SKELETON** — needs per-game testing

---

## 3. PlayFab Auth Bypass

**File:** `PlayFabBypass.dll`
**Builder:** `build_playfab_bypass.py`
**For:** Unity Mono games using PlayFab with Steam login

### The Problem

PlayFab (Microsoft) provides backend services. Games call `PlayFabClientAPI.LoginWithSteam()` which sends a Steam auth ticket to PlayFab servers. PlayFab validates it with Valve and rejects Spacewar.

### How the Bypass Works

Same Mono hooking approach as Photon:

```
1. Find PlayFab SDK assemblies in the Mono runtime
2. Locate PlayFabClientAPI.LoginWithSteam method
3. Hook it to redirect to PlayFabClientAPI.LoginWithCustomID
4. LoginWithCustomID uses a device-unique ID instead of Steam ticket
```

```c
// Instead of:
PlayFabClientAPI.LoginWithSteam(steamTicket)

// We redirect to:
PlayFabClientAPI.LoginWithCustomID(deviceId)
```

### Which Games Need It

| Game | Status |
|------|--------|
| Raft | PlayFab backend — needs bypass for multiplayer |
| Valheim | PlayFab backend |
| Risk of Rain 2 | PlayFab backend |

### Build & Deploy

```powershell
python build_playfab_bypass.py          # builds PlayFabBypass.dll (x64)
python build_playfab_bypass.py --x86    # 32-bit version
```

### Limitations

- Only Unity **Mono** games
- Some PlayFab games have additional server-side checks
- CustomID login may limit some backend features (leaderboards, cloud saves)

---

## 4. Relay Client (Lobby Discovery)

**File:** `RelayClient64.dll`
**Builder:** `build_relay_client.py`
**For:** All games — provides public lobby discovery between patched players

### The Problem

When all players show as "Playing Spacewar", finding each other's lobbies is hard. Steam's lobby system works per-AppID, and Spacewar lobbies from different games mix together.

### How the Relay Works

The Relay Client connects to a relay server that tracks lobbies by game:

```
Player A creates lobby → RelayClient sends lobby info to relay server
Player B browses lobbies → RelayClient queries relay server
                         → Returns lobbies for the same RealAppId
Player B joins Player A's lobby via Steam P2P
```

```c
// Relay client pumps in SteamAPI_RunCallbacks
void relay_pump() {
    // Send heartbeat with lobby info (game AppID, player count, etc.)
    // Receive lobby list updates from relay server
    // Surface lobbies via Steam callback system
}
```

### Configuration

```ini
[Relay]
RelayServer=relay.example.com    ; Relay server address
RelayPort=7777                    ; Relay server port
EnableRelay=1                     ; Enable/disable relay
```

### Build & Deploy

```powershell
python build_relay_client.py            # builds RelayClient64.dll (x64)
python build_relay_client.py --x86      # 32-bit version
```

The relay client is pumped automatically by the proxy's `SteamAPI_RunCallbacks` override.

---

## 5. Steam Overlay Loader

**File:** `SteamOverlay64.dll`
**Builder:** `build_overlay.py`
**For:** Hook Mode — loads the real Steam overlay

### The Problem

In Hook Mode, the Steam overlay may not auto-load because we're not injecting via Steam's normal launch process.

### How It Works

```c
// SteamOverlay64.dll — DllMain
1. Read registry: HKCU\Software\Valve\Steam\ActiveProcess\SteamClientDll64
   → "C:\Program Files (x86)\Steam\steamclient64.dll"
2. Replace filename: steamclient64.dll → GameOverlayRenderer64.dll
   → "C:\Program Files (x86)\Steam\GameOverlayRenderer64.dll"
3. LoadLibraryEx(overlayPath, LOAD_WITH_ALTERED_SEARCH_PATH)
4. Overlay is now loaded and Shift+Tab works
```

### Build & Deploy

```powershell
python build_overlay.py                 # builds SteamOverlay64.dll (x64)
python build_overlay.py --x86           # 32-bit version
```

**Note:** In Universal Proxy mode, the overlay is loaded automatically by the proxy's `post_init()` function. This DLL is only needed for Hook Mode.

---

## 6. EOS (Epic Online Services)

**Status:** No bypass implemented.

Some games use EOS for multiplayer alongside Steam. EOS validates Steam auth tickets server-side, similar to PlayFab. Games that use EOS for auth are listed as "Server-Side Blocked":

| Game | Service | Status |
|------|---------|--------|
| Palworld | EOS | Blocked — server validates tickets |
| Moving Out 2 | Team17 custom | Blocked — server auth required |

An EOS bypass would need to intercept `EOS_Auth_Login` and provide an alternative auth method, similar to the PlayFab bypass. This is not yet implemented.

---

## 7. How to Add a New Bypass

For a new third-party service, the general approach is:

### Unity Mono Games
1. Identify the auth class/method (e.g., `SomeAPI.LoginWithSteam`)
2. Use the Mono embedding API to find and hook it at runtime
3. Redirect to an alternative auth method (CustomID, anonymous, etc.)
4. Build as a standalone DLL, load via `dlllist.txt`

### IL2CPP / Native Games
1. Reverse-engineer the auth flow in the compiled code
2. Find the function that sends the Steam ticket
3. Patch it in-memory to skip validation or use alternative auth
4. This is significantly harder than Mono hooking

### Template

Use `build_photon_bypass.py` as a template:
```python
# 1. Define the C source with Mono API hooks
# 2. Find the target class and method
# 3. Hook via mono_compile_method or inline patching
# 4. Compile with MSVC
```

Each bypass DLL should:
- Log to its own log file (e.g., `photon_bypass.log`)
- Fail gracefully if the target library isn't found
- Not crash the game if the hook doesn't apply
