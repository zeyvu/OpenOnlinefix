"""
build_all.py - Universal OnlineFix patch builder

Builds all DLLs, deploys to game directory, and can restore originals.
Configurable per game via a game config file (.ini).
Auto-detects game architecture (x86/x64) from the EXE.

Usage:
  python build_all.py                          # Build + deploy using default game.ini
  python build_all.py --config mygame.ini      # Build + deploy using custom config
  python build_all.py --build-only             # Build DLLs only (no deploy)
  python build_all.py --restore                # Remove patch, restore originals
  python build_all.py --init                   # Create a template game.ini
"""
import argparse
import shutil
import struct
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
BUILD_DIR = SCRIPT_DIR / "build"
SYSTEM32 = Path(r"C:\Windows\System32")
SYSWOW64 = Path(r"C:\Windows\SysWOW64")


def detect_pe_arch(filepath):
    """Detect PE architecture from file. Returns 'x86', 'x64', or None on error."""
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
            return None
    except Exception:
        return None


def detect_arch(exe_path):
    """Detect if EXE is x86 or x64 from PE header."""
    return detect_pe_arch(exe_path) or "x64"


def validate_deployed_dlls(game_dir, expected_arch):
    """Check all deployed patch DLLs match the expected architecture.
    Returns list of (filename, actual_arch) mismatches."""
    patch_dlls = [
        "winmm.dll", "winmm_o.dll",
        "OnlineFix64.dll", "OnlineFix.dll",
        "StubDRM64.dll", "StubDRM.dll",
        "SteamOverlay64.dll", "SteamOverlay.dll",
        "steam_api.dll", "steam_api_o.dll",
        "steam_api64.dll", "steam_api64_o.dll",
    ]
    mismatches = []
    for name in patch_dlls:
        path = game_dir / name
        if not path.exists():
            continue
        actual = detect_pe_arch(path)
        if actual and actual != expected_arch:
            mismatches.append((name, actual))
    return mismatches


def get_correct_system_winmm(arch):
    """Return the correct system winmm.dll path for the given architecture."""
    if arch == "x64":
        return SYSTEM32 / "winmm.dll"
    else:
        return SYSWOW64 / "winmm.dll"


def find_vcvars(arch="x64"):
    """Find Visual Studio vcvars batch file."""
    bat = "vcvars64.bat" if arch == "x64" else "vcvars32.bat"
    patterns = [
        r"C:\Program Files\Microsoft Visual Studio\{ver}\{ed}\VC\Auxiliary\Build\\" + bat
    ]
    for ver in ["18", "17", "16", "15"]:
        for ed in ["Community", "Professional", "Enterprise", "BuildTools"]:
            path = patterns[0].format(ver=ver, ed=ed)
            if Path(path).exists():
                return path
    return None


def load_config(config_path):
    """Load game configuration from .ini file."""
    import configparser
    cfg = configparser.ConfigParser()
    cfg.read(config_path)

    game = cfg["Game"]
    game_dir = Path(game["GameDir"])
    exe_name = game.get("ExeName", "")
    arch = game.get("Arch", "auto")
    if arch == "auto" and exe_name:
        exe_path = game_dir / exe_name
        if exe_path.exists():
            arch = detect_arch(exe_path)
            print(f"[*] Auto-detected architecture: {arch} ({exe_name})")
        else:
            arch = "x64"
    elif arch == "auto":
        arch = "x64"

    config = {
        "game_name": game.get("Name", "Unknown Game"),
        "game_dir": game_dir,
        "exe_name": exe_name,
        "arch": arch,
        "real_appid": int(game.get("RealAppId", "480")),
        "fake_appid": int(game.get("FakeAppId", "480")),
        "needs_stubdrm": game.getboolean("NeedsStubDRM", False),
        "use_steamapi_proxy": game.getboolean("UseSteamApiProxy", False),
        "oep_rva": int(game.get("OEP_RVA", "0"), 0),
        "text_section_bin": game.get("TextSectionBin", ""),
    }

    # Optional overrides
    if cfg.has_section("Patch"):
        patch = cfg["Patch"]
        config["unlock_dlc"] = patch.getboolean("UnlockAllDLC", False)
        config["extra_protection"] = patch.getboolean("ExtraProtection", False)
        config["emulate_ticket"] = patch.getboolean("EmulateTicket", False)
    else:
        config["unlock_dlc"] = False
        config["extra_protection"] = False
        config["emulate_ticket"] = False

    return config


def create_template_config():
    """Create a template game.ini."""
    template = SCRIPT_DIR / "game_template.ini"
    template.write_text("""\
[Game]
# Display name for this game
Name = My Game

# Full path to the game directory (where the .exe lives)
GameDir = D:\\path\\to\\game

# Game executable name (needed for StubDRM OEP patching)
ExeName = MyGame.exe

# Steam AppIDs
RealAppId = 123456
FakeAppId = 480

# Set to true if the game uses Steamstub DRM (.bind section in EXE)
# You'll need to extract text_section.bin and find OEP_RVA
NeedsStubDRM = false

# Original Entry Point RVA (hex) - only needed if NeedsStubDRM = true
# Find with: dumpbin /headers MyGame.exe | findstr "entry point"
OEP_RVA = 0x1000

# Path to extracted .text section binary - only needed if NeedsStubDRM = true
# Extract from the original unprotected EXE or dump at runtime
TextSectionBin =

[Patch]
UnlockAllDLC = false
ExtraProtection = false
EmulateTicket = false
""")
    print(f"Created template config: {template}")
    print("Edit it with your game's details, then run: python build_all.py --config game.ini")
    return template


def build_dll(script_name, config=None, arch="x64"):
    """Run a build script and return success."""
    script = SCRIPT_DIR / script_name
    if not script.exists():
        print(f"  ERROR: {script_name} not found")
        return False

    cmd = [sys.executable, str(script)]
    if arch == "x86":
        cmd.append("--x86")
    if config:
        import os
        env = os.environ.copy()
        if "real_appid" in config:
            env["ONLINEFIX_REAL_APPID"] = str(config["real_appid"])
            env["ONLINEFIX_FAKE_APPID"] = str(config["fake_appid"])
        if "oep_rva" in config:
            env["STUBDRM_OEP_RVA"] = hex(config["oep_rva"])
    else:
        env = None

    result = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        print(f"  ERROR building {script_name}:")
        print(result.stderr or result.stdout)
        return False
    lines = (result.stdout or "").strip().split("\n")
    for line in lines:
        if line.startswith("[+]") or line.startswith("[*]"):
            print(f"  {line}")
    return True


def build_all(config):
    """Build all DLLs."""
    BUILD_DIR.mkdir(exist_ok=True)
    arch = config.get("arch", "x64")
    suffix = "64" if arch == "x64" else ""
    print(f"=== Building patch for: {config['game_name']} ({arch}) ===\n")

    vcvars = find_vcvars(arch)
    if not vcvars:
        print(f"ERROR: Visual Studio {arch} tools not found.")
        return False

    success = True
    use_proxy = config.get("use_steamapi_proxy", False)

    if use_proxy:
        # Steam API proxy mode: proxy replaces steam_api.dll directly
        steamapi_dll = "steam_api.dll" if arch == "x86" else "steam_api64.dll"
        orig_name = "steam_api_o.dll" if arch == "x86" else "steam_api64_o.dll"
        orig_path = config["game_dir"] / orig_name
        if not orig_path.exists():
            real_path = config["game_dir"] / steamapi_dll
            if real_path.exists():
                print(f"[0] Backing up {steamapi_dll} -> {orig_name}")
                shutil.copy2(real_path, orig_path)
            else:
                print(f"  WARNING: {steamapi_dll} not found in game dir")

        print(f"[1/2] Building steam_api proxy ({arch})...")
        script = SCRIPT_DIR / "build_steamapi_proxy.py"
        cmd = [sys.executable, str(script), "--steamapi", str(orig_path)]
        if arch == "x86":
            cmd.append("--x86")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"  ERROR building steamapi proxy:")
            print(result.stderr or result.stdout)
            success = False
        else:
            for line in (result.stdout or "").strip().split("\n"):
                if line.startswith("[+]") or line.startswith("[*]"):
                    print(f"  {line}")

        print(f"[2/2] Building SteamOverlay{suffix}.dll (overlay placeholder)...")
        if not build_dll("build_overlay.py", arch=arch):
            success = False
    else:
        # Standard winmm proxy mode
        print(f"[1/4] Building winmm.dll (DLL injector, {arch})...")
        if not build_dll("build_winmm_proxy.py", arch=arch):
            success = False

        print(f"[2/4] Building SteamOverlay{suffix}.dll (overlay placeholder)...")
        if not build_dll("build_overlay.py", arch=arch):
            success = False

        print(f"[3/4] Building OnlineFix{suffix}.dll (Steam interceptor, {arch})...")
        if not build_dll("build_onlinefix.py", config, arch=arch):
            success = False

        if config["needs_stubdrm"]:
            print(f"[4/4] Building StubDRM{suffix}.dll (Steamstub bypass, {arch})...")
            if not build_dll("build_stubdrm.py", config, arch=arch):
                success = False
        else:
            print(f"[4/4] StubDRM{suffix}.dll - SKIPPED (game doesn't use Steamstub)")

    if success:
        print(f"\n=== All DLLs built in {BUILD_DIR} ({arch}) ===")
    return success


def deploy(config):
    """Deploy patch files to game directory."""
    game_dir = config["game_dir"]
    if not game_dir.exists():
        print(f"ERROR: Game directory not found: {game_dir}")
        return False

    arch = config.get("arch", "x64")
    suffix = "64" if arch == "x64" else ""
    build_suffix = "_x64" if arch == "x64" else "_x86"
    use_proxy = config.get("use_steamapi_proxy", False)
    print(f"\n=== Deploying patch to {game_dir} ({arch}, {'steamapi proxy' if use_proxy else 'winmm proxy'}) ===\n")

    if use_proxy:
        # Steam API proxy mode
        steamapi_dll = "steam_api.dll" if arch == "x86" else "steam_api64.dll"
        orig_name = "steam_api_o.dll" if arch == "x86" else "steam_api64_o.dll"
        # Backup original steam_api if not done during build
        if not (game_dir / orig_name).exists():
            real_sa = game_dir / steamapi_dll
            if real_sa.exists():
                print(f"  Backing up {steamapi_dll} -> {orig_name}")
                shutil.copy2(real_sa, game_dir / orig_name)

        proxy_built = BUILD_DIR / f"steamapi_proxy{build_suffix}.dll"
        dlls = [
            (proxy_built, steamapi_dll, True),
            (BUILD_DIR / f"SteamOverlay{suffix}.dll", f"SteamOverlay{suffix}.dll", True),
        ]
    else:
        # Standard winmm proxy mode
        backup_winmm = game_dir / "winmm_o.dll"
        real_winmm = get_correct_system_winmm(arch)
        if not backup_winmm.exists():
            print(f"  Backing up system winmm.dll ({arch}) -> winmm_o.dll")
            shutil.copy2(real_winmm, backup_winmm)
        else:
            # Verify existing backup matches expected arch
            backup_arch = detect_pe_arch(backup_winmm)
            if backup_arch and backup_arch != arch:
                print(f"  WARNING: winmm_o.dll is {backup_arch} but game is {arch} - replacing!")
                shutil.copy2(real_winmm, backup_winmm)

        build_winmm = BUILD_DIR / f"winmm{build_suffix}.dll"
        dlls = [
            (build_winmm, "winmm.dll", True),
            (BUILD_DIR / f"SteamOverlay{suffix}.dll", f"SteamOverlay{suffix}.dll", True),
            (BUILD_DIR / f"OnlineFix{suffix}.dll", f"OnlineFix{suffix}.dll", True),
            (BUILD_DIR / f"StubDRM{suffix}.dll", f"StubDRM{suffix}.dll", config["needs_stubdrm"]),
        ]
    for src, deploy_name, needed in dlls:
        if not needed:
            continue
        if not src.exists():
            print(f"  WARNING: {src.name} not found in build/")
            continue
        shutil.copy2(src, game_dir / deploy_name)
        print(f"  {deploy_name} ({src.stat().st_size:,} bytes)")

    # 3. Deploy text_section.bin if needed
    if config["needs_stubdrm"]:
        text_bin_path = config.get("text_section_bin", "")
        if text_bin_path:
            text_bin = Path(text_bin_path)
        else:
            text_bin = BUILD_DIR / "text_section.bin"
        if text_bin.exists():
            shutil.copy2(text_bin, game_dir / "text_section.bin")
            print(f"  text_section.bin ({text_bin.stat().st_size:,} bytes)")
        else:
            print(f"  WARNING: text_section.bin not found!")

    # 4. Create dlllist.txt with arch-correct names
    if use_proxy:
        dll_list = []  # proxy mode: no extra DLLs needed
    else:
        dll_list = [f"SteamOverlay{suffix}.dll", f"OnlineFix{suffix}.dll"]
        if config["needs_stubdrm"]:
            dll_list.append(f"StubDRM{suffix}.dll")
    (game_dir / "dlllist.txt").write_text("\n".join(dll_list) + "\n")
    print(f"  dlllist.txt ({len(dll_list)} DLLs)")

    # 5. Create OnlineFix.ini
    ini_text = f"""\
[Main]
RealAppId={config['real_appid']}
FakeAppId={config['fake_appid']}
#Language=english
BuildId=0
InstallDir=
UnlockAllDLC={'true' if config['unlock_dlc'] else 'false'}

[Misc]
ExtraProtection={'true' if config['extra_protection'] else 'false'}
PhotonIntegration=false
EmulateTicket={'true' if config['emulate_ticket'] else 'false'}

[Interfaces]
Apps=true
User=true
Utils=true
Storage=true
UserStats=true
Friends=true
UGC=true
Inventory=true
AppTicket=true
"""
    (game_dir / "OnlineFix.ini").write_text(ini_text, encoding="ascii")
    print(f"  OnlineFix.ini (RealAppId={config['real_appid']}, FakeAppId={config['fake_appid']})")

    # 6. Create steam_appid.txt
    appid = config["real_appid"] if use_proxy else config["fake_appid"]
    (game_dir / "steam_appid.txt").write_text(str(appid))
    print(f"  steam_appid.txt ({config['fake_appid']})")

    # Clean old patch files
    for f in ["dxgi.dll", "dxgi_o.dll", "dxgi_proxy.log", "steam_proxy.log"]:
        p = game_dir / f
        if p.exists():
            p.unlink()
            print(f"  Removed old: {f}")

    # 7. Post-deploy architecture validation
    print(f"\n  Validating DLL architectures ({arch})...")
    mismatches = validate_deployed_dlls(game_dir, arch)
    if mismatches:
        print(f"  WARNING: Architecture mismatches detected!")
        for name, actual in mismatches:
            print(f"    {name}: {actual} (expected {arch})")
        return False
    else:
        print(f"  All DLLs verified as {arch}")

    print(f"\n=== Patch deployed! Launch: {config.get('exe_name', 'the game EXE')} ===")
    return True


def restore(config):
    """Remove patch and restore originals."""
    game_dir = config["game_dir"]
    print(f"=== Restoring {game_dir} ===\n")

    # Restore original steam_api if proxy was used
    for orig, real in [("steam_api_o.dll", "steam_api.dll"), ("steam_api64_o.dll", "steam_api64.dll")]:
        orig_path = game_dir / orig
        if orig_path.exists():
            print(f"  Restoring {real} from {orig}")
            shutil.copy2(orig_path, game_dir / real)

    patch_files = [
        "winmm.dll", "winmm_o.dll",
        "steam_api_o.dll", "steam_api64_o.dll",
        "OnlineFix64.dll", "OnlineFix.dll",
        "StubDRM64.dll", "StubDRM.dll",
        "SteamOverlay64.dll", "SteamOverlay.dll",
        "OnlineFix.ini", "dlllist.txt",
        "text_section.bin", "steam_appid.txt",
        "winmm_proxy.log", "onlinefix.log", "stubdrm.log", "steamoverlay.log",
        "steamapi_proxy.log",
        "dxgi.dll", "dxgi_o.dll", "dxgi_proxy.log", "steam_proxy.log",
    ]
    for f in patch_files:
        p = game_dir / f
        if p.exists():
            p.unlink()
            print(f"  Removed {f}")

    print("\n=== Game restored to original state ===")


def main():
    parser = argparse.ArgumentParser(description="Universal OnlineFix patch builder")
    parser.add_argument("--config", "-c", default="game.ini",
                        help="Path to game config file (default: game.ini)")
    parser.add_argument("--build-only", "-b", action="store_true",
                        help="Build DLLs only, don't deploy")
    parser.add_argument("--deploy-only", "-d", action="store_true",
                        help="Deploy only, don't rebuild")
    parser.add_argument("--restore", "-r", action="store_true",
                        help="Remove patch, restore originals")
    parser.add_argument("--init", action="store_true",
                        help="Create a template game.ini")
    args = parser.parse_args()

    if args.init:
        create_template_config()
        return

    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = SCRIPT_DIR / config_path
    if not config_path.exists():
        print(f"Config not found: {config_path}")
        print("Run: python build_all.py --init  to create a template")
        sys.exit(1)

    config = load_config(config_path)

    if args.restore:
        restore(config)
        return

    if not args.deploy_only:
        if not build_all(config):
            print("\nBuild failed!")
            sys.exit(1)

    if not args.build_only:
        if not deploy(config):
            print("\nDeploy failed!")
            sys.exit(1)


if __name__ == "__main__":
    main()
