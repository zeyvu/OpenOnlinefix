# Task: Game Engine Detection & Auto-Configuration

## Overview
Different game engines need different proxy settings to work correctly. Currently users must manually figure out the right config. The builder should auto-detect the game engine from its files and apply optimal settings automatically.

## Project Context
- Repo: `D:\ooo\decompiled\python_reconstruction`
- Builder: `build_custom_emu.py` generates C + ASM, compiles with MSVC
- Config: `OnlineFix.ini` placed alongside game exe
- GUI: `gui.py` has auto-patch flow in `_auto_patch_universal_thread()`

## Task 1: Engine Detection Function

Add a function `detect_game_engine(game_dir)` to `build_custom_emu.py` (or a new `engine_detect.py` module that the builder imports) that inspects files in the game directory and returns the engine type. Detection rules:

```python
def detect_game_engine(game_dir: str) -> dict:
    """
    Returns: {
        "engine": "unity" | "unreal4" | "unreal5" | "godot" | "source" | "gamemaker" | "custom",
        "arch": "x64" | "x86",
        "steamapi_path": "relative/path/to/steam_api64.dll",
        "needs_stubdrm": bool,
        "recommended_config": {
            "DisableManualDispatch": 0 or 1,
            "WorkshopSupport": 0 or 1,
            "EmulateTicket": 0 or 1,
        },
        "notes": "any warnings"
    }
```

### Detection signatures

**Unity** — has `UnityPlayer.dll` or `GameAssembly.dll` or `*_Data/Managed/Assembly-CSharp.dll`:
- steam_api64.dll usually in root or `Plugins/x86_64/`
- DisableManualDispatch=0 (Unity uses normal callbacks)
- WorkshopSupport depends on game, default 0
- Unity IL2CPP (has `GameAssembly.dll`) vs Mono (has `*_Data/Managed/`)

**Unreal Engine 4/5** — has `Engine/Binaries/Win64/` or `*-Shipping.exe` or `UE4-*` files:
- steam_api64.dll usually in `Engine/Binaries/ThirdParty/Steamworks/` or root `Binaries/Win64/`
- DisableManualDispatch=0
- Some UE games need EmulateTicket=1

**Godot** — has `*.pck` files and small exe:
- steam_api64.dll in root
- DisableManualDispatch=0

**Source Engine** — has `bin/` with `engine.dll`, `tier0.dll`, `vstdlib.dll`:
- steam_api.dll (x86!) in root or `bin/`
- These are almost always x86
- DisableManualDispatch=0

**GameMaker** — has `data.win` or `game.unx`:
- steam_api64.dll in root
- These often need specific handling

**Custom/Unknown** — search for steam_api*.dll recursively:
- Try common patterns, return what's found

### StubDRM detection
Check if the main exe has the SteamStub DRM signature. Quick heuristic: if exe has `.bind` section or starts with `MZP` and has an unusually large PE header, it likely has SteamStub. Set `needs_stubdrm=True`.

```python
def check_stubdrm(exe_path: str) -> bool:
    with open(exe_path, 'rb') as f:
        data = f.read(4096)
        # Check for .bind section name in PE headers
        if b'.bind' in data:
            return True
        # Check for SteamStub signature patterns
        if b'SteamStub' in data:
            return True
    return False
```

## Task 2: Config Profiles Database

Create a `profiles.json` file with known game-specific configurations:

```json
{
    "profiles": {
        "427520": {
            "name": "Factorio",
            "engine": "custom",
            "DisableManualDispatch": 0,
            "WorkshopSupport": 0,
            "EmulateTicket": 0,
            "notes": "Uses own mod portal, not Steam Workshop"
        },
        "1167630": {
            "name": "Teardown",
            "engine": "custom",
            "needs_stubdrm": true,
            "DisableManualDispatch": 0,
            "WorkshopSupport": 1,
            "EmulateTicket": 0,
            "notes": "Has SteamStub DRM, needs unpacked exe"
        },
        "105600": {
            "name": "Terraria",
            "engine": "custom",
            "DisableManualDispatch": 1,
            "WorkshopSupport": 1,
            "EmulateTicket": 0,
            "notes": "Uses GNS_Wrapper, may hang with DLL replacement. Hook mode recommended."
        },
        "322330": {
            "name": "Don't Starve Together",
            "engine": "custom",
            "DisableManualDispatch": 0,
            "WorkshopSupport": 1,
            "EmulateTicket": 0
        },
        "394360": {
            "name": "Hearts of Iron IV",
            "engine": "custom",
            "DisableManualDispatch": 0,
            "WorkshopSupport": 1,
            "EmulateTicket": 0,
            "notes": "Paradox launcher, heavy workshop usage"
        }
    }
}
```

Add more entries for common games. The builder should load this JSON and use it when `RealAppId` is known.

## Task 3: Integrate into Builder

In `build_custom_emu.py`, add a `--game-dir` flag that:
1. Calls `detect_game_engine(game_dir)` 
2. Checks `profiles.json` for the AppID if known
3. Merges detected config with profile overrides
4. Outputs the recommended `OnlineFix.ini` alongside the DLL

This way `gui.py`'s auto-patch can call:
```
python build_custom_emu.py --arch x64 --game-dir "C:\Games\teardown\steamapps\common\Teardown"
```
And get the DLL + correct config automatically.

## Task 4: Integrate into GUI

In `gui.py`, update `_auto_patch_universal_thread()` to:
1. Run engine detection before patching
2. Auto-fill the config fields (DisableManualDispatch, WorkshopSupport, etc.)
3. Show a log message like "Detected Unity engine, applying recommended settings"
4. Warn if StubDRM is detected: "WARNING: Game has SteamStub DRM, may need unpacked exe"

## Done Looks Like
1. `detect_game_engine()` function works and identifies Unity/UE/Godot/Source/GameMaker
2. `check_stubdrm()` detects SteamStub DRM
3. `profiles.json` has entries for 10+ common games
4. Builder accepts `--game-dir` and outputs correct config
5. GUI auto-patch uses engine detection
6. All committed and pushed to GitHub
