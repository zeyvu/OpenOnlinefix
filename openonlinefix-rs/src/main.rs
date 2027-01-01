#![windows_subsystem = "windows"]

mod scanner;
mod patcher;
mod lua_injector;
mod updater;
mod steam;

use eframe::egui;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};

const VERSION: &str = "v1.0.0";
const GITHUB_REPO: &str = "zeyvu/OpenOnlinefix";
const WINDOW_TITLE: &str = "OpenOnlineFix v1.0.0 - by FatBoy Repacks";

fn main() -> eframe::Result<()> {
    let icon_bytes = include_bytes!("../../icon.ico");
    let icon = load_icon_from_ico(icon_bytes);

    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title(WINDOW_TITLE)
            .with_inner_size([1100.0, 750.0])
            .with_min_inner_size([800.0, 500.0])
            .with_icon(icon),
        ..Default::default()
    };

    eframe::run_native(
        WINDOW_TITLE,
        options,
        Box::new(|cc| Ok(Box::new(App::new(cc)))),
    )
}

fn load_icon_from_ico(data: &[u8]) -> egui::IconData {
    let img = image::load_from_memory(data)
        .unwrap_or_else(|_| image::DynamicImage::new_rgba8(32, 32))
        .into_rgba8();
    let (w, h) = img.dimensions();
    egui::IconData {
        rgba: img.into_raw(),
        width: w,
        height: h,
    }
}

#[derive(PartialEq, Clone, Copy)]
enum Page { Games, PatchGame, Workshop, Settings }

#[derive(PartialEq, Clone, Copy)]
enum GameFilter { All, Patched, Unpatched, NoSteamApi }

#[derive(PartialEq, Clone, Copy)]
enum SortOption { Name, Status, AppId }

#[derive(Clone)]
pub struct GameInfo {
    pub name: String,
    pub path: PathBuf,
    pub appid: String,
    pub status: String,
    pub has_backup: bool,
    pub arch: String,
    pub engine: String,
    pub executables: Vec<String>,
    pub steam_dlls: Vec<PathBuf>,
    pub sdk_version: String,
    pub workshop_enabled: bool,
    pub real_appid: String,
    pub fake_appid: String,
    pub header_url: String,
}

impl GameInfo {
    pub fn is_patched(&self) -> bool { self.status == "PATCHED" }
    pub fn has_steam_api(&self) -> bool { !self.steam_dlls.is_empty() }
}

struct App {
    page: Page,
    games: Arc<Mutex<Vec<GameInfo>>>,
    game_filter: GameFilter,
    sort_option: SortOption,
    search_query: String,
    scanning: Arc<Mutex<bool>>,
    scan_progress: Arc<Mutex<String>>,
    game_folders: Vec<PathBuf>,
    log_messages: Vec<(String, LogLevel)>,
    // Patch page
    patch_game_name: String,
    patch_game_dir: String,
    patch_game_exe: String,
    patch_real_appid: String,
    patch_fake_appid: String,
    patch_mode: PatchMode,
    patch_workshop: bool,
    patch_manifest_zip: String,
    patch_unlock_dlc: bool,
    patch_achievements: bool,
    patch_auth_ticket: bool,
    patch_language: String,
    patch_extra_dlls: String,
    patch_arch: String,
    // Image cache
    img_cache: Arc<Mutex<std::collections::HashMap<String, ImageState>>>,
    tex_cache: std::collections::HashMap<String, egui::TextureHandle>,
    show_details: Option<usize>,
    update_available: Option<String>,
    update_url: String,
    update_banner_dismissed: bool,
    updating: bool,
    update_check_result: Arc<Mutex<Option<(String, String)>>>,
    update_dl_result: Arc<Mutex<Option<Result<(), String>>>>,
    // Settings - Relay Server
    relay_server: String,
    relay_port: String,
    relay_enabled: bool,
    relay_running: bool,
    relay_process: Option<std::process::Child>,
    // Workshop - Download Mods
    ws_appid: String,
    ws_item_ids: String,
    ws_anonymous: bool,
    ws_username: String,
    ws_status: String,
    ws_mods_list: String,
}

enum ImageState { Loading, Loaded(Vec<u8>), Failed }

#[derive(PartialEq, Clone, Copy)]
enum PatchMode { UniversalProxy, HookMode, Emulator }

#[derive(Clone)]
enum LogLevel { Info, Ok, Warn, Error }

// Colors — Python CTK palette
const BG_DARK: [u8; 3] = [13, 15, 20];       // #0d0f14 sidebar
const BG_MAIN: [u8; 3] = [18, 20, 26];       // #12141a main
const BG_CARD: [u8; 3] = [26, 29, 39];       // #1a1d27 card
const BG_CARD_HOVER: [u8; 3] = [34, 38, 58]; // #22263a hover
const BG_INPUT: [u8; 3] = [20, 23, 30];      // entry bg
const BG_BTN: [u8; 3] = [55, 65, 81];        // #374151
const BG_BTN_HOVER: [u8; 3] = [75, 85, 99];  // #4b5563
const BG_SIDEBAR_ACTIVE: [u8; 3] = [30, 34, 48]; // #1e2230
const BG_SIDEBAR_HOVER: [u8; 3] = [26, 29, 39];  // same as card
const TEXT_DIM: [u8; 3] = [107, 114, 128];    // #6b7280
const TEXT_LIGHT: [u8; 3] = [224, 224, 232];  // bright text
const BLUE: [u8; 3] = [91, 127, 255];        // #5b7fff accent
const BLUE_HOVER: [u8; 3] = [123, 159, 255]; // #7b9fff
const GREEN: [u8; 3] = [5, 150, 105];        // #059669
const GREEN_HOVER: [u8; 3] = [16, 185, 129]; // #10b981
const GREEN_BADGE: [u8; 3] = [74, 222, 128]; // #4ade80
const RED: [u8; 3] = [220, 38, 38];          // #dc2626
const RED_HOVER: [u8; 3] = [239, 68, 68];    // #ef4444
const ORANGE: [u8; 3] = [251, 146, 60];
const ACCENT_BLUE: [u8; 3] = [91, 127, 255];
const BORDER_COLOR: [u8; 3] = [42, 47, 60];

fn c(rgb: [u8; 3]) -> egui::Color32 { egui::Color32::from_rgb(rgb[0], rgb[1], rgb[2]) }

impl App {
    fn new(_cc: &eframe::CreationContext<'_>) -> Self {
        let mut app = Self {
            page: Page::Games,
            games: Arc::new(Mutex::new(Vec::new())),
            game_filter: GameFilter::All,
            sort_option: SortOption::Name,
            search_query: String::new(),
            scanning: Arc::new(Mutex::new(false)),
            scan_progress: Arc::new(Mutex::new(String::new())),
            game_folders: vec![PathBuf::from(r"C:\Games")],
            log_messages: Vec::new(),
            patch_game_name: String::new(),
            patch_game_dir: String::new(),
            patch_game_exe: String::new(),
            patch_real_appid: String::new(),
            patch_fake_appid: "480".to_string(),
            patch_mode: PatchMode::UniversalProxy,
            patch_workshop: false,
            patch_manifest_zip: String::new(),
            patch_unlock_dlc: true,
            patch_achievements: true,
            patch_auth_ticket: false,
            patch_language: "english".to_string(),
            patch_extra_dlls: String::new(),
            patch_arch: "x64".to_string(),
            img_cache: Arc::new(Mutex::new(std::collections::HashMap::new())),
            tex_cache: std::collections::HashMap::new(),
            show_details: None,
            update_available: None,
            update_url: String::new(),
            update_banner_dismissed: false,
            updating: false,
            update_check_result: Arc::new(Mutex::new(None)),
            update_dl_result: Arc::new(Mutex::new(None)),
            relay_server: "127.0.0.1".to_string(),
            relay_port: "1337".to_string(),
            relay_enabled: true,
            relay_running: false,
            relay_process: None,
            ws_appid: String::new(),
            ws_item_ids: String::new(),
            ws_anonymous: true,
            ws_username: String::new(),
            ws_status: String::new(),
            ws_mods_list: String::new(),
        };
        app.start_scan();
        app.check_for_updates();
        app
    }

    fn check_for_updates(&self) {
        let result = self.update_check_result.clone();
        std::thread::spawn(move || {
            if let Some(info) = updater::check_latest_version(GITHUB_REPO, VERSION) {
                *result.lock().unwrap() = Some(info);
            }
        });
    }

    fn start_scan(&self) {
        let games = self.games.clone();
        let scanning = self.scanning.clone();
        let progress = self.scan_progress.clone();
        let folders = self.game_folders.clone();
        *scanning.lock().unwrap() = true;
        *progress.lock().unwrap() = "Scanning...".to_string();
        std::thread::spawn(move || {
            let found = scanner::scan_game_folders(&folders, &progress);
            *games.lock().unwrap() = found;
            *scanning.lock().unwrap() = false;
            *progress.lock().unwrap() = String::new();
        });
    }

    fn request_image(&self, url: &str) {
        if url.is_empty() { return; }
        { let cache = self.img_cache.lock().unwrap(); if cache.contains_key(url) { return; } }
        self.img_cache.lock().unwrap().insert(url.to_string(), ImageState::Loading);
        let url_clone = url.to_string();
        let cache = self.img_cache.clone();
        std::thread::spawn(move || {
            match reqwest::blocking::get(&url_clone) {
                Ok(resp) if resp.status().is_success() => {
                    if let Ok(bytes) = resp.bytes() {
                        cache.lock().unwrap().insert(url_clone, ImageState::Loaded(bytes.to_vec()));
                    }
                }
                _ => { cache.lock().unwrap().insert(url_clone, ImageState::Failed); }
            }
        });
    }

    fn log(&mut self, msg: &str, level: LogLevel) {
        self.log_messages.push((msg.to_string(), level));
        if self.log_messages.len() > 200 { self.log_messages.remove(0); }
    }
}

fn section_frame() -> egui::Frame {
    egui::Frame::NONE
        .fill(c(BG_CARD))
        .corner_radius(8)
        .inner_margin(egui::Margin::same(16))
        .stroke(egui::Stroke::new(1.0, c(BORDER_COLOR)))
}

fn input_frame() -> egui::Frame {
    egui::Frame::NONE
        .fill(c(BG_INPUT))
        .corner_radius(6)
        .inner_margin(egui::Margin::symmetric(10, 7))
        .stroke(egui::Stroke::new(1.0, c(BORDER_COLOR)))
}

fn styled_btn(label: &str, color: [u8; 3]) -> egui::Button<'_> {
    egui::Button::new(egui::RichText::new(label).color(egui::Color32::WHITE).size(13.0))
        .fill(c(color))
        .corner_radius(6)
        .min_size(egui::vec2(110.0, 36.0))
}

fn small_btn(label: &str, color: [u8; 3]) -> egui::Button<'_> {
    egui::Button::new(egui::RichText::new(label).color(egui::Color32::WHITE).size(12.0))
        .fill(c(color))
        .corner_radius(6)
        .min_size(egui::vec2(80.0, 28.0))
}

impl eframe::App for App {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        ctx.set_visuals(dark_visuals());
        let busy = *self.scanning.lock().unwrap() || self.updating;
        ctx.request_repaint_after(std::time::Duration::from_millis(if busy { 100 } else { 500 }));

        // Poll update check result
        if self.update_available.is_none() {
            if let Some((tag, url)) = self.update_check_result.lock().unwrap().take() {
                self.update_available = Some(tag);
                self.update_url = url;
            }
        }
        // Poll update download result
        if self.updating {
            if let Some(result) = self.update_dl_result.lock().unwrap().take() {
                self.updating = false;
                match result {
                    Ok(()) => {
                        self.update_banner_dismissed = true;
                        self.log_messages.push(("Update complete! Restart the app.".to_string(), LogLevel::Ok));
                    }
                    Err(e) => {
                        self.log_messages.push((format!("Update failed: {e}"), LogLevel::Error));
                    }
                }
            }
        }

        egui::SidePanel::left("sidebar")
            .exact_width(200.0)
            .frame(egui::Frame::NONE.fill(c(BG_DARK)).inner_margin(egui::Margin::symmetric(10, 0)))
            .show(ctx, |ui| self.draw_sidebar(ui));

        egui::CentralPanel::default()
            .frame(egui::Frame::NONE.fill(c(BG_MAIN)).inner_margin(egui::Margin { left: 28, right: 28, top: 24, bottom: 10 }))
            .show(ctx, |ui| {
                // Update banner
                if self.update_available.is_some() && !self.update_banner_dismissed {
                    let tag = self.update_available.clone().unwrap();
                    egui::Frame::NONE.fill(egui::Color32::from_rgb(30, 58, 95)).corner_radius(8).inner_margin(egui::Margin::symmetric(16, 10)).show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(egui::RichText::new(format!("⬆  New version {tag} available!")).size(12.0).color(egui::Color32::from_rgb(123, 184, 255)).strong());
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                if ui.add(egui::Button::new(egui::RichText::new("✕").size(12.0).color(c(TEXT_DIM))).fill(egui::Color32::TRANSPARENT).corner_radius(6).min_size(egui::vec2(28.0, 28.0))).clicked() {
                                    self.update_banner_dismissed = true;
                                }
                                ui.add_space(4.0);
                                let btn_text = if self.updating { "Updating..." } else { "Update Now" };
                                let btn_color = if self.updating { BG_BTN } else { GREEN };
                                let btn = egui::Button::new(egui::RichText::new(btn_text).size(11.0).color(egui::Color32::WHITE).strong())
                                    .fill(c(btn_color)).corner_radius(6).min_size(egui::vec2(110.0, 28.0));
                                if ui.add_enabled(!self.updating, btn).clicked() {
                                    self.updating = true;
                                    let result = self.update_dl_result.clone();
                                    let tag = tag.clone();
                                    std::thread::spawn(move || {
                                        let r = updater::download_and_replace(GITHUB_REPO, &tag);
                                        *result.lock().unwrap() = Some(r);
                                    });
                                }
                            });
                        });
                    });
                    ui.add_space(12.0);
                }

                match self.page {
                    Page::Games => self.draw_games_page(ui, ctx),
                    Page::PatchGame => self.draw_patch_page(ui),
                    Page::Workshop => self.draw_workshop_page(ui),
                    Page::Settings => self.draw_settings_page(ui),
                }
            });

        if let Some(idx) = self.show_details {
            let games = self.games.lock().unwrap();
            if let Some(game) = games.get(idx).cloned() {
                drop(games);
                let mut open = true;
                egui::Window::new(format!("Game Details — {}", game.name))
                    .open(&mut open)
                    .resizable(false)
                    .default_size([520.0, 580.0])
                    .frame(egui::Frame::window(&ctx.style()).fill(c(BG_MAIN)).inner_margin(egui::Margin::same(16)))
                    .show(ctx, |ui| self.draw_game_details(ui, &game, ctx));
                if !open { self.show_details = None; }
            }
        }
    }
}

impl App {
    fn sidebar_button(ui: &mut egui::Ui, label: &str, selected: bool) -> bool {
        let w = ui.available_width();
        let (rect, response) = ui.allocate_exact_size(egui::vec2(w, 42.0), egui::Sense::click());
        let hovered = response.hovered();
        let bg = if selected { c(BG_SIDEBAR_ACTIVE) }
                 else if hovered { c(BG_SIDEBAR_HOVER) }
                 else { egui::Color32::TRANSPARENT };
        let text_color = if selected { c(TEXT_LIGHT) } else { c(TEXT_DIM) };
        let p = ui.painter_at(rect);
        p.rect_filled(rect, egui::CornerRadius::same(8), bg);
        p.text(
            egui::pos2(rect.min.x + 16.0, rect.center().y),
            egui::Align2::LEFT_CENTER,
            label,
            egui::FontId::proportional(13.0),
            text_color,
        );
        response.clicked()
    }

    fn draw_sidebar(&mut self, ui: &mut egui::Ui) {
        ui.add_space(20.0);
        ui.horizontal(|ui| {
            ui.add_space(16.0);
            ui.label(egui::RichText::new("OpenOnlineFix").size(16.0).color(c(ACCENT_BLUE)).strong());
        });
        ui.add_space(24.0);

        for (label, page) in [
            ("🎮  Games", Page::Games),
            ("🔧  Patch Game", Page::PatchGame),
            ("📦  Workshop", Page::Workshop),
        ] {
            if Self::sidebar_button(ui, label, self.page == page) { self.page = page; }
            ui.add_space(2.0);
        }

        ui.with_layout(egui::Layout::bottom_up(egui::Align::LEFT), |ui| {
            ui.add_space(16.0);
            ui.horizontal(|ui| {
                ui.add_space(20.0);
                let ver_color = if self.update_available.is_some() { egui::Color32::from_rgb(251, 191, 36) } else { egui::Color32::from_rgb(58, 61, 74) };
                let ver_text = if self.update_available.is_some() { format!("{VERSION} — Update available!") } else { format!("{VERSION} — Universal Patch") };
                ui.label(egui::RichText::new(ver_text).size(9.0).color(ver_color));
            });
            ui.add_space(2.0);
            let scanning = *self.scanning.lock().unwrap();
            let relay_text = if scanning { "Scanning..." } else if self.relay_running { "Relay: Running" } else { "Relay: Stopped" };
            let relay_color = if self.relay_running { c(GREEN_BADGE) } else { c(TEXT_DIM) };
            ui.horizontal(|ui| {
                ui.add_space(20.0);
                ui.label(egui::RichText::new(relay_text).size(10.0).color(relay_color));
            });
            ui.add_space(8.0);
            if Self::sidebar_button(ui, "⚙  Settings", self.page == Page::Settings) { self.page = Page::Settings; }
            ui.add_space(4.0);
            // Separator line — full width with padding like Python (padx=16)
            ui.horizontal(|ui| {
                ui.add_space(6.0);
                let w = ui.available_width() - 6.0;
                let (sep_rect, _) = ui.allocate_exact_size(egui::vec2(w, 1.0), egui::Sense::hover());
                ui.painter().rect_filled(sep_rect, 0, c(BORDER_COLOR));
            });
        });
    }

    fn draw_games_page(&mut self, ui: &mut egui::Ui, ctx: &egui::Context) {
        // Title + buttons
        ui.horizontal(|ui| {
            ui.label(egui::RichText::new("Games").size(24.0).color(egui::Color32::WHITE).strong());
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if ui.add(styled_btn("Batch Patch All", BG_BTN)).clicked() {}
                ui.add_space(8.0);
                if ui.add(styled_btn("Add Game Folder", BG_BTN)).clicked() {
                    if let Some(folder) = rfd::FileDialog::new().pick_folder() {
                        if !self.game_folders.contains(&folder) { self.game_folders.push(folder); self.start_scan(); }
                    }
                }
                ui.add_space(8.0);
                if ui.add(styled_btn("Scan Games", BLUE)).clicked() { self.start_scan(); }
            });
        });
        ui.add_space(16.0);

        // Search + Sort row
        ui.horizontal(|ui| {
            let avail = ui.available_width();
            let search_frame = egui::Frame::NONE.fill(c(BG_INPUT)).corner_radius(8).inner_margin(egui::Margin::symmetric(12, 10)).stroke(egui::Stroke::new(1.0, c(BORDER_COLOR)));
            search_frame.show(ui, |ui| {
                ui.set_width(avail - 170.0);
                ui.add(egui::TextEdit::singleline(&mut self.search_query)
                    .hint_text(egui::RichText::new("🔍  Search by name or App ID...").color(c(TEXT_DIM)))
                    .text_color(egui::Color32::WHITE).frame(false).desired_width(ui.available_width()));
            });
            ui.add_space(8.0);
            let sort_label = match self.sort_option { SortOption::Name => "Name", SortOption::Status => "Status", SortOption::AppId => "App ID" };
            egui::ComboBox::from_id_salt("sort_combo")
                .selected_text(egui::RichText::new(format!("Sort:  {sort_label}")).size(12.0).color(c(TEXT_LIGHT)))
                .width(110.0)
                .show_ui(ui, |ui| {
                    ui.selectable_value(&mut self.sort_option, SortOption::Name, "Name");
                    ui.selectable_value(&mut self.sort_option, SortOption::Status, "Status");
                    ui.selectable_value(&mut self.sort_option, SortOption::AppId, "App ID");
                });
        });
        ui.add_space(10.0);

        // Filter tabs — like Python CTK
        let games = self.games.lock().unwrap().clone();
        let pc = games.iter().filter(|g| g.is_patched()).count();
        let uc = games.iter().filter(|g| !g.is_patched() && g.has_steam_api()).count();
        let nc = games.iter().filter(|g| !g.has_steam_api()).count();

        ui.horizontal(|ui| {
            for (label, filter) in [
                ("All", GameFilter::All),
                ("Patched", GameFilter::Patched),
                ("Unpatched", GameFilter::Unpatched),
                ("No Steam API", GameFilter::NoSteamApi),
            ] {
                let sel = self.game_filter == filter;
                let btn = egui::Button::new(egui::RichText::new(label).size(11.0)
                    .color(if sel { c(TEXT_LIGHT) } else { c(TEXT_DIM) }))
                    .fill(if sel { c(BLUE) } else { egui::Color32::TRANSPARENT })
                    .corner_radius(6).min_size(egui::vec2(90.0, 30.0));
                if ui.add(btn).clicked() { self.game_filter = filter; }
                ui.add_space(4.0);
            }
        });
        ui.add_space(8.0);

        // Game grid
        let mut filtered: Vec<(usize, GameInfo)> = games.iter().enumerate().filter(|(_, g)| {
            let sm = self.search_query.is_empty() || g.name.to_lowercase().contains(&self.search_query.to_lowercase());
            let fm = match self.game_filter {
                GameFilter::All => true,
                GameFilter::Patched => g.is_patched(),
                GameFilter::Unpatched => !g.is_patched() && g.has_steam_api(),
                GameFilter::NoSteamApi => !g.has_steam_api(),
            };
            sm && fm
        }).map(|(i, g)| (i, g.clone())).collect();

        // Apply sorting
        match self.sort_option {
            SortOption::Name => filtered.sort_by(|a, b| a.1.name.to_lowercase().cmp(&b.1.name.to_lowercase())),
            SortOption::Status => filtered.sort_by(|a, b| a.1.status.cmp(&b.1.status)),
            SortOption::AppId => filtered.sort_by(|a, b| {
                let a_id: u64 = a.1.appid.parse().unwrap_or(0);
                let b_id: u64 = b.1.appid.parse().unwrap_or(0);
                a_id.cmp(&b_id)
            }),
        }

        let avail = ui.available_width();
        let gap = 12.0;
        let cols = ((avail + gap) / (230.0 + gap)).floor().max(1.0).min(5.0) as usize;
        let card_w = ((avail - gap * (cols as f32 - 1.0)) / cols as f32).max(180.0);

        // Reserve space for bottom status bar
        let status_h = 36.0;
        egui::ScrollArea::vertical().max_height(ui.available_height() - status_h - 12.0).show(ui, |ui| {
            let mut i = 0;
            while i < filtered.len() {
                ui.horizontal(|ui| {
                    for j in 0..cols {
                        if i + j >= filtered.len() { break; }
                        let (idx, ref game) = filtered[i + j];
                        self.draw_game_card(ui, ctx, game, idx, card_w);
                        if j + 1 < cols { ui.add_space(gap); }
                    }
                });
                ui.add_space(gap);
                i += cols;
            }
            ui.add_space(8.0);
        });

        // Status bar at bottom — full width, like Python CTK
        ui.add_space(4.0);
        let sb_frame = egui::Frame::NONE.fill(c(BG_CARD)).corner_radius(8).inner_margin(egui::Margin::symmetric(16, 8));
        sb_frame.show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.horizontal(|ui| {
                let scanning = *self.scanning.lock().unwrap();
                if scanning {
                    ui.label(egui::RichText::new("Scanning...").size(10.0).color(c(TEXT_DIM)));
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.label(egui::RichText::new(self.scan_progress.lock().unwrap().clone()).size(10.0).color(c(TEXT_DIM)));
                    });
                } else {
                    ui.label(egui::RichText::new(format!("{} games  |  ✓ {} patched  |  △ {} unpatched  |  ✗ {} no API",
                        games.len(), pc, uc, nc)).size(10.0).color(c(TEXT_DIM)));
                }
            });
        });
    }

    fn draw_game_card(&mut self, ui: &mut egui::Ui, ctx: &egui::Context, game: &GameInfo, idx: usize, width: f32) {
        let img_h = 136.0;
        let info_h = 120.0;
        let card_h = img_h + info_h;
        let (rect, response) = ui.allocate_exact_size(egui::vec2(width, card_h), egui::Sense::click());
        if !ui.is_rect_visible(rect) { return; }

        let p = ui.painter_at(rect);
        let cr = egui::CornerRadius::same(10);
        let bg = if response.hovered() { c(BG_CARD_HOVER) } else { c(BG_CARD) };

        p.rect_filled(rect, cr, bg);
        p.rect_stroke(rect, cr, egui::Stroke::new(1.0, c(BORDER_COLOR)), egui::StrokeKind::Outside);

        // Image area — padded inside card like Python (padx=6, pady=(6,0))
        let img_rect = egui::Rect::from_min_size(
            egui::pos2(rect.min.x + 6.0, rect.min.y + 6.0),
            egui::vec2(width - 12.0, img_h - 6.0),
        );
        let mut drew = false;
        if !game.header_url.is_empty() {
            self.request_image(&game.header_url);
            let tex_key = format!("h_{}", game.appid);
            if !self.tex_cache.contains_key(&tex_key) {
                let cache = self.img_cache.lock().unwrap();
                if let Some(ImageState::Loaded(bytes)) = cache.get(&game.header_url) {
                    if let Ok(dyn_img) = image::load_from_memory(bytes) {
                        let rgba = dyn_img.into_rgba8();
                        let size = [rgba.width() as usize, rgba.height() as usize];
                        let ci = egui::ColorImage::from_rgba_unmultiplied(size, &rgba.into_raw());
                        let tex = ctx.load_texture(&tex_key, ci, egui::TextureOptions::LINEAR);
                        drop(cache);
                        self.tex_cache.insert(tex_key.clone(), tex);
                    }
                }
            }
            if let Some(tex) = self.tex_cache.get(&tex_key) {
                p.image(tex.id(), img_rect, egui::Rect::from_min_max(egui::pos2(0.0, 0.0), egui::pos2(1.0, 1.0)), egui::Color32::WHITE);
                drew = true;
            }
        }
        if !drew {
            p.rect_filled(img_rect, egui::CornerRadius::same(8), egui::Color32::from_rgb(31, 41, 55));
            p.text(img_rect.center(), egui::Align2::CENTER_CENTER,
                &game.name.chars().next().unwrap_or('?').to_uppercase().to_string(),
                egui::FontId::proportional(28.0), c(BG_BTN));
        }

        let pad_x = 10.0;
        let ty = img_rect.max.y + 10.0;

        // Game name — bold, 12px like Python
        let ng = p.layout_no_wrap(game.name.clone(), egui::FontId::proportional(13.0), c(TEXT_LIGHT));
        let nr = egui::Rect::from_min_size(egui::pos2(rect.min.x + pad_x, ty), egui::vec2(width - pad_x * 2.0, ng.size().y));
        p.with_clip_rect(nr).galley(egui::pos2(rect.min.x + pad_x, ty), ng, c(TEXT_LIGHT));

        // App ID + engine info
        let engine = &game.engine;
        let at = if game.appid.is_empty() { "App ID: —".to_string() }
        else if !engine.is_empty() { format!("App ID: {}  •  {}", game.appid, engine) }
        else { format!("App ID: {}", game.appid) };
        p.text(egui::pos2(rect.min.x + pad_x, ty + 20.0), egui::Align2::LEFT_TOP, &at, egui::FontId::proportional(9.5), c(TEXT_DIM));

        // Status badge row
        let by = ty + 40.0;
        let (bt, bc) = match game.status.as_str() {
            "PATCHED" => ("PATCHED", c(GREEN_BADGE)),
            "NO STEAM API" => ("NO STEAM API", c(ORANGE)),
            _ => ("UNPATCHED", c(ORANGE)),
        };
        let bw = if bt == "NO STEAM API" { 86.0 } else { 72.0 };
        let br = egui::Rect::from_min_size(egui::pos2(rect.min.x + pad_x, by), egui::vec2(bw, 20.0));
        p.rect_filled(br, egui::CornerRadius::same(4), bc);
        p.text(br.center(), egui::Align2::CENTER_CENTER, bt, egui::FontId::proportional(9.0), egui::Color32::from_rgb(0, 0, 0));

        if game.has_backup {
            let bkr = egui::Rect::from_min_size(egui::pos2(br.max.x + 4.0, by), egui::vec2(26.0, 20.0));
            p.rect_filled(bkr, egui::CornerRadius::same(4), c(BG_BTN));
            p.text(bkr.center(), egui::Align2::CENTER_CENTER, "BK", egui::FontId::proportional(8.0), c(TEXT_DIM));
        }

        // Details button — right side
        let dr = egui::Rect::from_min_size(egui::pos2(rect.max.x - 52.0, by), egui::vec2(42.0, 20.0));
        p.rect_filled(dr, egui::CornerRadius::same(4), c(BG_BTN));
        p.text(dr.center(), egui::Align2::CENTER_CENTER, "Details", egui::FontId::proportional(8.0), c(TEXT_LIGHT));

        // Play button row
        if !game.executables.is_empty() {
            let play_y = by + 30.0;
            let play_r = egui::Rect::from_min_size(egui::pos2(rect.min.x + pad_x, play_y), egui::vec2(56.0, 24.0));
            p.rect_filled(play_r, egui::CornerRadius::same(5), c(GREEN));
            p.text(play_r.center(), egui::Align2::CENTER_CENTER, "▶ Play", egui::FontId::proportional(10.0), egui::Color32::WHITE);
        }

        if response.clicked() { self.show_details = Some(idx); }
    }

    fn draw_game_details(&mut self, ui: &mut egui::Ui, game: &GameInfo, ctx: &egui::Context) {
        egui::ScrollArea::vertical().show(ui, |ui| {
            ui.set_width(ui.available_width());

            // Header image — full width like Python
            if !game.header_url.is_empty() {
                self.request_image(&game.header_url);
                let tex_key = format!("det_{}", game.appid);
                if !self.tex_cache.contains_key(&tex_key) {
                    let cache = self.img_cache.lock().unwrap();
                    if let Some(ImageState::Loaded(bytes)) = cache.get(&game.header_url) {
                        if let Ok(dyn_img) = image::load_from_memory(bytes) {
                            let rgba = dyn_img.into_rgba8();
                            let size = [rgba.width() as usize, rgba.height() as usize];
                            let ci = egui::ColorImage::from_rgba_unmultiplied(size, &rgba.into_raw());
                            let tex = ctx.load_texture(&tex_key, ci, egui::TextureOptions::LINEAR);
                            drop(cache);
                            self.tex_cache.insert(tex_key.clone(), tex);
                        }
                    }
                }
                if let Some(tex) = self.tex_cache.get(&tex_key) {
                    let w = ui.available_width();
                    let h = w * 0.465;
                    let img = egui::Image::new(tex).fit_to_exact_size(egui::vec2(w, h)).corner_radius(8);
                    ui.add(img);
                    ui.add_space(12.0);
                }
            }

            // Game name — large bold
            ui.label(egui::RichText::new(&game.name).size(20.0).strong().color(c(TEXT_LIGHT)));
            ui.add_space(12.0);

            // Info card — like Python CTK
            let info_frame = egui::Frame::NONE.fill(c(BG_CARD)).corner_radius(10).stroke(egui::Stroke::new(1.0, c(BORDER_COLOR))).inner_margin(egui::Margin { left: 16, right: 16, top: 12, bottom: 12 });
            info_frame.show(ui, |ui| {
                ui.set_width(ui.available_width());
                let exe_name = game.executables.first().cloned().unwrap_or_else(|| "—".to_string());
                let engine_str = if game.engine.is_empty() { "—".to_string() } else { game.engine.clone() };
                let details = [
                    ("App ID", game.appid.clone()),
                    ("Directory", game.path.to_string_lossy().to_string()),
                    ("Executable", exe_name),
                    ("Engine", engine_str),
                    ("Status", game.status.to_uppercase()),
                    ("Backup", (if game.has_backup { "Yes" } else { "No" }).to_string()),
                    ("Real AppID INI", game.appid.clone()),
                    ("Fake AppID INI", if game.appid.is_empty() { "—".to_string() } else { "480".to_string() }),
                    ("Workshop", (if game.workshop_enabled { "Enabled" } else { "Disabled" }).to_string()),
                    ("SDK Version", if game.sdk_version.is_empty() { "—".to_string() } else { game.sdk_version.clone() }),
                ];
                for (label, value) in details {
                    ui.horizontal(|ui| {
                        let lbl = egui::RichText::new(format!("{}:", label)).size(11.0).strong().color(c(TEXT_DIM));
                        ui.allocate_ui(egui::vec2(130.0, 16.0), |ui| { ui.label(lbl); });
                        let val_color = if label == "Status" {
                            if game.is_patched() { c(GREEN_BADGE) } else { c(ORANGE) }
                        } else { c(TEXT_LIGHT) };
                        ui.label(egui::RichText::new(value).size(11.0).color(val_color));
                    });
                    ui.add_space(2.0);
                }
            });
            ui.add_space(8.0);

            // Steam DLLs Found card
            let dll_frame = egui::Frame::NONE.fill(c(BG_CARD)).corner_radius(10).stroke(egui::Stroke::new(1.0, c(BORDER_COLOR))).inner_margin(egui::Margin { left: 16, right: 16, top: 12, bottom: 12 });
            dll_frame.show(ui, |ui| {
                ui.set_width(ui.available_width());
                ui.label(egui::RichText::new("Steam DLLs Found").size(12.0).strong().color(c(TEXT_LIGHT)));
                ui.add_space(4.0);
                let dlls = &game.steam_dlls;
                if dlls.is_empty() {
                    ui.label(egui::RichText::new("  Scanning...").size(10.0).color(c(TEXT_DIM)).family(egui::FontFamily::Monospace));
                } else {
                    for dll in dlls {
                        ui.label(egui::RichText::new(format!("  {}", dll.display())).size(10.0).color(c(TEXT_DIM)).family(egui::FontFamily::Monospace));
                    }
                }
            });
            ui.add_space(12.0);

            // Action buttons row
            ui.horizontal(|ui| {
                if ui.add(styled_btn("▶  Launch Game", GREEN)).clicked() {
                    if let Some(exe) = game.executables.first() {
                        let _ = std::process::Command::new(game.path.join(exe)).current_dir(&game.path).spawn();
                    }
                }
                ui.add_space(6.0);
                if ui.add(styled_btn("🔧  Patch", BLUE)).clicked() {
                    self.patch_game_dir = game.path.to_string_lossy().to_string();
                    self.patch_game_name = game.name.clone();
                    self.patch_real_appid = game.appid.clone();
                    self.patch_arch = game.arch.clone();
                    if let Some(exe) = game.executables.first() { self.patch_game_exe = exe.clone(); }
                    self.page = Page::PatchGame;
                    self.show_details = None;
                }
                ui.add_space(6.0);
                if ui.add(styled_btn("📂  Open Folder", BG_BTN)).clicked() {
                    let _ = open::that(&game.path);
                }
                if game.is_patched() {
                    ui.add_space(6.0);
                    if ui.add(styled_btn("↺  Unpatch", RED)).clicked() {
                        // unpatch action
                    }
                }
            });

            // Steam Library button
            ui.add_space(6.0);
            let steam_path = steam::get_steam_path();
            let in_lib = steam_path.as_ref().map(|sp| {
                sp.join("config").join("stplug-in").join(format!("{}.lua", game.appid)).exists()
                || sp.join("steamapps").join(format!("appmanifest_{}.acf", game.appid)).exists()
            }).unwrap_or(false);

            if in_lib {
                if ui.add(egui::Button::new(egui::RichText::new("➖  Remove from Steam Library").size(12.0).strong().color(egui::Color32::WHITE))
                    .fill(egui::Color32::from_rgb(159, 18, 57)).corner_radius(8).min_size(egui::vec2(0.0, 34.0))).clicked() {
                    if let Some(sp) = &steam_path { lua_injector::uninstall_app(&game.appid, sp); lua_injector::unlink_game(&game.appid, sp); }
                }
            } else {
                if ui.add(egui::Button::new(egui::RichText::new("➕  Add to Steam Library (Manifest ZIP)").size(12.0).strong().color(egui::Color32::WHITE))
                    .fill(egui::Color32::from_rgb(29, 78, 216)).corner_radius(8).min_size(egui::vec2(0.0, 34.0))).clicked() {
                    if let Some(zip) = rfd::FileDialog::new().add_filter("ZIP", &["zip"]).set_title(format!("Select Manifest ZIP for {}", game.name)).pick_file() {
                        if let Some(sp) = &steam_path {
                            if lua_injector::install_zip(&zip, sp) { lua_injector::link_game(&game.appid, &game.name, &game.path, sp); }
                        }
                    }
                }
            }
        });
    }

    fn draw_patch_page(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical().show(ui, |ui| {
            ui.label(egui::RichText::new("Patch Game").size(24.0).color(egui::Color32::WHITE).strong());
            ui.add_space(12.0);

            // --- Patch Mode section ---
            section_frame().show(ui, |ui| {
                ui.label(egui::RichText::new("Patch Mode").size(14.0).strong().color(egui::Color32::WHITE));
                ui.add_space(6.0);
                ui.horizontal(|ui| {
                    ui.radio_value(&mut self.patch_mode, PatchMode::UniversalProxy, "Universal Proxy");
                    ui.add_space(12.0);
                    ui.radio_value(&mut self.patch_mode, PatchMode::HookMode, "Hook Mode");
                    ui.add_space(12.0);
                    ui.radio_value(&mut self.patch_mode, PatchMode::Emulator, "Emulator (LAN)");
                });
            });
            ui.add_space(10.0);

            // --- Game Configuration section ---
            section_frame().show(ui, |ui| {
                ui.label(egui::RichText::new("Game Configuration").size(14.0).strong().color(egui::Color32::WHITE));
                ui.add_space(8.0);

                let field_w = ui.available_width();
                // Game Name
                ui.horizontal(|ui| {
                    ui.add_sized([90.0, 18.0], egui::Label::new(egui::RichText::new("Game Name:").size(12.0).color(c(TEXT_DIM))));
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.patch_game_name).text_color(egui::Color32::WHITE).frame(false).desired_width(field_w - 120.0));
                    });
                });
                ui.add_space(4.0);

                // Directory
                ui.horizontal(|ui| {
                    ui.add_sized([90.0, 18.0], egui::Label::new(egui::RichText::new("Directory:").size(12.0).color(c(TEXT_DIM))));
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.patch_game_dir).text_color(egui::Color32::WHITE).frame(false).desired_width(field_w - 220.0));
                    });
                    if ui.add(small_btn("Browse", BG_BTN)).clicked() {
                        if let Some(f) = rfd::FileDialog::new().pick_folder() { self.patch_game_dir = f.to_string_lossy().to_string(); }
                    }
                });
                ui.add_space(4.0);

                // AppIDs row
                ui.horizontal(|ui| {
                    ui.add_sized([90.0, 18.0], egui::Label::new(egui::RichText::new("Real AppID:").size(12.0).color(c(TEXT_DIM))));
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.patch_real_appid).text_color(egui::Color32::WHITE).frame(false).desired_width(80.0));
                    });
                    ui.add_space(8.0);
                    ui.label(egui::RichText::new("Fake AppID:").size(12.0).color(c(TEXT_DIM)));
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.patch_fake_appid).text_color(egui::Color32::WHITE).frame(false).desired_width(60.0));
                    });
                    ui.add_space(8.0);
                    if ui.add(small_btn("Search", BG_BTN)).clicked() {}
                    ui.add_space(4.0);
                    if ui.add(small_btn("Detect", BG_BTN)).clicked() {}
                });
                ui.add_space(4.0);

                // Game EXE + Arch
                ui.horizontal(|ui| {
                    ui.add_sized([90.0, 18.0], egui::Label::new(egui::RichText::new("Game EXE:").size(12.0).color(c(TEXT_DIM))));
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.patch_game_exe).text_color(egui::Color32::WHITE).frame(false).desired_width(field_w - 260.0));
                    });
                    ui.add_space(8.0);
                    ui.label(egui::RichText::new("Arch:").size(12.0).color(c(TEXT_DIM)));
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.patch_arch).text_color(egui::Color32::WHITE).frame(false).desired_width(40.0));
                    });
                    ui.add(egui::Button::new(egui::RichText::new("▼").size(10.0).color(c(TEXT_DIM))).fill(c(BG_INPUT)).corner_radius(4).min_size(egui::vec2(20.0, 20.0)));
                });
            });
            ui.add_space(10.0);

            // --- Proxy Settings section ---
            section_frame().show(ui, |ui| {
                ui.label(egui::RichText::new("Proxy Settings").size(14.0).strong().color(egui::Color32::WHITE));
                ui.add_space(8.0);

                ui.horizontal(|ui| {
                    ui.checkbox(&mut self.patch_unlock_dlc, egui::RichText::new("Unlock All DLC").size(13.0).color(c(TEXT_LIGHT)));
                    ui.add_space(16.0);
                    ui.checkbox(&mut self.patch_achievements, egui::RichText::new("Achievement Popups").size(13.0).color(c(TEXT_LIGHT)));
                    ui.add_space(16.0);
                    ui.checkbox(&mut self.patch_auth_ticket, egui::RichText::new("Emulate Auth Ticket").size(13.0).color(c(TEXT_LIGHT)));
                });
                ui.add_space(4.0);
                ui.checkbox(&mut self.patch_workshop, egui::RichText::new("Enable Workshop (adds to Steam Library)").size(13.0).color(c(TEXT_LIGHT)));
                ui.add_space(8.0);

                ui.horizontal(|ui| {
                    ui.label(egui::RichText::new("Language:").size(12.0).color(c(TEXT_DIM)));
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.patch_language).text_color(egui::Color32::WHITE).frame(false).desired_width(100.0));
                    });
                    ui.add_space(16.0);
                    ui.label(egui::RichText::new("Extra DLLs:").size(12.0).color(c(TEXT_DIM)));
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.patch_extra_dlls).text_color(egui::Color32::WHITE).frame(false).desired_width(ui.available_width() - 20.0));
                    });
                });
            });
            ui.add_space(12.0);

            // Workshop manifest ZIP (shown when workshop enabled)
            if self.patch_workshop {
                section_frame().show(ui, |ui| {
                    ui.label(egui::RichText::new("Workshop Manifest").size(14.0).strong().color(egui::Color32::WHITE));
                    ui.add_space(6.0);
                    ui.horizontal(|ui| {
                        input_frame().show(ui, |ui| {
                            ui.add(egui::TextEdit::singleline(&mut self.patch_manifest_zip)
                                .hint_text("Select manifest ZIP for Steam license...").text_color(egui::Color32::WHITE).frame(false).desired_width(ui.available_width() - 80.0));
                        });
                        if ui.add(egui::Button::new(egui::RichText::new("Browse...").size(12.0).color(egui::Color32::WHITE)).fill(c(BG_BTN)).corner_radius(6)).clicked() {
                            if let Some(p) = rfd::FileDialog::new().add_filter("ZIP", &["zip"]).set_title("Select Manifest ZIP").pick_file() {
                                self.patch_manifest_zip = p.to_string_lossy().to_string();
                            }
                        }
                    });
                });
                ui.add_space(12.0);
            }

            // Action buttons row
            ui.horizontal(|ui| {
                if ui.add(styled_btn("  Auto Patch  ", GREEN)).clicked() { self.log("Auto patching...", LogLevel::Info); }
                ui.add_space(4.0);
                if ui.add(styled_btn("  Deploy  ", BLUE)).clicked() { self.log("Deploying...", LogLevel::Info); }
                ui.add_space(4.0);
                if ui.add(styled_btn("  Restore  ", RED)).clicked() { self.log("Restoring backup...", LogLevel::Info); }
                ui.add_space(4.0);
                if ui.add(styled_btn("  Launch  ", ORANGE)).clicked() {
                    if !self.patch_game_exe.is_empty() && !self.patch_game_dir.is_empty() {
                        let dir = PathBuf::from(&self.patch_game_dir);
                        let _ = std::process::Command::new(dir.join(&self.patch_game_exe)).current_dir(&dir).spawn();
                    }
                }
            });
            ui.add_space(12.0);

            // Build Log
            section_frame().show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(egui::RichText::new("Build Log").size(14.0).strong().color(egui::Color32::WHITE));
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.label(egui::RichText::new("Ready").size(11.0).color(c(GREEN)));
                    });
                });
                ui.add_space(6.0);
                let log_frame = egui::Frame::NONE.fill(c(BG_INPUT)).corner_radius(6).inner_margin(egui::Margin::same(10)).stroke(egui::Stroke::new(1.0, c(BORDER_COLOR)));
                log_frame.show(ui, |ui| {
                    egui::ScrollArea::vertical().max_height(200.0).show(ui, |ui| {
                        ui.set_width(ui.available_width());
                        if self.log_messages.is_empty() {
                            ui.label(egui::RichText::new("Waiting for commands...").size(12.0).color(c(TEXT_DIM)).family(egui::FontFamily::Monospace));
                        }
                        for (msg, level) in &self.log_messages {
                            let clr = match level {
                                LogLevel::Info => c(TEXT_LIGHT), LogLevel::Ok => c(GREEN),
                                LogLevel::Warn => c(ORANGE), LogLevel::Error => c(RED),
                            };
                            ui.label(egui::RichText::new(msg).size(11.0).color(clr).family(egui::FontFamily::Monospace));
                        }
                    });
                });
            });
        });
    }

    fn draw_workshop_page(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical().show(ui, |ui| {
            ui.label(egui::RichText::new("Workshop").size(24.0).color(egui::Color32::WHITE).strong());
            ui.label(egui::RichText::new("Download and manage Steam Workshop mods via SteamCMD").size(12.0).color(c(TEXT_DIM)));
            ui.add_space(12.0);

            // --- Download Mods section ---
            section_frame().show(ui, |ui| {
                ui.label(egui::RichText::new("Download Mods").size(14.0).strong().color(egui::Color32::WHITE));
                ui.add_space(8.0);

                ui.horizontal(|ui| {
                    ui.label(egui::RichText::new("AppID:").size(12.0).color(c(TEXT_DIM)));
                    ui.add_space(4.0);
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.ws_appid).text_color(egui::Color32::WHITE).frame(false).desired_width(90.0));
                    });
                    ui.add_space(16.0);
                    ui.label(egui::RichText::new("Workshop ID(s):").size(12.0).color(c(TEXT_DIM)));
                    ui.add_space(4.0);
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.ws_item_ids).text_color(egui::Color32::WHITE).frame(false).desired_width(ui.available_width()));
                    });
                });
                ui.add_space(6.0);

                ui.horizontal(|ui| {
                    ui.checkbox(&mut self.ws_anonymous, "Anonymous (no login needed for most mods)");
                    ui.add_space(16.0);
                    ui.label(egui::RichText::new("Steam User:").size(12.0).color(c(TEXT_DIM)));
                    ui.add_space(4.0);
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.ws_username).text_color(egui::Color32::WHITE).frame(false).desired_width(120.0));
                    });
                });
                ui.add_space(10.0);

                ui.horizontal(|ui| {
                    if ui.add(styled_btn("  Download Mods  ", BLUE)).clicked() {
                        self.ws_status = "Downloading...".to_string();
                    }
                    ui.add_space(6.0);
                    if ui.add(egui::Button::new(egui::RichText::new("Paste URL").size(12.0).color(egui::Color32::WHITE)).fill(c(BG_BTN)).corner_radius(6).min_size(egui::vec2(90.0, 36.0))).clicked() {}
                    ui.add_space(6.0);
                    if ui.add(egui::Button::new(egui::RichText::new("Browse Workshop").size(12.0).color(egui::Color32::WHITE)).fill(c(BG_BTN)).corner_radius(6).min_size(egui::vec2(130.0, 36.0))).clicked() {}
                    if !self.ws_status.is_empty() {
                        ui.add_space(12.0);
                        ui.label(egui::RichText::new(&self.ws_status).size(11.0).color(c(TEXT_DIM)));
                    }
                });
            });
            ui.add_space(10.0);

            // --- Installed Mods section ---
            section_frame().show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(egui::RichText::new("Installed Mods").size(14.0).strong().color(egui::Color32::WHITE));
                    ui.add_space(8.0);
                    if ui.add(egui::Button::new(egui::RichText::new("Refresh").size(11.0).color(egui::Color32::WHITE)).fill(c(BG_BTN)).corner_radius(6).min_size(egui::vec2(70.0, 28.0))).clicked() {}
                    ui.add_space(4.0);
                    if ui.add(egui::Button::new(egui::RichText::new("Open Folder").size(11.0).color(egui::Color32::WHITE)).fill(c(BG_BTN)).corner_radius(6).min_size(egui::vec2(90.0, 28.0))).clicked() {}
                });
                ui.add_space(8.0);

                let log_frame = egui::Frame::NONE.fill(egui::Color32::from_rgb(14, 16, 26)).corner_radius(6).inner_margin(egui::Margin::same(8));
                log_frame.show(ui, |ui| {
                    egui::ScrollArea::vertical().max_height(200.0).show(ui, |ui| {
                        ui.set_width(ui.available_width());
                        if self.ws_mods_list.is_empty() {
                            ui.label(egui::RichText::new("No mods installed yet").size(11.0).color(egui::Color32::from_rgb(60, 68, 85)).family(egui::FontFamily::Monospace));
                        } else {
                            ui.label(egui::RichText::new(&self.ws_mods_list).size(11.0).color(c(TEXT_LIGHT)).family(egui::FontFamily::Monospace));
                        }
                    });
                });
            });
        });
    }

    fn draw_settings_page(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical().show(ui, |ui| {
            ui.label(egui::RichText::new("Settings").size(24.0).color(egui::Color32::WHITE).strong());
            ui.add_space(12.0);

            // --- Relay Server ---
            section_frame().show(ui, |ui| {
                ui.label(egui::RichText::new("Relay Server").size(14.0).strong().color(egui::Color32::WHITE));
                ui.add_space(8.0);
                ui.horizontal(|ui| {
                    ui.label(egui::RichText::new("Server:").size(12.0).color(c(TEXT_DIM)));
                    ui.add_space(4.0);
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.relay_server).text_color(egui::Color32::WHITE).frame(false).desired_width(140.0));
                    });
                    ui.add_space(16.0);
                    ui.label(egui::RichText::new("Port:").size(12.0).color(c(TEXT_DIM)));
                    ui.add_space(4.0);
                    input_frame().show(ui, |ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.relay_port).text_color(egui::Color32::WHITE).frame(false).desired_width(50.0));
                    });
                    ui.add_space(16.0);
                    ui.checkbox(&mut self.relay_enabled, egui::RichText::new("Enabled").size(13.0).color(c(TEXT_LIGHT)));
                });
                ui.add_space(8.0);
                ui.horizontal(|ui| {
                    if ui.add(styled_btn("Start Server", BLUE)).clicked() && !self.relay_running {
                        self.relay_running = true;
                        self.log("Relay server started", LogLevel::Ok);
                    }
                    ui.add_space(6.0);
                    if ui.add(styled_btn("Stop Server", RED)).clicked() && self.relay_running {
                        self.relay_running = false;
                        if let Some(mut proc) = self.relay_process.take() { let _ = proc.kill(); }
                        self.log("Relay server stopped", LogLevel::Warn);
                    }
                    ui.add_space(12.0);
                    let (status_text, status_color) = if self.relay_running { ("Running", c(GREEN)) } else { ("Stopped", c(RED)) };
                    ui.label(egui::RichText::new(status_text).size(12.0).strong().color(status_color));
                });
            });
            ui.add_space(10.0);

            // --- Game Folders ---
            section_frame().show(ui, |ui| {
                ui.label(egui::RichText::new("Game Folders").size(14.0).strong().color(egui::Color32::WHITE));
                ui.add_space(8.0);
                let mut to_remove = None;
                for (i, folder) in self.game_folders.iter().enumerate() {
                    let ff = egui::Frame::NONE.fill(c(BG_INPUT)).corner_radius(6).inner_margin(egui::Margin::symmetric(12, 8)).stroke(egui::Stroke::new(1.0, c(BORDER_COLOR)));
                    ff.show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(egui::RichText::new("📁").size(14.0));
                            ui.add_space(4.0);
                            ui.label(egui::RichText::new(folder.to_string_lossy().to_string()).size(12.0).color(egui::Color32::WHITE));
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                if ui.add(egui::Button::new(egui::RichText::new("✕").size(14.0).color(c(RED))).fill(egui::Color32::TRANSPARENT).min_size(egui::vec2(24.0, 24.0))).clicked() {
                                    to_remove = Some(i);
                                }
                            });
                        });
                    });
                    ui.add_space(4.0);
                }
                if let Some(i) = to_remove { self.game_folders.remove(i); }
                ui.add_space(4.0);
                if ui.add(egui::Button::new(egui::RichText::new("+ Add Folder").color(c(ACCENT_BLUE)).size(12.0)).fill(c(BG_INPUT)).corner_radius(6).stroke(egui::Stroke::new(1.0, c(BORDER_COLOR))).min_size(egui::vec2(120.0, 32.0))).clicked() {
                    if let Some(f) = rfd::FileDialog::new().pick_folder() { self.game_folders.push(f); }
                }
            });
            ui.add_space(10.0);

            // --- Configuration | Steam Info | About — same row ---
            ui.columns(3, |cols| {
                // Configuration
                section_frame().show(&mut cols[0], |ui| {
                    ui.label(egui::RichText::new("Configuration").size(14.0).strong().color(egui::Color32::WHITE));
                    ui.add_space(8.0);
                    ui.horizontal(|ui| {
                        if ui.add(small_btn("Save Config", BG_BTN)).clicked() {}
                        ui.add_space(4.0);
                        if ui.add(small_btn("Load Config", BG_BTN)).clicked() {}
                    });
                    ui.add_space(4.0);
                    ui.horizontal(|ui| {
                        if ui.add(small_btn("Edit Game INI", BG_BTN)).clicked() {}
                    });
                    ui.add_space(6.0);
                    ui.horizontal(|ui| {
                        if ui.add(small_btn("Export All", GREEN)).clicked() {}
                        ui.add_space(4.0);
                        if ui.add(small_btn("Import", BLUE)).clicked() {}
                    });
                });

                // Steam Info
                section_frame().show(&mut cols[1], |ui| {
                    ui.label(egui::RichText::new("Steam Info").size(14.0).strong().color(egui::Color32::WHITE));
                    ui.add_space(6.0);
                    let steam_path = steam::get_steam_path();
                    if let Some(ref sp) = steam_path {
                        let info_row = |ui: &mut egui::Ui, label: &str, value: &str| {
                            ui.horizontal(|ui| {
                                ui.label(egui::RichText::new(format!("{label}:")).size(11.0).color(c(TEXT_DIM)));
                                ui.label(egui::RichText::new(value).size(11.0).color(c(TEXT_LIGHT)));
                            });
                        };
                        info_row(ui, "Path", &sp.display().to_string());
                        let sdk32 = sp.join("steamclient.dll").exists();
                        let sdk64 = sp.join("steamclient64.dll").exists();
                        let sdk_str = match (sdk32, sdk64) { (true, true) => "x86 + x64", (true, false) => "x86", (false, true) => "x64", _ => "—" };
                        info_row(ui, "SDK", sdk_str);
                        let game_count = self.games.lock().unwrap().len();
                        info_row(ui, "Games", &format!("{game_count} detected"));
                    } else {
                        ui.label(egui::RichText::new("Steam not found").size(12.0).color(c(RED)));
                    }
                });

                // About
                section_frame().show(&mut cols[2], |ui| {
                    ui.label(egui::RichText::new("About").size(14.0).strong().color(egui::Color32::WHITE));
                    ui.add_space(6.0);
                    ui.label(egui::RichText::new(format!("OpenOnlineFix {VERSION}")).size(12.0).color(c(TEXT_LIGHT)));
                    ui.add_space(2.0);
                    ui.label(egui::RichText::new(format!("github.com/{GITHUB_REPO}")).size(11.0).color(c(ACCENT_BLUE)));
                    ui.add_space(2.0);
                    ui.label(egui::RichText::new("Built with Rust + egui").size(11.0).color(c(TEXT_DIM)));
                    ui.label(egui::RichText::new("Fast, small, single .exe").size(11.0).color(c(TEXT_DIM)));
                });
            });
        });
    }
}

fn dark_visuals() -> egui::Visuals {
    let mut v = egui::Visuals::dark();
    v.panel_fill = c(BG_MAIN);
    v.window_fill = c(BG_CARD);
    v.widgets.noninteractive.bg_fill = c(BG_CARD);
    v.widgets.noninteractive.fg_stroke = egui::Stroke::new(1.0, c(TEXT_LIGHT));
    v.widgets.inactive.bg_fill = c(BG_INPUT);
    v.widgets.inactive.bg_stroke = egui::Stroke::new(1.0, c(BORDER_COLOR));
    v.widgets.inactive.fg_stroke = egui::Stroke::new(1.0, c(TEXT_LIGHT));
    v.widgets.hovered.bg_fill = c(BG_CARD_HOVER);
    v.widgets.hovered.bg_stroke = egui::Stroke::new(1.0, c(BLUE));
    v.widgets.hovered.fg_stroke = egui::Stroke::new(1.0, egui::Color32::WHITE);
    v.widgets.active.bg_fill = c(BLUE);
    v.widgets.active.fg_stroke = egui::Stroke::new(1.0, egui::Color32::WHITE);
    v.selection.bg_fill = c(BLUE);
    v.selection.stroke = egui::Stroke::new(1.0, egui::Color32::WHITE);
    v.window_corner_radius = egui::CornerRadius::same(10);
    v.window_shadow = egui::epaint::Shadow { offset: [0, 4], blur: 16, spread: 0, color: egui::Color32::from_black_alpha(80) };
    v
}
