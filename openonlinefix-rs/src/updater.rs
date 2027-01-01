use std::path::Path;

fn parse_version(v: &str) -> Vec<u32> {
    v.trim_start_matches('v')
        .split('.')
        .filter_map(|s| s.parse().ok())
        .collect()
}

pub fn check_latest_version(repo: &str, current: &str) -> Option<(String, String)> {
    let api_url = format!("https://api.github.com/repos/{repo}/releases/latest");
    let client = reqwest::blocking::Client::builder()
        .timeout(std::time::Duration::from_secs(10))
        .build()
        .ok()?;
    let resp = client
        .get(&api_url)
        .header("User-Agent", "OpenOnlineFix/1.0")
        .header("Accept", "application/vnd.github.v3+json")
        .send()
        .ok()?;
    if !resp.status().is_success() {
        return None;
    }
    let data: serde_json::Value = resp.json().ok()?;
    let tag = data.get("tag_name")?.as_str()?;
    let html_url = data
        .get("html_url")
        .and_then(|u| u.as_str())
        .unwrap_or("")
        .to_string();

    let latest = parse_version(tag);
    let cur = parse_version(current);
    if latest > cur {
        Some((tag.to_string(), html_url))
    } else {
        None
    }
}

pub fn download_and_replace(repo: &str, tag: &str) -> Result<(), String> {
    let current_exe =
        std::env::current_exe().map_err(|e| format!("Can't find current exe: {e}"))?;
    let tmp_dir = std::env::temp_dir();
    let tmp_exe = tmp_dir.join(format!("OpenOnlineFix_{tag}.exe"));
    let old_exe = current_exe.with_extension("old.exe");

    let url = format!(
        "https://github.com/{repo}/releases/download/{tag}/OpenOnlineFix.exe"
    );
    let client = reqwest::blocking::Client::builder()
        .timeout(std::time::Duration::from_secs(120))
        .build()
        .map_err(|e| format!("HTTP client error: {e}"))?;
    let resp = client
        .get(&url)
        .header("User-Agent", "OpenOnlineFix/1.0")
        .send()
        .map_err(|e| format!("Download failed: {e}"))?;

    if !resp.status().is_success() {
        return Err(format!("Download returned {}", resp.status()));
    }
    let bytes = resp.bytes().map_err(|e| format!("Read failed: {e}"))?;
    if bytes.len() < 500_000 {
        return Err("Downloaded file too small".to_string());
    }
    std::fs::write(&tmp_exe, &bytes).map_err(|e| format!("Write temp failed: {e}"))?;

    let _ = std::fs::remove_file(&old_exe);
    std::fs::rename(&current_exe, &old_exe)
        .map_err(|e| format!("Rename current exe failed: {e}"))?;

    if let Err(e) = std::fs::copy(&tmp_exe, &current_exe) {
        let _ = std::fs::rename(&old_exe, &current_exe);
        return Err(format!("Copy new exe failed: {e}"));
    }
    let _ = std::fs::remove_file(&tmp_exe);
    Ok(())
}
