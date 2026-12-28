# Custom Steam Emulator — Full Documentation

## Table of Contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [How It Works](#how-it-works)
4. [Implemented Interfaces](#implemented-interfaces)
5. [Auth Ticket System](#auth-ticket-system)
6. [Steam Overlay Integration](#steam-overlay-integration)
7. [Callback System](#callback-system)
8. [Valve DLL Bridge](#valve-dll-bridge)
9. [Workshop Support](#workshop-support)
10. [Configuration](#configuration)
11. [Building](#building)
12. [Deployment](#deployment)
13. [Game Compatibility](#game-compatibility)
14. [Comparison with OnlineFix](#comparison-with-onlinefix)
15. [Troubleshooting](#troubleshooting)

---

## Overview

The Custom Steam Emulator is a full drop-in replacement for Valve's `steam_api64.dll` (and `steam_api.dll` for 32-bit games). It implements all ~1337 exported functions from the real Steam API, allowing any Steam game to run with:

- **Real Steam overlay** (Shift+Tab) showing Spacewar
- **Real Steam username** from the logged-in Steam account
- **Multiplayer invites** via Spacewar (AppID 480)
- **Auth ticket generation** for games that validate ownership
- **Full lobby system** forwarded to Steam's real matchmaking
- **P2P networking** via Steam Networking Sockets (GNS) and old ISteamNetworking
- **Workshop support** via local folders and Steam's real workshop content

### Three Patching Modes

| Feature | Hook Mode | Proxy Mode | Custom Emu Mode |
|---------|-----------|------------|-----------------|
| Requires real Steam DLL | Yes (hooks it) | Yes (wraps _o.dll) | No (replaces entirely) |
| DLL size | Minimal | Minimal | ~278KB (x64) / ~256KB (x86) |
| Export count | Patches existing | Forwards all | 1337 full implementations |
| Overlay | Via real Steam | Via real Steam | Via IPC + steamclient64.dll |
| Auth tickets | Real Steam's | Real Steam's | Custom generated (fake) |
| Control level | Low | Medium | Full |

---

## Architecture

```
Game Process
├── steam_api64.dll              ← Our custom emulator (278KB)
│   ├── Valve DLL Bridge         ← Loads steam_api64_valve.dll for IPC
│   │   ├── SteamAPI_Init()      → Registers as Spacewar (480)
│   │   ├── SteamFriends()       → Real persona name + friend list
│   │   ├── SteamMatchmaking()   → Real lobby create/join/invite
│   │   ├── SteamUserStats()     → Real stats/achievements/leaderboards
│   │   ├── SteamNetworking()    → Real old P2P forwarding
│   │   ├── SteamRemotePlay()    → Real Remote Play Together
│   │   └── SteamScreenshots()   → Real screenshot integration
│   │
│   ├── Auth System
│   │   ├── GetAuthSessionTicket()   → 224-byte fake ticket
│   │   ├── GetEncryptedAppTicket()  → 280-byte encrypted ticket
│   │   ├── BeginAuthSession()       → Always returns OK
│   │   └── HTTP auth bypass         → Intercepts auth URLs, returns 200
│   │
│   ├── Callback System
│   │   ├── RegisterCallback()       → Queue-based dispatch
│   │   ├── RegisterCallResult()     → Per-call result tracking
│   │   └── RunCallbacks()           → Dispatch + valve DLL forwarding
│   │
│   ├── Interface Singletons (22 interfaces)
│   │   ├── ISteamUser, ISteamFriends, ISteamApps, ISteamUtils
│   │   ├── ISteamMatchmaking, ISteamMatchmakingServers
│   │   ├── ISteamUserStats (with leaderboards)
│   │   ├── ISteamNetworkingSockets, ISteamNetworkingUtils
│   │   ├── ISteamNetworking (old P2P)
│   │   ├── ISteamNetworkingMessages
│   │   ├── ISteamRemoteStorage (local file I/O)
│   │   ├── ISteamUGC (workshop folder scanning)
│   │   ├── ISteamHTTP (request/response stubs)
│   │   ├── ISteamInput/Controller (stub)
│   │   ├── ISteamInventory (stub)
│   │   ├── ISteamScreenshots, ISteamRemotePlay
│   │   ├── ISteamParties, ISteamMusic, ISteamVideo
│   │   └── ISteamTimeline
│   │
│   └── Smart Stubs
│       └── 1149 additional exports auto-generated to match real DLL
│
├── steam_api64_valve.dll        ← Renamed clean Valve DLL
├── OnlineFix.ini                ← Config file
├── steam_appid.txt              ← Contains "480"
│
├── winmm.dll                   ← DLL hijack loader (optional)
├── SteamOverlay64.dll          ← Overlay activation (optional)
├── OnlineFix64.dll             ← LoadLibrary/GPA hooks (optional)
└── dlllist.txt                 ← DLL load list (optional)
```

---

## How It Works

### Initialization Flow

1. **Game loads steam_api64.dll** — Our emulator DLL is loaded instead of Valve's
2. **SteamAPI_Init() called** — Triggers `lazy_init()`:
   - Reads `OnlineFix.ini` for RealAppId, FakeAppId (480), language, DLC list
   - Sets environment: `SteamAppId=480`, `SteamGameId=480`, `SteamOverlayGameId=480`
   - Loads `steam_api64_valve.dll` (the renamed real Valve DLL)
   - Calls valve's `SteamAPI_Init()` which registers with Steam as Spacewar
   - Loads all valve interface pointers (Friends, Matchmaking, UserStats, etc.)
   - Gets real SteamID and persona name from valve DLL
   - Initializes callback system
3. **Game calls Steam API functions** — Our emulator handles them:
   - Core functions (auth, ownership, AppID) are handled internally
   - Social functions (friends, overlay, lobby) are forwarded to valve DLL
   - Networking (GNS, old P2P) is forwarded to valve DLL
   - Storage functions use local file I/O

### The Spacewar Trick

The key insight: Steam's overlay and multiplayer system identify games by AppID. By registering as **Spacewar (AppID 480)** — a free test game every Steam account owns — we get:

- Steam overlay shows "Playing Spacewar" (friends can join)
- Multiplayer invites work (invite dialog uses Spacewar's AppID)
- No license check (everyone owns Spacewar)
- Real Steam networking (lobbies, P2P, relay servers)

But internally, auth tickets use the **RealAppId** so game servers accept them.

### Interface Resolution

Games request interfaces by version string (e.g., `"SteamUser021"`, `"SteamFriends017"`). Our emulator uses case-insensitive substring matching (`stristr`) to route to the correct singleton:

```c
if (stristr(ver, "SteamUser")) return &g_user;
if (stristr(ver, "SteamFriends")) return &g_friends;
if (stristr(ver, "SteamMatchmaking")) return &g_matchmaking;
// ... 20+ more interfaces
```

This handles all interface versions without needing version-specific code.

---

## Implemented Interfaces

### ISteamUser
- `GetSteamID()` — Returns real SteamID from valve DLL (or machine-hash fallback)
- `BLoggedOn()` — Always true
- `GetAuthSessionTicket()` — Generates 224-byte fake ticket
- `BeginAuthSession()` / `EndAuthSession()` — Always OK
- `GetEncryptedAppTicket()` — 280-byte encrypted ticket with envelope
- `RequestEncryptedAppTicket()` — Queues callback with ticket data
- `GetPlayerSteamLevel()` — Returns 10
- `GetAuthTicketForWebApi()` — Returns web API ticket handle

### ISteamFriends
- `GetPersonaName()` — Real name from valve DLL
- `GetFriendPersonaName()` — Forwarded to valve DLL
- `GetFriendCount()` / `GetFriendByIndex()` — Forwarded
- `ActivateGameOverlay()` — Forwarded (opens Steam overlay)
- `ActivateGameOverlayInviteDialog()` — Forwarded (invite friends)
- `InviteUserToGame()` — Forwarded
- `SetRichPresence()` / `ClearRichPresence()` — Forwarded to valve DLL
- `GetFriendGamePlayed()`, `GetFriendPersonaState()` — Forwarded

### ISteamMatchmaking
Full lobby system forwarded to valve DLL:
- `CreateLobby()`, `JoinLobby()`, `LeaveLobby()`
- `RequestLobbyList()`, `AddRequestLobbyListFilter*()`
- `SetLobbyData()`, `GetLobbyData()`
- `GetNumLobbyMembers()`, `GetLobbyMemberByIndex()`
- `GetLobbyOwner()`, `InviteUserToLobby()`
- `SetLobbyType()`, `SetLobbyJoinable()`

### ISteamUserStats
Stats and achievements forwarded to valve DLL:
- `RequestCurrentStats()`, `GetStat()`, `SetStat()`, `StoreStats()`
- `GetAchievement()`, `SetAchievement()`, `ClearAchievement()`
- **Achievement Popup**: `SetAchievement()` triggers a visual toast notification (gold title, dark background, 4s fade-out)
- **Leaderboards**: `FindLeaderboard()`, `FindOrCreateLeaderboard()`, `UploadLeaderboardScore()`, `DownloadLeaderboardEntries()` — forwarded with local fallback

### ISteamNetworkingSockets (GNS)
Modern P2P networking forwarded to valve DLL:
- `CreateListenSocketP2P()`, `ConnectP2P()`
- `SendMessageToConnection()`, `ReceiveMessagesOnConnection()`
- `AcceptConnection()`, `CloseConnection()`
- `GetConnectionInfo()`, `CreatePollGroup()`
- All flat API exports with proper x86 thiscall handling

### ISteamNetworkingMessages (v002)
Newer messaging API, fully forwarded to valve DLL when available:
- `SendMessageToUser()`, `ReceiveMessagesOnChannel()`
- `AcceptSessionWithUser()`, `CloseSessionWithUser()`
- `CloseChannelWithUser()`, `GetSessionConnectionInfo()`
- Falls back to stub returns in standalone mode

### ISteamNetworking (Old P2P)
Legacy P2P forwarded via vtable dispatch:
- `SendP2PPacket()`, `IsP2PPacketAvailable()`, `ReadP2PPacket()`
- `AcceptP2PSessionWithUser()`, `CloseP2PSessionWithUser()`
- `GetP2PSessionState()`, `AllowP2PPacketRelay()`

### ISteamAppTicket
Ownership ticket generation with real ticket data:
- `GetAppOwnershipTicketData()` — Builds 128-byte ticket with AppID, SteamID, timestamp, ownership flags, and 64-byte random signature
- Returns proper field offsets for AppID (offset 4), SteamID (offset 8), and signature (offset 64)

### ISteamGameServer
Comprehensive game server emulation (25+ functions):
- `InitGameServer()`, `LogOn()`, `LogOnAnonymous()`, `LogOff()`
- `GetAuthSessionTicket()` — Generates proper 224-byte tickets for dedicated servers
- `BeginAuthSession()` — Always approves, queues GSValidateAuthTicketResponse callback
- `GetSteamID()` — Returns g_steam_id + 1 (server ID)
- `GetPublicIP()` (v1 and v2 struct-return), `HandleIncomingPacket()`, `GetNextOutgoingPacket()`
- Full server config: `SetProduct()`, `SetGameDescription()`, `SetModDir()`, `SetServerName()`, etc.
- `EnableHeartbeats()`, `ForceHeartbeat()`, `AssociateWithClan()`

### ISteamRemoteStorage
Local file storage in `emu_storage/` directory:
- `FileWrite()`, `FileRead()` — Real file I/O
- `FileExists()`, `GetFileSize()`, `FileDelete()`
- `GetFileCount()`, `GetFileNameAndSize()`
- `GetQuota()` — Returns 1GB available
- `IsCloudEnabledForAccount()` / `ForApp()` — Returns true

### ISteamUGC (Workshop)
Local workshop folder scanning:
- Scans `{game_dir}/emu_workshop/{appid}/` for local mods
- Scans Steam's real workshop folder (`steamapps/workshop/content/{appid}/`)
- `GetNumSubscribedItems()`, `GetSubscribedItems()`
- `GetItemState()` — Returns subscribed+installed for found items
- `GetItemInstallInfo()` — Returns real folder path
- Up to 256 workshop items tracked

### ISteamHTTP
Full HTTP request/response system:
- `CreateHTTPRequest()`, `SetHTTPRequestHeaderValue()`
- `SendHTTPRequest()` — Returns 200 OK
- `GetHTTPResponseBodySize()`, `GetHTTPResponseBodyData()`
- `ReleaseHTTPRequest()`
- Auth URL interception for game validation bypass

### ISteamApps
- `BIsSubscribed()`, `BIsSubscribedApp()` — Always true
- `BIsDlcInstalled()` — True for all configured DLCs
- `GetCurrentGameLanguage()` — From OnlineFix.ini or system
- `GetAppBuildId()` — From OnlineFix.ini
- `GetDLCCount()`, `BGetDLCDataByIndex()` — From config or auto-detected
- `GetAppInstallDir()` — Returns game directory

### ISteamUtils
- `GetAppID()` — Returns FakeAppId (480)
- `GetCurrentBatteryPower()` — Returns 255 (AC power)
- `GetIPCountry()` — Returns "US"
- `GetSteamUILanguage()` — From config
- `IsOverlayEnabled()` — Returns true
- `IsSteamRunningInVR()` — Returns false
- `GetServerRealTime()` — Returns current time

### ISteamInput / ISteamController
- `Init()`, `Shutdown()`, `RunFrame()`
- `GetConnectedControllers()` — Returns 0 (no emulated controllers)
- `GetActionSetHandle()`, `GetDigitalActionHandle()`, `GetAnalogActionHandle()`
- `TriggerVibration()`, `ShowBindingPanel()`

### ISteamInventory
- `GetResultStatus()` — Returns OK
- `GetAllItems()`, `GetItemsByID()` — Returns empty
- `SerializeResult()`, `DeserializeResult()`

### ISteamScreenshots
Forwarded to valve DLL:
- `WriteScreenshot()`, `AddScreenshotToLibrary()`
- `TriggerScreenshot()`, `HookScreenshots()`
- `SetLocation()`, `TagUser()`, `TagPublishedFile()`

### ISteamRemotePlay
Forwarded to valve DLL:
- `GetSessionCount()`, `GetSessionID()`
- `GetSessionSteamID()`, `GetSessionClientName()`
- `BSendRemotePlayTogetherInvite()`, `BStartRemotePlayTogether()`

### ISteamParties
- `GetNumActiveBeacons()`, `CreateBeacon()`
- `JoinParty()`, `OnReservationCompleted()`
- `DestroyBeacon()`, `GetAvailableBeaconLocations()`

### ISteamMusic
- `BIsEnabled()`, `BIsPlaying()`, `GetPlaybackStatus()`
- `Play()`, `Pause()`, `PlayPrevious()`, `PlayNext()`
- `SetVolume()`, `GetVolume()`

### ISteamVideo
- `GetVideoURL()`, `IsBroadcasting()`
- `GetOPFSettings()`, `GetOPFStringForApp()`

### ISteamTimeline
- `SetTimelineStateDescription()`, `ClearTimelineStateDescription()`
- `AddTimelineEvent()`, `SetTimelineGameMode()`
- `AddInstantaneousTimelineEvent()`, `AddRangeTimelineEvent()`
- `StartRangeTimelineEvent()`, `EndRangeTimelineEvent()`

---

## Auth Ticket System

### Standard Auth Tickets (224 bytes)

Generated by `GetAuthSessionTicket()`. Structure:

```
Offset  Size  Field
0x00    4     GC Token length (20)
0x04    8     Token ID (random)
0x0C    8     SteamID
0x14    4     Generation timestamp
0x18    4     Session length (24)
0x1C    4     Unknown (1)
0x20    4     Unknown (2)
0x24    8     SteamID (again)
0x2C    4     AppID (RealAppId)
0x30    4     External IP (1.2.3.4)
0x34    4     Internal IP (127.0.0.1)
0x38    4     Flags (0)
0x3C    4     Timestamp
0x40    4     Connection count
0x44    8     Ownership section: length
0x4C    4     Ownership flags (0x05)
0x50    4     AppID
0x54    8     SteamID
0x5C    4     Timestamp
0x60    4     DLC count (1)
0x64    4     AppID
0x68    64    Signature (random bytes)
0xA8    32    HMAC padding
```

### Encrypted App Tickets (280 bytes)

Generated by `RequestEncryptedAppTicket()`. Envelope format:

```
Offset  Size  Field
0x00    4     Magic/version
0x04    4     Ticket size
0x08    8     SteamID
0x10    4     AppID
0x14    ..    Inner ticket data (same as standard)
..      16    HMAC-like footer
```

### Auth Validation

- `BeginAuthSession()` — Always returns `k_EBeginAuthSessionResultOK`
- `ValidateAuthTicketResponse_t` callback — Always sends `k_EAuthSessionResponseOK`
- HTTP auth URL interception — Any URL containing `ticket`, `auth`, `validate`, `session`, `license`, `token`, `verify`, or `account` returns `{"success":true, "steamid":"<SteamID>", ...}`

---

## Steam Overlay Integration

The overlay works through a **hybrid approach**:

1. **Our emulator** handles all API calls (auth, matchmaking, stats)
2. **Valve's real steamclient64.dll** provides the IPC connection to Steam
3. **Steam's overlay renderer** (GameOverlayRenderer64.dll) draws the overlay

### How the overlay activates:

1. Our DLL sets `SteamAppId=480` in environment
2. Loads `steam_api64_valve.dll` and calls its `SteamAPI_Init()`
3. Valve DLL connects to Steam via IPC, registering as Spacewar
4. Steam's overlay hooks into the game's render pipeline
5. Shift+Tab activates the overlay showing "asistant - Spacewar"

### Overlay forwarding:

All overlay-related calls are forwarded to the valve DLL's flat API:
- `ActivateGameOverlay("Friends")` → Opens friends list
- `ActivateGameOverlayInviteDialog(lobbyId)` → Opens invite dialog
- `ActivateGameOverlayToWebPage(url)` → Opens web browser
- `ActivateGameOverlayToStore(appId)` → Opens store page

---

## Callback System

### Architecture

```c
// Callback registration
struct CBEntry {
    int id;              // Callback ID (e.g., 101 = PersonaStateChange)
    void* callback;      // Pointer to game's callback handler
    int size;            // Size of callback data struct
    int iface;           // Interface index
};

// Callback queue
struct CBQueued {
    int id;              // Callback ID
    char data[512];      // Callback data
    int size;            // Data size
};

// Call result tracking
struct CREntry {
    uint64_t handle;     // API call handle
    void* callback;      // Result handler
    int id;              // Expected callback ID
    int size;            // Result struct size
    int fired;           // Already delivered?
};
```

### Dispatch Flow

1. Game calls `SteamAPI_RunCallbacks()`
2. Our emulator:
   a. Dispatches any queued callbacks to registered handlers
   b. Dispatches any pending call results
   c. Forwards to valve DLL's `SteamAPI_RunCallbacks()` for real Steam callbacks

### ManualDispatch Support

For games using the newer manual dispatch API (e.g., Factorio):
- `SteamAPI_ManualDispatch_Init()`
- `SteamAPI_ManualDispatch_RunFrame()`
- `SteamAPI_ManualDispatch_GetNextCallback()`
- `SteamAPI_ManualDispatch_FreeLastCallback()`
- `SteamAPI_ManualDispatch_GetAPICallResult()`

---

## Valve DLL Bridge

The valve DLL bridge is the core of how we get real Steam functionality while controlling the game's view of the API.

### Loading

```c
void valve_dll_init() {
    // Load renamed valve DLL
    g_valve_dll = LoadLibraryA("steam_api64_valve.dll");
    
    // Get core functions
    g_valve_init = GetProcAddress(g_valve_dll, "SteamAPI_Init");
    g_valve_shutdown = GetProcAddress(g_valve_dll, "SteamAPI_Shutdown");
    g_valve_runcb = GetProcAddress(g_valve_dll, "SteamAPI_RunCallbacks");
    
    // Get interface accessors
    g_valve_SteamFriends = GetProcAddress(g_valve_dll, "SteamAPI_SteamFriends_v017");
    g_valve_SteamMatchmaking = GetProcAddress(g_valve_dll, "SteamAPI_SteamMatchmaking_v009");
    g_valve_SteamUserStats = GetProcAddress(g_valve_dll, "SteamAPI_SteamUserStats_v012");
    // ... 20+ more interface accessors
    
    // Get flat API function pointers for forwarding
    g_valve_GetPersonaName = GetProcAddress(g_valve_dll, 
        "SteamAPI_ISteamFriends_GetPersonaName");
    // ... 50+ function pointers
}
```

### What Gets Forwarded vs Emulated

| Category | Forwarded to Valve | Emulated Locally |
|----------|-------------------|------------------|
| Identity | Persona name, SteamID | — |
| Friends | Friend list, state, game info | — |
| Overlay | All overlay functions | — |
| Matchmaking | Lobby create/join/invite | — |
| Stats | Stats, achievements | Leaderboard fallback |
| Networking | GNS, old P2P | — |
| Auth | — | Ticket generation |
| Ownership | — | Always true |
| DLC | — | Config-based |
| Storage | — | Local file I/O |
| Workshop | — | Folder scanning |

---

## Workshop Support

### Local Workshop Folders

Games scan two directories for workshop content:

1. **`{game_dir}/emu_workshop/{RealAppId}/`** — Local mod folder
   - Each subfolder is a workshop item (folder name = item ID)
   - Drop mod files directly into numbered folders

2. **Steam's workshop folder** — `{SteamPath}/steamapps/workshop/content/{RealAppId}/`
   - If you have workshop items downloaded via the manifest trick

### Steam Manifest Generator

Create an `appmanifest_*.acf` file so Steam thinks a game is installed:

```bash
python build_custom_emu.py --manifest 548430 "Deep Rock Galactic" Deep_Rock_Galactic
```

This creates `appmanifest_548430.acf` in Steam's steamapps folder. After restarting Steam, Workshop downloads become available for that AppID.

---

## Configuration

### OnlineFix.ini

```ini
[Main]
RealAppId=431240          ; The game's real Steam AppID
FakeAppId=480             ; Spacewar (always 480)
Language=english          ; Game language
BuildId=12345             ; Build ID (some games check this)

[Misc]
Debug=1                   ; Enable debug logging (emu_log_*.txt)
EmulateTicket=1           ; Enable fake ticket generation
ExtraProtection=0         ; Additional DRM bypass hooks
PhotonIntegration=0       ; Photon multiplayer support
ForceProxy=0              ; Force proxy mode behavior
DisableLLHooks=0          ; Disable low-level hooks
DisableGPAHook=0          ; Disable GetProcAddress hook

[GameOverrides]
DisableOverlay=0          ; Disable overlay for this game
DisableNetworking=0       ; Disable all networking
ForceOffline=0            ; Force offline mode
DisableLobby=0            ; Disable lobby system
UseOldP2P=0               ; Force old P2P instead of GNS
DisableRichPresence=0     ; Don't forward Rich Presence
CustomBuildId=0           ; Override build ID

[DLC]
123456=DLC Name One       ; AppID=Name pairs
789012=DLC Name Two

[Interfaces]
; Override interface versions if needed

[Hashes]
; File hash overrides
```

### steam_appid.txt

Must contain `480` (Spacewar). Created automatically by the patcher.

### Environment Variables

Set by the emulator on init:
- `SteamAppId=480`
- `SteamGameId=480`
- `SteamOverlayGameId=480`
- `SteamAppId_original={RealAppId}` (for internal use)

---

## Achievement Popup System

When a game calls `SetAchievement()`, the emulator shows a visual notification:

- **Gold "Achievement Unlocked!" title** with the achievement name
- **Topmost semi-transparent popup** (alpha=220) in the top-left corner
- **4-second display** with smooth fade-out animation
- Uses **Segoe UI** font, dark background (30,30,30) for consistency
- Runs on a **background thread** so it never blocks the game
- Also plays **MessageBeep** (system asterisk sound)
- Achievement is forwarded to valve DLL if connected (for real Steam tracking)

## sdkencryptedappticket.dll

Some games use `SteamEncryptedAppTicket_BDecryptTicket()` to verify tickets server-side. We provide a companion DLL that handles this:

### Exported Functions

| Function | Behavior |
|----------|----------|
| `BDecryptTicket` | Pass-through (our tickets aren't actually encrypted) |
| `BIsTicketForApp` | Always returns true |
| `GetTicketIssueTime` | Returns current timestamp |
| `GetTicketSteamID` | Reads SteamID from ticket offset 8 |
| `GetTicketAppID` | Reads AppID from ticket offset 4 |
| `BUserOwnsAppInTicket` | Always returns true |
| `BUserIsVacBanned` | Always returns false (not banned) |
| `GetUserVariableData` | Returns NULL (no extra data) |

### Building

```bash
python build_custom_emu.py --arch x64 --encrypted-ticket
```

Output: `build/x64/sdkencryptedappticket64.dll` (~134KB)

## Voice Chat System

The emulator tracks voice recording state properly:

- `StartVoiceRecording()` / `StopVoiceRecording()` — Toggle `g_voice_recording` flag
- `GetAvailableVoice()` — Returns `k_EVoiceResultNoData` (1) when recording, `k_EVoiceResultNotRecording` (5) when not
- `GetVoice()` — Same pattern, returns 0 bytes written
- `DecompressVoice()` — Returns `k_EVoiceResultNoData`
- `GetVoiceOptimalSampleRate()` — Returns 48000 Hz

## ISteamNetworkingMessages

Full valve DLL forwarding for the newer messaging API (v002). All 6 functions forward to Steam's real implementation when available:

- `SendMessageToUser` → Valve vtable[0]
- `ReceiveMessagesOnChannel` → Valve vtable[1]
- `AcceptSessionWithUser` → Valve vtable[2]
- `CloseSessionWithUser` → Valve vtable[3]
- `CloseChannelWithUser` → Valve vtable[4]
- `GetSessionConnectionInfo` → Valve vtable[5]

Falls back to stub returns when valve DLL is unavailable.

## Error Handling

The emulator detects whether Steam is running before initialization:

1. **Mutex check** — Opens `SteamClientMutex` to detect Steam process
2. **Window check** — Looks for `vguiPopupWindow` class (Steam's window)
3. **Graceful fallback** — If Steam isn't running, logs a warning and continues in offline mode
4. **SEH protection** — All IPC phases use `__try/__except` to catch crashes
5. **Valve DLL fallback** — If valve backup DLL loading fails, runs in standalone emulator mode

## DLC Auto-Detection

If no `[DLC]` section exists in `OnlineFix.ini`, the emulator scans Steam's depot info:

1. Reads Steam install path from registry (`HKLM\SOFTWARE\WOW6432Node\Valve\Steam`)
2. Opens `appmanifest_{appid}.acf` from the steamapps folder
3. Parses the `InstalledDepots` section for depot IDs
4. Filters out the base app depot (appid and appid+1)
5. Remaining depots are registered as DLC entries
6. If no DLC detected, `BIsDlcInstalled()` returns true for all AppIDs

## Per-Game Configuration

The `[GameOverrides]` section in `OnlineFix.ini` allows per-game tweaks:

```ini
[GameOverrides]
DisableOverlay=0       ; Disable overlay injection
DisableNetworking=0    ; Disable all networking
ForceOffline=0         ; Force offline mode
DisableLobby=0         ; Disable lobby system
UseOldP2P=0            ; Use old ISteamNetworking instead of GNS
DisableRichPresence=0  ; Disable rich presence
CustomBuildId=0        ; Override build ID
```

---

## Building

### Requirements

- **Python 3.10+** — Build script
- **Visual Studio 2025** (or any MSVC with vcvarsall.bat)
- **Windows SDK** — For Windows headers

### Build Commands

```bash
# Build 64-bit DLL
python build_custom_emu.py --arch x64

# Build 32-bit DLL
python build_custom_emu.py --arch x86

# Build with debug logging enabled
python build_custom_emu.py --arch x64 --debug

# Build everything (both architectures + encrypted ticket DLLs)
python build_custom_emu.py --all

# Build with sdkencryptedappticket.dll
python build_custom_emu.py --arch x64 --encrypted-ticket

# Generate Steam manifest
python build_custom_emu.py --manifest 548430 "Deep Rock Galactic" Deep_Rock_Galactic
```

### Output

- `build/custom_emu_build/steam_api64.dll` — 64-bit emulator (~282KB)
- `build/custom_emu_build/steam_api.dll` — 32-bit emulator (~259KB)
- `build/x64/sdkencryptedappticket64.dll` — Encrypted ticket DLL (~134KB)
- `build/custom_emu_build/steam_api64.c` — Generated C source (~483KB)
- `build/custom_emu_build/steam_api64.def` — Export definitions

### How the Build Works

1. `build_custom_emu.py` generates a single C file with all emulator code
2. The C file contains:
   - All interface implementations (vtable functions)
   - Valve DLL bridge loading
   - Auth ticket generation
   - Callback system
   - 1149 smart stub exports (auto-generated)
3. MSVC compiles it into a single DLL with 1337 exports
4. No external dependencies beyond Windows SDK

---

## Deployment

### Per-Game Deployment

1. Copy `steam_api64.dll` (our emulator) to the game's DLL directory
2. Rename the original `steam_api64.dll` to `steam_api64_valve.dll`
3. Create `OnlineFix.ini` with the game's RealAppId
4. Create `steam_appid.txt` containing `480`
5. Launch the game — it loads our emulator instead of Valve's

### File Locations by Engine

| Engine | DLL Location |
|--------|-------------|
| Unity (64-bit) | `GameName_Data/Plugins/x86_64/` |
| Unity (32-bit) | `GameName_Data/Plugins/` or root |
| Unreal Engine | `Engine/Binaries/ThirdParty/Steamworks/SteamvNNN/Win64/` |
| Source Engine | `bin/win64/` |
| Godot | Root directory |
| Custom/Native | Root directory |

---

## Game Compatibility

### Confirmed Working (Custom Emu Mode)

| Game | Overlay | Spacewar | Online | Notes |
|------|---------|----------|--------|-------|
| Golf With Your Friends | Yes | Yes | Yes | Full multiplayer |
| Cuphead | Yes | Yes | Co-op | 2P co-op works |
| Lethal Company | Yes | Yes | Yes | Host + join |
| Stardew Valley | Yes | Yes | Co-op | Multiplayer farm |
| Bread & Fred | Yes | Yes | Co-op | 2P co-op |
| Stick Fight | Yes | Yes | Yes | Online battles |
| Dome Keeper | Yes | Yes | Yes | Co-op works |
| Deep Rock Galactic | Yes | Yes | Partial | Needs tutorial first |
| Satisfactory | Yes | Yes | Partial | Needs Steamworks |
| Core Keeper | Yes | Yes | — | Loads fine |
| PlateUp! | Yes | Yes | — | GUI issues |
| Defilade | Yes | — | Yes | Can host matches |
| MoonSweepers | Yes | — | Partial | Username shows "Player" |
| The Forest | Yes | Yes | Partial | Can't host public |
| Factorio | — | — | — | ManualDispatch |

### Known Issues

| Game | Issue | Status |
|------|-------|--------|
| Risk of Rain 2 | "Failed to start Steamworks" | Investigating |
| Valheim | Backend login fails | Needs PlayFab bypass |
| Gamble With Friends | Stuck on loading | Investigating |
| REPO | Uses Steam license | Needs different approach |

---

## Comparison with OnlineFix

### What We Do Similarly

- Same `OnlineFix.ini` config format
- Same Spacewar (480) trick for overlay
- Same DLL replacement approach
- Same `steam_appid.txt` mechanism
- Same auth ticket interception patterns

### What We Do Differently

| Feature | OnlineFix | Our Emulator |
|---------|-----------|-------------|
| Source | Closed source | Open source (Python generator) |
| DLL generation | Pre-compiled | Generated from Python script |
| Customization | Per-game binaries | Single configurable DLL |
| Valve DLL bridge | Custom IPC | Direct DLL forwarding |
| Auth tickets | Proprietary format | Standard 224/280-byte format |
| Workshop | Not supported | Local folders + Steam manifest |
| Interface count | Unknown | 22 interfaces, 1337 exports |
| 32-bit support | Yes | Yes (with thiscall fixes) |
| Leaderboards | Unknown | Local + valve forwarding |
| Rich Presence | Unknown | Forwarded to valve DLL |

### What OnlineFix Has That We Don't (Yet)

1. **Per-game fixes** — OnlineFix ships custom patches per game
2. **Relay server** — Their own relay infrastructure
3. **EAC/EOS bypass** — Anti-cheat circumvention
4. **PlayFab integration** — Custom PlayFab auth bypass
5. **Photon integration** — Photon multiplayer bypass
6. **sdkencryptedappticket.dll** — Separate encrypted ticket DLL

---

## Troubleshooting

### Game crashes on launch
- Check if the game needs 32-bit or 64-bit DLL
- Verify `steam_api64_valve.dll` exists (renamed original)
- Check `OnlineFix.ini` has correct RealAppId
- Enable debug logging: set `Debug=1` in OnlineFix.ini

### Overlay doesn't show
- Ensure Steam is running and logged in
- Check `steam_appid.txt` contains `480`
- Verify `SteamAppId=480` in environment (check debug log)
- Some games need to be focused/fullscreen

### Username shows "Player"
- Valve DLL bridge may not have loaded
- Check debug log for "valve persona" line
- Ensure `steam_api64_valve.dll` is a valid Valve DLL

### "Failed to start Steamworks"
- Game may check for specific Steam API version
- Try adding interface version overrides in OnlineFix.ini [Interfaces]

### No multiplayer / Can't invite
- Verify overlay shows "Spacewar" (not the game name)
- Check lobby forwarding is working (debug log shows CreateLobby calls)
- Some games need specific Steam Networking features

### Workshop items not found
- Create `emu_workshop/{RealAppId}/` folder in game directory
- Each mod goes in a numbered subfolder (e.g., `emu_workshop/431240/12345/`)
- Or use `--manifest` to enable real Steam Workshop downloads

---

## Development

### Adding a New Interface

1. Add the interface singleton: `static IFace g_new_interface;`
2. Create the vtable: `static void* g_new_vtable[N];`
3. Implement vtable functions
4. Wire up vtable in init: `g_new_interface.vtable = g_new_vtable;`
5. Add to interface lookup: `if (stristr(ver, "SteamNewInterface")) return &g_new_interface;`
6. Add accessor export: `__declspec(dllexport) void* SteamNewInterface() { return &g_new_interface; }`

### Adding Valve DLL Forwarding

1. Define function pointer type: `typedef RetType (*pfn_t)(Args...);`
2. Add global pointer: `static pfn_t g_valve_FuncName = NULL;`
3. Load in `valve_dll_init()`: `g_valve_FuncName = GetProcAddress(g_valve_dll, "SteamAPI_...");`
4. Call from your interface function: `if (g_valve_FuncName) return g_valve_FuncName(args);`

### x86 Thiscall Considerations

On 32-bit Windows, vtable functions use `__fastcall` with `self` in ECX and `edx` ignored. When calling valve DLL vtable functions from our code:

```c
// x64: just call normally
result = ((pfn_t)vt[0])(iface, arg1, arg2);

// x86: pass NULL as edx (second fastcall register)
result = ((pfn_t)vt[0])(iface, NULL, arg1, arg2);
```

The build script handles this with: `{"" if is_x64 else "NULL, "}`
