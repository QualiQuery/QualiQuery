# scripts/ 说明

所有脚本都必须用**项目解释器**跑，base 环境没有依赖：

```powershell
$py = 'E:\ProgramData\Miniconda3\envs\qualiquery\python.exe'
$env:PYTHONPATH = 'E:\QualiQuery\src'
& $py scripts\xxx.py
```

| 脚本 | 用途 |
| --- | --- |
| `capability_matrix.py [out.md]` | 生成能力矩阵（部门 / 口径 / 渠道 × 自动 / 实时 / 验证码）。`[out.md]` 省略则打印。 |
| `make-latest-json.py --version 0.1.4 [--notes-file …]` | 生成 Tauri updater 清单：`latest.json` + 各加速镜像专属清单；核对 `SHA256SUMS.txt`。见 `docs/UPDATE.md`。 |
| `desktop-build.ps1 [-Bundles nsis]` | 打桌面安装包（PyInstaller sidecar → Tauri → NSIS）。带 `TAURI_SIGNING_PRIVATE_KEY` 时输出 `.exe.sig`。 |
| `field_coverage.py [out.md]` | 对 22 个「口径 × 渠道」发真实查询，记录 ok / 耗时 / 条数，并按 `/api/schema` 逐列统计解析率。**空列 = 列定义的字段路径写错了**。 |
| `shot.py <url> <out.png> [--wait 2500] [--full] [--click "text=系统"] [--timeout 45]` | 稳定截图。 |

## 为什么不用 `msedge --headless --screenshot`

那条命令会等页面的 `load` 事件，而 QualiQuery 的 SPA 有常驻连接（SSE / 轮询），
于是**每次都挂起**（实测 180–300s 后仍未返回，被挪到后台）。

`shot.py` 用 Playwright 驱动**系统 Edge**（`channel="msedge"`，不需要下载 Chromium），
改为等 `domcontentloaded` + 固定等待，并给整次操作套硬超时，实测 **~7 秒**返回。
