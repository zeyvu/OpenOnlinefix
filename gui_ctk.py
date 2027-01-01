"""
OpenOnlineFix — Universal Patch Tool (CustomTkinter GUI)
LuaTools-style sidebar layout with game cards, modern dark theme.
Runs as a real native desktop app — no browser, no web server.
"""
import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox
from pathlib import Path
import threading
import os
import json
import subprocess
import time
import sys
import urllib.request
import io
import hashlib
import re

try:
    from PIL import Image as PILImage
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# PyInstaller frozen exe: fix paths before importing gui
if getattr(sys, 'frozen', False):
    # When frozen, sys._MEIPASS is the temp extraction folder
    # but we want the exe's directory for SCRIPT_DIR
    _exe_dir = Path(sys.executable).parent
    # Add the temp folder to sys.path so gui.py can be found
    sys.path.insert(0, sys._MEIPASS)
    # Patch gui module's SCRIPT_DIR after import
    import gui
    gui.SCRIPT_DIR = _exe_dir
    gui.BUILD_DIR = _exe_dir / "build"

# Import backend logic from existing gui.py
from gui import (
    SCRIPT_DIR, BUILD_DIR, APPID_CACHE,
    detect_pe_arch, detect_arch, detect_injection_method,
    find_steamapi_dll, detect_sdk_version, detect_goldberg,
    search_steam_appid, run_steamless, get_oep_from_unpacked,
    get_hook_dlls, find_reference_patch, validate_deployed_dlls,
)

# When frozen, override SCRIPT_DIR to exe location
if getattr(sys, 'frozen', False):
    SCRIPT_DIR = Path(sys.executable).parent

APP_VERSION = "1.0.0"
GITHUB_REPO = "zeyvu/OpenOnlinefix"

# Image cache directory
IMG_CACHE_DIR = SCRIPT_DIR / ".img_cache"
IMG_CACHE_DIR.mkdir(exist_ok=True)


def _parse_version(v):
    """Parse '1.2.3' into tuple (1, 2, 3) for comparison."""
    try:
        return tuple(int(x) for x in v.split("."))
    except (ValueError, AttributeError):
        return (0,)


def check_for_updates():
    """Check GitHub for a newer release. Returns (latest_tag, url) or None."""
    # Try GitHub API first (works for public repos)
    try:
        api_url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
        req = urllib.request.Request(api_url, headers={
            "User-Agent": "OpenOnlineFix/1.0",
            "Accept": "application/vnd.github.v3+json"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode())
        tag = data.get("tag_name", "").lstrip("v")
        html_url = data.get("html_url", f"https://github.com/{GITHUB_REPO}/releases")
        if tag and _parse_version(tag) > _parse_version(APP_VERSION):
            return tag, html_url
    except Exception:
        pass
    # Fallback: use gh CLI (works for private repos with auth)
    try:
        result = subprocess.run(
            ["gh", "release", "view", "--repo", GITHUB_REPO, "--json", "tagName,url"],
            capture_output=True, text=True, timeout=10)
        if result.returncode == 0:
            data = json.loads(result.stdout)
            tag = data.get("tagName", "").lstrip("v")
            url = data.get("url", f"https://github.com/{GITHUB_REPO}/releases")
            if tag and _parse_version(tag) > _parse_version(APP_VERSION):
                return tag, url
    except Exception:
        pass
    return None

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# --- Colors (LuaTools-inspired dark theme) ---
C_SIDEBAR_BG = "#0d0f14"
C_SIDEBAR_HOVER = "#1a1d27"
C_SIDEBAR_ACTIVE = "#1e2230"
C_MAIN_BG = "#12141a"
C_CARD_BG = "#1a1d27"
C_CARD_HOVER = "#22263a"
C_ACCENT = "#5b7fff"
C_ACCENT_HOVER = "#7b9fff"
C_TEXT = "#e0e0e8"
C_TEXT_DIM = "#6b7280"
C_TEXT_BRIGHT = "#ffffff"
C_GREEN = "#4ade80"
C_RED = "#f87171"
C_YELLOW = "#fbbf24"
C_ORANGE = "#fb923c"
C_BORDER = "#2a2d3a"
C_INPUT_BG = "#1a1d27"
C_ENTRY_BG = "#0d0f14"

FONT_TITLE = ("Segoe UI", 22, "bold")
FONT_NAV = ("Segoe UI", 13)
FONT_NAV_SMALL = ("Segoe UI", 11)
FONT_HEADING = ("Segoe UI", 16, "bold")
FONT_BODY = ("Segoe UI", 12)
FONT_SMALL = ("Segoe UI", 10)
FONT_MONO = ("Cascadia Code", 10)

GAMES_DIR = Path("C:/Games")


class SidebarButton(ctk.CTkButton):
    """Navigation button for the sidebar."""
    def __init__(self, master, text, icon="", command=None, **kwargs):
        super().__init__(
            master,
            text=f"  {icon}  {text}" if icon else f"    {text}",
            command=command,
            anchor="w",
            height=42,
            corner_radius=8,
            font=FONT_NAV,
            fg_color="transparent",
            hover_color=C_SIDEBAR_HOVER,
            text_color=C_TEXT_DIM,
            **kwargs,
        )
        self._is_active = False

    def set_active(self, active):
        self._is_active = active
        if active:
            self.configure(fg_color=C_SIDEBAR_ACTIVE, text_color=C_TEXT_BRIGHT)
        else:
            self.configure(fg_color="transparent", text_color=C_TEXT_DIM)


def fetch_steam_header(appid, size=(292, 136)):
    """Fetch Steam header image for an AppID. Returns CTkImage or None."""
    if not HAS_PIL or not appid or appid == "—" or appid == "0":
        return None
    cache_file = IMG_CACHE_DIR / f"{appid}.jpg"
    try:
        if cache_file.exists():
            img = PILImage.open(str(cache_file))
            img.load()  # force read into memory before closing file handle
        else:
            url = f"https://cdn.akamai.steamstatic.com/steam/apps/{appid}/header.jpg"
            req = urllib.request.Request(url, headers={"User-Agent": "OpenOnlineFix/1.0"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = resp.read()
            img = PILImage.open(io.BytesIO(data))
            img.load()
            img.save(str(cache_file), "JPEG", quality=85)
        img = img.convert("RGB")
        img = img.resize(size, PILImage.LANCZOS)
        return ctk.CTkImage(light_image=img, dark_image=img, size=size)
    except Exception:
        return None


class GameCard(ctk.CTkFrame):
    """A game card widget showing cover image, name, AppID, patch status, and quick actions."""
    def __init__(self, master, game_info, on_click=None, on_launch=None,
                 on_unpatch=None, on_patch=None, ctk_image=None, **kwargs):
        super().__init__(master, corner_radius=10, fg_color=C_CARD_BG,
                         border_width=1, border_color=C_BORDER, **kwargs)
        self.game_info = game_info
        self.on_click = on_click
        self._go_to_patch_cb = on_patch
        self._ctk_image = ctk_image  # prevent GC
        self.configure(cursor="hand2")

        # Image label — always present, updated in-place when image arrives
        self._img_label = ctk.CTkLabel(self, text="", corner_radius=8, height=136)
        self._img_label.pack(fill="x", padx=6, pady=(6, 0))
        self._img_label.bind("<Button-1>", self._on_click)

        if ctk_image:
            self._img_label.configure(image=ctk_image)
        else:
            self._img_label.configure(
                text=game_info.get("name", "?")[0].upper(),
                font=("Segoe UI", 28, "bold"), text_color="#374151",
                fg_color="#1f2937", height=80)

        # Info section
        pad = ctk.CTkFrame(self, fg_color="transparent")
        pad.pack(fill="both", expand=True, padx=8, pady=(8, 6))

        name = game_info.get("name", "Unknown")
        name_label = ctk.CTkLabel(pad, text=name, font=("Segoe UI", 12, "bold"),
                                   text_color=C_TEXT_BRIGHT, anchor="w", wraplength=240)
        name_label.pack(fill="x", anchor="w")
        name_label.bind("<Button-1>", self._on_click)

        appid = game_info.get("appid", "—")
        info_text = f"App ID: {appid}"
        engine = game_info.get("engine", "")
        if engine:
            info_text += f"  •  {engine}"
        info_label = ctk.CTkLabel(pad, text=info_text, font=("Segoe UI", 9),
                                   text_color=C_TEXT_DIM, anchor="w")
        info_label.pack(fill="x", anchor="w", pady=(1, 0))
        info_label.bind("<Button-1>", self._on_click)

        # Badge row: status + backup indicator
        status = game_info.get("status", "unknown")
        badge_frame = ctk.CTkFrame(pad, fg_color="transparent")
        badge_frame.pack(fill="x", anchor="w", pady=(6, 6))

        if status == "patched":
            badge_color = C_GREEN
            badge_text = "PATCHED"
        elif status == "unpatched":
            badge_color = C_ORANGE
            badge_text = "UNPATCHED"
        else:
            badge_color = C_TEXT_DIM
            badge_text = "NO STEAM API"

        badge = ctk.CTkLabel(badge_frame, text=f" {badge_text} ", font=("Segoe UI", 9, "bold"),
                             fg_color=badge_color, text_color="#000000", corner_radius=4,
                             height=20)
        badge.pack(side="left")
        badge.bind("<Button-1>", self._on_click)

        if game_info.get("has_backup"):
            ctk.CTkLabel(badge_frame, text=" BK ", font=("Segoe UI", 8, "bold"),
                         fg_color="#374151", text_color=C_TEXT_DIM, corner_radius=4,
                         height=20).pack(side="left", padx=(4, 0))

        ctk.CTkButton(badge_frame, text="Details", width=46, height=20,
                      font=("Segoe UI", 8), corner_radius=4,
                      fg_color="#374151", hover_color="#4b5563",
                      command=lambda: self._on_click()
                      ).pack(side="right")

        # Play button row
        if game_info.get("exe"):
            action_row = ctk.CTkFrame(pad, fg_color="transparent", height=28)
            action_row.pack(fill="x", anchor="w", pady=(4, 0))
            ctk.CTkButton(action_row, text="\u25B6 Play", width=60, height=26,
                          font=("Segoe UI", 10), corner_radius=5,
                          fg_color="#059669", hover_color="#10b981",
                          command=lambda: on_launch(game_info) if on_launch else None
                          ).pack(side="left", padx=(0, 4))

        self.bind("<Button-1>", self._on_click)
        pad.bind("<Button-1>", self._on_click)
        badge_frame.bind("<Button-1>", self._on_click)

        self.bind("<Enter>", lambda e: self.configure(fg_color=C_CARD_HOVER))
        self.bind("<Leave>", lambda e: self.configure(fg_color=C_CARD_BG))

        # Right-click context menu — lazy-created on first use
        self._ctx_menu = None
        self._on_launch = on_launch
        self._on_unpatch = on_unpatch
        self._status = status

        self.bind("<Button-3>", self._show_ctx_menu)
        self._img_label.bind("<Button-3>", self._show_ctx_menu)
        pad.bind("<Button-3>", self._show_ctx_menu)
        badge_frame.bind("<Button-3>", self._show_ctx_menu)

    def _copy_appid(self, game_info):
        appid = str(game_info.get("appid", ""))
        if appid and appid != "\u2014":
            self.clipboard_clear()
            self.clipboard_append(appid)

    def _show_ctx_menu(self, event):
        if self._ctx_menu is None:
            gi = self.game_info
            self._ctx_menu = tk.Menu(self, tearoff=0, bg="#1a1d27", fg="#e0e0e8",
                                     activebackground="#374151", activeforeground="#ffffff",
                                     font=("Segoe UI", 10))
            self._ctx_menu.add_command(label="\u25B6  Launch Game",
                                       command=lambda: self._on_launch(gi) if self._on_launch else None)
            self._ctx_menu.add_command(label="\u2139  View Details",
                                       command=lambda: self._on_click())
            self._ctx_menu.add_separator()
            self._ctx_menu.add_command(label="\U0001F4C2  Open Folder",
                                       command=lambda: os.startfile(gi.get("path", "")) if gi.get("path") else None)
            self._ctx_menu.add_command(label="\U0001F4CB  Copy App ID",
                                       command=lambda: self._copy_appid(gi))
            self._ctx_menu.add_separator()
            if self._status in ("unpatched", "unknown"):
                self._ctx_menu.add_command(label="\U0001F527  Patch Game",
                                           command=lambda: self._go_to_patch_cb(gi) if self._go_to_patch_cb else None)
            elif self._status == "patched":
                self._ctx_menu.add_command(label="\u21A9  Unpatch Game",
                                           command=lambda: self._on_unpatch(gi) if self._on_unpatch else None)
        try:
            self._ctx_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._ctx_menu.grab_release()

    def set_image(self, ctk_image):
        """Update the card image in-place without rebuilding."""
        self._ctk_image = ctk_image
        self._img_label.configure(image=ctk_image, text="", fg_color="transparent",
                                   height=136)

    def _on_click(self, event=None):
        if self.on_click:
            self.on_click(self.game_info)


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"OpenOnlineFix v{APP_VERSION} - by FatBoy Repacks")
        self.geometry("1100x720")
        self.minsize(900, 600)
        self.configure(fg_color=C_MAIN_BG)

        # Set window icon (check bundled location first, then script dir)
        icon_path = None
        if getattr(sys, 'frozen', False):
            _bundled = Path(sys._MEIPASS) / "icon.ico"
            if _bundled.exists():
                icon_path = _bundled
        if not icon_path:
            icon_path = SCRIPT_DIR / "icon.ico"
        if icon_path and icon_path.exists():
            self.iconbitmap(str(icon_path))
            self.after(200, lambda: self.iconbitmap(str(icon_path)))

        # State
        self.games = []
        self._image_cache = {}  # appid -> CTkImage
        self.selected_game = None
        self._search_after_id = None  # debounce timer for search
        self._sort_mode = "name"  # name, status, appid
        self._filter_tab = "all"  # all, patched, unpatched, broken
        self.mode_var = tk.StringVar(value="universal_proxy")
        self.game_dir = tk.StringVar(value="")
        self.game_name = tk.StringVar(value="")
        self.game_exe = tk.StringVar(value="")
        self.real_appid = tk.StringVar(value="")
        self.fake_appid = tk.StringVar(value="480")
        self.arch_var = tk.StringVar(value="x64")

        # Universal Proxy settings
        self.up_unlock_dlc = tk.BooleanVar(value=True)
        self.up_emulate_ticket = tk.BooleanVar(value=False)
        self.up_achievements = tk.BooleanVar(value=True)
        self.up_add_to_library = tk.BooleanVar(value=False)
        self.up_language = tk.StringVar(value="english")
        self.up_extra_dlls = tk.StringVar(value="")
        self.up_disable_manual_dispatch = tk.BooleanVar(value=False)

        # Emulator settings
        self.persona_name = tk.StringVar(value="Player")
        self.language = tk.StringVar(value="english")
        self.steam_id = tk.StringVar(value="76561198000000001")
        self.listen_port = tk.StringVar(value="47584")
        self.disable_overlay = tk.BooleanVar(value=False)
        self.offline_mode = tk.BooleanVar(value=False)
        self.disable_networking = tk.BooleanVar(value=False)

        # Relay
        self.relay_server = tk.StringVar(value="127.0.0.1")
        self.relay_port = tk.StringVar(value="1337")
        self.relay_enabled = tk.BooleanVar(value=True)
        self._relay_process = None

        # Workshop
        self.ws_appid = tk.StringVar(value="")
        self.ws_item_ids = tk.StringVar(value="")
        self.ws_anonymous = tk.BooleanVar(value=True)
        self.ws_username = tk.StringVar(value="")

        # Build the layout
        self._build_sidebar()
        self._build_pages()

        # Start on Games page
        self._show_page("games")

        # Auto-scan games
        self.after(500, self._scan_games_thread)

        # Check for updates in background
        self.after(1000, self._check_updates_thread)

    # ─── Sidebar ───────────────────────────────────────────────
    def _build_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, width=200, corner_radius=0, fg_color=C_SIDEBAR_BG)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        # Logo / title
        logo_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        logo_frame.pack(fill="x", padx=16, pady=(20, 24))
        ctk.CTkLabel(logo_frame, text="OpenOnlineFix",
                     font=("Segoe UI", 16, "bold"), text_color=C_ACCENT).pack(anchor="w")

        # Nav buttons
        self.nav_buttons = {}
        nav_items = [
            ("games", "Games", "\U0001F3AE"),
            ("patch", "Patch Game", "\U0001F527"),
            ("workshop", "Workshop", "\U0001F4E6"),
        ]
        for key, label, icon in nav_items:
            btn = SidebarButton(self.sidebar, text=label, icon=icon,
                                command=lambda k=key: self._show_page(k))
            btn.pack(fill="x", padx=10, pady=2)
            self.nav_buttons[key] = btn

        # Spacer
        spacer = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        spacer.pack(fill="both", expand=True)

        # Bottom section — Settings button above relay status
        sep = ctk.CTkFrame(self.sidebar, height=1, fg_color=C_BORDER)
        sep.pack(fill="x", padx=16, pady=(0, 8))

        settings_btn = SidebarButton(self.sidebar, text="Settings", icon="\u2699",
                                      command=lambda: self._show_page("settings"))
        settings_btn.pack(fill="x", padx=10, pady=(0, 4))
        self.nav_buttons["settings"] = settings_btn

        self.relay_status_sidebar = ctk.CTkLabel(
            self.sidebar, text="Relay: Stopped", font=FONT_NAV_SMALL,
            text_color=C_TEXT_DIM, anchor="w")
        self.relay_status_sidebar.pack(fill="x", padx=20, pady=2)

        self.ver_label = ctk.CTkLabel(self.sidebar, text=f"v{APP_VERSION} — Universal Patch",
                                      font=("Segoe UI", 9), text_color="#3a3d4a", anchor="w")
        self.ver_label.pack(fill="x", padx=20, pady=(4, 16))

    # ─── Update Check ─────────────────────────────────────────
    def _check_updates_thread(self):
        threading.Thread(target=self._check_updates, daemon=True).start()

    def _check_updates(self):
        result = check_for_updates()
        if result:
            tag, url = result
            self.after(0, lambda: self._show_update_banner(tag, url))

    def _show_update_banner(self, tag, url):
        self._update_url = url
        self._update_tag = tag
        self._update_banner = ctk.CTkFrame(self.main_container, fg_color="#1e3a5f",
                                            corner_radius=8, height=40)
        self._update_banner.pack(fill="x", padx=20, pady=(12, 0), before=list(self.pages.values())[0])

        inner = ctk.CTkFrame(self._update_banner, fg_color="transparent")
        inner.pack(fill="x", padx=16, pady=8)

        ctk.CTkLabel(inner, text=f"\u2B06  New version v{tag} available!",
                     font=("Segoe UI", 12, "bold"), text_color="#7bb8ff").pack(side="left")

        self._update_btn = ctk.CTkButton(inner, text="Update Now", width=110, height=28,
                      font=("Segoe UI", 11, "bold"), fg_color="#059669", hover_color="#10b981",
                      corner_radius=6,
                      command=lambda: self._do_update(tag))
        self._update_btn.pack(side="right", padx=(8, 0))

        ctk.CTkButton(inner, text="\u2715", width=28, height=28,
                      font=("Segoe UI", 12), fg_color="transparent", hover_color="#2a4a6f",
                      corner_radius=6,
                      command=self._update_banner.destroy).pack(side="right")

        self.ver_label.configure(text=f"v{APP_VERSION} — Update available!",
                                 text_color=C_YELLOW)

    def _do_update(self, tag):
        """Download latest release from GitHub and replace local files."""
        self._update_btn.configure(text="Updating...", state="disabled",
                                    fg_color="#374151")
        threading.Thread(target=self._update_worker, args=(tag,), daemon=True).start()

    def _update_worker(self, tag):
        import tempfile
        try:
            if getattr(sys, 'frozen', False):
                self._update_frozen(tag)
            else:
                self._update_scripts(tag)
        except Exception as e:
            self.after(0, lambda: self._update_failed(str(e)))

    def _update_frozen(self, tag):
        """Update the .exe: download new exe from release assets."""
        import tempfile
        tmp_exe = Path(tempfile.gettempdir()) / f"OpenOnlineFix_v{tag}.exe"
        current_exe = Path(sys.executable)
        old_exe = current_exe.with_suffix(".old.exe")

        downloaded = False
        # Try gh CLI (works for private repos)
        try:
            result = subprocess.run(
                ["gh", "release", "download", f"v{tag}", "--repo", GITHUB_REPO,
                 "--pattern", "OpenOnlineFix.exe", "--output", str(tmp_exe), "--clobber"],
                capture_output=True, text=True, timeout=120)
            if result.returncode == 0 and tmp_exe.exists() and tmp_exe.stat().st_size > 1_000_000:
                downloaded = True
        except Exception:
            pass

        # Try direct download from GitHub release
        if not downloaded:
            try:
                url = f"https://github.com/{GITHUB_REPO}/releases/download/v{tag}/OpenOnlineFix.exe"
                req = urllib.request.Request(url, headers={"User-Agent": "OpenOnlineFix/1.0"})
                with urllib.request.urlopen(req, timeout=120) as resp:
                    tmp_exe.write_bytes(resp.read())
                if tmp_exe.exists() and tmp_exe.stat().st_size > 1_000_000:
                    downloaded = True
            except Exception:
                pass

        if not downloaded:
            self.after(0, lambda: self._update_failed("Could not download new .exe"))
            return

        # Rename current exe -> .old, move new one in
        try:
            old_exe.unlink(missing_ok=True)
            current_exe.rename(old_exe)
            import shutil
            shutil.move(str(tmp_exe), str(current_exe))
        except Exception as e:
            # Restore if rename failed
            if old_exe.exists() and not current_exe.exists():
                old_exe.rename(current_exe)
            self.after(0, lambda: self._update_failed(f"Replace failed: {e}"))
            return

        self.after(0, lambda: self._update_success(tag, ["OpenOnlineFix.exe"]))

    def _update_scripts(self, tag):
        """Update Python source files from GitHub release archive."""
        import tempfile, zipfile
        zip_url = f"https://github.com/{GITHUB_REPO}/archive/refs/tags/v{tag}.zip"
        tmp_zip = Path(tempfile.gettempdir()) / f"openonlinefix_v{tag}.zip"

        downloaded = False
        try:
            req = urllib.request.Request(zip_url, headers={"User-Agent": "OpenOnlineFix/1.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                tmp_zip.write_bytes(resp.read())
            downloaded = True
        except Exception:
            pass

        if not downloaded:
            try:
                result = subprocess.run(
                    ["gh", "release", "download", f"v{tag}", "--repo", GITHUB_REPO,
                     "--archive", "zip", "--output", str(tmp_zip)],
                    capture_output=True, text=True, timeout=60)
                if result.returncode == 0:
                    downloaded = True
            except Exception:
                pass

        if not downloaded:
            self.after(0, lambda: self._update_failed("Download failed"))
            return

        with zipfile.ZipFile(str(tmp_zip), 'r') as zf:
            names = zf.namelist()
            root_prefix = names[0].split("/")[0] + "/" if names else ""
            update_files = ["gui_ctk.py", "gui.py", "build_custom_emu.py",
                            "relay_server.py", "relay_client.py"]
            updated = []
            for uf in update_files:
                zip_path = root_prefix + uf
                if zip_path in names:
                    data = zf.read(zip_path)
                    target = SCRIPT_DIR / uf
                    target.write_bytes(data)
                    updated.append(uf)

        tmp_zip.unlink(missing_ok=True)
        if updated:
            self.after(0, lambda: self._update_success(tag, updated))
        else:
            self.after(0, lambda: self._update_failed("No files found in release"))

    def _update_success(self, tag, files):
        self._update_btn.configure(text="\u2713 Updated!", fg_color="#059669",
                                    state="normal")
        self.ver_label.configure(text=f"v{tag} — Restart to apply",
                                 text_color=C_GREEN)
        messagebox.showinfo("Update Complete",
                            f"Updated to v{tag}!\n\n"
                            f"Files updated: {', '.join(files)}\n\n"
                            f"Restart the app to apply changes.")

    def _update_failed(self, reason):
        self._update_btn.configure(text="Retry", state="normal",
                                    fg_color="#dc2626")
        messagebox.showerror("Update Failed",
                             f"Could not update: {reason}\n\n"
                             f"You can update manually from GitHub.")

    # ─── Pages ─────────────────────────────────────────────────
    def _build_pages(self):
        self.main_container = ctk.CTkFrame(self, corner_radius=0, fg_color=C_MAIN_BG)
        self.main_container.pack(side="right", fill="both", expand=True)

        self.pages = {}
        self.pages["games"] = self._build_games_page()
        self.pages["patch"] = self._build_patch_page()
        self.pages["workshop"] = self._build_workshop_page()
        self.pages["settings"] = self._build_settings_page()

    def _show_page(self, page_key):
        if getattr(self, '_current_page', None) == page_key:
            return
        self._current_page = page_key
        for key, btn in self.nav_buttons.items():
            btn.set_active(key == page_key)
        for key, frame in self.pages.items():
            if key == page_key:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()

    # ─── Games Page ────────────────────────────────────────────
    def _build_games_page(self):
        page = ctk.CTkFrame(self.main_container, fg_color=C_MAIN_BG, corner_radius=0)

        # Header
        header = ctk.CTkFrame(page, fg_color="transparent")
        header.pack(fill="x", padx=28, pady=(24, 16))

        ctk.CTkLabel(header, text="Games", font=FONT_TITLE,
                     text_color=C_TEXT_BRIGHT).pack(side="left")

        # Buttons row
        btn_row = ctk.CTkFrame(header, fg_color="transparent")
        btn_row.pack(side="right")

        ctk.CTkButton(btn_row, text="Scan Games", font=FONT_BODY,
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                      height=36, corner_radius=8,
                      command=self._scan_games_thread).pack(side="left", padx=(0, 8))

        ctk.CTkButton(btn_row, text="Add Game Folder", font=FONT_BODY,
                      fg_color="#374151", hover_color="#4b5563",
                      height=36, corner_radius=8,
                      command=self._add_game_folder).pack(side="left", padx=(0, 8))

        ctk.CTkButton(btn_row, text="Batch Patch All", font=FONT_BODY,
                      fg_color="#374151", hover_color="#4b5563",
                      height=36, corner_radius=8,
                      command=self._batch_patch).pack(side="left")

        # Search + Sort row
        search_frame = ctk.CTkFrame(page, fg_color="transparent")
        search_frame.pack(fill="x", padx=28, pady=(0, 10))

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._debounced_filter())
        search_entry = ctk.CTkEntry(search_frame, textvariable=self.search_var,
                                    placeholder_text="\U0001F50D  Search by name or App ID...",
                                    font=FONT_BODY, height=40, corner_radius=8,
                                    fg_color=C_ENTRY_BG, border_color=C_BORDER)
        search_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.sort_menu = ctk.CTkOptionMenu(
            search_frame, values=["Name", "Status", "App ID"],
            width=120, height=40, corner_radius=8,
            fg_color=C_ENTRY_BG, button_color="#374151", button_hover_color="#4b5563",
            font=FONT_BODY, command=self._on_sort_change)
        self.sort_menu.set("Name")
        self.sort_menu.pack(side="right")

        # Filter tabs
        filter_frame = ctk.CTkFrame(page, fg_color="transparent")
        filter_frame.pack(fill="x", padx=28, pady=(0, 8))

        self._filter_tab = "all"
        self._filter_buttons = {}
        for tab_name, tab_label in [("all", "All"), ("patched", "Patched"),
                                     ("unpatched", "Unpatched"), ("broken", "No Steam API")]:
            btn = ctk.CTkButton(
                filter_frame, text=tab_label, width=90, height=30,
                corner_radius=6, font=("Segoe UI", 11),
                fg_color=C_ACCENT if tab_name == "all" else "transparent",
                hover_color=C_ACCENT_HOVER if tab_name == "all" else C_SIDEBAR_HOVER,
                text_color=C_TEXT_BRIGHT if tab_name == "all" else C_TEXT_DIM,
                command=lambda t=tab_name: self._set_filter_tab(t))
            btn.pack(side="left", padx=(0, 4))
            self._filter_buttons[tab_name] = btn

        # Drag & drop hint
        self._drop_zone = ctk.CTkFrame(page, fg_color="transparent", height=0)
        self._drop_zone.pack(fill="x", padx=28)

        # Games grid (scrollable)
        self.games_scroll = ctk.CTkScrollableFrame(page, fg_color=C_MAIN_BG,
                                                    corner_radius=0)
        self.games_scroll.pack(fill="both", expand=True, padx=24, pady=(0, 16))

        # Enable drag & drop (tkinter dnd via file drop on the window)
        try:
            page.drop_target_register("DND_Files")
            page.dnd_bind("<<Drop>>", self._on_drop_files)
        except Exception:
            pass

        # Status bar with game count
        status_bar = ctk.CTkFrame(page, fg_color=C_CARD_BG, corner_radius=8, height=32)
        status_bar.pack(fill="x", padx=24, pady=(4, 10))
        status_inner = ctk.CTkFrame(status_bar, fg_color="transparent")
        status_inner.pack(fill="x", padx=12, pady=6)
        self.games_status = ctk.CTkLabel(status_inner, text="Scanning...", font=FONT_SMALL,
                                         text_color=C_TEXT_DIM, anchor="w")
        self.games_status.pack(side="left")
        self.games_loading = ctk.CTkLabel(status_inner, text="", font=FONT_SMALL,
                                           text_color=C_TEXT_DIM, anchor="e")
        self.games_loading.pack(side="right")

        return page

    def _debounced_filter(self):
        if self._search_after_id:
            self.after_cancel(self._search_after_id)
        self._search_after_id = self.after(200, self._filter_games)

    def _set_filter_tab(self, tab):
        self._filter_tab = tab
        for name, btn in self._filter_buttons.items():
            if name == tab:
                btn.configure(fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                              text_color=C_TEXT_BRIGHT)
            else:
                btn.configure(fg_color="transparent", hover_color=C_SIDEBAR_HOVER,
                              text_color=C_TEXT_DIM)
        self._filter_games()

    def _on_sort_change(self, choice):
        self._sort_mode = choice.lower().replace(" ", "_").replace("app_id", "appid")
        self._filter_games()

    def _sort_games(self, games):
        if self._sort_mode == "status":
            order = {"unpatched": 0, "patched": 1, "unknown": 2}
            return sorted(games, key=lambda g: (order.get(g.get("status", "unknown"), 2), g.get("name", "").lower()))
        elif self._sort_mode == "appid":
            def appid_key(g):
                a = g.get("appid", "0")
                try:
                    return int(a)
                except (ValueError, TypeError):
                    return 999999999
            return sorted(games, key=appid_key)
        return sorted(games, key=lambda g: g.get("name", "").lower())

    def _on_drop_files(self, event):
        paths = self.tk.splitlist(event.data)
        added = 0
        if not hasattr(self, '_extra_game_dirs'):
            self._extra_game_dirs = set()
        for p in paths:
            p = Path(p)
            if p.is_dir():
                self._extra_game_dirs.add(str(p))
                added += 1
        if added:
            self._scan_games_thread()

    def _build_all_cards(self):
        """Build all cards once. Called after scan completes."""
        for w in self.games_scroll.winfo_children():
            w.destroy()
        self._card_widgets = {}
        self._all_cards = []
        self._hint_frames = []

        if not self.games:
            hint = ctk.CTkFrame(self.games_scroll, fg_color="transparent")
            hint.pack(expand=True, pady=60)
            ctk.CTkLabel(hint, text="No games found",
                         font=("Segoe UI", 18, "bold"), text_color=C_TEXT_DIM).pack()
            ctk.CTkLabel(hint, text="Click 'Scan Games' or drag a game folder here",
                         font=FONT_BODY, text_color="#3a3d4a").pack(pady=(8, 0))
            ctk.CTkLabel(hint, text="\U0001F4C2  Drag & Drop game folders to add them",
                         font=FONT_BODY, text_color="#3a3d4a").pack(pady=(4, 0))
            return

        for game in self.games:
            img = self._image_cache.get(game.get("appid", ""))
            card = GameCard(self.games_scroll, game, on_click=self._on_game_click,
                           on_launch=self._quick_launch, on_unpatch=self._quick_unpatch,
                           on_patch=self._go_to_patch, ctk_image=img)
            key = game.get("appid", game.get("name", ""))
            self._card_widgets[key] = card
            self._all_cards.append((game, card))

        self._relayout_grid()

    def _relayout_grid(self, games=None):
        """Re-layout visible cards into grid. Fast — no widget creation."""
        if games is None:
            display = self._sort_games(self.games)
        else:
            display = games

        # Hide all cards
        for game, card in getattr(self, '_all_cards', []):
            card.grid_forget()

        # Remove any hint frames from previous empty-filter state
        for rf in getattr(self, '_hint_frames', []):
            try:
                rf.destroy()
            except Exception:
                pass
        self._hint_frames = []

        # Build lookup
        card_lookup = {}
        for game, card in getattr(self, '_all_cards', []):
            key = game.get("appid", game.get("name", ""))
            card_lookup[key] = card

        visible_cards = []
        for g in display:
            key = g.get("appid", g.get("name", ""))
            card = card_lookup.get(key)
            if card:
                visible_cards.append(card)

        if not visible_cards:
            hint = ctk.CTkFrame(self.games_scroll, fg_color="transparent")
            hint.pack(expand=True, pady=60)
            self._hint_frames = [hint]
            ctk.CTkLabel(hint, text="No games match filter",
                         font=("Segoe UI", 16, "bold"), text_color=C_TEXT_DIM).pack()
            self._update_status_bar(display)
            return

        # Grid cards directly in scroll frame — 3 columns
        cols = 3
        for c in range(cols):
            self.games_scroll.columnconfigure(c, weight=1, uniform="card")

        for i, card in enumerate(visible_cards):
            r, c = divmod(i, cols)
            card.grid(row=r, column=c, padx=6, pady=4, sticky="nsew")

        self._update_status_bar(display)

    def _update_status_bar(self, display):
        patched = sum(1 for g in display if g.get("status") == "patched")
        unpatched = sum(1 for g in display if g.get("status") == "unpatched")
        no_api = sum(1 for g in display if g.get("status") not in ("patched", "unpatched"))
        total = len(display)
        all_total = len(self.games)
        shown = f"Showing {total}/{all_total}" if total != all_total else f"{total} games"
        self.games_status.configure(
            text=f"{shown}  \u2502  \u2705 {patched} patched  \u2502  \u26A0 {unpatched} unpatched  \u2502  \u274C {no_api} no API")

    def _populate_games_grid(self, games=None):
        """Compatibility wrapper — rebuilds cards if needed, else just relayouts."""
        if not getattr(self, '_all_cards', None) or len(self._all_cards) != len(self.games):
            self._build_all_cards()
        self._relayout_grid(games)

    def _filter_games(self):
        self._search_after_id = None
        result = list(self.games)

        # Apply tab filter
        tab = getattr(self, '_filter_tab', 'all')
        if tab == "patched":
            result = [g for g in result if g.get("status") == "patched"]
        elif tab == "unpatched":
            result = [g for g in result if g.get("status") == "unpatched"]
        elif tab == "broken":
            result = [g for g in result if g.get("status") == "unknown"]

        # Apply search filter
        query = self.search_var.get().lower().strip()
        if query:
            result = [g for g in result if
                      query in g.get("name", "").lower() or
                      query in str(g.get("appid", ""))]

        self._populate_games_grid(self._sort_games(result))

    def _add_game_folder(self):
        """Let user add a single game folder from anywhere on disk."""
        from tkinter import filedialog
        folder = filedialog.askdirectory(title="Select a game folder")
        if not folder:
            return
        folder = Path(folder)
        if not folder.is_dir():
            return
        # Add to extra_game_dirs and rescan
        if not hasattr(self, '_extra_game_dirs'):
            self._extra_game_dirs = set()
        self._extra_game_dirs.add(str(folder))
        self._scan_games_thread()

    def _on_game_click(self, game_info=None):
        if game_info is None:
            return
        self.selected_game = game_info
        self._show_game_details(game_info)

    def _go_to_patch(self, game_info):
        self.game_dir.set(game_info.get("path", ""))
        self.game_name.set(game_info.get("name", ""))
        self.game_exe.set(game_info.get("exe", ""))
        appid = str(game_info.get("appid", ""))
        if appid and appid != "\u2014":
            self.real_appid.set(appid)
            self.ws_appid.set(appid)
        else:
            self.real_appid.set("")
            self.ws_appid.set("")
        self._show_page("patch")
        self._detect_game()

    def _quick_launch(self, game_info):
        exe = game_info.get("exe", "")
        gd = game_info.get("path", "")
        if not exe or not gd:
            return
        exe_path = Path(gd) / exe
        if exe_path.exists():
            try:
                subprocess.Popen([str(exe_path)], cwd=gd)
            except Exception:
                pass

    def _get_steam_path(self):
        """Get the main Steam installation path."""
        candidates = [
            Path("C:/Program Files (x86)/Steam"),
            Path("C:/Program Files/Steam"),
            Path.home() / "Steam",
        ]
        for p in candidates:
            if (p / "steam.exe").exists():
                return p
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\WOW6432Node\Valve\Steam")
            val, _ = winreg.QueryValueEx(key, "InstallPath")
            winreg.CloseKey(key)
            if Path(val).exists():
                return Path(val)
        except Exception:
            pass
        return None

    def _is_in_steam_library(self, appid):
        """Check if an appmanifest exists for this appid in Steam."""
        steam = self._get_steam_path()
        if not steam:
            return False
        manifest = steam / "steamapps" / f"appmanifest_{appid}.acf"
        return manifest.exists()

    def _add_to_steam_library(self, game_info):
        """Create a minimal appmanifest so Steam shows the game in the library."""
        steam = self._get_steam_path()
        if not steam:
            messagebox.showerror("Steam Library", "Could not find Steam installation.")
            return
        appid = game_info.get("appid", "")
        name = game_info.get("name", "Unknown")
        gd = game_info.get("path", "")
        if not appid:
            messagebox.showerror("Steam Library", "No AppID found for this game.")
            return
        installdir = Path(gd).name if gd else name.replace(" ", "_")
        manifest = steam / "steamapps" / f"appmanifest_{appid}.acf"
        content = f'''"AppState"
{{
\t"appid"\t\t"{appid}"
\t"Universe"\t\t"1"
\t"name"\t\t"{name}"
\t"StateFlags"\t\t"4"
\t"installdir"\t\t"{installdir}"
\t"LastUpdated"\t\t"0"
\t"SizeOnDisk"\t\t"0"
\t"AutoUpdateBehavior"\t\t"2"
\t"UserConfig"
\t{{
\t}}
}}
'''
        manifest.write_text(content)
        messagebox.showinfo("Steam Library",
                            f"Added {name} to Steam Library.\nRestart Steam to see it.")

    def _remove_from_steam_library(self, game_info):
        """Remove the appmanifest for this game from Steam."""
        steam = self._get_steam_path()
        if not steam:
            return
        appid = game_info.get("appid", "")
        name = game_info.get("name", "Unknown")
        if not appid:
            return
        manifest = steam / "steamapps" / f"appmanifest_{appid}.acf"
        if manifest.exists():
            if not messagebox.askyesno("Steam Library",
                                       f"Remove {name} (AppID {appid}) from Steam Library?"):
                return
            manifest.unlink()
            messagebox.showinfo("Steam Library",
                                f"Removed {name} from Steam Library.\nRestart Steam to update.")
        else:
            messagebox.showinfo("Steam Library", f"{name} is not in Steam Library.")

    def _quick_unpatch(self, game_info):
        gd = game_info.get("path", "")
        name = game_info.get("name", "Unknown")
        if not gd or not Path(gd).exists():
            return
        if not messagebox.askyesno("Unpatch", f"Remove patch from {name}?"):
            return
        gd_path = Path(gd)
        import shutil
        # Restore backups recursively
        for suffix in ["_valve.dll", "_o.dll"]:
            for backup in gd_path.rglob(f"*{suffix}"):
                original_name = backup.name.replace(suffix, ".dll")
                orig = backup.parent / original_name
                shutil.copy2(str(backup), str(orig))
                backup.unlink()
        # Remove patch files
        for pf in ["OnlineFix.ini", "OnlineFix64.dll", "OnlineFix.dll",
                    "StubDRM64.dll", "StubDRM.dll", "dlllist.txt",
                    "SteamOverlay64.dll", "SteamOverlay.dll",
                    "RelayClient64.dll", "RelayClient.dll",
                    "steam_appid.txt"]:
            for found in gd_path.rglob(pf):
                found.unlink(missing_ok=True)
        # Also remove appmanifest from Steam library if it exists
        appid = game_info.get("appid", "")
        if appid:
            steam = self._get_steam_path()
            if steam:
                manifest = steam / "steamapps" / f"appmanifest_{appid}.acf"
                if manifest.exists():
                    manifest.unlink(missing_ok=True)
        messagebox.showinfo("Unpatch", f"{name} has been unpatched.")
        self._scan_games_thread()

    def _show_game_details(self, game_info):
        """Show a details panel/dialog for the selected game."""
        win = ctk.CTkToplevel(self)
        win.title(f"Game Details — {game_info.get('name', 'Unknown')}")
        win.geometry("520x580")
        win.configure(fg_color=C_MAIN_BG)
        win.transient(self)
        win.grab_set()
        win.resizable(False, False)

        scroll = ctk.CTkScrollableFrame(win, fg_color=C_MAIN_BG)
        scroll.pack(fill="both", expand=True, padx=16, pady=16)

        # Header with image
        appid = game_info.get("appid", "\u2014")
        img = self._image_cache.get(appid)
        if img:
            ctk.CTkLabel(scroll, text="", image=img).pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(scroll, text=game_info.get("name", "Unknown"),
                     font=("Segoe UI", 20, "bold"), text_color=C_TEXT_BRIGHT,
                     anchor="w").pack(fill="x")

        # Info card — basic info shown instantly
        info_card = ctk.CTkFrame(scroll, fg_color=C_CARD_BG, corner_radius=10,
                                  border_width=1, border_color=C_BORDER)
        info_card.pack(fill="x", pady=(12, 8))
        info_inner = ctk.CTkFrame(info_card, fg_color="transparent")
        info_inner.pack(fill="x", padx=16, pady=12)

        gd_path = Path(game_info.get("path", ""))
        details = [
            ("App ID", appid),
            ("Directory", str(gd_path)),
            ("Executable", game_info.get("exe", "\u2014")),
            ("Engine", game_info.get("engine", "\u2014") or "\u2014"),
            ("Status", game_info.get("status", "unknown").upper()),
            ("Backup", "Yes" if game_info.get("has_backup") else "No"),
        ]

        for label, value in details:
            row = ctk.CTkFrame(info_inner, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=f"{label}:", font=("Segoe UI", 11, "bold"),
                         text_color=C_TEXT_DIM, width=130, anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=str(value), font=("Segoe UI", 11),
                         text_color=C_TEXT, anchor="w", wraplength=330).pack(
                side="left", fill="x", expand=True)

        # DLLs + advanced info — loaded async
        dll_card = ctk.CTkFrame(scroll, fg_color=C_CARD_BG, corner_radius=10,
                                 border_width=1, border_color=C_BORDER)
        dll_card.pack(fill="x", pady=(4, 8))
        dll_inner = ctk.CTkFrame(dll_card, fg_color="transparent")
        dll_inner.pack(fill="x", padx=16, pady=12)

        ctk.CTkLabel(dll_inner, text="Steam DLLs Found", font=("Segoe UI", 12, "bold"),
                     text_color=C_TEXT_BRIGHT, anchor="w").pack(fill="x")
        loading_label = ctk.CTkLabel(dll_inner, text="  Loading...", font=FONT_MONO,
                                      text_color=C_TEXT_DIM, anchor="w")
        loading_label.pack(fill="x")

        # Action buttons — shown instantly
        btn_row = ctk.CTkFrame(scroll, fg_color="transparent")
        btn_row.pack(fill="x", pady=(8, 0))

        ctk.CTkButton(btn_row, text="\u25B6  Launch Game", font=("Segoe UI", 12, "bold"),
                      fg_color="#059669", hover_color="#10b981",
                      height=38, corner_radius=8,
                      command=lambda: (win.destroy(), self._quick_launch(game_info))
                      ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(btn_row, text="\U0001F527  Patch", font=("Segoe UI", 12, "bold"),
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                      height=38, corner_radius=8,
                      command=lambda: (win.destroy(), self._go_to_patch(game_info))
                      ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(btn_row, text="\U0001F4C2  Open Folder", font=("Segoe UI", 12, "bold"),
                      fg_color="#374151", hover_color="#4b5563",
                      height=38, corner_radius=8,
                      command=lambda: os.startfile(str(gd_path)) if gd_path.exists() else None
                      ).pack(side="left")

        if game_info.get("status") == "patched":
            ctk.CTkButton(btn_row, text="\u21BA  Unpatch", font=("Segoe UI", 12, "bold"),
                          fg_color="#dc2626", hover_color="#ef4444",
                          height=38, corner_radius=8,
                          command=lambda: (win.destroy(), self._quick_unpatch(game_info))
                          ).pack(side="right")

        # Steam Library row
        lib_row = ctk.CTkFrame(scroll, fg_color="transparent")
        lib_row.pack(fill="x", pady=(6, 0))
        appid = game_info.get("appid", "")
        if appid:
            in_library = self._is_in_steam_library(appid)
            if in_library:
                ctk.CTkButton(lib_row, text="\u2796  Remove from Steam Library",
                              font=("Segoe UI", 12, "bold"),
                              fg_color="#9f1239", hover_color="#be123c",
                              height=34, corner_radius=8,
                              command=lambda: self._remove_from_steam_library(game_info)
                              ).pack(side="left")
            else:
                ctk.CTkButton(lib_row, text="\u2795  Add to Steam Library",
                              font=("Segoe UI", 12, "bold"),
                              fg_color="#1d4ed8", hover_color="#2563eb",
                              height=34, corner_radius=8,
                              command=lambda: self._add_to_steam_library(game_info)
                              ).pack(side="left")

        # Background: scan DLLs, SDK version, INI settings
        def _scan_details():
            extra_details = []
            dlls_found = []
            if gd_path.exists():
                # Use os.walk with depth limit instead of rglob
                target_names = {"steam_api64.dll", "steam_api.dll", "steam_api64_valve.dll",
                               "steam_api_valve.dll", "steam_api64_o.dll", "steam_api_o.dll",
                               "onlinefix64.dll", "onlinefix.dll", "onlinefix.ini"}
                for root, dirs, files in os.walk(str(gd_path)):
                    depth = root.replace(str(gd_path), "").count(os.sep)
                    if depth >= 5:
                        dirs.clear()
                        continue
                    for f in files:
                        fl = f.lower()
                        if fl in target_names:
                            fp = Path(root) / f
                            try:
                                rel = fp.relative_to(gd_path)
                                size = fp.stat().st_size
                                size_str = f"{size/1024:.0f} KB" if size < 1024*1024 else f"{size/1024/1024:.1f} MB"
                                dlls_found.append(f"  {rel}  ({size_str})")
                            except Exception:
                                pass
                        if fl == "steam_api64.dll" and not any("SDK" in d[0] for d in extra_details):
                            try:
                                sdk_ver = detect_sdk_version(str(Path(root) / f))
                                if sdk_ver:
                                    if isinstance(sdk_ver, dict):
                                        ver_str = sdk_ver.get("sdk_version") or sdk_ver.get("ugc_version") or "Unknown"
                                    else:
                                        ver_str = str(sdk_ver)
                                    extra_details.append(("SDK Version", ver_str))
                            except Exception:
                                pass
                        if fl == "onlinefix.ini":
                            try:
                                import configparser
                                cfg = configparser.ConfigParser()
                                cfg.read(str(Path(root) / f))
                                real = cfg.get("Main", "RealAppId", fallback="")
                                fake = cfg.get("Main", "FakeAppId", fallback="")
                                if real:
                                    extra_details.append(("Real AppID (INI)", real))
                                if fake:
                                    extra_details.append(("Fake AppID (INI)", fake))
                                ws = cfg.get("Misc", "WorkshopSupport", fallback="")
                                if ws:
                                    extra_details.append(("Workshop", "Enabled" if ws == "1" else "Disabled"))
                            except Exception:
                                pass

                exe_path = gd_path / game_info.get("exe", "")
                if exe_path.exists():
                    try:
                        arch = detect_pe_arch(str(exe_path))
                        if arch:
                            extra_details.append(("Architecture", arch))
                    except Exception:
                        pass

            return extra_details, dlls_found

        def _on_details_ready(extra_details, dlls_found):
            try:
                if not win.winfo_exists():
                    return
            except Exception:
                return
            loading_label.destroy()
            for label_text, value in extra_details:
                row = ctk.CTkFrame(info_inner, fg_color="transparent")
                row.pack(fill="x", pady=2)
                ctk.CTkLabel(row, text=f"{label_text}:", font=("Segoe UI", 11, "bold"),
                             text_color=C_TEXT_DIM, width=130, anchor="w").pack(side="left")
                ctk.CTkLabel(row, text=str(value), font=("Segoe UI", 11),
                             text_color=C_TEXT, anchor="w", wraplength=330).pack(
                    side="left", fill="x", expand=True)
            if dlls_found:
                for d in dlls_found:
                    ctk.CTkLabel(dll_inner, text=d, font=FONT_MONO,
                                 text_color=C_TEXT_DIM, anchor="w").pack(fill="x", pady=1)
            else:
                ctk.CTkLabel(dll_inner, text="  No Steam DLLs found", font=FONT_MONO,
                             text_color=C_TEXT_DIM, anchor="w").pack(fill="x")

        def _bg_scan():
            extra, dlls = _scan_details()
            self.after(0, lambda: _on_details_ready(extra, dlls))

        threading.Thread(target=_bg_scan, daemon=True).start()

    # ─── Patch Page ────────────────────────────────────────────
    def _build_patch_page(self):
        page = ctk.CTkFrame(self.main_container, fg_color=C_MAIN_BG, corner_radius=0)

        scroll = ctk.CTkScrollableFrame(page, fg_color=C_MAIN_BG, corner_radius=0)
        scroll.pack(fill="both", expand=True)

        pad = ctk.CTkFrame(scroll, fg_color="transparent")
        pad.pack(fill="x", padx=28, pady=24)

        ctk.CTkLabel(pad, text="Patch Game", font=FONT_TITLE,
                     text_color=C_TEXT_BRIGHT).pack(anchor="w")

        # --- Mode Selection ---
        mode_frame = ctk.CTkFrame(pad, fg_color=C_CARD_BG, corner_radius=10,
                                  border_width=1, border_color=C_BORDER)
        mode_frame.pack(fill="x", pady=(16, 12))
        mode_inner = ctk.CTkFrame(mode_frame, fg_color="transparent")
        mode_inner.pack(fill="x", padx=16, pady=14)

        ctk.CTkLabel(mode_inner, text="Patch Mode", font=("Segoe UI", 13, "bold"),
                     text_color=C_TEXT_BRIGHT).pack(anchor="w")

        mode_row = ctk.CTkFrame(mode_inner, fg_color="transparent")
        mode_row.pack(fill="x", pady=(8, 0))

        ctk.CTkRadioButton(mode_row, text="Universal Proxy", variable=self.mode_var,
                           value="universal_proxy", font=FONT_BODY,
                           fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                           command=self._on_mode_change).pack(side="left", padx=(0, 20))
        ctk.CTkRadioButton(mode_row, text="Hook Mode", variable=self.mode_var,
                           value="hook", font=FONT_BODY,
                           fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                           command=self._on_mode_change).pack(side="left", padx=(0, 20))
        ctk.CTkRadioButton(mode_row, text="Emulator (LAN)", variable=self.mode_var,
                           value="emulator", font=FONT_BODY,
                           fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                           command=self._on_mode_change).pack(side="left")

        # --- Game Configuration ---
        cfg_frame = ctk.CTkFrame(pad, fg_color=C_CARD_BG, corner_radius=10,
                                 border_width=1, border_color=C_BORDER)
        cfg_frame.pack(fill="x", pady=(0, 12))
        cfg_inner = ctk.CTkFrame(cfg_frame, fg_color="transparent")
        cfg_inner.pack(fill="x", padx=16, pady=14)

        ctk.CTkLabel(cfg_inner, text="Game Configuration", font=("Segoe UI", 13, "bold"),
                     text_color=C_TEXT_BRIGHT).pack(anchor="w")

        # Game Name
        row1 = ctk.CTkFrame(cfg_inner, fg_color="transparent")
        row1.pack(fill="x", pady=(10, 4))
        ctk.CTkLabel(row1, text="Game Name:", font=FONT_BODY, text_color=C_TEXT,
                     width=120, anchor="w").pack(side="left")
        ctk.CTkEntry(row1, textvariable=self.game_name, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34).pack(
            side="left", fill="x", expand=True)

        # Game Directory
        row2 = ctk.CTkFrame(cfg_inner, fg_color="transparent")
        row2.pack(fill="x", pady=4)
        ctk.CTkLabel(row2, text="Directory:", font=FONT_BODY, text_color=C_TEXT,
                     width=120, anchor="w").pack(side="left")
        ctk.CTkEntry(row2, textvariable=self.game_dir, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34).pack(
            side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row2, text="Browse", width=80, height=34, corner_radius=6,
                      fg_color="#374151", hover_color="#4b5563",
                      command=self._browse_dir).pack(side="right")

        # AppIDs
        row3 = ctk.CTkFrame(cfg_inner, fg_color="transparent")
        row3.pack(fill="x", pady=4)
        ctk.CTkLabel(row3, text="Real AppID:", font=FONT_BODY, text_color=C_TEXT,
                     width=120, anchor="w").pack(side="left")
        ctk.CTkEntry(row3, textvariable=self.real_appid, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34,
                     width=120).pack(side="left", padx=(0, 16))
        ctk.CTkLabel(row3, text="Fake AppID:", font=FONT_BODY, text_color=C_TEXT).pack(side="left")
        ctk.CTkEntry(row3, textvariable=self.fake_appid, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34,
                     width=80).pack(side="left", padx=(8, 16))
        ctk.CTkButton(row3, text="Search", width=70, height=34, corner_radius=6,
                      fg_color="#374151", hover_color="#4b5563",
                      command=self._search_appid).pack(side="left", padx=(0, 8))
        ctk.CTkButton(row3, text="Detect", width=70, height=34, corner_radius=6,
                      fg_color="#374151", hover_color="#4b5563",
                      command=self._detect_game).pack(side="left")

        # EXE + Arch
        row4 = ctk.CTkFrame(cfg_inner, fg_color="transparent")
        row4.pack(fill="x", pady=4)
        ctk.CTkLabel(row4, text="Game EXE:", font=FONT_BODY, text_color=C_TEXT,
                     width=120, anchor="w").pack(side="left")
        ctk.CTkEntry(row4, textvariable=self.game_exe, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34).pack(
            side="left", fill="x", expand=True, padx=(0, 16))
        ctk.CTkLabel(row4, text="Arch:", font=FONT_BODY, text_color=C_TEXT).pack(side="left")
        arch_menu = ctk.CTkOptionMenu(row4, variable=self.arch_var, values=["x64", "x86"],
                                       width=80, height=34, fg_color=C_ENTRY_BG,
                                       button_color="#374151", button_hover_color="#4b5563")
        arch_menu.pack(side="left", padx=(8, 0))

        # --- Universal Proxy Settings ---
        self.uproxy_frame = ctk.CTkFrame(pad, fg_color=C_CARD_BG, corner_radius=10,
                                         border_width=1, border_color=C_BORDER)
        uproxy_inner = ctk.CTkFrame(self.uproxy_frame, fg_color="transparent")
        uproxy_inner.pack(fill="x", padx=16, pady=14)

        ctk.CTkLabel(uproxy_inner, text="Proxy Settings", font=("Segoe UI", 13, "bold"),
                     text_color=C_TEXT_BRIGHT).pack(anchor="w")

        chk_row1 = ctk.CTkFrame(uproxy_inner, fg_color="transparent")
        chk_row1.pack(fill="x", pady=(8, 4))
        ctk.CTkCheckBox(chk_row1, text="Unlock All DLC", variable=self.up_unlock_dlc,
                        font=FONT_BODY, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER).pack(
            side="left", padx=(0, 20))
        ctk.CTkCheckBox(chk_row1, text="Achievement Popups", variable=self.up_achievements,
                        font=FONT_BODY, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER).pack(
            side="left", padx=(0, 20))
        ctk.CTkCheckBox(chk_row1, text="Emulate Auth Ticket", variable=self.up_emulate_ticket,
                        font=FONT_BODY, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER).pack(
            side="left")

        chk_row2 = ctk.CTkFrame(uproxy_inner, fg_color="transparent")
        chk_row2.pack(fill="x", pady=4)
        ctk.CTkCheckBox(chk_row2, text="Enable Workshop (adds to Steam Library)",
                        variable=self.up_add_to_library, font=FONT_BODY,
                        fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER).pack(side="left")

        lang_row = ctk.CTkFrame(uproxy_inner, fg_color="transparent")
        lang_row.pack(fill="x", pady=(8, 0))
        ctk.CTkLabel(lang_row, text="Language:", font=FONT_BODY, text_color=C_TEXT).pack(side="left")
        ctk.CTkEntry(lang_row, textvariable=self.up_language, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34,
                     width=120).pack(side="left", padx=(8, 20))
        ctk.CTkLabel(lang_row, text="Extra DLLs:", font=FONT_BODY, text_color=C_TEXT).pack(side="left")
        ctk.CTkEntry(lang_row, textvariable=self.up_extra_dlls, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34).pack(
            side="left", fill="x", expand=True, padx=(8, 0))

        # --- Emulator Settings (shown only in emu mode) ---
        self.emu_frame = ctk.CTkFrame(pad, fg_color=C_CARD_BG, corner_radius=10,
                                      border_width=1, border_color=C_BORDER)
        emu_inner = ctk.CTkFrame(self.emu_frame, fg_color="transparent")
        emu_inner.pack(fill="x", padx=16, pady=14)

        ctk.CTkLabel(emu_inner, text="Emulator Settings", font=("Segoe UI", 13, "bold"),
                     text_color=C_TEXT_BRIGHT).pack(anchor="w")

        erow1 = ctk.CTkFrame(emu_inner, fg_color="transparent")
        erow1.pack(fill="x", pady=(8, 4))
        ctk.CTkLabel(erow1, text="Persona:", font=FONT_BODY, text_color=C_TEXT).pack(side="left")
        ctk.CTkEntry(erow1, textvariable=self.persona_name, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34,
                     width=160).pack(side="left", padx=(8, 20))
        ctk.CTkLabel(erow1, text="Language:", font=FONT_BODY, text_color=C_TEXT).pack(side="left")
        ctk.CTkEntry(erow1, textvariable=self.language, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34,
                     width=120).pack(side="left", padx=(8, 0))

        erow2 = ctk.CTkFrame(emu_inner, fg_color="transparent")
        erow2.pack(fill="x", pady=4)
        ctk.CTkLabel(erow2, text="SteamID:", font=FONT_BODY, text_color=C_TEXT).pack(side="left")
        ctk.CTkEntry(erow2, textvariable=self.steam_id, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34,
                     width=200).pack(side="left", padx=(8, 20))
        ctk.CTkLabel(erow2, text="Port:", font=FONT_BODY, text_color=C_TEXT).pack(side="left")
        ctk.CTkEntry(erow2, textvariable=self.listen_port, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34,
                     width=80).pack(side="left", padx=(8, 0))

        erow3 = ctk.CTkFrame(emu_inner, fg_color="transparent")
        erow3.pack(fill="x", pady=(8, 0))
        ctk.CTkCheckBox(erow3, text="Disable Overlay", variable=self.disable_overlay,
                        font=FONT_BODY, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER).pack(
            side="left", padx=(0, 20))
        ctk.CTkCheckBox(erow3, text="Offline Mode", variable=self.offline_mode,
                        font=FONT_BODY, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER).pack(
            side="left", padx=(0, 20))
        ctk.CTkCheckBox(erow3, text="Disable Networking", variable=self.disable_networking,
                        font=FONT_BODY, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER).pack(
            side="left")

        # Anchor frame so settings always pack before action buttons
        self._settings_anchor = ctk.CTkFrame(pad, fg_color="transparent", height=0)
        self._settings_anchor.pack(fill="x")

        # --- Action Buttons ---
        btn_frame = ctk.CTkFrame(pad, fg_color="transparent")
        btn_frame.pack(fill="x", pady=(12, 8))

        self.auto_patch_btn = ctk.CTkButton(
            btn_frame, text="Auto Patch", font=("Segoe UI", 14, "bold"),
            fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            height=44, corner_radius=8, command=self._auto_patch)
        self.auto_patch_btn.pack(side="left", padx=(0, 8))

        ctk.CTkButton(btn_frame, text="Deploy", font=("Segoe UI", 13, "bold"),
                      fg_color="#059669", hover_color="#10b981",
                      height=44, corner_radius=8,
                      command=self._deploy).pack(side="left", padx=(0, 8))

        ctk.CTkButton(btn_frame, text="Restore", font=("Segoe UI", 13, "bold"),
                      fg_color="#dc2626", hover_color="#ef4444",
                      height=44, corner_radius=8,
                      command=self._restore).pack(side="left", padx=(0, 8))

        ctk.CTkButton(btn_frame, text="Launch", font=("Segoe UI", 13, "bold"),
                      fg_color="#d97706", hover_color="#f59e0b",
                      height=44, corner_radius=8,
                      command=self._launch_game).pack(side="left")

        # --- Log Output ---
        log_frame = ctk.CTkFrame(pad, fg_color=C_CARD_BG, corner_radius=10,
                                 border_width=1, border_color=C_BORDER)
        log_frame.pack(fill="x", pady=(8, 0))

        log_header = ctk.CTkFrame(log_frame, fg_color="transparent")
        log_header.pack(fill="x", padx=16, pady=(12, 4))
        ctk.CTkLabel(log_header, text="Build Log", font=("Segoe UI", 13, "bold"),
                     text_color=C_TEXT_BRIGHT).pack(side="left")
        self.patch_status = ctk.CTkLabel(log_header, text="Ready", font=FONT_SMALL,
                                         text_color=C_GREEN)
        self.patch_status.pack(side="right")

        self.log_text = ctk.CTkTextbox(log_frame, font=FONT_MONO, height=180,
                                        fg_color=C_ENTRY_BG, text_color=C_TEXT,
                                        corner_radius=0, state="disabled",
                                        border_width=0)
        self.log_text.pack(fill="x", padx=8, pady=(0, 8))

        self._on_mode_change()
        return page

    def _on_mode_change(self):
        mode = self.mode_var.get()
        self.uproxy_frame.pack_forget()
        self.emu_frame.pack_forget()
        if mode == "universal_proxy":
            self.uproxy_frame.pack(fill="x", pady=(0, 12),
                                   before=self._settings_anchor)
        elif mode == "emulator":
            self.emu_frame.pack(fill="x", pady=(0, 12),
                                before=self._settings_anchor)

    # ─── Workshop Page ─────────────────────────────────────────
    def _build_workshop_page(self):
        page = ctk.CTkFrame(self.main_container, fg_color=C_MAIN_BG, corner_radius=0)

        pad = ctk.CTkFrame(page, fg_color="transparent")
        pad.pack(fill="both", expand=True, padx=28, pady=24)

        ctk.CTkLabel(pad, text="Workshop", font=FONT_TITLE,
                     text_color=C_TEXT_BRIGHT).pack(anchor="w")
        ctk.CTkLabel(pad, text="Download and manage Steam Workshop mods via SteamCMD",
                     font=FONT_BODY, text_color=C_TEXT_DIM).pack(anchor="w", pady=(4, 16))

        # Download section
        dl_frame = ctk.CTkFrame(pad, fg_color=C_CARD_BG, corner_radius=10,
                                border_width=1, border_color=C_BORDER)
        dl_frame.pack(fill="x", pady=(0, 12))
        dl_inner = ctk.CTkFrame(dl_frame, fg_color="transparent")
        dl_inner.pack(fill="x", padx=16, pady=14)

        ctk.CTkLabel(dl_inner, text="Download Mods", font=("Segoe UI", 13, "bold"),
                     text_color=C_TEXT_BRIGHT).pack(anchor="w")

        ws_row1 = ctk.CTkFrame(dl_inner, fg_color="transparent")
        ws_row1.pack(fill="x", pady=(10, 4))
        ctk.CTkLabel(ws_row1, text="AppID:", font=FONT_BODY, text_color=C_TEXT,
                     width=100, anchor="w").pack(side="left")
        ctk.CTkEntry(ws_row1, textvariable=self.ws_appid, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34,
                     width=120).pack(side="left", padx=(0, 16))
        ctk.CTkLabel(ws_row1, text="Workshop ID(s):", font=FONT_BODY,
                     text_color=C_TEXT).pack(side="left")
        ctk.CTkEntry(ws_row1, textvariable=self.ws_item_ids, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34).pack(
            side="left", fill="x", expand=True, padx=(8, 0))

        ws_row2 = ctk.CTkFrame(dl_inner, fg_color="transparent")
        ws_row2.pack(fill="x", pady=4)
        ctk.CTkCheckBox(ws_row2, text="Anonymous (no login needed for most mods)",
                        variable=self.ws_anonymous, font=FONT_BODY,
                        fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER).pack(side="left", padx=(0, 16))
        ctk.CTkLabel(ws_row2, text="Steam User:", font=FONT_BODY,
                     text_color=C_TEXT).pack(side="left")
        self.ws_user_entry = ctk.CTkEntry(ws_row2, textvariable=self.ws_username,
                                           font=FONT_BODY, fg_color=C_ENTRY_BG,
                                           border_color=C_BORDER, height=34, width=140,
                                           state="disabled")
        self.ws_user_entry.pack(side="left", padx=(8, 0))

        ws_btns = ctk.CTkFrame(dl_inner, fg_color="transparent")
        ws_btns.pack(fill="x", pady=(10, 0))
        ctk.CTkButton(ws_btns, text="Download Mods", font=("Segoe UI", 13, "bold"),
                      fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                      height=40, corner_radius=8,
                      command=self._download_mods).pack(side="left", padx=(0, 8))
        ctk.CTkButton(ws_btns, text="Paste URL", font=FONT_BODY,
                      fg_color="#374151", hover_color="#4b5563",
                      height=40, corner_radius=8,
                      command=self._paste_workshop_url).pack(side="left", padx=(0, 8))
        ctk.CTkButton(ws_btns, text="Browse Workshop", font=FONT_BODY,
                      fg_color="#374151", hover_color="#4b5563",
                      height=40, corner_radius=8,
                      command=self._open_workshop_browser).pack(side="left")

        self.ws_status_label = ctk.CTkLabel(ws_btns, text="", font=FONT_SMALL,
                                             text_color=C_TEXT_DIM)
        self.ws_status_label.pack(side="left", padx=(16, 0))

        # Installed mods
        mods_frame = ctk.CTkFrame(pad, fg_color=C_CARD_BG, corner_radius=10,
                                  border_width=1, border_color=C_BORDER)
        mods_frame.pack(fill="both", expand=True, pady=(0, 0))
        mods_inner = ctk.CTkFrame(mods_frame, fg_color="transparent")
        mods_inner.pack(fill="both", expand=True, padx=16, pady=14)

        mods_header = ctk.CTkFrame(mods_inner, fg_color="transparent")
        mods_header.pack(fill="x")
        ctk.CTkLabel(mods_header, text="Installed Mods", font=("Segoe UI", 13, "bold"),
                     text_color=C_TEXT_BRIGHT).pack(side="left")
        ctk.CTkButton(mods_header, text="Refresh", width=80, height=30,
                      fg_color="#374151", hover_color="#4b5563", corner_radius=6,
                      command=self._refresh_mods).pack(side="left", padx=(12, 4))
        ctk.CTkButton(mods_header, text="Open Folder", width=100, height=30,
                      fg_color="#374151", hover_color="#4b5563", corner_radius=6,
                      command=self._open_mods_folder).pack(side="left", padx=4)

        self.mods_list = ctk.CTkTextbox(mods_inner, font=FONT_MONO, height=200,
                                         fg_color=C_ENTRY_BG, text_color=C_TEXT,
                                         corner_radius=8, state="disabled")
        self.mods_list.pack(fill="both", expand=True, pady=(10, 0))

        return page

    # ─── Settings Page ─────────────────────────────────────────
    def _build_settings_page(self):
        page = ctk.CTkFrame(self.main_container, fg_color=C_MAIN_BG, corner_radius=0)

        scroll = ctk.CTkScrollableFrame(page, fg_color=C_MAIN_BG, corner_radius=0)
        scroll.pack(fill="both", expand=True)

        pad = ctk.CTkFrame(scroll, fg_color="transparent")
        pad.pack(fill="x", padx=28, pady=24)

        ctk.CTkLabel(pad, text="Settings", font=FONT_TITLE,
                     text_color=C_TEXT_BRIGHT).pack(anchor="w", pady=(0, 16))

        # Relay Server
        relay_frame = ctk.CTkFrame(pad, fg_color=C_CARD_BG, corner_radius=10,
                                   border_width=1, border_color=C_BORDER)
        relay_frame.pack(fill="x", pady=(0, 12))
        relay_inner = ctk.CTkFrame(relay_frame, fg_color="transparent")
        relay_inner.pack(fill="x", padx=16, pady=14)

        ctk.CTkLabel(relay_inner, text="Relay Server", font=("Segoe UI", 13, "bold"),
                     text_color=C_TEXT_BRIGHT).pack(anchor="w")

        rrow1 = ctk.CTkFrame(relay_inner, fg_color="transparent")
        rrow1.pack(fill="x", pady=(10, 4))
        ctk.CTkLabel(rrow1, text="Server:", font=FONT_BODY, text_color=C_TEXT).pack(side="left")
        ctk.CTkEntry(rrow1, textvariable=self.relay_server, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34,
                     width=180).pack(side="left", padx=(8, 20))
        ctk.CTkLabel(rrow1, text="Port:", font=FONT_BODY, text_color=C_TEXT).pack(side="left")
        ctk.CTkEntry(rrow1, textvariable=self.relay_port, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34,
                     width=80).pack(side="left", padx=(8, 20))
        ctk.CTkCheckBox(rrow1, text="Enabled", variable=self.relay_enabled,
                        font=FONT_BODY, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER).pack(
            side="left")

        rrow2 = ctk.CTkFrame(relay_inner, fg_color="transparent")
        rrow2.pack(fill="x", pady=(8, 0))
        self.relay_start_btn = ctk.CTkButton(rrow2, text="Start Server", width=120,
                                              height=36, corner_radius=6,
                                              fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                                              command=self._start_relay)
        self.relay_start_btn.pack(side="left", padx=(0, 8))
        self.relay_stop_btn = ctk.CTkButton(rrow2, text="Stop Server", width=120,
                                             height=36, corner_radius=6,
                                             fg_color="#dc2626", hover_color="#ef4444",
                                             state="disabled", command=self._stop_relay)
        self.relay_stop_btn.pack(side="left", padx=(0, 16))
        self.relay_status_label = ctk.CTkLabel(rrow2, text="Stopped", font=("Segoe UI", 11, "bold"),
                                                text_color=C_RED)
        self.relay_status_label.pack(side="left")

        # Games Directory
        dir_frame = ctk.CTkFrame(pad, fg_color=C_CARD_BG, corner_radius=10,
                                 border_width=1, border_color=C_BORDER)
        dir_frame.pack(fill="x", pady=(0, 12))
        dir_inner = ctk.CTkFrame(dir_frame, fg_color="transparent")
        dir_inner.pack(fill="x", padx=16, pady=14)

        ctk.CTkLabel(dir_inner, text="Scan Directory", font=("Segoe UI", 13, "bold"),
                     text_color=C_TEXT_BRIGHT).pack(anchor="w")
        dir_row = ctk.CTkFrame(dir_inner, fg_color="transparent")
        dir_row.pack(fill="x", pady=(10, 0))
        self.scan_dir_var = tk.StringVar(value=str(GAMES_DIR))
        ctk.CTkEntry(dir_row, textvariable=self.scan_dir_var, font=FONT_BODY,
                     fg_color=C_ENTRY_BG, border_color=C_BORDER, height=34).pack(
            side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(dir_row, text="Browse", width=80, height=34,
                      fg_color="#374151", hover_color="#4b5563", corner_radius=6,
                      command=self._browse_scan_dir).pack(side="right")

        # Config buttons
        cfg_frame = ctk.CTkFrame(pad, fg_color=C_CARD_BG, corner_radius=10,
                                 border_width=1, border_color=C_BORDER)
        cfg_frame.pack(fill="x", pady=(0, 12))
        cfg_inner = ctk.CTkFrame(cfg_frame, fg_color="transparent")
        cfg_inner.pack(fill="x", padx=16, pady=14)

        ctk.CTkLabel(cfg_inner, text="Configuration", font=("Segoe UI", 13, "bold"),
                     text_color=C_TEXT_BRIGHT).pack(anchor="w")

        cfg_btns = ctk.CTkFrame(cfg_inner, fg_color="transparent")
        cfg_btns.pack(fill="x", pady=(10, 0))
        ctk.CTkButton(cfg_btns, text="Save Config", width=110, height=36,
                      fg_color="#374151", hover_color="#4b5563", corner_radius=6,
                      command=self._save_config).pack(side="left", padx=(0, 6))
        ctk.CTkButton(cfg_btns, text="Load Config", width=110, height=36,
                      fg_color="#374151", hover_color="#4b5563", corner_radius=6,
                      command=self._load_config).pack(side="left", padx=(0, 6))
        ctk.CTkButton(cfg_btns, text="Edit Game INI", width=110, height=36,
                      fg_color="#374151", hover_color="#4b5563", corner_radius=6,
                      command=self._edit_game_ini).pack(side="left", padx=(0, 6))

        cfg_btns2 = ctk.CTkFrame(cfg_inner, fg_color="transparent")
        cfg_btns2.pack(fill="x", pady=(8, 0))
        ctk.CTkButton(cfg_btns2, text="Export All Games", width=130, height=36,
                      fg_color="#059669", hover_color="#10b981", corner_radius=6,
                      command=self._export_all_configs).pack(side="left", padx=(0, 6))
        ctk.CTkButton(cfg_btns2, text="Import Configs", width=130, height=36,
                      fg_color="#2563eb", hover_color="#3b82f6", corner_radius=6,
                      command=self._import_all_configs).pack(side="left")

        return page

    # ─── Backend Logic ─────────────────────────────────────────
    def log(self, msg, tag="info"):
        self.log_text.configure(state="normal")
        color_map = {"ok": C_GREEN, "err": C_RED, "info": C_ACCENT,
                     "warn": C_YELLOW, "dim": C_TEXT_DIM}
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _browse_dir(self):
        d = filedialog.askdirectory(title="Select Game Directory")
        if d:
            self.game_dir.set(d)
            self._detect_game()

    def _browse_scan_dir(self):
        d = filedialog.askdirectory(title="Select Games Scan Directory")
        if d:
            self.scan_dir_var.set(d)

    def _detect_game(self):
        gd = self.game_dir.get().strip()
        if not gd or not Path(gd).exists():
            return
        gd_path = Path(gd)
        if not self.game_name.get().strip():
            self.game_name.set(gd_path.name)

        # Find EXE
        exes = []
        for f in gd_path.iterdir():
            if f.suffix.lower() == ".exe" and f.is_file():
                if f.stat().st_size > 100_000 and not any(
                    skip in f.name.lower() for skip in
                    ["uninstall", "setup", "redist", "vc_", "dxsetup", "unins",
                     "crashhandler", "bugreport", "updater", "launcher"]):
                    exes.append(f)
        if exes:
            exes.sort(key=lambda x: x.stat().st_size, reverse=True)
            self.game_exe.set(exes[0].name)
            arch = detect_pe_arch(str(exes[0]))
            if arch:
                self.arch_var.set(arch)

        # Try AppID from cache
        name_lower = gd_path.name.lower().strip()
        for key, appid in APPID_CACHE.items():
            if key in name_lower or name_lower in key:
                self.real_appid.set(str(appid))
                self.ws_appid.set(str(appid))
                break

        # Check steam_appid.txt
        appid_file = gd_path / "steam_appid.txt"
        if appid_file.exists():
            try:
                appid_val = appid_file.read_text().strip()
                if appid_val.isdigit() and int(appid_val) != 480:
                    self.real_appid.set(appid_val)
                    self.ws_appid.set(appid_val)
            except Exception:
                pass

    def _search_appid(self):
        name = self.game_name.get().strip()
        if not name:
            messagebox.showwarning("Search", "Enter a game name first")
            return
        self.log(f"Searching Steam for '{name}'...")
        def _do():
            results = search_steam_appid(name)
            if results:
                self.after(0, lambda: self._show_appid_results(results))
            else:
                self.after(0, lambda: self.log("No results found", "warn"))
        threading.Thread(target=_do, daemon=True).start()

    def _show_appid_results(self, results):
        win = ctk.CTkToplevel(self)
        win.title("AppID Search Results")
        win.geometry("400x350")
        win.configure(fg_color=C_MAIN_BG)
        win.transient(self)
        win.grab_set()

        ctk.CTkLabel(win, text="Select a game:", font=FONT_HEADING,
                     text_color=C_TEXT_BRIGHT).pack(padx=16, pady=(16, 8))

        scroll = ctk.CTkScrollableFrame(win, fg_color=C_MAIN_BG)
        scroll.pack(fill="both", expand=True, padx=16, pady=(0, 16))

        for appid, name in results:
            btn = ctk.CTkButton(scroll, text=f"{name}  ({appid})", font=FONT_BODY,
                                fg_color=C_CARD_BG, hover_color=C_CARD_HOVER,
                                height=36, anchor="w", corner_radius=6,
                                command=lambda a=appid, n=name, w=win: (
                                    self.real_appid.set(str(a)),
                                    self.ws_appid.set(str(a)),
                                    self.game_name.set(n),
                                    w.destroy()))
            btn.pack(fill="x", pady=2)

    def _scan_games_thread(self):
        self.games_status.configure(text="Scanning...")
        # Show scanning overlay on the grid
        for w in self.games_scroll.winfo_children():
            w.destroy()
        self._scan_overlay = ctk.CTkLabel(
            self.games_scroll, text="Scanning games...\nPlease wait",
            font=("Segoe UI", 18, "bold"), text_color=C_TEXT_DIM,
            justify="center")
        self._scan_overlay.pack(expand=True, pady=80)
        threading.Thread(target=self._scan_games, daemon=True).start()

    def _scan_games(self):
        import configparser
        scan_path = Path(self.scan_dir_var.get() if hasattr(self, 'scan_dir_var') else "C:/Games")
        games = []
        if not scan_path.exists():
            self.after(0, lambda: self.games_status.configure(
                text=f"Directory not found: {scan_path}"))
            return

        all_entries = sorted(scan_path.iterdir())
        extra = getattr(self, '_extra_game_dirs', set())
        for extra_dir in sorted(extra):
            p = Path(extra_dir)
            if p.is_dir() and p.parent != scan_path:
                all_entries.append(p)

        skip_names = {"uninstall", "setup", "redist", "vc_", "dxsetup",
                      "unins", "crashhandler", "bugreport", "updater"}

        for entry in all_entries:
            if not entry.is_dir():
                continue
            if entry.name.startswith("."):
                continue

            game_info = {"name": entry.name, "path": str(entry), "status": "unknown",
                         "appid": "\u2014", "exe": "", "engine": ""}

            # ONE walk: collect all filenames for detection (max 3 levels deep)
            all_files = set()
            ini_paths = []
            exes = []
            skip_dirs = {"workshop", "downloading", "shadercache", ".git",
                         "__pycache__", "node_modules", ".img_cache", "logs"}
            try:
                for root, dirs, files in os.walk(str(entry)):
                    depth = root.replace(str(entry), "").count(os.sep)
                    if depth >= 5:
                        dirs.clear()
                        continue
                    dirs[:] = [d for d in dirs if d.lower() not in skip_dirs]
                    root_path = Path(root)
                    for f in files:
                        fl = f.lower()
                        all_files.add(fl)
                        if fl == "onlinefix.ini":
                            ini_paths.append(root_path / f)
                        if depth == 0 and fl.endswith(".exe"):
                            fp = root_path / f
                            try:
                                sz = fp.stat().st_size
                                if sz > 100_000 and not any(s in fl for s in skip_names):
                                    exes.append((fp, sz))
                            except OSError:
                                pass
                    # Engine detection from top-level only
                    if depth == 0:
                        for d in dirs:
                            if d.endswith("_Data"):
                                game_info["engine"] = "Unity"
                            elif d == "Engine":
                                game_info["engine"] = "Unreal"
                        for f in files:
                            if f.lower().endswith(".pck") and not game_info["engine"]:
                                game_info["engine"] = "Godot"
            except PermissionError:
                pass

            if exes:
                exes.sort(key=lambda x: x[1], reverse=True)
                game_info["exe"] = exes[0][0].name

            # AppID resolution
            resolved_appid = None
            name_normalized = re.sub(r'[^a-z0-9]', '', entry.name.lower())
            for key, appid in APPID_CACHE.items():
                key_normalized = re.sub(r'[^a-z0-9]', '', key)
                if key_normalized == name_normalized or \
                   key_normalized in name_normalized or \
                   name_normalized in key_normalized:
                    resolved_appid = str(appid)
                    break

            appid_file = entry / "steam_appid.txt"
            if appid_file.exists():
                try:
                    val = appid_file.read_text().strip()
                    if val.isdigit() and val != "480" and int(val) > 0:
                        resolved_appid = val
                except Exception:
                    pass

            for ini_path in ini_paths:
                try:
                    cfg = configparser.ConfigParser()
                    cfg.read(str(ini_path))
                    real = cfg.get("Main", "RealAppId", fallback="").strip()
                    if real and real.isdigit() and int(real) > 0:
                        resolved_appid = real
                        break
                except Exception:
                    pass

            if resolved_appid and resolved_appid != "0":
                game_info["appid"] = resolved_appid

            # Patch status from collected filenames (no extra I/O)
            has_proxy = bool(all_files & {"steam_api64_valve.dll", "steam_api_valve.dll",
                                          "steam_api64_o.dll", "steam_api_o.dll"})
            has_hook = bool(all_files & {"onlinefix64.dll", "onlinefix.dll"})
            has_ini = bool(ini_paths)

            if has_proxy or has_hook or has_ini:
                game_info["status"] = "patched"
            elif all_files & {"steam_api64.dll", "steam_api.dll"}:
                game_info["status"] = "unpatched"

            game_info["has_backup"] = has_proxy

            games.append(game_info)

        # Show grid IMMEDIATELY (no images yet — instant)
        self.games = games
        self.after(0, lambda: self._populate_games_grid(self._sort_games(games)))

        # Now fetch images in background, one by one, refreshing grid as they arrive
        self._fetch_images_progressively(games)

    def _fetch_images_progressively(self, games):
        """Fetch images one at a time, updating each card in-place (no flicker)."""
        appids_to_fetch = []
        for game in games:
            appid = game.get("appid", "—")
            if appid and appid != "—" and appid != "0" and appid not in self._image_cache:
                appids_to_fetch.append(appid)

        if not appids_to_fetch:
            return

        total = len(appids_to_fetch)
        self.after(0, lambda: self.games_loading.configure(
            text=f"Loading images... 0/{total}"))

        def _worker():
            loaded = 0
            for appid in appids_to_fetch:
                if appid in self._image_cache:
                    loaded += 1
                    continue
                img = fetch_steam_header(appid)
                loaded += 1
                if img:
                    self._image_cache[appid] = img
                    self.after(0, lambda a=appid, i=img: self._update_card_image(a, i))
                count = loaded
                self.after(0, lambda c=count: self.games_loading.configure(
                    text=f"Loading images... {c}/{total}"))
            self.after(0, lambda: self.games_loading.configure(text=""))

        threading.Thread(target=_worker, daemon=True).start()

    def _update_card_image(self, appid, ctk_image):
        """Update a single card's image without rebuilding the grid."""
        card = getattr(self, '_card_widgets', {}).get(appid)
        if card:
            try:
                card.set_image(ctk_image)
            except Exception:
                pass

    def _auto_patch(self):
        gd = self.game_dir.get().strip()
        if not gd:
            messagebox.showwarning("Auto Patch", "Select a game directory first")
            return
        self.log(f"\n{'='*50}")
        self.log(f"Auto-patching: {self.game_name.get()}")
        self.log(f"Directory: {gd}")
        self.log(f"Mode: {self.mode_var.get()}")
        self.patch_status.configure(text="Patching...", text_color=C_YELLOW)
        self.auto_patch_btn.configure(state="disabled")
        threading.Thread(target=self._auto_patch_thread, daemon=True).start()

    def _auto_patch_thread(self):
        try:
            gd = self.game_dir.get().strip()
            mode = self.mode_var.get()
            exe_name = self.game_exe.get().strip()
            real_appid = self.real_appid.get().strip()
            fake_appid = self.fake_appid.get().strip() or "480"
            arch = self.arch_var.get()

            if not exe_name:
                self.after(0, lambda: self.log("No game EXE specified", "err"))
                return

            exe_path = Path(gd) / exe_name
            if not exe_path.exists():
                self.after(0, lambda: self.log(f"EXE not found: {exe_path}", "err"))
                return

            # Detect injection method
            self.after(0, lambda: self.log("Analyzing game...", "info"))
            info = detect_injection_method(str(exe_path), gd)
            self.after(0, lambda: self.log(f"  Arch: {info['arch']}", "dim"))
            self.after(0, lambda: self.log(f"  Method: {info.get('method_desc', '?')}", "dim"))
            self.after(0, lambda: self.log(f"  Reason: {info.get('reason', '?')}", "dim"))
            if info.get("third_party"):
                self.after(0, lambda: self.log(
                    f"  Third-party: {', '.join(info['third_party'])}", "dim"))

            if mode == "universal_proxy":
                self._do_universal_proxy_patch(gd, exe_name, real_appid, fake_appid, arch, info)
            elif mode == "hook":
                self._do_hook_patch(gd, exe_name, real_appid, fake_appid, arch, info)
            else:
                self.after(0, lambda: self.log("Emulator mode: not yet wired up in new GUI", "warn"))

            self.after(0, lambda: self.patch_status.configure(text="Done!", text_color=C_GREEN))
            self.after(0, lambda: self.log("Patch complete!", "ok"))
        except Exception as e:
            self.after(0, lambda: self.patch_status.configure(text="Error", text_color=C_RED))
            self.after(0, lambda: self.log(f"Error: {e}", "err"))
        finally:
            self.after(0, lambda: self.auto_patch_btn.configure(state="normal"))

    def _find_proxy_dll(self, arch):
        """Find the pre-built proxy DLL — bundled in .exe or in build/custom_emu_build/."""
        s = "64" if arch == "x64" else ""
        steamapi = f"steam_api{s}.dll"
        search_dirs = []
        if getattr(sys, 'frozen', False):
            search_dirs.append(Path(sys._MEIPASS) / "proxy_dlls")
        search_dirs.append(SCRIPT_DIR / "build" / "custom_emu_build")
        search_dirs.append(BUILD_DIR / "custom_emu_build")
        for d in search_dirs:
            p = d / steamapi
            if p.exists():
                return p
        return None

    def _find_hook_dll(self, dll_name, arch):
        """Find a pre-built hook DLL — bundled in .exe or in build/."""
        search_dirs = []
        if getattr(sys, 'frozen', False):
            search_dirs.append(Path(sys._MEIPASS) / "proxy_dlls")
        search_dirs.append(SCRIPT_DIR / "proxy_dlls")
        search_dirs.append(BUILD_DIR)
        search_dirs.append(SCRIPT_DIR / "build")
        for d in search_dirs:
            p = d / dll_name
            if p.exists():
                return p
            if dll_name.lower() == "winmm.dll":
                alt = d / f"winmm_{'x64' if arch == 'x64' else 'x86'}.dll"
                if alt.exists():
                    return alt
        return None

    def _do_universal_proxy_patch(self, gd, exe_name, real_appid, fake_appid, arch, info):
        s = "64" if arch == "x64" else ""
        steamapi = f"steam_api{s}.dll"

        bundled = self._find_proxy_dll(arch)
        if bundled:
            self.after(0, lambda: self.log(f"Using pre-built proxy DLL: {steamapi}", "ok"))
            self._deploy_universal_proxy(gd, arch, real_appid, fake_appid, info,
                                          override_dll=bundled)
            return

        self.after(0, lambda: self.log("No pre-built DLL found, building...", "info"))
        build_script = SCRIPT_DIR / "build_custom_emu.py"
        if not build_script.exists() and getattr(sys, 'frozen', False):
            build_script = Path(sys._MEIPASS) / "build_custom_emu.py"
        if not build_script.exists():
            self.after(0, lambda: self.log("build_custom_emu.py not found!", "err"))
            return

        cmd = [sys.executable, str(build_script)]
        if real_appid:
            cmd += ["--appid", real_appid]
        cmd += ["--arch", arch]

        result = subprocess.run(cmd, capture_output=True, text=True, cwd=str(SCRIPT_DIR))
        if result.returncode != 0:
            self.after(0, lambda: self.log(f"Build failed: {result.stderr[:500]}", "err"))
            return
        self.after(0, lambda: self.log("Build successful", "ok"))
        self._deploy_universal_proxy(gd, arch, real_appid, fake_appid, info)

    def _deploy_universal_proxy(self, gd, arch, real_appid, fake_appid, info,
                                override_dll=None):
        self.after(0, lambda: self.log("Deploying to game directory...", "info"))
        gd_path = Path(gd)
        s = "64" if arch == "x64" else ""
        steamapi = f"steam_api{s}.dll"

        # Find where steam_api DLL is
        steamapi_path = find_steamapi_dll(gd, arch)
        if steamapi_path:
            deploy_dir = steamapi_path.parent
        else:
            deploy_dir = gd_path
            self.after(0, lambda: self.log(f"No {steamapi} found, deploying to game root", "warn"))

        # Backup original
        orig = deploy_dir / steamapi
        backup = deploy_dir / f"steam_api{s}_valve.dll"
        if orig.exists() and not backup.exists():
            import shutil
            shutil.copy2(str(orig), str(backup))
            self.after(0, lambda: self.log(f"Backed up {steamapi} -> {backup.name}", "ok"))

        # Copy our proxy DLL (bundled or from build dir)
        import shutil
        built_dll = override_dll or self._find_proxy_dll(arch)
        if not built_dll:
            built_dll = BUILD_DIR / "custom_emu_build" / steamapi
        if isinstance(built_dll, Path) and built_dll.exists():
            shutil.copy2(str(built_dll), str(deploy_dir / steamapi))
            self.after(0, lambda: self.log(f"Deployed {steamapi}", "ok"))
        else:
            self.after(0, lambda: self.log(f"Proxy DLL not found: {built_dll}", "err"))
            return

        # Write steam_appid.txt with 480 (Spacewar)
        (gd_path / "steam_appid.txt").write_text(fake_appid)
        self.after(0, lambda: self.log(f"Set steam_appid.txt = {fake_appid}", "ok"))

        # Write OnlineFix.ini
        ini_path = deploy_dir / "OnlineFix.ini"
        import configparser
        cfg = configparser.ConfigParser()
        cfg["Main"] = {
            "RealAppId": real_appid or "0",
            "FakeAppId": fake_appid,
            "Language": self.up_language.get(),
            "UnlockAllDLCs": "1" if self.up_unlock_dlc.get() else "0",
        }
        cfg["Misc"] = {
            "WorkshopSupport": "1" if self.up_add_to_library.get() else "0",
        }
        if self.up_emulate_ticket.get():
            cfg["Main"]["EmulateAuthTicket"] = "1"
        with open(str(ini_path), "w") as f:
            cfg.write(f)
        self.after(0, lambda: self.log(f"Wrote {ini_path.name}", "ok"))

        # If workshop enabled, create appmanifest in Steam so downloads work
        if self.up_add_to_library.get() and real_appid:
            steam = self._get_steam_path()
            if steam:
                manifest = steam / "steamapps" / f"appmanifest_{real_appid}.acf"
                if not manifest.exists():
                    name = info.get("name", gd_path.name)
                    installdir = gd_path.name
                    content = f'''"AppState"
{{
\t"appid"\t\t"{real_appid}"
\t"Universe"\t\t"1"
\t"name"\t\t"{name}"
\t"StateFlags"\t\t"4"
\t"installdir"\t\t"{installdir}"
\t"LastUpdated"\t\t"0"
\t"SizeOnDisk"\t\t"0"
\t"AutoUpdateBehavior"\t\t"2"
\t"UserConfig"
\t{{
\t}}
}}
'''
                    manifest.write_text(content)
                    self.after(0, lambda: self.log("Added game to Steam Library for workshop", "ok"))

    def _do_hook_patch(self, gd, exe_name, real_appid, fake_appid, arch, info):
        self.after(0, lambda: self.log("Hook mode: deploying DLLs...", "info"))
        s = "64" if arch == "x64" else ""
        gd_path = Path(gd)
        import shutil

        for dll_name, build_script, desc, default in get_hook_dlls(arch):
            bundled = self._find_hook_dll(dll_name, arch)
            if bundled:
                dest_name = dll_name
                if dll_name.lower() == "winmm.dll" and "winmm_x" in bundled.name.lower():
                    dest_name = "winmm.dll"
                shutil.copy2(str(bundled), str(gd_path / dest_name))
                self.after(0, lambda n=dest_name: self.log(f"  Deployed {n} (bundled)", "ok"))
                continue
            script = SCRIPT_DIR / build_script
            if not script.exists() and getattr(sys, 'frozen', False):
                script = Path(sys._MEIPASS) / build_script
            if not script.exists():
                self.after(0, lambda n=dll_name: self.log(f"  Skipped {n} (not bundled, no build script)", "dim"))
                continue
            self.after(0, lambda n=dll_name: self.log(f"  Building {n}...", "info"))
            result = subprocess.run(
                [sys.executable, str(script), "--arch", arch],
                capture_output=True, text=True, cwd=str(SCRIPT_DIR))
            if result.returncode == 0:
                built = BUILD_DIR / dll_name
                if built.exists():
                    shutil.copy2(str(built), str(gd_path / dll_name))
                    self.after(0, lambda n=dll_name: self.log(f"  {n} OK", "ok"))
            else:
                self.after(0, lambda n=dll_name, e=result.stderr[:200]: self.log(
                    f"  {n} FAILED: {e}", "err"))

        # Write steam_appid.txt
        (gd_path / "steam_appid.txt").write_text(fake_appid)

        # Write OnlineFix.ini
        ini_path = gd_path / "OnlineFix.ini"
        import configparser
        cfg = configparser.ConfigParser()
        cfg["Main"] = {
            "RealAppId": real_appid or "0",
            "FakeAppId": fake_appid,
        }
        with open(str(ini_path), "w") as f:
            cfg.write(f)
        self.after(0, lambda: self.log("Hook patch complete", "ok"))

    def _deploy(self):
        gd = self.game_dir.get().strip()
        if not gd:
            messagebox.showwarning("Deploy", "No game directory selected")
            return
        self.log("Deploying built DLLs...")
        def _deploy_thread():
            try:
                gd_path = Path(gd)
                import shutil
                deployed = 0
                for f in BUILD_DIR.iterdir():
                    if f.suffix == ".dll":
                        shutil.copy2(str(f), str(gd_path / f.name))
                        self.after(0, lambda n=f.name: self.log(f"  {n}", "ok"))
                        deployed += 1
                self.after(0, lambda: self.log(f"Deployed {deployed} files", "ok"))
            except Exception as e:
                self.after(0, lambda: self.log(f"Deploy error: {e}", "err"))
        threading.Thread(target=_deploy_thread, daemon=True).start()

    def _restore(self):
        gd = self.game_dir.get().strip()
        if not gd or not Path(gd).exists():
            messagebox.showwarning("Restore", "No valid game directory")
            return
        if not messagebox.askyesno("Restore", "Remove all patch files and restore originals?"):
            return
        self.log("Restoring original files...")
        def _restore_thread():
            try:
                gd_path = Path(gd)
                import shutil
                for suffix in ["_valve.dll", "_o.dll"]:
                    for backup in gd_path.glob(f"*{suffix}"):
                        original_name = backup.name.replace(suffix, ".dll")
                        orig = gd_path / original_name
                        shutil.copy2(str(backup), str(orig))
                        backup.unlink()
                        self.after(0, lambda n=original_name: self.log(f"  Restored {n}", "ok"))
                patch_files = ["OnlineFix.ini", "OnlineFix64.dll", "OnlineFix.dll",
                               "StubDRM64.dll", "StubDRM.dll", "SteamOverlay64.dll",
                               "SteamOverlay.dll", "dlllist.txt", "RelayClient64.dll",
                               "RelayClient.dll"]
                for pf in patch_files:
                    p = gd_path / pf
                    if p.exists():
                        p.unlink()
                        self.after(0, lambda n=pf: self.log(f"  Removed {n}", "dim"))
                self.after(0, lambda: self.log("Restore complete!", "ok"))
            except Exception as e:
                self.after(0, lambda: self.log(f"Restore error: {e}", "err"))
        threading.Thread(target=_restore_thread, daemon=True).start()

    def _launch_game(self):
        gd = self.game_dir.get().strip()
        exe = self.game_exe.get().strip()
        if not gd or not exe:
            messagebox.showwarning("Launch", "No game directory or EXE specified")
            return
        exe_path = Path(gd) / exe
        if not exe_path.exists():
            messagebox.showerror("Launch", f"EXE not found: {exe_path}")
            return
        self.log(f"Launching {exe}...")
        try:
            subprocess.Popen([str(exe_path)], cwd=gd)
            self.log("Game launched!", "ok")
        except Exception as e:
            self.log(f"Launch failed: {e}", "err")

    def _batch_patch(self):
        if not self.games:
            messagebox.showinfo("Batch Patch", "No games found. Scan first.")
            return
        unpatched = [g for g in self.games if g.get("status") == "unpatched"]
        if not unpatched:
            messagebox.showinfo("Batch Patch", "All games are already patched!")
            return
        if not messagebox.askyesno("Batch Patch",
                                   f"Patch {len(unpatched)} unpatched games?"):
            return
        self.log(f"\nBatch patching {len(unpatched)} games...")
        for game in unpatched:
            self.game_dir.set(game["path"])
            self.game_name.set(game["name"])
            self.game_exe.set(game.get("exe", ""))
            self.real_appid.set(str(game.get("appid", "")))
            self._detect_game()
            self._auto_patch_thread()
        self.log("Batch patch complete!", "ok")
        self._scan_games_thread()

    def _download_mods(self):
        appid = self.ws_appid.get().strip()
        item_ids = self.ws_item_ids.get().strip()
        if not appid or not item_ids:
            messagebox.showwarning("Workshop", "Enter AppID and Workshop ID(s)")
            return
        self.ws_status_label.configure(text="Downloading...")
        self.log(f"Downloading workshop items: {item_ids} for app {appid}")

        def _do():
            steamcmd = Path("C:/steamcmd/steamcmd.exe")
            if not steamcmd.exists():
                self.after(0, lambda: self.log("SteamCMD not found at C:/steamcmd/", "err"))
                self.after(0, lambda: self.ws_status_label.configure(text="SteamCMD not found"))
                return
            ids = [i.strip() for i in item_ids.replace(",", " ").split() if i.strip()]
            cmd = [str(steamcmd)]
            if self.ws_anonymous.get():
                cmd += ["+login", "anonymous"]
            else:
                cmd += ["+login", self.ws_username.get()]
            for wid in ids:
                cmd += ["+workshop_download_item", appid, wid]
            cmd += ["+quit"]

            result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            self.after(0, lambda: self.log(result.stdout[-500:] if result.stdout else "No output", "dim"))
            if result.returncode == 0:
                self.after(0, lambda: self.ws_status_label.configure(text="Done!"))
                self.after(0, lambda: self.log("Workshop download complete!", "ok"))
            else:
                self.after(0, lambda: self.ws_status_label.configure(text="Failed"))
                self.after(0, lambda: self.log(f"SteamCMD error: {result.stderr[:300]}", "err"))

        threading.Thread(target=_do, daemon=True).start()

    def _paste_workshop_url(self):
        try:
            url = self.clipboard_get()
            import re
            m = re.search(r'id=(\d+)', url)
            if m:
                current = self.ws_item_ids.get().strip()
                new_id = m.group(1)
                if current:
                    self.ws_item_ids.set(f"{current} {new_id}")
                else:
                    self.ws_item_ids.set(new_id)
                self.log(f"Pasted workshop ID: {new_id}", "ok")
        except Exception:
            messagebox.showwarning("Paste", "No valid workshop URL in clipboard")

    def _open_workshop_browser(self):
        appid = self.ws_appid.get().strip() or self.real_appid.get().strip()
        if appid and appid != "—":
            import webbrowser
            webbrowser.open(f"https://steamcommunity.com/app/{appid}/workshop/")
        else:
            messagebox.showwarning("Workshop", "Set an AppID first")

    def _refresh_mods(self):
        gd = self.game_dir.get().strip()
        if not gd:
            return
        self.mods_list.configure(state="normal")
        self.mods_list.delete("1.0", "end")

        gd_path = Path(gd)
        appid = self.real_appid.get().strip()

        # Check workshop content folder
        workshop_dirs = []
        if appid:
            steam_base = Path("C:/Program Files (x86)/Steam")
            ws_content = steam_base / "steamapps" / "workshop" / "content" / appid
            if ws_content.exists():
                workshop_dirs.append(ws_content)
            ws_content2 = gd_path / "workshop" / "content" / appid
            if ws_content2.exists():
                workshop_dirs.append(ws_content2)

        if workshop_dirs:
            for ws_dir in workshop_dirs:
                for mod_dir in sorted(ws_dir.iterdir()):
                    if mod_dir.is_dir():
                        size = sum(f.stat().st_size for f in mod_dir.rglob("*") if f.is_file())
                        size_str = f"{size / 1024 / 1024:.1f} MB" if size > 1024*1024 else f"{size / 1024:.0f} KB"
                        self.mods_list.insert("end", f"  {mod_dir.name:>12}  |  {size_str:>8}\n")
        else:
            self.mods_list.insert("end", "  No workshop mods found.\n")
            self.mods_list.insert("end", f"  Checked: workshop/content/{appid or '?'}\n")

        self.mods_list.configure(state="disabled")

    def _open_mods_folder(self):
        gd = self.game_dir.get().strip()
        appid = self.real_appid.get().strip()
        if not gd:
            return
        ws_path = Path(gd) / "workshop" / "content" / (appid or "")
        if ws_path.exists():
            os.startfile(str(ws_path))
        elif Path(gd).exists():
            os.startfile(gd)

    def _start_relay(self):
        relay_script = SCRIPT_DIR / "relay_server.py"
        if not relay_script.exists():
            self.log("relay_server.py not found", "err")
            return
        host = self.relay_server.get()
        port = self.relay_port.get()
        try:
            self._relay_process = subprocess.Popen(
                [sys.executable, str(relay_script), "--host", host, "--port", port],
                cwd=str(SCRIPT_DIR))
            self.relay_start_btn.configure(state="disabled")
            self.relay_stop_btn.configure(state="normal")
            self.relay_status_label.configure(text="Running", text_color=C_GREEN)
            self.relay_status_sidebar.configure(text=f"Relay: {host}:{port}", text_color=C_GREEN)
            self.log(f"Relay server started on {host}:{port}", "ok")
        except Exception as e:
            self.log(f"Failed to start relay: {e}", "err")

    def _stop_relay(self):
        if self._relay_process:
            self._relay_process.terminate()
            self._relay_process = None
        self.relay_start_btn.configure(state="normal")
        self.relay_stop_btn.configure(state="disabled")
        self.relay_status_label.configure(text="Stopped", text_color=C_RED)
        self.relay_status_sidebar.configure(text="Relay: Stopped", text_color=C_TEXT_DIM)
        self.log("Relay server stopped", "dim")

    def _export_all_configs(self):
        """Export all games' INI settings to a shareable JSON file."""
        if not self.games:
            messagebox.showinfo("Export", "No games scanned yet. Scan first.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile="openonlinefix_configs.json",
            title="Export All Game Configs")
        if not path:
            return
        configs = {}
        for game in self.games:
            gdir = game.get("path", "")
            if not gdir:
                continue
            ini_path = Path(gdir) / "OnlineFix.ini"
            ini_data = {}
            if ini_path.exists():
                try:
                    section = "Main"
                    for line in ini_path.read_text(errors="ignore").splitlines():
                        line = line.strip()
                        if line.startswith("[") and line.endswith("]"):
                            section = line[1:-1]
                        elif "=" in line and not line.startswith(";"):
                            k, v = line.split("=", 1)
                            ini_data[f"{section}.{k.strip()}"] = v.strip()
                except Exception:
                    pass
            configs[game.get("name", gdir)] = {
                "appid": game.get("appid", ""),
                "status": game.get("status", "unknown"),
                "path": gdir,
                "arch": game.get("arch", ""),
                "ini_settings": ini_data,
            }
        with open(path, "w") as f:
            json.dump({"version": APP_VERSION, "games": configs}, f, indent=2)
        messagebox.showinfo("Export", f"Exported {len(configs)} game configs to:\n{path}")

    def _import_all_configs(self):
        """Import game configs from a JSON file and apply INI settings."""
        path = filedialog.askopenfilename(
            filetypes=[("JSON", "*.json")],
            title="Import Game Configs")
        if not path:
            return
        try:
            with open(path) as f:
                data = json.load(f)
        except Exception as e:
            messagebox.showerror("Import", f"Failed to read file:\n{e}")
            return
        games_data = data.get("games", {})
        if not games_data:
            messagebox.showinfo("Import", "No game configs found in file.")
            return
        applied = 0
        for name, cfg in games_data.items():
            ini_settings = cfg.get("ini_settings", {})
            if not ini_settings:
                continue
            # Find matching game by appid or name
            match = None
            for g in self.games:
                if str(g.get("appid", "")) == str(cfg.get("appid", "")) and cfg.get("appid"):
                    match = g
                    break
                if g.get("name", "").lower() == name.lower():
                    match = g
                    break
            if not match:
                continue
            gdir = match.get("path", "")
            if not gdir:
                continue
            # Write INI
            ini_path = Path(gdir) / "OnlineFix.ini"
            try:
                sections = {}
                for key, val in ini_settings.items():
                    parts = key.split(".", 1)
                    sec = parts[0] if len(parts) > 1 else "Main"
                    k = parts[1] if len(parts) > 1 else parts[0]
                    sections.setdefault(sec, []).append(f"{k}={val}")
                lines = []
                for sec, entries in sections.items():
                    lines.append(f"[{sec}]")
                    lines.extend(entries)
                    lines.append("")
                ini_path.write_text("\n".join(lines))
                applied += 1
            except Exception:
                pass
        messagebox.showinfo("Import", f"Applied configs to {applied}/{len(games_data)} games.")
        if applied:
            self._scan_games_thread()

    def _save_config(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".json", filetypes=[("JSON", "*.json")],
            title="Save Configuration")
        if not path:
            return
        config = {
            "mode": self.mode_var.get(),
            "game_dir": self.game_dir.get(),
            "game_name": self.game_name.get(),
            "game_exe": self.game_exe.get(),
            "real_appid": self.real_appid.get(),
            "fake_appid": self.fake_appid.get(),
            "arch": self.arch_var.get(),
            "scan_dir": self.scan_dir_var.get(),
            "relay_server": self.relay_server.get(),
            "relay_port": self.relay_port.get(),
        }
        with open(path, "w") as f:
            json.dump(config, f, indent=2)
        self.log(f"Config saved to {path}", "ok")

    def _load_config(self):
        path = filedialog.askopenfilename(
            filetypes=[("JSON", "*.json")], title="Load Configuration")
        if not path:
            return
        with open(path) as f:
            config = json.load(f)
        for key, var in [("mode", self.mode_var), ("game_dir", self.game_dir),
                         ("game_name", self.game_name), ("game_exe", self.game_exe),
                         ("real_appid", self.real_appid), ("fake_appid", self.fake_appid),
                         ("arch", self.arch_var)]:
            if key in config:
                var.set(config[key])
        if "scan_dir" in config:
            self.scan_dir_var.set(config["scan_dir"])
        self.log(f"Config loaded from {path}", "ok")
        self._on_mode_change()

    def _edit_game_ini(self):
        gd = self.game_dir.get().strip()
        if not gd:
            messagebox.showwarning("Edit INI", "No game directory selected")
            return
        ini_path = Path(gd) / "OnlineFix.ini"
        if ini_path.exists():
            os.startfile(str(ini_path))
        else:
            messagebox.showinfo("Edit INI", f"No OnlineFix.ini in {gd}")


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
