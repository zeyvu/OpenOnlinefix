"""
build_emu_mode.py -- Deploy GBE (Goldberg Steam Emulator) mode

Replaces the game's steam_api64.dll with GBE's emulator DLL and generates
the steam_settings/ configuration folder. No real Steam connection needed.
LAN networking for multiplayer via UDP broadcast.

Usage:
    python build_emu_mode.py --config game.ini --deploy
    python build_emu_mode.py --config game.ini --restore
    python build_emu_mode.py --config game.ini --generate-only
"""

import os
import sys
import shutil
import subprocess
import configparser
import struct
from pathlib import Path

# GBE location
GBE_DIR = Path(r"C:\Users\ihansi\Documents\ACCELA-20260417235509-windows-binary\Detanup01-GBE-emu-win-release-2026-09-27")
GBE_DLL = GBE_DIR / "regular" / "x64" / "steam_api64.dll"
GBE_GENERATE_INTERFACES = GBE_DIR / "tools" / "generate_interfaces" / "generate_interfaces_x64.exe"

BUILD_DIR = Path(__file__).parent / "build"


def load_config(ini_path):
    cfg = configparser.ConfigParser()
    cfg.read(str(ini_path), encoding="ascii")
    return {
        "name": cfg.get("Game", "Name", fallback="Game"),
        "game_dir": cfg.get("Game", "GameDir", fallback=""),
        "exe_name": cfg.get("Game", "ExeName", fallback=""),
        "real_appid": cfg.get("Game", "RealAppId", fallback="480"),
        "fake_appid": cfg.get("Game", "FakeAppId", fallback="480"),
        "needs_stubdrm": cfg.getboolean("Game", "NeedsStubDRM", fallback=False),
        "oep_rva": cfg.get("Game", "OEP_RVA", fallback="0x0"),
        "unlock_dlc": cfg.getboolean("Patch", "UnlockAllDLC", fallback=True),
        "persona_name": cfg.get("Emulator", "PersonaName", fallback="Player"),
        "steam_id": cfg.get("Emulator", "SteamID", fallback="76561198000000001"),
        "language": cfg.get("Emulator", "Language", fallback="english"),
        "listen_port": cfg.get("Emulator", "ListenPort", fallback="47584"),
        "custom_broadcasts": cfg.get("Emulator", "CustomBroadcasts", fallback=""),
        "disable_overlay": cfg.getboolean("Emulator", "DisableOverlay", fallback=False),
        "offline_mode": cfg.getboolean("Emulator", "OfflineMode", fallback=False),
        "disable_networking": cfg.getboolean("Emulator", "DisableNetworking", fallback=False),
    }


def find_original_steam_api(game_dir):
    """Find the original steam_api64.dll in the game directory."""
    candidates = [
        Path(game_dir) / "How to Fish_Data" / "Plugins" / "x86_64" / "steam_api64.dll",
        Path(game_dir) / "GameAssembly_Data" / "Plugins" / "x86_64" / "steam_api64.dll",
        Path(game_dir) / "steam_api64.dll",
    ]
    # Also search generically
    for root, dirs, files in os.walk(game_dir):
        for f in files:
            if f.lower() == "steam_api64.dll":
                p = Path(root) / f
                if p not in candidates:
                    candidates.append(p)
    for c in candidates:
        if c.exists():
            return c
    return None


def generate_interfaces(original_dll_path, output_dir):
    """Generate steam_interfaces.txt from the original DLL."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    result = subprocess.run(
        [str(GBE_GENERATE_INTERFACES), str(original_dll_path)],
        capture_output=True, text=True, cwd=str(original_dll_path.parent)
    )

    src = original_dll_path.parent / "steam_interfaces.txt"
    dst = output_dir / "steam_interfaces.txt"
    if src.exists():
        shutil.move(str(src), str(dst))
        print(f"[+] Generated {dst}")
        return True
    else:
        print(f"[-] Failed to generate steam_interfaces.txt")
        print(f"    stdout: {result.stdout}")
        print(f"    stderr: {result.stderr}")
        return False


def create_steam_settings(config, output_dir):
    """Create the steam_settings/ folder with proper configuration."""
    settings_dir = Path(output_dir) / "steam_settings"
    settings_dir.mkdir(parents=True, exist_ok=True)

    # steam_appid.txt
    with open(settings_dir / "steam_appid.txt", "w", encoding="ascii") as f:
        f.write(config["real_appid"])
    print(f"[+] Created steam_appid.txt (AppID: {config['real_appid']})")

    # configs.user.ini
    user_ini = f"""[user::general]
account_name={config['persona_name']}
account_steamid={config['steam_id']}
language={config['language']}
ip_country=US

[user::saves]
local_save_path=./GSE Saves
saves_folder_name=GSE Saves
"""
    with open(settings_dir / "configs.user.ini", "w", encoding="ascii") as f:
        f.write(user_ini)
    print(f"[+] Created configs.user.ini (name: {config['persona_name']})")

    # configs.app.ini
    unlock_all = "1" if config["unlock_dlc"] else "0"
    app_ini = f"""[app::general]
is_beta_branch=0
branch_name=public

[app::dlcs]
unlock_all={unlock_all}
"""
    with open(settings_dir / "configs.app.ini", "w", encoding="ascii") as f:
        f.write(app_ini)
    print(f"[+] Created configs.app.ini (unlock_all_dlc: {unlock_all})")

    # configs.main.ini
    disable_overlay = "1" if config["disable_overlay"] else "0"
    offline = "1" if config["offline_mode"] else "0"
    disable_net = "1" if config["disable_networking"] else "0"
    main_ini = f"""[main::general]
new_app_ticket=1
gc_token=1

[main::connectivity]
disable_networking={disable_net}
offline={offline}

[main::misc]
disable_overlay={disable_overlay}
"""
    with open(settings_dir / "configs.main.ini", "w", encoding="ascii") as f:
        f.write(main_ini)
    print(f"[+] Created configs.main.ini")

    # configs.overlay.ini
    overlay_ini = """[overlay::general]
enable_experimental_overlay=0
"""
    with open(settings_dir / "configs.overlay.ini", "w", encoding="ascii") as f:
        f.write(overlay_ini)
    print(f"[+] Created configs.overlay.ini")

    # custom_broadcasts.txt (for P2P over different subnets)
    if config["custom_broadcasts"]:
        with open(settings_dir / "custom_broadcasts.txt", "w", encoding="ascii") as f:
            for ip in config["custom_broadcasts"].split(","):
                ip = ip.strip()
                if ip:
                    f.write(ip + "\n")
        print(f"[+] Created custom_broadcasts.txt")

    # Move steam_interfaces.txt into steam_settings if it exists in output_dir
    iface_src = Path(output_dir) / "steam_interfaces.txt"
    iface_dst = settings_dir / "steam_interfaces.txt"
    if iface_src.exists() and not iface_dst.exists():
        shutil.move(str(iface_src), str(iface_dst))
        print(f"[+] Moved steam_interfaces.txt into steam_settings/")

    return settings_dir


def deploy_emu_mode(config):
    """Deploy GBE emulator to the game directory."""
    game_dir = Path(config["game_dir"])
    if not game_dir.exists():
        print(f"[-] Game directory not found: {game_dir}")
        return False

    # Find original steam_api64.dll
    original_dll = find_original_steam_api(str(game_dir))
    if original_dll is None:
        print(f"[-] Could not find steam_api64.dll in {game_dir}")
        return False

    dll_dir = original_dll.parent
    print(f"[*] Found steam_api64.dll at: {original_dll}")
    print(f"[*] DLL directory: {dll_dir}")

    # Backup original if not already backed up
    backup = dll_dir / "steam_api64.dll.original"
    if not backup.exists():
        shutil.copy2(str(original_dll), str(backup))
        print(f"[+] Backed up original to {backup.name}")
    else:
        print(f"[*] Backup already exists: {backup.name}")

    # Check if GBE DLL exists
    if not GBE_DLL.exists():
        print(f"[-] GBE DLL not found: {GBE_DLL}")
        return False

    # Generate interfaces from the ORIGINAL DLL (the backup)
    build_ifaces_dir = BUILD_DIR / "emu_staging"
    build_ifaces_dir.mkdir(parents=True, exist_ok=True)

    # Copy original to temp location for interface generation
    temp_orig = build_ifaces_dir / "steam_api64_original.dll"
    shutil.copy2(str(backup), str(temp_orig))
    generate_interfaces(temp_orig, build_ifaces_dir)

    # Create steam_settings
    settings_dir = create_steam_settings(config, str(build_ifaces_dir))

    # Deploy GBE DLL (replace original)
    shutil.copy2(str(GBE_DLL), str(original_dll))
    print(f"[+] Replaced steam_api64.dll with GBE emulator ({GBE_DLL.stat().st_size // 1024}KB)")

    # Deploy steam_settings/ beside the DLL AND beside the EXE
    # GBE searches relative to working directory, which is the game root
    for target_dir in [dll_dir, game_dir]:
        target_settings = target_dir / "steam_settings"
        if target_settings.exists():
            shutil.rmtree(str(target_settings))
        shutil.copytree(str(settings_dir), str(target_settings))
        print(f"[+] Deployed steam_settings/ to {target_dir.name}/")

    # Put steam_appid.txt in game root AND beside DLL
    game_root = game_dir
    for d in [game_root, dll_dir]:
        appid_file = d / "steam_appid.txt"
        with open(appid_file, "w", encoding="ascii") as f:
            f.write(config["real_appid"])
    print(f"[+] Created steam_appid.txt in game root + plugins dir")

    # Remove OnlineFix files if present (no longer needed in emu mode)
    for f in ["OnlineFix64.dll", "OnlineFix.ini", "onlinefix.log", "SteamOverlay64.dll"]:
        fp = game_root / f
        if fp.exists():
            fp.unlink()
            print(f"[+] Removed {f} (not needed in emu mode)")

    # Deploy StubDRM if needed
    if config["needs_stubdrm"]:
        stubdrm_dll = BUILD_DIR / "StubDRM64.dll"
        if stubdrm_dll.exists():
            shutil.copy2(str(stubdrm_dll), str(game_root / "StubDRM64.dll"))
            print(f"[+] Deployed StubDRM64.dll")
        else:
            print(f"[!] StubDRM64.dll not found in build/ — build it first")

        text_bin = BUILD_DIR / "text_section.bin"
        if text_bin.exists():
            shutil.copy2(str(text_bin), str(game_root / "text_section.bin"))
            print(f"[+] Deployed text_section.bin (for .text decryption)")
        else:
            print(f"[!] text_section.bin not found in build/ — build StubDRM first")

        winmm_dll = BUILD_DIR / "winmm.dll"
        if winmm_dll.exists():
            shutil.copy2(str(winmm_dll), str(game_root / "winmm.dll"))
            print(f"[+] Deployed winmm.dll (loader for StubDRM)")
        else:
            print(f"[!] winmm.dll not found in build/ — build it first")

        # Backup original system winmm.dll for proxy forwarding
        winmm_o = game_root / "winmm_o.dll"
        if not winmm_o.exists():
            sys_winmm = Path(r"C:\Windows\System32\winmm.dll")
            if sys_winmm.exists():
                shutil.copy2(str(sys_winmm), str(winmm_o))
                print(f"[+] Backed up system winmm.dll as winmm_o.dll")

        # Update dlllist.txt for winmm to only load StubDRM (not OnlineFix)
        dlllist = game_root / "dlllist.txt"
        with open(dlllist, "w", encoding="ascii") as f:
            f.write("StubDRM64.dll\n")
        print(f"[+] Updated dlllist.txt (StubDRM only)")
    else:
        # No StubDRM needed - remove winmm/StubDRM if present
        for f in ["winmm.dll", "StubDRM64.dll", "dlllist.txt"]:
            fp = game_root / f
            if fp.exists():
                fp.unlink()
                print(f"[+] Removed {f} (no StubDRM needed)")

    print(f"\n[OK] GBE Emulator mode deployed successfully!")
    print(f"     Steam is NOT needed. LAN networking enabled.")
    print(f"     Persona: {config['persona_name']}")
    print(f"     AppID: {config['real_appid']}")
    return True


def restore_original(config):
    """Restore the original steam_api64.dll and remove GBE files."""
    game_dir = Path(config["game_dir"])
    original_dll = find_original_steam_api(str(game_dir))
    if original_dll is None:
        print(f"[-] Could not find steam_api64.dll in {game_dir}")
        return False

    dll_dir = original_dll.parent
    backup = dll_dir / "steam_api64.dll.original"

    if backup.exists():
        shutil.copy2(str(backup), str(original_dll))
        print(f"[+] Restored original steam_api64.dll")
    else:
        print(f"[-] No backup found at {backup}")
        return False

    # Remove steam_settings
    settings_dir = dll_dir / "steam_settings"
    if settings_dir.exists():
        shutil.rmtree(str(settings_dir))
        print(f"[+] Removed steam_settings/")

    # Remove steam_appid.txt from game root
    appid_file = game_dir / "steam_appid.txt"
    if appid_file.exists():
        appid_file.unlink()
        print(f"[+] Removed steam_appid.txt")

    # Remove patch files
    for f in ["OnlineFix64.dll", "OnlineFix.ini", "onlinefix.log",
              "SteamOverlay64.dll", "winmm.dll", "StubDRM64.dll", "dlllist.txt"]:
        fp = game_dir / f
        if fp.exists():
            fp.unlink()
            print(f"[+] Removed {f}")

    print(f"\n[OK] Game restored to original state.")
    return True


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Deploy GBE Steam Emulator")
    parser.add_argument("--config", default="game.ini", help="Game config INI file")
    parser.add_argument("--deploy", action="store_true", help="Deploy GBE emulator")
    parser.add_argument("--restore", action="store_true", help="Restore original")
    parser.add_argument("--generate-only", action="store_true", help="Only generate config")
    args = parser.parse_args()

    config = load_config(args.config)

    if args.restore:
        restore_original(config)
    elif args.deploy:
        deploy_emu_mode(config)
    elif args.generate_only:
        build_dir = BUILD_DIR / "emu_staging"
        build_dir.mkdir(parents=True, exist_ok=True)
        create_steam_settings(config, str(build_dir))
        print(f"[+] Config generated in {build_dir}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
