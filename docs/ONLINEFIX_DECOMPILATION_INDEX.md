# OnlineFix64.dll - Decompilation Output

## Binary Info
- **File**: OnlineFix64_unpacked_fixed.dll (VMProtect 3.x unpacked)
- **Version**: 1.3.4.4 (compiled 2026-11-04)
- **Architecture**: x86_64 PE32+, Image Base 0x180000000
- **Protection**: VMProtect 3.x (original), unpacked for analysis

## Output Files

### OnlineFix64_ghidra.c (15.1 MB, 423,012 lines) ★ BEST QUALITY
Full Ghidra 12.2 decompilation with proper C types, variable names, RTTI class
vtable references (client023::vftable, apps002::vftable, user009::vftable, etc.),
and structured control flow. This is the highest quality output.

### OnlineFix64_key_functions.c (1.8 MB, ~40,000 lines)
Only 525 OnlineFix-specific functions with named functions and resolved strings.
Easier to browse than the full files. Capstone-based pseudo-C.

### OnlineFix64_annotated.c (13.2 MB, ~306,000 lines)
Full capstone decompilation with named functions and section headers.
Includes all library code (OpenSSL, libcurl, CRT).

### OnlineFix64_source.c (13.2 MB, 305,886 lines)
Raw capstone decompilation of all 3,467 functions. No annotations.
- Early Initialization
- Network / API Communication
- Configuration Loading (OnlineFix.ini)
- Inventory / Stats / Achievements
- Steam API Hooking & Registry Interception
- Online-Fix.me Communication
- VAC Ban Check & Security
- Steam Interface Wrappers & CreateInterface
- Real Steam Client Loading

## Key Functions Map

| Address | Name | Purpose |
|---------|------|---------|
| 0x18004CF30 | OnlineFix_InitConfig | Loads OnlineFix.ini, initializes config struct |
| 0x180051AD0 | OnlineFix_CheckSteamRunning | Verifies Steam is running via SteamAPI_IsSteamRunning |
| 0x180051B70 | OnlineFix_HookRegQueryValueEx | Registry hook for SteamClientDll64 interception |
| 0x18004C890 | OnlineFix_NetworkInit | Initializes network calls to api.steampowered.com |
| 0x18004DD50 | OnlineFix_LoadInventory | Loads inventory.json for inventory emulation |
| 0x180060630 | OnlineFix_LoadRealSteamClient | Loads steamclient64.dll |
| 0x18005B400 | OnlineFix_CheckVACBan | VAC ban check, shows "Cheater" message |
| 0x18005FF70 | CreateInterface | Dispatches SteamClient007-023 version requests |

## Embedded Libraries
- **libcurl 7.58.0-DEV**: HTTP client for API calls
- **OpenSSL 1.0.2r**: TLS/crypto for secure connections
- **nlohmann/json 3.11.2**: JSON parsing for API responses
- **CSimpleIniTempl**: INI file parser (OnlineFix.ini, Stats.ini, Achievements.ini)
- **MinHook**: Function hooking framework (registry hook)

## Existing Documentation (pre-decompilation)
- `OnlineFix64_exports.txt` - 44 exported functions
- `OnlineFix64_imports.txt` - Import table
- `OnlineFix64_pe_info.txt` - PE structure
- `OnlineFix64_functions.txt` - Function list (packed binary)
- `OnlineFix64_decompiled.c` - Original VMProtect garbage (superseded)

## Steam Interfaces Emulated (117 classes via RTTI)
ISteamClient007-023, ISteamUser009-023, ISteamFriends003-018,
ISteamApps001-009, ISteamUserStats001-013, ISteamUtils002-011,
ISteamRemoteStorage001-016, ISteamUGC001-021, ISteamInventory001-003,
ISteamAppTicket001, ISteamMatchmaking001-009, ISteamNetworking001-006
