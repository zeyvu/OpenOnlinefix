# Worker Task R30 — Full EAC+EOS+Steam patch on Bodycam and Rust

## DO NOT MODIFY: gui.py, README.md

## Context
We have ALL three bypass components ready:
1. EAC launcher bypass (build_eac_bypass.py) — replaces launcher with stub
2. EOS SDK proxy (build_eos_proxy.py) — stubs anti-cheat, forwards real SDK
3. OnlineFix DLLs (build_onlinefix.py) — Steam API hooks for Spacewar

Both Bodycam and Rust have EAC + EOS + Steam. Deploy all three.

## Step 0: Pull latest

```
cd D:\ooo\decompiled\python_reconstruction
git pull origin main
```

## Step 1: Build ALL DLLs

```
python build_onlinefix.py
python build_onlinefix.py --x86
python build_eos_proxy.py
```

This gives you:
- build/OnlineFix64.dll (x64 Steam hook)
- build/OnlineFix.dll (x86 Steam hook)
- build/winmm_x64.dll and build/winmm_x86.dll
- build/EOSSDK-Win64-Shipping.dll (245KB EOS proxy)

## Step 2: Deploy EAC bypass on Bodycam

Bodycam already has our old patch AND the real OnlineFix's EAC bypass. Check current state:

```
Game dir: C:\Games\bodycam\steamapps\common\Bodycam
```

1. Check if Bodycam.exe is already a stub (small, <500KB = already bypassed)
2. Check if Bodycam.of exists (original launcher backup)
3. If NOT already bypassed, run:
   ```
   python build_eac_bypass.py --game-dir "C:\Games\bodycam\steamapps\common\Bodycam"
   ```
4. Verify launch_data.of contains: `Bodycam\Binaries\Win64\Bodycam-Win64-Shipping.exe`
5. Update OnlineFix.ini:
   ```ini
   [Main]
   RealAppId=2406770
   FakeAppId=480
   
   [Interfaces]
   Apps=1
   User=1
   Utils=1
   Storage=1
   UserStats=1
   Friends=1
   
   [EOSAuthWrapper]
   DeviceIdAuth=1
   ```
6. Copy fresh OnlineFix64.dll to both:
   - `C:\Games\bodycam\steamapps\common\Bodycam\` (root, for winmm proxy)
   - `C:\Games\bodycam\steamapps\common\Bodycam\Bodycam\Binaries\Win64\` (game exe dir)
7. Deploy EOS proxy:
   - The real EOSSDK is at: `Engine\Binaries\Win64\EOSSDK-Win64-Shipping.dll` (18.5MB)
   - If `EOSSDK-Win64-Shipping_o.dll` already exists (backup), skip backup
   - Otherwise: copy original to `EOSSDK-Win64-Shipping_o.dll`
   - Copy `build/EOSSDK-Win64-Shipping.dll` (245KB proxy) over the original
   - OR run: `python build_eos_proxy.py --game-dir "C:\Games\bodycam\steamapps\common\Bodycam" --deploy`
8. Ensure dlllist.txt contains `OnlineFix64.dll`
9. Ensure steam_appid.txt contains `480`
10. Launch Bodycam.exe — check if game starts without EAC error
11. Check onlinefix.log AND eos_proxy.log for detection results
12. eos_proxy.log should show: "EOS Proxy loaded", "Resolved forwarded exports",
    "EOS_Platform_Create intercepted", "GetAntiCheatClientInterface -> fake handle"

## Step 3: Deploy EAC bypass + Steam hook on Rust

```
Game dir: C:\Games\rust\steamapps\common\Rust
```

Rust structure:
- Rust.exe (3.8MB) = EAC launcher → needs replacement
- RustClient.exe (600KB) = real game (Unity IL2CPP)
- RustClient_Data/Plugins/x86_64/steam_api64.dll = 312KB REAL VALVE
- RustClient_Data/Plugins/x86_64/EOSSDK-Win64-Shipping.dll = 18.6MB real EOS
- Rust.exe imports winmm.dll → hook mode works

### Deploy steps:

1. Run EAC bypass:
   ```
   python build_eac_bypass.py --game-dir "C:\Games\rust\steamapps\common\Rust"
   ```
   This will:
   - Backup Rust.exe → Rust.of (3.8MB)
   - Write launch_data.of with "RustClient.exe"
   - Build and deploy 112KB stub as Rust.exe

2. Deploy Steam hook in game ROOT (where Rust.exe is):
   - Copy build/winmm_x64.dll → `winmm.dll` (but check: Rust.exe is now our x86 stub!)
   
   **IMPORTANT**: The winmm.dll proxy needs to be loaded by the REAL game exe.
   Since RustClient.exe imports from UnityPlayer.dll (not winmm), we need to put
   the hook where it can be found. Check RustClient.exe imports for a suitable proxy DLL.
   
   Alternative: put winmm.dll in the game root since Rust.exe (our stub) will start
   RustClient.exe from the same directory, and Windows DLL search order will find it.

3. Copy OnlineFix64.dll to game root
4. Create dlllist.txt with `OnlineFix64.dll`
5. Create steam_appid.txt with `480`
6. Deploy EOS proxy:
   - Real EOSSDK at: `RustClient_Data\Plugins\x86_64\EOSSDK-Win64-Shipping.dll` (18.6MB)
   - Copy original to `EOSSDK-Win64-Shipping_o.dll` (backup)
   - Copy `build/EOSSDK-Win64-Shipping.dll` (245KB proxy) over original
   - OR run: `python build_eos_proxy.py --game-dir "C:\Games\rust\steamapps\common\Rust" --deploy`

7. Create OnlineFix.ini in game root:
   ```ini
   [Main]
   RealAppId=252490
   FakeAppId=480
   
   [Interfaces]
   Apps=1
   User=1
   Utils=1
   Storage=1
   UserStats=1
   Friends=1
   UGC=1
   
   [EOSAuthWrapper]
   DeviceIdAuth=1
   ```

8. Launch Rust.exe (our stub)
9. Check if RustClient.exe starts
10. Check onlinefix.log — should show REAL VALVE detection, hook mode
11. Check eos_proxy.log — should show EOS proxy loaded, anti-cheat stubbed
12. Check if game reaches main menu (even if it can't connect to servers — that's ok)

## Expected results:
- Bodycam: Should launch with EAC bypassed AND EOS anti-cheat stubbed
- Rust: Should launch via our stub, EOS anti-cheat stubbed, may not connect to servers
- Both: Check eos_proxy.log for "fake handle" and "success" on anti-cheat calls

## For each game, report:
- Did the EAC bypass work? (game exe started without EAC error)
- What does onlinefix.log show? (REAL VALVE? hook count?)
- Did the game reach main menu?
- Any error messages?

## Output
Write results to `docs/R30_RESULTS.md`
Commit with prefix "R30:"

## Rules
- Do NOT modify gui.py, README.md, build_eac_bypass.py, build_onlinefix.py
- These are coordinator-owned files
