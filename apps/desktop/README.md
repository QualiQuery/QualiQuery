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

1. 用 PyInstaller 打包 `qualiquery-server.exe`；
2. 放入 Tauri 要求的 target-qualified sidecar 路径；
3. 安装前端依赖并执行 `pnpm build`；
4. 运行 `pnpm build` 生成 MSI 与 NSIS 安装包（可通过 `-Bundles nsis` 仅构建 NSIS）。

安装包位于 `apps/desktop/src-tauri/target/release/bundle/nsis/`，构建产物不提交到仓库。
干净的 Windows 虚拟机上的「安装 → 升级 → 卸载」验收清单见 [`docs/INSTALL-CHECKLIST.md`](../../docs/INSTALL-CHECKLIST.md)（尚未完成）。

## 自动更新（v0.1.1 起；当前 0.1.3）

- 依赖：`tauri-plugin-updater`（验签 + 清单）、`tauri-plugin-process`；`bundle.createUpdaterArtifacts = true`。
- 公钥在 `tauri.conf.json → plugins.updater.pubkey`；**私钥不入库**。构建时设
  `TAURI_SIGNING_PRIVATE_KEY=<私钥路径>`，Tauri 会生成 `QualiQuery_<ver>_x64-setup.exe.sig`。
- Rust 命令（`src/update.rs`）：`desktop_update_info`、`desktop_update_check`、`desktop_update_download`、
  `desktop_update_install`、`desktop_update_probe_mirrors`。候选源顺序 / 镜像回退 / 自定义清单见 `docs/UPDATE.md`。
- Web 侧在「设置 → 更新」tab（`apps/web/src/components/settings/UpdateSection.vue`）；页面通过
  `capabilities/default.json` 的 `remote.urls` 允许 `http://127.0.0.1:17823/*` 调用桌面 IPC。
- 生成清单：`python scripts/make-latest-json.py --version 0.1.3`。完整发布步骤见 `docs/UPDATE.md` §6。

## 轻量依赖与浏览器边界

- 默认 Python 安装和 Windows 桌面 sidecar **不安装、不打包 Playwright/Chromium**；Playwright 仍是单独的 `browser` extra，仅供确实依赖 JS/WAF Cookie 桥的少数数据源选择启用。若完全不安装它，**三个口径**（药监局 NMPA、海关、专利）会明确降级为「未取到」，普通 HTTP 数据源不受影响。
- UI 页面人工验收不要求 Playwright。Playwright 驱动的截图/审计脚本属于可选维护工具，不是应用运行依赖或发布构建前提。
- 保留 numpy/Pillow 是为了不丢失工信部滑块和公安 AJ 拼图验证码算法；保留 openpyxl 是为了维持广电 XLSX 名录导入。删除了代码未使用的 cachetools 与 python-multipart。
- Cargo.lock 固定 Tauri/Rust 依赖解析，避免发布构建随时间漂移。
