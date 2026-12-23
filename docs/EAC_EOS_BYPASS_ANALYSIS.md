# EAC + EOS Bypass Analysis — Bodycam (OnlineFix)

**Date**: 2026-12-23  
**Game**: Bodycam (AppID 2406770, internal codename "Boston")  
**Engine**: Unreal Engine 5 (Win64-Shipping)  
**Anti-cheat**: EasyAntiCheat (EAC) via EOS  
**Backend**: Epic Online Services (EOS)  

---

## How Real OnlineFix Bypasses EAC + EOS

OnlineFix uses a **three-part bypass** for EAC+EOS games:

### Part 1: EAC Bypass — Launcher Replacement

**Normal game launch flow:**
```
Steam → Bodycam.exe (3.8MB original launcher)
         → EasyAntiCheat_EOS_Setup.exe (initializes EAC)
            → Bodycam/Binaries/Win64/Bodycam-Win64-Shipping.exe (real game, 173MB)
```

**OnlineFix flow:**
```
Steam → Bodycam.exe (328KB stub launcher)
         → CreateProcessW("Bodycam\Binaries\Win64\Bodycam-Win64-Shipping.exe")
            (EAC is never started — game runs unprotected)
```

**What OnlineFix does:**
1. Renames original `Bodycam.exe` → `Bodycam.of` (3.8MB backup)
2. Drops a **328KB x86 stub** as `Bodycam.exe`
3. Stub reads `launch_data.of` for the real game exe path
4. Stub calls `CreateProcessW` to start the game DIRECTLY
5. EAC is completely skipped — it was embedded in the original launcher

**The stub only imports:**
- `KERNEL32.dll`: `CreateProcessW`, `GetModuleFileNameW`
- `USER32.dll`: `MessageBoxW` (for error dialogs)

**Hardcoded fallback path in stub:** `Boston\Binaries\Win64\Boston-Win64-Shipping.exe -enablevr`

### Part 2: EOS SDK Replacement — Full Proxy DLL

**What OnlineFix does:**
1. Renames original `EOSSDK-Win64-Shipping.dll` → `EOSSDK-Win64-Shipping.of` (18.5MB backup)
2. Also copies backup as `EOSSDK-Win64-Shipping_o.dll` (18.5MB)
3. Drops a **247KB proxy DLL** as `EOSSDK-Win64-Shipping.dll`

**How the proxy works:**
1. On load, reads `OnlineFix.ini` → `[EOSAuthWrapper]` section → `DeviceIdAuth=1`
2. Loads the REAL EOS SDK from `EOSSDK-Win64-Shipping_o.dll` (18.5MB backup)
3. Resolves **651 forwarded exports** from the real SDK
4. Intercepts these critical functions:
   - `EOS_Platform_Create` → intercepts to get the real platform handle
   - `EOS_Platform_GetAntiCheatClientInterface` → returns **fake handle** (not real EAC)
   - `EOS_Platform_GetAntiCheatServerInterface` → returns **fake handle**
   - `EOS_Auth_Login` → intercepts (DeviceIdAuth mode)
   - `EOS_Connect_Login` → intercepts (DeviceIdAuth mode)
   - `EOS_AntiCheatClient_BeginSession` → returns **success** (no-op)
   - `EOS_AntiCheatClient_AddExternalIntegrityCatalog` → returns **success** (no-op)
5. All other 1342 exports are **forwarded to the real SDK**

**Key insight:** The EOS proxy doesn't emulate EOS — it **wraps the real SDK** and only
intercepts the anti-cheat and authentication functions. All other EOS features (lobbies,
P2P, matchmaking, presence) work through the real EOS SDK.

### Part 3: Steam Integration — Standard OnlineFix Hook

**Files in game root:**
- `winmm.dll` (175KB) — proxy DLL loaded by game's winmm import
- `OnlineFix64.dll` (253KB) — Steam API hooking DLL (THIS IS OUR DLL)
- `OnlineFix.ini` — Configuration
- `dlllist.txt` — Contains "OnlineFix64.dll"
- `steam_appid.txt` — Contains "480" (Spacewar)

**OnlineFix.ini config:**
```ini
[Main]
RealAppId=2406770
FakeAppId=480

[Interfaces]
Apps=1, User=1, Utils=1, Storage=1
UserStats=1, Friends=1, UGC=1, Inventory=1, AppTicket=1

[EOSAuthWrapper]
DeviceIdAuth=1
```

---

## Anti-Cheat Bypass Techniques

### EAC Bypass: Launcher Replacement
- **Method**: Replace the game launcher with a stub that starts the game directly
- **Why it works**: EAC is initialized by the launcher, not the game exe
- **Limitation**: Only works for games where EAC is launcher-based (most UE games)
- **Detection risk**: EAC cannot detect anything because it never runs

### EOS Anti-Cheat Stub
- **Method**: Proxy EOSSDK DLL intercepts anti-cheat interface calls
- **`GetAntiCheatClientInterface`**: Returns a fake handle instead of null
- **`BeginSession`**: Returns `EOS_Success` immediately (no integrity check)
- **`AddExternalIntegrityCatalog`**: Returns success (no catalog loaded)
- **Why it works**: Game code checks for non-null handle and success return codes
- **The game never knows EAC isn't running** — it gets success for every call

### EOS Authentication: DeviceIdAuth
- **Method**: Instead of real EOS account login, uses DeviceId authentication
- **`EOS_Auth_Login`**: Intercepted, creates a local device ID
- **`EOS_Connect_Login`**: Intercepted, connects with device credentials
- **Why it works**: EOS supports DeviceId as a legitimate auth method for development
- **Result**: Player gets a unique EOS ProductUserId without needing an Epic account

---

## Implementation Plan for Our Patch

### What we need to build:

1. **EAC Launcher Stub Generator** (new)
   - Scan for `EasyAntiCheat` folder → indicates EAC game
   - Find the real game exe (usually in `Binaries/Win64/*-Win64-Shipping.exe`)
   - Generate a simple x86 stub that calls `CreateProcessW`
   - Backup original launcher as `.of`

2. **EOS SDK Proxy Generator** (new)
   - Scan for `EOSSDK-Win64-Shipping.dll` in game folders
   - Build a proxy DLL that:
     - Loads the real SDK from `_o.dll` backup
     - Forwards all 651+ exports
     - Intercepts anti-cheat interfaces (fake handles)
     - Intercepts auth (DeviceIdAuth)
   - Backup original SDK

3. **GUI Integration**
   - Detect EAC games (presence of `EasyAntiCheat` folder)
   - Detect EOS games (presence of `EOSSDK-Win64-Shipping.dll`)
   - Auto-configure `[EOSAuthWrapper]` section in OnlineFix.ini
   - Show EAC/EOS status in detection panel

### Complexity estimate:
- EAC stub: **Easy** — just a CreateProcessW launcher (~100 lines C)
- EOS proxy: **Hard** — needs 1342 export forwarding + interception
  - Option A: Build from scratch with export forwarding table
  - Option B: Modify Nemirtingas's EOS emulator (eos_dll project)
  - Option C: Use the existing OnlineFix EOSSDK proxy as reference

---

## Files Analyzed

| File | Size | Purpose |
|------|------|---------|
| `Bodycam.exe` (replacement) | 328KB | EAC bypass launcher stub |
| `Bodycam.of` (original) | 3.8MB | Original launcher (backed up) |
| `EOSSDK-Win64-Shipping.dll` (replacement) | 247KB | EOS proxy with anti-cheat stub |
| `EOSSDK-Win64-Shipping_o.dll` (backup) | 18.5MB | Real EOS SDK (loaded by proxy) |
| `winmm.dll` | 175KB | DLL proxy for Steam hook loading |
| `OnlineFix64.dll` | 253KB | Steam API hooks (our DLL) |

## Our Implementation: Real DeviceId Login

The initial approach faked the EOS login entirely (fake handles, success callbacks).
This broke all subsequent SDK calls (lobbies, sessions) because the real SDK backend
didn't have a valid session.

**Fixed approach** (build_eos_proxy.py v2):
1. `EOS_Platform_Create` → forwarded to real SDK, get real platform handle
2. `EOS_Connect_Login` intercepted → when DeviceIdAuth=1:
   - Calls real `EOS_Connect_CreateDeviceId` (persistent device identity)
   - Polls `EOS_Platform_Tick` until callback fires
   - Calls real `EOS_Connect_Login` with `EOS_ECT_DEVICEID_ACCESS_TOKEN` credentials
   - Handles `CreateUser` flow for first-time devices
   - Returns REAL ProductUserId to game
3. All forwarded functions now work because the SDK has a valid session
4. Anti-cheat stubs (fake handles + success) remain unchanged

**Key EOS credential types:**
- `EOS_ECT_STEAM_SESSION_TICKET = 2` — game's default, requires valid Steam ticket
- `EOS_ECT_DEVICEID_ACCESS_TOKEN = 11` — our bypass, no Steam ticket needed

## EOS Proxy Log Output (from eos_proxy.log)
```
EOS Proxy loaded, DeviceIdAuth=1
Loaded original EOS (own dir): ...\EOSSDK-Win64-Shipping_o.dll
Resolved 685 forwarded exports
EOS_Platform_Create intercepted
Real EOS platform: 000001F300567B50
EOS_Platform_GetAntiCheatClientInterface -> fake handle
Creating DeviceId...
DeviceId created (result=0)
Logging in with DeviceId credentials via real SDK...
DeviceId Connect login result=0, user=<real_id>
DeviceId login SUCCESS, ProductUserId=<real_id>
```
