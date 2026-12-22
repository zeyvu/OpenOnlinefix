# GDK (Xbox Game Development Kit) Bypass

## Overview

Some games use the **Xbox GDK** (Game Development Kit) instead of Steam. These games are distributed through the Microsoft Store / Xbox app and use a completely different DRM and authentication system. The GDK approach is fundamentally different from Steam API patching.

## How GDK Games Work

GDK games are packaged as **MSIX/AppX packages** and registered with Windows through the App Model. Key components:

1. **AppxManifest.xml** — Package manifest declaring the game identity, capabilities, and launch targets
2. **XGameRuntime.dll** — Xbox Game Runtime API (authentication, achievements, multiplayer)
3. **xsapi.dll** — Xbox Services API for XVD (Xbox Virtual Disk) operations
4. **wdapp.exe** — Windows Developer App deployment tool (registers packages without Store)

## PEAK Reference Analysis

PEAK (ProductId: `9NMKF7LPVX44`) is the only GDK game in our reference patches.

### Files
| File | Size | Purpose |
|------|------|---------|
| OnlineFix64.dll | 11.6 MB | Main patch DLL (loaded via winmm proxy) |
| winmm.dll | 490 KB | DLL proxy loader |
| xsapi.dll | 297 KB | Xbox Services API proxy (47 exports) |
| wdapp.exe | 377 KB | Package registration tool |
| GDK_Helper.bat | 1.5 KB | Installation helper script |

### OnlineFix.ini (GDK variant)
```ini
[Main]
#Language=en-US
IsPackaged=false       ; Run as unpackaged (sideloaded) app
ProductId=9NMKF7LPVX44  ; MS Store product ID (not Steam AppID)

[Hashes]
0=...  ; Integrity hash
```

Note: No `RealAppId`/`FakeAppId` — GDK doesn't use Steam AppIDs.

### Installation Process (from GDK_Helper.bat)
1. Enable Windows Developer Mode: sets `AllowDevelopmentWithoutDevLicense=1` in registry
2. Rename `AppxSignature.p7x` to bypass signature verification
3. Run `wdapp register appxmanifest.xml` to register as development package
4. DLC installed similarly from `MicrosoftStore_DLC/` subdirectories

### xsapi.dll Exports (47 functions)
All XVD (Xbox Virtual Disk) related:
- `Xs*` functions: XVD context management (open, close, read, write, create)
- `Xvd*` functions: Mount/unmount operations, firmware, performance counters
- No Xbox Live / multiplayer functions — those are in XGameRuntime.dll

## Architecture Differences from Steam

| Feature | Steam Patch | GDK Patch |
|---------|------------|-----------|
| Identity | AppID (integer) | ProductId (GUID) |
| DRM | Steamstub / none | AppX signature verification |
| Auth API | steam_api64.dll | XGameRuntime.dll |
| Multiplayer | Steam P2P / Lobbies | Xbox Live / PlayFab Party |
| Installation | Copy files | Register package via wdapp |
| DLL naming | steam_api64.dll | xsapi.dll / XGameRuntime.dll |
| Package format | Loose files | AppX/MSIX package |

## Implementation Approach

### Phase 1: xsapi.dll Proxy (Skeleton)
Build a proxy DLL that:
1. Exports all 47 XVD functions from the original xsapi.dll
2. Forwards calls to the renamed original (`xsapi_o.dll`)
3. Logs all calls for analysis

### Phase 2: XGameRuntime Hooks (Future)
Hook `XGameRuntimeInitialize`, `XUserAddAsync`, `XGameInviteRegisterForEvent` etc.
to bypass Xbox Live authentication and enable local/LAN multiplayer.

### Phase 3: Package Registration Automation (Future)
Automate the GDK_Helper.bat process:
1. Enable Developer Mode
2. Rename AppxSignature.p7x
3. Register package
4. Install DLC

## Current Status

- **xsapi.dll proxy**: Skeleton builder created (`build_gdk_proxy.py`)
- **XGameRuntime hooks**: Not implemented — requires GDK SDK headers
- **Package registration**: Manual via GDK_Helper.bat
- **Games affected**: PEAK only (so far)
