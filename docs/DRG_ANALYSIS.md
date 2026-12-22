# Deep Rock Galactic - Patch Analysis

## Game Info
- **AppID**: 548430
- **Engine**: Unreal Engine 4
- **Architecture**: x64
- **Networking**: Pure Steam (no Photon/EOS/PlayFab)
- **Exe**: `FSD/Binaries/Win64/FSD-Win64-Shipping.exe`
- **Steam API**: `Engine/Binaries/ThirdParty/Steamworks/Steamv151/Win64/steam_api64.dll`

## Reference Patch (other-ofme-games/deeprockgalactic/)

### Files
```
Engine/Binaries/ThirdParty/Steamworks/Steamv151/Win64/
  OnlineFix64.dll      11,944,448 bytes (11.4 MB monolith)
  OnlineFix.ini        1,098 bytes (AppID 548430, 13 DLCs)
  steam_api64.dll      265,504 bytes (Goldberg, 1019 exports)
  steam_api64.of       265,504 bytes (original backup = same Goldberg)
ModIOAuth.exe          17,555,042 bytes (x86, packed, mod.io auth tool)
OnlineFix.json         API key + game ID for mod.io
```

### Key Observations
1. **OnlineFix64.dll is 11.9MB** — embeds Goldberg, networking, relay, all into one monolith
2. **Same 44 exports** as our 253KB DLL — identical API surface
3. Imports WS2_32.dll + WLDAP32.dll (built-in networking)
4. **No winmm.dll** — reference installs next to steam_api64.dll, acting as a companion DLL
5. **Goldberg already installed** — steam_api64.dll replaced, .of backup is identical (both Goldberg)

### mod.io Integration
- `OnlineFix.json`: gameId=2475, APIKey=b4aab104219c..., exe=FSD.exe
- `ModIOAuth.exe`: 17.5MB packed x86 tool for mod.io authentication
- DRG uses mod.io for Steam Workshop equivalent
- Not needed for core multiplayer — only for downloading community mods

## Our Patch (C:\Games\deeprockgalactic\)

### Deployment
```
FSD/Binaries/Win64/              (game exe directory)
  winmm.dll                      hook mode injector
  OnlineFix64.dll                252,928 bytes
  SteamOverlay64.dll             overlay placeholder
  RelayClient64.dll              relay client
  OnlineFix.ini                  AppID 548430, relay enabled
```
steam_api64.dll at Engine path is Goldberg (1019 exports).

### Test Results
- Proxy mode: 8 callback hooks (RestartAppIfNecessary, IsSteamRunning, etc.)
- ISteamClient: 3 interfaces hooked (SteamClient017/020/021)
- ISteamUser: vtable patched (BLoggedOn, UserHasLicenseForApp)
- ISteamMatchmaking: 17 hooks
- SteamID: resolved via flat API
- Relay: loaded but not connected (server offline)

### Location Difference
- **Reference**: installs in Engine Steamworks path (next to steam_api64.dll)
- **Ours**: installs in FSD/Binaries/Win64/ (next to game exe, winmm.dll hook)
- Both work: UE4 loads steam_api64.dll via LoadLibrary, our hook intercepts it

## Verdict
DRG is **pure Steam multiplayer** — no third-party auth (PlayFab/EOS/Photon).
Our patch should work for MP with Goldberg + relay when relay server is online.
No need for ModIOAuth.exe unless mod support is desired.
The 11.9MB vs 253KB difference is purely architectural: monolith vs modular.
