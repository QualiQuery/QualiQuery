#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
//! QualiQuery 桌面壳层。
//!
//! 三件事都围绕「这是一个客户端，不是一台服务器」：
//!
//! 1. **后端进程**：随壳层起、随壳层死。固定 `--host 127.0.0.1 --port 17823`，
//!    并用 `QUALIQUERY_PROFILE=desktop` 告诉后端「监听配置不归用户管」。
//! 2. **托盘**：关闭窗口只收进托盘（`behavior.close_to_tray`，默认开），
//!    托盘左键还原窗口、右键出菜单（打开主窗口 / 复制本地地址 / 查看日志 / 退出）。
//! 3. **开机自启**：注册表项由 `tauri-plugin-autostart` 维护，启动参数带 `--minimized`，
//!    自启时不弹窗、直接进托盘。
//!
//! `behavior` 两项目前存在后端的 `config.yml` 里（设置页「启动」tab 可改），
//! 所以壳层不自己另存一份：改完 1.5s 内这个进程会重新读文件并生效。

use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::Duration;

use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, WindowEvent};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};
use tauri_plugin_clipboard_manager::ClipboardExt;
use tauri_plugin_shell::{process::CommandChild, ShellExt};

mod update;

/// 壳层固定监听的端口：前端（含 CSP）、自启参数、托盘文案都指这一个地址。
const SIDECAR_PORT: u16 = 17823;
const LOCAL_URL: &str = "http://127.0.0.1:17823/";
const MAIN_WINDOW: &str = "main";

/// 自启时附加的参数：启动即进托盘，不弹窗。
const MINIMIZED_FLAG: &str = "--minimized";

/// 读 `config.yml` 里 `behavior` 段的轮询间隔。
const BEHAVIOR_POLL: Duration = Duration::from_millis(1500);

/// 后端进程句柄：退出 / 窗口销毁时都要把它杀掉，别留孤儿进程占着端口。
struct SidecarState(Mutex<Option<CommandChild>>);

/// 壳层行为开关（与后端 `behavior` 段同步）。
struct BehaviorState(Mutex<Behavior>);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Behavior {
    close_to_tray: bool,
    autostart: bool,
}

impl Default for Behavior {
    fn default() -> Self {
        Self {
            close_to_tray: true,
            autostart: false,
        }
    }
}

// 显式指定的目录与 CLI、浏览器模式一致。禁止相对路径随启动目录漂移。
fn desktop_home(value: Option<std::ffi::OsString>) -> std::io::Result<Option<PathBuf>> {
    let Some(raw) = value.filter(|v| !v.is_empty()) else {
        return Ok(None);
    };
    let path = PathBuf::from(raw);
    if !path.is_absolute() {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidInput,
            "QUALIQUERY_HOME must be an absolute path",
        ));
    }
    Ok(Some(path))
}

struct DesktopHome(PathBuf);

fn main() {
    let mut context = tauri::generate_context!();
    let custom_home = desktop_home(std::env::var_os("QUALIQUERY_HOME"))
        .expect("Invalid desktop data directory");
    if custom_home.is_some() {
        // WebView2 也要在可写目录初始化，早于后端启动。
        for window in &mut context.config_mut().app.windows {
            if window.label == MAIN_WINDOW {
                window.create = false;
            }
        }
    }
    tauri::Builder::default()
        // single-instance 必须第一个注册：它要在创建窗口 / 拉起后端之前就决定「我是老二，退出」。
        .plugin(tauri_plugin_single_instance::init(|app, _argv, _cwd| {
            // 二次双击安装包 / exe：把已有窗口拉回前台，不再起第二个后端。
            show_main(app);
        }))
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_autostart::init(
            MacosLauncher::LaunchAgent,
            Some(vec![MINIMIZED_FLAG]),
        ))
        .plugin(tauri_plugin_clipboard_manager::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .manage(update::UpdateState::default())
        .invoke_handler(tauri::generate_handler![
            update::desktop_update_info,
            update::desktop_update_check,
            update::desktop_update_download,
            update::desktop_update_install,
            update::desktop_update_probe_mirrors,
        ])
        .setup(move |app| {
            let data_dir = if let Some(home) = custom_home {
                let webview_dir = home.join("webview");
                std::fs::create_dir_all(&webview_dir).map_err(|e| {
                    format!("Create WebView directory {}: {e}", webview_dir.display())
                })?;
                let config = app
                    .config()
                    .app
                    .windows
                    .iter()
                    .find(|w| w.label == MAIN_WINDOW)
                    .ok_or("Missing main window configuration")?;
                tauri::WebviewWindowBuilder::from_config(app, config)?
                    .data_directory(webview_dir)
                    .build()?;
                // 共享 CLI 数据目录时仅通过子进程环境选择 desktop，不改写用户的 profile.yml。
                home
            } else {
                let home = app.path().app_data_dir()?;
                std::fs::create_dir_all(&home).map_err(|e| {
                    format!("Create desktop data directory {}: {e}", home.display())
                })?;
                write_profile_marker(&home)
                    .map_err(|e| format!("Write desktop profile {}: {e}", home.display()))?;
                home
            };
            app.manage(DesktopHome(data_dir.clone()));
            let web_dist = app.path().resource_dir()?.join("web-dist");

            let (mut events, child) = app
                .shell()
                .sidecar("qualiquery-server")?
                .args(["--host", "127.0.0.1", "--port", &SIDECAR_PORT.to_string()])
                .env("QUALIQUERY_HOME", data_dir.to_string_lossy().to_string())
                .env("QUALIQUERY_WEB_DIST", web_dist.to_string_lossy().to_string())
                // 关键：让后端知道自己是客户端里被托管的进程
                .env("QUALIQUERY_PROFILE", "desktop")
                .set_process_group(true)
                .kill_on_drop(true)
                .spawn()
                .map_err(|e| format!("Start QualiQuery server: {e}"))?;

            tauri::async_runtime::spawn(async move {
                while let Some(event) = events.recv().await {
                    println!("QualiQuery sidecar: {:?}", event);
                }
            });
            app.manage(SidecarState(Mutex::new(Some(child))));

            let behavior = read_behavior(&data_dir);
            eprintln!("QualiQuery behavior: {behavior:?} (from {})", data_dir.display());
            app.manage(BehaviorState(Mutex::new(behavior)));
            build_tray(app)?;
            sync_autostart(app.handle(), behavior.autostart);
            spawn_behavior_watcher(app.handle().clone(), data_dir);

            // 自启（--minimized）时不弹窗，直接进托盘；正常启动才亮出窗口。
            if start_minimized() {
                eprintln!("QualiQuery: 以 --minimized 启动，主窗口留在托盘（不显示）");
            } else {
                eprintln!("QualiQuery: 正常启动，显示主窗口");
                show_main(app.handle());
            }
            Ok(())
        })
        .on_window_event(|window, event| match event {
            WindowEvent::CloseRequested { api, .. } => {
                // 「关闭」= 收进托盘，不是退出；只有 behavior.close_to_tray 关掉才真的关。
                if close_to_tray(window.app_handle()) {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
            WindowEvent::Destroyed => {
                // 真的关掉了（close_to_tray=false 或走了退出流程）：顺手收掉后端。
                kill_sidecar(window.app_handle());
            }
            _ => {}
        })
        .run(context)
        .expect("error while running QualiQuery");
}

/* ------------------------------ 托盘 ------------------------------ */

fn build_tray(app: &tauri::App) -> tauri::Result<()> {
    let menu = Menu::with_items(
        app,
        &[
            &MenuItem::with_id(app, "show", "打开主窗口", true, None::<&str>)?,
            &MenuItem::with_id(app, "copy", "复制本地地址", true, None::<&str>)?,
            &MenuItem::with_id(app, "logs", "查看日志", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "quit", "退出", true, None::<&str>)?,
        ],
    )?;

    TrayIconBuilder::with_id("qualiquery-tray")
        .icon(tray_image(app))
        .tooltip(format!("QualiQuery · 127.0.0.1:{SIDECAR_PORT}"))
        .menu(&menu)
        // 左键留给「呼出窗口」，菜单走右键（Windows 习惯）
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "show" => show_main(app),
            "copy" => copy_local_url(app),
            "logs" => open_logs(app),
            "quit" => quit(app),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                show_main(tray.app_handle());
            }
        })
        .build(app)?;
    Ok(())
}

/// 托盘图标：优先用打包时嵌进资源的窗口图标，拿不到再退到随包 PNG。
fn tray_image<'a>(app: &'a tauri::App) -> tauri::image::Image<'a> {
    app.default_window_icon()
        .cloned()
        .or_else(|| {
            tauri::image::Image::from_bytes(include_bytes!("../icons/tray.png"))
                .ok()
        })
        .expect("托盘图标缺失：icons/tray.png 没打进包里")
}

fn show_main(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN_WINDOW) {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

fn copy_local_url(app: &AppHandle) {
    if let Err(error) = app.clipboard().write_text(LOCAL_URL) {
        eprintln!("QualiQuery clipboard: {error}");
    }
}

fn open_logs(app: &AppHandle) {
    let data_dir = app.state::<DesktopHome>().0.clone();
    // 后端的 log.dir 默认是相对 `QUALIQUERY_HOME` 的 `logs`
    let dir = data_dir.join("logs");
    if !dir.is_dir() {
        let _ = std::fs::create_dir_all(&dir);
    }
    let target = if dir.is_dir() { dir } else { data_dir };
    #[cfg(windows)]
    {
        let _ = std::process::Command::new("explorer.exe").arg(target).spawn();
    }
    #[cfg(not(windows))]
    {
        eprintln!("QualiQuery logs: {}", target.display());
    }
}

fn quit(app: &AppHandle) {
    kill_sidecar(app);
    app.exit(0);
}

/* --------------------------- 后端进程 --------------------------- */

fn kill_sidecar(app: &AppHandle) {
    if let Some(state) = app.try_state::<SidecarState>() {
        if let Ok(mut guard) = state.0.lock() {
            if let Some(child) = guard.take() {
                let _ = child.kill();
            }
        }
    }
}

/* ------------------------ 行为开关（托盘 / 自启） ------------------------ */

fn close_to_tray(app: &AppHandle) -> bool {
    app.try_state::<BehaviorState>()
        .and_then(|state| state.0.lock().ok().map(|guard| guard.close_to_tray))
        .unwrap_or(true)
}

fn spawn_behavior_watcher(app: AppHandle, data_dir: PathBuf) {
    std::thread::spawn(move || {
        let mut applied = read_behavior(&data_dir);
        loop {
            std::thread::sleep(BEHAVIOR_POLL);
            let next = read_behavior(&data_dir);
            if next == applied {
                continue;
            }
            eprintln!("QualiQuery behavior changed: {next:?}");
            if let Some(state) = app.try_state::<BehaviorState>() {
                if let Ok(mut guard) = state.0.lock() {
                    *guard = next;
                }
            }
            sync_autostart(&app, next.autostart);
            applied = next;
        }
    });
}

fn sync_autostart(app: &AppHandle, wanted: bool) {
    // 开发构建不写注册表：`tauri dev` 的 exe 路径是临时的，注册成自启项只会留垃圾。
    if cfg!(debug_assertions) {
        return;
    }
    let manager = app.autolaunch();
    let current = manager.is_enabled().unwrap_or(false);
    eprintln!("QualiQuery autostart: current={current} wanted={wanted}");
    if current == wanted {
        return;
    }
    let result = if wanted {
        manager.enable().map(|_| ())
    } else {
        manager.disable().map(|_| ())
    };
    if let Err(error) = result {
        eprintln!("QualiQuery autostart: {error}");
    }
}

fn start_minimized() -> bool {
    std::env::args().any(|arg| arg == MINIMIZED_FLAG)
}

fn write_profile_marker(data_dir: &Path) -> std::io::Result<()> {
    let path = data_dir.join("profile.yml");
    let content = "# QualiQuery 运行形态标记：由桌面壳层维护，请勿手改。\nprofile: desktop\n";
    if std::fs::read_to_string(&path).ok().as_deref() == Some(content) {
        return Ok(());
    }
    std::fs::write(path, content)
}

/// 从 `config.yml` 里读出 `behavior` 段。
///
/// 手写而不引入 YAML 依赖：这里只认两个布尔，而文件的写入方就是后端的
/// `yaml.safe_dump`（缩进固定、无注释）。任何读不动的排版都回落到默认值 ——
/// 宁可保持「关闭到托盘」，也不要因为一个陌生缩进把退出行为改掉。
fn read_behavior(data_dir: &Path) -> Behavior {
    let mut behavior = Behavior::default();
    let Ok(text) = std::fs::read_to_string(data_dir.join("config.yml")) else {
        return behavior;
    };
    let mut in_section = false;
    for raw in text.lines() {
        let line = raw.trim_end();
        if line.trim().is_empty() || line.trim_start().starts_with('#') {
            continue;
        }
        let indented = line.starts_with(' ') || line.starts_with('\t');
        if !indented {
            in_section = line.trim_end() == "behavior:";
            continue;
        }
        if !in_section {
            continue;
        }
        let Some((key, value)) = line.split_once(':') else {
            continue;
        };
        match key.trim() {
            "close_to_tray" => behavior.close_to_tray = parse_bool(value, behavior.close_to_tray),
            "autostart" => behavior.autostart = parse_bool(value, behavior.autostart),
            _ => {}
        }
    }
    behavior
}

fn parse_bool(raw: &str, fallback: bool) -> bool {
    let stripped = match raw.find('#') {
        Some(index) => &raw[..index],
        None => raw,
    }
    .trim()
    .trim_matches(|c| c == '"' || c == '\'')
    .to_ascii_lowercase();
    match stripped.as_str() {
        "true" | "yes" | "on" | "1" => true,
        "false" | "no" | "off" | "0" => false,
        _ => fallback,
    }
}

#[cfg(test)]
mod desktop_home_tests {
    use super::*;

    #[test]
    fn explicit_desktop_home_must_be_absolute() {
        assert!(desktop_home(None).unwrap().is_none());
        assert!(desktop_home(Some("".into())).unwrap().is_none());
        assert!(desktop_home(Some("relative".into())).is_err());
        let path = std::env::temp_dir().join("QualiQuery 本机");
        assert_eq!(
            desktop_home(Some(path.clone().into_os_string())).unwrap(),
            Some(path)
        );
    }
}
