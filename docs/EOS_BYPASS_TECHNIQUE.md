# EOS SDK Proxy Bypass Technique

## Overview

The EOS (Epic Online Services) proxy replaces the game's `EOSSDK-Win64-Shipping.dll` with a
lightweight proxy (253KB) that forwards most calls to the original SDK while intercepting
authentication and anti-cheat functions. The original SDK is renamed to `_o.dll` and loaded
at runtime behind the proxy.

## Architecture

```
Game → EOSSDK-Win64-Shipping.dll (OUR PROXY, 253KB)
         ├── Forwards 685+ exports via ASM jmp trampolines → EOSSDK-Win64-Shipping_o.dll (REAL SDK, 18-19MB)
         ├── Intercepts: EOS_Platform_Create, EOS_Connect_Login, EOS_Connect_CreateDeviceId
         ├── Intercepts: EOS_Auth_Login (redirects to DeviceId flow)
         └── Stubs: All EOS_AntiCheatClient_* functions → return EOS_Success
```

## How It Works

### 1. DLL Loading

On load, the proxy:
1. Reads `[EOSAuthWrapper] DeviceIdAuth=1` from `OnlineFix.ini`
2. Locates the original SDK (`EOSSDK-Win64-Shipping_o.dll`) in its own directory
3. Loads it with `LoadLibraryA` and resolves all exported function pointers
4. The 685+ non-intercepted exports use x64 ASM jmp trampolines (`jmp qword ptr [rip+offset]`)
   that redirect to the real SDK with zero overhead

### 2. Platform Creation

`EOS_Platform_Create` is intercepted to:
- Call the real SDK's `EOS_Platform_Create` with the game's original options
- Store the returned platform handle for use in DeviceId login flow
- Log the interception for diagnostics

### 3. DeviceId Authentication Flow

When `DeviceIdAuth=1`, the proxy intercepts `EOS_Connect_Login` and replaces the game's
Steam-ticket-based login with a DeviceId login:

```
Step 1: EOS_Connect_CreateDeviceId
  → Creates a device-local credential on the EOS backend
  → "DuplicateNotAllowed" = already created, OK to continue
  → "DeviceId created" = first time, success

Step 2: EOS_Connect_Login with Type=11 (DEVICEID_ACCESS_TOKEN)
  → Logs in using the DeviceId credential
  → Returns a real ProductUserId

Step 3: If login returns "continuance token" (new user):
  → EOS_Connect_CreateUser to register
  → Then re-login

Step 4: Callback to game
  → Game's original login callback is called with:
    - ResultCode = EOS_Success (0)
    - LocalUserId = real ProductUserId from DeviceId login
  → Game proceeds as if Steam auth succeeded
```

### 4. Anti-Cheat Stubbing

All `EOS_AntiCheatClient_*` functions are stubbed to return `EOS_Success` (0):

| Function | Behavior |
|----------|----------|
| `GetAntiCheatClientInterface` | Returns a fake non-NULL handle |
| `GetAntiCheatServerInterface` | Returns a fake non-NULL handle |
| `BeginSession` | Returns EOS_Success, logs call |
| `EndSession` | Returns EOS_Success |
| `PollStatus` | Returns EOS_Success, sets violation count to 0 |
| `AddExternalIntegrityCatalog` | Returns EOS_Success |
| `AddNotify*` | Returns a fake notification ID |
| `RemoveNotify*` | No-op |
| `ProtectMessage` / `UnprotectMessage` | Returns EOS_Success |
| `ReceiveMessageFrom*` | Returns EOS_Success |
| `RegisterPeer` | Returns EOS_Success |
| `GetModuleBuildId` | Returns NULL |
| `GetProtectMessageOutputLength` | Returns 0 |

This prevents the game from detecting that EAC (Easy Anti-Cheat) is not running.

## Configuration

In `OnlineFix.ini`:

```ini
[EOSAuthWrapper]
DeviceIdAuth=1
```

When `DeviceIdAuth=0` or absent, the proxy still loads the real SDK and stubs anti-cheat,
but does not intercept the login flow — the game's original authentication is used.

## Deployment

1. Locate the game's `EOSSDK-Win64-Shipping.dll` (typically 18-19MB)
2. Rename to `EOSSDK-Win64-Shipping_o.dll` (backup)
3. Copy proxy `EOSSDK-Win64-Shipping.dll` (253KB) in its place
4. Ensure `OnlineFix.ini` is in the game exe's working directory
5. Optionally run: `python build_eos_proxy.py --game-dir <path> --deploy`

## Log Output

The proxy writes `eos_proxy.log` in the game's working directory:

```
EOS Proxy loaded, DeviceIdAuth=1
Loaded original EOS (own dir): ...\EOSSDK-Win64-Shipping_o.dll
Resolved 685 forwarded exports
EOS_Platform_Create intercepted
Real EOS platform: 0000023919007B50
EOS_Platform_GetAntiCheatClientInterface -> fake handle
EOS_Connect_Login intercepted (DeviceIdAuth=1)
Creating DeviceId...
DeviceId created (result=0)
DeviceId login SUCCESS, ProductUserId=...
```

## Compatibility

| Game | EOS SDK Size | Exports | Anti-Cheat | DeviceId Login | Status |
|------|-------------|---------|------------|----------------|--------|
| Bodycam | 19.3MB | 685 | Yes (EAC) | Intercepted | Running |
| Rust | 19.5MB | 685+ | Yes (EAC) | Not yet called | Running |

## Combined with Other Bypasses

For EAC-protected games, the full bypass stack is:

1. **EAC Launcher Bypass** (`build_eac_bypass.py`): Replaces EAC launcher exe with a stub
   that directly launches the game exe
2. **EOS SDK Proxy** (`build_eos_proxy.py`): Stubs anti-cheat, provides DeviceId auth
3. **OnlineFix Steam Hooks** (`build_onlinefix.py`): Hooks Steam API for Spacewar multiplayer

All three are needed for games like Bodycam and Rust that use EAC + EOS + Steam.
