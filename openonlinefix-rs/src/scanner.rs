use crate::GameInfo;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

pub fn scan_game_folders(folders: &[PathBuf], progress: &Mutex<String>) -> Vec<GameInfo> {
    let mut games = Vec::new();

    for folder in folders {
        if !folder.is_dir() {
            continue;
        }
        if let Ok(entries) = std::fs::read_dir(folder) {
            for entry in entries.flatten() {
                let path = entry.path();
                if !path.is_dir() {
                    continue;
                }
                let name = path.file_name().unwrap_or_default().to_string_lossy().to_string();
                *progress.lock().unwrap() = format!("Scanning: {name}");

                // Handle Accela-style structure: game_folder/steamapps/common/GameName/
                let actual_game_dir = find_actual_game_dir(&path);
                let display_name = if let Some(ref agd) = actual_game_dir {
                    agd.file_name().unwrap_or_default().to_string_lossy().to_string()
                } else {
                    name.clone()
                };
                let scan_dir = actual_game_dir.as_deref().unwrap_or(&path);

                if let Some(game) = scan_single_game(scan_dir, &display_name, &path) {
                    games.push(game);
                }
            }
        }
    }

    games.sort_by(|a, b| a.name.to_lowercase().cmp(&b.name.to_lowercase()));
    games
}

fn find_actual_game_dir(path: &Path) -> Option<PathBuf> {
    let common = path.join("steamapps").join("common");
    if common.is_dir() {
        if let Ok(entries) = std::fs::read_dir(&common) {
            for entry in entries.flatten() {
                let p = entry.path();
                if p.is_dir() {
                    return Some(p);
                }
            }
        }
    }
    None
}

fn scan_single_game(scan_dir: &Path, name: &str, top_dir: &Path) -> Option<GameInfo> {
    let steam_dlls = find_steam_dlls(scan_dir);
    let executables = find_executables(scan_dir);
    let appid = read_appid(scan_dir).or_else(|| read_appid(top_dir));
    let arch = detect_arch_from_dlls(&steam_dlls);
    let is_patched = check_patched(scan_dir) || check_patched(top_dir);
    let sdk_version = detect_sdk(&steam_dlls);

    let real_appid = read_ini_value(scan_dir, "RealAppId")
        .or_else(|| read_ini_value(top_dir, "RealAppId"))
        .unwrap_or_default();
    let fake_appid = read_ini_value(scan_dir, "FakeAppId")
        .or_else(|| read_ini_value(top_dir, "FakeAppId"))
        .unwrap_or_else(|| "480".to_string());
    let workshop = read_ini_value(scan_dir, "WorkshopSupport")
        .or_else(|| read_ini_value(top_dir, "WorkshopSupport"))
        .map(|v| v == "1")
        .unwrap_or(false);

    let final_appid = if !real_appid.is_empty() {
        real_appid.clone()
    } else {
        appid.clone().unwrap_or_default()
    };

    let header_url = if !final_appid.is_empty() {
        format!("https://cdn.cloudflare.steamstatic.com/steam/apps/{final_appid}/header.jpg")
    } else {
        String::new()
    };

    let engine = if scan_dir.join("UnityPlayer.dll").exists() || scan_dir.join("GameAssembly.dll").exists() {
        "Unity".to_string()
    } else if scan_dir.join("Engine").is_dir() {
        "Unreal Engine".to_string()
    } else {
        String::new()
    };

    Some(GameInfo {
        name: name.to_string(),
        path: scan_dir.to_path_buf(),
        appid: final_appid,
        status: if is_patched { "PATCHED".to_string() } else if steam_dlls.is_empty() { "NO STEAM API".to_string() } else { "UNPATCHED".to_string() },
        has_backup: scan_dir.join("steam_api64_o.dll").exists() || scan_dir.join("steam_api_o.dll").exists(),
        arch,
        engine,
        executables,
        steam_dlls,
        sdk_version: sdk_version.unwrap_or_else(|| "—".to_string()),
        workshop_enabled: workshop,
        real_appid: real_appid.clone(),
        fake_appid,
        header_url,
    })
}

fn find_steam_dlls(path: &Path) -> Vec<PathBuf> {
    let mut dlls = Vec::new();
    let targets = ["steam_api.dll", "steam_api64.dll"];
    for entry in walkdir::WalkDir::new(path).max_depth(3).into_iter().flatten() {
        let p = entry.path();
        if p.is_file() {
            if let Some(fname) = p.file_name() {
                let fname_lower = fname.to_string_lossy().to_lowercase();
                if targets.contains(&fname_lower.as_str()) {
                    dlls.push(p.to_path_buf());
                }
            }
        }
    }
    dlls
}

fn find_executables(path: &Path) -> Vec<String> {
    let mut exes = Vec::new();
    if let Ok(entries) = std::fs::read_dir(path) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_file() {
                if let Some(ext) = p.extension() {
                    if ext.to_string_lossy().to_lowercase() == "exe" {
                        if let Some(name) = p.file_name() {
                            let n = name.to_string_lossy().to_lowercase();
                            if !n.contains("unins") && !n.contains("crash") && !n.contains("ue4prereq")
                                && !n.contains("redist") && !n.contains("dxsetup") && !n.contains("vcredist")
                                && !n.contains("dotnet") && !n.contains("directx")
                            {
                                exes.push(name.to_string_lossy().to_string());
                            }
                        }
                    }
                }
            }
        }
    }
    exes
}

fn read_appid(path: &Path) -> Option<String> {
    if let Some(id) = appid_from_txt(path) {
        return Some(id);
    }
    read_ini_value(path, "RealAppId")
}

fn appid_from_txt(path: &Path) -> Option<String> {
    let txt = path.join("steam_appid.txt");
    if txt.is_file() {
        if let Ok(content) = std::fs::read_to_string(&txt) {
            let id = content.trim().to_string();
            if !id.is_empty() && id.chars().all(|c| c.is_ascii_digit()) && id != "0" && id != "480" {
                return Some(id);
            }
        }
    }
    None
}

fn read_ini_value(path: &Path, key: &str) -> Option<String> {
    let ini = path.join("OnlineFix.ini");
    if !ini.is_file() {
        return None;
    }
    if let Ok(content) = std::fs::read_to_string(&ini) {
        for line in content.lines() {
            let line = line.trim();
            if let Some((k, v)) = line.split_once('=') {
                if k.trim() == key {
                    let val = v.trim().to_string();
                    if !val.is_empty() && val != "0" {
                        return Some(val);
                    }
                }
            }
        }
    }
    None
}

fn check_patched(path: &Path) -> bool {
    path.join("OnlineFix.ini").exists()
        || path.join("OnlineFix64.dll").exists()
        || path.join("steam_api64_o.dll").exists()
        || path.join("steam_api_o.dll").exists()
}

fn detect_arch_from_dlls(dlls: &[PathBuf]) -> String {
    for dll in dlls {
        if let Some(name) = dll.file_name() {
            if name.to_string_lossy().contains("64") {
                return "x64".to_string();
            }
        }
    }
    if dlls.is_empty() { "—".to_string() } else { "x86".to_string() }
}

fn detect_sdk(dlls: &[PathBuf]) -> Option<String> {
    for dll in dlls {
        if let Ok(data) = std::fs::read(dll) {
            let text = String::from_utf8_lossy(&data);
            if text.contains("SteamNetworkingSockets") {
                return Some("v021+".to_string());
            }
            if text.contains("SteamNetworking") {
                return Some("v020".to_string());
            }
        }
    }
    None
}
