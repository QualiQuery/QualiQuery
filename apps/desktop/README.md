# Tauri 桌面壳

`apps/desktop` 是可选桌面发行形态：Tauri 负责窗口与安装器，Python/FastAPI 作为
sidecar 负责真实查询、SQLite、证据归档和配置持久化。

## 本地构建

前置条件：Windows、Node.js 18+、pnpm、Rust stable（含 `cargo`）、WebView2。

在仓库根目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\desktop-build.ps1
```

脚本会：

1. 用 PyInstaller 生成 `dist/qualiquery-server/` 中的服务程序及同目录的 `qualiquery-runtime/`。安装时一起分发，启动无需解压到系统临时目录。
2. 将程序复制到 Tauri 的 sidecar 路径，运行目录由 Tauri 资源映射一起打包。
3. 安装前端依赖并执行 `pnpm build`；
4. 运行 `pnpm build` 生成 MSI 与 NSIS 安装包（可通过 `-Bundles nsis` 仅构建 NSIS）。

安装包位于 `apps/desktop/src-tauri/target/release/bundle/nsis/`，构建产物不提交到仓库。
干净的 Windows 虚拟机上的「安装 → 升级 → 卸载」验收清单见 [`docs/INSTALL-CHECKLIST.md`](../../docs/INSTALL-CHECKLIST.md)（尚未完成）。

从源码完成常规构建后，可以运行 `pwsh -File scripts/start-desktop.ps1`。如果原生窗口在 6 秒内异常退出，脚本会启动本机浏览器模式。传入 `-Browser` 可直接使用浏览器，`-Manual` 只打印地址，`-Check` 执行离线自检。

## 数据目录

直接启动桌面程序时，配置和查询记录保存在 `%APPDATA%\io.qualiquery.desktop`。如需隔离测试，请先完全退出已有实例，再在同一个 PowerShell 会话中启动：

```powershell
$env:QUALIQUERY_HOME = Join-Path $HOME 'QualiQuery-test'
.\qualiquery-desktop.exe
```

自定义目录必须是可写的绝对路径。原生窗口在该目录下的 `webview` 中保存 WebView2 数据，后端通过进程环境使用桌面模式，保留已有的 `profile.yml`。上述设置只对当前会话和它启动的程序生效。直接从开始菜单启动仍使用默认目录。

## WebView2 无法启动时

在安装目录打开 PowerShell，执行 `.\qualiquery-server.exe --browser auto`。程序只监听本机回环地址，自动选择空闲端口，启动成功后打开默认浏览器。改用 `--browser manual` 可只打印地址。输入 `q` 并回车停止服务。浏览器模式默认读写桌面版数据目录，支持通过 `QUALIQUERY_HOME` 指定其他目录。此模式不提供原生托盘和应用内更新。请先退出原生桌面程序。

## 自动更新（v0.1.1 起）

- 依赖：`tauri-plugin-updater`（验签 + 清单）、`tauri-plugin-process`；`bundle.createUpdaterArtifacts = true`。
- 公钥在 `tauri.conf.json → plugins.updater.pubkey`；**私钥不入库**。构建时设
  `TAURI_SIGNING_PRIVATE_KEY=<私钥路径>`，Tauri 会生成 `QualiQuery_<ver>_x64-setup.exe.sig`。
- Rust 命令（`src/update.rs`）：`desktop_update_info`、`desktop_update_check`、`desktop_update_download`、
  `desktop_update_install`、`desktop_update_probe_mirrors`。候选源顺序 / 镜像回退 / 自定义清单见 `docs/UPDATE.md`。
- Web 侧在「设置 → 更新」tab（`apps/web/src/components/settings/UpdateSection.vue`）；页面通过
  `capabilities/default.json` 的 `remote.urls` 允许 `http://127.0.0.1:17823/*` 调用桌面 IPC。
- 生成清单：`python scripts/make-latest-json.py --version 0.1.7`。完整发布步骤见 `docs/UPDATE.md` §6。

## 轻量依赖与浏览器边界

- 默认 Python 安装和 Windows 桌面 sidecar **不安装、不打包 Playwright/Chromium**；Playwright 仍是单独的 `browser` extra，仅供确实依赖 JS/WAF Cookie 桥的少数数据源选择启用。若完全不安装它，**三个口径**（药监局 NMPA、海关、专利）会明确降级为「未取到」，普通 HTTP 数据源不受影响。
- UI 页面人工验收不要求 Playwright。Playwright 驱动的截图/审计脚本属于可选维护工具，不是应用运行依赖或发布构建前提。
- 保留 numpy/Pillow 是为了不丢失工信部滑块和公安 AJ 拼图验证码算法；保留 openpyxl 是为了维持广电 XLSX 名录导入。删除了代码未使用的 cachetools 与 python-multipart。
- Cargo.lock 固定 Tauri/Rust 依赖解析，避免发布构建随时间漂移。
