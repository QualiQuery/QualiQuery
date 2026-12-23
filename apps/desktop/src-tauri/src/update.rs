//! 桌面端自动更新：检查、下载、安装与镜像探测。
//!
//! 所有更新包都交给 `tauri-plugin-updater` 验签（minisign 公钥内嵌在
//! `tauri.conf.json`）；这里只负责按配置生成候选清单、逐个源回退，
//! 并把下载好的字节留在进程内等待用户确认重启安装。

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager};
use tauri_plugin_updater::{Update, UpdaterExt};
use url::Url;

/// 稳定版清单与安装包的 GitHub Release 根路径。
const RELEASE_BASE: &str = "https://github.com/QualiQuery/QualiQuery/releases/latest/download";
const DIRECT_MANIFEST: &str = "latest.json";

/// 已实测可用的 GitHub 加速镜像。2026-12-23 探针实测：
/// ghproxy.net、gh-proxy.com 返回的 SHA256SUMS.txt 与发布包一致。
const MIRRORS: &[(&str, &str, &str)] = &[
    ("ghproxy.net", "ghproxy.net", "https://ghproxy.net/"),
    ("gh-proxy.com", "gh-proxy.com", "https://gh-proxy.com/"),
];

const PROGRESS_EVENT: &str = "desktop-update-progress";
/// 下载完整安装包（二十多 MB）可能需要几分钟；15 秒只用于探测/拉清单。
const DOWNLOAD_TIMEOUT: Duration = Duration::from_secs(600);

#[derive(Default)]
pub struct UpdateState {
    pending: Mutex<Option<Update>>,
    downloaded: Mutex<Option<DownloadedUpdate>>,
    busy: AtomicBool,
}

struct DownloadedUpdate {
    update: Update,
    bytes: Vec<u8>,
}

struct BusyGuard<'a>(&'a AtomicBool);

impl<'a> BusyGuard<'a> {
    fn acquire(busy: &'a AtomicBool) -> Result<Self, String> {
        busy.compare_exchange(false, true, Ordering::SeqCst, Ordering::SeqCst)
            .map(|_| Self(busy))
            .map_err(|_| "已有一个更新操作正在进行，请稍候".to_string())
    }
}

impl Drop for BusyGuard<'_> {
    fn drop(&mut self) {
        self.0.store(false, Ordering::SeqCst);
    }
}

#[derive(Clone, Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct Candidate {
    id: String,
    label: String,
    manifest_url: String,
}

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
struct Attempt {
    id: String,
    ok: bool,
    error: Option<String>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct UpdateInfo {
    current_version: String,
    platform: String,
    supported: bool,
    mirrors: Vec<String>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct UpdateCheckResult {
    available: bool,
    current_version: String,
    version: Option<String>,
    notes: Option<String>,
    date: Option<String>,
    source: Option<String>,
    download_host: Option<String>,
    attempts: Vec<Attempt>,
}

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct UpdateProgress {
    phase: String,
    source: String,
    version: String,
    downloaded: u64,
    total: Option<u64>,
    percent: Option<f64>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct UpdateDownloadResult {
    version: String,
    source: String,
    size: u64,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct UpdateInstallResult {
    ok: bool,
    version: String,
    restarting: bool,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct MirrorProbe {
    id: String,
    label: String,
    url: String,
    ok: bool,
    latency_ms: u64,
    has_update: Option<bool>,
    version: Option<String>,
    error: Option<String>,
}

fn slug(id: &str) -> String {
    id.replace('.', "-")
}

fn direct_candidate() -> Candidate {
    Candidate {
        id: "direct".into(),
        label: "GitHub 直连".into(),
        manifest_url: format!("{RELEASE_BASE}/{DIRECT_MANIFEST}"),
    }
}

fn mirror_candidate(id: &str, label: &str, prefix: &str) -> Candidate {
    // 每个镜像有一份专属清单，清单里的安装包 URL 也指向同一个镜像，
    // 这样「检查」和「下载」走同一个前缀，避免清单可达但附件不可达。
    let manifest = format!("latest-{}.json", slug(id));
    Candidate {
        id: id.into(),
        label: label.into(),
        manifest_url: format!("{prefix}{RELEASE_BASE}/{manifest}"),
    }
}

fn build_candidates(
    channel: &str,
    mirror: &str,
    endpoint: &str,
) -> Result<Vec<Candidate>, String> {
    if channel != "stable" {
        return Err(format!("不支持的更新通道：{channel}（当前仅支持 stable）"));
    }
    let custom = endpoint.trim();
    if !custom.is_empty() {
        if custom.len() > 500 || !custom.to_ascii_lowercase().starts_with("https://") {
            return Err("自定义更新地址必须是以 https:// 开头的完整清单 URL".into());
        }
        return Ok(vec![Candidate {
            id: "custom".into(),
            label: "自定义更新源".into(),
            manifest_url: custom.to_string(),
        }]);
    }

    match mirror {
        "auto" => {
            let mut list = vec![direct_candidate()];
            for (id, label, prefix) in MIRRORS {
                list.push(mirror_candidate(id, label, prefix));
            }
            Ok(list)
        }
        "direct" => Ok(vec![direct_candidate()]),
        other => MIRRORS
            .iter()
            .find(|(id, _, _)| *id == other)
            .map(|(id, label, prefix)| vec![mirror_candidate(id, label, prefix)])
            .ok_or_else(|| format!("不支持的更新镜像：{other}")),
    }
}

async fn check_candidate(
    app: &AppHandle,
    candidate: &Candidate,
    timeout_secs: u64,
) -> Result<Option<Update>, String> {
    let url = Url::parse(&candidate.manifest_url).map_err(|e| format!("清单地址无效：{e}"))?;
    let exit_app = app.clone();
    let updater = app
        .updater_builder()
        .endpoints(vec![url])
        .map_err(|e| e.to_string())?
        .timeout(Duration::from_secs(timeout_secs))
        // Windows 上安装器会在本进程退出后才替换文件；先停掉 sidecar，
        // 否则正在运行的 qualiquery-server.exe 会被文件锁住，NSIS 升级无法覆盖它。
        .on_before_exit(move || crate::kill_sidecar(&exit_app))
        .build()
        .map_err(|e| e.to_string())?;
    updater.check().await.map_err(|e| e.to_string())
}

#[tauri::command]
pub fn desktop_update_info(app: AppHandle) -> UpdateInfo {
    let platform = std::env::consts::OS.to_string();
    UpdateInfo {
        current_version: app.package_info().version.to_string(),
        supported: platform == "windows",
        platform,
        mirrors: MIRRORS.iter().map(|(id, _, _)| (*id).to_string()).collect(),
    }
}

#[tauri::command]
pub async fn desktop_update_check(
    app: AppHandle,
    channel: Option<String>,
    mirror: Option<String>,
    endpoint: Option<String>,
) -> Result<UpdateCheckResult, String> {
    let state = app.state::<UpdateState>();
    let _busy = BusyGuard::acquire(&state.busy)?;
    let candidates = build_candidates(
        channel.as_deref().unwrap_or("stable"),
        mirror.as_deref().unwrap_or("auto"),
        endpoint.as_deref().unwrap_or(""),
    )?;
    let current_version = app.package_info().version.to_string();
    let mut attempts = Vec::new();
    let mut errors = Vec::new();

    for candidate in &candidates {
        match check_candidate(&app, candidate, 15).await {
            Ok(found) => {
                attempts.push(Attempt {
                    id: candidate.id.clone(),
                    ok: true,
                    error: None,
                });
                let mut pending = state.pending.lock().map_err(|_| "更新状态锁失败")?;
                let mut downloaded = state.downloaded.lock().map_err(|_| "更新状态锁失败")?;
                *pending = found.clone();
                *downloaded = None;
                return Ok(match found {
                    Some(update) => UpdateCheckResult {
                        available: true,
                        current_version,
                        version: Some(update.version.clone()),
                        notes: update.body.clone(),
                        date: update.date.map(|d| d.to_string()),
                        source: Some(candidate.id.clone()),
                        download_host: update.download_url.host_str().map(str::to_string),
                        attempts,
                    },
                    None => UpdateCheckResult {
                        available: false,
                        current_version,
                        version: None,
                        notes: None,
                        date: None,
                        source: Some(candidate.id.clone()),
                        download_host: None,
                        attempts,
                    },
                });
            }
            Err(error) => {
                let message = format!("{}: {}", candidate.label, error);
                attempts.push(Attempt {
                    id: candidate.id.clone(),
                    ok: false,
                    error: Some(error.clone()),
                });
                errors.push(message);
            }
        }
    }

    Err(format!(
        "所有更新源均不可用：{}。请检查网络，或在设置中切换更新源/填写自定义清单。",
        errors.join("；")
    ))
}

#[tauri::command]
pub async fn desktop_update_download(
    app: AppHandle,
    channel: Option<String>,
    mirror: Option<String>,
    endpoint: Option<String>,
) -> Result<UpdateDownloadResult, String> {
    let state = app.state::<UpdateState>();
    let _busy = BusyGuard::acquire(&state.busy)?;
    let candidates = build_candidates(
        channel.as_deref().unwrap_or("stable"),
        mirror.as_deref().unwrap_or("auto"),
        endpoint.as_deref().unwrap_or(""),
    )?;
    let mut errors = Vec::new();

    for candidate in &candidates {
        let mut update = match check_candidate(&app, candidate, 15).await {
            Ok(Some(update)) => update,
            Ok(None) => return Err("当前没有可用更新，请重新检查".into()),
            Err(error) => {
                errors.push(format!("{}: {error}", candidate.label));
                continue;
            }
        };
        // check 时给的是清单请求的 15 秒超时；Update::download 会沿用该值，
        // 对二三十 MB 的安装包太紧，下载阶段单独放宽到 10 分钟。
        update.timeout = Some(DOWNLOAD_TIMEOUT);
        let version = update.version.clone();
        let source = candidate.id.clone();
        let counter = Arc::new(AtomicU64::new(0));
        let progress_app = app.clone();
        let progress_source = source.clone();
        let progress_version = version.clone();
        let progress_counter = Arc::clone(&counter);
        let finish_app = app.clone();
        let finish_source = source.clone();
        let finish_version = version.clone();
        let finish_counter = Arc::clone(&counter);

        let result = update
            .download(
                move |chunk_len, total| {
                    let downloaded = progress_counter.fetch_add(chunk_len as u64, Ordering::Relaxed)
                        + chunk_len as u64;
                    let percent = total
                        .filter(|total| *total > 0)
                        .map(|total| (downloaded as f64 / total as f64 * 100.0).min(100.0));
                    let _ = progress_app.emit(
                        PROGRESS_EVENT,
                        UpdateProgress {
                            phase: "downloading".into(),
                            source: progress_source.clone(),
                            version: progress_version.clone(),
                            downloaded,
                            total,
                            percent,
                        },
                    );
                },
                move || {
                    let _ = finish_app.emit(
                        PROGRESS_EVENT,
                        UpdateProgress {
                            phase: "verifying".into(),
                            source: finish_source.clone(),
                            version: finish_version.clone(),
                            downloaded: finish_counter.load(Ordering::Relaxed),
                            total: None,
                            percent: Some(100.0),
                        },
                    );
                },
            )
            .await;

        match result {
            Ok(bytes) => {
                let size = bytes.len() as u64;
                let downloaded = UpdateProgress {
                    phase: "downloaded".into(),
                    source: source.clone(),
                    version: version.clone(),
                    downloaded: size,
                    total: Some(size),
                    percent: Some(100.0),
                };
                {
                    let mut slot = state.downloaded.lock().map_err(|_| "更新状态锁失败")?;
                    *slot = Some(DownloadedUpdate {
                        update: update.clone(),
                        bytes,
                    });
                }
                {
                    let mut pending = state.pending.lock().map_err(|_| "更新状态锁失败")?;
                    *pending = Some(update);
                }
                let _ = app.emit(PROGRESS_EVENT, downloaded);
                return Ok(UpdateDownloadResult {
                    version,
                    source,
                    size,
                });
            }
            Err(error) => {
                errors.push(format!("{}: {error}", candidate.label));
            }
        }
    }

    Err(format!(
        "所有更新源均下载失败：{}。请切换更新源后重试。",
        errors.join("；")
    ))
}

#[tauri::command]
pub fn desktop_update_install(app: AppHandle) -> Result<UpdateInstallResult, String> {
    let state = app.state::<UpdateState>();
    let _busy = BusyGuard::acquire(&state.busy)?;
    let downloaded = state
        .downloaded
        .lock()
        .map_err(|_| "更新状态锁失败")?
        .take()
        .ok_or_else(|| "尚未下载更新包，请先下载".to_string())?;
    let DownloadedUpdate { update, bytes } = downloaded;
    let version = update.version.clone();
    let size = bytes.len() as u64;
    let _ = app.emit(
        PROGRESS_EVENT,
        UpdateProgress {
            phase: "installing".into(),
            source: "local".into(),
            version: version.clone(),
            downloaded: size,
            total: Some(size),
            percent: Some(100.0),
        },
    );
    // install() 会再次验签；Windows 上成功启动 NSIS 更新器后本进程会退出，
    // 安装器默认安装完成后自动拉起新版本。
    update.install(bytes.as_slice()).map_err(|e| e.to_string())?;
    Ok(UpdateInstallResult {
        ok: true,
        version,
        restarting: true,
    })
}

#[tauri::command]
pub async fn desktop_update_probe_mirrors(app: AppHandle) -> Result<Vec<MirrorProbe>, String> {
    let candidates = build_candidates("stable", "auto", "")?;
    let mut results = Vec::new();
    for candidate in &candidates {
        let started = Instant::now();
        let checked = check_candidate(&app, candidate, 12).await;
        let latency_ms = started.elapsed().as_millis().min(u64::MAX as u128) as u64;
        results.push(match checked {
            Ok(found) => MirrorProbe {
                id: candidate.id.clone(),
                label: candidate.label.clone(),
                url: candidate.manifest_url.clone(),
                ok: true,
                latency_ms,
                has_update: Some(found.is_some()),
                version: found.map(|update| update.version),
                error: None,
            },
            Err(error) => MirrorProbe {
                id: candidate.id.clone(),
                label: candidate.label.clone(),
                url: candidate.manifest_url.clone(),
                ok: false,
                latency_ms,
                has_update: None,
                version: None,
                error: Some(error),
            },
        });
    }
    Ok(results)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn auto_puts_direct_first_and_mirrors_after() {
        let list = build_candidates("stable", "auto", "").unwrap();
        let ids: Vec<&str> = list.iter().map(|item| item.id.as_str()).collect();
        assert_eq!(ids, vec!["direct", "ghproxy.net", "gh-proxy.com"]);
        assert!(list[0].manifest_url.ends_with("/latest.json"));
        assert!(list[1].manifest_url.starts_with("https://ghproxy.net/https://github.com/"));
        assert!(list[1].manifest_url.ends_with("/latest-ghproxy-net.json"));
    }

    #[test]
    fn explicit_mirror_only_uses_its_own_manifest() {
        let list = build_candidates("stable", "gh-proxy.com", "").unwrap();
        assert_eq!(list.len(), 1);
        assert_eq!(list[0].manifest_url, "https://gh-proxy.com/https://github.com/QualiQuery/QualiQuery/releases/latest/download/latest-gh-proxy-com.json");
    }

    #[test]
    fn custom_endpoint_replaces_builtin_sources() {
        let list = build_candidates("stable", "auto", "https://example.com/updates/latest.json").unwrap();
        assert_eq!(list.len(), 1);
        assert_eq!(list[0].id, "custom");
        assert_eq!(list[0].manifest_url, "https://example.com/updates/latest.json");
    }

    #[test]
    fn rejects_insecure_custom_endpoint_and_unknown_mirror() {
        assert!(build_candidates("stable", "auto", "http://example.com/latest.json").is_err());
        assert!(build_candidates("stable", "nope", "").is_err());
        assert!(build_candidates("beta", "auto", "").is_err());
    }
}
