# Bodycam Reference Patch Analysis

## Architecture
- **Game**: UE5 + EOS + EAC + SteamCorePro
- **OnlineFix method**: Custom packed DLL (13.4 MB)

## Reference Patch Components

### 1. Bodycam.exe (327 KB) — Launcher Replacement
- Original EXE renamed to `Bodycam.of` (3.9 MB)
- Replacement is a simple launcher that starts the real game EXE directly
- `launch_data.of` contains: `Bodycam\Binaries\Win64\Bodycam-Win64-Shipping.exe`
- **Purpose**: Skip EAC bootstrapper — the launcher normally starts EasyAntiCheat which then starts the game

### 2. OnlineFix64.dll (13.4 MB) — Packed Monolith
- 44 exports (winmm proxy + OnlineFix entry)
- **Custom packer**: `.ofme0` (7.4 MB, raw=0), `.ofme2` (12.7 MB payload)
- `.text` section has raw=0 — code decompressed at runtime
- Cannot be statically analyzed without unpacking

### 3. EOSSDK-Win64-Shipping.dll (8.6 MB) — Full EOS Replacement
- Original (18 MB) renamed to `.of`
- Replacement has **746 exports** — full EOS SDK re-implementation
- Likely handles: DeviceId auth, AntiCheat stubs, lobby system
- `DeviceIdAuth=true` in config — uses anonymous EOS authentication

### 4. steam_api64.dll (319 KB) — Goldberg
- Placed in `SteamCorePro_5.5` plugin path
- Standard Goldberg Steam Emulator

### 5. Configuration
```ini
[Main]
RealAppId=2406770
FakeAppId=480

[EOSAuthWrapper]
DeviceIdAuth=true

[Hashes]
0=07f2759a...  (anti-tamper hash verification)
```

## Why Our Patch Fails
1. **EAC**: Our launcher doesn't properly bypass EAC initialization
2. **EOS**: Our EOS proxy has ~20 exports vs their 746 — games call missing functions
3. **SteamCorePro**: Game uses C++ vtable interfaces, not flat API stubs
4. **Packed DLL**: Their entire solution is protected, can't easily study internals

## What Would Be Needed
- Full EOS SDK re-implementation (746 functions) with DeviceId auth
- Proper EAC bypass (launcher replacement + stub AntiCheatClient functions)
- Better understanding of SteamCorePro vtable layout
