"""
deploy_game.py - CLI deployment automation for OpenOnlineFix patches

Auto-detects game architecture, engine, DRM, and third-party SDKs,
then builds and deploys the correct patch files.

Usage:
  python -I deploy_game.py "C:/Games/mygame" --scan          # Analyze only
  python -I deploy_game.py "C:/Games/mygame" --appid 12345   # Deploy patch
  python -I deploy_game.py "C:/Games/mygame" --status        # Check patch status + logs
  python -I deploy_game.py "C:/Games/mygame" --restore       # Remove patch
  python -I deploy_game.py "C:/Games/mygame" --clean         # Same as --restore
  python -I deploy_game.py "C:/Games/mygame" --check         # Check logs only
  python -I deploy_game.py "C:/Games/mygame" --log           # Show last 20 lines of log
  python -I deploy_game.py "C:/Games/mygame" --kill           # Kill game process
  python -I deploy_game.py "C:/Games/mygame" --appid 12345 --all  # Deploy to all known games
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
BUILD_DIR = SCRIPT_DIR / "build"
TEMPLATES_DIR = SCRIPT_DIR / "templates"
SYSTEM32 = Path(r"C:\Windows\System32")
SYSWOW64 = Path(r"C:\Windows\SysWOW64")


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


def detect_pe_imports(filepath):
    try:
        import pefile
        pe = pefile.PE(str(filepath), fast_load=True)
        pe.parse_data_directories(directories=[1])
        imports = []
        if hasattr(pe, 'DIRECTORY_ENTRY_IMPORT'):
            for entry in pe.DIRECTORY_ENTRY_IMPORT:
                imports.append(entry.dll.decode())
        pe.close()
        return imports
    except Exception:
        return []


def detect_pe_exports_count(filepath):
    try:
        import pefile
        pe = pefile.PE(str(filepath), fast_load=True)
        pe.parse_data_directories(directories=[0])
        count = len(pe.DIRECTORY_ENTRY_EXPORT.symbols) if hasattr(pe, 'DIRECTORY_ENTRY_EXPORT') else 0
        pe.close()
        return count
    except Exception:
        return 0


def find_exe(game_dir):
    gd = Path(game_dir)
    exes = []
    for f in gd.iterdir():
        if f.suffix.lower() == '.exe' and f.is_file():
            name = f.name.lower()
            if any(skip in name for skip in ['unins', 'setup', 'crash', 'redist', 'vc_redist', 'dxsetup']):
                continue
            exes.append(f)
    if len(exes) == 1:
        return exes[0]
    for e in exes:
        if 'shipping' in e.name.lower() or e.stem.lower() == gd.name.lower().replace(' ', ''):
            return e
    if exes:
        biggest = max(exes, key=lambda f: f.stat().st_size)
        return biggest
    return None


def find_steamapi(game_dir, arch):
    steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
    gd = Path(game_dir)
    direct = gd / steamapi
    if direct.exists():
        return direct
    for root, dirs, files in os.walk(game_dir):
        for f in files:
            if f.lower() == steamapi.lower():
                return Path(root) / f
    return None


def find_eos_sdk(game_dir):
    for root, dirs, files in os.walk(game_dir):
        for f in files:
            if f.lower() == "eossdk-win64-shipping.dll":
                return Path(root) / f
            if f.lower() == "eossdk-win64-shipping_o.dll":
                return Path(root) / f.replace("_o.dll", ".dll")
    return None


def scan_game(game_dir, exe_path):
    info = {
        "game_dir": str(game_dir),
        "exe": str(exe_path),
        "arch": detect_pe_arch(exe_path) or "x64",
        "imports": detect_pe_imports(exe_path),
    }
    imports_lower = [i.lower() for i in info["imports"]]
    info["is_dotnet"] = "mscoree.dll" in imports_lower
    info["is_unity_mono"] = False
    info["has_eos"] = False
    info["eos_path"] = None
    info["has_photon"] = False
    info["has_playfab"] = False
    info["steamapi_path"] = None

    gd = Path(game_dir)

    # Unity Mono detection
    for d in gd.iterdir():
        if d.is_dir() and d.name.endswith("_Data"):
            managed = d / "Managed"
            if managed.is_dir():
                steamworks = list(managed.glob("*steamworks*")) + list(managed.glob("*Steamworks*"))
                if steamworks:
                    info["is_unity_mono"] = True
                # Photon
                photon_dlls = list(managed.glob("Photon*.dll"))
                if photon_dlls:
                    info["has_photon"] = True
                # PlayFab
                playfab_dlls = list(managed.glob("PlayFab*.dll"))
                if playfab_dlls:
                    info["has_playfab"] = True

    # EOS
    eos = find_eos_sdk(game_dir)
    if eos:
        info["has_eos"] = True
        info["eos_path"] = str(eos)

    # Steam API
    sa = find_steamapi(game_dir, info["arch"])
    if sa:
        info["steamapi_path"] = str(sa)
        exports = detect_pe_exports_count(sa)
        info["steamapi_is_goldberg"] = exports > 500
        info["steamapi_exports"] = exports
    else:
        info["steamapi_is_goldberg"] = False
        info["steamapi_exports"] = 0

    # Determine injection method
    if info["is_dotnet"]:
        info["method"] = "proxy"
    else:
        info["method"] = "hook"

    info["needs_delay_appid"] = info["is_unity_mono"]

    # Unity 6 detection: check boot.config and UnityPlayer.dll for version 6000.x
    info["needs_system_native"] = False
    info["unity_version"] = None
    info["has_facepunch"] = False
    for d in gd.iterdir():
        if d.is_dir() and d.name.endswith("_Data"):
            data_dir = d
            # Try boot.config for build-guid (doesn't have version, but marks Unity)
            # Check UnityPlayer.dll for version string
            unityplayer = gd / "UnityPlayer.dll"
            if unityplayer.exists():
                try:
                    with open(unityplayer, "rb") as uf:
                        data = uf.read(min(unityplayer.stat().st_size, 4 * 1024 * 1024))
                        for prefix in [b"6000.0.", b"2022.", b"2021.", b"2020.", b"2019.", b"5.6."]:
                            idx = data.find(prefix)
                            if idx >= 0:
                                end = data.find(b"\x00", idx)
                                info["unity_version"] = data[idx:min(end, idx + 30)].decode("ascii", errors="replace")
                                break
                        if info["unity_version"] and info["unity_version"].startswith("6000."):
                            info["needs_system_native"] = True
                except OSError:
                    pass
            # Check for Facepunch.Steamworks (uses libsteam_api P/Invoke name)
            managed = d / "Managed"
            if managed.is_dir():
                facepunch = list(managed.glob("Facepunch.Steamworks*"))
                if facepunch:
                    info["has_facepunch"] = True
            break

    return info


def build_dlls(arch):
    print("[*] Building DLLs...")
    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT_DIR / "build_all.py"), "--build-only"],
        cwd=str(SCRIPT_DIR), capture_output=True, text=True
    )
    if result.returncode != 0:
        print(result.stdout[-2000:] if result.stdout else "")
        print(result.stderr[-2000:] if result.stderr else "")
    # Check key DLLs exist
    suffix = "64" if arch == "x64" else ""
    required = [f"OnlineFix{suffix}.dll", f"winmm_{'x64' if arch=='x64' else 'x86'}.dll"]
    for r in required:
        if not (BUILD_DIR / r).exists():
            print(f"[-] MISSING: {r}")
            return False
    print("[+] DLLs built")
    return True


def deploy(info, appid, relay_server="", relay_port="1337", relay_enabled=False, force=False):
    game_dir = Path(info["game_dir"])
    arch = info["arch"]
    suffix = "64" if arch == "x64" else ""
    steamapi_dll = f"steam_api{suffix}.dll"
    winmm_src = f"winmm_{'x64' if arch=='x64' else 'x86'}.dll"

    exe_dir = Path(info["exe"]).parent
    deploy_dir = exe_dir

    print(f"\n[*] Deploying to: {deploy_dir}")
    print(f"    Method: {info['method']} | Arch: {arch} | AppID: {appid}")

    # 1. winmm.dll proxy
    dst = deploy_dir / "winmm.dll"
    if not dst.exists() or force:
        shutil.copy2(BUILD_DIR / winmm_src, dst)
        print(f"[+] Deployed winmm.dll ({dst.stat().st_size:,} bytes)")
    else:
        print(f"[=] winmm.dll already exists ({dst.stat().st_size:,} bytes)")

    # 2. Real winmm_o.dll (SysWOW64 for x86, System32 for x64)
    dst_o = deploy_dir / "winmm_o.dll"
    if not dst_o.exists():
        real_winmm = (SYSWOW64 if arch == "x86" else SYSTEM32) / "winmm.dll"
        if real_winmm.exists():
            shutil.copy2(real_winmm, dst_o)
            src_name = "SysWOW64" if arch == "x86" else "System32"
            print(f"[+] Copied real winmm_o.dll (from {src_name})")
    else:
        print(f"[=] winmm_o.dll already exists")

    # 3. OnlineFix DLL
    of_name = f"OnlineFix{suffix}.dll"
    dst = deploy_dir / of_name
    if not dst.exists() or force:
        shutil.copy2(BUILD_DIR / of_name, dst)
        print(f"[+] Deployed {of_name} ({dst.stat().st_size:,} bytes)")
    else:
        print(f"[=] {of_name} already exists")

    # 4. SteamOverlay
    ov_name = f"SteamOverlay{suffix}.dll"
    dst = deploy_dir / ov_name
    if not dst.exists() or force:
        if (BUILD_DIR / ov_name).exists():
            shutil.copy2(BUILD_DIR / ov_name, dst)
            print(f"[+] Deployed {ov_name}")

    # 5. dlllist.txt
    dlllist = deploy_dir / "dlllist.txt"
    content = f"{ov_name}\n{of_name}"
    dlllist.write_text(content, encoding="ascii")
    print(f"[+] Created dlllist.txt")

    # 6. steam_appid.txt — Goldberg needs real AppID, hook mode uses 480
    sa_appid = str(appid) if info.get("steamapi_is_goldberg") else "480"
    (deploy_dir / "steam_appid.txt").write_text(sa_appid, encoding="ascii")
    print(f"[+] Created steam_appid.txt ({sa_appid})")

    # 7. OnlineFix.ini
    delay = "1" if info.get("needs_delay_appid") else "0"
    relay_en = "1" if relay_enabled else "false"
    ini = (
        f"[Main]\nRealAppId={appid}\nFakeAppId=480\n"
        f"#Language=english\nBuildId=0\nInstallDir=\nUnlockAllDLC=false\n\n"
        f"[Misc]\nExtraProtection=false\nPhotonIntegration=false\n"
        f"EmulateTicket=false\nDelayFakeAppId={delay}\n\n"
        f"[Interfaces]\nApps=true\nUser=true\nUtils=true\nStorage=true\n"
        f"UserStats=true\nFriends=true\nUGC=true\nInventory=true\nAppTicket=true\n\n"
        f"[Relay]\nServer={relay_server}\nPort={relay_port}\nEnabled={relay_en}\n"
    )
    ini_path = deploy_dir / "OnlineFix.ini"
    with open(ini_path, "w", encoding="ascii") as f:
        f.write(ini)
    print(f"[+] Created OnlineFix.ini (DelayFakeAppId={delay})")

    # 8. Deploy Goldberg if available from reference
    if info.get("steamapi_path"):
        sa_path = Path(info["steamapi_path"])
        sa_backup = sa_path.parent / (sa_path.stem + "_o" + sa_path.suffix)
        if not sa_backup.exists() and not info.get("steamapi_is_goldberg"):
            # Need Goldberg — check reference patches
            ref_base = SCRIPT_DIR / "other-ofme-games"
            goldberg_found = False
            if ref_base.exists():
                for ref_dir in ref_base.iterdir():
                    if ref_dir.is_dir():
                        for root, dirs, files in os.walk(ref_dir):
                            for f in files:
                                if f.lower() == steamapi_dll.lower():
                                    ref_sa = Path(root) / f
                                    exports = detect_pe_exports_count(ref_sa)
                                    if exports > 500:
                                        shutil.copy2(sa_path, sa_backup)
                                        print(f"[+] Backed up {sa_path.name} -> {sa_backup.name}")
                                        shutil.copy2(ref_sa, sa_path)
                                        print(f"[+] Deployed Goldberg {steamapi_dll} ({exports} exports)")
                                        goldberg_found = True
                                        break
                            if goldberg_found:
                                break
                    if goldberg_found:
                        break
            if not goldberg_found:
                print(f"[!] No Goldberg {steamapi_dll} found in reference patches")
        elif info.get("steamapi_is_goldberg"):
            print(f"[=] {steamapi_dll} already Goldberg ({info['steamapi_exports']} exports)")

    # 9. EOS proxy
    if info.get("has_eos") and info.get("eos_path"):
        eos_path = Path(info["eos_path"])
        eos_backup = eos_path.parent / "EOSSDK-Win64-Shipping_o.dll"
        eos_proxy = BUILD_DIR / "EOSSDK-Win64-Shipping.dll"
        if eos_proxy.exists():
            if not eos_backup.exists() and eos_path.exists():
                eos_path.rename(eos_backup)
                print(f"[+] Backed up EOS SDK -> EOSSDK-Win64-Shipping_o.dll")
            shutil.copy2(eos_proxy, eos_path)
            print(f"[+] Deployed EOS proxy ({eos_path.stat().st_size:,} bytes)")
        else:
            print(f"[!] EOS proxy not built — run: python -I build_eos_proxy.py")

    # 10. Deploy steam_settings for Goldberg games
    if info.get("steamapi_is_goldberg") and info.get("steamapi_path"):
        sa_dir = Path(info["steamapi_path"]).parent
        ss_dir = sa_dir / "steam_settings"
        template_dir = TEMPLATES_DIR / "steam_settings"
        if not ss_dir.exists() and template_dir.exists():
            shutil.copytree(template_dir, ss_dir)
            (ss_dir / "steam_appid.txt").write_text(str(appid), encoding="ascii")
            print(f"[+] Deployed steam_settings/ to {sa_dir.name}/ (AppID {appid})")
        elif ss_dir.exists():
            print(f"[=] steam_settings/ already exists in {sa_dir.name}/")

    # 11. System.Native.dll for Unity 6 games
    if info.get("needs_system_native"):
        sn_dll = BUILD_DIR / "System.Native.dll"
        if not sn_dll.exists():
            print(f"[*] Auto-building System.Native.dll for Unity 6...")
            sn_script = SCRIPT_DIR / "build_system_native.py"
            if sn_script.exists():
                subprocess.run([sys.executable, "-I", str(sn_script)],
                               capture_output=True, cwd=str(SCRIPT_DIR))
        if sn_dll.exists():
            for target in [deploy_dir, deploy_dir / (Path(info["exe"]).stem + "_Data") / "Plugins" / "x86_64"]:
                dst = target / "System.Native.dll"
                if target.exists() and (not dst.exists() or force):
                    shutil.copy2(sn_dll, dst)
                    print(f"[+] Deployed System.Native.dll to {target.name}/")
        else:
            print(f"[!] System.Native.dll build failed — run: python -I build_system_native.py")

    # 12. Mono dllmap config for Unity 6 + Facepunch.Steamworks
    if info.get("needs_system_native") or info.get("has_facepunch"):
        mono_etc = deploy_dir / "MonoBleedingEdge" / "etc" / "mono"
        config_file = mono_etc / "config"
        if config_file.exists():
            try:
                config_text = config_file.read_text(encoding="utf-8")
                modified = False
                # Add System.Native -> System.Native.dll mapping for Windows
                if info.get("needs_system_native") and 'dll="System.Native"' in config_text:
                    if 'os="windows"' not in config_text or 'System.Native.dll' not in config_text:
                        insert = '\t<dllmap dll="System.Native" target="System.Native.dll" os="windows" />\n'
                        config_text = config_text.replace(
                            '<dllmap dll="System.Native"',
                            insert + '\t<dllmap dll="System.Native"',
                            1
                        )
                        modified = True
                        print(f"[+] Added System.Native dllmap for Windows")
                # Add libsteam_api -> steam_api64.dll mapping for Facepunch
                if info.get("has_facepunch"):
                    if "libsteam_api" not in config_text:
                        steamapi_target = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
                        insert = f'\t<dllmap dll="libsteam_api" target="{steamapi_target}" os="windows" />\n'
                        config_text = config_text.replace(
                            "</configuration>",
                            insert + "</configuration>"
                        )
                        modified = True
                        print(f"[+] Added libsteam_api -> {steamapi_target} dllmap for Facepunch")
                if modified:
                    config_file.write_text(config_text, encoding="utf-8")
            except (OSError, UnicodeDecodeError) as e:
                print(f"[!] Could not update Mono config: {e}")

    print(f"\n[+] Deployment complete!")
    if info.get("has_photon"):
        print(f"[i] Game uses Photon networking — MP may require Photon server access")
    if info.get("has_playfab"):
        print(f"[i] Game uses PlayFab — MP may require PlayFab auth bypass")


def restore(game_dir):
    gd = Path(game_dir)
    removed = 0

    # Remove patch files
    for f in ["winmm.dll", "winmm_o.dll", "OnlineFix64.dll", "OnlineFix.dll",
              "SteamOverlay64.dll", "SteamOverlay.dll", "StubDRM64.dll", "StubDRM.dll",
              "OnlineFix.ini", "dlllist.txt", "steam_appid.txt",
              "onlinefix.log", "steamoverlay.log", "winmm_proxy.log",
              "relay_client.log", "eos_proxy.log"]:
        p = gd / f
        if p.exists():
            p.unlink()
            print(f"  Removed {f}")
            removed += 1

    # Restore steam_api backups
    for suffix in ["_o.dll", ".of"]:
        for sa in gd.rglob(f"steam_api*{suffix}"):
            original = sa.parent / sa.name.replace(suffix, ".dll")
            sa.rename(original)
            print(f"  Restored {original.name} from {sa.name}")
            removed += 1

    # Restore EOS backup
    for eos_backup in gd.rglob("EOSSDK-Win64-Shipping_o.dll"):
        original = eos_backup.parent / "EOSSDK-Win64-Shipping.dll"
        if original.exists():
            original.unlink()
        eos_backup.rename(original)
        print(f"  Restored EOSSDK-Win64-Shipping.dll")
        removed += 1

    # Remove steam_settings if we created it
    settings = gd / "steam_settings"
    if settings.exists() and settings.is_dir():
        shutil.rmtree(settings)
        print(f"  Removed steam_settings/")
        removed += 1

    if removed == 0:
        print("  No patch files found")
    else:
        print(f"\n[+] Restored {removed} items")


def check_logs(game_dir):
    gd = Path(game_dir)
    logs = ["onlinefix.log", "eos_proxy.log", "steamoverlay.log", "relay_client.log"]
    for log_name in logs:
        # Search in game dir and subdirs
        for log_path in [gd / log_name] + list(gd.rglob(log_name)):
            if log_path.exists():
                lines = log_path.read_text(errors='replace').splitlines()
                print(f"\n=== {log_path.relative_to(gd)} ({len(lines)} lines) ===")
                for line in lines:
                    ll = line.lower()
                    if any(w in ll for w in ['error', 'fail', 'crash', 'exception', 'skipped']):
                        if 'crashreporting' not in ll and 'crashhandler' not in ll and 'crash prevention' not in ll:
                            print(f"  ! {line.strip()}")
                # Key stats
                for line in lines:
                    if 'Hook mode:' in line or 'Proxy mode:' in line or 'Init complete' in line:
                        print(f"  > {line.strip()}")
                break


def kill_game_process(game_dir):
    gd = Path(game_dir)
    exe = find_exe(str(gd))
    if not exe:
        print(f"[-] No game EXE found to kill")
        return
    exe_name = Path(exe).name
    try:
        result = subprocess.run(
            ["taskkill", "/F", "/IM", exe_name],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            print(f"[+] Killed {exe_name}")
        else:
            print(f"[*] {exe_name} not running")
    except Exception as e:
        print(f"[-] Failed to kill {exe_name}: {e}")


def deploy_all(args):
    sys.path.insert(0, str(SCRIPT_DIR))
    try:
        from gui import KNOWN_GAMES
    except ImportError:
        print("[-] Cannot import KNOWN_GAMES from gui.py")
        return

    seen_appids = set()
    games = []
    for name, (appid, mode, notes) in KNOWN_GAMES.items():
        if appid <= 0 or appid in seen_appids:
            continue
        seen_appids.add(appid)
        games.append((name, appid, mode, notes))

    print(f"[*] Deploying to {len(games)} unique games...")
    from test_all_games import find_game_dir
    for name, appid, mode, notes in games:
        game_dir = find_game_dir(name.title())
        if not game_dir:
            print(f"[ ] {name} ({appid}): not installed")
            continue
        print(f"\n[*] Deploying: {name} ({appid}) -> {game_dir}")
        try:
            cmd = [
                sys.executable, "-I", str(SCRIPT_DIR / "deploy_game.py"),
                str(game_dir), "--appid", str(appid), "--force",
            ]
            subprocess.run(cmd, timeout=120)
        except Exception as e:
            print(f"[-] Failed: {e}")


def main():
    parser = argparse.ArgumentParser(description="Deploy OpenOnlineFix patch to a game")
    parser.add_argument("game_dir", nargs="?", default=".", help="Path to game directory")
    parser.add_argument("--exe", help="Game EXE name (auto-detected if omitted)")
    parser.add_argument("--appid", type=int, help="Steam AppID (auto-searched if omitted)")
    parser.add_argument("--scan", action="store_true", help="Analyze game without deploying")
    parser.add_argument("--status", action="store_true", help="Check if game is patched and show logs")
    parser.add_argument("--restore", action="store_true", help="Remove patch and restore originals")
    parser.add_argument("--clean", action="store_true", help="Same as --restore")
    parser.add_argument("--check", action="store_true", help="Check logs for errors")
    parser.add_argument("--log", action="store_true", help="Show last 20 lines of onlinefix.log")
    parser.add_argument("--kill", action="store_true", help="Kill game process before deploying")
    parser.add_argument("--all", action="store_true", help="Deploy to ALL known games")
    parser.add_argument("--force", action="store_true", help="Overwrite existing patch files")
    parser.add_argument("--no-build", action="store_true", help="Skip building DLLs")
    parser.add_argument("--relay", help="Relay server address")
    parser.add_argument("--relay-port", default="1337", help="Relay server port")
    parser.add_argument("--arch", choices=["x86", "x64"], help="Force architecture")
    parser.add_argument("--proxy", action="store_true", help="Force proxy mode")
    args = parser.parse_args()

    if args.all:
        deploy_all(args)
        return

    game_dir = Path(args.game_dir).resolve()
    if not game_dir.exists():
        print(f"[-] Game directory not found: {game_dir}")
        sys.exit(1)

    if args.restore or args.clean:
        print(f"[*] Restoring: {game_dir}")
        restore(str(game_dir))
        return

    if args.log:
        log_path = game_dir / "onlinefix.log"
        if not log_path.exists():
            for lp in game_dir.rglob("onlinefix.log"):
                log_path = lp
                break
        if log_path.exists():
            lines = log_path.read_text(errors='replace').splitlines()
            tail = lines[-20:] if len(lines) > 20 else lines
            print(f"=== {log_path} ({len(lines)} lines, showing last {len(tail)}) ===")
            for line in tail:
                print(f"  {line}")
        else:
            print(f"[-] No onlinefix.log found in {game_dir}")
        return

    if args.kill:
        kill_game_process(game_dir)

    if args.check:
        print(f"[*] Checking logs: {game_dir}")
        check_logs(str(game_dir))
        return

    if args.status:
        print(f"[*] Patch status: {game_dir}")
        patch_files = ["winmm.dll", "OnlineFix64.dll", "OnlineFix.dll", "OnlineFix.ini"]
        found = []
        for pf in patch_files:
            p = game_dir / pf
            if p.exists():
                found.append(f"{pf} ({p.stat().st_size:,} bytes)")
        if found:
            print(f"[+] PATCHED — found: {', '.join(found)}")
            ini = game_dir / "OnlineFix.ini"
            if ini.exists():
                import configparser
                cp = configparser.ConfigParser()
                try:
                    cp.read(str(ini), encoding="ascii")
                    appid = cp.get("Main", "RealAppId", fallback="?")
                    delay = cp.get("Misc", "DelayFakeAppId", fallback="?")
                    relay = cp.get("Relay", "Enabled", fallback="?")
                    print(f"    AppID={appid} DelayFakeAppId={delay} Relay={relay}")
                except Exception:
                    pass
        else:
            print(f"[-] NOT PATCHED — no OnlineFix files found")
        check_logs(str(game_dir))
        return

    # Find EXE
    if args.exe:
        exe_path = game_dir / args.exe
        if not exe_path.exists():
            for root, dirs, files in os.walk(game_dir):
                for f in files:
                    if f.lower() == args.exe.lower():
                        exe_path = Path(root) / f
                        break
    else:
        exe_path = find_exe(str(game_dir))

    if not exe_path or not exe_path.exists():
        print(f"[-] Could not find game EXE in {game_dir}")
        print(f"    Use --exe to specify the game executable")
        sys.exit(1)

    print(f"[*] Game: {game_dir.name}")
    print(f"[*] EXE: {exe_path.name}")

    # Scan
    info = scan_game(str(game_dir), str(exe_path))
    print(f"[*] Architecture: {info['arch']}")
    print(f"[*] Method: {info['method']}")
    if info['is_dotnet']:
        print(f"[*] Runtime: .NET")
    if info['is_unity_mono']:
        print(f"[*] Engine: Unity Mono (DelayFakeAppId=1)")
    if info['has_eos']:
        print(f"[*] Third-party: EOS ({info['eos_path']})")
    if info['has_photon']:
        print(f"[*] Third-party: Photon PUN")
    if info['has_playfab']:
        print(f"[*] Third-party: PlayFab")
    if info.get('steamapi_path'):
        gb = " (Goldberg)" if info.get('steamapi_is_goldberg') else ""
        print(f"[*] Steam API: {info['steamapi_path']}{gb}")

    if args.scan:
        # Print detailed scan and exit
        print(f"\n--- Detailed Scan ---")
        print(f"Imports: {', '.join(info['imports'][:10])}")
        if info.get('steamapi_path'):
            print(f"Steam API exports: {info['steamapi_exports']}")
        # Check if already patched
        deploy_dir = Path(info["exe"]).parent
        for pf in ["winmm.dll", "OnlineFix64.dll", "OnlineFix.dll", "OnlineFix.ini"]:
            p = deploy_dir / pf
            if p.exists():
                print(f"Already deployed: {pf} ({p.stat().st_size:,} bytes)")
        # Suggest deployment command
        suffix = "64" if info["arch"] == "x64" else ""
        print(f"\nSuggested deploy command:")
        print(f'  python -I deploy_game.py "{game_dir}" --exe {exe_path.name} --appid <APPID> --no-build')
        return

    # AppID
    appid = args.appid
    if not appid:
        # Try game database
        sys.path.insert(0, str(SCRIPT_DIR))
        try:
            from gui import KNOWN_GAMES
            db_entry = KNOWN_GAMES.get(game_dir.name.lower())
            if db_entry and db_entry[0] > 0:
                appid = db_entry[0]
                print(f"[*] AppID from database: {appid} ({db_entry[2]})")
        except ImportError:
            pass

    if not appid:
        print(f"[-] AppID not specified. Use --appid or add game to KNOWN_GAMES.")
        sys.exit(1)

    # Build
    if not args.no_build:
        if not build_dlls(info['arch']):
            print(f"[-] Build failed")
            sys.exit(1)

    # Deploy
    deploy(info, appid,
           relay_server=args.relay or "",
           relay_port=args.relay_port,
           relay_enabled=bool(args.relay),
           force=args.force)


if __name__ == "__main__":
    main()
