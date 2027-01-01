use std::path::{Path, PathBuf};
use regex::Regex;

pub struct LuaInfo {
    pub app_id: Option<String>,
    pub game_name: Option<String>,
    pub depots: Vec<DepotInfo>,
    pub manifests: Vec<ManifestInfo>,
}

pub struct DepotInfo {
    pub depot_id: String,
    pub key: Option<String>,
}

pub struct ManifestInfo {
    pub depot_id: String,
    pub gid: String,
    pub size: u64,
}

pub fn parse_lua(content: &str) -> LuaInfo {
    let mut info = LuaInfo {
        app_id: None,
        game_name: None,
        depots: Vec::new(),
        manifests: Vec::new(),
    };

    let re_addappid_key = Regex::new(r#"addappid\((\d+),\s*1,\s*"([^"]+)"\)"#).unwrap();
    let re_addappid = Regex::new(r"addappid\((\d+)\)$").unwrap();
    let re_manifest = Regex::new(r#"setManifestid\((\d+),\s*"(\d+)",\s*(\d+)\)"#).unwrap();

    for line in content.lines() {
        let line = line.trim();

        if line.starts_with("-- ") && info.game_name.is_none() {
            let candidate = &line[3..].trim();
            let skip = ["created", "website", "build", "total", "lua", "main", "dlc", "shared", "empty", "depot"];
            if !skip.iter().any(|s| candidate.to_lowercase().contains(s)) {
                if !candidate.chars().next().map(|c| c.is_ascii_digit()).unwrap_or(true) {
                    info.game_name = Some(candidate.to_string());
                }
            }
        }

        if let Some(caps) = re_addappid_key.captures(line) {
            let depot_id = caps[1].to_string();
            let key = caps[2].to_string();
            if info.app_id.is_none() {
                info.app_id = Some(depot_id.clone());
            }
            info.depots.push(DepotInfo { depot_id, key: Some(key) });
        } else if let Some(caps) = re_addappid.captures(line) {
            let depot_id = caps[1].to_string();
            info.depots.push(DepotInfo { depot_id, key: None });
        }

        if let Some(caps) = re_manifest.captures(line) {
            info.manifests.push(ManifestInfo {
                depot_id: caps[1].to_string(),
                gid: caps[2].to_string(),
                size: caps[3].parse().unwrap_or(0),
            });
        }
    }

    info
}

pub fn install_zip(zip_path: &Path, steam_path: &Path) -> bool {
    let stplugin_dir = steam_path.join("config").join("stplug-in");
    let depotcache_dir = steam_path.join("depotcache");

    std::fs::create_dir_all(&stplugin_dir).ok();
    std::fs::create_dir_all(&depotcache_dir).ok();

    let file = match std::fs::File::open(zip_path) {
        Ok(f) => f,
        Err(_) => return false,
    };
    let mut archive = match zip::ZipArchive::new(file) {
        Ok(a) => a,
        Err(_) => return false,
    };

    let mut lua_content = String::new();
    let mut app_id = String::new();

    // Find and extract .lua file
    for i in 0..archive.len() {
        if let Ok(mut entry) = archive.by_index(i) {
            let name = entry.name().to_string();
            if name.ends_with(".lua") {
                use std::io::Read;
                lua_content.clear();
                entry.read_to_string(&mut lua_content).ok();
                let info = parse_lua(&lua_content);
                app_id = info.app_id.unwrap_or_default();
                break;
            }
        }
    }

    if app_id.is_empty() || lua_content.is_empty() {
        return false;
    }

    // Write .lua file
    let lua_dest = stplugin_dir.join(format!("{app_id}.lua"));
    std::fs::write(&lua_dest, &lua_content).ok();

    // Re-open archive for manifest files
    let file2 = match std::fs::File::open(zip_path) {
        Ok(f) => f,
        Err(_) => return false,
    };
    let mut archive2 = match zip::ZipArchive::new(file2) {
        Ok(a) => a,
        Err(_) => return false,
    };

    for i in 0..archive2.len() {
        if let Ok(mut entry) = archive2.by_index(i) {
            let name = entry.name().to_string();
            if name.ends_with(".manifest") {
                let basename = Path::new(&name)
                    .file_name()
                    .unwrap_or_default()
                    .to_string_lossy()
                    .to_string();
                let dest = depotcache_dir.join(&basename);
                let mut buf = Vec::new();
                use std::io::Read;
                entry.read_to_end(&mut buf).ok();
                std::fs::write(&dest, &buf).ok();
            }
        }
    }

    true
}

pub fn uninstall_app(app_id: &str, steam_path: &Path) {
    let stplugin_dir = steam_path.join("config").join("stplug-in");
    let depotcache_dir = steam_path.join("depotcache");
    let lua_path = stplugin_dir.join(format!("{app_id}.lua"));

    if lua_path.is_file() {
        if let Ok(content) = std::fs::read_to_string(&lua_path) {
            let info = parse_lua(&content);
            for mf in &info.manifests {
                let pattern = format!("{}_{}.manifest", mf.depot_id, mf.gid);
                let mf_path = depotcache_dir.join(&pattern);
                std::fs::remove_file(&mf_path).ok();
            }
        }
        std::fs::remove_file(&lua_path).ok();
    }
}

pub fn link_game(app_id: &str, game_name: &str, game_dir: &Path, steam_path: &Path) -> bool {
    let steamapps = steam_path.join("steamapps");
    let common = steamapps.join("common");
    std::fs::create_dir_all(&common).ok();

    let folder_name = game_dir.file_name().unwrap_or_default().to_string_lossy().to_string();
    let link_path = common.join(&folder_name);

    let common_norm = common.to_string_lossy().to_lowercase();
    let game_norm = game_dir.to_string_lossy().to_lowercase();

    // Only create junction if game is outside Steam's folder
    if !game_norm.starts_with(&common_norm) {
        if link_path.exists() {
            // Check if it's a junction
            let output = std::process::Command::new("fsutil")
                .args(["reparsepoint", "query", &link_path.to_string_lossy()])
                .output();
            if let Ok(out) = output {
                let stdout = String::from_utf8_lossy(&out.stdout);
                if stdout.contains("Junction") || stdout.contains("Mount Point") {
                    std::process::Command::new("cmd")
                        .args(["/c", "rmdir", &link_path.to_string_lossy()])
                        .output()
                        .ok();
                }
            }
        }

        if !link_path.exists() {
            std::process::Command::new("cmd")
                .args(["/c", "mklink", "/J", &link_path.to_string_lossy(), &game_dir.to_string_lossy()])
                .output()
                .ok();
        }
    }

    // Calculate total size
    let mut total_size: u64 = 0;
    for entry in walkdir::WalkDir::new(game_dir).into_iter().flatten() {
        if entry.path().is_file() {
            total_size += entry.metadata().map(|m| m.len()).unwrap_or(0);
        }
    }

    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);

    let manifest = format!(
        r#""AppState"
{{
	"appid"		"{app_id}"
	"Universe"		"1"
	"name"		"{game_name}"
	"StateFlags"		"4"
	"installdir"		"{folder_name}"
	"LastUpdated"		"{now}"
	"SizeOnDisk"		"{total_size}"
	"buildid"		"0"
	"LastOwner"		"0"
	"BytesToDownload"		"0"
	"BytesDownloaded"		"0"
	"BytesToStage"		"0"
	"BytesStaged"		"0"
	"AutoUpdateBehavior"		"1"
	"AllowOtherDownloadsWhileRunning"		"0"
	"UserConfig"
	{{
	}}
	"MountedConfig"
	{{
	}}
}}
"#
    );

    let manifest_path = steamapps.join(format!("appmanifest_{app_id}.acf"));
    std::fs::write(&manifest_path, &manifest).is_ok()
}

pub fn unlink_game(app_id: &str, steam_path: &Path) {
    let steamapps = steam_path.join("steamapps");
    let manifest_path = steamapps.join(format!("appmanifest_{app_id}.acf"));

    let mut install_dir = None;
    if manifest_path.is_file() {
        if let Ok(content) = std::fs::read_to_string(&manifest_path) {
            let re = Regex::new(r#""installdir"\s+"(.+?)""#).unwrap();
            if let Some(caps) = re.captures(&content) {
                install_dir = Some(caps[1].to_string());
            }
        }
        std::fs::remove_file(&manifest_path).ok();
    }

    if let Some(dir) = install_dir {
        let link_path = steamapps.join("common").join(&dir);
        if link_path.is_dir() {
            let output = std::process::Command::new("fsutil")
                .args(["reparsepoint", "query", &link_path.to_string_lossy()])
                .output();
            if let Ok(out) = output {
                let stdout = String::from_utf8_lossy(&out.stdout);
                if stdout.contains("Junction") || stdout.contains("Mount Point") {
                    std::process::Command::new("cmd")
                        .args(["/c", "rmdir", &link_path.to_string_lossy()])
                        .output()
                        .ok();
                }
            }
        }
    }
}
