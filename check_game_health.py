#!/usr/bin/env python3
"""Check game install health for OpenOnlineFix deployment.

Scans a game directory and reports:
1. Missing DLLs that the EXE imports (PE import table)
2. Whether steam_api/steam_api64 is present (original or Goldberg)
3. Whether our patch files are deployed and up to date
4. Whether OnlineFix.ini exists and has correct AppID
5. Any .dll.dll files or other corruption signs

Usage:
    python -I check_game_health.py "C:\\Games\\game\\steamapps\\common\\GameName"
    python -I check_game_health.py "C:\\Games\\game\\steamapps\\common\\GameName" --verbose
"""
import argparse
import os
import struct
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
BUILD_DIR = SCRIPT_DIR / "build"


def parse_pe_imports(pe_path):
    """Extract DLL import names from a PE file's import table."""
    imports = []
    try:
        with open(pe_path, "rb") as f:
            # DOS header
            if f.read(2) != b"MZ":
                return imports
            f.seek(0x3C)
            pe_offset = struct.unpack("<I", f.read(4))[0]
            f.seek(pe_offset)
            if f.read(4) != b"PE\x00\x00":
                return imports
            # COFF header
            machine = struct.unpack("<H", f.read(2))[0]
            is_64 = machine == 0x8664
            f.seek(pe_offset + 4 + 16)  # skip to SizeOfOptionalHeader
            opt_size = struct.unpack("<H", f.read(2))[0]
            f.read(2)  # Characteristics

            # Optional header
            opt_start = f.tell()
            magic = struct.unpack("<H", f.read(2))[0]
            is_pe32plus = magic == 0x20B

            # Import directory RVA
            if is_pe32plus:
                f.seek(opt_start + 120)  # offset to import table in PE32+
            else:
                f.seek(opt_start + 104)  # offset to import table in PE32
            import_rva = struct.unpack("<I", f.read(4))[0]
            import_size = struct.unpack("<I", f.read(4))[0]

            if import_rva == 0:
                return imports

            # Read section headers to map RVA to file offset
            f.seek(opt_start + opt_size)
            sections = []
            num_sections_offset = pe_offset + 4 + 2
            f_save = f.tell()
            f.seek(num_sections_offset)
            num_sections = struct.unpack("<H", f.read(2))[0]
            f.seek(f_save)

            for _ in range(num_sections):
                sec_data = f.read(40)
                if len(sec_data) < 40:
                    break
                name = sec_data[:8].rstrip(b"\x00").decode("ascii", errors="replace")
                vsize = struct.unpack("<I", sec_data[8:12])[0]
                vrva = struct.unpack("<I", sec_data[12:16])[0]
                rawsize = struct.unpack("<I", sec_data[16:20])[0]
                rawptr = struct.unpack("<I", sec_data[20:24])[0]
                sections.append((vrva, vsize, rawptr, rawsize))

            def rva_to_offset(rva):
                for vrva, vsize, rawptr, rawsize in sections:
                    if vrva <= rva < vrva + max(vsize, rawsize):
                        return rawptr + (rva - vrva)
                return None

            # Parse import directory
            offset = rva_to_offset(import_rva)
            if offset is None:
                return imports

            while True:
                f.seek(offset)
                entry = f.read(20)
                if len(entry) < 20:
                    break
                name_rva = struct.unpack("<I", entry[12:16])[0]
                if name_rva == 0:
                    break
                name_offset = rva_to_offset(name_rva)
                if name_offset:
                    f.seek(name_offset)
                    dll_name = b""
                    while True:
                        c = f.read(1)
                        if not c or c == b"\x00":
                            break
                        dll_name += c
                    if dll_name:
                        imports.append(dll_name.decode("ascii", errors="replace"))
                offset += 20
    except (OSError, struct.error):
        pass
    return imports


def detect_pe_arch(pe_path):
    """Detect PE architecture (x86 or x64)."""
    try:
        with open(pe_path, "rb") as f:
            if f.read(2) != b"MZ":
                return None
            f.seek(0x3C)
            pe_offset = struct.unpack("<I", f.read(4))[0]
            f.seek(pe_offset + 4)
            machine = struct.unpack("<H", f.read(2))[0]
            if machine == 0x8664:
                return "x64"
            elif machine == 0x14C:
                return "x86"
    except (OSError, struct.error):
        pass
    return None


def count_pe_exports(pe_path):
    """Count named exports in a PE file."""
    try:
        with open(pe_path, "rb") as f:
            if f.read(2) != b"MZ":
                return 0
            f.seek(0x3C)
            pe_offset = struct.unpack("<I", f.read(4))[0]
            f.seek(pe_offset)
            if f.read(4) != b"PE\x00\x00":
                return 0
            f.seek(pe_offset + 4 + 16)
            opt_size = struct.unpack("<H", f.read(2))[0]
            f.read(2)
            opt_start = f.tell()
            magic = struct.unpack("<H", f.read(2))[0]
            if magic == 0x20B:
                f.seek(opt_start + 112)
            else:
                f.seek(opt_start + 96)
            exp_rva = struct.unpack("<I", f.read(4))[0]
            if exp_rva == 0:
                return 0
            # Map RVA to file offset using sections
            f.seek(opt_start + opt_size)
            f_save = f.tell()
            f.seek(pe_offset + 4 + 2)
            num_sections = struct.unpack("<H", f.read(2))[0]
            f.seek(f_save)
            for _ in range(num_sections):
                sec = f.read(40)
                if len(sec) < 40:
                    break
                vrva = struct.unpack("<I", sec[12:16])[0]
                vsize = struct.unpack("<I", sec[8:12])[0]
                rawptr = struct.unpack("<I", sec[20:24])[0]
                rawsize = struct.unpack("<I", sec[16:20])[0]
                if vrva <= exp_rva < vrva + max(vsize, rawsize):
                    exp_off = rawptr + (exp_rva - vrva)
                    f.seek(exp_off + 24)
                    num_names = struct.unpack("<I", f.read(4))[0]
                    return num_names
    except (OSError, struct.error):
        pass
    return 0


def check_game(game_dir, verbose=False):
    gd = Path(game_dir)
    if not gd.is_dir():
        print(f"ERROR: {game_dir} is not a directory")
        return False

    print(f"\n{'='*60}")
    print(f"Game Health Check: {gd.name}")
    print(f"Path: {gd}")
    print(f"{'='*60}")

    issues = []
    warnings = []
    info = []

    # Find main EXE
    exes = [f for f in gd.glob("*.exe") if not f.name.lower().startswith(("unity", "crashpad", "ue4", "uninstall"))]
    if not exes:
        issues.append("No game EXE found")
        print(f"\n[!] CRITICAL: No game EXE found")
        return False

    main_exe = exes[0]
    arch = detect_pe_arch(main_exe)
    info.append(f"Main EXE: {main_exe.name} ({arch or 'unknown'})")

    # 1. Check imports for missing DLLs
    print(f"\n--- Import Check ---")
    imports = parse_pe_imports(main_exe)
    system_dlls = {
        "kernel32.dll", "user32.dll", "gdi32.dll", "advapi32.dll",
        "shell32.dll", "ole32.dll", "oleaut32.dll", "ntdll.dll",
        "msvcrt.dll", "ws2_32.dll", "winmm.dll", "version.dll",
        "comctl32.dll", "comdlg32.dll", "setupapi.dll", "crypt32.dll",
        "dbghelp.dll", "psapi.dll", "iphlpapi.dll", "winhttp.dll",
        "shlwapi.dll", "imm32.dll", "d3d11.dll", "d3d9.dll",
        "dxgi.dll", "xinput1_3.dll", "xinput1_4.dll", "xinput9_1_0.dll",
        "opengl32.dll", "secur32.dll", "wintrust.dll", "mswsock.dll",
        "userenv.dll", "bcrypt.dll", "ncrypt.dll", "dsound.dll",
        "hid.dll", "wtsapi32.dll", "powrprof.dll", "dwmapi.dll",
        "uxtheme.dll", "msi.dll", "mscoree.dll", "kernelbase.dll",
        "dnsapi.dll", "rpcrt4.dll", "cfgmgr32.dll", "netapi32.dll",
        "propsys.dll", "mfplat.dll", "mf.dll", "mfreadwrite.dll",
        "normaliz.dll", "wldap32.dll", "cabinet.dll",
        "api-ms-win-crt-runtime-l1-1-0.dll",
        "api-ms-win-crt-stdio-l1-1-0.dll",
        "api-ms-win-crt-math-l1-1-0.dll",
        "api-ms-win-crt-heap-l1-1-0.dll",
        "api-ms-win-crt-string-l1-1-0.dll",
        "api-ms-win-crt-locale-l1-1-0.dll",
        "api-ms-win-crt-convert-l1-1-0.dll",
        "api-ms-win-crt-time-l1-1-0.dll",
        "api-ms-win-crt-environment-l1-1-0.dll",
        "api-ms-win-crt-filesystem-l1-1-0.dll",
        "api-ms-win-crt-process-l1-1-0.dll",
        "api-ms-win-crt-utility-l1-1-0.dll",
    }
    missing = []
    for dll in imports:
        dll_lower = dll.lower()
        if dll_lower in system_dlls or dll_lower.startswith("api-ms-"):
            continue
        dll_path = gd / dll
        if not dll_path.exists():
            # Check subdirectories
            found = False
            for sub in gd.rglob(dll):
                found = True
                break
            if not found:
                missing.append(dll)
    if missing:
        for m in missing:
            print(f"  [!] MISSING: {m}")
            issues.append(f"Missing DLL: {m}")
    else:
        print(f"  [OK] All {len(imports)} imported DLLs found")
    if verbose:
        print(f"  Imports: {', '.join(imports)}")

    # 2. Steam API check
    print(f"\n--- Steam API ---")
    suffix = "64" if arch == "x64" else ""
    steamapi_name = f"steam_api{suffix}.dll"
    steamapi_path = None
    for sa in gd.rglob(steamapi_name):
        steamapi_path = sa
        break
    if steamapi_path:
        exports = count_pe_exports(steamapi_path)
        is_goldberg = exports > 500
        label = f"Goldberg ({exports} exports)" if is_goldberg else f"Original ({exports} exports)"
        print(f"  [OK] {steamapi_name} found: {label}")
        print(f"       Location: {steamapi_path.relative_to(gd)}")
        info.append(f"Steam API: {label}")
    else:
        print(f"  [!] {steamapi_name} NOT FOUND")
        warnings.append(f"{steamapi_name} not found")

    # 3. Patch files check
    print(f"\n--- Patch Status ---")
    of_name = f"OnlineFix{suffix}.dll"
    patch_files = {
        "winmm.dll": "Proxy DLL",
        "winmm_o.dll": "Real WinMM",
        of_name: "OnlineFix hook DLL",
        "OnlineFix.ini": "Configuration",
        "steam_appid.txt": "AppID file",
        "dlllist.txt": "DLL load list",
    }

    deployed = 0
    for fname, desc in patch_files.items():
        fp = gd / fname
        if fp.exists():
            size = fp.stat().st_size
            # Check if our build is newer
            build_ver = BUILD_DIR / fname if fname != "OnlineFix.ini" else None
            status = "deployed"
            if build_ver and build_ver.exists():
                if build_ver.stat().st_size != size:
                    status = "OUTDATED"
                    warnings.append(f"{fname} size mismatch (deployed: {size}, build: {build_ver.stat().st_size})")
            print(f"  [{'OK' if status == 'deployed' else '!!'}] {fname}: {desc} ({size:,} bytes) [{status}]")
            deployed += 1
        else:
            print(f"  [--] {fname}: not deployed")

    if deployed == 0:
        info.append("Patch: NOT deployed")
    elif deployed == len(patch_files):
        info.append("Patch: fully deployed")
    else:
        info.append(f"Patch: partial ({deployed}/{len(patch_files)} files)")

    # 4. OnlineFix.ini check
    print(f"\n--- Configuration ---")
    ini_path = gd / "OnlineFix.ini"
    if ini_path.exists():
        try:
            ini_content = ini_path.read_text(encoding="ascii")
            for line in ini_content.splitlines():
                line = line.strip()
                if line.startswith("RealAppId="):
                    appid = line.split("=", 1)[1]
                    print(f"  RealAppId={appid}")
                elif line.startswith("FakeAppId="):
                    print(f"  FakeAppId={line.split('=', 1)[1]}")
                elif line.startswith("DelayFakeAppId="):
                    print(f"  DelayFakeAppId={line.split('=', 1)[1]}")
                elif line.startswith("Enabled=") and "Relay" in ini_content[:ini_content.index(line)]:
                    print(f"  Relay Enabled={line.split('=', 1)[1]}")
        except Exception as e:
            warnings.append(f"OnlineFix.ini read error: {e}")
    else:
        print(f"  [--] OnlineFix.ini not found")

    # 5. Corruption check
    print(f"\n--- Corruption Check ---")
    corruption_found = False

    # Check for .dll.dll files
    for f in gd.rglob("*.dll.dll"):
        print(f"  [!] Double extension: {f.relative_to(gd)}")
        issues.append(f"Corrupt file: {f.name}")
        corruption_found = True

    # Check for 0-byte DLLs
    for f in gd.glob("*.dll"):
        if f.stat().st_size == 0:
            print(f"  [!] Empty DLL: {f.name}")
            issues.append(f"Empty DLL: {f.name}")
            corruption_found = True

    # Check for duplicate steam_api
    sa_count = len(list(gd.glob(f"steam_api{suffix}.dll")))
    if sa_count > 1:
        print(f"  [!] Multiple {steamapi_name} in root directory")
        warnings.append(f"Multiple {steamapi_name}")
        corruption_found = True

    if not corruption_found:
        print(f"  [OK] No corruption detected")

    # Additional checks
    print(f"\n--- Additional ---")

    # Check for Unity
    unityplayer = gd / "UnityPlayer.dll"
    if unityplayer.exists():
        try:
            with open(unityplayer, "rb") as uf:
                data = uf.read(min(unityplayer.stat().st_size, 4 * 1024 * 1024))
                for ver in [b"6000.0.", b"2022.", b"2021.", b"2020.", b"2019.", b"5.6."]:
                    idx = data.find(ver)
                    if idx >= 0:
                        end = data.find(b"\x00", idx)
                        version = data[idx:min(end, idx + 30)].decode("ascii", errors="replace")
                        print(f"  Unity version: {version}")
                        break
        except OSError:
            pass

    # Check for Mono
    mono_found = list(gd.rglob("mono-2.0-bdwgc.dll"))
    if mono_found:
        print(f"  Runtime: Mono (MonoBleedingEdge)")
    elif (gd / "GameAssembly.dll").exists():
        print(f"  Runtime: IL2CPP")

    # Check relay DLL
    relay = gd / f"RelayClient{suffix}.dll"
    if relay.exists():
        print(f"  Relay: RelayClient{suffix}.dll present ({relay.stat().st_size:,} bytes)")
    else:
        print(f"  Relay: not deployed")

    # Check logs
    log = gd / "onlinefix.log"
    if log.exists():
        lines = log.read_text(errors="replace").strip().splitlines()
        print(f"  Log: onlinefix.log ({len(lines)} lines)")

    # Summary
    print(f"\n{'='*60}")
    print(f"Summary: {len(issues)} issues, {len(warnings)} warnings")
    for item in info:
        print(f"  {item}")
    if issues:
        print(f"\nIssues:")
        for i in issues:
            print(f"  [!] {i}")
    if warnings:
        print(f"\nWarnings:")
        for w in warnings:
            print(f"  [?] {w}")
    print()

    return len(issues) == 0


def main():
    parser = argparse.ArgumentParser(description="Check game install health")
    parser.add_argument("game_dir", nargs="?", help="Game directory path")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show detailed info")
    parser.add_argument("--all", action="store_true", help="Check all known games")
    args = parser.parse_args()

    if args.all:
        games_root = Path(r"C:\Games")
        if not games_root.exists():
            print(f"Games root not found: {games_root}")
            return
        checked = 0
        ok = 0
        for game_shortname in sorted(games_root.iterdir()):
            if not game_shortname.is_dir():
                continue
            common = game_shortname / "steamapps" / "common"
            if not common.exists():
                continue
            for game_folder in common.iterdir():
                if game_folder.is_dir():
                    exes = list(game_folder.glob("*.exe"))
                    if exes:
                        result = check_game(str(game_folder), args.verbose)
                        checked += 1
                        if result:
                            ok += 1
        print(f"\n{'='*60}")
        print(f"Total: {checked} games checked, {ok} healthy, {checked - ok} with issues")
    elif args.game_dir:
        check_game(args.game_dir, args.verbose)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
