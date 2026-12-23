# Worker Task R34 — Fix Stick Fight crash on fresh install (hook mode trampoline bugs)

## DO NOT MODIFY: gui.py
## CRITICAL RULE: DO NOT RE-PATCH WORKING GAMES
Only work on Stick Fight at `C:\Games\stickfight\`.

## Problem
New OnlineFix64.dll build crashes Stick Fight on fresh Steam install. The legacy build (250,368B) WORKS. Three related bugs in `install_short_hook` trampoline system.

## Test Game
- **Path**: `C:\Games\stickfight\steamapps\common\Stick_Fight_The_Game\`
- **EXE**: `StickFight.exe` (Unity 5.6.7f1, x64)
- **INI**: `OnlineFix.ini` — RealAppId=674940, FakeAppId=480, ForceProxy=0 (DO NOT add BOM)
- **Working legacy**: `D:\ooo\decompiled\python_reconstruction\build\OnlineFix64_legacy_hookmode.dll` (250,368B) — DO NOT overwrite
- **Build script**: `D:\ooo\decompiled\python_reconstruction\build_onlinefix.py`

## How to test
```powershell
cd D:\ooo\decompiled\python_reconstruction
python build_onlinefix.py
Copy-Item build\OnlineFix64.dll "C:\Games\stickfight\steamapps\common\Stick_Fight_The_Game\OnlineFix64.dll" -Force
Start-Process "C:\Games\stickfight\steamapps\common\Stick_Fight_The_Game\StickFight.exe" -WorkingDirectory "C:\Games\stickfight\steamapps\common\Stick_Fight_The_Game"
```
Wait 60+ seconds. Check `onlinefix.log` and any `2026-*\error.log` crash reports in the game folder.

## User cannot send images — read crash logs yourself
The user cannot send screenshots. You must autonomously:
1. Build, deploy, launch
2. Wait 60 seconds
3. Check if process is still running: `Get-Process StickFight -ErrorAction SilentlyContinue`
4. Read `onlinefix.log` for hook info
5. Read any new `error.log` crash reports
6. Fix and repeat

## THREE BUGS (all in `build_onlinefix.py`)

### Bug 1: Unhook-call-rehook zeroes trampolines — PARTIALLY FIXED
When `try_hook_any` falls back to `install_short_hook`, `g_runcb_func` = trampoline (VirtualAlloc'd), NOT the original steam_api target. But hooked functions do:
```c
pmem(g_runcb_func, g_runcb_orig, HOOK_SIZE);  // g_runcb_orig is ALL ZEROS (never set for short_hook)
((fn_t)g_runcb_func)();                        // calling zeroed trampoline → CRASH
ihook(g_runcb_func, hooked_RunCallbacks, ...); // re-hooks the trampoline (wrong!)
```

**Already applied**: `_is_tramp()` helper checks if func is outside steam_api range → skips unhook/rehook for trampolines. Applied to 6 hooked_* functions + reapply_hook_if_removed.

### Bug 2: `fn_size_ok` wrongly rejects 32-byte functions — PARTIALLY FIXED
RunCallbacks is 32 bytes (CC at byte 32) but `fn_size_ok` found a 0xC3 byte inside a CMP instruction displacement, thinking it was a function boundary at byte ~10. Result: 10 < 14 → "too small" → forces install_short_hook.

**Already applied**: Simplified fn_size_ok to `fn_actual_size(fn, 128) >= need`. BUT RunCallbacks STILL shows "short-jmp trampoline" in logs! Investigate why. The key diagnostic:

```
# MUST see this after fix:
Hooked RunCallbacks              ← NO "(short-jmp trampoline)" suffix
Hook mode: N hooked (1 via short-jmp)  ← ONLY RegisterCallResult (E9 thunk) should be short-jmp

# BAD — means fn_size_ok still broken:
Hooked RunCallbacks (short-jmp trampoline)
```

### Bug 3: install_short_hook doesn't respect instruction boundaries — NOT FIXED
`install_short_hook` copies exactly 14 bytes to the trampoline without checking if byte 14 is an instruction boundary. If it splits a multi-byte instruction, the CPU decodes mangled bytes → runs into zeroed memory.

Also doesn't fix up RIP-relative instructions other than E9/FF25. Instructions like `CMP [RIP+disp32]` become wrong when moved to trampoline at a different address.

## ROOT CAUSE
The legacy build works because its `fn_size_ok` correctly allows ihook (14-byte inline) for RunCallbacks and similar functions. ihook writes directly at the target — no trampoline, no instruction boundary issue, unhook-call-rehook works correctly.

## FIX STRATEGY

**Primary goal**: Make ALL normal functions (non-thunks, >= 14 bytes before first CC) use ihook. Only E9/FF25/EB JMP thunks should use install_short_hook.

Steps:
1. Verify `fn_size_ok` returns 1 for RunCallbacks (target bytes: `48 83 EC 28 32 C9 83...`, CC at byte 32)
2. If fn_actual_size doesn't work (CC byte inside instruction before byte 14), add better logic
3. Build and check log — RunCallbacks MUST show without "(short-jmp trampoline)"
4. Test game runs 60+ seconds without crash
5. Verify shift+tab overlay works

**If fn_size_ok fix alone doesn't work** (some function still needs install_short_hook and crashes):
- Add an x86-64 instruction length decoder to install_short_hook
- Or: for the specific case where copy=14 splits an instruction, round UP to the next instruction boundary
- Minimum: scan copied bytes for common RIP-relative patterns (mod=00, rm=101 in ModR/M byte → RIP-relative) and reject/fixup

## What's already in the code (DO NOT REVERT)
1. `_is_tramp()` helper + range checks in hooked_* functions and reapply_hook_if_removed
2. `g_steam_api_base` / `g_steam_api_size` globals set in hook_steam_api
3. `volatile int` instead of `__declspec(thread)` in LoadLibrary hooks (TLS crash fix)
4. All flat API inline hooks REMOVED (ICF fix) — vtable patching handles everything
5. Simplified `fn_size_ok` using fn_actual_size

## IMPORTANT
- Write INI files WITHOUT BOM: `[System.IO.File]::WriteAllText($path, $content, [System.Text.UTF8Encoding]::new($false))`
- Never overwrite `OnlineFix64_legacy_hookmode.dll`
- If totally stuck, compare the generated `build\onlinefix64.c` with the legacy build to find what changed in fn_size_ok / try_hook_any
- Test ONLY on `C:\Games\stickfight\` — do not touch other games

## Done When
- Stick Fight launches and runs 60+ seconds without crash
- `onlinefix.log` shows RunCallbacks using 14-byte inline (not short-jmp)
- Shift+Tab Steam overlay works
- Game menus are navigable
