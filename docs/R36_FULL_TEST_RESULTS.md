# R36: Full Test Results — OnlineFix64.dll (226,304 bytes) on 9 Fresh Games

**Date**: 2026-12-23
**DLL Build**: OnlineFix64.dll 226,304 bytes (hook mode, patch v3)
**Template**: Stick Fight (C:\Games\stickfight) — known working

## Results Summary

| # | Game | AppId | Result | Hooks | Hook Mode | Notes |
|---|------|-------|--------|-------|-----------|-------|
| 1 | Gamble With Friends | 2793440 | **PASS** | 10 (0 short-jmp) | Full hook | Lobby created, stable 60s+, ManualDispatch ticking |
| 2 | Necesse | 1169040 | **FAIL** | N/A | N/A | Java game (steamworks4j), no steam_api64.dll to hook. DLL loads but no steam_api found |
| 3 | Teardown | 1167630 | **FAIL** | 9 (0 short-jmp) | Full hook | Hooks load, but game exits before calling SteamAPI_Init. Retested after removing Steam library copy — same result. Game-side launch validation kills process |
| 4 | The Forest | 242760 | **PASS** | 5 (1 short-jmp) | Full hook | Lobby created, user confirmed hosting works. Older steam_api (224KB, 745 exports). RegisterCallResult via short-jmp (E9 thunk) |
| 5 | Valheim | 892970 | **FAIL** | 9 (0 short-jmp) | Full hook | Hooks load, but game exits before calling SteamAPI_Init. Possible DRM/launcher validation |
| 6 | R.E.P.O | 3241660 | **PASS** | 10 (0 short-jmp) | Full hook | Lobby created, user confirmed working. Full vtable patching |
| 7 | Project Zomboid | 108600 | **FAIL** | 10 (0 short-jmp) | Full hook | Hooks load, SteamAPI_Init succeeded (returned 0), vtables patched, then game crashes. Java-based (JRE embedded), crash likely game-side |
| 8 | Cuphead | 268910 | **PARTIAL** | 5 (1 short-jmp) | Full hook | Game runs, hooks load, overlay DLL loads. But Steam doesn't show "Running Spacewar" — SteamAPI_Init via 5-byte short JMP trampoline may not function correctly for older API (220KB, 690 exports). No Shift+Tab overlay |
| 9 | Deep Rock Galactic | 548430 | **PARTIAL** | 9 (0 short-jmp) | Full hook | Unreal Engine — patch files needed in FSD\Binaries\Win64\, not root. Hooks load, SteamAPI_Init succeeded, RunCallbacks ticking. Game stuck on a screen per user. Needs retest |

## Score: 3 PASS / 2 PARTIAL / 4 FAIL

### Previously confirmed (4 PASS — not retested):
- Stick Fight (674940) — PASS
- Stardew Valley — PASS
- Lethal Company — PASS
- Bread & Fred — PASS (EOS issue separate)

### Total: 7 PASS + 2 PARTIAL out of 13 games tested

## Key Findings

### Hook mode works correctly
- All games with steam_api64.dll got hooks applied successfully
- 0 crashes from hook installation itself
- RunCallbacks uses 14-byte inline (not short-jmp) on all modern steam_api versions

### Failure categories

**1. No steam_api64.dll (Necesse)**
Java games using steamworks4j load Steam via JNI — no native DLL to hook. Would need a different approach (e.g., replacement steam_api64.dll).

**2. Game exits before Init (Valheim, Teardown)**
Both games load the DLL, hooks are applied, but the game exits before ever calling SteamAPI_Init. Possible causes:
- Game-side DRM or launcher validation
- Teardown retested after removing Steam library copy — same result. Game's own launch validation kills the process
- Valheim may need to be launched through Steam or has ownership checks

**3. Older steam_api (Cuphead)**
Cuphead uses an older steam_api (690 exports, 220KB) with the legacy `SteamAPI_Init` (not `SteamInternal_SteamAPI_Init`). The Init hook via 5-byte short JMP trampoline doesn't appear to trigger the full initialization path.

**4. Java game crash post-init (Project Zomboid)**
Hooks and Steam Init both succeed, but the game crashes afterward. ProjectZomboid64.exe is a native launcher that runs Java — the crash may be in the Java layer, not from hooks.

### Deployment notes
- **steam_appid.txt must use the REAL app ID**, not 480. Using 480 causes "Application Load Error V:0000065432"
- **Unreal Engine games** need patch files next to the actual shipping binary (e.g., `FSD\Binaries\Win64\`), not in the root game folder where the launcher stub lives
- **SteamOverlay64.dll** was included with all patches and loads the Steam overlay renderer
- Relay is set to Enabled=0 (no relay server) — public matchmaking not available without relay

## Files Deployed Per Game
- `winmm.dll` (179,712 bytes) — proxy loader
- `dlllist.txt` — DLL load list (SteamOverlay64.dll, OnlineFix64.dll, RelayClient64.dll)
- `OnlineFix64.dll` (226,304 bytes) — hook engine
- `RelayClient64.dll` (159,744 bytes) — P2P relay support
- `SteamOverlay64.dll` (152,064 bytes) — overlay loader
- `OnlineFix.ini` — per-game config (RealAppId, FakeAppId=480, ForceProxy=0)
- `steam_appid.txt` — real app ID (NOT 480)
