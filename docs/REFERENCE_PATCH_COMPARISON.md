# Reference Patch Comparison

Comparison of all 16 reference OnlineFix patches in `other-ofme-games/`.

## Overview Table

| Game | AppID | OnlineFix DLL | winmm | Goldberg | Overlay | StubDRM | Special Files | INI Sections |
|------|-------|--------------|-------|----------|---------|---------|---------------|-------------|
| Bodycam | 2406770 | 12.8 MB (x64) | 490 KB | 312 KB | - | - | EOS (8.2 MB), EXE .of backup, inventory.json | EOSAuthWrapper |
| Bread & Fred | 1607680 | 7.0 MB (x86) | 378 KB | 234 KB (x86) | 81 KB (x86) | - | Plugins/x86 copy | Hashes |
| Defilade | 5246700 | 13.0 MB (x64) | 490 KB | 312 KB | 114 KB | - | - | Hashes |
| Factorio | 427520 | 13.0 MB (x64) | 490 KB | 312 KB | - | - | Dual: `Factorio/` + `Factorio Space Age/` | - |
| Hearts of Iron IV | (parse err) | 11.8 MB (x64) | - | 283 KB | - | - | steam_api64.of backup, launcher-settings.json | INI parse error |
| How to Fish | 4001890 | 12.8 MB (x64) | - | 312 KB (Plugins) | 114 KB | 99 KB | - | Hashes |
| Lethal Company | 1966720 | 11.4 MB (x64) | 494 KB | 257 KB (Plugins) | 114 KB | - | - | Hashes |
| Moon Sweepers | 5335510 | 12.8 MB (x64) | 490 KB | 292 KB (Plugins) | 114 KB | - | - | Hashes |
| PEAK | (GDK) | 11.6 MB (x64) | 490 KB | - | - | - | xsapi.dll, GDK_Helper.bat, wdapp.exe | IsPackaged, ProductId |
| Project Zomboid | 108600 | 11.8 MB (x64) | - | 312 KB | - | - | steam_api64.of backup | Hashes |
| Raft | 648800 | 11.4 MB (x64) | 494 KB | 292 KB (Plugins) | 114 KB | 99 KB | Custom.dll (2.1 MB, PlayFab), PlayFab.dll | Hashes |
| RV There Yet | (nested) | 11.4 MB (x64) | 494 KB | 293 KB (Engine/) | - | - | UE5 Steamworks path | - |
| Stardew Valley | 413150 | 10.3 MB (x64) | 512 KB | 284 KB | - | - | - | Hashes |
| Teardown | 1167630 | 11.8 MB (x64) | - | 292 KB | - | 99 KB | steam_api64.of backup | Hashes |
| Terraria | 105600 | 8.9 MB (x86) | - | 259 KB (x86) | - | - | steam_api.of backup | Hashes |
| Valheim | 892970 | 11.4 MB (x64) | 494 KB | 292 KB (Plugins) | 114 KB | - | Custom.dll (2.1 MB, PlayFab), BepInEx preloader | Hashes |

## Key Observations

### OnlineFix DLL Sizes
- **All reference DLLs are 7-13 MB** — they contain embedded WS2_32 networking, lobby relay, and authentication logic
- Our reconstruction: **248 KB** (x64) / **199 KB** (x86) — relies on separate RelayClient64.dll for networking
- Reference imports: `KERNEL32, USER32, SHELL32, WS2_32, WLDAP32, ADVAPI32`
- Ours imports: `KERNEL32` only (loads ws2_32 dynamically)

### winmm.dll Proxy Sizes
- Reference: **378-512 KB** (varies by version)
- Ours: **175 KB** (x64) / **151 KB** (x86)

### Common Patterns
1. **All games use Goldberg** steam_api(64).dll (258-312 KB, 690-1096 exports)
2. **[Hashes] section** present in 13/16 patches — integrity verification we don't implement
3. **No DelayFakeAppId** in any reference patch — this is our invention for Unity Mono timing
4. **No [Relay] section** in any reference — relay is built into their OnlineFix DLL
5. **No steam_settings/** in any reference — Goldberg config handled differently

### Special Cases

#### PEAK (GDK — not Steam)
- Uses **Xbox GDK** (Game Development Kit), not Steam API
- INI has `IsPackaged=false` and `ProductId=9NMKF7LPVX44` instead of AppID
- **GDK_Helper.bat**: Uses `wdapp.exe` to register as dev package via `appxmanifest.xml`
- **xsapi.dll**: Xbox Services API proxy (297 KB)
- Requires Windows Developer Mode enabled
- Completely different architecture from Steam patches

#### Bodycam (EOS + EAC)
- Has **[EOSAuthWrapper]** section with `DeviceIdAuth=true`
- EOS SDK proxy: 8.2 MB (original: 17.4 MB backed up as .of)
- Has `Bodycam.exe.of` backup (3.8 MB) — EXE was replaced/unpacked
- Has `inventory.json` (1.4 MB) — item database
- Uses `launch_data.of` for launch configuration

#### Raft / Valheim (PlayFab)
- Both include **Custom.dll** (2.1 MB) — PlayFab auth bypass (managed C#)
- Raft also has StubDRM64.dll and original PlayFab.dll in Managed/
- Valheim includes **BepInEx** preloader (mod framework integration)
- Both use Facepunch.Steamworks for Steam API

#### Factorio (Dual Version)
- Has patches for BOTH `Factorio/` and `Factorio Space Age/` subdirectories
- Each has its own OnlineFix64.dll + winmm.dll + steam_api64.dll

#### Bread & Fred (x86)
- Only x86 reference patch alongside Terraria
- Uses `SteamOverlay32.dll` (81 KB) — x86 overlay variant
- Has steam_api.dll in both root and `Bread&Fred_Data/Plugins/x86/`

### Backup Convention
- Original files backed up with `.of` extension (not `_o.dll` like our convention)
- 4 games have .of backups: Hearts of Iron IV, Project Zomboid, Teardown, Terraria

### Our vs Reference Architecture
| Feature | Reference OnlineFix | Our Reconstruction |
|---------|--------------------|--------------------|
| DLL size | 7-13 MB | 248 KB |
| Networking | Built-in WS2_32 | Separate RelayClient64.dll |
| Relay | Embedded in DLL | External relay server |
| Integrity | [Hashes] SHA-512 | None |
| DelayFakeAppId | Not present | Our invention |
| Goldberg config | Built-in handling | steam_settings/ folder |
| PlayFab bypass | Custom.dll (2.1 MB) | Custom.dll (6 KB) skeleton |
| EOS bypass | Built-in EOS wrapper | Separate EOSSDK proxy (241 KB) |
| GDK support | Built-in GDK hooks | Not yet implemented |
