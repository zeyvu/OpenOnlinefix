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

Write summary to this file when done.
