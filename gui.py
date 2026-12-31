"""
OnlineFix Patch Builder - GUI
Builds and deploys the Steam patch system for games.
Supports three modes:
  - Universal Proxy: transparent proxy DLL, forwards to valve DLL (recommended)
  - Hook Mode: hooks real Steam API (needs Steam running)
  - Emulator Mode: full Steam emulation via GBE (no Steam needed, LAN multiplayer)
Auto-detects game architecture, injection method, DRM, and AppID.
"""
import configparser
import json
import os
import re
import shutil
import struct
import subprocess
import time
import sys
import threading
import tkinter as tk
import urllib.request
import urllib.parse
from tkinter import ttk, filedialog, messagebox
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
BUILD_DIR = SCRIPT_DIR / "build"

STEAMLESS_CLI = SCRIPT_DIR / "tools" / "Steamless" / "Steamless.CLI.exe"

# AppID lookup cache — ONLY used for quick AppID resolution (no network needed).
# AppID lookup cache: maps game name -> Steam AppID. Saves a network call.
# This is ONLY for AppID lookup. ALL patching decisions (mode, injection method,
# DelayFakeAppId, DisableLLHooks, etc.) come from scanning the game's files.
# The tool works on ANY game without needing it to be in this list.
APPID_CACHE = {
    "moon sweepers": 5335510, "moonsweepers": 5335510,
    "how to fish": 4001890,
    "stardew valley": 413150,
    "teardown": 1167630,
    "terraria": 105600,
    "valheim": 892970,
    "bread & fred": 1607680, "bread and fred": 1607680,
    "factorio": 427520,
    "defilade": 5246700,
    "bodycam": 2406770,
    "raft": 648800,
    "palworld": 1623730,
    "payday 2": 218620, "payday2": 218620,
    "hearts of iron iv": 394360, "hearts of iron 4": 394360, "hoi4": 394360,
    "project zomboid": 108600,
    "lethal company": 1966720,
    "r.e.p.o": 3241660, "r.e.p.o.": 3241660, "repo": 3241660,
    "ravenswatch": 2071280,
    "gamble with your friends": 2793440,
    "necesse": 1169040,
    "content warning": 2881650,
    "phasmophobia": 739630,
    "peak": 2707030,
    "the forest": 242760, "theforest": 242760,
    "overcooked 2": 728880, "overcooked! 2": 728880,
    "overcooked": 448510, "overcooked 1": 448510,
    "core keeper": 1621690, "corekeeper": 1621690,
    "deep rock galactic": 548430, "deeprockgalactic": 548430, "drg": 548430,
    "risk of rain 2": 632360, "riskofrain2": 632360, "ror2": 632360,
    "barotrauma": 602960,
    "dome keeper": 1637320, "domekeeper": 1637320,
    "grounded": 962130,
    "crawl": 293780,
    "sm64 coop dx": 0, "sm64coopdx": 0,
    "castle crashers": 204360, "castlecrashers": 204360,
    "noita": 881100,
    "satisfactory": 526870,
    "human fall flat": 477160, "human: fall flat": 477160, "humanfallflat": 477160,
    "golf with your friends": 431240, "golfwithyourfriends": 431240,
    "plateup": 1599600, "plateup!": 1599600, "plate up": 1599600,
    "stick fight": 674940, "stick fight the game": 674940, "stick fight: the game": 674940, "stickfight": 674940,
    "rv there yet": 3949040, "rvthereyet": 3949040,
    "meccha chameleon": 4704690, "mecha chameleon": 4704690,
    "cuphead": 268910,
    "moving out 2": 1641700, "movingout2": 1641700,
    "rust": 252490,
    "portal 2": 620, "portal2": 620,
    "rivals of aether": 383980, "rivals of aether 1": 383980,
    "rivals of aether 2": 2217000, "rivalsofaether2": 2217000, "roa2": 2217000,
    "gang beasts": 467530, "gangbeasts": 467530, "gang_beasts": 467530,
    "killing floor 2": 232090, "killingfloor2": 232090, "kf2": 232090,
    "ultimate chicken horse": 386940, "ultimatechickenhorse": 386940, "uch": 386940,
}


def detect_pe_arch(filepath):
    """Detect PE architecture. Returns 'x86', 'x64', or None."""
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
    return detect_pe_arch(exe_path) or "x64"


def detect_pe_imports(filepath):
    """Get list of DLL imports from a PE file. Returns list of lowercase DLL names."""
    try:
        with open(filepath, 'rb') as f:
            if f.read(2) != b'MZ':
                return []
            f.seek(0x3C)
            pe_offset = struct.unpack('<I', f.read(4))[0]
            f.seek(pe_offset)
            if f.read(4) != b'PE\x00\x00':
                return []
        import pefile
        pe = pefile.PE(filepath, fast_load=True)
        pe.parse_data_directories(directories=[1])  # IMAGE_DIRECTORY_ENTRY_IMPORT
        imports = []
        if hasattr(pe, 'DIRECTORY_ENTRY_IMPORT'):
            for entry in pe.DIRECTORY_ENTRY_IMPORT:
                imports.append(entry.dll.decode().lower())
        pe.close()
        return imports
    except Exception:
        return []


def detect_has_bind_section(filepath):
    """Check if PE has .bind section (Steamstub DRM). Returns (has_bind, entry_in_bind, oep_guess)."""
    try:
        with open(filepath, 'rb') as f:
            if f.read(2) != b'MZ':
                return False, False, 0
            f.seek(0x3C)
            pe_off = struct.unpack('<I', f.read(4))[0]
            f.seek(pe_off)
            if f.read(4) != b'PE\x00\x00':
                return False, False, 0
            machine = struct.unpack('<H', f.read(2))[0]
            num_sections = struct.unpack('<H', f.read(2))[0]
            f.seek(pe_off + 24 + 16)  # AddressOfEntryPoint at offset 16 in optional header
            entry_rva = struct.unpack('<I', f.read(4))[0]
            f.seek(pe_off + 20)
            opt_size = struct.unpack('<H', f.read(2))[0]
            sec_start = pe_off + 24 + opt_size
            bind_va = 0
            bind_size = 0
            has_bind = False
            for i in range(num_sections):
                f.seek(sec_start + i * 40)
                name = f.read(8).rstrip(b'\x00').decode('ascii', errors='replace')
                vsize = struct.unpack('<I', f.read(4))[0]
                va = struct.unpack('<I', f.read(4))[0]
                if name == '.bind':
                    has_bind = True
                    bind_va = va
                    bind_size = vsize
            entry_in_bind = has_bind and bind_va <= entry_rva < bind_va + bind_size
            return has_bind, entry_in_bind, entry_rva
    except Exception:
        return False, False, 0


def run_steamless(exe_path):
    """Run Steamless CLI to unpack a Steamstub-protected EXE.
    Returns path to unpacked EXE, or None on failure."""
    if not STEAMLESS_CLI.exists():
        return None
    exe_path = Path(exe_path)
    unpacked = exe_path.parent / f"{exe_path.name}.unpacked.exe"
    if unpacked.exists():
        return str(unpacked)
    try:
        subprocess.run([str(STEAMLESS_CLI), str(exe_path)],
                       capture_output=True, text=True, timeout=120)
        if unpacked.exists():
            return str(unpacked)
    except Exception:
        pass
    return None


def get_oep_from_unpacked(unpacked_path):
    """Read AddressOfEntryPoint from an unpacked EXE (this is the real OEP)."""
    try:
        with open(unpacked_path, 'rb') as f:
            if f.read(2) != b'MZ':
                return None
            f.seek(0x3C)
            pe_off = struct.unpack('<I', f.read(4))[0]
            f.seek(pe_off + 24 + 16)  # OptionalHeader.AddressOfEntryPoint
            oep = struct.unpack('<I', f.read(4))[0]
            return oep
    except Exception:
        return None


def detect_sdk_version(steamapi_path):
    """Scan a steam_api DLL for Steamworks SDK version strings.
    Returns dict with 'sdk_version' (e.g. '1.57'), 'ugc_version' (e.g. 'v021'),
    and 'interfaces' list of detected interface version strings."""
    if not steamapi_path or not Path(steamapi_path).exists():
        return None
    try:
        data = Path(steamapi_path).read_bytes()
    except Exception:
        return None

    result = {"sdk_version": None, "ugc_version": None, "interfaces": []}

    sdk_match = re.search(rb'Steamworks SDK v(\d+\.\d+)', data)
    if sdk_match:
        result["sdk_version"] = sdk_match.group(1).decode()

    ugc_patterns = re.findall(rb'STEAMUGC_INTERFACE_VERSION(\d+)', data)
    if ugc_patterns:
        versions = sorted(set(v.decode() for v in ugc_patterns), key=lambda v: int(v))
        result["ugc_version"] = f"v{versions[-1]}"

    api_ugc = re.findall(rb'SteamAPI_SteamUGC_v(\d+)', data)
    if api_ugc:
        versions = sorted(set(v.decode() for v in api_ugc), key=lambda v: int(v))
        if not result["ugc_version"]:
            result["ugc_version"] = f"v{versions[-1]}"

    iface_patterns = [
        rb'STEAMAPPS_INTERFACE_VERSION(\d+)',
        rb'STEAMFRIENDS_INTERFACE_VERSION(\d+)',
        rb'STEAMUSER_INTERFACE_VERSION(\d+)',
        rb'STEAMMATCHMAKING_INTERFACE_VERSION(\d+)',
        rb'STEAMUTILS_INTERFACE_VERSION(\d+)',
        rb'STEAMNETWORKING_INTERFACE_VERSION(\d+)',
        rb'STEAMREMOTESTORAGE_INTERFACE_VERSION(\d+)',
        rb'STEAMUSERSTATS_INTERFACE_VERSION(\d+)',
    ]
    for pat in iface_patterns:
        matches = re.findall(pat, data)
        if matches:
            name = pat.decode().split('(')[0].replace('\\d+', '').rstrip(')')
            for m in sorted(set(matches)):
                result["interfaces"].append(f"{name}{m.decode()}")

    if not result["sdk_version"] and not result["ugc_version"] and not result["interfaces"]:
        return None
    return result


def find_steamapi_dll(game_dir, arch):
    """Find steam_api64.dll (or steam_api.dll for x86) in game directory or Unity subdirs.
    Returns the path if found, or None. Checks:
      - game_dir/steam_api64.dll
      - game_dir/*_Data/Plugins/x86_64/steam_api64.dll (Unity IL2CPP/Mono)
    """
    steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
    gd = Path(game_dir)
    if not gd.exists():
        return None

    # Direct in game dir
    direct = gd / steamapi
    if direct.exists():
        return direct

    # Unity: *_Data/Plugins/x86_64/ (or x86/) — newer Unity
    # Also *_Data/Plugins/ directly — older Unity games
    plugin_subdir = "x86_64" if arch == "x64" else "x86"
    for d in gd.iterdir():
        if d.is_dir() and d.name.endswith("_Data"):
            unity_path = d / "Plugins" / plugin_subdir / steamapi
            if unity_path.exists():
                return unity_path
            unity_flat = d / "Plugins" / steamapi
            if unity_flat.exists():
                return unity_flat

    # UE4: Engine/Binaries/ThirdParty/Steamworks/*/Win64/
    for root, dirs, files in os.walk(str(gd)):
        rel = os.path.relpath(root, str(gd)).replace("\\", "/").lower()
        if "engine/binaries/thirdparty/steamworks" in rel:
            for f in files:
                if f.lower() == steamapi.lower():
                    return Path(root) / f

    return None


def find_reference_patch(game_dir):
    """Find reference OnlineFix patch files for a game.
    Looks in other-ofme-games/<foldername>/ relative to this script.
    Returns the reference directory path if found, or None.
    """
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


def detect_goldberg(steamapi_path):
    """Check if a steam_api DLL is Goldberg by file size (>2MB = Goldberg, <500KB = real Valve).
    Export count is unreliable: real Valve has 690-1096 exports depending on version."""
    if not steamapi_path or not Path(steamapi_path).exists():
        return False, 0
    try:
        file_size = Path(steamapi_path).stat().st_size
        with open(steamapi_path, 'rb') as f:
            if f.read(2) != b'MZ':
                return False, 0
            f.seek(0x3C)
            pe_off = struct.unpack('<I', f.read(4))[0]
            f.seek(pe_off)
            if f.read(4) != b'PE\x00\x00':
                return False, 0
            f.seek(pe_off + 24)
            magic = struct.unpack('<H', f.read(2))[0]
            if magic == 0x20b:
                f.seek(pe_off + 24 + 112)
            else:
                f.seek(pe_off + 24 + 96)
            exp_rva = struct.unpack('<I', f.read(4))[0]
            num_names = 0
            if exp_rva != 0:
                num_sec = struct.unpack('<H', (f.seek(pe_off + 6), f.read(2))[1])[0]
                opt_sz = struct.unpack('<H', (f.seek(pe_off + 20), f.read(2))[1])[0]
                sec_start = pe_off + 24 + opt_sz
                for i in range(num_sec):
                    f.seek(sec_start + i * 40 + 8)
                    vs, va, rs, ro = struct.unpack('<IIII', f.read(16))
                    if va <= exp_rva < va + max(vs, rs):
                        f.seek(ro + (exp_rva - va) + 20)
                        num_names = struct.unpack('<I', f.read(4))[0]
                        break
            is_goldberg = file_size > 2 * 1024 * 1024
            return is_goldberg, num_names
    except Exception:
        return False, 0


def detect_il2cpp(game_dir):
    """Check if game uses IL2CPP (GameAssembly.dll present, no Managed/ folder with assemblies)."""
    gd = Path(game_dir)
    if (gd / "GameAssembly.dll").exists():
        return True
    for d in gd.iterdir():
        if d.is_dir() and d.name.endswith("_Data"):
            if (d / "il2cpp_data").exists():
                return True
    return False


def detect_java_game(game_dir):
    """Check if game is Java-based (uses steamworks4j or has .jar files with JRE)."""
    gd = Path(game_dir)
    has_jre = any((gd / d).is_dir() for d in ("jre", "jre64", "jre32", "runtime", "java"))
    if has_jre:
        for jar in gd.glob("*.jar"):
            return True
    for root, dirs, files in os.walk(str(gd)):
        for f in files:
            if "steamworks4j" in f.lower():
                return True
        if os.path.relpath(root, str(gd)).count(os.sep) > 2:
            break
    return False


def detect_ue4_shipping_dir(game_dir):
    """Find UE4/UE5 shipping EXE subdirectory (e.g., FSD/Binaries/Win64/).
    Returns (shipping_exe_path, shipping_dir) or (None, None).
    Also detects UE games with small launcher stubs (Satisfactory) by checking
    for Engine/Binaries/ folder structure."""
    gd = Path(game_dir)
    best_exe = None
    best_dir = None
    best_size = 0
    for sub in gd.iterdir():
        if not sub.is_dir() or sub.name.startswith("."):
            continue
        for arch_dir in ("Win64", "Win32"):
            bin_dir = sub / "Binaries" / arch_dir
            if bin_dir.is_dir():
                for exe in bin_dir.glob("*-Shipping.exe"):
                    sz = exe.stat().st_size
                    if sz > best_size:
                        best_exe = exe
                        best_dir = bin_dir
                        best_size = sz
    if best_exe:
        return best_exe, best_dir
    # Fallback: detect UE game by Engine/ folder structure even if shipping exe is small/stub
    engine_dir = gd / "Engine" / "Binaries" / "Win64"
    if engine_dir.is_dir():
        for exe in engine_dir.glob("*-Shipping.exe"):
            return exe, engine_dir
    return None, None


def detect_old_steamapi(steamapi_path):
    """Check if steam_api DLL is an older version (< 250KB, < 750 exports).
    Older versions may not work well with hook mode.
    Also checks the _o.dll backup in case our proxy is already deployed."""
    if not steamapi_path:
        return False
    p = Path(steamapi_path)
    # Check _o.dll backup first (original before proxy deploy)
    backup = p.with_name(p.stem + "_o" + p.suffix)
    check = backup if backup.exists() else p
    if not check.exists():
        return False
    try:
        size = check.stat().st_size
        return size < 250 * 1024
    except Exception:
        return False


def detect_injection_method(exe_path, game_dir):
    """Determine best injection method. Returns dict with method info."""
    imports = detect_pe_imports(exe_path)
    arch = detect_pe_arch(exe_path) or "x64"
    has_bind, entry_in_bind, entry_rva = detect_has_bind_section(exe_path)
    steamapi_dll = "steam_api64.dll" if arch == "x64" else "steam_api.dll"

    imports_lower = [i.lower() for i in imports]
    is_dotnet = "mscoree.dll" in imports_lower
    is_selfcontained_dotnet = detect_dotnet_selfcontained(exe_path)

    steamapi_path = find_steamapi_dll(game_dir, arch)
    steamapi_in_subdir = steamapi_path is not None and steamapi_path.parent != Path(game_dir)

    # Detect Unity Mono games (have *_Data/Managed/ with Steamworks.NET)
    is_unity_mono = False
    game_dir_path = Path(game_dir)
    for d in game_dir_path.iterdir():
        if d.is_dir() and d.name.endswith("_Data"):
            managed = d / "Managed"
            if managed.is_dir():
                steamworks = list(managed.glob("*steamworks*"))
                if steamworks:
                    is_unity_mono = True
                    break

    # Detect Godot games (have .pck files or godot engine DLLs)
    is_godot = any(f.suffix == ".pck" for f in game_dir_path.iterdir() if f.is_file())

    # needs_delay_appid computed after UE4 detection below

    # Detect EOS (Epic Online Services) SDK
    has_eos = False
    eos_sdk_path = None
    for root, dirs, files in os.walk(game_dir):
        for f in files:
            if f.lower() == "eossdk-win64-shipping.dll":
                has_eos = True
                eos_sdk_path = os.path.join(root, f)
                break
            if f.lower() == "eossdk-win64-shipping_o.dll" and not eos_sdk_path:
                has_eos = True
                eos_sdk_path = os.path.join(root, f.replace("_o.dll", ".dll"))
        if has_eos:
            break

    # Detect third-party multiplayer SDKs
    has_playfab = False
    has_photon = False
    has_eac = False
    has_battleye = False
    has_denuvo = False
    has_csteamworks = False
    csteamworks_path = None
    has_system_native = False
    has_facepunch = False
    has_steamworksnet = False
    mono_config_path = None
    ue4_steam_path = None
    third_party_details = []
    for root, dirs, files in os.walk(game_dir):
        for f in files:
            fl = f.lower()
            if fl == "playfab.dll" or fl.startswith("playfabparty"):
                has_playfab = True
            if fl.startswith("photon") and fl.endswith(".dll"):
                has_photon = True
            if fl == "easyanticheat_x64.dll" or fl == "easyanticheat_x86.dll" or fl == "easyanticheat.dll":
                has_eac = True
            if fl == "easyanticheat_eos_setup.exe" or fl == "easyanticheat_setup.exe":
                has_eac = True
            if fl == "beclient_x64.dll" or fl == "beclient.dll":
                has_battleye = True
            if fl == "csteamworks.dll":
                has_csteamworks = True
                csteamworks_path = os.path.join(root, f)
            if fl == "system.native.dll":
                has_system_native = True
            if fl == "facepunch.steamworks.dll" or fl == "facepunch.steamworks.win64.dll":
                has_facepunch = True
            if fl == "steamworksmanaged.dll":
                has_steamworksnet = True
        # Detect Mono config (for libsteam_api dllmap)
        for f in files:
            if f.lower() == "config" and "mono" in root.lower():
                mono_config_path = os.path.join(root, f)
        # Detect UE4 Engine path for steam_api
        rel = os.path.relpath(root, game_dir).replace("\\", "/")
        if "Engine/Binaries/ThirdParty/Steamworks" in rel or "engine/binaries/thirdparty/steamworks" in rel.lower():
            for f in files:
                if f.lower() in ("steam_api64.dll", "steam_api.dll"):
                    ue4_steam_path = os.path.join(root, f)
    if has_playfab:
        third_party_details.append("PlayFab")
    if has_eos:
        third_party_details.append("EOS")
    if has_photon:
        third_party_details.append("Photon")
    if has_eac:
        third_party_details.append("EAC")
    if has_battleye:
        third_party_details.append("BattlEye")
    if has_csteamworks:
        third_party_details.append("CSteamworks")
    if has_facepunch:
        third_party_details.append("Facepunch")

    # Detect Denuvo via PE sections (.arch, themida patterns)
    try:
        import pefile
        pe_obj = pefile.PE(str(exe_path))
        for sect in pe_obj.sections:
            sect_name = sect.Name.decode(errors='replace').rstrip('\x00')
            if sect_name in ('.arch', '.denuvo'):
                has_denuvo = True
                third_party_details.append("Denuvo")
                break
        pe_obj.close()
    except Exception:
        pass

    is_goldberg, goldberg_exports = detect_goldberg(steamapi_path)
    is_il2cpp = detect_il2cpp(game_dir)
    is_java = detect_java_game(game_dir)
    is_old_steamapi = detect_old_steamapi(steamapi_path)
    ue4_shipping_exe, ue4_shipping_dir = detect_ue4_shipping_dir(game_dir)

    # Delay fake AppID: use real AppID during early startup, switch to 480 when steamclient loads
    # Needed for: Godot (always), UE4/UE5 (steam_api loads before our hooks), Unity Mono (some)
    # Safe to enable broadly — worst case it sets real AppID first then switches (no harm)
    needs_delay_appid = is_godot or bool(ue4_shipping_exe) or is_unity_mono

    result = {
        "arch": arch,
        "imports": imports,
        "has_steamstub": has_bind and entry_in_bind,
        "has_bind": has_bind,
        "entry_rva": entry_rva,
        "imports_winmm": "winmm.dll" in imports_lower,
        "imports_dinput8": "dinput8.dll" in imports_lower,
        "imports_version": "version.dll" in imports_lower,
        "imports_steamapi": steamapi_dll.lower() in imports_lower,
        "steamapi_exists": steamapi_path is not None,
        "steamapi_path": str(steamapi_path) if steamapi_path else None,
        "steamapi_in_subdir": steamapi_in_subdir,
        "is_dotnet": is_dotnet,
        "is_selfcontained_dotnet": is_selfcontained_dotnet,
        "is_unity_mono": is_unity_mono,
        "is_il2cpp": is_il2cpp,
        "is_goldberg": is_goldberg,
        "goldberg_exports": goldberg_exports,
        "is_java": is_java,
        "is_old_steamapi": is_old_steamapi,
        "ue4_shipping_exe": str(ue4_shipping_exe) if ue4_shipping_exe else None,
        "ue4_shipping_dir": str(ue4_shipping_dir) if ue4_shipping_dir else None,
        "needs_delay_appid": needs_delay_appid,
        "has_eos": has_eos,
        "eos_sdk_path": eos_sdk_path,
        "has_playfab": has_playfab,
        "has_photon": has_photon,
        "has_eac": has_eac,
        "eac_bypassable": has_eac and (any(Path(game_dir).rglob("*-Win64-Shipping.exe")) or any(Path(game_dir).rglob("*-Win32-Shipping.exe")) or (Path(game_dir) / "EasyAntiCheat" / "Settings.json").exists()),
        "has_battleye": has_battleye,
        "has_denuvo": has_denuvo,
        "has_csteamworks": has_csteamworks,
        "csteamworks_path": csteamworks_path,
        "has_system_native": has_system_native,
        "has_facepunch": has_facepunch,
        "has_steamworksnet": has_steamworksnet,
        "mono_config_path": mono_config_path,
        "ue4_steam_path": ue4_steam_path,
        "third_party": third_party_details,
    }

    has_steam = result["imports_steamapi"] or result["steamapi_exists"]

    # Check for existing original DLL backup (indicates proxy mode was used before)
    original_suffixes = ["_o.dll", ".of"]
    steamapi_base = steamapi_dll.replace(".dll", "")
    has_original_backup = any(
        (Path(game_dir) / f"{steamapi_base}{s}").exists() for s in original_suffixes
    )

    # Java games using steamworks4j: no native steam_api DLL to hook — need proxy
    if is_java and not steamapi_path:
        result["method"] = "proxy"
        result["proxy_dll"] = "winmm"
        result["method_desc"] = f"Steam API Proxy (Java/steamworks4j)"
        result["reason"] = "Java game (steamworks4j) — no native steam_api to hook, deploy proxy DLL"
    elif is_java:
        result["method"] = "proxy"
        result["proxy_dll"] = "winmm"
        result["method_desc"] = f"Steam API Proxy ({steamapi_dll})"
        result["reason"] = "Java game — proxy mode safer than hook mode for JRE"
    elif is_dotnet and not is_selfcontained_dotnet:
        result["method"] = "proxy"
        result["proxy_dll"] = "winmm"
        result["method_desc"] = f"Steam API Proxy ({steamapi_dll})"
        result["reason"] = f".NET game (mscoree.dll) — proxy mode required"
    elif is_old_steamapi and steamapi_path:
        result["method"] = "proxy"
        result["proxy_dll"] = "winmm"
        result["method_desc"] = f"Steam API Proxy ({steamapi_dll})"
        result["reason"] = f"Older steam_api (<250KB) — proxy mode safer for legacy API versions"
    elif has_steam and result["has_steamstub"]:
        result["method"] = "hook"
        result["proxy_dll"] = "winmm"
        result["method_desc"] = "Hook Mode (winmm.dll proxy)"
        result["reason"] = "Game has Steamstub DRM — hook mode + StubDRM64.dll (proven method)"
    elif is_selfcontained_dotnet:
        result["method"] = "hook"
        result["proxy_dll"] = "winmm"
        result["method_desc"] = "Hook Mode (winmm.dll proxy)"
        result["reason"] = "Self-contained .NET app — hook mode works (no mscoree.dll)"
    elif result["imports_winmm"]:
        result["method"] = "hook"
        result["proxy_dll"] = "winmm"
        result["method_desc"] = "Hook Mode (winmm.dll proxy)"
        result["reason"] = "Game imports winmm.dll — hook mode via DLL search order"
    elif result["imports_dinput8"]:
        result["method"] = "hook"
        result["proxy_dll"] = "dinput8"
        result["method_desc"] = "Hook Mode (dinput8.dll proxy)"
        result["reason"] = "Game imports dinput8.dll — hook mode via dinput8 proxy"
    elif result["imports_version"]:
        result["method"] = "hook"
        result["proxy_dll"] = "version"
        result["method_desc"] = "Hook Mode (version.dll proxy)"
        result["reason"] = "Game imports version.dll — hook mode via version proxy"
    elif has_steam:
        result["method"] = "hook"
        result["proxy_dll"] = "winmm"
        result["method_desc"] = "Hook Mode (winmm.dll proxy)"
        result["reason"] = "Hook mode — winmm.dll loaded indirectly by most games"
    else:
        result["method"] = "hook"
        result["proxy_dll"] = "winmm"
        result["method_desc"] = "Hook Mode (winmm.dll proxy)"
        result["reason"] = "Hook mode default"

    return result


def search_steam_appid(query):
    """Search Steam store for a game name, return list of (appid, name) tuples."""
    try:
        encoded = urllib.parse.quote(query)
        url = f"https://store.steampowered.com/api/storesearch/?term={encoded}&l=english&cc=US"
        req = urllib.request.Request(url, headers={"User-Agent": "SteamPatchBuilder/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        items = data.get("items", [])
        matches = []
        for item in items:
            if item.get("type") == "app":
                matches.append((item["id"], item["name"]))
        return matches[:20]
    except Exception:
        return []


def validate_deployed_dlls(game_dir, expected_arch):
    """Check all deployed patch DLLs match expected architecture.
    Returns list of (filename, actual_arch) mismatches."""
    patch_dlls = [
        "winmm.dll", "winmm_o.dll",
        "version.dll", "version_o.dll", "dinput8.dll", "dinput8_o.dll",
        "OnlineFix64.dll", "OnlineFix.dll",
        "StubDRM64.dll", "StubDRM.dll",
        "SteamOverlay64.dll", "SteamOverlay.dll",
        "steam_api.dll", "steam_api_o.dll",
        "steam_api64.dll", "steam_api64_o.dll",
    ]
    mismatches = []
    for name in patch_dlls:
        path = Path(game_dir) / name
        if not path.exists():
            continue
        actual = detect_pe_arch(path)
        if actual and actual != expected_arch:
            mismatches.append((name, actual))
    return mismatches


def detect_dotnet_selfcontained(exe_path):
    """Check if EXE is a self-contained .NET app (no mscoree.dll import but has .NET markers)."""
    try:
        gd = Path(exe_path).parent
        if any(gd.glob("*.runtimeconfig.json")):
            return True
        if (gd / "coreclr.dll").exists() or (gd / "hostfxr.dll").exists():
            return True
    except Exception:
        pass
    return False


def get_hook_dlls(arch="x64"):
    s = "64" if arch == "x64" else ""
    return [
        ("winmm.dll", "build_winmm_proxy.py", "DLL Injector — loads other DLLs via dlllist.txt", True),
        (f"SteamOverlay{s}.dll", "build_overlay.py", "Overlay placeholder marker", True),
        (f"OnlineFix{s}.dll", "build_onlinefix.py", "Steam API interceptor (AppID, ownership hooks)", True),
        (f"RelayClient{s}.dll", "build_relay_client.py", "Relay server client (multiplayer connectivity)", True),
        (f"StubDRM{s}.dll", "build_stubdrm.py", "Steamstub DRM bypass (only for protected games)", False),
    ]


class PatchBuilderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Steam Patch Builder — Hook Mode")
        self.root.geometry("860x780")
        self.root.minsize(700, 600)
        self.root.configure(bg="#1e1e2e")
        self.building = False
        self._detect_gen = 0
        self._unpacked_exe_path = None
        self._steamapi_path = None
        self._reference_patch_dir = None
        self._needs_delay_appid = False

        self._setup_styles()

        main = ttk.Frame(root, padding=12)
        main.pack(fill="both", expand=True)

        mode_frame = ttk.Frame(main)
        mode_frame.pack(fill="x", pady=(0, 8))

        self.mode_var = tk.StringVar(value="universal_proxy")
        ttk.Label(mode_frame, text="Mode:", font=("Segoe UI", 11, "bold")).pack(side="left")

        self.uproxy_rb = tk.Radiobutton(mode_frame, text="Universal Proxy",
                                        variable=self.mode_var, value="universal_proxy",
                                        bg="#1e1e2e", fg="#94e2d5", activebackground="#1e1e2e",
                                        activeforeground="#94e2d5", selectcolor="#313244",
                                        font=("Segoe UI", 10, "bold"), command=self._on_mode_change)
        self.uproxy_rb.pack(side="left", padx=(12, 8))

        self.hook_rb = tk.Radiobutton(mode_frame, text="Hook Mode (real Steam)",
                                       variable=self.mode_var, value="hook",
                                       bg="#1e1e2e", fg="#f9e2af", activebackground="#1e1e2e",
                                       activeforeground="#f9e2af", selectcolor="#313244",
                                       font=("Segoe UI", 10), command=self._on_mode_change)
        self.hook_rb.pack(side="left", padx=(0, 8))

        self.emu_rb = tk.Radiobutton(mode_frame, text="Emulator (LAN)",
                                      variable=self.mode_var, value="emulator",
                                      bg="#1e1e2e", fg="#a6e3a1", activebackground="#1e1e2e",
                                      activeforeground="#a6e3a1", selectcolor="#313244",
                                      font=("Segoe UI", 10), command=self._on_mode_change)
        self.emu_rb.pack(side="left", padx=(0, 8))

        # === Config Section ===
        self.cfg_frame = cfg_frame = ttk.LabelFrame(main, text=" Game Configuration ", padding=10)
        cfg_frame.pack(fill="x", pady=(0, 8))

        row0 = ttk.Frame(cfg_frame)
        row0.pack(fill="x", pady=2)
        ttk.Label(row0, text="Game Name:").pack(side="left")
        self.game_name = tk.StringVar(value="")
        ttk.Entry(row0, textvariable=self.game_name, width=40).pack(side="left", padx=(8, 0))

        row1 = ttk.Frame(cfg_frame)
        row1.pack(fill="x", pady=2)
        ttk.Label(row1, text="Game Directory:").pack(side="left")
        self.game_dir = tk.StringVar()
        ttk.Entry(row1, textvariable=self.game_dir, width=55).pack(side="left", padx=(8, 4), fill="x", expand=True)
        ttk.Button(row1, text="Browse", command=self.browse_dir).pack(side="left")

        row2 = ttk.Frame(cfg_frame)
        row2.pack(fill="x", pady=2)
        ttk.Label(row2, text="Real AppID:").pack(side="left")
        self.real_appid = tk.StringVar(value="")
        ttk.Entry(row2, textvariable=self.real_appid, width=12).pack(side="left", padx=(8, 8))
        ttk.Button(row2, text="Search", command=self._search_appid).pack(side="left", padx=(0, 20))
        ttk.Label(row2, text="Fake AppID:").pack(side="left")
        self.fake_appid = tk.StringVar(value="480")
        ttk.Entry(row2, textvariable=self.fake_appid, width=12).pack(side="left", padx=(8, 20))

        row2b = ttk.Frame(cfg_frame)
        row2b.pack(fill="x", pady=2)
        ttk.Label(row2b, text="Game EXE:").pack(side="left")
        self.exe_name = tk.StringVar(value="")
        ttk.Entry(row2b, textvariable=self.exe_name, width=30).pack(side="left", padx=(8, 12))
        ttk.Label(row2b, text="Arch:").pack(side="left")
        self.arch_var = tk.StringVar(value="x64")
        self.arch_label = ttk.Label(row2b, text="x64", foreground="#89b4fa",
                                     font=("Segoe UI", 10, "bold"))
        self.arch_label.pack(side="left", padx=(4, 12))
        ttk.Button(row2b, text="Detect", command=self._full_detect).pack(side="left")
        self.sdk_version_label = ttk.Label(row2b, text="", foreground="#6c7086",
                                            font=("Segoe UI", 9))
        self.sdk_version_label.pack(side="left", padx=(12, 0))

        # Injection method indicator
        row2c = ttk.Frame(cfg_frame)
        row2c.pack(fill="x", pady=2)
        ttk.Label(row2c, text="Injection:").pack(side="left")
        self.injection_var = tk.StringVar(value="auto")
        self.injection_label = ttk.Label(row2c, text="Hook Mode (winmm.dll)", foreground="#a6e3a1",
                                          font=("Segoe UI", 9, "bold"))
        self.injection_label.pack(side="left", padx=(8, 12))

        row3 = ttk.Frame(cfg_frame)
        row3.pack(fill="x", pady=2)
        self.unlock_dlc = tk.BooleanVar(value=True)
        ttk.Checkbutton(row3, text="Unlock All DLC", variable=self.unlock_dlc).pack(side="left")
        self.needs_stubdrm = tk.BooleanVar(value=False)
        ttk.Checkbutton(row3, text="Needs StubDRM", variable=self.needs_stubdrm).pack(side="left", padx=(20, 0))

        row3b = ttk.Frame(cfg_frame)
        row3b.pack(fill="x", pady=2)
        ttk.Label(row3b, text="OEP RVA (hex):").pack(side="left")
        self.oep_rva = tk.StringVar(value="")
        ttk.Entry(row3b, textvariable=self.oep_rva, width=16).pack(side="left", padx=(8, 0))

        # === Game Info Panel (auto-populates when game dir is set) ===
        self.info_frame = ttk.LabelFrame(main, text=" Game Info ", padding=6)
        self.info_frame.pack(fill="x", pady=(0, 8))
        info_row0 = ttk.Frame(self.info_frame)
        info_row0.pack(fill="x", pady=1)
        self.info_patch_status = ttk.Label(info_row0, text="Patch: —", foreground="#6c7086",
                                            font=("Segoe UI", 9))
        self.info_patch_status.pack(side="left", padx=(0, 16))
        self.info_engine = ttk.Label(info_row0, text="Engine: —", foreground="#6c7086",
                                      font=("Segoe UI", 9))
        self.info_engine.pack(side="left", padx=(0, 16))
        self.info_backup = ttk.Label(info_row0, text="Backup: —", foreground="#6c7086",
                                      font=("Segoe UI", 9))
        self.info_backup.pack(side="left")
        info_row1 = ttk.Frame(self.info_frame)
        info_row1.pack(fill="x", pady=1)
        self.info_workshop = ttk.Label(info_row1, text="Mods: —", foreground="#6c7086",
                                        font=("Segoe UI", 9))
        self.info_workshop.pack(side="left", padx=(0, 16))
        self.info_last_run = ttk.Label(info_row1, text="Last run: —", foreground="#6c7086",
                                        font=("Segoe UI", 9))
        self.info_last_run.pack(side="left")
        self.game_dir.trace_add("write", lambda *_: self.root.after(100, self._refresh_game_info))

        # === Relay Settings ===
        relay_frame = ttk.LabelFrame(main, text=" Relay Server ", padding=6)
        relay_frame.pack(fill="x", pady=(0, 8))
        rrow = ttk.Frame(relay_frame)
        rrow.pack(fill="x", pady=2)
        ttk.Label(rrow, text="Server:").pack(side="left")
        self.relay_server = tk.StringVar(value="127.0.0.1")
        ttk.Entry(rrow, textvariable=self.relay_server, width=20).pack(side="left", padx=(8, 12))
        ttk.Label(rrow, text="Port:").pack(side="left")
        self.relay_port = tk.StringVar(value="1337")
        ttk.Entry(rrow, textvariable=self.relay_port, width=8).pack(side="left", padx=(8, 12))
        self.relay_enabled = tk.BooleanVar(value=True)
        ttk.Checkbutton(rrow, text="Enabled", variable=self.relay_enabled).pack(side="left", padx=(12, 0))

        rrow2 = ttk.Frame(relay_frame)
        rrow2.pack(fill="x", pady=2)
        self._relay_process = None
        self.relay_start_btn = ttk.Button(rrow2, text="Start Server",
                                           command=self._start_relay_server)
        self.relay_start_btn.pack(side="left", padx=(0, 8))
        self.relay_stop_btn = ttk.Button(rrow2, text="Stop Server", state="disabled",
                                          command=self._stop_relay_server)
        self.relay_stop_btn.pack(side="left", padx=(0, 8))
        self.relay_status_label = ttk.Label(rrow2, text="Stopped", foreground="#6c7086",
                                             font=("Segoe UI", 9, "bold"))
        self.relay_status_label.pack(side="left", padx=(8, 0))

        # === Emulator Settings (hidden by default, shown only in emu mode) ===
        self.emu_frame = ttk.LabelFrame(main, text=" Emulator Settings ", padding=10)

        erow0 = ttk.Frame(self.emu_frame)
        erow0.pack(fill="x", pady=2)
        ttk.Label(erow0, text="Persona Name:").pack(side="left")
        self.persona_name = tk.StringVar(value="Player")
        ttk.Entry(erow0, textvariable=self.persona_name, width=24).pack(side="left", padx=(8, 20))
        ttk.Label(erow0, text="Language:").pack(side="left")
        self.language = tk.StringVar(value="english")
        ttk.Entry(erow0, textvariable=self.language, width=14).pack(side="left", padx=(8, 0))

        erow1 = ttk.Frame(self.emu_frame)
        erow1.pack(fill="x", pady=2)
        ttk.Label(erow1, text="SteamID:").pack(side="left")
        self.steam_id = tk.StringVar(value="76561198000000001")
        ttk.Entry(erow1, textvariable=self.steam_id, width=24).pack(side="left", padx=(8, 20))
        ttk.Label(erow1, text="Listen Port:").pack(side="left")
        self.listen_port = tk.StringVar(value="47584")
        ttk.Entry(erow1, textvariable=self.listen_port, width=10).pack(side="left", padx=(8, 0))

        erow2 = ttk.Frame(self.emu_frame)
        erow2.pack(fill="x", pady=2)
        ttk.Label(erow2, text="Custom Broadcasts (IPs):").pack(side="left")
        self.custom_broadcasts = tk.StringVar(value="")
        ttk.Entry(erow2, textvariable=self.custom_broadcasts, width=40).pack(side="left", padx=(8, 0))

        erow3 = ttk.Frame(self.emu_frame)
        erow3.pack(fill="x", pady=2)
        self.disable_overlay = tk.BooleanVar(value=False)
        ttk.Checkbutton(erow3, text="Disable Overlay", variable=self.disable_overlay).pack(side="left")
        self.offline_mode = tk.BooleanVar(value=False)
        ttk.Checkbutton(erow3, text="Offline Mode", variable=self.offline_mode).pack(side="left", padx=(20, 0))
        self.disable_networking = tk.BooleanVar(value=False)
        ttk.Checkbutton(erow3, text="Disable Networking", variable=self.disable_networking).pack(side="left", padx=(20, 0))

        # === Universal Proxy Settings (shown only in universal_proxy mode) ===
        self.uproxy_frame = ttk.LabelFrame(main, text=" Universal Proxy Settings ", padding=10)

        uprow0 = ttk.Frame(self.uproxy_frame)
        uprow0.pack(fill="x", pady=2)
        self.up_disable_manual_dispatch = tk.BooleanVar(value=False)
        ttk.Checkbutton(uprow0, text="DisableManualDispatch",
                        variable=self.up_disable_manual_dispatch).pack(side="left")
        self.up_unlock_dlc = tk.BooleanVar(value=True)
        ttk.Checkbutton(uprow0, text="Unlock All DLC",
                        variable=self.up_unlock_dlc).pack(side="left", padx=(20, 0))
        self.up_enable_workshop = tk.BooleanVar(value=False)
        self.up_emulate_ticket = tk.BooleanVar(value=False)
        ttk.Checkbutton(uprow0, text="Emulate Auth Ticket",
                        variable=self.up_emulate_ticket).pack(side="left", padx=(20, 0))

        uprow1 = ttk.Frame(self.uproxy_frame)
        uprow1.pack(fill="x", pady=2)
        self.up_achievements = tk.BooleanVar(value=True)
        ttk.Checkbutton(uprow1, text="Achievement Popups (via Steam overlay)",
                        variable=self.up_achievements).pack(side="left")

        uprow1b = ttk.Frame(self.uproxy_frame)
        uprow1b.pack(fill="x", pady=2)
        self.up_add_to_library = tk.BooleanVar(value=False)
        ttk.Checkbutton(uprow1b, text="Enable Workshop (adds game to Steam Library for mod downloads)",
                        variable=self.up_add_to_library).pack(side="left")
        self.up_relocate_from_steam = tk.BooleanVar(value=False)

        uprow2 = ttk.Frame(self.uproxy_frame)
        uprow2.pack(fill="x", pady=2)
        ttk.Label(uprow2, text="Language:").pack(side="left")
        self.up_language = tk.StringVar(value="english")
        ttk.Entry(uprow2, textvariable=self.up_language, width=14).pack(side="left", padx=(8, 20))
        ttk.Label(uprow2, text="Extra DLLs (dlllist):").pack(side="left")
        self.up_extra_dlls = tk.StringVar(value="")
        ttk.Entry(uprow2, textvariable=self.up_extra_dlls, width=30).pack(side="left", padx=(8, 0))

        # === DLL Selector (hook mode only) ===
        self.dll_frame = ttk.LabelFrame(main, text=" Files to Build ", padding=10)
        self.dll_frame.pack(fill="x", pady=(0, 8))
        self._rebuild_dll_list()

        # === Buttons ===
        btn_frame = ttk.Frame(main)
        btn_frame.pack(fill="x", pady=(0, 8))

        self.auto_btn = ttk.Button(btn_frame, text="Auto Patch", style="Build.TButton",
                                    command=self.start_auto_patch)
        self.auto_btn.pack(side="left", padx=(0, 8))

        self.build_btn = ttk.Button(btn_frame, text="Build", command=self.start_build)
        self.build_btn.pack(side="left", padx=(0, 8))

        self.deploy_btn = ttk.Button(btn_frame, text="Deploy to Game",
                                      style="Deploy.TButton", command=self.start_deploy)
        self.deploy_btn.pack(side="left", padx=(0, 8))

        self.restore_btn = ttk.Button(btn_frame, text="Restore Original",
                                       style="Restore.TButton", command=self.restore)
        self.restore_btn.pack(side="left", padx=(0, 8))

        self.scan_btn = ttk.Button(btn_frame, text="Scan DLLs",
                                    command=self.scan_dlls)
        self.scan_btn.pack(side="left", padx=(0, 8))

        self.launch_btn = ttk.Button(btn_frame, text="Launch",
                                      style="Launch.TButton", command=self.launch_game)
        self.launch_btn.pack(side="left", padx=(0, 8))

        self.batch_patch_btn = ttk.Button(btn_frame, text="Batch Patch",
                                           command=self.batch_patch_games)
        self.batch_patch_btn.pack(side="left")

        cfg_btns = ttk.Frame(btn_frame)
        cfg_btns.pack(side="right")
        ttk.Button(cfg_btns, text="Edit Game INI", command=self._edit_game_config).pack(side="left", padx=2)
        ttk.Button(cfg_btns, text="Save Config", command=self.save_config).pack(side="left", padx=2)
        ttk.Button(cfg_btns, text="Load Config", command=self.load_config).pack(side="left", padx=2)

        # === Workshop Downloader ===
        self.workshop_frame = ttk.LabelFrame(main, text=" Workshop Mod Downloader (SteamCMD) ", padding=8)
        self.workshop_frame.pack(fill="x", pady=(0, 8))

        ws_row0 = ttk.Frame(self.workshop_frame)
        ws_row0.pack(fill="x", pady=2)
        ttk.Label(ws_row0, text="AppID:").pack(side="left")
        self.ws_appid = tk.StringVar(value="")
        ttk.Entry(ws_row0, textvariable=self.ws_appid, width=12).pack(side="left", padx=(8, 12))
        ttk.Label(ws_row0, text="Workshop ID(s):").pack(side="left")
        self.ws_item_ids = tk.StringVar(value="")
        ttk.Entry(ws_row0, textvariable=self.ws_item_ids, width=36).pack(side="left", padx=(8, 8), fill="x", expand=True)

        ws_row1 = ttk.Frame(self.workshop_frame)
        ws_row1.pack(fill="x", pady=2)
        self.ws_anonymous = tk.BooleanVar(value=True)
        ttk.Checkbutton(ws_row1, text="Anonymous (no login needed for most mods)",
                        variable=self.ws_anonymous).pack(side="left")
        ttk.Label(ws_row1, text="  Steam User:").pack(side="left", padx=(12, 0))
        self.ws_username = tk.StringVar(value="")
        self.ws_user_entry = ttk.Entry(ws_row1, textvariable=self.ws_username, width=16, state="disabled")
        self.ws_user_entry.pack(side="left", padx=(8, 0))
        self.ws_anonymous.trace_add("write", self._on_ws_anon_change)

        ws_row2 = ttk.Frame(self.workshop_frame)
        ws_row2.pack(fill="x", pady=(4, 2))
        self.ws_download_btn = ttk.Button(ws_row2, text="Download Mods",
                                           style="Build.TButton", command=self._start_workshop_download)
        self.ws_download_btn.pack(side="left", padx=(0, 8))
        self.ws_paste_btn = ttk.Button(ws_row2, text="Paste URL",
                                        command=self._paste_workshop_url)
        self.ws_paste_btn.pack(side="left", padx=(0, 8))
        self.ws_browse_btn = ttk.Button(ws_row2, text="Browse Mods",
                                         command=self._open_workshop_browser)
        self.ws_browse_btn.pack(side="left", padx=(0, 8))
        self.ws_status = ttk.Label(ws_row2, text="", foreground="#6c7086",
                                    font=("Segoe UI", 9))
        self.ws_status.pack(side="left", fill="x", expand=True)

        # Installed mods sub-section
        ws_mods_frame = ttk.Frame(self.workshop_frame)
        ws_mods_frame.pack(fill="x", pady=(6, 2))
        ttk.Label(ws_mods_frame, text="Installed Mods:", font=("Segoe UI", 9, "bold")).pack(side="left")
        ttk.Button(ws_mods_frame, text="Refresh", command=self._refresh_installed_mods).pack(side="left", padx=(8, 4))
        ttk.Button(ws_mods_frame, text="Open Folder", command=self._open_mods_folder).pack(side="left", padx=(0, 4))
        ttk.Button(ws_mods_frame, text="Delete Selected", command=self._delete_selected_mod).pack(side="left")

        self.mods_tree = ttk.Treeview(self.workshop_frame, columns=("id", "name", "size"),
                                       show="headings", height=4, selectmode="extended")
        self.mods_tree.heading("id", text="Mod ID")
        self.mods_tree.heading("name", text="Name")
        self.mods_tree.heading("size", text="Size")
        self.mods_tree.column("id", width=100, minwidth=80)
        self.mods_tree.column("name", width=300, minwidth=100)
        self.mods_tree.column("size", width=80, minwidth=60, anchor="e")
        self.mods_tree.pack(fill="x", pady=(2, 0))

        # === Progress ===
        prog_frame = ttk.Frame(main)
        prog_frame.pack(fill="x", pady=(0, 4))
        self.status_label = ttk.Label(prog_frame, text="Ready", foreground="#a6e3a1",
                                       font=("Segoe UI", 9, "bold"))
        self.status_label.pack(side="left")
        self.progress = ttk.Progressbar(prog_frame, style="green.Horizontal.TProgressbar",
                                         length=200, mode="determinate")
        self.progress.pack(side="right", fill="x", expand=True, padx=(12, 0))

        # === Log ===
        log_frame = ttk.LabelFrame(main, text=" Build Log ", padding=4)
        log_frame.pack(fill="both", expand=True)

        self.log_text = tk.Text(log_frame, bg="#181825", fg="#cdd6f4",
                                 font=("Cascadia Code", 9), insertbackground="#cdd6f4",
                                 relief="flat", wrap="word", state="disabled",
                                 selectbackground="#45475a")
        scrollbar = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.log_text.pack(fill="both", expand=True)

        self.log_text.tag_configure("ok", foreground="#a6e3a1")
        self.log_text.tag_configure("err", foreground="#f38ba8")
        self.log_text.tag_configure("info", foreground="#89b4fa")
        self.log_text.tag_configure("warn", foreground="#fab387")
        self.log_text.tag_configure("dim", foreground="#6c7086")

        self._on_mode_change()
        self.real_appid.trace_add("write", lambda *_: self.ws_appid.set(self.real_appid.get()))
        self.try_load_default_config()

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", background="#1e1e2e", foreground="#cdd6f4",
                         fieldbackground="#313244", borderwidth=0)
        style.configure("TFrame", background="#1e1e2e")
        style.configure("TLabelframe", background="#1e1e2e", foreground="#89b4fa",
                         borderwidth=1, relief="groove")
        style.configure("TLabelframe.Label", background="#1e1e2e", foreground="#89b4fa",
                         font=("Segoe UI", 10, "bold"))
        style.configure("TLabel", background="#1e1e2e", foreground="#cdd6f4",
                         font=("Segoe UI", 9))
        style.configure("TCheckbutton", background="#1e1e2e", foreground="#cdd6f4",
                         font=("Segoe UI", 9))
        style.configure("TEntry", fieldbackground="#313244", foreground="#cdd6f4",
                         insertcolor="#cdd6f4")
        style.configure("Build.TButton", background="#89b4fa", foreground="#1e1e2e",
                         font=("Segoe UI", 11, "bold"), padding=(20, 8))
        style.map("Build.TButton",
                   background=[("active", "#74c7ec"), ("disabled", "#45475a")],
                   foreground=[("disabled", "#6c7086")])
        style.configure("Deploy.TButton", background="#a6e3a1", foreground="#1e1e2e",
                         font=("Segoe UI", 10, "bold"), padding=(16, 6))
        style.map("Deploy.TButton",
                   background=[("active", "#94e2d5"), ("disabled", "#45475a")],
                   foreground=[("disabled", "#6c7086")])
        style.configure("Restore.TButton", background="#f38ba8", foreground="#1e1e2e",
                         font=("Segoe UI", 10, "bold"), padding=(16, 6))
        style.map("Restore.TButton",
                   background=[("active", "#eba0ac"), ("disabled", "#45475a")],
                   foreground=[("disabled", "#6c7086")])
        style.configure("Launch.TButton", background="#f9e2af", foreground="#1e1e2e",
                         font=("Segoe UI", 10, "bold"), padding=(12, 6))
        style.map("Launch.TButton",
                   background=[("active", "#fab387"), ("disabled", "#45475a")],
                   foreground=[("disabled", "#6c7086")])
        style.configure("green.Horizontal.TProgressbar",
                         troughcolor="#313244", background="#a6e3a1")

    def _on_mode_change(self):
        mode = self.mode_var.get()
        try:
            self.emu_frame.pack_forget()
            self.dll_frame.pack_forget()
            self.uproxy_frame.pack_forget()
            if mode == "emulator":
                self.emu_frame.pack(fill="x", pady=(0, 8), after=self.cfg_frame)
                self.dll_frame.pack(fill="x", pady=(0, 8), after=self.emu_frame)
                self.build_btn.configure(text="Build + Deploy EMU")
                self.scan_btn.configure(text="Scan DLLs", command=self.scan_dlls)
                self.root.title("Steam Patch Builder — Emulator Mode (Goldberg LAN)")
            elif mode == "universal_proxy":
                self.uproxy_frame.pack(fill="x", pady=(0, 8), after=self.cfg_frame)
                self.build_btn.configure(text="Build + Deploy Proxy")
                self.scan_btn.configure(text="Scan All Games", command=self.batch_scan_games)
                self.root.title("OpenOnlineFix — Universal Patch Tool")
            else:
                self.dll_frame.pack(fill="x", pady=(0, 8), after=self.cfg_frame)
                self.build_btn.configure(text="Build")
                self.scan_btn.configure(text="Scan DLLs", command=self.scan_dlls)
                self.root.title("Steam Patch Builder — Hook/Proxy Mode (Real Steam)")
            self._rebuild_dll_list()
        except tk.TclError:
            pass

    def _auto_find_exe(self, game_dir):
        """Auto-find the main game EXE in a directory and set game name."""
        gd = Path(game_dir)
        skip_names = {"unins000.exe", "unitycrashhandler64.exe", "unitycrashhandler32.exe",
                      "crashpad_handler.exe", "dxwebsetup.exe", "vcredist_x64.exe",
                      "vcredist_x86.exe", "dotnetfx40_full_setup.exe",
                      "dotnetfx40_full_x86_x64.exe", "crashreportclient.exe",
                      "epicwebhelper.exe", "ue4prereqsetup_x64.exe"}
        skip_prefixes = ("vc_", "vcredist", "dotnetfx", "dxsetup", "ndp",
                         "windowsdesktop", "launcher-installer")
        skip_suffixes = ("_setup.exe", "_install.exe", "_redist.exe",
                         "bootstrapper.exe")

        def is_skip(name):
            lo = name.lower()
            return (lo in skip_names
                    or any(lo.startswith(p) for p in skip_prefixes)
                    or any(lo.endswith(s) for s in skip_suffixes))

        # 1) Root-level EXEs
        candidates = [e for e in gd.glob("*.exe")
                      if not is_skip(e.name) and e.stat().st_size > 50000]

        # 2) UE4/UE5 pattern: <Game>/Binaries/Win64/<Game>-Win64-Shipping.exe
        for sub in gd.iterdir():
            if not sub.is_dir():
                continue
            for arch_dir in ("Win64", "Win32"):
                bin_dir = sub / "Binaries" / arch_dir
                if bin_dir.is_dir():
                    for e in bin_dir.glob("*-Shipping.exe"):
                        if e.stat().st_size > 500000:
                            candidates.append(e)

        # 3) bin/ subdirectory (Factorio-style: bin/x64/game.exe)
        for bindir in (gd / "bin" / "x64", gd / "bin" / "x86", gd / "bin"):
            if bindir.is_dir():
                for e in bindir.glob("*.exe"):
                    if not is_skip(e.name) and e.stat().st_size > 100000:
                        candidates.append(e)

        if not candidates:
            return
        candidates.sort(key=lambda e: e.stat().st_size, reverse=True)
        best = candidates[0]
        # Store relative path from game_dir so detection finds it
        rel = best.relative_to(gd)
        self.exe_name.set(str(rel) if len(rel.parts) > 1 else best.name)
        folder_name = gd.name
        self.game_name.set(folder_name)
        # Auto-fill AppID from cache
        name_lower = folder_name.lower().replace("_", " ").replace("-", " ")
        cached_appid = APPID_CACHE.get(name_lower)
        if cached_appid and cached_appid > 0:
            self.real_appid.set(str(cached_appid))
        else:
            # Try steam_appid.txt in common subdirs
            appid_found = False
            for sub in [gd] + list(gd.rglob("steam_appid.txt"))[:1]:
                appid_file = sub if sub.name == "steam_appid.txt" else sub / "steam_appid.txt"
                if appid_file.exists():
                    try:
                        appid_val = appid_file.read_text(encoding="utf-8").strip()
                        if appid_val.isdigit() and int(appid_val) > 0:
                            self.real_appid.set(appid_val)
                            appid_found = True
                            break
                    except Exception:
                        pass
            if not appid_found:
                self.real_appid.set("")
        self._unpacked_exe_path = None
        self.oep_rva.set("")
        # Auto-detect if game is already in Steam library (has appmanifest)
        appid = self.real_appid.get().strip()
        if appid:
            self._detect_steam_library(gd, appid)
        # Clear stale build artifacts from previous game
        stale_bin = BUILD_DIR / "text_section.bin"
        if stale_bin.exists():
            try:
                stale_bin.unlink()
            except OSError:
                pass
        self._full_detect(game_dir=game_dir)

    def _detect_steam_library(self, game_dir, appid):
        """Auto-detect if game is in Steam library and enable workshop checkbox if so."""
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")
            steam_path = winreg.QueryValueEx(key, "InstallPath")[0]
            winreg.CloseKey(key)
        except Exception:
            steam_path = r"C:\Program Files (x86)\Steam"
        manifest = Path(steam_path) / "steamapps" / f"appmanifest_{appid}.acf"
        game_in_steamapps = "steamapps" in str(game_dir).lower() and "common" in str(game_dir).lower()
        if manifest.exists() or game_in_steamapps:
            self.up_add_to_library.set(True)
            self.up_enable_workshop.set(True)

    def _full_detect(self, game_dir=None):
        """Full auto-detection: arch, injection method, DRM, imports."""
        if game_dir is None:
            game_dir = self.game_dir.get().strip()
        exe_name = self.exe_name.get().strip()
        if not game_dir or not exe_name:
            messagebox.showinfo("Detect", "Set Game Directory and Game EXE first.")
            return
        exe_path = Path(game_dir) / exe_name
        if not exe_path.exists():
            messagebox.showinfo("Detect", f"EXE not found: {exe_path}")
            return

        self._detect_gen += 1
        gen = self._detect_gen

        self.clear_log()
        self.log(f"Auto-detecting: {exe_name}\n", "info")
        self.log(f"{'=' * 60}\n", "dim")

        threading.Thread(target=self._full_detect_thread,
                         args=(str(exe_path), game_dir, gen), daemon=True).start()

    def _full_detect_thread(self, exe_path, game_dir, gen):
        """Run detection in background to keep UI responsive."""
        try:
            info = detect_injection_method(exe_path, game_dir)
        except Exception as e:
            self.root.after(0, lambda err=str(e): self.log(f"  Detection error: {err}\n", "err"))
            return
        if gen != self._detect_gen:
            return
        self.root.after(0, lambda: self._apply_detection(info, game_dir, gen, exe_path))

    def _apply_detection(self, info, game_dir, gen, exe_path=None):
        """Apply detection results to the UI (runs on main thread)."""
        if gen != self._detect_gen:
            return
        if exe_path is None:
            exe_name = self.exe_name.get().strip()
            exe_path = str(Path(game_dir) / exe_name)
        arch = info["arch"]
        self.arch_var.set(arch)
        self.arch_label.configure(text=arch,
                                   foreground="#f38ba8" if arch == "x86" else "#89b4fa")
        self.log(f"  Architecture: {arch}\n", "ok")
        if info.get("is_dotnet"):
            self.log(f"  Runtime: .NET (managed game)\n", "dim")

        self.injection_var.set(info["method"])
        proxy_dll = info.get("proxy_dll", "winmm")
        if info["method"] == "hook":
            self.injection_label.configure(text=f"Hook Mode ({proxy_dll}.dll)", foreground="#a6e3a1")
        elif info["method"] == "proxy":
            steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
            self.injection_label.configure(text=f"Steam API Proxy ({steamapi})", foreground="#f9e2af")
        self.log(f"  Method: {info['method_desc']}\n", "ok")
        self.log(f"  Reason: {info['reason']}\n", "dim")

        if info["has_steamstub"]:
            self.needs_stubdrm.set(True)
            self.log(f"  Steamstub DRM: YES (.bind section found, entry in .bind)\n", "warn")
            threading.Thread(target=self._auto_steamless_unpack,
                             args=(str(exe_path), gen), daemon=True).start()
        elif info["has_bind"]:
            self.log(f"  .bind section: present but entry not in .bind\n", "dim")
            self.needs_stubdrm.set(False)
            self.oep_rva.set("")
        else:
            self.needs_stubdrm.set(False)
            self.oep_rva.set("")
            self.log(f"  Steamstub DRM: NO\n", "ok")

        # Store detection result for deploy
        self._detection_result = info
        self._steamapi_path = info.get("steamapi_path")
        self._needs_delay_appid = info.get("needs_delay_appid", False)
        # SpoofGetAppID defaults to 1 (spoof to Spacewar). OnlineFix.dll reads from INI.
        self._spoof_getappid = 1

        # Detect SDK version from steam_api DLL
        sdk_path = self._steamapi_path
        if not sdk_path:
            steamapi_name = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
            backup_name = steamapi_name.replace(".dll", "_o.dll")
            gd = Path(game_dir)
            for candidate in [gd / backup_name, gd / steamapi_name]:
                if candidate.exists():
                    sdk_path = str(candidate)
                    break
        sdk_info = detect_sdk_version(sdk_path) if sdk_path else None
        if sdk_info:
            parts = []
            if sdk_info["sdk_version"]:
                parts.append(f"SDK v{sdk_info['sdk_version']}")
            if sdk_info["ugc_version"]:
                parts.append(f"UGC {sdk_info['ugc_version']}")
            sdk_text = " | ".join(parts) if parts else "Unknown SDK"
            self.sdk_version_label.configure(text=f"SDK: {sdk_text}", foreground="#94e2d5")
            self.log(f"  Steamworks {sdk_text}\n", "info")
            if sdk_info["ugc_version"]:
                ver_num = int(sdk_info["ugc_version"].lstrip("v"))
                if 16 <= ver_num <= 21:
                    self.log(f"    UGC {sdk_info['ugc_version']} — supported by proxy (v016-v021)\n", "ok")
                else:
                    self.log(f"    UGC {sdk_info['ugc_version']} — outside proxy range (v016-v021)\n", "warn")
        else:
            self.sdk_version_label.configure(text="", foreground="#6c7086")

        # Show detected third-party SDKs
        third_party = info.get("third_party", [])
        if third_party:
            tp_str = " + ".join(third_party)
            self.log(f"  Third-party: {tp_str}\n", "warn")
            if info.get("has_playfab"):
                self.log(f"    PlayFab: server-side auth may block online multiplayer\n", "dim")
            if info.get("has_eac"):
                if info.get("eac_bypassable"):
                    self.log(f"    EAC: BYPASSABLE — launcher stub will auto-deploy\n", "ok")
                else:
                    self.log(f"    EAC: Easy Anti-Cheat detected — online may not work\n", "dim")
            if info.get("has_battleye"):
                self.log(f"    BattlEye: anti-cheat detected — online may not work\n", "dim")
            if info.get("has_denuvo"):
                self.log(f"    Denuvo: DRM detected — may need additional bypass\n", "dim")
        if info.get("has_eos"):
            self.log(f"  EOS SDK: DETECTED ({Path(info['eos_sdk_path']).name})\n", "warn")
            self.log(f"    EOS proxy will be auto-deployed (DeviceId auth bypass)\n", "info")
        if info.get("is_java"):
            self.log(f"  Java game: DETECTED (steamworks4j/JRE)\n", "warn")
            if not info.get("steamapi_exists"):
                self.log(f"    No native steam_api DLL — proxy DLL will be deployed\n", "info")
            else:
                self.log(f"    Proxy mode recommended (hook mode may crash JRE)\n", "info")
        if info.get("is_old_steamapi"):
            sa_size = Path(info['steamapi_path']).stat().st_size // 1024 if info.get('steamapi_path') else 0
            self.log(f"  Old steam_api: {sa_size}KB (< 250KB) — proxy mode recommended\n", "warn")
        if info.get("ue4_shipping_dir"):
            self.log(f"  UE4/UE5: Shipping EXE at {info['ue4_shipping_dir']}\n", "info")
            self.log(f"    Patch files will be deployed THERE, not root\n", "info")
        if info.get("is_il2cpp"):
            self.log(f"  IL2CPP: YES (GameAssembly.dll — native compiled, no managed DLLs)\n", "warn")
        if info.get("is_goldberg"):
            self.log(f"  Goldberg: DETECTED (>2MB DLL, {info['goldberg_exports']} exports) — proxy mode\n", "info")
        elif info.get("steamapi_exists"):
            steamapi_size = Path(info['steamapi_path']).stat().st_size // 1024 if info.get('steamapi_path') else 0
            self.log(f"  Steam API: Real Valve ({steamapi_size}KB, {info['goldberg_exports']} exports) — full hook mode\n", "ok")
        if self._needs_delay_appid:
            self.log(f"  DelayFakeAppId: real AppID during init, switch to 480 on steamclient load\n", "info")
        if info.get("has_csteamworks"):
            self.log(f"  CSteamworks: DETECTED — OnlineFix hooks CSteamworks.dll exports too\n", "info")
        if info.get("has_facepunch"):
            self.log(f"  Facepunch.Steamworks: DETECTED — libsteam_api dllmap will be configured\n", "info")
        if info.get("has_system_native"):
            self.log(f"  System.Native: DETECTED (Unity 6 / .NET Core) — stub DLL will be deployed\n", "info")
        if info.get("ue4_steam_path"):
            self.log(f"  UE4 Engine path: {info['ue4_steam_path']}\n", "info")
            self.log(f"    Goldberg + config will be deployed to Engine path too\n", "info")
        if info.get("mono_config_path"):
            self.log(f"  Mono config: {info['mono_config_path']}\n", "dim")
        if info.get("steamapi_in_subdir") and self._steamapi_path:
            self.log(f"  steam_api DLL: {self._steamapi_path} (Unity subdirectory)\n", "info")
        elif self._steamapi_path:
            self.log(f"  steam_api DLL: {Path(self._steamapi_path).name}\n", "dim")

        # Check for reference OnlineFix patch
        ref_dir = find_reference_patch(game_dir)
        self._reference_patch_dir = ref_dir
        if ref_dir:
            ref_files = [f.name for f in ref_dir.iterdir() if f.is_file()]
            ref_dirs = [f.name for f in ref_dir.iterdir() if f.is_dir()]
            self.log(f"  Reference patch: {ref_dir.name}/ ({len(ref_files)} files", "info")
            if ref_dirs:
                self.log(f", dirs: {', '.join(ref_dirs)}", "info")
            self.log(f")\n", "info")

            # Check reference dlllist.txt for extra DLLs
            ref_dlllist = ref_dir / "dlllist.txt"
            if ref_dlllist.exists():
                ref_dlls = [l.strip() for l in ref_dlllist.read_text().splitlines() if l.strip()]
                extra = [d for d in ref_dlls if d not in (
                    "SteamOverlay64.dll", "SteamOverlay.dll",
                    "OnlineFix64.dll", "OnlineFix.dll",
                    "StubDRM64.dll", "StubDRM.dll")]
                if extra:
                    self.log(f"  Extra DLLs needed: {', '.join(extra)}\n", "warn")
        else:
            self._reference_patch_dir = None

        self._rebuild_dll_list()

        key_dlls = [d for d in info["imports"] if d.lower() in ("winmm.dll", "version.dll", "steam_api.dll",
                    "steam_api64.dll", "dinput8.dll", "xinput1_3.dll")]
        if key_dlls:
            self.log(f"  Key imports: {', '.join(key_dlls)}\n", "dim")

        self.log(f"  Total imports: {len(info['imports'])} DLLs\n", "dim")

        # Patch plan summary — show what deploy will do based purely on scan results
        self.log(f"\n{'=' * 60}\n", "dim")
        self.log(f"PATCH PLAN (auto-detected from files):\n", "info")
        suffix = "64" if arch == "x64" else ""
        plan_items = []
        if info["method"] == "hook":
            plan_items.append(f"  {proxy_dll}.dll proxy -> loads OnlineFix{suffix}.dll")
        else:
            sa = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
            plan_items.append(f"  {sa} proxy (backup original as {sa.replace('.dll', '_o.dll')})")
        plan_items.append(f"  OnlineFix{suffix}.dll + SteamOverlay{suffix}.dll")
        plan_items.append(f"  RelayClient{suffix}.dll (P2P relay)")
        plan_items.append(f"  OnlineFix.ini + steam_appid.txt (AppID=480 Spacewar)")
        if info.get("has_steamstub"):
            plan_items.append(f"  Steamless EXE unpack (DRM removal)")
        if info.get("has_eos"):
            plan_items.append(f"  EOS proxy (DeviceId auth bypass)")
        if info.get("has_system_native"):
            plan_items.append(f"  System.Native.dll stub (Unity 6 fix)")
        if info.get("has_facepunch") and info.get("mono_config_path"):
            plan_items.append(f"  Mono dllmap: libsteam_api -> steam_api{suffix}.dll")
        if info.get("ue4_steam_path"):
            plan_items.append(f"  UE4: deploy config to Engine/Steamworks path")
        if info.get("is_goldberg"):
            plan_items.append(f"  Goldberg detected: callback hooks only (skip flat API)")
            plan_items.append(f"  steam_settings/ folder for Goldberg config")
        if info.get("needs_delay_appid"):
            plan_items.append(f"  DelayFakeAppId=1 (safe init timing)")
        # Warnings
        if info.get("has_playfab"):
            plan_items.append(f"  WARNING: PlayFab auth — MP may need bypass")
        if info.get("has_photon"):
            plan_items.append(f"  WARNING: Photon auth — MP may need bypass")
        if info.get("has_eac"):
            if info.get("eac_bypassable"):
                plan_items.append(f"  EAC bypass: launcher stub (auto-deployed)")
            else:
                plan_items.append(f"  WARNING: EAC detected — online blocked without bypass")
        for item in plan_items:
            self.log(f"{item}\n", "ok" if not item.strip().startswith("WARNING") else "warn")
        self.log(f"{'=' * 60}\n", "dim")

        game_name = self.game_name.get().strip()
        if game_name:
            cached_appid = APPID_CACHE.get(game_name.lower())
            if cached_appid is not None:
                self.log(f"  Status: Known game (AppID {cached_appid})\n", "info")
            self.log(f"  Searching Steam for \"{game_name}\"...\n", "dim")
            threading.Thread(target=self._auto_appid_search, args=(game_name, gen), daemon=True).start()

        self.log(f"{'=' * 60}\n", "dim")

    def _auto_appid_search(self, game_name, gen=0):
        """Background: auto-search Steam for AppID by game name."""
        # Check local AppID cache first (instant, no network)
        cached_appid = APPID_CACHE.get(game_name.lower())
        if cached_appid and cached_appid > 0:
            if gen == self._detect_gen:
                self.root.after(0, lambda a=cached_appid: (
                    self.real_appid.set(str(a)),
                    self.log(f"  AppID: {a} (from cache)\n", "ok"),
                ))
            return

        results = search_steam_appid(game_name)
        if gen != self._detect_gen:
            return
        if results:
            best = None
            for appid, name in results:
                if name.lower() == game_name.lower():
                    best = (appid, name)
                    break
            if not best:
                best = results[0]
            appid, name = best
            self.root.after(0, lambda a=appid, n=name: (
                self.real_appid.set(str(a)),
                self.log(f"  AppID: {a} ({n})\n", "ok"),
            ) if gen == self._detect_gen else None)
        else:
            self.root.after(0, lambda: self.log(f"  AppID: not found on Steam\n", "warn") if gen == self._detect_gen else None)

    def _auto_steamless_unpack(self, exe_path, gen=0):
        """Background: auto-unpack EXE with Steamless and detect OEP."""
        if not STEAMLESS_CLI.exists():
            self.root.after(0, lambda: self.log(
                "  Steamless: NOT FOUND (OEP must be set manually)\n", "warn") if gen == self._detect_gen else None)
            return

        self.root.after(0, lambda: self.log(
            f"  Steamless: unpacking {Path(exe_path).name}...\n", "dim") if gen == self._detect_gen else None)

        unpacked = run_steamless(exe_path)
        if gen != self._detect_gen:
            return
        if not unpacked:
            self.root.after(0, lambda: self.log(
                "  Steamless: FAILED to unpack (OEP must be set manually)\n", "warn"))
            return

        oep = get_oep_from_unpacked(unpacked)
        if oep is None:
            self.root.after(0, lambda: self.log(
                "  Steamless: unpacked but could not read OEP\n", "warn"))
            return

        if gen == self._detect_gen:
            self.root.after(0, lambda o=oep, u=unpacked: self._apply_steamless_result(o, u))

    def _apply_steamless_result(self, oep, unpacked_path):
        """Apply Steamless unpack results to GUI state."""
        self.oep_rva.set(f"0x{oep:X}")
        self._unpacked_exe_path = unpacked_path
        self.log(f"  Steamless: OK! OEP = 0x{oep:X}\n", "ok")
        self.log(f"  Unpacked: {unpacked_path}\n", "dim")

    def _search_appid(self):
        """Open AppID search dialog."""
        query = self.game_name.get().strip()
        if not query:
            messagebox.showinfo("Search AppID", "Enter a game name first.")
            return

        # Create search dialog
        dlg = tk.Toplevel(self.root)
        dlg.title("Search Steam AppID")
        dlg.geometry("500x400")
        dlg.configure(bg="#1e1e2e")
        dlg.transient(self.root)
        dlg.grab_set()

        # Search bar
        top = ttk.Frame(dlg)
        top.pack(fill="x", padx=10, pady=8)
        ttk.Label(top, text="Search:").pack(side="left")
        search_var = tk.StringVar(value=query)
        search_entry = ttk.Entry(top, textvariable=search_var, width=30)
        search_entry.pack(side="left", padx=(8, 8))

        status = ttk.Label(dlg, text="Searching...", foreground="#89b4fa")
        status.pack(padx=10, anchor="w")

        # Results list
        list_frame = ttk.Frame(dlg)
        list_frame.pack(fill="both", expand=True, padx=10, pady=4)
        listbox = tk.Listbox(list_frame, bg="#313244", fg="#cdd6f4",
                              font=("Cascadia Code", 9), selectbackground="#45475a",
                              relief="flat")
        scrollbar = ttk.Scrollbar(list_frame, command=listbox.yview)
        listbox.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        listbox.pack(fill="both", expand=True)

        results = []

        def do_search():
            nonlocal results
            q = search_var.get().strip()
            if not q:
                return
            status.configure(text="Searching...")
            listbox.delete(0, "end")

            def _search():
                nonlocal results
                results = search_steam_appid(q)
                dlg.after(0, _update)

            def _update():
                listbox.delete(0, "end")
                if results:
                    for appid, name in results:
                        listbox.insert("end", f"{appid:>10}  {name}")
                    status.configure(text=f"Found {len(results)} results")
                else:
                    status.configure(text="No results found")

            threading.Thread(target=_search, daemon=True).start()

        def select_result(event=None):
            sel = listbox.curselection()
            if sel and results:
                appid, name = results[sel[0]]
                self.real_appid.set(str(appid))
                self.game_name.set(name)
                self.log(f"Selected AppID: {appid} ({name})\n", "ok")
                dlg.destroy()

        search_btn = ttk.Button(top, text="Search", command=do_search)
        search_btn.pack(side="left")
        listbox.bind("<Double-1>", select_result)

        btn_frame = ttk.Frame(dlg)
        btn_frame.pack(fill="x", padx=10, pady=8)
        ttk.Button(btn_frame, text="Select", command=select_result).pack(side="left", padx=(0, 8))
        ttk.Button(btn_frame, text="Cancel", command=dlg.destroy).pack(side="left")

        # Auto-search on open
        do_search()

    def _rebuild_dll_list(self):
        try:
            for w in self.dll_frame.winfo_children():
                w.destroy()
        except tk.TclError:
            return
        arch = self.arch_var.get()
        method = self.injection_var.get()
        has_drm = self.needs_stubdrm.get()
        gui_mode = self.mode_var.get()
        self.dll_vars = {}

        suffix = "64" if arch == "x64" else ""
        steamapi = f"steam_api{suffix}.dll"

        # Determine which proxy DLL to use for hook mode
        detection = getattr(self, '_detection_result', None)
        proxy_dll_name = "winmm"
        if detection:
            proxy_dll_name = detection.get("proxy_dll", "winmm")
        proxy_dll_file = f"{proxy_dll_name}.dll"
        proxy_script = f"build_{proxy_dll_name}_proxy.py"

        # All DLLs always shown, with mode tag and auto-check based on detection
        # (name, script, description, mode_tag, checked)
        items = [
            # Hook mode DLLs
            (proxy_dll_file, proxy_script,
             "DLL Injector — loads other DLLs via dlllist.txt",
             "HOOK", method == "hook"),
            # Proxy mode DLL
            (steamapi, "build_steamapi_proxy.py",
             f"Steam API proxy (replaces {steamapi})",
             "PROXY", method == "proxy"),
            # Shared DLLs (used by both modes)
            (f"SteamOverlay{suffix}.dll", "build_overlay.py",
             "Overlay placeholder marker",
             "BOTH", gui_mode != "emulator"),
            (f"OnlineFix{suffix}.dll", "build_onlinefix.py",
             "Steam API interceptor (AppID, ownership hooks)",
             "BOTH", gui_mode != "emulator"),
            (f"RelayClient{suffix}.dll", "build_relay_client.py",
             "Relay server client (multiplayer connectivity)",
             "BOTH", gui_mode != "emulator"),
            (f"StubDRM{suffix}.dll", "build_stubdrm.py",
             "Steamstub DRM bypass (only for protected games)",
             "BOTH", has_drm),
        ]

        if gui_mode == "emulator":
            mode_label = f"Emulator — {arch}"
        elif method == "proxy":
            mode_label = f"Proxy — {arch}"
        else:
            mode_label = f"Hook — {arch}"
        self.dll_frame.configure(text=f" Files to Build — {mode_label} ")

        # Mode tag colors
        tag_colors = {"HOOK": "#89b4fa", "PROXY": "#f9e2af", "BOTH": "#a6adc8"}

        for name, script, desc, mode_tag, checked in items:
            row = ttk.Frame(self.dll_frame)
            row.pack(fill="x", pady=1)
            var = tk.BooleanVar(value=checked)
            self.dll_vars[name] = (var, script)
            ttk.Checkbutton(row, text=name, variable=var, width=22).pack(side="left")
            tag_col = tag_colors.get(mode_tag, "#a6adc8")
            tk.Label(row, text=f"[{mode_tag}]", fg=tag_col, bg="#1e1e2e",
                     font=("Segoe UI", 7, "bold"), width=6).pack(side="left", padx=(2, 4))
            ttk.Label(row, text=desc, foreground="#a6adc8", font=("Segoe UI", 8)).pack(side="left")

    def try_load_default_config(self):
        ini = SCRIPT_DIR / "game.ini"
        if ini.exists():
            self._load_config_file(ini)
            self.log(f"Loaded config: {ini.name}\n", "dim")

    # ── Workshop Downloader ──────────────────────────────────────────

    def _on_ws_anon_change(self, *_):
        state = "disabled" if self.ws_anonymous.get() else "normal"
        self.ws_user_entry.configure(state=state)

    def _paste_workshop_url(self):
        try:
            clip = self.root.clipboard_get()
        except tk.TclError:
            return
        import re
        m = re.search(r'[?&]id=(\d+)', clip)
        if m:
            wid = m.group(1)
            cur = self.ws_item_ids.get().strip()
            if cur:
                self.ws_item_ids.set(f"{cur}, {wid}")
            else:
                self.ws_item_ids.set(wid)
            self.log(f"[Workshop] Pasted ID: {wid}\n", "info")
        else:
            self.log("[Workshop] No workshop ID found in clipboard\n", "warn")

    def _find_steamcmd(self):
        candidates = [
            Path("C:/steamcmd/steamcmd.exe"),
            Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Steam" / "steamcmd.exe",
            SCRIPT_DIR / "tools" / "steamcmd" / "steamcmd.exe",
        ]
        for p in candidates:
            if p.exists():
                return p
        return None

    def _install_steamcmd(self):
        dest = Path("C:/steamcmd")
        dest.mkdir(parents=True, exist_ok=True)
        url = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip"
        zip_path = dest / "steamcmd.zip"
        self.log("[Workshop] Downloading SteamCMD...\n", "info")
        try:
            urllib.request.urlretrieve(url, zip_path)
            import zipfile
            with zipfile.ZipFile(zip_path, 'r') as z:
                z.extractall(dest)
            self.log("[Workshop] SteamCMD installed\n", "ok")
            # Run once to update
            self.log("[Workshop] Updating SteamCMD (first run)...\n", "info")
            subprocess.run([str(dest / "steamcmd.exe"), "+quit"],
                           capture_output=True, timeout=120)
            return dest / "steamcmd.exe"
        except Exception as e:
            self.log(f"[Workshop] Failed to install SteamCMD: {e}\n", "err")
            return None

    def _start_workshop_download(self):
        appid = self.ws_appid.get().strip() or self.real_appid.get().strip()
        if not appid:
            self.log("[Workshop] Need an AppID\n", "err")
            return
        raw_ids = self.ws_item_ids.get().strip()
        if not raw_ids:
            self.log("[Workshop] Enter workshop item ID(s) or paste URL(s)\n", "err")
            return
        import re
        item_ids = re.findall(r'\d+', raw_ids)
        if not item_ids:
            self.log("[Workshop] No valid item IDs found\n", "err")
            return
        self.ws_download_btn.configure(state="disabled")
        self.ws_status.configure(text="Downloading...", foreground="#f9e2af")
        threading.Thread(target=self._workshop_download_thread,
                         args=(appid, item_ids), daemon=True).start()

    def _workshop_download_thread(self, appid, item_ids):
        try:
            steamcmd = self._find_steamcmd()
            if not steamcmd:
                self.root.after(0, self.log, "[Workshop] SteamCMD not found, installing...\n", "info")
                steamcmd = self._install_steamcmd()
                if not steamcmd:
                    self.root.after(0, self.log, "[Workshop] Cannot proceed without SteamCMD\n", "err")
                    return

            login = "+login anonymous" if self.ws_anonymous.get() else f"+login {self.ws_username.get().strip()}"
            download_cmds = []
            for wid in item_ids:
                download_cmds.append(f"+workshop_download_item {appid} {wid}")

            cmd = [str(steamcmd)] + login.split() + download_cmds + ["+quit"]
            self.root.after(0, self.log,
                            f"[Workshop] Downloading {len(item_ids)} item(s) for AppID {appid}...\n", "info")

            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace")
            success_count = 0
            fail_count = 0
            downloaded_paths = []
            for line in proc.stdout:
                line = line.strip()
                if "Success" in line and "Downloaded item" in line:
                    success_count += 1
                    self.root.after(0, self.log, f"  {line}\n", "ok")
                    import re
                    m = re.search(r'to "(.+?)"', line)
                    if m:
                        downloaded_paths.append(m.group(1))
                elif "ERROR" in line or "FAILED" in line or "Failed" in line:
                    fail_count += 1
                    self.root.after(0, self.log, f"  {line}\n", "err")
                elif "Downloading item" in line:
                    self.root.after(0, self.log, f"  {line}\n", "info")
            proc.wait()

            # Copy to Steam's workshop folder
            steam_workshop = Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / \
                              "Steam" / "steamapps" / "workshop" / "content" / appid
            if downloaded_paths:
                steam_workshop.mkdir(parents=True, exist_ok=True)
                import shutil
                for src in downloaded_paths:
                    src_path = Path(src)
                    dst = steam_workshop / src_path.name
                    if src_path.exists():
                        if dst.exists():
                            shutil.rmtree(dst)
                        shutil.copytree(src_path, dst)

            # Also copy to game dir workshop folder if game dir is set
            game_dir = self.game_dir.get().strip()
            if game_dir and downloaded_paths:
                game_workshop = Path(game_dir) / "workshop" / "content" / appid
                game_workshop.mkdir(parents=True, exist_ok=True)
                for src in downloaded_paths:
                    src_path = Path(src)
                    dst = game_workshop / src_path.name
                    if src_path.exists():
                        if dst.exists():
                            shutil.rmtree(dst)
                        shutil.copytree(src_path, dst)

            msg = f"[Workshop] Done: {success_count} downloaded"
            if fail_count:
                msg += f", {fail_count} failed"
            if fail_count and self.ws_anonymous.get():
                msg += " (try unchecking Anonymous for auth-required mods)"
            msg += "\n"
            tag = "ok" if fail_count == 0 else "warn"
            self.root.after(0, self.log, msg, tag)
            self.root.after(0, self.ws_status.configure,
                            {"text": f"{success_count} OK, {fail_count} failed",
                             "foreground": "#a6e3a1" if fail_count == 0 else "#f38ba8"})
        except Exception as e:
            self.root.after(0, self.log, f"[Workshop] Error: {e}\n", "err")
        finally:
            self.root.after(0, self.ws_download_btn.configure, {"state": "normal"})

    def _open_workshop_browser(self):
        """Open a dialog to search and browse Steam Workshop mods by name."""
        appid = self.ws_appid.get().strip() or self.real_appid.get().strip()
        if not appid:
            messagebox.showinfo("Workshop Browser", "Set an AppID first (in Game Configuration or Workshop AppID).")
            return

        dlg = tk.Toplevel(self.root)
        dlg.title(f"Workshop Browser — AppID {appid}")
        dlg.geometry("700x520")
        dlg.configure(bg="#1e1e2e")
        dlg.transient(self.root)

        search_frame = ttk.Frame(dlg)
        search_frame.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Label(search_frame, text="Search:", font=("Segoe UI", 10)).pack(side="left")
        search_var = tk.StringVar()
        search_entry = ttk.Entry(search_frame, textvariable=search_var, width=40)
        search_entry.pack(side="left", padx=(8, 8), fill="x", expand=True)

        status_label = ttk.Label(search_frame, text="", foreground="#6c7086",
                                  font=("Segoe UI", 9))
        status_label.pack(side="right", padx=(8, 0))

        # Results treeview
        tree_frame = ttk.Frame(dlg)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=4)

        columns = ("name", "subscribers", "description")
        tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="extended")
        tree.heading("name", text="Mod Name")
        tree.heading("subscribers", text="Subscribers")
        tree.heading("description", text="Description")
        tree.column("name", width=250, minwidth=150)
        tree.column("subscribers", width=80, minwidth=60, anchor="e")
        tree.column("description", width=350, minwidth=100)

        tree_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=tree_scroll.set)
        tree_scroll.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)

        # Store workshop item data keyed by treeview item id
        ws_items = {}

        def do_search(*_):
            query = search_var.get().strip()
            if not query:
                return
            status_label.configure(text="Searching...", foreground="#f9e2af")
            search_btn.configure(state="disabled")
            threading.Thread(target=_search_thread, args=(query,), daemon=True).start()

        def _search_thread(query):
            try:
                results = self._workshop_search(appid, query)
                dlg.after(0, lambda: _populate_results(results))
            except Exception as e:
                dlg.after(0, lambda err=str(e): status_label.configure(
                    text=f"Error: {err[:60]}", foreground="#f38ba8"))
            finally:
                dlg.after(0, lambda: search_btn.configure(state="normal"))

        def _populate_results(results):
            for item in tree.get_children():
                tree.delete(item)
            ws_items.clear()
            if not results:
                status_label.configure(text="No results", foreground="#6c7086")
                return
            for item in results:
                name = item.get("title", "Unknown")
                subs = item.get("subscriptions", 0)
                if subs >= 1000000:
                    subs_str = f"{subs/1000000:.1f}M"
                elif subs >= 1000:
                    subs_str = f"{subs/1000:.1f}K"
                else:
                    subs_str = str(subs)
                desc = item.get("short_description", item.get("description", ""))[:100]
                desc = desc.replace("\n", " ").replace("\r", "")
                iid = tree.insert("", "end", values=(name, subs_str, desc))
                ws_items[iid] = item
            status_label.configure(text=f"{len(results)} results", foreground="#a6e3a1")

        def download_selected():
            selected = tree.selection()
            if not selected:
                messagebox.showinfo("Workshop", "Select one or more mods first.")
                return
            ids = []
            for iid in selected:
                item = ws_items.get(iid)
                if item:
                    ids.append(str(item.get("publishedfileid", "")))
            if ids:
                self.ws_item_ids.set(", ".join(ids))
                self.log(f"[Workshop] Added {len(ids)} mod(s) to download queue\n", "info")
                dlg.destroy()
                self._start_workshop_download()

        def add_to_queue():
            selected = tree.selection()
            if not selected:
                return
            ids = []
            for iid in selected:
                item = ws_items.get(iid)
                if item:
                    ids.append(str(item.get("publishedfileid", "")))
            if ids:
                cur = self.ws_item_ids.get().strip()
                new_ids = ", ".join(ids)
                if cur:
                    self.ws_item_ids.set(f"{cur}, {new_ids}")
                else:
                    self.ws_item_ids.set(new_ids)
                status_label.configure(text=f"Added {len(ids)} to queue", foreground="#a6e3a1")

        search_btn = ttk.Button(search_frame, text="Search", command=do_search)
        search_btn.pack(side="left")
        search_entry.bind("<Return>", do_search)

        btn_frame = ttk.Frame(dlg)
        btn_frame.pack(fill="x", padx=10, pady=(4, 10))
        ttk.Button(btn_frame, text="Download Selected", style="Build.TButton",
                   command=download_selected).pack(side="left", padx=(0, 8))
        ttk.Button(btn_frame, text="Add to Queue", command=add_to_queue).pack(side="left", padx=(0, 8))
        ttk.Button(btn_frame, text="Close", command=dlg.destroy).pack(side="left")

        search_entry.focus_set()

    def _workshop_search(self, appid, query, count=25):
        """Search Steam Workshop via the public web API. Returns list of item dicts."""
        # Try the Steam Web API (IPublishedFileService/QueryFiles)
        url = "https://api.steampowered.com/IPublishedFileService/QueryFiles/v1/"
        params = {
            "query_type": "1",
            "page": "1",
            "numperpage": str(count),
            "appid": str(appid),
            "search_text": query,
            "return_short_description": "1",
            "return_metadata": "1",
        }
        # Try without API key first (works for some queries)
        query_str = urllib.parse.urlencode(params)
        full_url = f"{url}?{query_str}"
        try:
            req = urllib.request.Request(full_url, headers={"User-Agent": "SteamPatchBuilder/1.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
                items = data.get("response", {}).get("publishedfiledetails", [])
                if items:
                    return items
        except Exception:
            pass

        # Fallback: scrape Steam Workshop search page
        try:
            search_url = f"https://steamcommunity.com/workshop/browse/?appid={appid}&searchtext={urllib.parse.quote(query)}&browsesort=textsearch&section=readytouseitems"
            req = urllib.request.Request(search_url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept-Language": "en-US,en;q=0.9",
            })
            with urllib.request.urlopen(req, timeout=15) as resp:
                html = resp.read().decode("utf-8", errors="replace")

            items = []
            # Extract workshop item IDs and names from the HTML
            item_blocks = re.findall(
                r'id="sharedfile_(\d+)".*?workshopItemTitle[^>]*>([^<]+)<',
                html, re.DOTALL)
            for file_id, title in item_blocks[:count]:
                items.append({
                    "publishedfileid": file_id,
                    "title": title.strip(),
                    "subscriptions": 0,
                    "short_description": "(from Steam Community search)",
                })
            if items:
                return items

            # Simpler regex for workshop items
            ids_found = re.findall(r'href="[^"]*filedetails/\?id=(\d+)"[^>]*>\s*<div[^>]*class="workshopItemTitle[^"]*"[^>]*>([^<]+)', html)
            for file_id, title in ids_found[:count]:
                items.append({
                    "publishedfileid": file_id,
                    "title": title.strip(),
                    "subscriptions": 0,
                    "short_description": "(from Steam Community search)",
                })
            return items
        except Exception:
            return []

    # ── Installed Mods ────────────────────────────────────────────

    def _get_workshop_content_dir(self):
        appid = self.ws_appid.get().strip() or self.real_appid.get().strip()
        if not appid:
            return None, None
        steam_dir = Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / \
                     "Steam" / "steamapps" / "workshop" / "content" / appid
        game_dir = self.game_dir.get().strip()
        game_ws = Path(game_dir) / "workshop" / "content" / appid if game_dir else None
        for d in [steam_dir, game_ws]:
            if d and d.exists():
                return d, appid
        return steam_dir, appid

    def _refresh_installed_mods(self):
        for item in self.mods_tree.get_children():
            self.mods_tree.delete(item)
        ws_dir, appid = self._get_workshop_content_dir()
        if not ws_dir or not ws_dir.exists():
            self.mods_tree.insert("", "end", values=("—", "No mods installed", ""))
            return
        count = 0
        for mod_folder in sorted(ws_dir.iterdir()):
            if not mod_folder.is_dir():
                continue
            mod_id = mod_folder.name
            mod_name = mod_id
            filelist = mod_folder / "filelist.xml"
            if filelist.exists():
                try:
                    text = filelist.read_text(encoding="utf-8", errors="replace")
                    m = re.search(r'<Name>([^<]+)</Name>', text)
                    if m:
                        mod_name = m.group(1)
                except Exception:
                    pass
            total_size = sum(f.stat().st_size for f in mod_folder.rglob("*") if f.is_file())
            if total_size >= 1_000_000:
                size_str = f"{total_size/1_000_000:.1f} MB"
            elif total_size >= 1_000:
                size_str = f"{total_size/1_000:.0f} KB"
            else:
                size_str = f"{total_size} B"
            self.mods_tree.insert("", "end", values=(mod_id, mod_name, size_str))
            count += 1
        if count == 0:
            self.mods_tree.insert("", "end", values=("—", "No mods installed", ""))

    def _open_mods_folder(self):
        ws_dir, appid = self._get_workshop_content_dir()
        if ws_dir and ws_dir.exists():
            os.startfile(str(ws_dir))
        else:
            messagebox.showinfo("Mods", f"Workshop folder not found. Download some mods first.")

    def _delete_selected_mod(self):
        selected = self.mods_tree.selection()
        if not selected:
            messagebox.showinfo("Delete", "Select a mod first.")
            return
        ws_dir, appid = self._get_workshop_content_dir()
        if not ws_dir or not ws_dir.exists():
            return
        names = []
        for iid in selected:
            vals = self.mods_tree.item(iid, "values")
            if vals[0] != "—":
                names.append(vals[0])
        if not names:
            return
        if not messagebox.askyesno("Delete Mods", f"Delete {len(names)} mod(s)?\n{', '.join(names[:5])}"):
            return
        for mod_id in names:
            mod_path = ws_dir / mod_id
            if mod_path.exists():
                shutil.rmtree(mod_path, ignore_errors=True)
                self.log(f"[Workshop] Deleted mod {mod_id}\n", "info")
        self._refresh_installed_mods()

    # ── Game Info Panel ───────────────────────────────────────────

    def _refresh_game_info(self):
        game_dir = self.game_dir.get().strip()
        if not game_dir or not Path(game_dir).exists():
            self.info_patch_status.configure(text="Patch: —", foreground="#6c7086")
            self.info_engine.configure(text="Engine: —", foreground="#6c7086")
            self.info_backup.configure(text="Backup: —", foreground="#6c7086")
            self.info_workshop.configure(text="Mods: —", foreground="#6c7086")
            self.info_last_run.configure(text="Last run: —", foreground="#6c7086")
            return

        gd = Path(game_dir)

        # Patch status
        has_valve64 = any(gd.rglob("steam_api64_valve.dll"))
        has_valve32 = any(gd.rglob("steam_api_valve.dll"))
        has_ini = (gd / "OnlineFix.ini").exists() or any(gd.rglob("OnlineFix.ini"))
        if (has_valve64 or has_valve32) and has_ini:
            self.info_patch_status.configure(text="Patch: PATCHED", foreground="#a6e3a1")
        elif has_valve64 or has_valve32:
            self.info_patch_status.configure(text="Patch: PARTIAL", foreground="#fab387")
        else:
            self.info_patch_status.configure(text="Patch: UNPATCHED", foreground="#f38ba8")

        # Engine detection
        engine = "Native"
        for d in gd.iterdir():
            if d.is_dir() and d.name.endswith("_Data") and (d / "Managed").exists():
                engine = "Unity"
                break
        if engine == "Native":
            for d in gd.rglob("Engine"):
                if d.is_dir() and (d / "Binaries").exists():
                    engine = "UE4/UE5"
                    break
        if engine == "Native":
            if any(gd.rglob("*.pck")):
                engine = "Godot"
        self.info_engine.configure(text=f"Engine: {engine}", foreground="#89b4fa")

        # Backup status
        backup_names = []
        if any(gd.rglob("steam_api64_valve.dll")):
            backup_names.append("steam_api64_valve.dll")
        if any(gd.rglob("steam_api64_o.dll")):
            backup_names.append("steam_api64_o.dll")
        if any(gd.rglob("steam_api_valve.dll")):
            backup_names.append("steam_api_valve.dll")
        if backup_names:
            self.info_backup.configure(text=f"Backup: {', '.join(backup_names)}", foreground="#a6e3a1")
        else:
            self.info_backup.configure(text="Backup: none", foreground="#6c7086")

        # Workshop mods count
        appid = self.real_appid.get().strip()
        mod_count = 0
        if appid:
            steam_ws = Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / \
                        "Steam" / "steamapps" / "workshop" / "content" / appid
            game_ws = gd / "workshop" / "content" / appid
            for ws in [steam_ws, game_ws]:
                if ws.exists():
                    mod_count += sum(1 for d in ws.iterdir() if d.is_dir())
        if mod_count > 0:
            self.info_workshop.configure(text=f"Mods: {mod_count} installed", foreground="#94e2d5")
        else:
            self.info_workshop.configure(text="Mods: none", foreground="#6c7086")

        # Last run (emu.log)
        emu_logs = list(gd.rglob("emu.log"))
        if emu_logs:
            try:
                last_line = ""
                with open(emu_logs[0], "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        if line.strip():
                            last_line = line.strip()
                mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(emu_logs[0].stat().st_mtime))
                self.info_last_run.configure(text=f"Last run: {mtime}", foreground="#94e2d5")
            except Exception:
                self.info_last_run.configure(text="Last run: —", foreground="#6c7086")
        else:
            self.info_last_run.configure(text="Last run: —", foreground="#6c7086")

    # ── Per-Game Config Editor ────────────────────────────────────

    def _edit_game_config(self):
        game_dir = self.game_dir.get().strip()
        if not game_dir or not Path(game_dir).exists():
            messagebox.showinfo("Edit Config", "Set a Game Directory first.")
            return

        gd = Path(game_dir)
        ini_path = None
        for candidate in [gd / "OnlineFix.ini"]:
            if candidate.exists():
                ini_path = candidate
                break
        if not ini_path:
            for found in gd.rglob("OnlineFix.ini"):
                ini_path = found
                break

        if not ini_path:
            messagebox.showinfo("Edit Config", "No OnlineFix.ini found — game is not patched yet.")
            return

        cfg = configparser.ConfigParser()
        cfg.read(str(ini_path), encoding="ascii")

        dlg = tk.Toplevel(self.root)
        dlg.title(f"Edit Config — {gd.name}")
        dlg.geometry("420x380")
        dlg.configure(bg="#1e1e2e")
        dlg.transient(self.root)

        ttk.Label(dlg, text=f"OnlineFix.ini: {ini_path}",
                  foreground="#6c7086", font=("Segoe UI", 8)).pack(padx=10, pady=(10, 4), anchor="w")

        # Read-only AppID info
        info_frame = ttk.Frame(dlg)
        info_frame.pack(fill="x", padx=10, pady=4)
        real_id = cfg.get("Main", "RealAppId", fallback="?")
        fake_id = cfg.get("Main", "FakeAppId", fallback="480")
        ttk.Label(info_frame, text=f"RealAppId: {real_id}",
                  font=("Segoe UI", 10)).pack(side="left", padx=(0, 16))
        ttk.Label(info_frame, text=f"FakeAppId: {fake_id}",
                  foreground="#6c7086", font=("Segoe UI", 10)).pack(side="left")

        # Editable checkboxes
        opts_frame = ttk.LabelFrame(dlg, text=" Options ", padding=8)
        opts_frame.pack(fill="x", padx=10, pady=8)

        ws_var = tk.BooleanVar(value=cfg.getboolean("Misc", "WorkshopSupport", fallback=False))
        ttk.Checkbutton(opts_frame, text="WorkshopSupport", variable=ws_var).pack(anchor="w", pady=2)

        ach_var = tk.BooleanVar(value=cfg.getboolean("Misc", "AchievementPopups", fallback=True))
        ttk.Checkbutton(opts_frame, text="AchievementPopups", variable=ach_var).pack(anchor="w", pady=2)

        emu_var = tk.BooleanVar(value=cfg.getboolean("Misc", "EmulateTicket", fallback=False))
        ttk.Checkbutton(opts_frame, text="EmulateTicket", variable=emu_var).pack(anchor="w", pady=2)

        dmd_var = tk.BooleanVar(value=cfg.getboolean("Misc", "DisableManualDispatch", fallback=False))
        ttk.Checkbutton(opts_frame, text="DisableManualDispatch", variable=dmd_var).pack(anchor="w", pady=2)

        # Extra DLLs
        dll_frame = ttk.Frame(dlg)
        dll_frame.pack(fill="x", padx=10, pady=4)
        ttk.Label(dll_frame, text="Extra DLLs (dlllist.txt):").pack(anchor="w")
        dlllist_path = ini_path.parent / "dlllist.txt"
        dll_text = ""
        if dlllist_path.exists():
            dll_text = dlllist_path.read_text(encoding="utf-8", errors="replace").strip()
        dll_var = tk.StringVar(value=dll_text)
        ttk.Entry(dll_frame, textvariable=dll_var, width=50).pack(fill="x", pady=2)

        btn_frame = ttk.Frame(dlg)
        btn_frame.pack(fill="x", padx=10, pady=(8, 10))

        def save_ini():
            ini_content = f"[Main]\nRealAppId={real_id}\nFakeAppId={fake_id}\n\n[Misc]\n"
            ini_content += f"WorkshopSupport={'1' if ws_var.get() else '0'}\n"
            ini_content += f"AchievementPopups={'1' if ach_var.get() else '0'}\n"
            ini_content += f"EmulateTicket={'1' if emu_var.get() else '0'}\n"
            ini_content += f"DisableManualDispatch={'1' if dmd_var.get() else '0'}\n"
            ini_path.write_text(ini_content, encoding="ascii")
            # Save dlllist
            new_dlls = dll_var.get().strip()
            if new_dlls:
                dlllist_path.write_text(new_dlls + "\n", encoding="utf-8")
            self.log(f"[Config] Saved {ini_path}\n", "ok")
            dlg.destroy()

        def reset_defaults():
            ws_var.set(True)
            ach_var.set(True)
            emu_var.set(False)
            dmd_var.set(False)

        ttk.Button(btn_frame, text="Save", style="Build.TButton", command=save_ini).pack(side="left", padx=(0, 8))
        ttk.Button(btn_frame, text="Reset Defaults", command=reset_defaults).pack(side="left", padx=(0, 8))
        ttk.Button(btn_frame, text="Cancel", command=dlg.destroy).pack(side="left")

    # ── Relay Server ──────────────────────────────────────────────

    def _start_relay_server(self):
        port = self.relay_port.get().strip() or "1337"
        host = self.relay_server.get().strip() or "0.0.0.0"
        relay_script = SCRIPT_DIR / "relay_server.py"
        if not relay_script.exists():
            messagebox.showerror("Relay", "relay_server.py not found in project directory.")
            return
        try:
            self._relay_process = subprocess.Popen(
                [sys.executable, str(relay_script), "--host", host, "--port", port],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace")
            self.relay_start_btn.configure(state="disabled")
            self.relay_stop_btn.configure(state="normal")
            self.relay_status_label.configure(text=f"Running ({host}:{port})", foreground="#a6e3a1")
            self.log(f"[Relay] Server started on {host}:{port}\n", "ok")
            threading.Thread(target=self._relay_log_reader, daemon=True).start()
        except Exception as e:
            self.log(f"[Relay] Failed to start: {e}\n", "err")
            self.relay_status_label.configure(text="Error", foreground="#f38ba8")

    def _stop_relay_server(self):
        if self._relay_process:
            try:
                self._relay_process.terminate()
                self._relay_process.wait(timeout=5)
            except Exception:
                try:
                    self._relay_process.kill()
                except Exception:
                    pass
            self._relay_process = None
        self.relay_start_btn.configure(state="normal")
        self.relay_stop_btn.configure(state="disabled")
        self.relay_status_label.configure(text="Stopped", foreground="#6c7086")
        self.log("[Relay] Server stopped\n", "info")

    def _relay_log_reader(self):
        proc = self._relay_process
        if not proc:
            return
        try:
            for line in proc.stdout:
                if proc != self._relay_process:
                    break
                self.root.after(0, lambda l=line.rstrip(): self.log(f"  [relay] {l}\n", "dim"))
        except Exception:
            pass
        self.root.after(0, lambda: (
            self.relay_start_btn.configure(state="normal"),
            self.relay_stop_btn.configure(state="disabled"),
            self.relay_status_label.configure(text="Stopped", foreground="#6c7086"),
        ))

    # ── End Workshop + Mods + Relay ───────────────────────────────

    def browse_dir(self):
        d = filedialog.askdirectory(title="Select Game Directory")
        if d:
            self.game_dir.set(d)
            self.root.update_idletasks()
            self._auto_find_exe(d)

    def log(self, text, tag=None):
        try:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", text, tag)
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        except tk.TclError:
            pass

    def clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def set_status(self, text, color="#a6e3a1"):
        self.status_label.configure(text=text, foreground=color)

    def set_buttons(self, enabled):
        state = "normal" if enabled else "disabled"
        self.auto_btn.configure(state=state)
        self.build_btn.configure(state=state)
        self.deploy_btn.configure(state=state)
        self.restore_btn.configure(state=state)

    def _save_config_to_file(self, path):
        cfg = configparser.ConfigParser()
        cfg["Game"] = {
            "Name": self.game_name.get(),
            "GameDir": self.game_dir.get(),
            "ExeName": self.exe_name.get(),
            "Arch": self.arch_var.get(),
            "InjectionMethod": self.injection_var.get(),
            "RealAppId": self.real_appid.get(),
            "FakeAppId": self.fake_appid.get(),
            "NeedsStubDRM": str(self.needs_stubdrm.get()).lower(),
            "OEP_RVA": self.oep_rva.get(),
            "TextSectionBin": "",
        }
        cfg["Patch"] = {
            "UnlockAllDLC": str(self.unlock_dlc.get()).lower(),
            "ExtraProtection": "false",
            "EmulateTicket": "false",
        }
        cfg["Relay"] = {
            "Server": self.relay_server.get(),
            "Port": self.relay_port.get(),
            "Enabled": "1" if self.relay_enabled.get() else "0",
        }
        cfg["Emulator"] = {
            "PersonaName": self.persona_name.get(),
            "SteamID": self.steam_id.get(),
            "Language": self.language.get(),
            "ListenPort": self.listen_port.get(),
            "CustomBroadcasts": self.custom_broadcasts.get(),
            "DisableOverlay": str(self.disable_overlay.get()).lower(),
            "OfflineMode": str(self.offline_mode.get()).lower(),
            "DisableNetworking": str(self.disable_networking.get()).lower(),
        }
        with open(path, "w", encoding="ascii") as f:
            cfg.write(f)

    def save_config(self):
        path = filedialog.asksaveasfilename(
            title="Save Config", defaultextension=".ini",
            filetypes=[("INI files", "*.ini")],
            initialdir=str(SCRIPT_DIR), initialfile="game.ini")
        if not path:
            return
        self._save_config_to_file(path)
        self.log(f"Config saved: {path}\n", "ok")

    def load_config(self):
        path = filedialog.askopenfilename(
            title="Load Config", filetypes=[("INI files", "*.ini")],
            initialdir=str(SCRIPT_DIR))
        if not path:
            return
        self._load_config_file(Path(path))
        self.log(f"Config loaded: {path}\n", "ok")

    def _load_config_file(self, path):
        cfg = configparser.ConfigParser()
        cfg.read(path, encoding="ascii")
        if cfg.has_section("Game"):
            g = cfg["Game"]
            self.game_name.set(g.get("Name", ""))
            self.game_dir.set(g.get("GameDir", ""))
            self.exe_name.set(g.get("ExeName", ""))
            arch = g.get("Arch", "x64")
            self.arch_var.set(arch)
            self.arch_label.configure(text=arch,
                                       foreground="#f38ba8" if arch == "x86" else "#89b4fa")
            self.real_appid.set(g.get("RealAppId", "480"))
            self.fake_appid.set(g.get("FakeAppId", "480"))
            self.oep_rva.set(g.get("OEP_RVA", "0x1000"))
            self.needs_stubdrm.set(g.getboolean("NeedsStubDRM", False))
            inj = g.get("InjectionMethod", "hook")
            self.injection_var.set(inj)
            if inj == "proxy":
                steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
                self.injection_label.configure(text=f"Steam API Proxy ({steamapi})", foreground="#f9e2af")
            else:
                self.injection_label.configure(text="Hook Mode (winmm.dll)", foreground="#a6e3a1")
            self._rebuild_dll_list()
        if cfg.has_section("Patch"):
            p = cfg["Patch"]
            self.unlock_dlc.set(p.getboolean("UnlockAllDLC", False))
        if cfg.has_section("Relay"):
            r = cfg["Relay"]
            self.relay_server.set(r.get("Server", "127.0.0.1"))
            self.relay_port.set(r.get("Port", "1337"))
            self.relay_enabled.set(r.get("Enabled", "1") == "1")
        if cfg.has_section("Emulator"):
            e = cfg["Emulator"]
            self.persona_name.set(e.get("PersonaName", "Player"))
            self.steam_id.set(e.get("SteamID", "76561198000000001"))
            self.language.set(e.get("Language", "english"))
            self.listen_port.set(e.get("ListenPort", "47584"))
            self.custom_broadcasts.set(e.get("CustomBroadcasts", ""))
            self.disable_overlay.set(e.getboolean("DisableOverlay", False))
            self.offline_mode.set(e.getboolean("OfflineMode", False))
            self.disable_networking.set(e.getboolean("DisableNetworking", False))

    # ===================== BUILD =====================

    def start_auto_patch(self):
        """One-click: detect, build, deploy to game. Routes based on mode."""
        game_dir = self.game_dir.get().strip()
        if not game_dir or not Path(game_dir).exists():
            d = filedialog.askdirectory(title="Select Game Directory")
            if not d:
                return
            self.game_dir.set(d)
            self.root.update_idletasks()
            self._auto_find_exe(d)
            game_dir = d

        exe_name = self.exe_name.get().strip()
        if not exe_name:
            messagebox.showerror("No EXE", "Could not find game EXE. Set it manually.")
            return

        real_appid = self.real_appid.get().strip()
        if not real_appid or real_appid == "0":
            messagebox.showerror("No AppID", "Could not detect AppID. Set it manually or click Search.")
            return

        if self.building:
            return

        mode = self.mode_var.get()
        self.building = True
        self.clear_log()
        self.set_buttons(False)
        self.set_status("Patching...", "#89b4fa")

        arch = self.arch_var.get()
        mode_label = {"universal_proxy": "Universal Proxy", "hook": "Hook Mode", "emulator": "Emulator (Goldberg)"}.get(mode, mode)
        self.log(f"AUTO PATCH ({mode_label})\n", "info")
        self.log("=" * 60 + "\n", "dim")
        self.log(f"  Game:  {self.game_name.get()}\n", "ok")
        self.log(f"  Mode:  {mode_label}  |  Arch: {arch}\n", "ok")
        self.log(f"  AppID: {real_appid} -> {self.fake_appid.get()} (Spacewar)\n", "dim")
        self.log(f"  Dir:   {game_dir}\n", "dim")
        self.log("=" * 60 + "\n", "dim")

        if mode == "universal_proxy":
            threading.Thread(target=self._auto_patch_universal_thread, daemon=True).start()
        else:
            threading.Thread(target=self._auto_patch_thread, daemon=True).start()

    def _auto_patch_universal_thread(self):
        """Build custom emu proxy and deploy to game. This is the main patch flow."""
        import shutil, time
        try:
            arch = self.arch_var.get()
            game_dir = Path(self.game_dir.get().strip())
            real_appid = self.real_appid.get().strip()
            fake_appid = self.fake_appid.get().strip() or "480"
            steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
            valve_name = steamapi.replace(".dll", "_valve.dll")

            self.root.after(0, lambda: self.progress.configure(maximum=4, value=0))

            # === Step 1: Build proxy DLL ===
            self.root.after(0, lambda: (
                self.log("[1/4] Building proxy DLL...\n", "info"),
                self.set_status("Building proxy...", "#89b4fa"),
                self.progress.configure(value=0),
            ))

            build_script = SCRIPT_DIR / "build_custom_emu.py"
            if not build_script.exists():
                self.root.after(0, lambda: self.log("  ERROR: build_custom_emu.py not found!\n", "err"))
                raise FileNotFoundError("build_custom_emu.py")

            r = subprocess.run(
                [sys.executable, str(build_script), "--arch", arch],
                capture_output=True, text=True, timeout=120,
                cwd=str(SCRIPT_DIR),
            )
            self._log_output(r)
            if r.returncode != 0:
                self.root.after(0, lambda: self.log("  ERROR: Proxy build failed!\n", "err"))
                raise RuntimeError("Proxy build failed")

            proxy_dll = BUILD_DIR / "custom_emu_build" / steamapi
            if not proxy_dll.exists():
                self.root.after(0, lambda: self.log(f"  ERROR: Built DLL not found at {proxy_dll}\n", "err"))
                raise FileNotFoundError(str(proxy_dll))

            proxy_size = proxy_dll.stat().st_size
            self.root.after(0, lambda s=proxy_size: self.log(f"  Built {steamapi} ({s:,} bytes)\n", "ok"))

            # === Step 1b: Check for DRM-packed exe and unpack with Steamless ===
            exe_candidates = list(game_dir.glob("*.exe"))
            for exe in exe_candidates:
                try:
                    with open(exe, 'rb') as f:
                        header = f.read(2000)
                    if b'.bind' in header:
                        self.root.after(0, lambda e=exe.name: self.log(
                            f"\n[DRM] {e} has SteamStub DRM, unpacking with Steamless...\n", "info"))
                        steamless = SCRIPT_DIR / "tools" / "Steamless.CLI.exe"
                        if steamless.exists():
                            unpacked = exe.parent / (exe.stem + ".unpacked.exe")
                            if not unpacked.exists():
                                r = subprocess.run(
                                    [str(steamless), str(exe)],
                                    capture_output=True, text=True, timeout=120,
                                    cwd=str(exe.parent),
                                )
                                # Steamless outputs to <name>.unpacked.exe
                                if unpacked.exists():
                                    import shutil
                                    drm_backup = exe.parent / (exe.name + ".drm_backup")
                                    if not drm_backup.exists():
                                        shutil.copy2(exe, drm_backup)
                                    shutil.copy2(unpacked, exe)
                                    self.root.after(0, lambda e=exe.name: self.log(
                                        f"  Unpacked {e} (DRM backup saved)\n", "ok"))
                                else:
                                    self.root.after(0, lambda e=exe.name: self.log(
                                        f"  WARNING: Steamless didn't produce unpacked file for {e}\n", "warn"))
                            else:
                                # Unpacked already exists, just swap
                                import shutil
                                drm_backup = exe.parent / (exe.name + ".drm_backup")
                                if not drm_backup.exists():
                                    shutil.copy2(exe, drm_backup)
                                shutil.copy2(unpacked, exe)
                                self.root.after(0, lambda e=exe.name: self.log(
                                    f"  Swapped {e} with unpacked version\n", "ok"))
                        else:
                            self.root.after(0, lambda: self.log(
                                "  WARNING: Steamless.CLI.exe not found in tools/\n", "warn"))
                except Exception as e:
                    self.root.after(0, lambda e=e: self.log(f"  DRM check error: {e}\n", "warn"))

            # === Step 2: Find steam_api DLL in game directory ===
            self.root.after(0, lambda: (
                self.log("\n[2/4] Finding game's Steam DLL...\n", "info"),
                self.set_status("Scanning game...", "#89b4fa"),
                self.progress.configure(value=1),
            ))

            detection = getattr(self, '_detection_result', None)

            # Find where steam_api DLL lives
            steamapi_path = None
            if detection and detection.get("steamapi_path"):
                p = Path(detection["steamapi_path"])
                if p.exists():
                    steamapi_path = p
            if not steamapi_path:
                # Search common locations
                for candidate in self._find_steamapi_dll(game_dir, steamapi):
                    steamapi_path = candidate
                    break

            if not steamapi_path:
                self.root.after(0, lambda sa=steamapi: self.log(
                    f"  WARNING: {sa} not found in game directory.\n"
                    f"  Deploying proxy to game root anyway.\n", "warn"))
                deploy_dir = game_dir
            else:
                deploy_dir = steamapi_path.parent
                self.root.after(0, lambda p=str(deploy_dir): self.log(f"  Found at: {p}\n", "ok"))

            # === Step 3: Deploy proxy ===
            self.root.after(0, lambda: (
                self.log("\n[3/4] Deploying proxy...\n", "info"),
                self.set_status("Deploying...", "#89b4fa"),
                self.progress.configure(value=2),
            ))

            self._pre_deploy_cleanup(str(game_dir))
            time.sleep(0.3)

            main_dll = deploy_dir / steamapi
            valve_dll = deploy_dir / valve_name
            # Also check old-style backup
            old_backup = deploy_dir / steamapi.replace(".dll", "_o.dll")

            # Determine if we need to backup the original valve DLL
            if valve_dll.exists():
                vsize = valve_dll.stat().st_size
                if vsize == proxy_size:
                    self.root.after(0, lambda: self.log("  WARNING: valve backup is our proxy, removing\n", "warn"))
                    valve_dll.unlink()
                else:
                    self.root.after(0, lambda n=valve_name, s=vsize: self.log(
                        f"  Valve DLL backup exists: {n} ({s:,} bytes)\n", "ok"))
            elif old_backup.exists():
                # Rename old _o.dll backup to _valve.dll
                old_backup.rename(valve_dll)
                self.root.after(0, lambda: self.log(
                    f"  Renamed old backup to {valve_name}\n", "ok"))

            if not valve_dll.exists():
                if main_dll.exists():
                    msize = main_dll.stat().st_size
                    if msize == proxy_size:
                        self.root.after(0, lambda: self.log(
                            f"  ERROR: {steamapi} is already our proxy and original is lost!\n"
                            f"  Verify game files via Steam to restore, then re-patch.\n", "err"))
                        raise RuntimeError("Original DLL lost")
                    # Rename original to valve backup
                    for attempt in range(4):
                        try:
                            main_dll.rename(valve_dll)
                            break
                        except (PermissionError, OSError):
                            if attempt < 3:
                                self.root.after(0, lambda a=attempt: self.log(
                                    f"  DLL locked, retrying ({a+1}/4)...\n", "warn"))
                                time.sleep(2)
                            else:
                                raise
                    vsize = valve_dll.stat().st_size
                    self.root.after(0, lambda n=valve_name, s=vsize: self.log(
                        f"  Backed up original: {n} ({s:,} bytes)\n", "ok"))

            # Copy proxy as main steam_api DLL
            for attempt in range(4):
                try:
                    shutil.copy2(proxy_dll, main_dll)
                    break
                except (PermissionError, OSError):
                    if attempt < 3:
                        time.sleep(2)
                    else:
                        raise
            self.root.after(0, lambda s=proxy_size: self.log(
                f"  Deployed proxy: {steamapi} ({s:,} bytes)\n", "ok"))

            # === Step 4: Write config files ===
            self.root.after(0, lambda: (
                self.log("\n[4/4] Writing config...\n", "info"),
                self.set_status("Writing config...", "#89b4fa"),
                self.progress.configure(value=3),
            ))

            # OnlineFix.ini
            workshop = "1" if self.up_add_to_library.get() else "0"
            achievements = "1" if self.up_achievements.get() else "0"
            emulate_ticket = "1" if self.up_emulate_ticket.get() else "0"
            disable_md = "1" if self.up_disable_manual_dispatch.get() else "0"
            unlock_dlc = "1" if self.up_unlock_dlc.get() else "0"
            ini = (
                f"[Main]\n"
                f"RealAppId={real_appid}\n"
                f"FakeAppId={fake_appid}\n"
                f"Language=english\n"
                f"AchievementPopups={achievements}\n"
                f"\n"
                f"[Misc]\n"
                f"Debug=1\n"
                f"DisableManualDispatch={disable_md}\n"
                f"WorkshopSupport={workshop}\n"
                f"EmulateTicket={emulate_ticket}\n"
                f"UnlockDLC={unlock_dlc}\n"
            )
            (deploy_dir / "OnlineFix.ini").write_text(ini, encoding="ascii")
            opts = []
            if workshop == "1":
                opts.append("Workshop")
            if achievements == "1":
                opts.append("Achievements")
            if unlock_dlc == "1":
                opts.append("DLC")
            opts_str = f" ({', '.join(opts)})" if opts else ""
            self.root.after(0, lambda o=opts_str: self.log(f"  OnlineFix.ini written{o}\n", "ok"))

            # steam_appid.txt (FakeAppId for dev mode)
            (deploy_dir / "steam_appid.txt").write_text(fake_appid, encoding="ascii")
            # Also write to game root if different
            if deploy_dir != game_dir:
                (game_dir / "steam_appid.txt").write_text(fake_appid, encoding="ascii")
            self.root.after(0, lambda fid=fake_appid: self.log(
                f"  steam_appid.txt = {fid}\n", "ok"))

            # === Optional: Add to Steam Library ===
            if self.up_add_to_library.get() and real_appid:
                self.root.after(0, lambda: self.log("\n[+] Adding to Steam Library...\n", "info"))
                try:
                    from build_custom_emu import setup_steam_library
                    lib_result = setup_steam_library(
                        str(game_dir), app_id=real_appid,
                        deploy_dll=False, create_junction=True, setup_workshop=True,
                        dry_run=False
                    )
                    for step in lib_result.get("steps", []):
                        self.root.after(0, lambda s=step: self.log(f"  {s}\n", "ok"))
                    for err in lib_result.get("errors", []):
                        self.root.after(0, lambda e=err: self.log(f"  ERROR: {e}\n", "err"))
                    if lib_result.get("success") or not lib_result.get("errors"):
                        self.root.after(0, lambda: self.log(
                            "  Restart Steam to see the game in your library.\n", "info"))
                except ImportError:
                    self.root.after(0, lambda: self.log(
                        "  WARNING: build_custom_emu.py not found, skipping library setup.\n", "warn"))
                except Exception as e:
                    self.root.after(0, lambda e=e: self.log(
                        f"  Library setup error: {e}\n", "err"))

            # === Auto-update protection for internal (Steam folder) installs ===
            game_path_lower = str(game_dir).lower()
            if "steamapps" in game_path_lower and "common" in game_path_lower:
                try:
                    steamapps_dir = game_dir
                    while steamapps_dir.name.lower() != "common" and steamapps_dir != steamapps_dir.parent:
                        steamapps_dir = steamapps_dir.parent
                    steamapps_dir = steamapps_dir.parent  # go up from "common" to "steamapps"
                    if real_appid:
                        manifest = steamapps_dir / f"appmanifest_{real_appid}.acf"
                        if manifest.exists():
                            content = manifest.read_text(encoding="utf-8", errors="replace")
                            import re as _re
                            content, n = _re.subn(r'"AutoUpdateBehavior"\s+"[01]"', '"AutoUpdateBehavior"\t\t"2"', content)
                            if 'ScheduledAutoUpdate' not in content:
                                content = content.replace('"AutoUpdateBehavior"\t\t"2"',
                                    '"AutoUpdateBehavior"\t\t"2"\n\t"ScheduledAutoUpdate"\t\t"0"')
                            if n > 0:
                                manifest.write_text(content, encoding="utf-8")
                                self.root.after(0, lambda: self.log(
                                    "  Auto-updates disabled in Steam manifest\n", "ok"))
                            else:
                                self.root.after(0, lambda: self.log(
                                    "  Auto-updates already disabled\n", "ok"))
                except Exception as e:
                    self.root.after(0, lambda e=e: self.log(f"  Manifest update warning: {e}\n", "warn"))

            # Done!
            extra_notes = []
            if self.up_add_to_library.get():
                extra_notes.append("Workshop + Library")
            done_note = f" + {', '.join(extra_notes)}" if extra_notes else ""
            self.root.after(0, lambda dn=done_note: (
                self.progress.configure(value=4),
                self.set_status("Patch complete!", "#a6e3a1"),
                self.log(f"\n{'=' * 60}\n", "dim"),
                self.log(f"Patch complete{dn}! Launch the game.\n", "ok"),
                self.log(f"  Proxy:  {steamapi} ({proxy_size:,} bytes)\n", "dim"),
                self.log(f"  Valve:  {valve_name}\n", "dim"),
                self.log(f"  Config: OnlineFix.ini (AppID {real_appid} -> {fake_appid})\n", "dim"),
            ))
        except Exception as e:
            self.root.after(0, lambda e=e: (
                self.log(f"\nPatch error: {e}\n", "err"),
                self.set_status("Patch failed", "#f38ba8"),
            ))
        self.root.after(0, lambda: self.set_buttons(True))
        self.building = False

    def _find_steamapi_dll(self, game_dir, steamapi_name):
        """Search for steam_api DLL in common game locations. Yields Path objects."""
        gd = Path(game_dir)
        # Direct locations
        for candidate in [
            gd / steamapi_name,
            # Unity x64
            gd / f"{gd.name}_Data" / "Plugins" / "x86_64" / steamapi_name,
            # Unity x86
            gd / f"{gd.name}_Data" / "Plugins" / steamapi_name,
            # Godot / generic
            gd / "bin" / "x64" / steamapi_name,
            gd / "bin" / steamapi_name,
        ]:
            if candidate.exists():
                yield candidate
                return
        # Search _Data/Plugins directories (Unity games with non-matching names)
        for data_dir in gd.glob("*_Data/Plugins"):
            for sub in [data_dir / "x86_64", data_dir]:
                p = sub / steamapi_name
                if p.exists():
                    yield p
                    return
        # Search Engine dirs (UE4/UE5)
        for p in gd.rglob(steamapi_name):
            if "Engine" in str(p) or "Binaries" in str(p) or "ThirdParty" in str(p):
                yield p
                return
        # Broad recursive search (last resort)
        for p in gd.rglob(steamapi_name):
            yield p
            return

    def _auto_patch_thread(self):
        """Background: build all, then deploy."""
        import time
        try:
            arch = self.arch_var.get()
            method = self.injection_var.get()
            suffix = "64" if arch == "x64" else ""
            arch_flag = ["--x86"] if arch == "x86" else []

            BUILD_DIR.mkdir(exist_ok=True)

            # Determine which scripts to build
            to_build = []
            for name, (var, script) in self.dll_vars.items():
                if var.get():
                    to_build.append((name, script))
            # Also always build relay client
            relay_name = f"RelayClient{suffix}.dll"
            if not any(n == relay_name for n, _ in to_build):
                to_build.append((relay_name, "build_relay_client.py"))

            total = len(to_build) + 1  # +1 for deploy step
            self.root.after(0, lambda t=total: (
                self.progress.configure(maximum=t, value=0),
            ))

            ok = 0
            for i, (name, script) in enumerate(to_build):
                self.root.after(0, lambda n=name, idx=i: (
                    self.log(f"\n[{idx+1}/{len(to_build)}] Building {n}...\n", "info"),
                    self.set_status(f"Building {n}...", "#89b4fa"),
                    self.progress.configure(value=idx),
                ))

                script_path = SCRIPT_DIR / script
                if not script_path.exists():
                    self.root.after(0, lambda s=script: self.log(f"  SKIP: {s} not found\n", "warn"))
                    continue

                cmd = [sys.executable, str(script_path)]

                # Arch flag varies by script
                if script in ("build_relay_client.py", "build_steamapi_proxy.py"):
                    cmd.extend(["--arch", arch])
                elif arch == "x86":
                    cmd.append("--x86")

                if script == "build_steamapi_proxy.py":
                    # Find original DLL for proxy — check stored path, backups, then direct
                    game_dir = self.game_dir.get().strip()
                    steamapi = f"steam_api{suffix}.dll"
                    orig = None
                    # Check for backup copies first (original before our proxy replaced it)
                    for backup_suffix in ["_o.dll", ".of"]:
                        backup_name = steamapi.replace(".dll", backup_suffix)
                        candidate = Path(game_dir) / backup_name
                        if candidate.exists():
                            orig = candidate
                            break
                    # Use detected path (handles Unity subdirectory)
                    if not orig and getattr(self, '_steamapi_path', None):
                        p = Path(self._steamapi_path)
                        if p.exists():
                            orig = p
                    # Fallback to game dir
                    if not orig:
                        candidate = Path(game_dir) / steamapi
                        if candidate.exists():
                            orig = candidate
                    if orig:
                        cmd.extend(["--steamapi", str(orig)])
                    if self.needs_stubdrm.get():
                        cmd.append("--stubdrm")

                if script == "build_stubdrm.py":
                    oep = self.oep_rva.get().strip()
                    if oep:
                        cmd.append(f"--oep={oep}")
                    if self._unpacked_exe_path:
                        cmd.append(f"--unpacked={self._unpacked_exe_path}")

                try:
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                    self._log_output(r)
                    if r.returncode == 0:
                        ok += 1
                except Exception as e:
                    self.root.after(0, lambda e=e: self.log(f"  Error: {e}\n", "err"))

            # Build EOS proxy if game uses EOS SDK
            detection = getattr(self, '_detection_result', None)
            if detection and detection.get("has_eos"):
                self.root.after(0, lambda: self.log("  Building EOS SDK proxy...\n", "info"))
                eos_script = Path(__file__).parent / "build_eos_proxy.py"
                if eos_script.exists():
                    try:
                        game_dir_str = self.game_dir.get().strip()
                        r = subprocess.run(
                            [sys.executable, "-I", str(eos_script), "--game-dir", game_dir_str],
                            capture_output=True, text=True, timeout=60,
                            cwd=str(Path(__file__).parent)
                        )
                        self._log_output(r)
                        if r.returncode == 0:
                            ok += 1
                            self.root.after(0, lambda: self.log("  EOS proxy built\n", "ok"))
                    except Exception as e:
                        self.root.after(0, lambda e=e: self.log(f"  EOS proxy build error: {e}\n", "warn"))

            self.root.after(0, lambda: (
                self.log(f"\nBuild: {ok}/{len(to_build)} OK\n", "ok" if ok == len(to_build) else "warn"),
            ))

            # Deploy
            self.root.after(0, lambda: (
                self.log(f"\nDeploying to game...\n", "info"),
                self.set_status("Deploying...", "#89b4fa"),
                self.progress.configure(value=len(to_build)),
            ))

            # Use existing deploy logic via root.after
            import queue
            q = queue.Queue()

            def deploy_and_signal():
                if method == "proxy":
                    self._proxy_deploy_thread(Path(self.game_dir.get().strip()))
                else:
                    self._deploy_thread(Path(self.game_dir.get().strip()))
                q.put(True)

            deploy_and_signal()

            self.root.after(0, lambda t=total: (
                self.progress.configure(value=t),
                self.set_status("Auto Patch complete!", "#a6e3a1"),
                self.log(f"\n{'=' * 60}\n", "dim"),
                self.log("Auto Patch complete! Launch the game.\n", "ok"),
            ))
        except Exception as e:
            self.root.after(0, lambda e=e: (
                self.log(f"\nAuto Patch error: {e}\n", "err"),
                self.set_status("Auto Patch failed", "#f38ba8"),
            ))
        self.root.after(0, lambda: self.set_buttons(True))
        self.building = False

    def _auto_patch_emu_thread(self):
        """Background: deploy GBE emulator mode (Auto Patch for emulator)."""
        try:
            import time
            game_dir = self.game_dir.get().strip()

            self.root.after(0, lambda: (
                self.progress.configure(maximum=3, value=0),
                self.log(f"\n[1/3] Saving config...\n", "info"),
            ))

            temp_ini = BUILD_DIR / "emu_temp.ini"
            BUILD_DIR.mkdir(exist_ok=True)
            self._save_config_to_file_safe(temp_ini)

            self.root.after(0, lambda: (
                self.progress.configure(value=1),
                self.log(f"[2/3] Deploying GBE Steam Emulator...\n", "info"),
                self.set_status("Deploying GBE...", "#89b4fa"),
            ))

            r = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "build_emu_mode.py"),
                 "--config", str(temp_ini), "--deploy"],
                capture_output=True, text=True, timeout=120)
            self._log_output(r)

            self.root.after(0, lambda: self.progress.configure(value=2))

            # Deploy EOS proxy if game has EOS SDK
            detection = getattr(self, '_detection_result', None)
            if detection and detection.get("has_eos"):
                self.root.after(0, lambda: self.log(f"\n[3/3] Deploying EOS proxy...\n", "info"))
                eos_script = SCRIPT_DIR / "build_eos_proxy.py"
                if eos_script.exists():
                    try:
                        r2 = subprocess.run(
                            [sys.executable, "-I", str(eos_script), "--game-dir", game_dir],
                            capture_output=True, text=True, timeout=60,
                            cwd=str(SCRIPT_DIR))
                        self._log_output(r2)
                    except Exception as e:
                        self.root.after(0, lambda e=e: self.log(f"  EOS proxy error: {e}\n", "warn"))

            self.root.after(0, lambda: self.progress.configure(value=3))

            if r.returncode == 0:
                self.root.after(0, lambda: (
                    self.set_status("GBE Auto Patch complete!", "#a6e3a1"),
                    self.log(f"\n{'=' * 60}\n", "dim"),
                    self.log("GBE Emulator deployed! No Steam needed.\n", "ok"),
                    self.log(f"Persona: {self.persona_name.get()}\n", "dim"),
                    self.log(f"AppID: {self.real_appid.get()}\n", "dim"),
                ))
            else:
                self.root.after(0, lambda: (
                    self.set_status("GBE Deploy FAILED", "#f38ba8"),
                    self.log(f"\n{'=' * 60}\n", "dim"),
                    self.log("GBE deploy failed! Check log above.\n", "err"),
                ))
        except Exception as e:
            self.root.after(0, lambda e=e: (
                self.log(f"\nAuto Patch error: {e}\n", "err"),
                self.set_status("Auto Patch failed", "#f38ba8"),
            ))
        self.root.after(0, lambda: self.set_buttons(True))
        self.building = False

    def start_build(self):
        if self.building:
            return
        mode = self.mode_var.get()
        if mode == "emulator":
            self._start_emu_build()
        elif mode == "universal_proxy":
            self._start_universal_proxy_build()
        elif self.injection_var.get() == "proxy":
            self._start_proxy_build()
        else:
            self._start_hook_build()

    def _start_proxy_build(self):
        """Build all checked DLLs for proxy mode."""
        game_dir = self.game_dir.get().strip()
        if not game_dir:
            messagebox.showerror("No Game Dir", "Set the game directory first.")
            return
        arch = self.arch_var.get()
        steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
        original_name = steamapi.replace(".dll", "_o.dll")
        original = Path(game_dir) / original_name
        if not original.exists():
            main_dll = Path(game_dir) / steamapi
            if main_dll.exists():
                original = main_dll
            else:
                messagebox.showerror("Missing DLL",
                    f"Cannot find {steamapi} or {original_name} in {game_dir}.\n"
                    f"The game must have {steamapi} to use proxy mode.")
                return

        # Collect checked DLLs: shared ones first, proxy last
        selected_shared = []
        proxy_checked = False
        for name, (var, script) in self.dll_vars.items():
            if not var.get():
                continue
            if script == "build_steamapi_proxy.py":
                proxy_checked = True
            else:
                selected_shared.append((name, script))
        if not proxy_checked and not selected_shared:
            messagebox.showwarning("No DLLs Selected", "Select at least one file to build.")
            return

        self.building = True
        self.clear_log()
        self.set_buttons(False)
        self.progress["value"] = 0
        steps = len(selected_shared) + (2 if proxy_checked else 0)
        self.progress["maximum"] = steps
        self.set_status("Building proxy...", "#89b4fa")
        self.log(f"[PROXY MODE] Building files for {self.game_name.get()}\n", "info")
        self.log(f"  Original DLL: {original}\n", "dim")
        self.log("=" * 60 + "\n", "dim")
        threading.Thread(target=self._proxy_build_thread,
                         args=(str(original), selected_shared, proxy_checked),
                         daemon=True).start()

    def _proxy_build_thread(self, original_dll, shared_dlls, build_proxy):
        step = 0
        try:
            arch = self.arch_var.get()
            suffix = "64" if arch == "x64" else ""
            has_stubdrm = any("StubDRM" in name for name, _ in shared_dlls)

            # Build shared DLLs first
            for name, script in shared_dlls:
                step += 1
                self.root.after(0, lambda s=step, n=name: (
                    self.log(f"\n[{s}] Building {n}...\n", "info"),
                    self.set_status(f"Building {n}...", "#89b4fa"),
                    self.progress.configure(value=s),
                ))
                cmd = [sys.executable, str(SCRIPT_DIR / script)]
                if arch == "x86":
                    cmd.append("--x86")
                if script == "build_stubdrm.py":
                    oep = self.oep_rva.get().strip()
                    if oep:
                        cmd.append(f"--oep={oep}")
                    if self._unpacked_exe_path:
                        cmd.append(f"--unpacked={self._unpacked_exe_path}")
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                self._log_output(r)

            # Build steam_api proxy last (with import patching)
            if build_proxy:
                step += 1
                steamapi = f"steam_api{suffix}.dll"
                self.root.after(0, lambda s=step, sa=steamapi: (
                    self.log(f"\n[{s}] Building {sa} proxy...\n", "info"),
                    self.set_status(f"Building {sa} proxy...", "#89b4fa"),
                    self.progress.configure(value=s),
                ))

                cmd = [sys.executable, str(SCRIPT_DIR / "build_steamapi_proxy.py"),
                       "--steamapi", original_dll]
                if arch == "x86":
                    cmd.extend(["--arch", "x86"])
                if has_stubdrm:
                    cmd.append("--stubdrm")
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                self._log_output(r)

                step += 1
                self.root.after(0, lambda s=step: self.progress.configure(value=s))

                if r.returncode == 0:
                    self.root.after(0, lambda sa=steamapi: (
                        self.set_status("All files built!", "#a6e3a1"),
                        self.log(f"\n{'=' * 60}\n", "dim"),
                        self.log(f"All proxy mode files built successfully!\n", "ok"),
                    ))
                else:
                    self.root.after(0, lambda: (
                        self.set_status("Build FAILED", "#f38ba8"),
                        self.log(f"\n{'=' * 60}\n", "dim"),
                        self.log("Build failed! Check log above.\n", "err"),
                    ))
            else:
                self.root.after(0, lambda: (
                    self.set_status("Shared DLLs built!", "#a6e3a1"),
                    self.log(f"\n{'=' * 60}\n", "dim"),
                    self.log("Shared DLLs built successfully!\n", "ok"),
                ))
        except Exception as e:
            self.root.after(0, lambda e=e: (
                self.log(f"\nError: {e}\n", "err"),
                self.set_status("Error", "#f38ba8"),
            ))
        self.root.after(0, lambda: self.set_buttons(True))
        self.building = False

    def _start_hook_build(self):
        selected = [(name, script) for name, (var, script) in self.dll_vars.items() if var.get()]
        if not selected:
            messagebox.showwarning("No DLLs Selected", "Select at least one DLL to build.")
            return
        self.building = True
        self.clear_log()
        self.set_buttons(False)
        self.progress["value"] = 0
        self.progress["maximum"] = len(selected)
        self.set_status("Building...", "#89b4fa")
        self.log(f"[HOOK MODE] Building {len(selected)} DLL(s) for {self.game_name.get()}\n", "info")
        self.log("=" * 60 + "\n", "dim")
        threading.Thread(target=self._hook_build_thread, args=(selected,), daemon=True).start()

    def _hook_build_thread(self, selected):
        BUILD_DIR.mkdir(exist_ok=True)
        arch = self.arch_var.get()
        ok_count = 0
        for i, (name, script) in enumerate(selected):
            self.root.after(0, lambda n=name, idx=i: (
                self.log(f"\n[{idx+1}/{len(selected)}] Building {n}...\n", "info"),
                self.set_status(f"Building {n}...", "#89b4fa")
            ))
            script_path = SCRIPT_DIR / script
            if not script_path.exists():
                self.root.after(0, lambda s=script: self.log(f"  ERROR: {s} not found!\n", "err"))
                continue
            try:
                cmd = [sys.executable, str(script_path)]
                if arch == "x86":
                    cmd.append("--x86")
                if script == "build_stubdrm.py":
                    oep = self.oep_rva.get().strip()
                    if oep:
                        cmd.append(f"--oep={oep}")
                    if self._unpacked_exe_path:
                        cmd.append(f"--unpacked={self._unpacked_exe_path}")
                result = subprocess.run(
                    cmd,
                    capture_output=True, text=True, timeout=120)
                output = (result.stdout or "") + (result.stderr or "")
                for line in output.strip().split("\n"):
                    line = line.strip()
                    if not line:
                        continue
                    tag = "dim"
                    if line.startswith("[+]"):
                        tag = "ok"
                    elif line.startswith("[*]"):
                        tag = "info"
                    elif "error" in line.lower():
                        tag = "err"
                    elif "warning" in line.lower():
                        tag = "warn"
                    self.root.after(0, lambda l=line, t=tag: self.log(f"  {l}\n", t))
                if result.returncode == 0:
                    ok_count += 1
                    self.root.after(0, lambda n=name: self.log(f"  {n} OK\n", "ok"))
                else:
                    self.root.after(0, lambda n=name: self.log(f"  {n} FAILED\n", "err"))
            except subprocess.TimeoutExpired:
                self.root.after(0, lambda n=name: self.log(f"  {n} TIMEOUT\n", "err"))
            except Exception as e:
                self.root.after(0, lambda e=e: self.log(f"  Error: {e}\n", "err"))
            self.root.after(0, lambda idx=i: self.progress.configure(value=idx + 1))

        total = len(selected)
        if ok_count == total:
            self.root.after(0, lambda: (
                self.set_status(f"Build complete: {ok_count}/{total} OK", "#a6e3a1"),
                self.log(f"\n{'=' * 60}\n", "dim"),
                self.log(f"All {ok_count} DLLs built successfully!\n", "ok"),
            ))
        else:
            self.root.after(0, lambda: (
                self.set_status(f"Build: {ok_count}/{total} OK, {total-ok_count} failed", "#f38ba8"),
                self.log(f"\n{'=' * 60}\n", "dim"),
                self.log(f"{ok_count}/{total} succeeded, {total-ok_count} failed\n", "err"),
            ))
        self.root.after(0, lambda: self.set_buttons(True))
        self.building = False

    def _start_emu_build(self):
        game_dir = self.game_dir.get().strip()
        if not game_dir or not Path(game_dir).exists():
            messagebox.showerror("Invalid Directory", "Set a valid game directory first.")
            return
        self.building = True
        self.clear_log()
        self.set_buttons(False)
        self.progress["value"] = 0
        steps = 3
        if self.needs_stubdrm.get():
            steps += 1
        self.progress["maximum"] = steps
        self.set_status("Building Emulator...", "#89b4fa")
        arch = self.arch_var.get()
        method = self.injection_var.get()
        self.log(f"[EMULATOR MODE] Setting up GBE for {self.game_name.get()}\n", "info")
        self.log(f"  Arch: {arch}  |  Injection: {method}\n", "dim")
        self.log(f"  Persona: {self.persona_name.get()}\n", "dim")
        self.log(f"  AppID: {self.real_appid.get()}\n", "dim")
        self.log(f"  LAN Networking: {'Disabled' if self.disable_networking.get() else 'Enabled'}\n", "dim")
        self.log("=" * 60 + "\n", "dim")
        threading.Thread(target=self._emu_build_thread, daemon=True).start()

    def _emu_build_thread(self):
        step = 0
        try:
            # Save config first
            temp_ini = BUILD_DIR / "emu_temp.ini"
            BUILD_DIR.mkdir(exist_ok=True)
            self._save_config_to_file_safe(temp_ini)

            arch = self.arch_var.get()
            suffix = "64" if arch == "x64" else ""
            arch_flag = ["--x86"] if arch == "x86" else []

            # Build StubDRM if needed
            if self.needs_stubdrm.get():
                step += 1
                stubdrm_name = f"StubDRM{suffix}.dll"
                self.root.after(0, lambda s=step, n=stubdrm_name: (
                    self.log(f"\n[{s}] Building {n}...\n", "info"),
                    self.set_status(f"Building {n}...", "#89b4fa"),
                    self.progress.configure(value=s),
                ))
                stubdrm_cmd = [sys.executable, str(SCRIPT_DIR / "build_stubdrm.py")] + arch_flag
                oep = self.oep_rva.get().strip()
                if oep:
                    stubdrm_cmd.append(f"--oep={oep}")
                if self._unpacked_exe_path:
                    stubdrm_cmd.append(f"--unpacked={self._unpacked_exe_path}")
                r = subprocess.run(stubdrm_cmd,
                                   capture_output=True, text=True, timeout=120)
                self._log_output(r)

            # Deploy GBE emulator
            step += 1
            self.root.after(0, lambda s=step: (
                self.log(f"\n[{s}] Deploying GBE Steam Emulator...\n", "info"),
                self.set_status("Deploying GBE...", "#89b4fa"),
                self.progress.configure(value=s),
            ))

            r = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "build_emu_mode.py"),
                 "--config", str(temp_ini), "--deploy"],
                capture_output=True, text=True, timeout=120)
            self._log_output(r)

            step += 1
            self.root.after(0, lambda s=step: self.progress.configure(value=s))

            if r.returncode == 0:
                self.root.after(0, lambda: (
                    self.set_status("Emulator deployed!", "#a6e3a1"),
                    self.log(f"\n{'=' * 60}\n", "dim"),
                    self.log("GBE Emulator deployed successfully!\n", "ok"),
                    self.log("Steam is NOT needed. LAN multiplayer enabled.\n", "ok"),
                    self.log(f"Persona: {self.persona_name.get()}\n", "dim"),
                ))
            else:
                self.root.after(0, lambda: (
                    self.set_status("Deploy FAILED", "#f38ba8"),
                    self.log(f"\n{'=' * 60}\n", "dim"),
                    self.log("Emulator deploy failed! Check log above.\n", "err"),
                ))
        except Exception as e:
            self.root.after(0, lambda e=e: (
                self.log(f"\nError: {e}\n", "err"),
                self.set_status("Error", "#f38ba8"),
            ))

        self.root.after(0, lambda: self.set_buttons(True))
        self.building = False

    def _save_config_to_file_safe(self, path):
        """Save config from background thread (reads tk vars via after)."""
        import queue
        q = queue.Queue()
        def grab():
            self._save_config_to_file(str(path))
            q.put(True)
        self.root.after(0, grab)
        q.get(timeout=5)

    def _log_output(self, result):
        output = (result.stdout or "") + (result.stderr or "")
        for line in output.strip().split("\n"):
            line = line.strip()
            if not line:
                continue
            tag = "dim"
            if line.startswith("[+]") or line.startswith("[OK]"):
                tag = "ok"
            elif line.startswith("[*]"):
                tag = "info"
            elif line.startswith("[-]") or "error" in line.lower() or "FAILED" in line:
                tag = "err"
            elif line.startswith("[!]") or "warning" in line.lower():
                tag = "warn"
            self.root.after(0, lambda l=line, t=tag: self.log(f"  {l}\n", t))

    # ===================== DEPLOY =====================

    def _pre_deploy_cleanup(self, game_dir):
        """Kill game process and remove old patch files before deploying."""
        import subprocess
        gd = Path(game_dir)
        exe_name = self.exe_name.get().strip()

        # Kill game process if running
        if exe_name:
            try:
                result = subprocess.run(
                    ["tasklist", "/FI", f"IMAGENAME eq {exe_name}"],
                    capture_output=True, text=True, timeout=5)
                if exe_name.lower() in result.stdout.lower():
                    subprocess.run(["taskkill", "/F", "/IM", exe_name],
                                   capture_output=True, timeout=5)
                    self.log(f"  Terminated {exe_name}\n", "warn")
            except Exception:
                pass
            # Also kill crashpad
            try:
                subprocess.run(["taskkill", "/F", "/IM", "crashpad_handler.exe"],
                               capture_output=True, timeout=5)
            except Exception:
                pass

        # Restore EXE from DRM backup if it exists
        if exe_name:
            drm_backup = gd / (exe_name + ".drm_backup")
            game_exe = gd / exe_name
            if drm_backup.exists():
                try:
                    if game_exe.exists():
                        game_exe.unlink()
                    import os
                    os.rename(str(drm_backup), str(game_exe))
                    self.log(f"  Restored original {exe_name} from DRM backup\n", "ok")
                except OSError:
                    self.log(f"  Could not restore {exe_name} from backup\n", "warn")

        # Remove old patch files
        arch = self.arch_var.get()
        suffix = "64" if arch == "x64" else ""
        old_files = [
            "winmm.dll", "winmm_o.dll", "winmm_proxy.log",
            "version.dll", "version_o.dll", "dinput8.dll", "dinput8_o.dll",
            f"SteamOverlay{suffix}.dll", f"OnlineFix{suffix}.dll", f"StubDRM{suffix}.dll",
            f"RelayClient{suffix}.dll",
            "OnlineFix.ini", "dlllist.txt", "steam_appid.txt", "text_section.bin",
            "onlinefix.log", "stubdrm.log", "steamoverlay.log", "relayclient.log",
        ]
        removed = 0
        for f in old_files:
            p = gd / f
            if p.exists():
                try:
                    p.unlink()
                    removed += 1
                except OSError:
                    pass
        if removed:
            self.log(f"  Cleaned {removed} old patch files\n", "dim")

    def start_deploy(self):
        game_dir = self.game_dir.get().strip()
        if not game_dir or not Path(game_dir).exists():
            messagebox.showerror("Invalid Directory", "Set a valid game directory first.")
            return
        if self.building:
            return
        mode = self.mode_var.get()
        if mode == "emulator":
            self._start_emu_build()
            return
        if mode == "universal_proxy":
            self._start_universal_proxy_build()
            return
        if self.injection_var.get() == "proxy":
            self._start_proxy_deploy(Path(game_dir))
            return
        self.building = True
        self.set_buttons(False)
        self.set_status("Deploying...", "#89b4fa")
        self.log(f"\nDeploying to {game_dir}\n", "info")
        self.log("=" * 60 + "\n", "dim")
        threading.Thread(target=self._deploy_thread, args=(Path(game_dir),), daemon=True).start()

    def _start_proxy_deploy(self, game_dir):
        """Deploy steam_api proxy to game directory."""
        self.building = True
        self.set_buttons(False)
        self.set_status("Deploying proxy...", "#89b4fa")
        self.log(f"\n[PROXY MODE] Deploying to {game_dir}\n", "info")
        self.log("=" * 60 + "\n", "dim")
        # Check if game is Steam-managed (has appmanifest)
        gd = Path(game_dir)
        steamapps = None
        for parent in [gd.parent, gd.parent.parent]:
            if parent.name.lower() == "common":
                steamapps = parent.parent
                break
        if steamapps and any(steamapps.glob("appmanifest_*.acf")):
            self.log("  NOTE: Game is Steam-managed. If Steam re-downloads files,\n", "warn")
            self.log("  set 'Updates > Only update when I launch it' in Steam\n", "warn")
            self.log("  or launch the game EXE directly.\n", "warn")
        threading.Thread(target=self._proxy_deploy_thread, args=(game_dir,), daemon=True).start()

    def _proxy_deploy_thread(self, game_dir):
        import shutil
        arch = self.arch_var.get()
        steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
        original_name = steamapi.replace(".dll", "_o.dll")
        build_suffix = "_x64" if arch == "x64" else "_x86"
        proxy_built = BUILD_DIR / f"steamapi_proxy{build_suffix}.dll"

        # UE4/UE5: deploy to shipping EXE directory
        detection = getattr(self, '_detection_result', None)
        deploy_dir = game_dir
        if detection and detection.get("ue4_shipping_dir"):
            deploy_dir = Path(detection["ue4_shipping_dir"])
            self.root.after(0, lambda d=str(deploy_dir): self.log(
                f"  UE4/UE5: deploying to {d}\n", "info"))

        try:
            if not proxy_built.exists():
                self.root.after(0, lambda: (
                    self.log(f"  ERROR: Proxy DLL not built! Run Build first.\n", "err"),
                    self.set_status("Deploy failed — build first", "#f38ba8"),
                ))
                self.root.after(0, lambda: self.set_buttons(True))
                self.building = False
                return

            # Find actual steam_api DLL location (may be in Unity subdirectory)
            steamapi_actual_dir = deploy_dir
            if detection and detection.get("steamapi_path"):
                steamapi_actual_dir = Path(detection["steamapi_path"]).parent
            original = steamapi_actual_dir / original_name
            main_dll = steamapi_actual_dir / steamapi

            # Auto-cleanup: kill game + remove old patch files
            import time, os
            self._pre_deploy_cleanup(str(game_dir))
            time.sleep(0.5)

            # StubDRM handles Steamstub DRM at runtime — no EXE swap needed
            suffix = "64" if arch == "x64" else ""
            exe_swapped = False

            # Java game with no steam_api DLL: just deploy our proxy as the DLL
            is_java_no_steamapi = (detection and detection.get("is_java") and
                                   not detection.get("steamapi_exists"))
            if is_java_no_steamapi:
                shutil.copy2(proxy_built, deploy_dir / steamapi)
                sz = proxy_built.stat().st_size
                self.root.after(0, lambda sa=steamapi, s=sz: self.log(
                    f"  Deployed {sa} proxy ({s:,} bytes) — Java game, no original to backup\n", "ok"))
            else:
                # Check if _o.dll is actually the original (not our proxy)
                proxy_size = proxy_built.stat().st_size
                need_backup = True
                if original.exists():
                    orig_size = original.stat().st_size
                    if orig_size == proxy_size:
                        self.root.after(0, lambda n=original_name: self.log(
                            f"  WARNING: {n} is our proxy (same size), removing corrupt backup\n", "warn"))
                        try:
                            original.unlink()
                        except OSError:
                            pass
                    else:
                        need_backup = False
                        self.root.after(0, lambda n=original_name, s=orig_size: self.log(
                            f"  Backup {n} exists ({s:,} bytes)\n", "ok"))

                if need_backup:
                    if main_dll.exists():
                        main_size = main_dll.stat().st_size
                        if main_size == proxy_size:
                            self.root.after(0, lambda sa=steamapi: self.log(
                                f"  ERROR: {sa} is already our proxy and original backup is lost!\n"
                                f"  Use Steam 'Verify integrity of game files' to restore, then redeploy.\n", "err"))
                            self.root.after(0, lambda: self.set_status("Deploy failed — original DLL lost", "#f38ba8"))
                            self.root.after(0, lambda: self.set_buttons(True))
                            self.building = False
                            return
                        for attempt in range(4):
                            try:
                                os.rename(str(main_dll), str(original))
                                break
                            except (PermissionError, OSError):
                                if attempt < 3:
                                    self.root.after(0, lambda sa=steamapi, a=attempt: self.log(
                                        f"  {sa} is locked, retrying in 2s... ({a+1}/4)\n", "warn"))
                                    time.sleep(2)
                                else:
                                    self.root.after(0, lambda sa=steamapi: self.log(
                                        f"  ERROR: Cannot move {sa} — close the game and Steam first.\n", "err"))
                                    raise
                        sz = original.stat().st_size
                        self.root.after(0, lambda n=original_name, s=sz: self.log(f"  Backed up {n} ({s:,} bytes)\n", "ok"))
                    else:
                        self.root.after(0, lambda sa=steamapi: self.log(f"  WARNING: {sa} not found in game dir\n", "warn"))

                # Deploy proxy as main steam_api DLL (retry if locked)
                for attempt in range(4):
                    try:
                        shutil.copy2(proxy_built, main_dll)
                        break
                    except (PermissionError, OSError):
                        if attempt < 3:
                            self.root.after(0, lambda sa=steamapi, a=attempt: self.log(
                                f"  {sa} is locked, retrying in 2s... ({a+1}/4)\n", "warn"))
                            time.sleep(2)
                        else:
                            self.root.after(0, lambda sa=steamapi: self.log(
                                f"  ERROR: {sa} is locked — close the game and Steam first.\n", "err"))
                            raise
                sz = proxy_built.stat().st_size
                self.root.after(0, lambda sa=steamapi, s=sz: self.log(f"  Deployed {sa} proxy ({s:,} bytes)\n", "ok"))

            # Write steam_appid.txt with REAL AppID (OnlineFix overrides to FakeAppId=480 at runtime)
            real_id_for_file = self.real_appid.get() or self.fake_appid.get()
            (deploy_dir / "steam_appid.txt").write_text(real_id_for_file, encoding="ascii")
            self.root.after(0, lambda fid=real_id_for_file: self.log(f"  steam_appid.txt = {fid}\n", "ok"))

            # Deploy StubDRM + OnlineFix (loaded via PE imports in the proxy DLL)
            if self.needs_stubdrm.get() and not exe_swapped:
                stubdrm_name = f"StubDRM{suffix}.dll"
                stubdrm_src = BUILD_DIR / stubdrm_name
                if stubdrm_src.exists():
                    shutil.copy2(stubdrm_src, deploy_dir / stubdrm_name)
                    self.root.after(0, lambda n=stubdrm_name: self.log(f"  Deployed {n} (loaded via proxy import)\n", "ok"))

                # text_section.bin
                tb = BUILD_DIR / "text_section.bin"
                if tb.exists():
                    shutil.copy2(tb, deploy_dir / "text_section.bin")
            elif exe_swapped:
                self.root.after(0, lambda: self.log(f"  Skipping StubDRM (EXE already DRM-free)\n", "dim"))

            # Deploy OnlineFix DLL (always needed, loaded via proxy import)
            onlinefix_name = f"OnlineFix{suffix}.dll"
            onlinefix_src = BUILD_DIR / onlinefix_name
            if onlinefix_src.exists():
                shutil.copy2(onlinefix_src, deploy_dir / onlinefix_name)
                self.root.after(0, lambda n=onlinefix_name: self.log(f"  Deployed {n} (loaded via proxy import)\n", "ok"))

            # Deploy SteamOverlay DLL
            overlay_name = f"SteamOverlay{suffix}.dll"
            overlay_src = BUILD_DIR / overlay_name
            if overlay_src.exists():
                shutil.copy2(overlay_src, deploy_dir / overlay_name)
                self.root.after(0, lambda n=overlay_name: self.log(f"  Deployed {n}\n", "ok"))

            # Deploy RelayClient DLL
            relay_name = f"RelayClient{suffix}.dll"
            relay_src = BUILD_DIR / relay_name
            if relay_src.exists():
                shutil.copy2(relay_src, deploy_dir / relay_name)
                self.root.after(0, lambda n=relay_name: self.log(f"  Deployed {n}\n", "ok"))

            # Deploy winmm.dll proxy loader (needed for DLL injection even in proxy mode)
            winmm_src = BUILD_DIR / f"winmm{build_suffix}.dll"
            if winmm_src.exists():
                shutil.copy2(winmm_src, deploy_dir / "winmm.dll")
                self.root.after(0, lambda: self.log(f"  winmm.dll (DLL loader)\n", "ok"))

            # dlllist.txt — list all DLLs for the loader
            # StubDRM must be FIRST so it handles DRM before other DLLs run
            dll_list = []
            if self.needs_stubdrm.get():
                stubdrm_name = f"StubDRM{suffix}.dll"
                stubdrm_src = BUILD_DIR / stubdrm_name
                if stubdrm_src.exists() and (deploy_dir / stubdrm_name).exists():
                    dll_list.append(stubdrm_name)
            dll_list.extend([overlay_name, onlinefix_name])
            if relay_src.exists():
                dll_list.append(relay_name)
            (deploy_dir / "dlllist.txt").write_text("\n".join(dll_list) + "\n")

            # Write OnlineFix.ini
            real_id = self.real_appid.get()
            unlock = "true" if self.unlock_dlc.get() else "false"
            relay_server = self.relay_server.get() if hasattr(self, 'relay_server') else "127.0.0.1"
            relay_port = self.relay_port.get() if hasattr(self, 'relay_port') else "1337"
            relay_enabled = "1" if (hasattr(self, 'relay_enabled') and self.relay_enabled.get()) else "1"
            delay_appid = "1" if getattr(self, '_needs_delay_appid', False) else "0"
            spoof_getappid = str(getattr(self, '_spoof_getappid', 1))
            detection = getattr(self, '_detection_result', None)
            is_dotnet = detection.get("is_dotnet", False) if detection else False
            is_java = detection.get("is_java", False) if detection else False
            disable_gpa = "1" if (is_dotnet or is_java) else "0"
            disable_ll = "1" if (is_dotnet or is_java) else "0"
            force_proxy = "1"  # Always ForceProxy=1 in proxy mode — OnlineFix must not hook our proxy DLL
            ini = f"[Main]\nRealAppId={real_id}\nFakeAppId={fake_id}\n#Language=english\nBuildId=0\nInstallDir=\nUnlockAllDLC={unlock}\n\n[Misc]\nExtraProtection=false\nPhotonIntegration=false\nEmulateTicket=false\nDelayFakeAppId={delay_appid}\nSpoofGetAppID={spoof_getappid}\nDisableGPAHook={disable_gpa}\nDisableLLHooks={disable_ll}\nForceProxy={force_proxy}\n\n[Interfaces]\nApps=true\nUser=true\nUtils=true\nStorage=true\nUserStats=true\nFriends=true\nUGC=true\nInventory=true\nAppTicket=true\n\n[Relay]\nServer={relay_server}\nPort={relay_port}\nEnabled={relay_enabled}\n"
            (deploy_dir / "OnlineFix.ini").write_text(ini, encoding="ascii")
            extra_notes = []
            if is_dotnet:
                extra_notes.append("DisableGPAHook=1 for .NET")
            if is_java:
                extra_notes.append("ForceProxy=1 for Java")
            if detection and detection.get("is_old_steamapi"):
                extra_notes.append("ForceProxy=1 for old steam_api")
            note = f" ({', '.join(extra_notes)})" if extra_notes else ""
            self.root.after(0, lambda n=note: self.log(f"  OnlineFix.ini written{n}\n", "ok"))

            # Auto-deploy System.Native.dll stub (proxy mode too)
            detection = getattr(self, '_detection_result', None)
            if detection and detection.get("has_system_native"):
                sn_src = BUILD_DIR / "System.Native.dll"
                if not sn_src.exists():
                    sn_builder = Path(__file__).parent / "build_system_native.py"
                    if sn_builder.exists():
                        self.root.after(0, lambda: self.log("  Building System.Native.dll stub...\n", "info"))
                        import subprocess as _sp
                        _sp.run([sys.executable, "-I", str(sn_builder)],
                                capture_output=True, cwd=str(Path(__file__).parent))
                if sn_src.exists():
                    for root_d, _, files_d in os.walk(str(game_dir)):
                        for fd in files_d:
                            if fd.lower() == "system.native.dll":
                                target = Path(root_d) / fd
                                backup = Path(root_d) / "System.Native.dll.orig"
                                if not backup.exists() and target.exists():
                                    shutil.copy2(target, backup)
                                shutil.copy2(sn_src, target)
                                self.root.after(0, lambda p=root_d: self.log(
                                    f"  System.Native.dll stub deployed to {Path(p).name}/\n", "ok"))
                                break
                        else:
                            continue
                        break

            # Auto-configure Mono dllmap for Facepunch.Steamworks (proxy mode)
            if detection and detection.get("has_facepunch") and detection.get("mono_config_path"):
                mono_cfg = Path(detection["mono_config_path"])
                if mono_cfg.exists():
                    cfg_text = mono_cfg.read_text(encoding="utf-8", errors="replace")
                    if "libsteam_api" not in cfg_text:
                        sa_target = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
                        dllmap_entry = f'  <dllmap dll="libsteam_api" target="{sa_target}" />\n'
                        if "</configuration>" in cfg_text:
                            cfg_text = cfg_text.replace("</configuration>",
                                                        dllmap_entry + "</configuration>")
                        else:
                            cfg_text += f"\n<configuration>\n{dllmap_entry}</configuration>\n"
                        mono_cfg.write_text(cfg_text, encoding="utf-8")
                        self.root.after(0, lambda: self.log(
                            f"  Mono dllmap: libsteam_api -> {sa_target} (Facepunch fix)\n", "ok"))

            # Deploy extra files from reference OnlineFix patch if available
            ref_dir = getattr(self, '_reference_patch_dir', None)
            if ref_dir and ref_dir.exists():
                our_files = {
                    "winmm.dll", "onlinefix64.dll", "onlinefix.dll",
                    "steamoverlay64.dll", "steamoverlay.dll",
                    "relayclient64.dll", "relayclient.dll",
                    "stubdrm64.dll", "stubdrm.dll",
                    "onlinefix.ini", "dlllist.txt", "steam_appid.txt",
                    "onlinefix.url", "steam_api64.dll", "steam_api.dll",
                    "steam_api64_o.dll", "steam_api_o.dll",
                }
                extra_count = 0
                for item in ref_dir.iterdir():
                    if item.name.lower() in our_files:
                        continue
                    dst = deploy_dir / item.name
                    if item.is_file():
                        if not dst.exists():
                            shutil.copy2(item, dst)
                            extra_count += 1
                            self.root.after(0, lambda n=item.name: self.log(f"  {n} (from reference patch)\n", "ok"))
                    elif item.is_dir():
                        if dst.exists():
                            shutil.copytree(item, dst, dirs_exist_ok=True)
                        else:
                            shutil.copytree(item, dst)
                        extra_count += 1
                        self.root.after(0, lambda n=item.name: self.log(f"  {n}/ (dir from reference patch)\n", "ok"))
                if extra_count > 0:
                    self.root.after(0, lambda c=extra_count: self.log(
                        f"  Deployed {c} extra files from reference patch\n", "info"))

            self.root.after(0, lambda sa=steamapi: (
                self.set_status("Proxy deployed!", "#a6e3a1"),
                self.log(f"\n{'=' * 60}\n", "dim"),
                self.log(f"{sa} proxy deployed successfully!\n", "ok"),
                self.log(f"  Original DLL backed up as {sa.replace('.dll', '_o.dll')}\n", "dim"),
                self.log(f"  Launch game through Steam for multiplayer.\n", "ok"),
            ))
        except Exception as e:
            self.root.after(0, lambda e=e: (
                self.log(f"\nDeploy error: {e}\n", "err"),
                self.set_status("Deploy failed", "#f38ba8"),
            ))
        self.root.after(0, lambda: self.set_buttons(True))
        self.building = False

    def _deploy_thread(self, game_dir):
        import shutil
        arch = self.arch_var.get()
        suffix = "64" if arch == "x64" else ""
        build_suffix = "_x64" if arch == "x64" else "_x86"
        try:
            # Auto-cleanup: kill game + remove old patch files
            self._pre_deploy_cleanup(str(game_dir))
            import time
            time.sleep(0.5)

            # UE4/UE5: deploy to shipping EXE directory, not root
            detection = getattr(self, '_detection_result', None)
            deploy_dir = game_dir
            if detection and detection.get("ue4_shipping_dir"):
                deploy_dir = Path(detection["ue4_shipping_dir"])
                self.root.after(0, lambda d=str(deploy_dir): self.log(
                    f"  UE4/UE5: deploying to {d}\n", "info"))

            # StubDRM handles Steamstub DRM at runtime — no EXE swap needed
            # (matches reference OnlineFix method: keep original EXE, deploy StubDRM64.dll)
            exe_swapped = False
            stubdrm_name = f"StubDRM{suffix}.dll"
            has_stubdrm = stubdrm_name in self.dll_vars and self.dll_vars[stubdrm_name][0].get()

            # Remove leftover winmm_o.dll from old approach (new winmm loads from System32 directly)
            old_winmm_o = deploy_dir / "winmm_o.dll"
            if old_winmm_o.exists():
                try:
                    old_winmm_o.unlink()
                    self.root.after(0, lambda: self.log(f"  Removed old winmm_o.dll (no longer needed)\n", "dim"))
                except OSError:
                    pass

            deployed = 0
            for name, (var, _) in self.dll_vars.items():
                if not var.get():
                    continue
                # Skip StubDRM DLL if we swapped the EXE (no runtime DRM to bypass)
                if name == stubdrm_name and exe_swapped:
                    self.root.after(0, lambda n=name: self.log(f"  Skipping {n} (EXE already DRM-free)\n", "dim"))
                    continue
                if name in ("winmm.dll", "version.dll", "dinput8.dll"):
                    base = name.replace(".dll", "")
                    src = BUILD_DIR / f"{base}{build_suffix}.dll"
                else:
                    src = BUILD_DIR / name
                if not src.exists():
                    self.root.after(0, lambda n=name: self.log(f"  WARNING: {n} not in build/\n", "warn"))
                    continue
                shutil.copy2(src, deploy_dir / name)
                sz = src.stat().st_size
                deployed += 1
                self.root.after(0, lambda n=name, s=sz: self.log(f"  {n} ({s:,} bytes)\n", "ok"))

            # Deploy text_section.bin only if NOT swapping EXE
            if has_stubdrm and not exe_swapped:
                tb = BUILD_DIR / "text_section.bin"
                if tb.exists():
                    shutil.copy2(tb, deploy_dir / "text_section.bin")

            # StubDRM must be FIRST so it handles DRM before other DLLs run
            dll_list = []
            if has_stubdrm and not exe_swapped:
                dll_list.append(stubdrm_name)
            dll_list.extend([f"SteamOverlay{suffix}.dll", f"OnlineFix{suffix}.dll"])

            # Deploy RelayClient DLL and add to dlllist.txt (matches reference OnlineFix method)
            relay_name = f"RelayClient{suffix}.dll"
            relay_src = BUILD_DIR / relay_name
            if relay_src.exists():
                shutil.copy2(relay_src, deploy_dir / relay_name)
                dll_list.append(relay_name)
                self.root.after(0, lambda n=relay_name: self.log(f"  {n}\n", "ok"))

            # Deploy extra files from reference OnlineFix patch if available
            ref_dir = getattr(self, '_reference_patch_dir', None)
            if ref_dir and ref_dir.exists():
                our_files = {
                    "winmm.dll", "onlinefix64.dll", "onlinefix.dll",
                    "steamoverlay64.dll", "steamoverlay.dll",
                    "relayclient64.dll", "relayclient.dll",
                    "stubdrm64.dll", "stubdrm.dll",
                    "onlinefix.ini", "dlllist.txt", "steam_appid.txt",
                    "onlinefix.url",
                }
                ref_dlllist = ref_dir / "dlllist.txt"
                ref_dll_entries = []
                if ref_dlllist.exists():
                    ref_dll_entries = [l.strip() for l in ref_dlllist.read_text().splitlines() if l.strip()]

                extra_count = 0
                for item in ref_dir.iterdir():
                    if item.name.lower() in our_files:
                        continue
                    dst = deploy_dir / item.name
                    if item.is_file():
                        if not dst.exists():
                            shutil.copy2(item, dst)
                            extra_count += 1
                            self.root.after(0, lambda n=item.name: self.log(f"  {n} (from reference patch)\n", "ok"))
                    elif item.is_dir():
                        if dst.exists():
                            shutil.copytree(item, dst, dirs_exist_ok=True)
                        else:
                            shutil.copytree(item, dst)
                        extra_count += 1
                        self.root.after(0, lambda n=item.name: self.log(f"  {n}/ (dir from reference patch)\n", "ok"))

                # Merge reference dlllist entries (add extras not in our standard list)
                standard_entries = {f"SteamOverlay{suffix}.dll", f"OnlineFix{suffix}.dll", stubdrm_name}
                for entry in ref_dll_entries:
                    if entry not in standard_entries and entry not in dll_list:
                        dll_list.append(entry)

                if extra_count > 0:
                    self.root.after(0, lambda c=extra_count: self.log(
                        f"  Deployed {c} extra files from reference patch\n", "info"))

            (deploy_dir / "dlllist.txt").write_text("\n".join(dll_list) + "\n")

            real_id = self.real_appid.get()
            fake_id = self.fake_appid.get()
            unlock = "true" if self.unlock_dlc.get() else "false"
            relay_server = self.relay_server.get() if hasattr(self, 'relay_server') else "127.0.0.1"
            relay_port = self.relay_port.get() if hasattr(self, 'relay_port') else "1337"
            relay_enabled = "1" if (hasattr(self, 'relay_enabled') and self.relay_enabled.get()) else "1"
            delay_appid = "1" if getattr(self, '_needs_delay_appid', False) else "0"
            spoof_getappid = str(getattr(self, '_spoof_getappid', 1))
            detection = getattr(self, '_detection_result', None)
            is_dotnet = detection.get("is_dotnet", False) if detection else False
            is_java = detection.get("is_java", False) if detection else False
            is_ue4 = bool(detection.get("ue4_shipping_exe")) if detection else False
            disable_gpa = "1" if (is_dotnet or is_java) else "0"
            disable_ll = "1" if (is_dotnet or is_java or is_ue4) else "0"
            force_proxy = "0"  # Hook mode: OnlineFix hooks the real steam_api DLL
            ini = f"[Main]\nRealAppId={real_id}\nFakeAppId={fake_id}\n#Language=english\nBuildId=0\nInstallDir=\nUnlockAllDLC={unlock}\n\n[Misc]\nExtraProtection=false\nPhotonIntegration=false\nEmulateTicket=false\nDelayFakeAppId={delay_appid}\nSpoofGetAppID={spoof_getappid}\nDisableGPAHook={disable_gpa}\nDisableLLHooks={disable_ll}\nForceProxy={force_proxy}\n\n[Interfaces]\nApps=true\nUser=true\nUtils=true\nStorage=true\nUserStats=true\nFriends=true\nUGC=true\nInventory=true\nAppTicket=true\n\n[Relay]\nServer={relay_server}\nPort={relay_port}\nEnabled={relay_enabled}\n"
            # Deploy EOS proxy if game uses Epic Online Services
            eos_deployed = False
            has_eos = detection.get("has_eos", False) if detection else False
            eos_sdk_path = detection.get("eos_sdk_path") if detection else None
            if not has_eos:
                # Fallback scan
                for root_d, dirs_d, files_d in os.walk(str(game_dir)):
                    for fd in files_d:
                        if fd.lower() in ("eossdk-win64-shipping.dll", "eossdk-win64-shipping_o.dll"):
                            has_eos = True
                            eos_sdk_path = os.path.join(root_d, fd) if fd.lower() == "eossdk-win64-shipping.dll" else os.path.join(root_d, "EOSSDK-Win64-Shipping.dll")
                            break
                    if has_eos:
                        break

            if has_eos and eos_sdk_path:
                eos_proxy_src = BUILD_DIR / "EOSSDK-Win64-Shipping.dll"
                eos_dir = Path(eos_sdk_path).parent
                eos_original = eos_dir / "EOSSDK-Win64-Shipping_o.dll"

                # Build EOS proxy if not already built
                if not eos_proxy_src.exists():
                    self.root.after(0, lambda: self.log("  Building EOS proxy...\n", "info"))
                    import subprocess as _sp
                    build_script = Path(__file__).parent / "build_eos_proxy.py"
                    if build_script.exists():
                        _sp.run([sys.executable, "-I", str(build_script), "--game-dir", str(game_dir)],
                                capture_output=True, cwd=str(Path(__file__).parent))

                if eos_proxy_src.exists():
                    # Backup original
                    eos_target = Path(eos_sdk_path)
                    if not eos_original.exists() and eos_target.exists():
                        shutil.copy2(eos_target, eos_original)
                        self.root.after(0, lambda: self.log("  Backed up original EOSSDK\n", "ok"))
                    # Deploy proxy
                    try:
                        shutil.copy2(eos_proxy_src, eos_target)
                        eos_deployed = True
                        self.root.after(0, lambda s=eos_proxy_src.stat().st_size: self.log(
                            f"  EOSSDK-Win64-Shipping.dll (EOS proxy, {s:,} bytes)\n", "ok"))
                    except OSError:
                        # File locked - try overwrite
                        try:
                            eos_target.unlink()
                            shutil.copy2(eos_proxy_src, eos_target)
                            eos_deployed = True
                            self.root.after(0, lambda: self.log("  EOSSDK proxy deployed (forced)\n", "ok"))
                        except OSError as eos_e:
                            self.root.after(0, lambda e=eos_e: self.log(f"  EOS proxy deploy failed: {e}\n", "warn"))

                    # Add EOSAuthWrapper to ini
                    if eos_deployed:
                        ini += "\n[EOSAuthWrapper]\nDeviceIdAuth=1\n"

            # Auto-deploy EAC bypass (launcher stub) if EAC is bypassable
            has_eac = detection.get("has_eac", False) if detection else False
            eac_bypassable = detection.get("eac_bypassable", False) if detection else False
            if has_eac and eac_bypassable:
                eac_script = Path(__file__).parent / "build_eac_bypass.py"
                if eac_script.exists():
                    self.root.after(0, lambda: self.log("  Deploying EAC bypass (launcher stub)...\n", "info"))
                    import subprocess as _sp
                    r = _sp.run([sys.executable, "-I", str(eac_script),
                                 "--game-dir", str(game_dir)],
                                capture_output=True, text=True, timeout=60,
                                cwd=str(Path(__file__).parent))
                    if r.returncode == 0:
                        self.root.after(0, lambda: self.log("  EAC bypass deployed (launcher stub replaces EAC launcher)\n", "ok"))
                    else:
                        self.root.after(0, lambda o=r.stdout+r.stderr: self.log(
                            f"  EAC bypass failed: {o[:200]}\n", "warn"))

            # Auto-deploy System.Native.dll stub for Unity 6 / .NET Core games
            if detection and detection.get("has_system_native"):
                sn_name = "System.Native.dll"
                sn_src = BUILD_DIR / sn_name
                if not sn_src.exists():
                    sn_builder = Path(__file__).parent / "build_system_native.py"
                    if sn_builder.exists():
                        self.root.after(0, lambda: self.log("  Building System.Native.dll stub...\n", "info"))
                        import subprocess as _sp
                        _sp.run([sys.executable, "-I", str(sn_builder)],
                                capture_output=True, cwd=str(Path(__file__).parent))
                if sn_src.exists():
                    # Find where to deploy (same dir as the game's System.Native.dll)
                    for root_d, _, files_d in os.walk(str(game_dir)):
                        for fd in files_d:
                            if fd.lower() == "system.native.dll":
                                target = Path(root_d) / fd
                                backup = Path(root_d) / "System.Native.dll.orig"
                                if not backup.exists() and target.exists():
                                    shutil.copy2(target, backup)
                                shutil.copy2(sn_src, target)
                                self.root.after(0, lambda p=root_d: self.log(
                                    f"  System.Native.dll stub deployed to {Path(p).name}/\n", "ok"))
                                break
                        else:
                            continue
                        break

            # Auto-configure Mono dllmap for Facepunch.Steamworks (libsteam_api -> steam_api64)
            if detection and detection.get("has_facepunch") and detection.get("mono_config_path"):
                mono_cfg = Path(detection["mono_config_path"])
                if mono_cfg.exists():
                    cfg_text = mono_cfg.read_text(encoding="utf-8", errors="replace")
                    if "libsteam_api" not in cfg_text:
                        sa_target = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
                        dllmap_entry = f'  <dllmap dll="libsteam_api" target="{sa_target}" />\n'
                        if "</configuration>" in cfg_text:
                            cfg_text = cfg_text.replace("</configuration>",
                                                        dllmap_entry + "</configuration>")
                        else:
                            cfg_text += f"\n<configuration>\n{dllmap_entry}</configuration>\n"
                        mono_cfg.write_text(cfg_text, encoding="utf-8")
                        self.root.after(0, lambda: self.log(
                            f"  Mono dllmap: libsteam_api -> {sa_target} (Facepunch fix)\n", "ok"))
                    else:
                        self.root.after(0, lambda: self.log(
                            f"  Mono dllmap: libsteam_api already configured\n", "dim"))

            # Auto-deploy Goldberg + config to UE4 Engine path (DRG, etc.)
            if detection and detection.get("ue4_steam_path"):
                ue4_path = Path(detection["ue4_steam_path"]).parent
                ue4_ini = ue4_path / "OnlineFix.ini"
                if not ue4_ini.exists():
                    (ue4_path / "OnlineFix.ini").write_text(ini, encoding="ascii")
                    real_id_for_file = real_id or fake_id
                    (ue4_path / "steam_appid.txt").write_text(real_id_for_file, encoding="ascii")
                    self.root.after(0, lambda p=str(ue4_path): self.log(
                        f"  UE4 Engine path: deployed config to {Path(p).name}/\n", "ok"))
                # Deploy OnlineFix DLL to UE4 path too if not there
                ue4_of = ue4_path / f"OnlineFix{suffix}.dll"
                of_src = BUILD_DIR / f"OnlineFix{suffix}.dll"
                if not ue4_of.exists() and of_src.exists():
                    shutil.copy2(of_src, ue4_of)
                    self.root.after(0, lambda n=ue4_of.name: self.log(
                        f"  UE4 Engine path: deployed {n}\n", "ok"))

            # Create steam_settings folder for Goldberg if not present
            if detection and detection.get("is_goldberg"):
                steam_settings = deploy_dir / "steam_settings"
                if not steam_settings.exists():
                    steam_settings.mkdir(exist_ok=True)
                    (steam_settings / "steam_appid.txt").write_text(
                        self.real_appid.get(), encoding="ascii")
                    self.root.after(0, lambda: self.log(
                        f"  Created steam_settings/ for Goldberg\n", "ok"))

            (deploy_dir / "OnlineFix.ini").write_text(ini, encoding="ascii")
            real_id_for_file = real_id or fake_id
            (deploy_dir / "steam_appid.txt").write_text(real_id_for_file, encoding="ascii")

            mismatches = validate_deployed_dlls(deploy_dir, arch)
            if mismatches:
                mm_text = ", ".join(f"{n}={a}" for n, a in mismatches)
                self.root.after(0, lambda d=deployed, mm=mm_text: (
                    self.log(f"\nDeploy complete: {d} DLLs + config\n", "ok"),
                    self.log(f"  WARNING: Arch mismatches: {mm} (expected {arch})\n", "warn"),
                    self.set_status(f"Deployed (arch warnings!)", "#fab387"),
                ))
            else:
                self.root.after(0, lambda d=deployed: (
                    self.log(f"\nDeploy complete: {d} DLLs + config\n", "ok"),
                    self.log(f"  All DLLs verified as {arch}\n", "ok"),
                    self.set_status("Deployed!", "#a6e3a1"),
                ))
        except Exception as e:
            self.root.after(0, lambda e=e: (
                self.log(f"\nDeploy error: {e}\n", "err"),
                self.set_status("Deploy failed", "#f38ba8"),
            ))
        self.root.after(0, lambda: self.set_buttons(True))
        self.building = False

    # ===================== SCAN DLLs =====================

    def scan_dlls(self):
        game_dir = self.game_dir.get().strip()
        if not game_dir or not Path(game_dir).exists():
            messagebox.showerror("Invalid Directory", "Set a valid game directory first.")
            return
        arch = self.arch_var.get()
        gd = Path(game_dir)
        self.log(f"\nScanning DLLs in {game_dir} (expected: {arch})\n", "info")
        self.log("=" * 60 + "\n", "dim")

        found = 0
        issues = 0
        for f in sorted(gd.glob("*.dll")):
            dll_arch = detect_pe_arch(f)
            if dll_arch is None:
                continue
            found += 1
            size_kb = f.stat().st_size / 1024
            if dll_arch != arch:
                self.log(f"  MISMATCH  {f.name:<40} {dll_arch} ({size_kb:.0f} KB)\n", "err")
                issues += 1
            else:
                self.log(f"  OK        {f.name:<40} {dll_arch} ({size_kb:.0f} KB)\n", "dim")

        self.log(f"\n  Scanned {found} DLLs: ", "info")
        if issues:
            self.log(f"{issues} architecture mismatch(es)!\n", "err")
            self.set_status(f"Scan: {issues} mismatches", "#f38ba8")
        else:
            self.log(f"all match {arch}\n", "ok")
            self.set_status(f"Scan: all OK ({arch})", "#a6e3a1")

    # ===================== LAUNCH =====================

    def launch_game(self):
        game_dir = self.game_dir.get().strip()
        exe_name = self.exe_name.get().strip()
        if not game_dir or not exe_name:
            messagebox.showerror("No Game", "Set Game Directory and Game EXE first.")
            return
        exe_path = Path(game_dir) / exe_name
        if not exe_path.exists():
            messagebox.showerror("Not Found", f"EXE not found: {exe_path}")
            return
        self.log(f"\nLaunching {exe_name}...\n", "info")
        self.set_status("Launching...", "#f9e2af")
        try:
            subprocess.Popen([str(exe_path)], cwd=str(exe_path.parent))
            self.log(f"  Game started from {exe_path.parent}\n", "ok")
            self.set_status("Game launched", "#a6e3a1")
        except Exception as e:
            self.log(f"  Launch failed: {e}\n", "err")
            self.set_status("Launch failed", "#f38ba8")

    # ===================== RESTORE =====================

    def restore(self):
        game_dir = self.game_dir.get().strip()
        if not game_dir or not Path(game_dir).exists():
            messagebox.showerror("Invalid Directory", "Set a valid game directory first.")
            return
        if not messagebox.askyesno("Restore", f"Remove all patch files from:\n{game_dir}\n\nRestore game to original state?"):
            return

        mode = self.mode_var.get()
        if mode == "emulator":
            self._restore_emu(game_dir)
        elif mode == "universal_proxy":
            self._restore_universal_proxy(game_dir)
        elif self.injection_var.get() == "proxy":
            self._restore_proxy(game_dir)
        else:
            self._restore_hook(game_dir)

    def _restore_proxy(self, game_dir):
        import shutil
        gd = Path(game_dir)
        arch = self.arch_var.get()
        steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
        original_name = steamapi.replace(".dll", "_o.dll")
        self.log(f"\n[PROXY MODE] Restoring {game_dir}\n", "info")

        restored_dll = False
        original = gd / original_name
        main_dll = gd / steamapi
        if original.exists():
            shutil.copy2(original, main_dll)
            original.unlink()
            self.log(f"  Restored {steamapi} from {original_name}\n", "ok")
            restored_dll = True

        removed = 0
        patch_files = [
            "OnlineFix.ini", "dlllist.txt", "steam_appid.txt", "text_section.bin",
            "winmm.dll", "winmm_o.dll",
            "version.dll", "version_o.dll", "dinput8.dll", "dinput8_o.dll",
            "OnlineFix64.dll", "OnlineFix.dll",
            "RelayClient64.dll", "RelayClient.dll",
            "StubDRM64.dll", "StubDRM.dll",
            "SteamOverlay64.dll", "SteamOverlay.dll",
            "winmm_proxy.log", "onlinefix.log", "stubdrm.log", "steamoverlay.log",
            "steamapi_proxy.log", "relay_client.log",
        ]
        for f in patch_files:
            p = gd / f
            if p.exists():
                p.unlink()
                removed += 1
                self.log(f"  Removed {f}\n", "warn")

        status = "Restored" if restored_dll else f"Removed {removed} files"
        self.log(f"\n{status}. Game restored.\n", "ok")
        self.set_status("Restored", "#a6e3a1")

    def _restore_hook(self, game_dir):
        gd = Path(game_dir)
        removed = 0
        patch_files = [
            "winmm.dll", "winmm_o.dll",
            "version.dll", "version_o.dll", "dinput8.dll", "dinput8_o.dll",
            "OnlineFix64.dll", "OnlineFix.dll",
            "RelayClient64.dll", "RelayClient.dll",
            "StubDRM64.dll", "StubDRM.dll",
            "SteamOverlay64.dll", "SteamOverlay.dll",
            "OnlineFix.ini", "dlllist.txt",
            "text_section.bin", "steam_appid.txt",
            "winmm_proxy.log", "onlinefix.log", "stubdrm.log", "steamoverlay.log",
            "relay_client.log",
        ]
        self.log(f"\nRestoring {game_dir}\n", "info")
        for f in patch_files:
            p = gd / f
            if p.exists():
                p.unlink()
                removed += 1
                self.log(f"  Removed {f}\n", "warn")
        self.log(f"\nRemoved {removed} files. Game restored.\n", "ok")
        self.set_status("Restored", "#a6e3a1")

    def _start_universal_proxy_build(self):
        game_dir = self.game_dir.get().strip()
        if not game_dir or not Path(game_dir).exists():
            messagebox.showerror("No Game Dir", "Set the game directory first.")
            return
        appid = self.real_appid.get().strip()
        if not appid or not appid.isdigit() or int(appid) < 1:
            messagebox.showerror("No AppID", "Enter a valid Real AppID.")
            return

        self.building = True
        self.clear_log()
        self.set_buttons(False)
        self.progress["value"] = 0
        self.progress["maximum"] = 4
        self.set_status("Building universal proxy...", "#94e2d5")
        self.log(f"[UNIVERSAL PROXY] Building + deploying for {self.game_name.get()}\n", "info")
        self.log(f"  Game Dir: {game_dir}\n", "dim")
        self.log(f"  RealAppId: {appid}\n", "dim")
        self.log("=" * 60 + "\n", "dim")
        threading.Thread(target=self._universal_proxy_thread, args=(game_dir, int(appid)),
                         daemon=True).start()

    def _universal_proxy_thread(self, game_dir, real_appid):
        import shutil, time
        gd = Path(game_dir)
        arch = self.arch_var.get()
        steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
        valve_name = "steam_api64_valve.dll" if arch == "x64" else "steam_api_valve.dll"
        proxy_src = BUILD_DIR / "custom_emu_build" / steamapi
        fake_appid = int(self.fake_appid.get() or "480")

        try:
            # Step 1: Build the proxy DLL (or use pre-built)
            self.root.after(0, lambda: self.log("\n[1/4] Building proxy DLL...\n", "info"))
            build_script = SCRIPT_DIR / "build_custom_emu.py"
            build_ok = False
            try:
                r = subprocess.run(
                    [sys.executable, str(build_script), "--arch", arch],
                    capture_output=True, text=True, timeout=120, cwd=str(SCRIPT_DIR))
                self._log_output(r)
                if r.returncode == 0 and proxy_src.exists():
                    build_ok = True
            except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as build_err:
                self.root.after(0, lambda e=str(build_err): self.log(f"  Build error: {e}\n", "warn"))

            if not build_ok and proxy_src.exists():
                self.root.after(0, lambda: self.log("  Using pre-built proxy DLL\n", "info"))
                build_ok = True
            elif not build_ok:
                # Check for pre-built DLL in build dir
                prebuilt = BUILD_DIR / "custom_emu_build" / f"prebuilt_{steamapi}"
                if prebuilt.exists():
                    shutil.copy2(str(prebuilt), str(proxy_src))
                    self.root.after(0, lambda: self.log("  Using pre-built fallback DLL\n", "info"))
                    build_ok = True

            self.root.after(0, lambda: self.progress.configure(value=1))

            if not build_ok:
                self.root.after(0, lambda: (
                    self.log("  ERROR: No proxy DLL available! Need MSVC (Visual Studio) to compile,\n", "err"),
                    self.log("  or place a pre-built steam_api64.dll in build/custom_emu_build/\n", "err"),
                    self.set_status("Build failed — no compiler", "#f38ba8"),
                    self.set_buttons(True)))
                self.building = False
                return

            # Step 2: Find the steam_api DLL in the game directory
            self.root.after(0, lambda: self.log("\n[2/4] Finding Steam API DLL...\n", "info"))
            steam_dll_path = None
            for p in gd.rglob(steamapi):
                if "valve" in p.name.lower() or "_o." in p.name.lower():
                    continue
                steam_dll_path = p
                break
            if not steam_dll_path:
                self.root.after(0, lambda: (
                    self.log(f"  ERROR: {steamapi} not found in {game_dir}\n", "err"),
                    self.set_status("No Steam API DLL found", "#f38ba8"),
                    self.set_buttons(True)))
                self.building = False
                return

            deploy_dir = steam_dll_path.parent
            valve_path = deploy_dir / valve_name
            self.root.after(0, lambda d=str(deploy_dir): self.log(f"  Found: {d}\n", "ok"))
            self.root.after(0, lambda: self.progress.configure(value=2))

            # Step 3: Deploy
            self.root.after(0, lambda: self.log("\n[3/4] Deploying...\n", "info"))

            if not valve_path.exists():
                shutil.copy2(str(steam_dll_path), str(valve_path))
                self.root.after(0, lambda: self.log(f"  Backed up {steamapi} -> {valve_name}\n", "ok"))

            shutil.copy2(str(proxy_src), str(steam_dll_path))
            self.root.after(0, lambda: self.log(f"  Copied proxy DLL as {steamapi}\n", "ok"))

            # Create OnlineFix.ini with all settings
            ini_path = deploy_dir / "OnlineFix.ini"
            language = self.up_language.get() or "english"
            ini_lines = [
                "[Main]",
                f"RealAppId={real_appid}",
                f"FakeAppId={fake_appid}",
                f"Language={language}",
            ]
            if not self.up_unlock_dlc.get():
                ini_lines.append("UnlockDLC=0")
            ini_lines.append("")
            ini_lines.append("[Misc]")
            ini_lines.append("Debug=1")
            if self.up_disable_manual_dispatch.get():
                ini_lines.append("DisableManualDispatch=1")
            if self.up_achievements.get():
                ini_lines.append("AchievementPopups=1")
            if self.up_add_to_library.get():
                ini_lines.append("WorkshopSupport=1")
            if self.up_emulate_ticket.get():
                ini_lines.append("EmulateTicket=1")
            ini_content = "\n".join(ini_lines) + "\n"
            ini_path.write_text(ini_content, encoding="utf-8")
            self.root.after(0, lambda: self.log(f"  Created OnlineFix.ini (RealAppId={real_appid})\n", "ok"))

            # Create steam_appid.txt
            appid_path = deploy_dir / "steam_appid.txt"
            appid_path.write_text(str(real_appid), encoding="utf-8")
            self.root.after(0, lambda: self.log(f"  Created steam_appid.txt ({real_appid})\n", "ok"))

            # Auto-detect Photon/PlayFab and deploy bypass DLLs
            managed_dir = None
            for candidate in [deploy_dir.parent / "Managed",
                              deploy_dir.parent.parent / "Managed",
                              gd / (gd.name + "_Data") / "Managed"]:
                if candidate.exists():
                    managed_dir = candidate
                    break
            # Also search for Managed folder recursively (Unity games)
            if not managed_dir:
                for md in gd.rglob("Managed"):
                    if md.is_dir() and any(md.glob("*.dll")):
                        managed_dir = md
                        break

            dlllist_entries = []
            if managed_dir:
                has_photon = any(managed_dir.glob("PhotonRealtime.dll")) or any(managed_dir.glob("Photon3Unity3D.dll"))
                has_playfab = any(managed_dir.glob("PlayFab*.dll"))

                if has_photon:
                    bypass_dll = SCRIPT_DIR / "build" / "PhotonAuthBypass.dll"
                    bypass_builder = SCRIPT_DIR / "build_photon_auth_bypass.py"
                    if not bypass_dll.exists() and bypass_builder.exists():
                        self.root.after(0, lambda: self.log(f"  Building PhotonAuthBypass.dll...\n", "info"))
                        subprocess.run([sys.executable, str(bypass_builder)],
                                       capture_output=True, text=True, timeout=120, cwd=str(SCRIPT_DIR))
                    if bypass_dll.exists():
                        dest = deploy_dir / "PhotonAuthBypass.dll"
                        shutil.copy2(str(bypass_dll), str(dest))
                        dlllist_entries.append("PhotonAuthBypass.dll")
                        self.root.after(0, lambda: self.log(f"  Deployed PhotonAuthBypass.dll (Photon detected)\n", "ok"))

                if has_playfab:
                    bypass_dll = SCRIPT_DIR / "build" / "PlayFabBypass.dll"
                    bypass_builder = SCRIPT_DIR / "build_playfab_bypass.py"
                    if not bypass_dll.exists() and bypass_builder.exists():
                        self.root.after(0, lambda: self.log(f"  Building PlayFabBypass.dll...\n", "info"))
                        subprocess.run([sys.executable, str(bypass_builder)],
                                       capture_output=True, text=True, timeout=120, cwd=str(SCRIPT_DIR))
                    if bypass_dll.exists():
                        dest = deploy_dir / "PlayFabBypass.dll"
                        shutil.copy2(str(bypass_dll), str(dest))
                        dlllist_entries.append("PlayFabBypass.dll")
                        self.root.after(0, lambda: self.log(f"  Deployed PlayFabBypass.dll (PlayFab detected)\n", "ok"))

            if dlllist_entries:
                dlllist_path = deploy_dir / "dlllist.txt"
                dlllist_path.write_text("\n".join(dlllist_entries) + "\n", encoding="utf-8")
                self.root.after(0, lambda: self.log(f"  Created dlllist.txt: {', '.join(dlllist_entries)}\n", "ok"))

            self.root.after(0, lambda: self.progress.configure(value=3))

            # Step 4: Verify
            self.root.after(0, lambda: self.log("\n[4/4] Verifying...\n", "info"))
            checks = [
                (steam_dll_path, "Proxy DLL"),
                (valve_path, "Valve DLL backup"),
                (ini_path, "OnlineFix.ini"),
            ]
            all_ok = True
            for p, desc in checks:
                if p.exists():
                    sz = p.stat().st_size
                    self.root.after(0, lambda d=desc, s=sz: self.log(f"  OK: {d} ({s:,} bytes)\n", "ok"))
                else:
                    self.root.after(0, lambda d=desc: self.log(f"  MISSING: {d}\n", "err"))
                    all_ok = False
            self.root.after(0, lambda: self.progress.configure(value=4))

            # === Optional: Add to Steam Library ===
            if self.up_add_to_library.get() and real_appid:
                self.root.after(0, lambda: self.log("\n[+] Adding to Steam Library...\n", "info"))
                try:
                    sys.path.insert(0, str(SCRIPT_DIR))
                    from build_custom_emu import setup_steam_library
                    lib_result = setup_steam_library(
                        str(gd), app_id=str(real_appid),
                        deploy_dll=False, create_junction=True, setup_workshop=True,
                        dry_run=False
                    )
                    for step in lib_result.get("steps", []):
                        self.root.after(0, lambda s=step: self.log(f"  {s}\n", "ok"))
                    for err in lib_result.get("errors", []):
                        self.root.after(0, lambda e=err: self.log(f"  ERROR: {e}\n", "err"))
                    if not lib_result.get("errors"):
                        self.root.after(0, lambda: self.log(
                            "  Restart Steam to see the game in your library.\n", "info"))
                except Exception as e:
                    self.root.after(0, lambda e=e: self.log(
                        f"  Library setup error: {e}\n", "err"))

            if all_ok:
                self.root.after(0, lambda: (
                    self.log(f"\nDone! Game patched with universal proxy.\n", "ok"),
                    self.log(f"Launch the game EXE to test. Shift+Tab for Spacewar overlay.\n", "info"),
                    self.set_status("Patched!", "#a6e3a1"),
                    self.set_buttons(True)))
            else:
                self.root.after(0, lambda: (
                    self.log(f"\nDeploy had issues. Check above.\n", "warn"),
                    self.set_status("Deploy issues", "#f9e2af"),
                    self.set_buttons(True)))

        except Exception as e:
            self.root.after(0, lambda err=str(e): (
                self.log(f"\nError: {err}\n", "err"),
                self.set_status("Error", "#f38ba8"),
                self.set_buttons(True)))
        finally:
            self.building = False

    def _restore_universal_proxy(self, game_dir):
        import shutil
        gd = Path(game_dir)
        arch = self.arch_var.get()
        steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
        valve_name = "steam_api64_valve.dll" if arch == "x64" else "steam_api_valve.dll"
        self.log(f"\n[UNIVERSAL PROXY] Restoring {game_dir}\n", "info")

        restored = False
        for valve_path in gd.rglob(valve_name):
            deploy_dir = valve_path.parent
            main_dll = deploy_dir / steamapi
            shutil.copy2(str(valve_path), str(main_dll))
            valve_path.unlink()
            self.log(f"  Restored {steamapi} from {valve_name} in {deploy_dir}\n", "ok")
            restored = True

        removed = 0
        for f in ["OnlineFix.ini", "emu.log", "steam_appid.txt", "dlllist.txt",
                   "PhotonAuthBypass.dll", "PlayFabBypass.dll"]:
            for p in gd.rglob(f):
                p.unlink()
                removed += 1
                self.log(f"  Removed {p.relative_to(gd)}\n", "warn")

        status = "Restored" if restored else f"Removed {removed} files"
        self.log(f"\n{status}. Game unpatched.\n", "ok")
        self.set_status("Restored", "#a6e3a1")

    def batch_scan_games(self):
        """Scan C:\\Games for all patchable games and show their status."""
        games_root = Path("C:/Games")
        if not games_root.exists():
            messagebox.showerror("Not Found", "C:\\Games directory not found.")
            return

        self.clear_log()
        self.log("[BATCH SCAN] Scanning C:\\Games for patchable games...\n", "info")
        self.log("=" * 70 + "\n", "dim")
        self.set_status("Scanning...", "#89b4fa")
        threading.Thread(target=self._batch_scan_thread, daemon=True).start()

    def _batch_scan_thread(self):
        """Background thread for batch scanning."""
        games_root = Path("C:/Games")
        skip_folders = {"minecraft dungeons", "minecraft dungeons ii", "sm64coopdx",
                        "il 2 sturmovik 1946 4.12.2.rar"}
        results = []

        for game_folder in sorted(games_root.iterdir()):
            if not game_folder.is_dir():
                continue
            if game_folder.name.lower() in skip_folders:
                continue

            # Find steam_api DLLs recursively
            x64_dlls = list(game_folder.rglob("steam_api64.dll"))
            x86_dlls = list(game_folder.rglob("steam_api.dll"))
            # Filter out valve backups
            x64_dlls = [d for d in x64_dlls if "valve" not in d.name.lower()]
            x86_dlls = [d for d in x86_dlls if "valve" not in d.name.lower()]

            if not x64_dlls and not x86_dlls:
                continue

            # Determine arch and DLL path
            if x64_dlls:
                dll_path = x64_dlls[0]
                arch = "x64"
                valve_name = "steam_api64_valve.dll"
            else:
                dll_path = x86_dlls[0]
                arch = "x86"
                valve_name = "steam_api_valve.dll"

            # Check if patched (valve backup exists)
            valve_backup = dll_path.parent / valve_name
            is_patched = valve_backup.exists()

            # Check for OnlineFix.ini
            ini_path = dll_path.parent / "OnlineFix.ini"
            has_ini = ini_path.exists()

            # Try to get AppID
            appid = "?"
            appid_file = dll_path.parent / "steam_appid.txt"
            if appid_file.exists():
                try:
                    appid = appid_file.read_text(encoding="utf-8").strip()
                except Exception:
                    pass
            if appid == "?":
                # Try APPID_CACHE
                name_lower = game_folder.name.lower().replace("_", " ").replace("-", " ")
                appid = str(APPID_CACHE.get(name_lower, "?"))

            # Check for emu.log
            emu_log = dll_path.parent / "emu.log"
            has_log = emu_log.exists()

            # Detect engine
            engine = "Unknown"
            for data_dir in game_folder.rglob("*_Data"):
                if data_dir.is_dir() and (data_dir / "Managed").exists():
                    engine = "Unity"
                    break
            if engine == "Unknown":
                for eng in game_folder.rglob("Engine"):
                    if eng.is_dir() and (eng / "Binaries").exists():
                        engine = "UE4/UE5"
                        break
            if engine == "Unknown":
                for pck in game_folder.rglob("*.pck"):
                    engine = "Godot"
                    break

            # Detect Photon/PlayFab
            auth_info = ""
            for managed in game_folder.rglob("Managed"):
                if not managed.is_dir():
                    continue
                if any(managed.glob("PhotonRealtime.dll")) or any(managed.glob("Photon3Unity3D.dll")):
                    bypass = dll_path.parent / "PhotonAuthBypass.dll"
                    auth_info = " [Photon" + (" +bypass" if bypass.exists() else " needs bypass") + "]"
                if any(managed.glob("PlayFab*.dll")):
                    bypass = dll_path.parent / "PlayFabBypass.dll"
                    auth_info += " [PlayFab" + (" +bypass" if bypass.exists() else " needs bypass") + "]"
                break

            # Status
            if is_patched and has_ini:
                status_str = "PATCHED"
                status_color = "ok"
            elif is_patched and not has_ini:
                status_str = "PARTIAL"
                status_color = "warn"
            else:
                status_str = "UNPATCHED"
                status_color = "err"

            game_name = game_folder.name
            line = f"  {status_str:<10} {game_name:<25} {arch}  AppID:{appid:<8} {engine:<8}{auth_info}"
            self.root.after(0, lambda l=line, c=status_color: self.log(l + "\n", c))
            results.append((game_name, arch, appid, status_str, engine, dll_path))

        # Summary
        patched = sum(1 for r in results if r[3] == "PATCHED")
        unpatched = sum(1 for r in results if r[3] == "UNPATCHED")
        partial = sum(1 for r in results if r[3] == "PARTIAL")
        self.root.after(0, lambda: self.log(f"\n{'=' * 70}\n", "dim"))
        self._batch_scan_results = results
        self.root.after(0, lambda p=patched, u=unpatched, pa=partial, t=len(results): (
            self.log(f"  Found {t} games: ", "info"),
            self.log(f"{p} patched", "ok"),
            self.log(f", {u} unpatched", "err" if u else "dim"),
            self.log(f", {pa} partial\n", "warn") if pa else self.log("\n", "dim"),
            self.set_status(f"Scan: {t} games ({p} patched)", "#a6e3a1"),
        ))
        unpatchable = [r for r in results if r[3] != "PATCHED"]
        if unpatchable:
            self.root.after(0, lambda n=len(unpatchable): self.log(
                f"\n  {n} game(s) can be batch-patched. Click 'Batch Patch' to patch them.\n", "info"))

    def batch_patch_games(self):
        """Open batch patch dialog: scan C:\\Games, let user select games, patch all."""
        games_root = Path("C:/Games")
        if not games_root.exists():
            messagebox.showerror("Not Found", "C:\\Games directory not found.")
            return
        if not hasattr(self, '_batch_scan_results') or not self._batch_scan_results:
            self.log("[BATCH] Running scan first...\n", "info")
            self.clear_log()
            self.set_status("Scanning...", "#89b4fa")
            threading.Thread(target=self._batch_scan_then_dialog, daemon=True).start()
            return
        self._show_batch_patch_dialog()

    def _batch_scan_then_dialog(self):
        self._batch_scan_thread()
        self.root.after(0, self._show_batch_patch_dialog)

    def _show_batch_patch_dialog(self):
        results = getattr(self, '_batch_scan_results', [])
        if not results:
            messagebox.showinfo("Batch Patch", "No games found in C:\\Games.")
            return

        dlg = tk.Toplevel(self.root)
        dlg.title("Batch Patch — Select Games")
        dlg.geometry("650x500")
        dlg.configure(bg="#1e1e2e")
        dlg.transient(self.root)

        ttk.Label(dlg, text="Select games to patch with Universal Proxy:",
                  font=("Segoe UI", 11, "bold")).pack(padx=10, pady=(10, 4), anchor="w")

        list_frame = ttk.Frame(dlg)
        list_frame.pack(fill="both", expand=True, padx=10, pady=4)

        canvas = tk.Canvas(list_frame, bg="#181825", highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        check_vars = []
        for game_name, arch, appid, status, engine, dll_path in results:
            var = tk.BooleanVar(value=(status != "PATCHED"))
            check_vars.append((var, game_name, arch, appid, status, dll_path))
            row = ttk.Frame(inner)
            row.pack(fill="x", pady=1, padx=4)
            cb = ttk.Checkbutton(row, variable=var)
            cb.pack(side="left")
            color = "#a6e3a1" if status == "PATCHED" else "#f38ba8" if status == "UNPATCHED" else "#fab387"
            ttk.Label(row, text=f"{game_name}", font=("Segoe UI", 10)).pack(side="left", padx=(4, 8))
            ttk.Label(row, text=f"[{status}]", foreground=color,
                      font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))
            ttk.Label(row, text=f"{arch} | AppID:{appid} | {engine}",
                      foreground="#6c7086", font=("Segoe UI", 9)).pack(side="left")

        # Select/deselect buttons
        sel_frame = ttk.Frame(dlg)
        sel_frame.pack(fill="x", padx=10, pady=4)

        def select_all():
            for v, *_ in check_vars:
                v.set(True)

        def select_unpatched():
            for v, _, _, _, status, _ in check_vars:
                v.set(status != "PATCHED")

        def deselect_all():
            for v, *_ in check_vars:
                v.set(False)

        ttk.Button(sel_frame, text="Select All", command=select_all).pack(side="left", padx=(0, 4))
        ttk.Button(sel_frame, text="Unpatched Only", command=select_unpatched).pack(side="left", padx=(0, 4))
        ttk.Button(sel_frame, text="Deselect All", command=deselect_all).pack(side="left")

        progress_label = ttk.Label(dlg, text="", foreground="#6c7086", font=("Segoe UI", 9))
        progress_label.pack(padx=10, pady=2, anchor="w")
        progress_bar = ttk.Progressbar(dlg, style="green.Horizontal.TProgressbar",
                                        length=400, mode="determinate")
        progress_bar.pack(fill="x", padx=10, pady=2)

        btn_frame = ttk.Frame(dlg)
        btn_frame.pack(fill="x", padx=10, pady=(4, 10))

        def start_batch():
            selected = [(name, arch, appid, dll_path)
                        for var, name, arch, appid, status, dll_path in check_vars if var.get()]
            if not selected:
                messagebox.showinfo("Batch Patch", "No games selected.")
                return
            patch_btn.configure(state="disabled")
            threading.Thread(target=self._batch_patch_thread,
                             args=(selected, progress_label, progress_bar, dlg, patch_btn),
                             daemon=True).start()

        patch_btn = ttk.Button(btn_frame, text="Patch Selected", style="Build.TButton",
                               command=start_batch)
        patch_btn.pack(side="left", padx=(0, 8))
        ttk.Button(btn_frame, text="Close", command=dlg.destroy).pack(side="left")

    def _batch_patch_thread(self, games, progress_label, progress_bar, dlg, patch_btn):
        """Patch multiple games using Universal Proxy mode."""
        total = len(games)
        success = 0
        failed = 0

        self.root.after(0, lambda: self.clear_log())
        self.root.after(0, lambda: self.log(f"[BATCH PATCH] Patching {total} games...\n", "info"))
        self.root.after(0, lambda: self.log("=" * 70 + "\n", "dim"))

        for i, (game_name, arch, appid, dll_path) in enumerate(games):
            game_dir = dll_path.parent
            # Walk up to find game root (the folder directly under C:\Games)
            while game_dir.parent != Path("C:/Games") and game_dir.parent != game_dir:
                game_dir = game_dir.parent

            self.root.after(0, lambda n=game_name, idx=i: (
                progress_label.configure(text=f"Patching {idx+1}/{total}: {n}"),
                progress_bar.configure(value=int((idx / total) * 100)),
            ))
            self.root.after(0, lambda n=game_name: self.log(f"\n[{n}] ", "info"))

            steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
            valve_name = steamapi.replace(".dll", "_valve.dll")
            deploy_dir = dll_path.parent

            try:
                # Skip if already patched
                if (deploy_dir / valve_name).exists():
                    self.root.after(0, lambda: self.log("already patched, skipping\n", "dim"))
                    success += 1
                    continue

                # Build proxy
                self.root.after(0, lambda: self.log("building proxy... ", "dim"))
                build_args = [sys.executable, str(SCRIPT_DIR / "build_custom_emu.py"),
                              "--arch", arch]
                if appid and appid != "?":
                    build_args += ["--appid", str(appid)]
                r = subprocess.run(build_args, capture_output=True, text=True, timeout=120)
                if r.returncode != 0:
                    self.root.after(0, lambda e=r.stderr[:200]: self.log(f"BUILD FAILED: {e}\n", "err"))
                    failed += 1
                    continue

                proxy_built = BUILD_DIR / "custom_emu_build" / steamapi
                if not proxy_built.exists():
                    self.root.after(0, lambda: self.log("proxy DLL not found after build\n", "err"))
                    failed += 1
                    continue

                # Deploy
                self.root.after(0, lambda: self.log("deploying... ", "dim"))

                # Backup original
                main_dll = deploy_dir / steamapi
                valve_dll = deploy_dir / valve_name
                if main_dll.exists() and not valve_dll.exists():
                    shutil.copy2(main_dll, valve_dll)

                # Copy proxy
                shutil.copy2(proxy_built, deploy_dir / steamapi)

                # Write OnlineFix.ini
                real_id = str(appid) if appid and appid != "?" else "480"
                ini = f"[Main]\nRealAppId={real_id}\nFakeAppId=480\n\n[Misc]\nWorkshopSupport=1\nAchievementPopups=1\nEmulateTicket=0\nDisableManualDispatch=0\n"
                (deploy_dir / "OnlineFix.ini").write_text(ini, encoding="ascii")

                # Write steam_appid.txt
                (deploy_dir / "steam_appid.txt").write_text("480", encoding="ascii")

                # Deploy OnlineFix + SteamOverlay + RelayClient DLLs
                suffix = "64" if arch == "x64" else ""
                for dll_name in [f"OnlineFix{suffix}.dll", f"SteamOverlay{suffix}.dll", f"RelayClient{suffix}.dll"]:
                    src = BUILD_DIR / dll_name
                    if not src.exists():
                        src = SCRIPT_DIR / "dlls" / dll_name
                    if src.exists():
                        shutil.copy2(src, deploy_dir / dll_name)

                # dlllist.txt
                dll_list = [f"OnlineFix{suffix}.dll", f"SteamOverlay{suffix}.dll", f"RelayClient{suffix}.dll"]
                (deploy_dir / "dlllist.txt").write_text("\n".join(dll_list) + "\n")

                self.root.after(0, lambda: self.log("OK\n", "ok"))
                success += 1

            except Exception as e:
                self.root.after(0, lambda err=str(e): self.log(f"ERROR: {err}\n", "err"))
                failed += 1

        # Done
        self.root.after(0, lambda: (
            progress_bar.configure(value=100),
            progress_label.configure(text=f"Done: {success} patched, {failed} failed"),
        ))
        self.root.after(0, lambda s=success, f=failed: (
            self.log(f"\n{'=' * 70}\n", "dim"),
            self.log(f"  Batch complete: {s} patched, {f} failed\n", "ok" if f == 0 else "warn"),
            self.set_status(f"Batch: {s} patched, {f} failed", "#a6e3a1" if f == 0 else "#fab387"),
        ))
        self.root.after(0, lambda: patch_btn.configure(state="normal"))
        # Refresh scan results
        self._batch_scan_thread()

    def _restore_emu(self, game_dir):
        self.clear_log()
        self.log(f"[EMULATOR MODE] Restoring {game_dir}\n", "info")
        self.log("=" * 60 + "\n", "dim")

        temp_ini = BUILD_DIR / "emu_temp.ini"
        BUILD_DIR.mkdir(exist_ok=True)
        self._save_config_to_file(str(temp_ini))

        try:
            r = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "build_emu_mode.py"),
                 "--config", str(temp_ini), "--restore"],
                capture_output=True, text=True, timeout=60)
            self._log_output(r)
            if r.returncode == 0:
                self.set_status("Restored", "#a6e3a1")
            else:
                self.set_status("Restore failed", "#f38ba8")
        except Exception as e:
            self.log(f"\nError: {e}\n", "err")
            self.set_status("Error", "#f38ba8")


def main():
    root = tk.Tk()
    app = PatchBuilderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
