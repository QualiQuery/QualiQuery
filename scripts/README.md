# scripts/ 说明

使用项目虚拟环境中的 Python 3.11 或更高版本。各脚本从仓库根目录运行。`--packaged` 与 `serve_smoke.py` 需在只安装候选 wheel 的独立环境执行。

| 脚本 | 用途 |
| --- | --- |
| `build_wheel.py [--out DIR]` | 先在仓库根目录执行 `pnpm --dir apps/web build`。脚本在临时目录构建含 Web 界面与 Skill 的 Python wheel，校对后写入 `dist/wheel`。需要 Python 3.11+、pip。 |
| `build_portable.py --out DIR` | 在 Windows x64 下构建并解压验收便携 ZIP。需要先构建网页和离线演示，并安装 desktop、mcp、xlsx 依赖。输出到新的目录。 |
| `docker_smoke.py` | 使用 Docker 和 Compose 检查镜像、回环端口、非 root 进程、静态资源和重建后的历史记录。仅使用临时卷和虚构记录。 |
| `report_smoke.py --demo apps/web/dist-demo/index.html` | 先构建前端和独立演示，安装 Playwright 及 Chromium。可加 `--channel chrome` 使用本机 Chrome，`--packaged` 验收已装 wheel 的内置页面。只使用合成数据。 |
| `workbench_smoke.py` | 用 Playwright 和本地模拟数据验证速查、工作台、历史和手机布局。先构建 Web。 |
| `python -I scripts/serve_smoke.py` | 安装含 Web 的 wheel 及 mcp 依赖后，验证实际 CLI、服务、查询计划和 MCP HTTP 工具。 |
| `capability_matrix.py [out.md]` | 生成能力矩阵（部门 / 口径 / 渠道 × 自动 / 实时 / 验证码）。`[out.md]` 省略则打印。 |
| `make-latest-json.py --version 0.1.5 [--notes-file …]` | 用客户端公钥验证安装包和签名版本后生成 Tauri updater 清单，包括 `latest.json` + 各加速镜像专属清单；核对 `SHA256SUMS.txt`。见 `docs/UPDATE.md`。 |
| `desktop-build.ps1 [-Bundles nsis]` | 打桌面安装包（PyInstaller sidecar → Tauri → NSIS）。默认使用项目更新签名配置。[Windows 代码签名](../docs/CODE-SIGNING.md)可另行启用。单独加 `-UnsignedPreview` 可在 `dist/desktop-preview` 试打无更新签名的本地包。`-SkipPythonInstall` 只适用于已装项目和依赖的环境。 |
| `check_desktop_bundle.py [--preview]` | 核对 NSIS 资源路径及文件内容，检查本地预览时加 `--preview`。不运行安装器。 |
| `field_coverage.py [out.md]` | 对 22 个「口径 × 渠道」发真实查询，记录 ok / 耗时 / 条数，并按 `/api/schema` 逐列统计解析率。**空列 = 列定义的字段路径写错了**。 |
| `shot.py <url> <out.png> [--wait 2500] [--full] [--click "text=系统"] [--timeout 45]` | 稳定截图。 |

## 为什么不用 `msedge --headless --screenshot`

那条命令会等页面的 `load` 事件，而 QualiQuery 的 SPA 有常驻连接（SSE / 轮询），
于是**每次都挂起**（实测 180–300s 后仍未返回，被挪到后台）。

`shot.py` 用 Playwright 驱动**系统 Edge**（`channel="msedge"`，不需要下载 Chromium），
改为等 `domcontentloaded` + 固定等待，并给整次操作套硬超时，实测 **~7 秒**返回。
