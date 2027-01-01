"""
OpenOnlineFix Lua Injector - Replicates LuaTools' manifest injection system.

Takes a manifest ZIP file (containing .lua + .manifest files) and installs them
into Steam's directories, exactly like LuaTools does:
  - .lua files  -> {SteamPath}/config/stplug-in/{appId}.lua
  - .manifest   -> {SteamPath}/depotcache/{name}

This makes Steam's Library UI show the game as owned (Play button instead of Buy),
enabling game downloads and workshop access.
"""

import os
import re
import sys
import shutil
import zipfile
import winreg


def get_steam_path():
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")
        path, _ = winreg.QueryValueEx(key, "InstallPath")
        winreg.CloseKey(key)
        return path
    except Exception:
        pass
    fallback = r"C:\Program Files (x86)\Steam"
    if os.path.isdir(fallback):
        return fallback
    return None


def parse_lua_file(content):
    """Parse a .lua file to extract game info."""
    info = {"app_id": None, "game_name": None, "depots": [], "manifests": []}

    for line in content.split("\n"):
        line = line.strip()
        if line.startswith("-- ") and info["game_name"] is None:
            candidate = line[3:].strip()
            if not any(x in candidate.lower() for x in ["created", "website", "build", "total", "lua", "main", "dlc", "shared", "empty", "depot"]):
                if not re.match(r"^\d+", candidate):
                    info["game_name"] = candidate

        m = re.match(r'addappid\((\d+),\s*1,\s*"([^"]+)"\)', line)
        if m:
            depot_id = int(m.group(1))
            key = m.group(2)
            info["depots"].append({"depot_id": depot_id, "key": key})
            if info["app_id"] is None:
                info["app_id"] = depot_id

        m = re.match(r'addappid\((\d+)\)$', line)
        if m:
            depot_id = int(m.group(1))
            info["depots"].append({"depot_id": depot_id, "key": None})

        m = re.match(r'setManifestid\((\d+),\s*"(\d+)",\s*(\d+)\)', line)
        if m:
            info["manifests"].append({
                "depot_id": int(m.group(1)),
                "gid": m.group(2),
                "size": int(m.group(3))
            })

    return info


def install_zip(zip_path, steam_path=None):
    """Install a manifest ZIP file like LuaTools does."""
    if steam_path is None:
        steam_path = get_steam_path()
    if steam_path is None:
        print("ERROR: Could not find Steam installation path")
        return False

    stplugin_dir = os.path.join(steam_path, "config", "stplug-in")
    depotcache_dir = os.path.join(steam_path, "depotcache")

    os.makedirs(stplugin_dir, exist_ok=True)
    os.makedirs(depotcache_dir, exist_ok=True)

    if not os.path.isfile(zip_path):
        print(f"ERROR: ZIP file not found: {zip_path}")
        return False

    try:
        zf = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile:
        print(f"ERROR: Invalid ZIP file: {zip_path}")
        return False

    lua_files = [n for n in zf.namelist() if n.endswith(".lua")]
    manifest_files = [n for n in zf.namelist() if n.endswith(".manifest")]

    if not lua_files:
        print("ERROR: No .lua file found in ZIP")
        return False

    lua_content = zf.read(lua_files[0]).decode("utf-8")
    info = parse_lua_file(lua_content)

    app_id = info["app_id"]
    game_name = info["game_name"] or str(app_id)

    print(f"Installing: {game_name} (AppID: {app_id})")
    print(f"  Depots: {len(info['depots'])}")
    print(f"  Manifests: {len(manifest_files)}")

    # Install .lua file
    lua_dest = os.path.join(stplugin_dir, f"{app_id}.lua")
    with open(lua_dest, "w", encoding="utf-8") as f:
        f.write(lua_content)
    print(f"  -> {lua_dest}")

    # Install .manifest files
    for mf in manifest_files:
        mf_dest = os.path.join(depotcache_dir, os.path.basename(mf))
        with open(mf_dest, "wb") as f:
            f.write(zf.read(mf))
        print(f"  -> {mf_dest}")

    zf.close()
    print(f"Done! {game_name} injected into Steam.")
    return True


def link_game_to_steam(app_id, game_name, game_dir, steam_path=None):
    """Create appmanifest + junction so Steam sees an existing game as installed.

    After lua injection gives ownership, this makes Steam show PLAY instead of INSTALL
    by pointing Steam's library to the game files already on disk.
    """
    if steam_path is None:
        steam_path = get_steam_path()
    if steam_path is None:
        print("ERROR: Could not find Steam installation path")
        return False

    game_dir = os.path.abspath(game_dir)
    if not os.path.isdir(game_dir):
        print(f"ERROR: Game directory not found: {game_dir}")
        return False

    steamapps = os.path.join(steam_path, "steamapps")
    common = os.path.join(steamapps, "common")
    os.makedirs(common, exist_ok=True)

    folder_name = os.path.basename(game_dir)
    link_path = os.path.join(common, folder_name)

    # Create junction if game is outside Steam's folder
    if os.path.normcase(os.path.normpath(game_dir)).startswith(
        os.path.normcase(os.path.normpath(common))
    ):
        install_dir = folder_name
    else:
        if os.path.exists(link_path):
            if os.path.isdir(link_path) and os.path.islink(link_path):
                os.remove(link_path)
            elif os.path.isdir(link_path):
                import subprocess
                result = subprocess.run(
                    ["fsutil", "reparsepoint", "query", link_path],
                    capture_output=True, text=True
                )
                if "Junction" in result.stdout or "Mount Point" in result.stdout:
                    subprocess.run(["cmd", "/c", "rmdir", link_path], capture_output=True)
                else:
                    print(f"WARNING: {link_path} exists and is not a junction, skipping")
                    install_dir = folder_name
                    link_path = None
        if link_path:
            import subprocess
            subprocess.run(
                ["cmd", "/c", "mklink", "/J", link_path, game_dir],
                capture_output=True, check=True
            )
            print(f"  Junction: {link_path} -> {game_dir}")
        install_dir = folder_name

    # Calculate total size
    total_size = 0
    for root, dirs, files in os.walk(game_dir):
        for f in files:
            try:
                total_size += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass

    import time
    now = str(int(time.time()))

    manifest_content = f'''"AppState"
{{
\t"appid"\t\t"{app_id}"
\t"Universe"\t\t"1"
\t"name"\t\t"{game_name}"
\t"StateFlags"\t\t"4"
\t"installdir"\t\t"{install_dir}"
\t"LastUpdated"\t\t"{now}"
\t"SizeOnDisk"\t\t"{total_size}"
\t"buildid"\t\t"0"
\t"LastOwner"\t\t"0"
\t"BytesToDownload"\t\t"0"
\t"BytesDownloaded"\t\t"0"
\t"BytesToStage"\t\t"0"
\t"BytesStaged"\t\t"0"
\t"AutoUpdateBehavior"\t\t"1"
\t"AllowOtherDownloadsWhileRunning"\t\t"0"
\t"UserConfig"
\t{{
\t}}
\t"MountedConfig"
\t{{
\t}}
}}
'''
    manifest_path = os.path.join(steamapps, f"appmanifest_{app_id}.acf")
    with open(manifest_path, "w", encoding="utf-8") as f:
        f.write(manifest_content)
    print(f"  Appmanifest: {manifest_path}")
    print(f"  Install dir: {install_dir} ({total_size // (1024*1024)} MB)")
    return True


def unlink_game_from_steam(app_id, steam_path=None):
    """Remove appmanifest and junction for a linked game."""
    if steam_path is None:
        steam_path = get_steam_path()
    if steam_path is None:
        return False

    steamapps = os.path.join(steam_path, "steamapps")
    manifest_path = os.path.join(steamapps, f"appmanifest_{app_id}.acf")

    # Read installdir from manifest to find junction
    install_dir = None
    if os.path.isfile(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as f:
            for line in f:
                m = re.search(r'"installdir"\s+"(.+?)"', line)
                if m:
                    install_dir = m.group(1)
                    break
        os.remove(manifest_path)

    if install_dir:
        link_path = os.path.join(steamapps, "common", install_dir)
        if os.path.isdir(link_path):
            import subprocess
            result = subprocess.run(
                ["fsutil", "reparsepoint", "query", link_path],
                capture_output=True, text=True
            )
            if "Junction" in result.stdout or "Mount Point" in result.stdout:
                subprocess.run(["cmd", "/c", "rmdir", link_path], capture_output=True)
                print(f"  Removed junction: {link_path}")

    return True


def uninstall_app(app_id, steam_path=None):
    """Remove injected lua and manifest files for an app."""
    if steam_path is None:
        steam_path = get_steam_path()
    if steam_path is None:
        return False

    stplugin_dir = os.path.join(steam_path, "config", "stplug-in")
    depotcache_dir = os.path.join(steam_path, "depotcache")

    lua_path = os.path.join(stplugin_dir, f"{app_id}.lua")
    removed = []

    if os.path.isfile(lua_path):
        with open(lua_path, "r", encoding="utf-8") as f:
            info = parse_lua_file(f.read())

        for mf in info["manifests"]:
            pattern = f"{mf['depot_id']}_{mf['gid']}.manifest"
            mf_path = os.path.join(depotcache_dir, pattern)
            if os.path.isfile(mf_path):
                os.remove(mf_path)
                removed.append(mf_path)

        os.remove(lua_path)
        removed.append(lua_path)

    print(f"Removed {len(removed)} files for AppID {app_id}")
    return True


def list_installed(steam_path=None):
    """List all lua-injected games."""
    if steam_path is None:
        steam_path = get_steam_path()
    if steam_path is None:
        return []

    stplugin_dir = os.path.join(steam_path, "config", "stplug-in")
    if not os.path.isdir(stplugin_dir):
        return []

    games = []
    for f in sorted(os.listdir(stplugin_dir)):
        if not f.endswith(".lua"):
            continue
        app_id = f.replace(".lua", "")
        try:
            with open(os.path.join(stplugin_dir, f), "r", encoding="utf-8") as fh:
                info = parse_lua_file(fh.read())
                games.append({
                    "app_id": app_id,
                    "name": info["game_name"] or app_id,
                    "depots": len(info["depots"]),
                    "manifests": len(info["manifests"])
                })
        except Exception:
            games.append({"app_id": app_id, "name": app_id, "depots": 0, "manifests": 0})

    return games


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python lua_injector.py install <zip_file>")
        print("  python lua_injector.py uninstall <app_id>")
        print("  python lua_injector.py list")
        sys.exit(1)

    cmd = sys.argv[1].lower()

    if cmd == "install" and len(sys.argv) >= 3:
        install_zip(sys.argv[2])
    elif cmd == "uninstall" and len(sys.argv) >= 3:
        uninstall_app(sys.argv[2])
    elif cmd == "list":
        games = list_installed()
        if games:
            print(f"{'AppID':>10s}  {'Depots':>6s}  {'Manifests':>9s}  Name")
            print("-" * 60)
            for g in games:
                print(f"{g['app_id']:>10s}  {g['depots']:>6d}  {g['manifests']:>9d}  {g['name']}")
        else:
            print("No lua-injected games found.")
    else:
        print("Unknown command. Use: install, uninstall, list")
