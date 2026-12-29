# Hook/Proxy Mode — How OnlineFix Works

This documents the original OnlineFix patch system that we reverse-engineered. This is the "Hook/Proxy Mode" in the GUI.

## Overview

OnlineFix uses DLL injection to hook Steam API calls at runtime. The game still loads the real `steam_api64.dll`, but OnlineFix intercepts specific function calls to spoof the AppID as Spacewar (480) for multiplayer.

## Files

| File | Purpose |
|------|---------|
| `winmm.dll` | **Loader** — Proxy DLL that Windows loads automatically. Forwards all winmm functions to real winmm. Its DllMain loads OnlineFix64.dll |
| `version.dll` | **Alt loader** — Same as winmm.dll but for games that don't load winmm. Used by UE5 games (Satisfactory, RV There Yet) |
| `OnlineFix64.dll` | **Main hook DLL** — Hooks Steam API functions in memory. Handles AppID spoofing, auth tickets, callbacks |
| `OnlineFix.ini` | **Config** — Contains AppID, language, feature flags |
| `RelayClient64.dll` | **Relay** — Connects to relay server for public lobby discovery (optional) |
| `SteamOverlay64.dll` | **Overlay** — Steam overlay loader (optional, rarely needed) |
| `steam_appid.txt` | **AppID file** — Contains the real game AppID for Steam to read |

## How It Works

```
1. Game starts → Windows loads winmm.dll (or version.dll) automatically
2. winmm.dll DllMain → LoadLibrary("OnlineFix64.dll")
3. OnlineFix64.dll hooks Steam API functions:
   - SteamAPI_Init / SteamAPI_RestartAppIfNecessary
   - ISteamApps::GetAppID → returns 480 (Spacewar)
   - ISteamUser::GetAuthSessionTicket → spoofs ticket
   - ISteamMatchmaking → relay integration
   - ISteamUserStats → local achievement storage
4. Game calls Steam API → hooks intercept and modify
5. Steam sees AppID 480 → overlay shows Spacewar
6. Auth tickets stamped with 480 → P2P works between patched players
```

## OnlineFix.ini Format

```ini
[Main]
RealAppId=1966720          ; The real game AppID (for auth, ownership checks)
FakeAppId=480              ; Spacewar (for Steam overlay, multiplayer)
AppId=1966720              ; Legacy alias for RealAppId
SteamId=76561198000000000  ; Override SteamID (optional)
Language=english           ; Game language

[Relay]
Server=127.0.0.1           ; Relay server IP
Port=1337                  ; Relay server port
Enabled=1                  ; Enable relay for public lobbies

[Hashes]
; Game-specific hash overrides (legacy)
```

## Hooking Technique

OnlineFix hooks Steam API functions using **IAT patching** (Import Address Table):

1. Enumerates loaded modules to find `steam_api64.dll`
2. Patches the IAT entries of the game's EXE to redirect Steam API calls
3. For vtable-based interfaces (ISteamApps, ISteamUser, etc.), replaces vtable pointers

This is fragile — it depends on the exact memory layout and can break with:
- Anti-cheat (EAC, BattlEye detect IAT hooks)
- Obfuscated binaries
- Games that re-resolve imports at runtime
- DRM that encrypts the IAT

## When to Use Hook Mode

Hook mode is best for:
- Games where you can't replace `steam_api64.dll` (the game verifies DLL hash)
- Games that load Steam API from a non-standard path
- Quick testing (winmm.dll drop-in, no backup needed)

For everything else, the **Universal Proxy** is better — it's a real DLL replacement, not a hook, so it's more stable and compatible.

## Builder Scripts

| Script | Output |
|--------|--------|
| `build_winmm_proxy.py` | `winmm.dll` — loader that injects OnlineFix |
| `build_onlinefix.py` | `OnlineFix64.dll` — Steam API hooks + relay |
| `build_relay_client.py` | `RelayClient64.dll` — TCP relay connection |
| `build_overlay.py` | `SteamOverlay64.dll` — overlay loader |
| `build_version_proxy.py` | `version.dll` — alt loader for UE5 games |

## Comparison with Universal Proxy

| Feature | Hook/Proxy | Universal Proxy |
|---------|-----------|----------------|
| Injection | IAT hook via winmm.dll | DLL replacement |
| Stability | Can break with updates | Very stable |
| Overlay | Yes (via hook) | Yes (native Steam) |
| Compatibility | ~80% of games | ~95% of games |
| Anti-cheat | Detected | Less detectable |
| Setup | Drop winmm.dll + OnlineFix64.dll | Replace steam_api64.dll |
| Backup needed | No (original DLL untouched) | Yes (rename to _valve.dll) |
