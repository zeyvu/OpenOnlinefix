# OpenOnlineFix — Custom Emulator Full Guide

> Universal Steam proxy emulator for online multiplayer, Steam library integration, Workshop mods, and achievements.

---

## Table of Contents

1. [What Is This?](#1-what-is-this)
2. [Architecture Overview](#2-architecture-overview)
   - [2.1 Transparent Proxy Concept](#21-transparent-proxy-concept)
   - [2.2 DLL Layout](#22-dll-layout)
   - [2.3 ASM Thunk System](#23-asm-thunk-system)
   - [2.4 Build Process](#24-build-process)
3. [The Spacewar Trick](#3-the-spacewar-trick)
   - [3.1 Why Spacewar?](#31-why-spacewar)
   - [3.2 FakeAppId vs RealAppId](#32-fakeappid-vs-realappid)
   - [3.3 Environment Variable Setup](#33-environment-variable-setup)
   - [3.4 What Players See on Steam](#34-what-players-see-on-steam)
4. [Steam Init System](#4-steam-init-system)
   - [4.1 Init Chain (4 Entry Points)](#41-init-chain-4-entry-points)
   - [4.2 Valve DLL Loading](#42-valve-dll-loading)
   - [4.3 Overlay Loading](#43-overlay-loading)
   - [4.4 Shutdown / Re-Init Protection](#44-shutdown--re-init-protection)
5. [Steam Auth & Tickets](#5-steam-auth--tickets)
   - [5.1 How Steam Auth Works](#51-how-steam-auth-works)
   - [5.2 Auth Session Flow](#52-auth-session-flow)
   - [5.3 Ticket Emulation Mode](#53-ticket-emulation-mode)
   - [5.4 ManualDispatch Callback Interception](#54-manualdispatch-callback-interception)
   - [5.5 Why Some Games Are Blocked](#55-why-some-games-are-blocked)
6. [AppID Spoofing & Ownership](#6-appid-spoofing--ownership)
   - [6.1 ISteamApps Overrides](#61-isteamapps-overrides)
   - [6.2 DLC Unlocking](#62-dlc-unlocking)
   - [6.3 License Checks](#63-license-checks)
7. [Workshop Support (ISteamUGC)](#7-workshop-support-isteamugc)
   - [7.1 The Problem: Vtable Calls](#71-the-problem-vtable-calls)
   - [7.2 Vtable Hooking System](#72-vtable-hooking-system)
   - [7.3 Workshop Folder Scanning](#73-workshop-folder-scanning)
   - [7.4 Hooked Functions (4 Vtable Entries)](#74-hooked-functions-4-vtable-entries)
   - [7.5 Flat API Overrides (UGC)](#75-flat-api-overrides-ugc)
   - [7.6 Workshop Flow End-to-End](#76-workshop-flow-end-to-end)
   - [7.7 Path Resolution (Junction-Safe)](#77-path-resolution-junction-safe)
8. [Achievement System](#8-achievement-system)
   - [8.1 Achievement Popup Overlay](#81-achievement-popup-overlay)
   - [8.2 How the Popup Works](#82-how-the-popup-works)
   - [8.3 Achievement Forwarding](#83-achievement-forwarding)
9. [Game Server / Co-op Hosting](#9-game-server--co-op-hosting)
   - [9.1 GameServer Init with AppID Retry](#91-gameserver-init-with-appid-retry)
   - [9.2 Why Spacewar Fails for Hosting](#92-why-spacewar-fails-for-hosting)
   - [9.3 Game-Specific Server Fixes](#93-game-specific-server-fixes)
10. [Steam Library Integration](#10-steam-library-integration)
    - [10.1 Fake Appmanifest System](#101-fake-appmanifest-system)
    - [10.2 Appmanifest Format & Key Fields](#102-appmanifest-format--key-fields)
    - [10.3 Build IDs from Lua Manifests](#103-build-ids-from-lua-manifests)
    - [10.4 Directory Junctions](#104-directory-junctions)
    - [10.5 Junction Direction (Why It Matters)](#105-junction-direction-why-it-matters)
    - [10.6 Automated Setup for All Games](#106-automated-setup-for-all-games)
11. [Online Multiplayer](#11-online-multiplayer)
    - [11.1 How Connections Work](#111-how-connections-work)
    - [11.2 Connection Methods](#112-connection-methods)
    - [11.3 Sharing the Patch With Friends](#113-sharing-the-patch-with-friends)
12. [Configuration Reference](#12-configuration-reference)
    - [12.1 OnlineFix.ini](#121-onlinefixini)
    - [12.2 steam_appid.txt Fallback](#122-steam_appidtxt-fallback)
    - [12.3 dlllist.txt (Extra DLL Loading)](#123-dlllisttxt-extra-dll-loading)
13. [Logging & Debugging](#13-logging--debugging)
14. [Engine Compatibility](#14-engine-compatibility)
15. [Complete Override Reference](#15-complete-override-reference)

---

## 1. What Is This?

OpenOnlineFix is an open-source Steam emulator built as a **transparent proxy DLL**. It replaces `steam_api64.dll` in any game, forwards the vast majority of calls to the real Valve DLL, and overrides only what's needed to:

- Make the game think it's **Spacewar** (AppID 480) so Steam doesn't block it
- Return the **real AppID** where the game needs it (ownership, auth, workshop)
- Enable **Workshop mod downloads** via ISteamUGC vtable hooking
- Show **achievement popups** when achievements unlock
- Handle **co-op server hosting** with automatic AppID retry
- Make the game appear in **Steam's library** via fake manifests

The game talks to real Steam for everything else — overlay, friends list, invites, voice chat, P2P networking. Nothing is emulated or faked except the minimum required.

---

## 2. Architecture Overview

### 2.1 Transparent Proxy Concept

```
┌──────────────────────────────────────────────────┐
│                     GAME                          │
│          (loads steam_api64.dll)                   │
└───────────────────┬──────────────────────────────┘
                    │
┌───────────────────▼──────────────────────────────┐
│            OUR PROXY DLL (~165 KB)                │
│                                                   │
│  ┌──────────────────┐   ┌─────────────────────┐  │
│  │  ~50 Overrides   │   │  ~1,042 Forwarded   │  │
│  │  - Init chain    │   │  via ASM thunks     │  │
│  │  - AppID spoof   │   │  indirect JMP thru  │  │
│  │  - Auth/tickets  │   │  function pointer   │  │
│  │  - Workshop/UGC  │   │  table, resolved    │  │
│  │  - Achievements  │   │  at runtime via     │  │
│  │  - GameServer    │   │  GetProcAddress     │  │
│  │  - Callbacks     │   │                     │  │
│  └────────┬─────────┘   └──────────┬──────────┘  │
│           │                        │              │
└───────────┼────────────────────────┼──────────────┘
            │                        │
┌───────────▼────────────────────────▼──────────────┐
│          VALVE DLL (real Steam client)             │
│      steam_api64_valve.dll (original, ~320 KB)     │
│      - Steam overlay, friends, chat                │
│      - P2P networking (Steam Relay, NAT punch)     │
│      - Achievements (real storage)                 │
│      - Everything else (~1,042 functions)          │
└───────────────────────────────────────────────────┘
```

The key insight: we're not emulating Steam. We're **proxying** it. The real Steam client does all the heavy lifting. We just adjust a few values on the way through.

### 2.2 DLL Layout

When deployed, a game folder looks like:

```
GameFolder/
├── Game.exe
├── steam_api64.dll           ← OUR PROXY (~165 KB)
├── steam_api64_valve.dll     ← ORIGINAL VALVE DLL (renamed, ~320 KB)
├── OnlineFix.ini             ← Configuration
└── emu.log                   ← Runtime log (created on launch)
```

The proxy's `DllMain` runs first. It:
1. Sets `SteamAppId=480` (Spacewar) in environment
2. Loads the valve DLL via `LoadLibrary("steam_api64_valve.dll")`
3. Resolves all 1,042 function pointers via `GetProcAddress`
4. Populates the ASM thunk jump table
5. Returns — game proceeds normally, calling our exports

### 2.3 ASM Thunk System

Previous versions used `.def` file forwarding (`steam_api64.SteamAPI_Foo = steam_api64_valve.SteamAPI_Foo`). This caused the Windows loader to load the valve DLL **before** our `DllMain` ran, which meant the valve DLL saw the wrong `SteamAppId` environment variable and cached the wrong AppID.

The fix: **MASM assembly thunks**. Each forwarded export is an ASM function that does an indirect jump through a function pointer:

```asm
; steam_api64_thunks.asm (auto-generated, 1,042 thunks)
EXTERNDEF g_valve_procs:QWORD

.code
__asm_thunk_SteamAPI_SteamFriends PROC
    jmp QWORD PTR [g_valve_procs + 0]    ; index 0 × 8
__asm_thunk_SteamAPI_SteamFriends ENDP

__asm_thunk_SteamAPI_SteamUtils PROC
    jmp QWORD PTR [g_valve_procs + 8]    ; index 1 × 8
__asm_thunk_SteamAPI_SteamUtils ENDP
; ... 1,040 more ...
```

The function pointer table (`g_valve_procs[]`) starts as all zeros. During `DllMain`, after we set environment variables and load the valve DLL, we fill the table:

```c
for (int i = 0; i < VALVE_THUNK_COUNT; i++) {
    FARPROC fn = GetProcAddress(g_valve_dll, g_valve_names[i]);
    g_valve_procs[i] = fn ? (UINT64)fn : (UINT64)valve_stub;
}
```

Unresolved exports point to `valve_stub()` which returns 0 instead of crashing.

### 2.4 Build Process

`build_custom_emu.py` generates everything:

```
1. Read valve DLL exports → real_exports.txt (1,042 x64 / 1,076 x86)
2. Generate steam_api64.c → all override functions + thunk table + init code
3. Generate steam_api64_thunks.asm → 1,042 ASM indirect jump thunks
4. Generate steam_api64.def → export list (overrides + thunks)
5. Compile with MSVC: cl.exe + ml64.exe → steam_api64.dll (~165 KB)
```

```powershell
python build_custom_emu.py                # x64 (default)
python build_custom_emu.py --arch x86     # x86 (32-bit games)
python build_custom_emu.py --all          # both + encrypted ticket DLLs
```

---

## 3. The Spacewar Trick

### 3.1 Why Spacewar?

**Spacewar** (AppID 480) is Valve's official Steamworks test game. It's free, everyone owns it, and Steam doesn't restrict it. When a game reports its AppID as 480:

- Steam shows "Playing **Spacewar**" to friends
- Steam doesn't check ownership (everyone owns Spacewar)
- Steam overlay works normally
- Steam P2P networking works
- Steam doesn't try to validate the game installation

This is the same technique used by the original OnlineFix. It's not a hack — Valve designed Spacewar as the Steamworks testing AppID.

### 3.2 FakeAppId vs RealAppId

The core trick is using **two AppIDs**:

| Context | AppID Used | Variable | Why |
|---------|-----------|----------|-----|
| Environment vars | 480 (Spacewar) | `g_app_id` | Steam overlay/client sees Spacewar |
| `ISteamUtils::GetAppID()` | RealAppId | `g_real_app_id` | Game needs its real ID for content |
| `ISteamApps::BIsSubscribedApp()` | Returns true | — | Ownership checks pass |
| Auth tickets | RealAppId | — | P2P auth between patched players |
| Workshop queries | RealAppId | — | Download correct workshop items |
| `GameOverlayGameId` env var | 480 | — | Overlay uses Spacewar |
| Co-op server init | 480, then RealAppId | — | Retry if Spacewar fails |

### 3.3 Environment Variable Setup

During `DllMain`, before loading the valve DLL:

```c
// Set ALL environment variables to Spacewar
char fake_str[32];
snprintf(fake_str, sizeof(fake_str), "%u", g_app_id);  // "480"
SetEnvironmentVariableA("SteamAppId", fake_str);
SetEnvironmentVariableA("SteamGameId", fake_str);
SetEnvironmentVariableA("SteamOverlayGameId", fake_str);
```

This ensures the valve DLL initializes thinking it's Spacewar. The overlay registers under Spacewar. Steam's client shows Spacewar.

### 3.4 What Players See on Steam

```
Friends List:
  YourName — Playing Spacewar        ← All patched players show this
  FriendName — Playing Spacewar      ← Friends with the patch too

Shift+Tab Overlay:
  Shows "Spacewar" in the overlay title
  Friends list, chat, invites all work
  Workshop browser shows the REAL game's workshop (via RealAppId)
```

---

## 4. Steam Init System

### 4.1 Init Chain (4 Entry Points)

Games use different Steam init functions depending on their SDK version. We override all four and they all call the same internal init logic:

```c
SteamAPI_Init()                    // Classic init (older games)
SteamAPI_InitSafe()                // Safe init (some older games)
SteamAPI_InitFlat(pOutErrMsg)      // Flat init (newer SDK)
SteamInternal_SteamAPI_Init(ver)   // Internal init (newest SDK)
```

Each override:
1. Checks if already initialized (`g_valve_ever_inited`) — prevents double-init crashes
2. Calls the valve DLL's corresponding function
3. If that fails, tries fallback init functions
4. Calls `post_init()` to load the overlay and log success

### 4.2 Valve DLL Loading

The valve DLL is loaded in `DllMain` via `LoadLibraryA`:

```c
// Try same directory as our DLL first
snprintf(valve_path, MAX_PATH, "%s\\steam_api64_valve.dll", g_our_path);
g_valve_dll = LoadLibraryA(valve_path);

// Fallback: try exe directory
if (!g_valve_dll) {
    snprintf(valve_path, MAX_PATH, "%s\\steam_api64_valve.dll", exe_dir);
    g_valve_dll = LoadLibraryA(valve_path);
}
```

After loading, we resolve key function pointers:
```c
fn_valve_Init        = GetProcAddress(g_valve_dll, "SteamAPI_Init");
fn_valve_InitSafe    = GetProcAddress(g_valve_dll, "SteamAPI_InitSafe");
fn_valve_InitFlat    = GetProcAddress(g_valve_dll, "SteamAPI_InitFlat");
fn_valve_InternalInit = GetProcAddress(g_valve_dll, "SteamInternal_SteamAPI_Init");
fn_valve_RunCallbacks = GetProcAddress(g_valve_dll, "SteamAPI_RunCallbacks");
fn_valve_RunFrame    = GetProcAddress(g_valve_dll, "SteamAPI_ManualDispatch_RunFrame");
```

### 4.3 Overlay Loading

After Steam init succeeds, `post_init()` loads the Steam overlay DLL:

```c
// Try to load GameOverlayRenderer64.dll
// 1. Check if already loaded (some games pre-load it)
// 2. Try Steam install directory
// 3. Try steamclient directory
```

The overlay is what gives you Shift+Tab. It's a real Valve DLL — we just load it into the game process. It works because we set `GameOverlayGameId=480` and the overlay uses Steam's IPC to connect to the running Steam client.

### 4.4 Shutdown / Re-Init Protection

```c
SteamAPI_Shutdown() → no-op (logs but does nothing)
```

Some games call `Shutdown()` then `Init()` again (e.g., when returning to main menu). If we let shutdown actually run, the second init fails. So we make shutdown a no-op and track `g_valve_ever_inited` to skip redundant inits.

---

## 5. Steam Auth & Tickets

### 5.1 How Steam Auth Works

Steam uses **auth session tickets** for peer-to-peer validation. When Player A connects to Player B's game:

```
Player A: GetAuthSessionTicket() → gets a ticket blob from Steam
Player A: Sends ticket to Player B over the network
Player B: BeginAuthSession(ticket, steamID) → asks Steam to validate
Steam: Sends callback to Player B with result (OK / expired / banned)
```

The ticket contains the player's SteamID, AppID, and a cryptographic signature from Valve's servers.

### 5.2 Auth Session Flow

Our proxy overrides:

```c
BeginAuthSession(ticket, steamID)
    → If EmulateTicket=1: always return OK immediately
    → If EmulateTicket=0: forward to valve DLL (real validation)

EndAuthSession(steamID)
    → Forward to valve DLL

CancelAuthTicket(handle)
    → Forward to valve DLL

UserHasLicenseForApp(steamID, appID)
    → Always return 0 (k_EUserHasLicenseResultHasLicense)
```

### 5.3 Ticket Emulation Mode

When `EmulateTicket=1` in OnlineFix.ini:

```c
BeginAuthSession() → returns k_EBeginAuthSessionResultOK immediately
```

This skips real Steam validation. Useful when:
- Both players are patched and don't need real tickets
- The game checks ticket results synchronously
- Server-side validation isn't needed

**Default is EmulateTicket=0** — real tickets are used, which is more compatible.

### 5.4 ManualDispatch Callback Interception

Some games use `SteamAPI_ManualDispatch_GetNextCallback` to poll for callbacks manually. We intercept callback types 143 (`ValidateAuthTicketResponse_t`) and 207 to force OK results when emulating tickets:

```c
if (g_emulate_ticket && pMsg->m_iCallback == 143) {
    // Force auth result to OK
    ValidateAuthTicketResponse_t* resp = (ValidateAuthTicketResponse_t*)pMsg->m_pubParam;
    resp->m_eAuthSessionResponse = 0;  // k_EAuthSessionResponseOK
}
```

### 5.5 Why Some Games Are Blocked

Games with **server-side ticket validation** can't be patched:

```
Player A → sends ticket → Game Server → sends ticket to Steam Web API
                                         → Steam checks: "Is this AppID 480?"
                                         → "Player doesn't own the real game"
                                         → REJECTED
```

Games like Rust, Palworld (EOS), and PEAK (GDK) do this. The server independently validates the ticket with Valve, and there's no way around it from the client side.

---

## 6. AppID Spoofing & Ownership

### 6.1 ISteamApps Overrides

```c
ISteamUtils::GetAppID()           → returns g_real_app_id
ISteamApps::BIsSubscribed()       → returns true
ISteamApps::BIsSubscribedApp(id)  → returns true for RealAppId
ISteamApps::BIsSubscribedFromFreeWeekend() → returns false
```

Games call `GetAppID()` to determine what content to load, what servers to connect to, what DLC to check. We return the real game's AppID so everything works.

### 6.2 DLC Unlocking

When `UnlockDLC=1`:

```c
ISteamApps::BIsDlcInstalled(dlcId) → returns true (all DLC "owned")
```

Default is off. When enabled, the game thinks all DLC is installed.

### 6.3 License Checks

```c
ISteamUser::UserHasLicenseForApp(steamID, appID)
    → returns k_EUserHasLicenseResultHasLicense (0)
```

This makes the game think every player has a license for every app. Required for some co-op games that check if the joining player owns the game.

---

## 7. Workshop Support (ISteamUGC)

### 7.1 The Problem: Vtable Calls

Many games don't call Steam Workshop functions through the flat API exports. Instead they:

```
Game → SteamInternal_FindOrCreateUserInterface("STEAMUGC_INTERFACE_VERSION021")
     → returns ISteamUGC* (a vtable pointer)
     → game calls vtable[74] for GetNumSubscribedItems
     → game calls vtable[75] for GetSubscribedItems
```

Since these are vtable calls (not exported function calls), our DLL export overrides are bypassed entirely. The game talks directly to the valve DLL's implementation.

**Example: Project Zomboid**
```
Java game → JNI → ZNetJNI64.dll → SteamInternal_FindOrCreateUserInterface
                                    → returns ISteamUGC vtable
                                    → vtable[74]() — goes to valve DLL, not our override
```

### 7.2 Vtable Hooking System

When `WorkshopSupport=1`, our proxy intercepts `SteamInternal_FindOrCreateUserInterface`:

```c
void* SteamInternal_FindOrCreateUserInterface(int hUser, const char* ver) {
    void* iface = real_FindOrCreateUserInterface(hUser, ver);

    if (strstr(ver, "STEAMUGC_INTERFACE_VERSION")) {
        // This is ISteamUGC — patch its vtable
        patch_ugc_vtable(iface);
    }

    return iface;
}
```

The vtable patching:

```c
void patch_ugc_vtable(void* iface) {
    // iface points to: [vtable_ptr, ...]
    // vtable_ptr points to: [fn0, fn1, fn2, ... fn74, fn75, fn76, fn77, ...]

    void** vtable = *(void***)iface;

    // Save originals
    orig_GetNumSubscribedItems = vtable[74];
    orig_GetSubscribedItems    = vtable[75];
    orig_GetItemState          = vtable[76];
    orig_GetItemInstallInfo    = vtable[77];

    // Make vtable writable
    DWORD oldProtect;
    VirtualProtect(&vtable[74], 4 * sizeof(void*), PAGE_READWRITE, &oldProtect);

    // Replace with our hooks
    vtable[74] = hook_GetNumSubscribedItems;
    vtable[75] = hook_GetSubscribedItems;
    vtable[76] = hook_GetItemState;
    vtable[77] = hook_GetItemInstallInfo;

    VirtualProtect(&vtable[74], 4 * sizeof(void*), oldProtect, &oldProtect);
}
```

### 7.3 Workshop Folder Scanning

Our hooks scan the filesystem for workshop mods:

```c
void scan_workshop_folder() {
    // Build path: steamapps/workshop/content/<RealAppId>/
    // Parse exe directory to find steamapps root (junction-safe)

    char* common_sep = strstr(steamapps_dir, "\\common\\");
    if (common_sep) {
        *common_sep = 0;  // truncate to steamapps root
        snprintf(workshop_path, 600, "%s\\workshop\\content\\%u",
                 steamapps_dir, g_real_app_id);
    }

    // Enumerate subdirectories — each is a mod ID
    WIN32_FIND_DATAA fd;
    HANDLE hFind = FindFirstFileA(search_path, &fd);
    while (FindNextFileA(hFind, &fd)) {
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
            UINT64 mod_id = _strtoui64(fd.cFileName, NULL, 10);
            if (mod_id > 0) {
                g_workshop_items[g_workshop_count++] = mod_id;
            }
        }
    }
}
```

### 7.4 Hooked Functions (4 Vtable Entries)

| Vtable Index | Function | What Our Hook Does |
|:---:|----------|-------------------|
| 74 | `GetNumSubscribedItems` | Returns count of mod folders found on disk |
| 75 | `GetSubscribedItems` | Fills array with mod IDs (folder names as uint64) |
| 76 | `GetItemState` | Returns `INSTALLED | SUBSCRIBED` for mods on disk |
| 77 | `GetItemInstallInfo` | Returns the full path to the mod folder + size |

### 7.5 Flat API Overrides (UGC)

For games that DO use the flat API, we also override these exports:

```
SteamAPI_ISteamUGC_GetNumSubscribedItems    → same as vtable hook
SteamAPI_ISteamUGC_GetSubscribedItems       → same as vtable hook
SteamAPI_ISteamUGC_GetItemState             → same as vtable hook
SteamAPI_ISteamUGC_GetItemInstallInfo       → same as vtable hook

SteamAPI_ISteamUGC_CreateQueryAllUGCRequest → rewrites AppId to RealAppId
SteamAPI_ISteamUGC_CreateQueryUserUGCRequest → rewrites AppId to RealAppId
SteamAPI_ISteamUGC_SubscribeItem            → rewrites AppId, forwards to valve
SteamAPI_ISteamUGC_UnsubscribeItem          → rewrites AppId, forwards to valve
SteamAPI_ISteamUGC_DownloadItem             → forwards to valve with RealAppId
SteamAPI_ISteamUGC_CreateItem               → rewrites AppId
SteamAPI_ISteamUGC_StartItemUpdate          → rewrites AppId
SteamAPI_ISteamUGC_AddItemToFavorites       → rewrites AppId
SteamAPI_ISteamUGC_RemoveItemFromFavorites  → rewrites AppId
SteamAPI_ISteamUGC_AddAppDependency         → rewrites AppId
SteamAPI_ISteamUGC_RemoveAppDependency      → rewrites AppId
SteamAPI_ISteamUGC_GetAppDependencies       → rewrites AppId
SteamAPI_ISteamUGC_BInitWorkshopForGameServer → rewrites AppId
```

All UGC functions that take an AppID parameter get the Spacewar ID replaced with the RealAppId before forwarding to the valve DLL.

### 7.6 Workshop Flow End-to-End

```
1. Game appears in Steam library (via fake appmanifest)
2. User opens Steam overlay (Shift+Tab) in-game
3. User browses Workshop → sees real game's workshop (RealAppId used)
4. User subscribes to a mod → Steam downloads it to:
   steamapps/workshop/content/<RealAppId>/<ModID>/
5. User restarts game (or reloads lua)
6. Game calls ISteamUGC::GetNumSubscribedItems()
   → Our vtable hook scans workshop folder
   → Returns count of mod folders found
7. Game calls ISteamUGC::GetSubscribedItems()
   → Our hook returns array of mod IDs
8. Game calls ISteamUGC::GetItemInstallInfo(modId)
   → Our hook returns full path to mod folder
9. Game loads the mod files from that path
```

### 7.7 Path Resolution (Junction-Safe)

The original code used `GetFullPathNameA()` to resolve the workshop path. This followed NTFS junctions to their target, which broke games like Project Zomboid that validate all file paths against their registered install prefix.

**The fix:** Build the path by parsing the exe directory string directly, without calling any path-resolution API:

```c
// exe_dir = "C:\Program Files (x86)\Steam\steamapps\common\Project Zomboid"
// Find "\common\" in the string
char* common_sep = strstr(steamapps_dir, "\\common\\");
if (common_sep) {
    *common_sep = 0;
    // steamapps_dir = "C:\Program Files (x86)\Steam\steamapps"
    snprintf(workshop_path, 600, "%s\\workshop\\content\\%u",
             steamapps_dir, g_real_app_id);
}
```

This gives us `C:\...\steamapps\workshop\content\108600` without ever resolving through a junction.

---

## 8. Achievement System

### 8.1 Achievement Popup Overlay

When `AchievementPopups=1`, the proxy creates a custom GDI overlay window that shows Steam-like toast notifications:

```
┌─────────────────────────────────────────┐
│ ■ Achievement Unlocked                   │
│   First Blood                            │
└─────────────────────────────────────────┘
  ↑ Dark rounded rect, green accent bar
  ↑ Appears bottom-right, fades in/out
```

### 8.2 How the Popup Works

```c
SteamAPI_ISteamUserStats_SetAchievement(self, "FIRST_BLOOD") {
    // 1. Show popup on a background thread
    CreateThread(NULL, 0, achievement_popup_thread, name_copy, 0, NULL);

    // 2. Forward to real valve DLL (achievement actually saves)
    return real_SetAchievement(self, "FIRST_BLOOD");
}
```

The popup thread:
1. Creates a layered window (`WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_NOACTIVATE`)
2. Draws with GDI: dark background, green accent bar, white "Segoe UI" text
3. Fade in (500ms) → Hold (3s) → Fade out (500ms)
4. Never steals focus from the game

### 8.3 Achievement Forwarding

Achievements are **real**. We forward `SetAchievement`, `StoreStats`, `GetAchievement`, and `ClearAchievement` to the valve DLL. They're stored on Steam's servers under the Spacewar AppID (480).

---

## 9. Game Server / Co-op Hosting

### 9.1 GameServer Init with AppID Retry

Some games start an internal Steam game server when the player hosts co-op. The server calls `SteamInternal_GameServer_Init_V2`, which may fail with Spacewar because Spacewar doesn't have a registered game server configuration.

Our proxy adds automatic retry:

```c
SteamInternal_GameServer_Init_V2(unIP, usGamePort, usQueryPort, eServerMode, pchVersionString) {
    // Try with current env (Spacewar 480)
    int ret = real_GameServer_Init_V2(unIP, usGamePort, usQueryPort, eServerMode, pchVersionString);

    if (ret != 0 && g_real_app_id != 0) {
        // Spacewar failed — temporarily switch to RealAppId
        SetEnvironmentVariableA("SteamAppId", real_id_str);
        SetEnvironmentVariableA("SteamGameId", real_id_str);

        ret = real_GameServer_Init_V2(unIP, usGamePort, usQueryPort, eServerMode, pchVersionString);

        // Restore Spacewar for client side
        SetEnvironmentVariableA("SteamAppId", "480");
        SetEnvironmentVariableA("SteamGameId", "480");
    }

    return ret;
}
```

### 9.2 Why Spacewar Fails for Hosting

Valve registers game server configurations per AppID. Spacewar (480) has no registered server config for most game modes. When a game tries to init a game server as Spacewar, Valve returns error 3 (`k_ESteamAPIInitResult_FailedGeneric`).

By temporarily switching to the RealAppId, the server init uses the game's actual server configuration and succeeds.

### 9.3 Game-Specific Server Fixes

| Game | Fix Required |
|------|-------------|
| Project Zomboid | Rename `ZNetNoSteam64.dll` → `.bak` (forces Steam networking over LAN-only) |
| Other games | Usually work out of box with the retry logic |

---

## 10. Steam Library Integration

### 10.1 Fake Appmanifest System

Steam tracks installed games via `appmanifest_<AppID>.acf` files in the `steamapps/` directory. By creating a fake manifest, we tell Steam "this game is installed here" — and Steam believes it.

This enables:
- Game appears in your Steam library
- Workshop downloads work (Steam knows where the game is)
- Steam can track game hours
- Shift+Tab overlay works more reliably

### 10.2 Appmanifest Format & Key Fields

```acf
"AppState"
{
    "appid"                     "108600"           ← Real game AppID
    "Universe"                  "1"                ← Always 1 (public)
    "name"                      "Project Zomboid"  ← Display name
    "StateFlags"                "4"                ← 4 = fully installed
    "installdir"                "Project Zomboid"  ← Folder name in common/
    "LastUpdated"               "1735603200"       ← Unix timestamp
    "SizeOnDisk"                "0"                ← Can be 0
    "buildid"                   "27379912"         ← MUST match Steam's latest
    "LastOwner"                 "76561198585867570" ← Your Steam64 ID
    "UpdateResult"              "0"                ← 0 = success
    "AutoUpdateBehavior"        "1"                ← 1 = auto-update off
}
```

**Critical fields:**
- **`StateFlags=4`** — "fully installed". If set to 516 (update failed), Steam won't let you play.
- **`buildid`** — must match Steam's current build ID. If wrong, Steam may try to "update" the game and fail. Get this from lua manifests.
- **`UpdateResult=0`** — success. Value 11 means "update failed" and Steam shows a warning.
- **`installdir`** — the folder name under `steamapps/common/`. Must match exactly.

### 10.3 Build IDs from Lua Manifests

We use lua manifest files from [Hubcap Manifest](https://hubcapmanifest.com/). These are zip files named `<AppID>.zip` containing a `.lua` with metadata:

```lua
-- 548430's Lua and Manifest Created by Hubcap Manifest
-- Deep Rock Galactic
-- Build: 27475788 (public branch)
-- Build Date: December 17, 2026 at 09:34:25 EST
```

Our `parse_lua_manifest()` function extracts the build ID and game name from these files. We have 49 manifests covering most games.

### 10.4 Directory Junctions

Patched games live in `C:\Games\` but Steam expects them in `steamapps\common\`. We bridge this with **NTFS directory junctions** (like symlinks for directories):

```
Steam sees:  C:\...\Steam\steamapps\common\Deep Rock Galactic\
Actually is: C:\Games\deeprockgalactic\steamapps\common\Deep_Rock_Galactic\
             (junction links the two)
```

```powershell
# Creating a junction
mklink /J "C:\...\Steam\steamapps\common\Deep Rock Galactic" "C:\Games\deeprockgalactic\steamapps\common\Deep_Rock_Galactic"
```

### 10.5 Junction Direction (Why It Matters)

For most games, junction direction doesn't matter. But **some games validate file paths** against their registered install directory.

**Project Zomboid example:**

PZ's `ZomboidFileSystem.validatePrefix()` checks that every file path starts with the game's install directory. If the game is registered at `C:\...\Steam\steamapps\common\Project Zomboid\`, then every file must be under that path.

If we junction Steam→Cracked, PZ resolves through the junction and sees `C:\Games\projectzomboid\...` which fails validation.

**Solution: Reverse the junction.** Game files physically live at the Steam path. The cracked folder is a junction TO the Steam path:

```
C:\Games\projectzomboid\... → junction TO → C:\...\Steam\steamapps\common\Project Zomboid\
                                             (files actually here)
```

### 10.6 Automated Setup for All Games

```powershell
# Set up ALL games in C:\Games for Steam library
python build_custom_emu.py --setup-library

# Preview what would change (no modifications)
python build_custom_emu.py --setup-library --dry-run

# Single game
python build_custom_emu.py --setup-game "C:\Games\lethalcompany"

# Custom games directory
python build_custom_emu.py --setup-library --games-dir "D:\MyGames"
```

The automation does everything per game:
1. Finds AppID from `OnlineFix.ini` or `steam_appid.txt`
2. Parses lua manifest for build ID and game name
3. Creates `appmanifest_<AppID>.acf` in `steamapps/`
4. Creates junction from `steamapps/common/<GameName>/` → game folder
5. Backs up original `steam_api64.dll` → `steam_api64_valve.dll`
6. Deploys proxy DLL + creates `OnlineFix.ini` if missing
7. Creates `workshop/content/<AppID>/` directory

**Restart Steam after running to pick up the new manifests.**

---

## 11. Online Multiplayer

### 11.1 How Connections Work

All patched players appear as "Playing Spacewar" on Steam. They connect via Steam's real P2P networking:

```
Player A (Spacewar 480)  ←── Steam P2P / Relay ──→  Player B (Spacewar 480)
        ↓                                                     ↓
   Our proxy DLL                                        Our proxy DLL
        ↓                                                     ↓
   Valve DLL (real Steam)                             Valve DLL (real Steam)
```

Steam handles NAT traversal, relay servers, and fallback networking. We don't touch any of this — it all goes through the valve DLL.

### 11.2 Connection Methods

| Method | How | When to Use |
|--------|-----|-------------|
| **Steam invite** | Shift+Tab → Friends → Invite to Game | Both players patched, friends on Steam |
| **Direct IP** | Enter IP:port in game's server browser | LAN, ZeroTier, or Hamachi |
| **Steam lobby** | Game creates a lobby, friends join via invite | Games with lobby system |

### 11.3 Sharing the Patch With Friends

To play with a friend (even if they own the game legitimately):

**Files to send:**
- `steam_api64.dll` (our proxy, ~165 KB)
- `OnlineFix.ini` (config with the game's RealAppId)

**Friend's steps:**
1. Go to their game install folder
2. Rename `steam_api64.dll` → `steam_api64_valve.dll`
3. Copy in our `steam_api64.dll` + `OnlineFix.ini`
4. (Game-specific) Apply any game-specific fixes (see §9.3)

Both players now appear as Spacewar and can connect to each other.

---

## 12. Configuration Reference

### 12.1 OnlineFix.ini

```ini
[Main]
FakeAppId=480              ; Spacewar (don't change unless testing)
RealAppId=108600           ; The actual game AppID
Language=english           ; Game language override
AchievementPopups=1        ; Show achievement popup overlay (0/1)
WorkshopSupport=1          ; Enable ISteamUGC vtable hooking (0/1)

[Misc]
DisableManualDispatch=0    ; Skip ManualDispatch_Init (fixes FNA/x86 freezes)
UnlockDLC=0                ; Report all DLC as installed (0/1)
EmulateTicket=0            ; Force auth sessions to OK (0/1)
Debug=0                    ; Verbose logging (0/1)
```

### 12.2 steam_appid.txt Fallback

If `OnlineFix.ini` is not found, the proxy reads `steam_appid.txt` for the AppID:

```
108600
```

This is the standard Steamworks file. Used as a last resort — `OnlineFix.ini` has more options.

### 12.3 dlllist.txt (Extra DLL Loading)

The proxy reads `dlllist.txt` from its directory and loads each listed DLL at init time:

```
PlayFabBypass.dll
PhotonAuthBypass.dll
```

Used for games that need third-party auth bypass DLLs alongside the proxy.

---

## 13. Logging & Debugging

The proxy writes `emu.log` in its own directory:

```
[PROXY] [0.005] Config: FakeAppId=480 RealAppId=108600 EmulateTicket=0 WorkshopSupport=1 (from ...\OnlineFix.ini)
[PROXY] [0.005] Universal Proxy v1.0 (x64, build Dec 30 2026)
[PROXY] [0.005] Game: java.exe | FakeAppID=480 RealAppID=108600
[PROXY] [0.006] Env: SteamAppId=480 SteamGameId=480 OverlayGameId=480 (all Spacewar)
[PROXY] [0.007] Valve DLL: 00007FFD54BD0000 Init=... RunCB=... RunFrame=...
[PROXY] [0.008] Valve thunks: 1042/1042 resolved, 0 stubbed
[PROXY] [0.015] DllMain complete -- all Steam calls forwarded to valve DLL
[PROXY] [23.313] SteamInternal_GameServer_Init_V2(AppId=480) -> 0
```

**Timestamps** use `QueryPerformanceCounter` for sub-millisecond precision.

**What to look for:**
- `resolved, 0 stubbed` — all exports matched the valve DLL
- `N stubbed` — N exports couldn't be found (may crash if game calls them)
- `Valve init failed` — Steam client may not be running
- `GameServer_Init_V2 -> 3` then `retry -> 0` — AppID retry worked
- `Overlay: FAILED` — Shift+Tab won't work (Steam not installed?)

---

## 14. Engine Compatibility

| Engine | DLL Location | Notes |
|--------|-------------|-------|
| Unity (Mono) | `GameName_Data/Plugins/x86_64/` | Most common |
| Unity (IL2CPP) | `GameName_Data/Plugins/x86_64/` | Same as Mono |
| Unreal Engine 4/5 | Game root or `Binaries/Win64/` | Varies |
| Godot | Game root | Simple layout |
| Source Engine | `bin/` (x86) or `bin/win64/` | Valve's own engine |
| Java (steamworks4j) | Game root (java.library.path) | PZ, Necesse |
| XNA/FNA | Game root | x86, may need DisableManualDispatch=1 |
| GameMaker | Game root | x86 |
| Custom | Wherever `steam_api64.dll` lives | Cuphead, Noita, etc. |

---

## 15. Complete Override Reference

All functions overridden by the proxy (not forwarded to valve DLL):

### Init / Shutdown (8)
| Function | Behavior |
|----------|----------|
| `SteamAPI_Init` | Init chain with fallbacks, sets Spacewar env |
| `SteamAPI_InitSafe` | Same init chain |
| `SteamAPI_InitFlat` | Same init chain (newer SDK) |
| `SteamInternal_SteamAPI_Init` | Same init chain (newest SDK) |
| `SteamAPI_Shutdown` | No-op (prevents re-init crashes) |
| `SteamAPI_RestartAppIfNecessary` | Returns false, sets RealAppId if passed |
| `SteamAPI_RunCallbacks` | Forwards + pumps relay DLL |
| `SteamAPI_ManualDispatch_RunFrame` | Forwards + pumps relay |

### ManualDispatch (2)
| Function | Behavior |
|----------|----------|
| `SteamAPI_ManualDispatch_Init` | Skippable via DisableManualDispatch=1 |
| `SteamAPI_ManualDispatch_GetNextCallback` | Intercepts auth callbacks 143/207 |

### AppID / Ownership (5)
| Function | Behavior |
|----------|----------|
| `SteamAPI_ISteamUtils_GetAppID` | Returns RealAppId |
| `SteamAPI_ISteamApps_BIsSubscribed` | Returns true |
| `SteamAPI_ISteamApps_BIsSubscribedApp` | Returns true for RealAppId |
| `SteamAPI_ISteamApps_BIsDlcInstalled` | Returns true (if UnlockDLC=1) |
| `SteamAPI_ISteamApps_BIsSubscribedFromFreeWeekend` | Returns false |

### Auth / Tickets (4)
| Function | Behavior |
|----------|----------|
| `SteamAPI_ISteamUser_BeginAuthSession` | OK result (if EmulateTicket=1) or forward |
| `SteamAPI_ISteamUser_EndAuthSession` | Forward to valve |
| `SteamAPI_ISteamUser_CancelAuthTicket` | Forward to valve |
| `SteamAPI_ISteamUser_UserHasLicenseForApp` | Returns "has license" |

### Achievements (4)
| Function | Behavior |
|----------|----------|
| `SteamAPI_ISteamUserStats_SetAchievement` | Shows popup + forwards |
| `SteamAPI_ISteamUserStats_GetAchievement` | Forward to valve |
| `SteamAPI_ISteamUserStats_ClearAchievement` | Forward to valve |
| `SteamAPI_ISteamUserStats_StoreStats` | Forward to valve |

### Workshop / UGC (17)
| Function | Behavior |
|----------|----------|
| `SteamInternal_FindOrCreateUserInterface` | Patches ISteamUGC vtable |
| `SteamAPI_ISteamUGC_GetNumSubscribedItems` | Scans workshop folder |
| `SteamAPI_ISteamUGC_GetSubscribedItems` | Returns mod ID list |
| `SteamAPI_ISteamUGC_GetItemState` | Returns installed state |
| `SteamAPI_ISteamUGC_GetItemInstallInfo` | Returns mod path |
| `SteamAPI_ISteamUGC_CreateQueryAllUGCRequest` | Rewrites AppId |
| `SteamAPI_ISteamUGC_CreateQueryAllUGCRequestPage` | Rewrites AppId |
| `SteamAPI_ISteamUGC_CreateQueryAllUGCRequestCursor` | Rewrites AppId |
| `SteamAPI_ISteamUGC_CreateQueryUserUGCRequest` | Rewrites AppId |
| `SteamAPI_ISteamUGC_SubscribeItem` | Rewrites AppId + forwards |
| `SteamAPI_ISteamUGC_UnsubscribeItem` | Rewrites AppId + forwards |
| `SteamAPI_ISteamUGC_DownloadItem` | Forwards to valve |
| `SteamAPI_ISteamUGC_CreateItem` | Rewrites AppId |
| `SteamAPI_ISteamUGC_StartItemUpdate` | Rewrites AppId |
| `SteamAPI_ISteamUGC_AddItemToFavorites` | Rewrites AppId |
| `SteamAPI_ISteamUGC_RemoveItemFromFavorites` | Rewrites AppId |
| `SteamAPI_ISteamUGC_BInitWorkshopForGameServer` | Rewrites AppId |

### Game Server (5)
| Function | Behavior |
|----------|----------|
| `SteamGameServer_Init` | Forward to valve |
| `SteamInternal_GameServer_Init_V2` | Auto-retry with RealAppId if Spacewar fails |
| `SteamGameServer_InitSafe` | Forward to valve |
| `SteamGameServer_Shutdown` | Forward to valve |
| `SteamGameServer_RunCallbacks` | Forward to valve |

### Friends (1)
| Function | Behavior |
|----------|----------|
| `SteamAPI_SteamFriends_v018` | Forward, used for overlay friend list |

### Data (1)
| Function | Behavior |
|----------|----------|
| `g_pSteamClientGameServer` | Exported global (NULL) |

**Total: ~47 overrides + 4 vtable hooks + ~1,042 ASM thunks = full coverage**
