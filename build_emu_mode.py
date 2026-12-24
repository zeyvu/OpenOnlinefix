"""
build_emu_mode.py -- Deploy GBE (Goldberg Steam Emulator) mode

Replaces the game's steam_api DLL with GBE's emulator DLL and generates
the steam_settings/ configuration folder. No real Steam connection needed.

Supports x64 and x86 games, UE4/UE5 Engine paths, reference patch
integration (DLC lists, extra files), and EOS proxy deployment.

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

SCRIPT_DIR = Path(__file__).parent
BUILD_DIR = SCRIPT_DIR / "build"

# GBE location (Detanup01 fork)
GBE_DIR = Path(r"C:\Users\ihansi\Documents\ACCELA-20260417235509-windows-binary\Detanup01-GBE-emu-win-release-2026-09-27")
GBE_DLLS = {
    "x64": GBE_DIR / "regular" / "x64" / "steam_api64.dll",
    "x86": GBE_DIR / "regular" / "x86" / "steam_api.dll",
}
GBE_GENERATE_INTERFACES = {
    "x64": GBE_DIR / "tools" / "generate_interfaces" / "generate_interfaces_x64.exe",
    "x86": GBE_DIR / "tools" / "generate_interfaces" / "generate_interfaces_x86.exe",
}


def detect_pe_arch(filepath):
    try:
        with open(filepath, 'rb') as f:
            if f.read(2) != b'MZ':
                return None
            f.seek(0x3C)
            pe_offset = struct.unpack('<I', f.read(4))[0]
            f.seek(pe_offset)
            if f.read(4) != b'PE\x00\x00':
                return None
            machine = struct.unpack('<H', f.read(2))[0]
            if machine == 0x14C:
                return "x86"
            elif machine == 0x8664:
                return "x64"
    except Exception:
        pass
    return None


def load_config(ini_path):
    cfg = configparser.ConfigParser()
    cfg.read(str(ini_path), encoding="ascii")
    arch = cfg.get("Game", "Arch", fallback="x64")
    return {
        "name": cfg.get("Game", "Name", fallback="Game"),
        "game_dir": cfg.get("Game", "GameDir", fallback=""),
        "exe_name": cfg.get("Game", "ExeName", fallback=""),
        "arch": arch,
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


def find_steam_api_dll(game_dir, arch="x64"):
    """Find steam_api DLL in game directory. Handles Unity subdirs and UE4 Engine paths."""
    steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
    gd = Path(game_dir)

    # Direct in game dir
    direct = gd / steamapi
    if direct.exists():
        return direct

    # Unity: *_Data/Plugins/x86_64/ or *_Data/Plugins/
    plugin_subdir = "x86_64" if arch == "x64" else "x86"
    for d in gd.iterdir():
        if d.is_dir() and d.name.endswith("_Data"):
            for sub in [d / "Plugins" / plugin_subdir, d / "Plugins"]:
                candidate = sub / steamapi
                if candidate.exists():
                    return candidate

    # UE4/UE5: Engine/Binaries/ThirdParty/Steamworks/*/Win64/
    for root, dirs, files in os.walk(str(gd)):
        rel = os.path.relpath(root, str(gd)).replace("\\", "/").lower()
        if "engine/binaries/thirdparty/steamworks" in rel:
            for f in files:
                if f.lower() == steamapi.lower():
                    return Path(root) / f

    # UE4/UE5: Binaries/Win64/ beside shipping exe
    for sub in gd.iterdir():
        if sub.is_dir():
            bin_dir = sub / "Binaries" / ("Win64" if arch == "x64" else "Win32")
            if bin_dir.is_dir():
                candidate = bin_dir / steamapi
                if candidate.exists():
                    return candidate

    # Fallback: recursive search (handles deep plugin paths like SteamCorePro)
    for root, dirs, files in os.walk(str(gd)):
        for f in files:
            if f.lower() == steamapi.lower():
                return Path(root) / f

    return None


def find_reference_patch(game_dir):
    """Find reference OnlineFix patch for a game in other-ofme-games/."""
    gd = Path(game_dir)
    folder_name = gd.name.lower().replace(" ", "").replace("_", "")
    ref_base = SCRIPT_DIR / "other-ofme-games"
    if not ref_base.exists():
        return None
    for ref_dir in ref_base.iterdir():
        if ref_dir.is_dir():
            normalized = ref_dir.name.lower().replace(" ", "").replace("_", "")
            if normalized == folder_name:
                return ref_dir
    return None


def parse_reference_ini(ref_dir):
    """Parse reference OnlineFix.ini for DLC entries and other config."""
    ini_files = list(ref_dir.rglob("OnlineFix.ini"))
    if not ini_files:
        return {}
    ini_path = ini_files[0]
    result = {"dlc": {}, "hashes": {}}
    cfg = configparser.ConfigParser()
    cfg.read(str(ini_path), encoding="ascii")
    if cfg.has_section("DLC"):
        for key, value in cfg.items("DLC"):
            try:
                result["dlc"][int(key)] = value
            except ValueError:
                result["dlc"][key] = value
    if cfg.has_section("Hashes"):
        for key, value in cfg.items("Hashes"):
            result["hashes"][key] = value
    return result


def generate_interfaces(original_dll_path, output_dir, arch="x64"):
    """Generate steam_interfaces.txt from the original DLL."""
    gen_exe = GBE_GENERATE_INTERFACES.get(arch)
    if not gen_exe or not gen_exe.exists():
        print(f"[!] generate_interfaces tool not found for {arch}")
        return False

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    result = subprocess.run(
        [str(gen_exe), str(original_dll_path)],
        capture_output=True, text=True, cwd=str(original_dll_path.parent)
    )

    src = original_dll_path.parent / "steam_interfaces.txt"
    dst = output_dir / "steam_interfaces.txt"
    if src.exists():
        shutil.move(str(src), str(dst))
        print(f"[+] Generated steam_interfaces.txt")
        return True
    else:
        print(f"[!] Failed to generate steam_interfaces.txt")
        if result.stderr:
            print(f"    stderr: {result.stderr[:200]}")
        return False


def create_steam_settings(config, output_dir, ref_data=None):
    """Create the steam_settings/ folder with proper configuration."""
    settings_dir = Path(output_dir) / "steam_settings"
    settings_dir.mkdir(parents=True, exist_ok=True)

    # steam_appid.txt
    with open(settings_dir / "steam_appid.txt", "w", encoding="ascii") as f:
        f.write(config["real_appid"])
    print(f"[+] steam_appid.txt (AppID: {config['real_appid']})")

    # configs.user.ini
    user_ini = (
        f"[user::general]\n"
        f"account_name={config['persona_name']}\n"
        f"account_steamid={config['steam_id']}\n"
        f"language={config['language']}\n"
        f"ip_country=US\n"
        f"\n"
        f"[user::saves]\n"
        f"local_save_path=./GSE Saves\n"
        f"saves_folder_name=GSE Saves\n"
    )
    with open(settings_dir / "configs.user.ini", "w", encoding="ascii") as f:
        f.write(user_ini)
    print(f"[+] configs.user.ini (name: {config['persona_name']})")

    # configs.app.ini — include DLC from reference patch if available
    unlock_all = "1" if config["unlock_dlc"] else "0"
    app_ini = (
        f"[app::general]\n"
        f"is_beta_branch=0\n"
        f"branch_name=public\n"
        f"\n"
        f"[app::dlcs]\n"
        f"unlock_all={unlock_all}\n"
    )
    if ref_data and ref_data.get("dlc"):
        app_ini += "\n"
        for dlc_id, dlc_name in ref_data["dlc"].items():
            app_ini += f"{dlc_id}={dlc_name}\n"
        print(f"[+] Added {len(ref_data['dlc'])} DLC entries from reference patch")

    with open(settings_dir / "configs.app.ini", "w", encoding="ascii") as f:
        f.write(app_ini)
    print(f"[+] configs.app.ini (unlock_all: {unlock_all})")

    # configs.main.ini
    disable_overlay = "1" if config["disable_overlay"] else "0"
    offline = "1" if config["offline_mode"] else "0"
    disable_net = "1" if config["disable_networking"] else "0"
    main_ini = (
        f"[main::general]\n"
        f"new_app_ticket=1\n"
        f"gc_token=1\n"
        f"\n"
        f"[main::connectivity]\n"
        f"disable_networking={disable_net}\n"
        f"offline={offline}\n"
        f"\n"
        f"[main::misc]\n"
        f"disable_overlay={disable_overlay}\n"
    )
    with open(settings_dir / "configs.main.ini", "w", encoding="ascii") as f:
        f.write(main_ini)
    print(f"[+] configs.main.ini")

    # configs.overlay.ini
    with open(settings_dir / "configs.overlay.ini", "w", encoding="ascii") as f:
        f.write("[overlay::general]\nenable_experimental_overlay=0\n")

    # custom_broadcasts.txt
    if config["custom_broadcasts"]:
        with open(settings_dir / "custom_broadcasts.txt", "w", encoding="ascii") as f:
            for ip in config["custom_broadcasts"].split(","):
                ip = ip.strip()
                if ip:
                    f.write(ip + "\n")
        print(f"[+] custom_broadcasts.txt")

    # Move steam_interfaces.txt into steam_settings if it exists in output_dir
    iface_src = Path(output_dir) / "steam_interfaces.txt"
    iface_dst = settings_dir / "steam_interfaces.txt"
    if iface_src.exists() and not iface_dst.exists():
        shutil.move(str(iface_src), str(iface_dst))
        print(f"[+] Moved steam_interfaces.txt into steam_settings/")

    return settings_dir


def deploy_reference_extras(ref_dir, game_dir, dll_dir):
    """Deploy extra files from reference OnlineFix patch (Custom.dll, managed DLLs, etc.).
    Skips patch infrastructure files (OnlineFix DLLs, steam_api DLLs, etc.) at any depth."""
    if not ref_dir or not ref_dir.exists():
        return 0

    skip_names = {
        "winmm.dll", "onlinefix64.dll", "onlinefix.dll",
        "steamoverlay64.dll", "steamoverlay.dll",
        "relayclient64.dll", "relayclient.dll",
        "stubdrm64.dll", "stubdrm.dll",
        "onlinefix.ini", "dlllist.txt", "steam_appid.txt",
        "onlinefix.url", "steam_api64.dll", "steam_api.dll",
        "steam_api64.of", "steam_api.of",
        "steam_api64_o.dll", "steam_api_o.dll",
        "steam_interfaces.txt",
    }

    def _should_skip(name):
        return name.lower() in skip_names

    def _copy_filtered(src_dir, dst_dir):
        """Copy directory tree, skipping patch infrastructure files."""
        count = 0
        dst_dir = Path(dst_dir)
        dst_dir.mkdir(parents=True, exist_ok=True)
        for item in Path(src_dir).iterdir():
            if _should_skip(item.name):
                continue
            dst = dst_dir / item.name
            if item.is_file():
                if not dst.exists():
                    shutil.copy2(item, dst)
                    count += 1
            elif item.is_dir():
                count += _copy_filtered(item, dst)
        return count

    game_dir = Path(game_dir)
    extra_count = 0

    for item in ref_dir.iterdir():
        if _should_skip(item.name):
            continue
        if item.is_file():
            dst = game_dir / item.name
            if not dst.exists():
                shutil.copy2(item, dst)
                extra_count += 1
                print(f"[+] {item.name} (from reference patch)")
        elif item.is_dir():
            dst = game_dir / item.name
            count = _copy_filtered(item, dst)
            if count:
                extra_count += count
                print(f"[+] {item.name}/ ({count} files from reference patch)")

    return extra_count


def deploy_emu_mode(config):
    """Deploy GBE emulator to the game directory."""
    game_dir = Path(config["game_dir"])
    arch = config.get("arch", "x64")
    if not game_dir.exists():
        print(f"[-] Game directory not found: {game_dir}")
        return False

    steamapi_name = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
    suffix = "64" if arch == "x64" else ""

    # Find the steam_api DLL
    original_dll = find_steam_api_dll(str(game_dir), arch)
    if original_dll is None:
        print(f"[-] Could not find {steamapi_name} in {game_dir}")
        return False

    dll_dir = original_dll.parent
    print(f"[*] Found {steamapi_name} at: {original_dll}")
    print(f"[*] DLL directory: {dll_dir}")

    # Check GBE DLL exists
    gbe_dll = GBE_DLLS.get(arch)
    if not gbe_dll or not gbe_dll.exists():
        print(f"[-] GBE DLL not found for {arch}: {gbe_dll}")
        return False

    # Backup original if not already backed up
    backup = dll_dir / f"{steamapi_name}.original"
    if not backup.exists():
        shutil.copy2(str(original_dll), str(backup))
        print(f"[+] Backed up original to {backup.name}")
    else:
        print(f"[*] Backup already exists: {backup.name}")

    # Generate interfaces from the ORIGINAL DLL (the backup)
    staging_dir = BUILD_DIR / "emu_staging"
    staging_dir.mkdir(parents=True, exist_ok=True)

    temp_orig = staging_dir / f"{steamapi_name}_original"
    shutil.copy2(str(backup), str(temp_orig))
    generate_interfaces(temp_orig, staging_dir, arch)

    # Parse reference patch for DLC entries
    ref_dir = find_reference_patch(str(game_dir))
    ref_data = None
    if ref_dir:
        print(f"[*] Reference patch found: {ref_dir.name}/")
        ref_data = parse_reference_ini(ref_dir)
        if ref_data.get("dlc"):
            print(f"[*] Reference has {len(ref_data['dlc'])} DLC entries")

    # Create steam_settings
    settings_dir = create_steam_settings(config, str(staging_dir), ref_data)

    # Deploy GBE DLL (replace original)
    shutil.copy2(str(gbe_dll), str(original_dll))
    gbe_size_kb = gbe_dll.stat().st_size // 1024
    print(f"[+] Replaced {steamapi_name} with GBE emulator ({gbe_size_kb}KB)")

    # Deploy steam_settings/ beside the DLL AND at game root
    # GBE searches relative to working directory (game root) and beside the DLL
    deploy_dirs = {dll_dir, game_dir}
    for target_dir in deploy_dirs:
        target_settings = target_dir / "steam_settings"
        if target_settings.exists():
            shutil.rmtree(str(target_settings))
        shutil.copytree(str(settings_dir), str(target_settings))
        print(f"[+] Deployed steam_settings/ to {target_dir.name}/")

    # steam_appid.txt in game root AND beside DLL
    for d in deploy_dirs:
        (d / "steam_appid.txt").write_text(config["real_appid"], encoding="ascii")
    print(f"[+] steam_appid.txt in game root + DLL dir")

    # Remove old hook-mode files (not needed in emu mode)
    old_hook_files = [
        f"OnlineFix{suffix}.dll", "OnlineFix.ini", "onlinefix.log",
        f"SteamOverlay{suffix}.dll", f"RelayClient{suffix}.dll",
        "relayclient.log", "steamoverlay.log",
    ]
    for f in old_hook_files:
        fp = game_dir / f
        if fp.exists():
            fp.unlink()
            print(f"[+] Removed {f} (not needed in emu mode)")

    # Deploy StubDRM if needed
    if config["needs_stubdrm"]:
        stubdrm_name = f"StubDRM{suffix}.dll"
        stubdrm_src = BUILD_DIR / stubdrm_name
        if stubdrm_src.exists():
            shutil.copy2(str(stubdrm_src), str(game_dir / stubdrm_name))
            print(f"[+] Deployed {stubdrm_name}")

        text_bin = BUILD_DIR / "text_section.bin"
        if text_bin.exists():
            shutil.copy2(str(text_bin), str(game_dir / "text_section.bin"))

        # Deploy winmm.dll loader for StubDRM
        build_suffix = "_x64" if arch == "x64" else "_x86"
        winmm_src = BUILD_DIR / f"winmm{build_suffix}.dll"
        if winmm_src.exists():
            shutil.copy2(str(winmm_src), str(game_dir / "winmm.dll"))
            print(f"[+] Deployed winmm.dll (loader for StubDRM)")

        (game_dir / "dlllist.txt").write_text(f"{stubdrm_name}\n", encoding="ascii")
        print(f"[+] dlllist.txt (StubDRM only)")
    else:
        for f in ["winmm.dll", f"StubDRM{suffix}.dll", "dlllist.txt",
                   "text_section.bin", "winmm_o.dll"]:
            fp = game_dir / f
            if fp.exists():
                fp.unlink()

    # Deploy extra files from reference patch
    if ref_dir:
        extra = deploy_reference_extras(ref_dir, str(game_dir), str(dll_dir))
        if extra:
            print(f"[+] Deployed {extra} extra files from reference patch")

    print(f"\n[OK] GBE Emulator mode deployed successfully!")
    print(f"     Steam is NOT needed. LAN networking enabled.")
    print(f"     Persona: {config['persona_name']}")
    print(f"     AppID: {config['real_appid']}")
    return True


def restore_original(config):
    """Restore the original steam_api DLL and remove GBE files."""
    game_dir = Path(config["game_dir"])
    arch = config.get("arch", "x64")
    steamapi_name = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
    suffix = "64" if arch == "x64" else ""

    original_dll = find_steam_api_dll(str(game_dir), arch)
    if original_dll is None:
        print(f"[-] Could not find {steamapi_name} in {game_dir}")
        return False

    dll_dir = original_dll.parent
    backup = dll_dir / f"{steamapi_name}.original"

    if backup.exists():
        shutil.copy2(str(backup), str(original_dll))
        print(f"[+] Restored original {steamapi_name}")
    else:
        print(f"[-] No backup found at {backup}")
        return False

    # Remove steam_settings from all locations
    for d in [dll_dir, game_dir]:
        ss = d / "steam_settings"
        if ss.exists():
            shutil.rmtree(str(ss))
            print(f"[+] Removed steam_settings/ from {d.name}/")

    # Remove steam_appid.txt
    for d in [dll_dir, game_dir]:
        f = d / "steam_appid.txt"
        if f.exists():
            f.unlink()

    # Remove patch files
    remove_files = [
        f"OnlineFix{suffix}.dll", "OnlineFix.ini", "onlinefix.log",
        f"SteamOverlay{suffix}.dll", "winmm.dll", "winmm_o.dll",
        f"StubDRM{suffix}.dll", "dlllist.txt", "text_section.bin",
        f"RelayClient{suffix}.dll", "relayclient.log",
    ]
    for f in remove_files:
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
