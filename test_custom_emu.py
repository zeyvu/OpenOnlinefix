"""
test_custom_emu.py - Deploy and test the custom emulator on all working games.
Backs up original DLLs, deploys emulator, launches game briefly, checks emu.log.
"""
import os, sys, shutil, subprocess, time, glob

EMU_DLL = os.path.join(os.path.dirname(__file__), "build", "custom_emu_build", "steam_api64.dll")

# Game definitions: (name, steam_api64_dir, real_appid, exe_path_relative_to_game_root, game_root)
GAMES = [
    # MP confirmed (4)
    ("Lethal Company", r"C:\Games\lethalcompany\steamapps\steamapps\common\Lethal_Company\Lethal Company_Data\Plugins\x86_64",
     1966720, "Lethal Company.exe", r"C:\Games\lethalcompany\steamapps\steamapps\common\Lethal_Company"),
    ("Stardew Valley", r"C:\Games\stardewvalley\steamapps\common\Stardew_Valley",
     413150, "Stardew Valley.exe", r"C:\Games\stardewvalley\steamapps\common\Stardew_Valley"),
    ("Gamble With Friends", r"C:\Games\gamblewithyourfriends\steamapps\common\Gamble_With_Your_Friends\Gamble With Your Friends_Data\Plugins\x86_64",
     2793440, "Gamble With Your Friends.exe", r"C:\Games\gamblewithyourfriends\steamapps\common\Gamble_With_Your_Friends"),
    ("Necesse", r"C:\Games\necesse\steamapps\common\Necesse",
     1169040, "Necesse.exe", r"C:\Games\necesse\steamapps\common\Necesse"),
    # Lobby works (19)
    ("Teardown", r"C:\Games\teardown\steamapps\common\Teardown",
     1167630, "teardown.exe", r"C:\Games\teardown\steamapps\common\Teardown"),
    ("The Forest", r"C:\Games\theforest\steamapps\common\The_Forest",
     242760, "TheForest.exe", r"C:\Games\theforest\steamapps\common\The_Forest"),
    ("Valheim", r"C:\Games\valheim\steamapps\common\Valheim\valheim_Data\Plugins\x86_64",
     892970, "valheim.exe", r"C:\Games\valheim\steamapps\common\Valheim"),
    ("REPO", r"C:\Games\repo\steamapps\common\REPO\REPO_Data\Plugins\x86_64",
     3241660, "REPO.exe", r"C:\Games\repo\steamapps\common\REPO"),
    ("Project Zomboid", r"C:\Games\projectzomboid\steamapps\common\Project_Zomboid",
     108600, "ProjectZomboid64.exe", r"C:\Games\projectzomboid\steamapps\common\Project_Zomboid"),
    ("Stick Fight", r"C:\Games\stickfight\steamapps\common\Stick_Fight_The_Game\StickFight_Data\Plugins",
     674940, "StickFight.exe", r"C:\Games\stickfight\steamapps\common\Stick_Fight_The_Game"),
    ("Cuphead", r"C:\Games\cuphead\steamapps\common\Cuphead",
     268910, "Cuphead.exe", r"C:\Games\cuphead\steamapps\common\Cuphead"),
    ("Moon Sweepers", r"C:\Games\moonsweepers\steamapps\common\Moon_Sweepers\MoonSweepers_Data\Plugins\x86_64",
     5335510, "MoonSweepers.exe", r"C:\Games\moonsweepers\steamapps\common\Moon_Sweepers"),
    ("Core Keeper", r"C:\Games\corekeeper\steamapps\common\Core_Keeper\CoreKeeper_Data\Plugins\x86_64",
     1621690, "CoreKeeper.exe", r"C:\Games\corekeeper\steamapps\common\Core_Keeper"),
    ("Dome Keeper", r"C:\Games\domekeeper\steamapps\common\Dome_Keeper",
     1637320, "Dome Keeper.exe", r"C:\Games\domekeeper\steamapps\common\Dome_Keeper"),
    ("PlateUp", r"C:\Games\plateup\steamapps\common\PlateUp\PlateUp\PlateUp_Data\Plugins\x86_64",
     1599600, "PlateUp.exe", r"C:\Games\plateup\steamapps\common\PlateUp\PlateUp"),
    ("Ravenswatch", r"C:\Games\ravenswatch\steamapps\common\Ravenswatch",
     2071280, "Ravenswatch.exe", r"C:\Games\ravenswatch\steamapps\common\Ravenswatch"),
    ("Risk of Rain 2", r"C:\Games\riskofrain2\steamapps\common\Risk_of_Rain_2",
     632360, "Risk of Rain 2.exe", r"C:\Games\riskofrain2\steamapps\common\Risk_of_Rain_2"),
    ("Satisfactory", r"C:\Games\satisfactory\steamapps\common\Satisfactory\Engine\Binaries\ThirdParty\Steamworks\Steamv157\Win64",
     526870, "FactoryGame.exe", r"C:\Games\satisfactory\steamapps\common\Satisfactory"),
    ("Defilade", r"C:\Games\defilade\steamapps\common\Defilade",
     5246700, "Defilade.exe", r"C:\Games\defilade\steamapps\common\Defilade"),
    ("Deep Rock Galactic", r"C:\Games\deeprockgalactic\steamapps\common\Deep_Rock_Galactic\Engine\Binaries\ThirdParty\Steamworks\Steamv151\Win64",
     548430, "FSD.exe", r"C:\Games\deeprockgalactic\steamapps\common\Deep_Rock_Galactic"),
    ("Bodycam", r"C:\Games\bodycam\steamapps\common\Bodycam\Bodycam\Plugins\SteamCorePro\Source\ThirdParty\SteamLibrary\redistributable_bin\win64",
     2406770, "Bodycam.exe", r"C:\Games\bodycam\steamapps\common\Bodycam"),
]


def deploy(game_name, dll_dir, real_appid):
    """Deploy emulator DLL + INI to a game directory."""
    dll_path = os.path.join(dll_dir, "steam_api64.dll")
    backup_path = os.path.join(dll_dir, "steam_api64_valve.dll")
    ini_path = os.path.join(dll_dir, "OnlineFix.ini")
    log_path = os.path.join(dll_dir, "emu.log")

    # Backup original if not already backed up
    if os.path.exists(dll_path) and not os.path.exists(backup_path):
        file_size = os.path.getsize(dll_path)
        emu_size = os.path.getsize(EMU_DLL)
        if file_size != emu_size:
            shutil.copy2(dll_path, backup_path)
            print(f"  Backed up original ({file_size} bytes)")

    # Deploy emulator
    shutil.copy2(EMU_DLL, dll_path)

    # Write INI (ASCII, no BOM)
    with open(ini_path, "w", encoding="ascii") as f:
        f.write(f"[Main]\nRealAppId={real_appid}\nFakeAppId=480\nLanguage=english\n\n[Misc]\nDebug=1\n")

    # Clear old log
    if os.path.exists(log_path):
        os.remove(log_path)

    return log_path


def restore(dll_dir):
    """Restore original DLL."""
    dll_path = os.path.join(dll_dir, "steam_api64.dll")
    backup_path = os.path.join(dll_dir, "steam_api64_valve.dll")
    ini_path = os.path.join(dll_dir, "OnlineFix.ini")

    if os.path.exists(backup_path):
        shutil.copy2(backup_path, dll_path)
        os.remove(backup_path)
    if os.path.exists(ini_path):
        os.remove(ini_path)


def test_game(game_name, dll_dir, real_appid, exe_name, game_root, timeout=15):
    """Deploy, launch, wait, check log, restore."""
    print(f"\n{'='*60}")
    print(f"Testing: {game_name} (AppID {real_appid})")
    print(f"  DLL dir: {dll_dir}")

    if not os.path.exists(dll_dir):
        print(f"  SKIP: directory not found")
        return "SKIP"

    # Deploy
    log_path = deploy(game_name, dll_dir, real_appid)

    # Find exe
    exe_path = os.path.join(game_root, exe_name)
    if not os.path.exists(exe_path):
        # Try to find it
        exes = glob.glob(os.path.join(game_root, "**", exe_name), recursive=True)
        if exes:
            exe_path = exes[0]
        else:
            print(f"  SKIP: exe not found: {exe_name}")
            restore(dll_dir)
            return "SKIP"

    # Launch
    print(f"  Launching: {exe_path}")
    try:
        proc = subprocess.Popen([exe_path], cwd=game_root,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"  ERROR: {e}")
        restore(dll_dir)
        return "ERROR"

    # Wait
    time.sleep(timeout)

    # Check if still running
    running = proc.poll() is None
    print(f"  Process alive: {running}")

    # Kill
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except:
        try:
            proc.kill()
        except:
            pass

    # Also kill by name
    os.system(f'taskkill /F /IM "{exe_name}" >nul 2>&1')
    time.sleep(2)

    # Read log
    result = "UNKNOWN"
    if os.path.exists(log_path):
        with open(log_path, "r", errors="replace") as f:
            log = f.read()
        lines = log.strip().split("\n")
        print(f"  Log lines: {len(lines)}")

        has_init = "Init()" in log or "InitSafe()" in log or "SteamAPI_Init" in log
        has_ipc = "Steam IPC connected" in log
        has_shutdown = "Shutdown" in log
        has_error = "ERROR" in log.upper() and "LogError" not in log

        if has_init and running:
            result = "OK"
        elif has_init and has_shutdown and not running:
            result = "EXITS"
        elif has_init and not running:
            result = "CRASH"
        elif not has_init:
            result = "NO_INIT"

        # Print key log lines
        for line in lines[:5]:
            print(f"    {line}")
        if len(lines) > 5:
            print(f"    ... ({len(lines)-5} more lines)")
            for line in lines[-3:]:
                print(f"    {line}")
    else:
        print(f"  No emu.log created")
        if running:
            result = "OK_NOLOG"
        else:
            result = "CRASH_NOLOG"

    print(f"  Result: {result}")

    # Restore original
    restore(dll_dir)

    return result


def main():
    if not os.path.exists(EMU_DLL):
        print(f"ERROR: Emulator DLL not found: {EMU_DLL}")
        sys.exit(1)

    print(f"Custom Emulator DLL: {EMU_DLL} ({os.path.getsize(EMU_DLL)} bytes)")
    print(f"Testing {len(GAMES)} games...\n")

    if len(sys.argv) > 1:
        # Test specific game by name
        target = " ".join(sys.argv[1:]).lower()
        games = [(n, d, a, e, r) for n, d, a, e, r in GAMES if target in n.lower()]
        if not games:
            print(f"No game matching '{target}'")
            sys.exit(1)
    else:
        games = GAMES

    results = {}
    for name, dll_dir, appid, exe, root in games:
        results[name] = test_game(name, dll_dir, appid, exe, root)

    # Summary
    print(f"\n{'='*60}")
    print("SUMMARY")
    print(f"{'='*60}")
    for status in ["OK", "OK_NOLOG", "EXITS", "CRASH", "NO_INIT", "CRASH_NOLOG", "ERROR", "SKIP", "UNKNOWN"]:
        games_with_status = [n for n, s in results.items() if s == status]
        if games_with_status:
            print(f"\n{status} ({len(games_with_status)}):")
            for g in games_with_status:
                print(f"  - {g}")


if __name__ == "__main__":
    main()
