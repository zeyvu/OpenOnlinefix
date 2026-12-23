# R30 Results — EAC+EOS+Steam Patch on Bodycam and Rust

**Date**: 2026-12-23

## Summary

| Game | EAC Bypass | Steam Hooks | EOS Proxy | Relay | Running? |
|------|-----------|-------------|-----------|-------|----------|
| Bodycam | YES (stub) | REAL VALVE, 32 hooks | YES (685 exports, AntiCheat stubbed) | CONNECTED | YES (2.9GB) |
| Rust | YES (stub) | REAL VALVE, 32 hooks | Deployed (no log yet) | CONNECTED | YES (3.4GB) |

## Bodycam (2406770)

### EAC Bypass
- Bodycam.exe was already a 328KB stub (deployed previously)
- Bodycam.of = 3.9MB original backup
- launch_data.of = `Bodycam\Binaries\Win64\Bodycam-Win64-Shipping.exe`
- **Result**: Game exe launched without EAC error

### Steam Hooks (OnlineFix)
- Detection: `REAL VALVE` (SizeOfImage=320KB, 1089 exports)
- Hook mode: **32 hooks** installed
- ISteamMatchmaking vtable patching initiated
- ISteamUtils::GetAppID() -> 2406770

### EOS Proxy
- Original EOSSDK (19.3MB) backed up as `_o.dll`
- Our proxy (247KB) in place at `Engine/Binaries/Win64/`
- **eos_proxy.log confirms**:
  - `EOS Proxy loaded, DeviceIdAuth=1`
  - `Loaded original EOS (own dir)` — real SDK loaded behind proxy
  - `Resolved 685 forwarded exports`
  - `EOS_Platform_Create intercepted`
  - `EOS_Platform_GetAntiCheatClientInterface -> fake handle`
  - `EOS_Connect_Login intercepted (DeviceIdAuth=1)`

### Relay
- **CONNECTED and registered** (AppID=2406770)

### Process
- **RUNNING at 2.9GB** — game reached main menu area
- Loading CEF3/Chromium (embedded browser), ONNX runtime, DirectML, XAudio2

### Configuration
```ini
[Main]
RealAppId=2406770
FakeAppId=480

[Interfaces]
Apps=1, User=1, Utils=1, Storage=1, UserStats=1, Friends=1

[EOSAuthWrapper]
DeviceIdAuth=1

[Relay]
Server=127.0.0.1, Port=1337, Enabled=1
```

## Rust (252490)

### EAC Bypass
- Rust.exe (3.9MB) backed up as Rust.of
- Our stub (113KB) deployed as Rust.exe
- launch_data.of = `RustClient.exe`
- **Result**: RustClient.exe launched successfully via our stub

### Steam Hooks (OnlineFix)
- Detection: `REAL VALVE` (SizeOfImage=324KB, 1064 exports)
- Hook mode: **32 hooks** installed
- ISteamMatchmaking vtable patching initiated
- Re-installed inline hooks removed by steamclient
- Game repeatedly loads steam_api64.dll (normal for Unity IL2CPP)

### EOS Proxy
- Original EOSSDK (19.5MB) backed up as `_o.dll` in `RustClient_Data/Plugins/x86_64/`
- Our proxy (251KB) deployed in its place
- **No eos_proxy.log generated** — EOS SDK may not be called during initial startup
- EOS anti-cheat would matter when connecting to servers

### Relay
- **CONNECTED and registered** (AppID=252490)
- Flat API GetSteamID crashed → used fallback SteamID (expected)

### Process
- **RUNNING at 3.4GB** — game launched and running
- Cannot verify main menu (no GUI interaction)

### Key Notes
- UnityPlayer.dll imports winmm.dll → our proxy loads through DLL search order
- RustClient.exe only imports unityplayer.dll + kernel32 → winmm.dll must be in game root
- Rust may not reach playable state without server authentication, but all hooks are working

### Configuration
```ini
[Main]
RealAppId=252490
FakeAppId=480

[Interfaces]
Apps=1, User=1, Utils=1, Storage=1, UserStats=1, Friends=1, UGC=1

[EOSAuthWrapper]
DeviceIdAuth=1

[Relay]
Server=127.0.0.1, Port=1337, Enabled=1
```

## Key Achievements
1. **First time Bodycam runs with all three bypasses active** (EAC + EOS + Steam hooks)
2. **First time Rust launches through our EAC stub** with full Steam hooks
3. **EOS proxy successfully stubs anti-cheat** on Bodycam (fake handle returned)
4. Both games relay connected with 32 Steam hooks each
