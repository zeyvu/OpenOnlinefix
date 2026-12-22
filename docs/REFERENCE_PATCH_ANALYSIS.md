# Reference Patch Analysis

Analysis of all original OnlineFix patches in `other-ofme-games/`.

---

## Summary Table

| Game | Arch | Mode | Third-Party SDK | OnlineFix DLL Size | Special Files | AppID |
|------|------|------|-----------------|-------------------|---------------|-------|
| Bodycam | x64 | Hook | EOS + EAC | 13,401,600 | EOSSDK .of backup, inventory.json, launch_data.of | 2406770 |
| Bread & Fred | x86 | Hook | None | 7,386,624 | SteamOverlay32.dll (x86) | 1607680 |
| Defilade | x64 | Hook | None (GodotSteam) | 13,592,064 | SteamOverlay64.dll | 5246700 |
| Factorio | x64 | Hook | None | 13,592,064 | Two copies (base + Space Age) | 427520 |
| Hearts of Iron 4 | x64 | Proxy | Paradox Launcher | 12,387,840 | steam_api64.of, launcher-settings.json | 394360 |
| How to Fish | x64 | Hook | None | 13,401,600 | StubDRM64.dll (Steamstub) | 4001890 |
| Lethal Company | x64 | Hook | None (Unity Netcode) | 11,944,448 | — | 1966720 |
| Moon Sweepers | x64 | Hook | None | 13,401,600 | — | 5335510 |
| PEAK | x64 | Hook (GDK) | Xbox GDK | 12,152,832 | xsapi.dll, wdapp.exe, GDK_Helper.bat | GDK ProductId |
| Project Zomboid | x64 | Proxy | None | 12,387,840 | steam_api64.of backup | 108600 |
| Raft | x64 | Hook | PlayFab | 11,944,448 | Custom.dll, PlayFab.dll, StubDRM64.dll, Mono patches | 648800 |
| RV There Yet | x64 | Hook | None (UE5) | 11,944,448 | UE5 structure (Engine/Ride folders) | 3949040 |
| Stardew Valley | x64 | Hook* | None | 10,756,608 | steam_api64.dll (proxy-like) | 413150 |
| Teardown | x64 | Proxy | None | 12,387,840 | steam_api64.of, StubDRM64.dll | 1167630 |
| Terraria | x86 | Proxy | None | 9,356,800 | steam_api.of backup | 105600 |
| Valheim | x64 | Hook | PlayFab | 11,944,448 | Custom.dll, BepInEx, Mono patches | 892970 |

---

## Detailed Analysis

### 1. Bodycam (EOS + EAC)

**Type**: Unreal Engine 5 with EOS SDK + Easy Anti-Cheat  
**Architecture**: x64  
**Injection**: Hook mode (winmm.dll in Bodycam/Binaries/Win64/)

**Files**:
| File | Size | Type |
|------|------|------|
| Bodycam/Binaries/Win64/winmm.dll | 502,272 | OnlineFix loader proxy |
| Bodycam/Binaries/Win64/OnlineFix64.dll | 13,401,600 | Core hooks |
| Engine/Binaries/Win64/EOSSDK-Win64-Shipping.dll | 8,600,576 | OnlineFix EOS proxy |
| Engine/Binaries/Win64/EOSSDK-Win64-Shipping.of | 18,266,584 | Original EOS SDK backup |
| Bodycam.of | 3,946,736 | Original EXE backup |
| Bodycam.exe | — | Modified EXE |
| Bodycam/Binaries/Win64/inventory.json | 1.4MB | Inventory data |
| launch_data.of | 49 | Launch path pointer |

**Config**: Standard + `[EOSAuthWrapper] DeviceIdAuth=true`  
**DLL list**: OnlineFix64.dll only  
**Notes**:
- Uses `.of` extension for backups (not `_o.dll`)
- EOS proxy replaces EOSSDK-Win64-Shipping.dll, original backed up as `.of`
- Has SteamCorePro plugin with steam_api64.dll (319KB, real Valve DLL)
- EXE is replaced/modified (Bodycam.of is original backup)
- launch_data.of contains the real EXE path: `Bodycam\Binaries\Win64\Bodycam-Win64-Shipping.exe`
- Large inventory.json likely for item unlock/spoof

**Key Finding**: OnlineFix uses `.of` extension for original file backups, not `_o.dll`.

---

### 2. Bread & Fred (x86 Unity)

**Type**: Unity (Mono) — x86 game  
**Architecture**: x86  
**Injection**: Hook mode (winmm.dll)

**Files**:
| File | Size | Type |
|------|------|------|
| winmm.dll | 387,072 | OnlineFix loader proxy (x86) |
| OnlineFix.dll | 7,386,624 | Core hooks (x86, no "64" suffix) |
| SteamOverlay32.dll | 82,920 | Overlay (x86) |
| steam_api.dll | 239,904 | Real Valve DLL (x86) |
| Bread&Fred_Data/Plugins/x86/steam_api.dll | 239,904 | Same real DLL |

**Config**: Standard, no special sections  
**DLL list**: SteamOverlay32.dll, OnlineFix.dll  
**Notes**:
- x86 game — uses OnlineFix.dll (no "64"), SteamOverlay32.dll, steam_api.dll (not steam_api64.dll)
- Both steam_api.dll copies are real Valve DLLs (239KB each)
- Has [Hashes] section with entries 0, 1, and 1337 (1337 = special hash)

---

### 3. Defilade (GodotSteam)

**Type**: Godot 4.7 with GodotSteam plugin  
**Architecture**: x64  
**Injection**: Hook mode (winmm.dll)

**Files**:
| File | Size | Type |
|------|------|------|
| winmm.dll | 502,272 | OnlineFix loader proxy |
| OnlineFix64.dll | 13,592,064 | Core hooks |
| SteamOverlay64.dll | 117,248 | Overlay |
| steam_api64.dll | 319,128 | Real Valve DLL |

**Config**: Standard with Inventory=true, AppTicket=true  
**DLL list**: SteamOverlay64.dll, OnlineFix64.dll  
**Notes**: GodotSteam integration causes lobby error 15 (AccessDenied). No special DLLs.

---

### 4. Factorio (Custom Engine)

**Type**: Custom engine, two variants (base + Space Age)  
**Architecture**: x64  
**Injection**: Hook mode (winmm.dll)

**Files** (identical in both Factorio/ and Factorio Space Age/):
| File | Size | Type |
|------|------|------|
| bin/x64/winmm.dll | 502,272 | OnlineFix loader proxy |
| bin/x64/OnlineFix64.dll | 13,592,064 | Core hooks |
| bin/x64/steam_api64.dll | 319,128 | Real Valve DLL |

**Config**: Standard + `[DLC] 645390=Factorio: Space Age` (Space Age variant)  
**DLL list**: OnlineFix64.dll only  
**Notes**:
- Two separate patch folders for base game and Space Age DLC
- No SteamOverlay in dlllist — intentionally omitted
- Server-side Steam ticket verification blocks multiplayer

---

### 5. Hearts of Iron 4 (Paradox)

**Type**: Clausewitz engine, Paradox launcher  
**Architecture**: x64  
**Injection**: Proxy mode (steam_api64.dll replaced)

**Files**:
| File | Size | Type |
|------|------|------|
| OnlineFix64.dll | 12,387,840 | Core hooks |
| steam_api64.dll | 289,568 | OnlineFix proxy! (small size = proxy) |
| steam_api64.of | 289,568 | Original Valve DLL backup |
| launcher-settings.json | — | Modified to use `distPlatform: "gog"` |

**Config**: Standard + massive DLC list (50+ entries), Utils=false  
**Notes**:
- **Proxy mode**: steam_api64.dll (289KB) IS the OnlineFix proxy — same size as the .of backup suggests both are ~289KB (Valve DLL)
- Wait: steam_api64.dll and steam_api64.of are BOTH 289,568 bytes — the proxy hasn't replaced the DLL yet, or the proxy IS this size
- launcher-settings.json sets `distPlatform: "gog"` to bypass Paradox Steam launcher
- Huge DLC unlock list in OnlineFix.ini
- Utils=false (unusual — most games have Utils=true)

**Key Finding**: Paradox games need launcher-settings.json modification to bypass the Paradox launcher. The `distPlatform: "gog"` trick makes it skip Steam auth.

---

### 6. How to Fish (Unity, Steamstub)

**Type**: Unity (IL2CPP or Mono) with Steamstub DRM  
**Architecture**: x64  
**Injection**: Hook mode (winmm.dll)

**Files**:
| File | Size | Type |
|------|------|------|
| OnlineFix64.dll | 13,401,600 | Core hooks |
| SteamOverlay64.dll | 117,248 | Overlay |
| StubDRM64.dll | 101,888 | DRM bypass |
| How to Fish_Data/Plugins/x86_64/steam_api64.dll | 319,584 | Real Valve DLL |

**Config**: Standard  
**DLL list**: SteamOverlay64.dll, OnlineFix64.dll, StubDRM64.dll  
**Notes**: Standard hook mode + StubDRM for Steamstub DRM bypass.

---

### 7. Lethal Company (Unity Netcode)

**Type**: Unity with Netcode for GameObjects (uses Steam transport)  
**Architecture**: x64  
**Injection**: Hook mode (winmm.dll)

**Files**:
| File | Size | Type |
|------|------|------|
| winmm.dll | 506,368 | OnlineFix loader proxy |
| OnlineFix64.dll | 11,944,448 | Core hooks |
| SteamOverlay64.dll | 117,248 | Overlay |
| Lethal Company_Data/Plugins/x86_64/steam_api64.dll | 262,944 | Real Valve DLL |

**Config**: Standard  
**DLL list**: SteamOverlay64.dll, OnlineFix64.dll  
**Notes**:
- NEW game not in original task list — uses Unity Netcode for GameObjects
- winmm.dll is 506,368 (slightly different from 502,272 in some other games — different version?)
- No Photon DLLs despite being a Unity multiplayer game — uses Steam networking

**Key Finding**: Lethal Company does NOT use Photon — it uses Unity's Netcode for GameObjects with Steam transport. This means our standard OnlineFix approach should work.

---

### 8. Moon Sweepers (Unity IL2CPP)

**Type**: Unity (IL2CPP)  
**Architecture**: x64  
**Injection**: Hook mode (winmm.dll)

**Files**:
| File | Size | Type |
|------|------|------|
| winmm.dll | 502,272 | OnlineFix loader proxy |
| OnlineFix64.dll | 13,401,600 | Core hooks |
| SteamOverlay64.dll | 117,248 | Overlay |
| MoonSweepers_Data/Plugins/x86_64/steam_api64.dll | 298,856 | Real Valve DLL |

**Config**: Standard + `[Depots] 0=5335511`  
**DLL list**: SteamOverlay64.dll, OnlineFix64.dll  
**Notes**: Standard setup. Has depot info. Relay multiplayer confirmed working.

---

### 9. PEAK (Xbox GDK)

**Type**: Xbox Game Development Kit (GDK) application — NOT a Steam game  
**Architecture**: x64  
**Injection**: Hook mode (winmm.dll) + GDK tools

**Files**:
| File | Size | Type |
|------|------|------|
| winmm.dll | 502,272 | OnlineFix loader proxy |
| OnlineFix64.dll | 12,152,832 | Core hooks |
| xsapi.dll | 304,632 | Xbox Services API (GDK) |
| wdapp.exe | — | GDK app registration tool |
| GDK_Helper.bat | — | Install/DLC/DevMode helper |

**Config**: DIFFERENT FORMAT — `[Main] IsPackaged=false, ProductId=9NMKF7LPVX44` (no RealAppId/FakeAppId)  
**DLL list**: OnlineFix64.dll only  
**Notes**:
- **Completely different from Steam games** — uses Xbox GDK (Microsoft Store / Game Pass)
- xsapi.dll = Xbox Services API for GDK apps
- wdapp.exe = Windows Developer App registration tool
- GDK_Helper.bat: Installs game via appxmanifest.xml, enables Developer Mode
- OnlineFix.ini uses `ProductId` instead of `RealAppId` — different config schema
- No SteamOverlay (not a Steam game)
- `IsPackaged=false` indicates sideloaded/loose deployment

**Key Finding**: PEAK represents a **GDK bypass pattern** — fundamentally different from Steam patches. Would need a completely separate proxy approach.

---

### 10. Project Zomboid (Java)

**Type**: Java game  
**Architecture**: x64  
**Injection**: Proxy mode (steam_api64.dll replaced)

**Files**:
| File | Size | Type |
|------|------|------|
| OnlineFix64.dll | 12,387,840 | Core hooks |
| steam_api64.dll | 319,584 | OnlineFix proxy or real Valve DLL |
| steam_api64.of | 319,584 | Original Valve DLL backup |

**Config**: Standard, UGC=false  
**Notes**:
- Uses `.of` extension for backup (like Bodycam)
- steam_api64.dll and steam_api64.of are same size (319KB) — this is likely the real Valve DLL size; the proxy exports are stored differently or the original OnlineFix replaces it with a same-sized patched binary rather than a full proxy
- No winmm.dll or dlllist.txt visible — may be in a subfolder not captured

---

### 11. Raft (Unity + PlayFab)

**Type**: Unity (Mono) with PlayFab backend  
**Architecture**: x64  
**Injection**: Hook mode (winmm.dll)

**Files**:
| File | Size | Type |
|------|------|------|
| winmm.dll | 506,368 | OnlineFix loader proxy |
| OnlineFix64.dll | 11,944,448 | Core hooks |
| SteamOverlay64.dll | 117,248 | Overlay |
| StubDRM64.dll | 101,888 | DRM bypass |
| Custom.dll | 2,202,624 | OnlineFix custom managed DLL |
| Raft_Data/Managed/PlayFab.dll | 966,656 | Real PlayFab SDK |
| Raft_Data/Plugins/x86_64/steam_api64.dll | 298,856 | Real Valve DLL |

**Config**: Standard with BuildId=20653906  
**DLL list**: SteamOverlay64.dll, OnlineFix64.dll, `MonoBleedingEdge\EmbedRuntime\mono-2.0-bdwgc.dll`, `Raft_Data\Managed\com.rlabrecque.steamworks.net.net.org`, `Raft_Data\Managed\PlayFab.net.org`, Custom.net, StubDRM64.dll  
**Notes**:
- **PlayFab game** — has PlayFab.dll (966KB) in Managed folder
- **Custom.dll** (2.2MB) — a custom managed assembly injected by OnlineFix
- Complex dlllist.txt that loads Mono runtime, patches Steamworks.NET, patches PlayFab managed assembly
- `.net.org` extension entries = managed DLL replacement/patching (the original managed DLL is renamed to `.net.org`, replaced with a patched version)
- `Custom.net` = Custom.dll loaded via Mono injection
- Has Steamstub DRM (StubDRM64.dll in dlllist)

**Key Finding**: PlayFab bypass uses **managed code injection**:
1. Original `com.rlabrecque.steamworks.net.dll` renamed to `.net.org`
2. Original `PlayFab.dll` renamed to `PlayFab.net.org`  
3. `Custom.dll` (2.2MB) loaded into Mono runtime
4. Custom.dll likely patches PlayFab auth at the managed code level
5. The dlllist.txt loads Mono runtime first, then patches managed DLLs

---

### 12. RV There Yet (Unreal Engine 5)

**Type**: Unreal Engine 5  
**Architecture**: x64  
**Injection**: Hook mode (winmm.dll in Ride/Binaries/Win64/)

**Files**:
| File | Size | Type |
|------|------|------|
| Ride/Binaries/Win64/winmm.dll | 506,368 | OnlineFix loader proxy |
| Ride/Binaries/Win64/OnlineFix64.dll | 11,944,448 | Core hooks |
| Engine/Binaries/ThirdParty/Steamworks/Steamv16/Win64/steam_api64.dll | 300,392 | Real Valve DLL |

**Config**: Standard  
**DLL list**: OnlineFix64.dll only  
**Notes**:
- UE5 game structure: Engine/ and Ride/ folders
- Steam API is in Engine ThirdParty path (typical UE layout)
- No SteamOverlay in dlllist
- Simple patch — standard hook mode

---

### 13. Stardew Valley (.NET 6)

**Type**: .NET 6 game (MonoGame/FNA)  
**Architecture**: x64  
**Injection**: Hook mode with custom steam_api64.dll

**Files**:
| File | Size | Type |
|------|------|------|
| winmm.dll | 524,288 | OnlineFix loader proxy |
| OnlineFix64.dll | 10,756,608 | Core hooks |
| steam_api64.dll | 290,536 | Real Valve DLL or patched |

**Config**: Standard, has typo `Invenotry=true` (not Inventory)  
**DLL list**: OnlineFix64.dll only  
**Notes**:
- winmm.dll is 524,288 (512KB exactly — different from other versions)
- No SteamOverlay in dlllist
- .NET 6 game — in our system we use proxy mode, but OnlineFix uses hook mode here (winmm.dll present in dlllist.txt)
- ManualDispatch callback patching needed for correct operation

---

### 14. Teardown (Custom Engine, Steamstub)

**Type**: Custom engine with Steamstub DRM  
**Architecture**: x64  
**Injection**: Proxy mode (steam_api64.dll replaced)

**Files**:
| File | Size | Type |
|------|------|------|
| OnlineFix64.dll | 12,387,840 | Core hooks |
| StubDRM64.dll | 101,888 | DRM bypass |
| steam_api64.dll | 299,008 | OnlineFix proxy |
| steam_api64.of | 298,384 | Original Valve DLL backup |

**Config**: Standard + DLC list (5 DLCs)  
**Notes**:
- Proxy mode: steam_api64.dll (299KB) ≠ steam_api64.of (298KB) — proxy is slightly larger
- Uses `.of` for backup
- Has Steamstub DRM (StubDRM64.dll present)
- DLC unlocking via OnlineFix.ini

---

### 15. Terraria (.NET/Mono, x86)

**Type**: .NET/Mono game  
**Architecture**: x86  
**Injection**: Proxy mode (steam_api.dll replaced)

**Files**:
| File | Size | Type |
|------|------|------|
| OnlineFix.dll | 9,356,800 | Core hooks (x86) |
| steam_api.dll | 265,064 | OnlineFix proxy or real (x86) |
| steam_api.of | 265,064 | Original backup |

**Config**: Standard  
**Notes**:
- x86 game — uses steam_api.dll (not steam_api64.dll), OnlineFix.dll (not OnlineFix64.dll)
- No winmm.dll — proxy mode (expected for .NET game)
- ManualDispatch callback patching critical

---

### 16. Valheim (Unity + PlayFab + BepInEx)

**Type**: Unity (Mono) with PlayFab backend  
**Architecture**: x64  
**Injection**: Hook mode (winmm.dll) + BepInEx

**Files**:
| File | Size | Type |
|------|------|------|
| winmm.dll | 506,368 | OnlineFix loader proxy |
| OnlineFix64.dll | 11,944,448 | Core hooks |
| SteamOverlay64.dll | 117,248 | Overlay |
| Custom.dll | 2,202,624 | OnlineFix custom managed DLL |
| BepInEx/core/BepInEx.Preloader.dll | 43,008 | BepInEx mod loader |
| valheim_Data/Plugins/x86_64/steam_api64.dll | 298,856 | Real Valve DLL |

**Config**: Standard  
**DLL list**: SteamOverlay64.dll, OnlineFix64.dll, `MonoBleedingEdge\EmbedRuntime\mono-2.0-bdwgc.dll`, `valheim_Data\Managed\com.rlabrecque.steamworks.net.net.org`, `valheim_Data\Managed\PlayFab.net.org`, Custom.net  
**Notes**:
- **Same PlayFab pattern as Raft** — Custom.dll + managed DLL replacement
- BepInEx preloader included (mod support)
- Same dlllist.txt pattern: load Mono, patch Steamworks.NET, patch PlayFab, load Custom.net
- No StubDRM (no Steamstub DRM)
- Custom.dll identical size to Raft's (2,202,624 bytes)

---

## Cross-Cutting Patterns

### OnlineFix DLL Sizes (clue for version dating)
| Size | Games | Notes |
|------|-------|-------|
| 13,592,064 | Defilade, Factorio | Newest version |
| 13,401,600 | Bodycam, How to Fish, Moon Sweepers | Recent |
| 12,387,840 | HOI4, Project Zomboid, Teardown | Older |
| 12,152,832 | PEAK | GDK variant |
| 11,944,448 | Lethal Company, Raft, RV There Yet, Valheim | Older |
| 10,756,608 | Stardew Valley | Older |
| 9,356,800 | Terraria (x86) | x86 variant |
| 7,386,624 | Bread & Fred (x86) | x86 variant |

### winmm.dll Proxy Sizes
| Size | Games |
|------|-------|
| 524,288 | Stardew Valley |
| 506,368 | Lethal Company, Raft, RV There Yet, Valheim |
| 502,272 | Bodycam, Defilade, Factorio, Moon Sweepers, PEAK |
| 387,072 | Bread & Fred (x86) |

### Backup Extension Patterns
- `.of` extension: Bodycam, Project Zomboid, Teardown, Terraria (steam_api*.of)
- `_o.dll` extension: Used by our system (not seen in original patches)
- Bodycam uses `.of` for EXE backup too (Bodycam.of)

### Third-Party SDK Detection
| SDK | Games | DLL to look for |
|-----|-------|-----------------|
| PlayFab | Raft, Valheim | `PlayFab.dll` in Managed/, `Custom.dll` in root, `.net.org` entries in dlllist |
| EOS SDK | Bodycam | `EOSSDK-Win64-Shipping.dll` or `.of` |
| Xbox GDK | PEAK | `xsapi.dll`, `wdapp.exe`, `GDK_Helper.bat` |
| BepInEx | Valheim | `BepInEx/` folder |
| Paradox Launcher | HOI4 | `launcher-settings.json` |

### Injection Patterns
1. **Standard Hook** (most games): winmm.dll + OnlineFix64.dll + SteamOverlay64.dll
2. **Hook + StubDRM** (DRM games): Add StubDRM64.dll to dlllist
3. **Hook + EOS Proxy** (EOS games): Additional EOSSDK replacement
4. **Hook + Mono Injection** (PlayFab Unity): Custom.dll + managed DLL patching via dlllist
5. **Proxy Mode** (special cases): steam_api64.dll replaced, .of backup
6. **GDK Mode** (Xbox/MS Store): Completely different — xsapi.dll + wdapp + DevMode

### PlayFab Bypass Architecture (Critical Discovery)
The original OnlineFix patches PlayFab games (Raft, Valheim) using **managed code injection**, NOT a proxy DLL:
1. Load Mono runtime: `MonoBleedingEdge\EmbedRuntime\mono-2.0-bdwgc.dll`
2. Rename originals: `Steamworks.NET.dll` → `.net.org`, `PlayFab.dll` → `.net.org`
3. Replace with patched versions that bypass PlayFab auth at the managed/.NET level
4. Load `Custom.dll` (2.2MB) via `Custom.net` entry — this is the actual PlayFab auth bypass
5. Custom.dll is identical across Raft and Valheim (same 2,202,624 bytes)

This means a native proxy DLL approach (like our EOS proxy) **won't work for PlayFab**. PlayFab auth happens in managed code (C#), so the bypass must also be managed code that patches at the .NET/Mono level.

### OnlineFix.ini Sections
- `[Main]`: Always present — RealAppId, FakeAppId, Language, UnlockAllDLC
- `[Misc]`: ExtraProtection, PhotonIntegration, EmulateTicket
- `[Interfaces]`: Per-interface hook toggles (Apps, User, Utils, etc.)
- `[DLC]`: DLC ID → name mapping for unlock (HOI4, Teardown, Factorio)
- `[Hashes]`: File integrity hashes (present in all patches)
- `[Depots]`: Steam depot IDs (Moon Sweepers)
- `[EOSAuthWrapper]`: EOS proxy config (Bodycam only)
- **GDK variant**: `[Main]` has `ProductId` and `IsPackaged` instead of AppId fields

---

## Implications for Our Build System

1. **PlayFab proxy (Task 2)**: Cannot be a simple native DLL proxy. Would need to be a managed code injector or work at a different level. The original OnlineFix uses Custom.dll (managed assembly) loaded via Mono.

2. **EOS proxy**: Already implemented (`build_eos_proxy.py`). Pattern matches Bodycam reference.

3. **GDK support**: Would require a completely new approach — not Steam-based at all.

4. **File backup convention**: Original OnlineFix uses `.of` extension, we use `_o.dll`. Both work.

5. **DLL loading via dlllist.txt**: Can load non-DLL entries (`.net.org`, `.net`) for Mono managed code injection.

6. **Hashes section**: All patches include `[Hashes]` with SHA-512 integrity hashes. We don't implement this but it's not needed for functionality.
