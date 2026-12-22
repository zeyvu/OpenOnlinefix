# Third-Party Authentication Patterns

Comprehensive guide to all third-party authentication systems encountered in games
tested with OpenOnlineFix, their failure modes with Goldberg Steam Emulator, and
bypass strategies.

## 1. Photon PUN Steam Auth

**Games:** R.E.P.O, Content Warning, Phasmophobia (also uses Unity Cloud)

**How it works:**
1. Game calls `PhotonNetwork.ConnectUsingSettings()`
2. Photon SDK reads `AuthValues.AuthType` — set to `CustomAuthenticationType.Steam` (2)
3. SDK calls `SteamUser.GetAuthSessionTicket()` → Goldberg returns a fake ticket
4. Ticket is sent to Photon Cloud servers for validation
5. Photon servers forward ticket to Valve's auth API → **rejected**
6. Game receives `OnCustomAuthenticationFailed` callback

**Error:** `CustomAuthenticationFailed: Authentication ticket is invalid`

**Bypass approach:** Hook `AuthValues.set_AuthType` via Mono API to force value 0 (None).
This tells Photon to skip Steam ticket validation entirely. Requires None/Anonymous
auth to be enabled on the Photon dashboard (server-side).

**Tool:** `build_photon_auth_bypass.py` → `PhotonAuthBypass.dll`

**Status:** Skeleton built, needs testing. Only works for Unity Mono games.

---

## 2. Unity Cloud Authentication

**Games:** Phasmophobia

**How it works:**
1. Game calls `UnityServices.InitializeAsync()`
2. Unity Auth SDK requests a Steam auth ticket
3. SDK sends HTTPS POST to `player-auth.services.api.unity.com/v1/authentication/external-token/steam`
4. Unity servers validate ticket with Valve → **rejected**
5. Game gets auth failure, multiplayer blocked

**Error:** `PERMISSION_DENIED` or `INVALID_PARAMETERS` in Unity logs

**Bypass approach:** winhttp.dll proxy that intercepts HTTPS requests to
`*.services.api.unity.com` and returns fake successful auth responses with
a generated player ID and JWT token.

**Tool:** `build_unity_auth_proxy.py` → `winhttp.dll`

**Status:** Proxy loads and hooks 7 WinHTTP functions. Test on Phasmophobia showed
proxy loading successfully but no auth requests intercepted in 12s window (game
exits before reaching auth phase). UnityPlayer.dll confirmed to import WINHTTP.dll.

---

## 3. PlayFab Authentication

**Games:** Core Keeper, Raft, Valheim

**How it works:**
1. Game calls `PlayFabClientAPI.LoginWithSteam()`
2. PlayFab SDK gets Steam auth ticket via `SteamUser.GetAuthSessionTicket()`
3. Ticket sent to PlayFab servers (`playfabapi.com`)
4. PlayFab validates with Valve → **rejected** (Spacewar AppID 480 not registered)
5. Game gets login failure

**Error:** `PlayFab: InvalidSteamTicket` or `SteamNotEnabledForTitle`

**Bypass approach:** Two options:
- **Managed DLL patch:** Replace `LoginWithSteam` with `LoginWithCustomID` using a
  device-specific ID. Built as `build_playfab_proxy.py`.
- **Native hook:** Intercept the HTTPS request to PlayFab and return fake auth response.

**Tool:** `build_playfab_proxy.py` → `Custom.dll` (managed C#)

**Status:** Managed bypass built. Auth rejection confirmed on Spacewar tickets.
Core Keeper hooks work (31 hooks), but PlayFab multiplayer untested.

---

## 4. EOS (Epic Online Services) Authentication

**Games:** Bodycam, Bread & Fred, Ravenswatch, RV There Yet

**How it works:**
1. Game calls `EOS_Platform_Create()` with product credentials
2. Game calls `EOS_Auth_Login()` or `EOS_Connect_Login()` with Steam credentials
3. EOS SDK validates Steam ticket with Valve → **rejected with Goldberg**
4. Alternative: `EOS_Connect_Login()` with `DeviceId` type → **works without Steam**

**Error:** `EOS_Auth_Login: InvalidCredentials` or `EOS_Connect_Login: InvalidToken`

**Bypass approach:** EOS SDK proxy DLL that intercepts auth functions:
- `EOS_Auth_Login` → returns success immediately with fake Epic account handle
- `EOS_Connect_Login` → returns success with fake product user handle
- `EOS_AntiCheatClient_*` → all return success (stub out EAC)
- Controlled by `[EOSAuthWrapper] DeviceIdAuth=1` in OnlineFix.ini

**Tool:** `build_eos_proxy.py` → `EOSSDK-Win64-Shipping.dll` (725 exports)

**Status:** Proxy built and tested. 725 exports forwarded via ASM trampolines.
Bodycam: EOS proxy loads but EAC blocks further. Ravenswatch: EOS proxy works
with Goldberg auto-detected. RV There Yet: 32 hooks + EOS proxy.

---

## 5. EAC (Easy Anti-Cheat)

**Games:** Bodycam

**How it works:**
1. Game launcher starts `EasyAntiCheat_EOS.exe` service
2. EAC validates game files integrity
3. EAC checks for running debuggers, injected DLLs, modified memory
4. If EAC detects our DLL hooks → **blocks game launch**

**Bypass approach:**
- Launcher bypass: replace launcher with direct game exe launch
- Stub `EOS_AntiCheatClient_*` functions to return success
- Reference OnlineFix uses custom `.ofme` packer (encrypted launcher)

**Tool:** `build_eos_proxy.py` stubs all AntiCheatClient functions

**Status:** Partial. EOS proxy stubs anti-cheat functions, but EAC service
itself still blocks. Full bypass would need EAC service interception.

---

## 6. Facepunch.Steamworks (Direct Steam P2P)

**Games:** Lethal Company, Core Keeper

**How it works:**
1. Game uses `Steamworks.SteamClient.Init()` to initialize
2. Direct P2P via `SteamNetworking` or `SteamNetworkingSockets`
3. No server-side ticket validation — just Steam peer-to-peer
4. Goldberg provides fake SteamID and handles P2P relay

**Why it works:** Facepunch.Steamworks talks directly to the Steam API.
Our Goldberg auto-detection skips flat API hooks (which would conflict with
Goldberg's own hooks) and only installs callback hooks. The game uses
Goldberg's networking implementation directly.

**Status:** Works. No bypass needed beyond Goldberg auto-detection.
Lethal Company: 6 callback hooks, game runs. Core Keeper: 6 callback hooks.

---

## 7. GDK / Xbox Live

**Games:** PEAK

**How it works:**
1. Game uses Xbox Game Development Kit (GDK) instead of Steam API
2. Auth via `XStoreGetUserPurchaseIdAsync` or similar Xbox Live API
3. Uses `ProductId` (GUID) instead of Steam AppID
4. Requires Windows Developer Mode and AppX package registration

**Why it's different:** Completely separate from Steam. No `steam_api64.dll`,
no Steamworks, no AppID. Uses `xsapi.dll` (Xbox Services API) with
XVD (Xbox Virtual Disk) exports.

**Tool:** `build_gdk_proxy.py` → `xsapi.dll` (47 exports)

**Status:** Skeleton proxy built. PEAK incompatible — would need full
GDK auth bypass with product registration and Developer Mode.

---

## Summary Table

| Auth System | Games | Server Validates? | Bypass Built? | Status |
|-------------|-------|-------------------|---------------|--------|
| Photon Steam Auth | R.E.P.O, Content Warning | Yes (Photon Cloud) | Yes (Mono hook) | Skeleton |
| Unity Cloud Auth | Phasmophobia | Yes (Unity servers) | Yes (winhttp proxy) | Skeleton |
| PlayFab Auth | Core Keeper, Raft, Valheim | Yes (PlayFab servers) | Yes (managed DLL) | Built |
| EOS Auth | Bodycam, Bread & Fred, etc. | Yes (EOS servers) | Yes (SDK proxy) | Working |
| EAC | Bodycam | Local + server | Partial (stubs) | Partial |
| Facepunch | Lethal Company, Core Keeper | No | Not needed | Works |
| GDK / Xbox Live | PEAK | Yes (Xbox Live) | Yes (xsapi proxy) | Skeleton |

## Key Insight

Games with **server-side auth validation** (Photon, Unity Cloud, PlayFab, EOS) are
the hardest to bypass because the server contacts Valve/Epic to verify our fake tickets.
Our options are:
1. **Skip auth entirely** — force anonymous/None auth type (works if server allows it)
2. **Fake the response** — intercept HTTPS and return fake success (winhttp proxy)
3. **Use device auth** — use DeviceId/CustomID login instead of Steam ticket (EOS, PlayFab)

Games with **no server validation** (Facepunch P2P, direct Steamworks) work
out of the box with Goldberg.
