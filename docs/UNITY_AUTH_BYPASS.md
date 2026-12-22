# Unity Cloud Authentication Bypass

## Problem

Games using Unity Authentication Service (e.g., Phasmophobia) validate Steam tickets
server-side through Unity's backend. When using Goldberg Steam Emulator, the generated
tickets are rejected because Unity's servers validate them against Valve's authentication
servers.

Flow:
1. Game calls `UnityServices.InitializeAsync()`
2. Unity SDK calls Steam for an auth ticket (`GetAuthSessionTicket`)
3. Goldberg generates a fake ticket (valid format, but not signed by Valve)
4. Unity SDK sends ticket to `player-auth.services.api.unity.com`
5. Unity server validates ticket with Valve → **rejected**
6. Game gets auth failure, cannot connect to multiplayer

## Approach: WinHTTP Proxy

Intercept HTTPS requests to Unity auth endpoints and return fake successful responses.

### Target Endpoints

- `POST https://player-auth.services.api.unity.com/v1/authentication/external-token/steam`
  - Request: `{ "externalToken": "<steam_ticket_hex>" }`
  - Response: `{ "idToken": "<jwt>", "userId": "<guid>", "sessionToken": "<token>" }`

- `GET https://player-auth.services.api.unity.com/v1/users/me`
  - Response: `{ "id": "<guid>", "disabled": false, ... }`

### Implementation

Create a `winhttp.dll` proxy that:
1. Loads the real `winhttp.dll` from System32
2. Forwards all 66 WinHTTP exports via ASM trampolines
3. Intercepts `WinHttpSendRequest` / `WinHttpReceiveResponse`
4. When the URL matches `*.services.api.unity.com`:
   - Skips the actual HTTPS request
   - Returns a crafted JSON response with:
     - A generated player ID (consistent per machine)
     - A fake JWT token
     - Success status codes
5. All other requests pass through to real WinHTTP

### Fake JWT Structure

```
Header: {"alg":"HS256","typ":"JWT"}
Payload: {
  "sub": "<generated-guid>",
  "aud": "unity",
  "exp": <now + 86400>,
  "iat": <now>,
  "unity.user_id": "<generated-guid>"
}
Signature: <HMAC with arbitrary key - server won't validate>
```

### Alternative: Anonymous Auth

Some Unity games support anonymous authentication as a fallback:
- Set `UnityServices.ExternalIds` to empty
- Force `AuthenticationService.Instance.SignInAnonymouslyAsync()`
- This generates a device-bound player ID without Steam validation
- Requires patching Unity managed DLLs (IL2CPP makes this harder)

## Architecture

```
Game.exe
  └─ loads winhttp.dll (our proxy, placed in game directory)
       ├─ forwards 66 WinHTTP functions to C:\Windows\System32\winhttp.dll
       ├─ intercepts auth requests to unity.com
       └─ returns fake successful auth responses
```

## Games Affected

| Game | Engine | Auth Flow | Status |
|------|--------|-----------|--------|
| Phasmophobia | Unity IL2CPP | Steam → Unity Cloud | Hooks work, auth blocked |

## Limitations

- Server-side session validation may still fail even with fake tokens
- Some games verify the JWT signature client-side before using it
- Photon/multiplayer may have its own auth layer beyond Unity Auth
- Each game's expected JWT claims may differ

## Test Results (Round 7)

### Phasmophobia — 2026-12-22

1. Built winhttp.dll (157 KB, 92 exports, 7 hooked)
2. Deployed to `C:\Games\phasmophobia\steamapps\common\Phasmophobia\`
3. Launched game for 12 seconds

**Result:**
- `unity_auth_proxy.log`: "Unity Auth Proxy loaded (85 forwarded, 7 hooked)" — proxy loaded successfully
- No Unity auth requests were intercepted during the 12s window
- Game likely exits before reaching HTTPS auth (closes on Unity splash / init failure)
- UnityPlayer.dll confirms WINHTTP.dll import — the proxy approach is correct
- GameAssembly.dll imports WS2_32.dll (for Photon/Vivox, not HTTP auth)

**Next steps:**
- Keep game running longer (>30s) to reach auth phase
- Monitor with `--log` after longer session to see intercepted URLs
- May need to also intercept `WinHttpSetOption` for SSL certificate bypass

## Files

- `build_unity_auth_proxy.py` — Generates winhttp.dll proxy with auth interception
- This document — Architecture and implementation notes
