# Round 16 — Worker Task

## Task 1: Analyze Reference Patches for DelayFakeAppId
- Check how reference OnlineFix handles AppID faking for games that crash with Spacewar (480)
- Run `strings` on these reference DLLs and grep for delay/appid/fake/switch:
  - `other-ofme-games/defilade/OnlineFix64.dll`
  - `other-ofme-games/heartsofiron4/OnlineFix64.dll`
  - `other-ofme-games/stardewvalley/OnlineFix64.dll`
  - `other-ofme-games/valheim/OnlineFix64.dll`
- Check if any reference OnlineFix.ini files use `DelayFakeAppId > 0`
- Document how reference OnlineFix handles delayed AppID switching

## Task 2: Build dinput8.dll Proxy
- Create `build_dinput8_proxy.py` similar to `build_winmm_proxy.py` but for dinput8.dll
- Get exports from `C:\Windows\SysWOW64\dinput8.dll` (x86) and `C:\Windows\System32\dinput8.dll` (x64)
- Forward all exports to real dinput8.dll (renamed `dinput8_o.dll`)
- DllMain: set SteamAppId, read dlllist.txt, load DLLs (same as winmm proxy)
- Support both x86 and x64 via `--x86` flag
- Test compile both architectures

## Task 3: Analyze version.dll as Universal Proxy
- version.dll is loaded by almost every Windows program (~17 exports)
- Get exports from `C:\Windows\System32\version.dll` and `SysWOW64\version.dll`
- Check which problem games import version.dll: Castle Crashers, Noita, Human Fall Flat, Barotrauma
- If most import it, create `build_version_proxy.py`

## Task 4: Update GUI Auto-Detection
- In `gui.py`, update `detect_injection_method()` to handle games that don't import winmm.dll
- Check PE imports for winmm.dll first, then dinput8.dll, then version.dll
- Set proxy DLL name based on what the game imports
- DO NOT change overall GUI structure or add new buttons

## Task 5: Document Findings
- Create `docs/PROXY_SELECTION.md` with proxy DLL selection guide
- Include DelayFakeAppId findings from Task 1

## Results Summary

All 5 tasks complete.

### Task 1: DelayFakeAppId Analysis — DONE
- Reference OnlineFix DLLs are packed (.ofme sections, rsize=0) — cannot extract strings
- Reference INI files have NO DelayFakeAppId setting — it's our invention
- Our deployed games use 4 patterns: =0 (disabled), =1 (boolean delay), =1500 (ms delay), =602960 (AppID)
- 9 games use DelayFakeAppId>0: Bread&Fred, Core Keeper, Gamble, Lethal Company, PEAK, REPO, The Forest, Valheim, Barotrauma

### Task 2: dinput8.dll Proxy — DONE
- Created build_dinput8_proxy.py (6 exports, same loader architecture as winmm proxy)
- Built: dinput8_x64.dll (158,720 bytes), dinput8_x86.dll (131,584 bytes)
- Castle Crashers confirmed: imports dinput8.dll (not winmm) — this proxy covers it

### Task 3: version.dll Universal Proxy — DONE
- Created build_version_proxy.py (17 exports)
- Built: version_x64.dll (153,600 bytes), version_x86.dll (128,512 bytes)
- Import scan: most game EXEs don't directly import any proxy candidate; UnityPlayer.dll imports both winmm and version
- Castle Crashers → dinput8, Noita → winmm, all Unity games → winmm (via UnityPlayer.dll)

### Task 4: GUI Auto-Detection — DONE
- Added `imports_dinput8` and `proxy_dll` fields to detect_injection_method()
- Detection priority: winmm → dinput8 → version → winmm (default)
- Updated injection label and patch plan to show detected proxy name
- No structural GUI changes per instructions

### Task 5: Documentation — DONE
- Created docs/PROXY_SELECTION.md with proxy selection guide, DelayFakeAppId patterns, per-game table

### Build Artifacts
- dinput8_x64.dll: 158,720 bytes
- dinput8_x86.dll: 131,584 bytes
- version_x64.dll: 153,600 bytes
- version_x86.dll: 128,512 bytes
