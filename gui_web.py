#!/usr/bin/env python3
"""
OpenOnlineFix — Modern Web GUI (bottle HTTP server + browser)
Wraps the same patching logic from gui.py in a modern LuaTools-style interface.
Runs a local HTTP server and opens the browser — no pywebview/.NET dependency.
"""

import json
import os
import sys
import re
import shutil
import subprocess
import threading
import time
import webbrowser
from pathlib import Path
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import parse_qs
import socketserver

SCRIPT_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = SCRIPT_DIR / "frontend"
PORT = 8271

sys.path.insert(0, str(SCRIPT_DIR))
from gui import (
    detect_sdk_version, search_steam_appid, detect_il2cpp,
    detect_ue4_shipping_dir,
)


class Api:
    def __init__(self):
        self._log_buffer = []
        self._building = False

    # --- Game scanning ---
    def scan_games(self):
        games_root = Path("C:/Games")
        if not games_root.exists():
            return []

        skip_folders = {
            "minecraft dungeons", "minecraft dungeons ii", "sm64coopdx",
            "il 2 sturmovik 1946 4.12.2.rar",
        }
        results = []
        for game_folder in sorted(games_root.iterdir()):
            if not game_folder.is_dir():
                continue
            if game_folder.name.lower() in skip_folders:
                continue

            x64_dlls = [d for d in game_folder.rglob("steam_api64.dll") if "valve" not in d.name.lower()]
            x86_dlls = [d for d in game_folder.rglob("steam_api.dll") if "valve" not in d.name.lower()]

            if not x64_dlls and not x86_dlls:
                continue

            if x64_dlls:
                dll_path = x64_dlls[0]
                arch = "x64"
                valve_name = "steam_api64_valve.dll"
            else:
                dll_path = x86_dlls[0]
                arch = "x86"
                valve_name = "steam_api_valve.dll"

            valve_backup = dll_path.parent / valve_name
            is_patched = valve_backup.exists()
            ini_path = dll_path.parent / "OnlineFix.ini"
            has_ini = ini_path.exists()

            appid = "?"
            appid_file = dll_path.parent / "steam_appid.txt"
            if appid_file.exists():
                try:
                    appid = appid_file.read_text(encoding="utf-8").strip()
                except Exception:
                    pass

            sdk_ver = ""
            try:
                sdk_ver = detect_sdk_version(str(dll_path)) or ""
            except Exception:
                pass

            engine = ""
            try:
                if detect_il2cpp(str(game_folder)):
                    engine = "Unity"
                elif detect_ue4_shipping_dir(str(game_folder)):
                    engine = "UE4/UE5"
            except Exception:
                pass

            status = "PATCHED" if is_patched else "UNPATCHED"
            if is_patched and not has_ini:
                status = "PARTIAL"

            exe_name = ""
            for f in dll_path.parent.iterdir():
                if f.suffix.lower() == ".exe" and f.name.lower() not in (
                    "unins000.exe", "dxsetup.exe", "vcredist", "setup.exe",
                    "uninstall.exe", "crashreporter.exe", "updater.exe",
                ):
                    exe_name = f.name
                    break

            results.append({
                "name": game_folder.name,
                "dir": str(dll_path.parent),
                "appid": appid,
                "arch": arch,
                "status": status,
                "engine": engine,
                "sdk": sdk_ver,
                "exe": exe_name,
                "has_ini": has_ini,
            })

        return results

    # --- Game detection ---
    def detect_game(self, game_dir):
        game_dir = Path(game_dir)
        if not game_dir.exists():
            return None

        arch = "x64"
        dll_path = None
        for d in game_dir.rglob("steam_api64.dll"):
            if "valve" not in d.name.lower():
                dll_path = d
                arch = "x64"
                break
        if not dll_path:
            for d in game_dir.rglob("steam_api.dll"):
                if "valve" not in d.name.lower():
                    dll_path = d
                    arch = "x86"
                    break

        sdk_ver = ""
        if dll_path:
            try:
                sdk_ver = detect_sdk_version(str(dll_path)) or ""
            except Exception:
                pass

        appid = ""
        appid_file = game_dir / "steam_appid.txt"
        if appid_file.exists():
            try:
                appid = appid_file.read_text(encoding="utf-8").strip()
            except Exception:
                pass

        exe_name = ""
        for f in game_dir.iterdir():
            if f.suffix.lower() == ".exe" and f.name.lower() not in (
                "unins000.exe", "dxsetup.exe", "setup.exe", "uninstall.exe",
            ):
                exe_name = f.name
                break

        return {
            "name": game_dir.name,
            "dir": str(game_dir),
            "appid": appid,
            "arch": arch,
            "sdk": sdk_ver,
            "exe": exe_name,
        }

    # --- Browse directory ---
    def browse_directory(self):
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes('-topmost', True)
            d = filedialog.askdirectory(initialdir="C:\\Games", title="Select Game Directory")
            root.destroy()
            return d if d else None
        except Exception:
            return None

    # --- AppID search ---
    def search_appid(self, name):
        results = search_steam_appid(name)
        if results:
            return str(results[0][1])
        return ""

    # --- Auto patch ---
    def auto_patch(self, opts):
        if self._building:
            return {"success": False, "error": "Already building"}
        self._building = True
        try:
            return self._do_auto_patch(opts)
        except Exception as e:
            return {"success": False, "error": str(e)}
        finally:
            self._building = False

    def _do_auto_patch(self, opts):
        game_dir = Path(opts["dir"])
        real_appid = opts["appid"]
        fake_appid = "480"
        workshop = opts.get("workshop", False)
        achievements = opts.get("achievements", True)
        unlock_dlc = opts.get("unlock_dlc", True)
        emu_ticket = opts.get("emu_ticket", False)

        x64_dlls = [d for d in game_dir.rglob("steam_api64.dll") if "valve" not in d.name.lower()]
        x86_dlls = [d for d in game_dir.rglob("steam_api.dll") if "valve" not in d.name.lower()]

        if x64_dlls:
            arch = "x64"
            steamapi = "steam_api64.dll"
            dll_path = x64_dlls[0]
        elif x86_dlls:
            arch = "x86"
            steamapi = "steam_api.dll"
            dll_path = x86_dlls[0]
        else:
            return {"success": False, "error": "No steam_api DLL found"}

        valve_name = steamapi.replace(".dll", "_valve.dll")
        deploy_dir = dll_path.parent

        self._js_log(f"[1/4] Building proxy DLL ({arch})...", "info")
        self._js_progress(10)

        build_script = SCRIPT_DIR / "build_custom_emu.py"
        if not build_script.exists():
            return {"success": False, "error": "build_custom_emu.py not found"}

        r = subprocess.run(
            [sys.executable, str(build_script), "--arch", arch],
            capture_output=True, text=True, timeout=120,
            cwd=str(SCRIPT_DIR),
        )
        if r.returncode != 0:
            self._js_log(f"Build failed: {r.stderr[-500:]}", "err")
            return {"success": False, "error": "DLL build failed"}

        built_dll = SCRIPT_DIR / "build" / steamapi
        if not built_dll.exists():
            return {"success": False, "error": f"Built DLL not found at {built_dll}"}

        self._js_log("[2/4] Backing up original DLL...", "info")
        self._js_progress(30)

        valve_dest = deploy_dir / valve_name
        if not valve_dest.exists():
            shutil.copy2(str(dll_path), str(valve_dest))
            self._js_log(f"  Backed up {steamapi} -> {valve_name}", "ok")
        else:
            self._js_log(f"  Backup already exists: {valve_name}", "dim")

        self._js_log("[3/4] Deploying proxy DLL...", "info")
        self._js_progress(60)

        shutil.copy2(str(built_dll), str(deploy_dir / steamapi))
        self._js_log(f"  Deployed {steamapi} to {deploy_dir}", "ok")

        self._js_log("[4/4] Writing config files...", "info")
        self._js_progress(80)

        appid_file = deploy_dir / "steam_appid.txt"
        appid_file.write_text(fake_appid, encoding="utf-8")
        self._js_log(f"  steam_appid.txt = {fake_appid} (Spacewar)", "ok")

        ini_lines = [
            "[Main]",
            f"RealAppId={real_appid}",
            f"FakeAppId={fake_appid}",
            "",
            "[Misc]",
        ]
        if workshop:
            ini_lines.append("WorkshopSupport=1")
        if achievements:
            ini_lines.append("AchievementPopups=1")
        if unlock_dlc:
            ini_lines.append("UnlockAllDLC=1")
        if emu_ticket:
            ini_lines.append("EmulateAuthTicket=1")

        ini_path = deploy_dir / "OnlineFix.ini"
        ini_path.write_text("\n".join(ini_lines), encoding="utf-8")
        self._js_log(f"  OnlineFix.ini written (AppID={real_appid})", "ok")

        also_dirs = [deploy_dir / "steam_settings"]
        for d in also_dirs:
            d.mkdir(exist_ok=True)
            shutil.copy2(str(ini_path), str(d / "OnlineFix.ini"))

        self._js_progress(100)
        self._js_log(f"\nPatch complete! Game is ready.", "ok")
        return {"success": True}

    # --- Deploy ---
    def deploy(self, game_dir):
        try:
            game_dir = Path(game_dir)
            x64 = list(game_dir.rglob("steam_api64.dll"))
            x86 = list(game_dir.rglob("steam_api.dll"))
            arch = "x64" if x64 else "x86"
            steamapi = "steam_api64.dll" if arch == "x64" else "steam_api.dll"
            built = SCRIPT_DIR / "build" / steamapi
            if not built.exists():
                return False
            target = (x64[0] if x64 else x86[0]).parent / steamapi
            shutil.copy2(str(built), str(target))
            return True
        except Exception:
            return False

    # --- Restore ---
    def restore(self, game_dir):
        try:
            game_dir = Path(game_dir)
            for api_name, valve_name in [
                ("steam_api64.dll", "steam_api64_valve.dll"),
                ("steam_api.dll", "steam_api_valve.dll"),
            ]:
                for valve in game_dir.rglob(valve_name):
                    target = valve.parent / api_name
                    shutil.copy2(str(valve), str(target))
                    valve.unlink()
                    ini = valve.parent / "OnlineFix.ini"
                    if ini.exists():
                        ini.unlink()
            return True
        except Exception:
            return False

    # --- Launch ---
    def launch_game(self, game_dir):
        try:
            game_dir = Path(game_dir)
            for f in game_dir.iterdir():
                if f.suffix.lower() == ".exe" and f.name.lower() not in (
                    "unins000.exe", "dxsetup.exe", "setup.exe",
                ):
                    os.startfile(str(f))
                    return True
            return False
        except Exception:
            return False

    # --- Workshop ---
    def download_mods(self, opts):
        appid = opts.get("appid", "")
        ids_str = opts.get("ids", "")
        anonymous = opts.get("anonymous", True)
        username = opts.get("username", "")

        item_ids = [x.strip() for x in re.split(r"[,;\s]+", ids_str) if x.strip().isdigit()]
        if not appid or not item_ids:
            return False

        steamcmd = self._find_steamcmd()
        if not steamcmd:
            return False

        login = "+login anonymous" if anonymous else f"+login {username}"
        for wid in item_ids:
            cmd = f'"{steamcmd}" {login} +workshop_download_item {appid} {wid} +quit'
            subprocess.run(cmd, shell=True, timeout=300)

        return True

    def get_installed_mods(self, appid):
        mods = []
        workshop_base = Path(r"C:\Program Files (x86)\Steam\steamapps\workshop\content") / str(appid)
        if not workshop_base.exists():
            cgames_workshop = Path(f"C:/Games")
            for d in cgames_workshop.rglob(f"workshop/content/{appid}"):
                workshop_base = d
                break

        if not workshop_base.exists():
            return []

        for mod_dir in sorted(workshop_base.iterdir()):
            if not mod_dir.is_dir():
                continue
            size = sum(f.stat().st_size for f in mod_dir.rglob("*") if f.is_file())
            size_str = f"{size / 1024 / 1024:.1f} MB" if size > 1024*1024 else f"{size / 1024:.0f} KB"
            mods.append({
                "id": mod_dir.name,
                "name": mod_dir.name,
                "size": size_str,
                "path": str(mod_dir),
            })
        return mods

    def open_workshop_browser(self, appid):
        import webbrowser
        webbrowser.open(f"https://steamcommunity.com/app/{appid}/workshop/")

    # --- Batch patch ---
    def batch_patch(self, dirs):
        success = 0
        total = len(dirs)
        for i, d in enumerate(dirs):
            try:
                info = self.detect_game(d)
                if info and info.get("appid"):
                    result = self.auto_patch({
                        "dir": d,
                        "appid": info["appid"],
                        "workshop": False,
                        "achievements": True,
                        "unlock_dlc": True,
                    })
                    if result.get("success"):
                        success += 1
            except Exception:
                pass
        return {"success": success, "total": total}

    # --- Helpers ---
    def _find_steamcmd(self):
        for p in [
            Path(r"C:\steamcmd\steamcmd.exe"),
            Path(r"C:\SteamCMD\steamcmd.exe"),
            SCRIPT_DIR / "steamcmd" / "steamcmd.exe",
        ]:
            if p.exists():
                return str(p)
        return None

    def _js_log(self, text, cls="dim"):
        self._log_buffer.append({"text": text, "cls": cls})

    def _js_progress(self, pct):
        self._log_buffer.append({"progress": pct})

    def get_logs(self):
        logs = list(self._log_buffer)
        self._log_buffer.clear()
        return logs


api = Api()


class ApiHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(FRONTEND_DIR), **kwargs)

    def do_GET(self):
        if self.path == "/api/scan_games":
            self._json_response(api.scan_games())
        elif self.path.startswith("/api/detect_game?"):
            qs = parse_qs(self.path.split("?", 1)[1])
            d = qs.get("dir", [""])[0]
            self._json_response(api.detect_game(d))
        elif self.path.startswith("/api/search_appid?"):
            qs = parse_qs(self.path.split("?", 1)[1])
            name = qs.get("name", [""])[0]
            self._json_response(api.search_appid(name))
        elif self.path.startswith("/api/installed_mods?"):
            qs = parse_qs(self.path.split("?", 1)[1])
            appid = qs.get("appid", [""])[0]
            self._json_response(api.get_installed_mods(appid))
        elif self.path == "/api/browse":
            self._json_response({"dir": api.browse_directory()})
        elif self.path == "/api/logs":
            self._json_response(api.get_logs())
        else:
            super().do_GET()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length else {}

        if self.path == "/api/auto_patch":
            self._json_response(api.auto_patch(body))
        elif self.path == "/api/deploy":
            self._json_response(api.deploy(body.get("dir", "")))
        elif self.path == "/api/restore":
            self._json_response(api.restore(body.get("dir", "")))
        elif self.path == "/api/launch":
            self._json_response(api.launch_game(body.get("dir", "")))
        elif self.path == "/api/download_mods":
            self._json_response(api.download_mods(body))
        elif self.path == "/api/batch_patch":
            self._json_response(api.batch_patch(body.get("dirs", [])))
        elif self.path == "/api/workshop_browser":
            api.open_workshop_browser(body.get("appid", ""))
            self._json_response(True)
        else:
            self.send_error(404)

    def _json_response(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def log_message(self, format, *args):
        pass


class ThreadedHTTPServer(socketserver.ThreadingMixIn, HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    server = ThreadedHTTPServer(("127.0.0.1", PORT), ApiHandler)
    print(f"OpenOnlineFix server running at http://127.0.0.1:{PORT}")
    print("Press Ctrl+C to stop")
    threading.Timer(0.5, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
