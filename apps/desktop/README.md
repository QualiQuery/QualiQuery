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

本机已验证 NSIS 安装包可静默安装、启动和打开主要页面；安装包位于 `apps/desktop/src-tauri/target/release/bundle/nsis/`，但构建产物不提交到仓库。MSI 与 GitHub Release 流程尚未完成端到端验证，因此目前不宣称已发布正式安装包。

## 轻量依赖与浏览器边界

- 默认 Python 安装和 Windows 桌面 sidecar **不安装、不打包 Playwright/Chromium**；Playwright 仍是单独的 `browser` extra，仅供确实依赖 JS/WAF Cookie 桥的少数数据源选择启用。若完全不安装它，这些浏览器桥接数据源会明确不可用，普通 HTTP 数据源不受影响。
- UI 页面人工验收不要求 Playwright。Playwright 驱动的截图/审计脚本属于可选维护工具，不是应用运行依赖或发布构建前提。
- 保留 numpy/Pillow 是为了不丢失工信部滑块和公安 AJ 拼图验证码算法；保留 openpyxl 是为了维持广电 XLSX 名录导入。删除了代码未使用的 cachetools 与 python-multipart。
- Cargo.lock 固定 Tauri/Rust 依赖解析，避免发布构建随时间漂移。
