# 安装包体积账本与打包说明（PACKAGING）

0.1.7 安装包为 26,848,053 字节（25.60 MiB）。[签名和校验和](CODE-SIGNING.md) · [安装验收](INSTALL-CHECKLIST.md) · [发布流程](PUBLISH.md)

## 当前源码的桌面后端

0.1.6 使用单文件后端。0.1.7 起改用 PyInstaller 目录模式，解决引导程序在系统临时目录不可写时无法启动的问题。构建目录为 `dist/qualiquery-server/`。分发时要保留 `qualiquery-server.exe` 旁的 `qualiquery-runtime/` 和 `web-dist/`。便携版仍使用 `_internal/`。

在仓库根目录运行 `pwsh -File scripts/desktop-build.ps1 -UnsignedPreview -Bundles nsis`。构建会在无效 TEMP、TMP 和 TMPDIR 下检查版本及 MCP 调用。随后运行 `python scripts/check_desktop_bundle.py --preview`，核对 NSIS 安装脚本、前端文件、运行库与后端程序。以下历史命令中的单文件路径只适用于旧版。

## 历史体积记录

> 目标：把 Windows 一键安装包从 **44.6 MiB 压到 ≤30 MB**，且功能与测试不回退。
> **历史 v0.1.4**：安装包 = **33,041,276 字节（31.51 MiB）**，`pytest -q` = **437 passed**（2026-12-26 实测）。
> 原 ≤30 MB 目标在 0.1.0–0.1.2 达成；**0.1.3 起为让桌面安装包内嵌 MCP server/CLI，sidecar 增加约 5.7 MB，体积回到 31.51 MiB，未达到 ≤30 MB**（仍比最初 44.6 MiB 小约 29%）。0.1.4 是 DSH 连接器 `insert:` 包装修复，体积仅 +4.5 KB。打包后 sidecar 冒烟见 §12/§13。
>
> **口径**：§1–§12 记录 v0.1.0 / v0.1.1 / v0.1.2 / v0.1.3 的历史账本（0.1.0 26,814,417 B / 25.57 MiB；
> 0.1.1 27,378,268 B / 26.11 MiB；0.1.2 27,427,269 B / 26.16 MiB；0.1.3 33,036,746 B / 31.51 MiB），保留下来用于说明体积来源与排除依据。
> **历史 v0.1.4 的数据以本页顶部和 §13 为准**。

## v0.1.4 产物（2026-12-26 22:39 实测）

```
apps/desktop/src-tauri/target/release/bundle/nsis/QualiQuery_0.1.4_x64-setup.exe
  33,041,276 B  /  31.51 MiB   （2026-12-26 22:39 +08）
  SHA256  C5259D628657B4E70B4B09EA01F96040D28434F37BCA78811D7F811C4F9FBFE2
  SHA256SUMS.txt 与安装包、updater 清单三方一致
```

同目录 `.exe.sig` 是 Tauri updater 签名（内嵌公钥 `tauri.conf.json → plugins.updater.pubkey`）。
构建产物不入库（`.gitignore` 已覆盖 `dist/`、`/build/`、`target/`）。

---

## 1. 安装包里到底装了什么

NSIS 用 `SetCompressor /SOLID "lzma"`（Tauri 默认），所以**先看原始字节，再看压缩后的贡献**。
安装包 = 三件东西之和：

| 组件 | 原始字节 | 在安装包里的角色 |
| --- | ---: | --- |
| `qualiquery-server.exe`（PyInstaller onefile sidecar） | 24,952,703 | 后端：FastAPI + 全部适配器 + 前端静态资源 |
| `qualiquery-desktop.exe`（Tauri 壳） | 4,988,928 | 窗口、托盘、自启、单实例、拉起 sidecar（含新 `.ico`） |
| `web-dist/`（92 个文件） | 1,320,959 | 同一份前端产物，供 sidecar 静态托管 |
| 合计 | **31,262,590** | → NSIS solid LZMA → **26,814,417**（压缩 14.2%） |

注意压缩率的不对称：**sidecar 已经过 PyInstaller 自己的 zlib 压缩，NSIS 几乎榨不出水**；
壳 exe 和 JS 资源能再压掉一半以上。所以**省体积必须省在 sidecar 上**——下文账本也印证这一点。

> 桌面端为什么还要 `web-dist`：Tauri 窗口自身加载 `apps/desktop/dist`（1.7 KB 引导页），
> 真正的 UI 由 sidecar 在 `127.0.0.1:17823` 静态托管；壳启动 sidecar 时通过
> `QUALIQUERY_WEB_DIST` 把 `resource_dir/web-dist` 传进去（见 `src-tauri/src/main.rs`）。
> 这一份是给「用浏览器打开本地端口」用的，不重复打包就没有第二个入口。

---

## 2. 账本：每一步省了多少

每一步都是**独立重打 + 实测字节**，不是估算。

### 2.1 sidecar（占安装包 ~93%，全部收益来自这里）

| # | 动作 | 结果字节 | 本步省下 | 累计省下 |
| --- | --- | ---: | ---: | ---: |
| — | 基线（改前的 `desktop-build.ps1` 命令行参数） | 44,315,953 | — | — |
| ① | **移除 numpy**：两个验证码求解器改纯 PIL + 纯 Python，spec 再显式排除兜底 | 33,724,483 | **10,591,470** | 10,591,470 |
| ② | 排除 tkinter / pytest 家族 / setuptools·pkg_resources / 用不到的 stdlib | 31,653,052 | **2,071,431** | 12,662,901 |
| ③ | 排除 PIL 用不到的编解码器（`_avif` 7.5MB、`_imagingft` 2.1MB、`_imagingcms`…） | 27,179,581 | **4,473,471** | 17,136,372 |
| ④ | 排除 `uvicorn[standard]` 的加速件（watchfiles / websockets / wsproto / httptools） | 26,457,434 | **722,147** | 17,858,519 |
| ⑤ | **不内嵌 `web-dist`**（改由 Tauri resource 唯一提供） | 26,039,563 | **417,871** | 18,276,390 |
| ⑥ | 排除 openpyxl + 非 sqlite 的 SQLAlchemy 方言 | **24,909,682** | **1,129,881** | **19,406,271** |

> ⑥ 之后后端又加了 `/api/entity`（`core/entity.py`）与 `cnipa/patent` 适配器，纯 Python 代码让 sidecar
> 从 24,909,682 长到 **24,952,703（+43,021）**。所以账本末行是「④⑥ 那轮实测」，最终 sidecar 是
> 24,952,703——差的那 43KB 全是新功能与增减（`/api/entity` 报告、批量全查、证据落库、cnipa 专利口径、
> 状态诚实化、冲突检测、纯 Python AES 1,420 B、认证弱口令守卫、清 BOM；再减去移除的 gsxt_credit 适配器）。

①单独拆出来的原因：numpy 的 `_multiarray_umath` 只有 3.5MB，真正的大头是 `numpy.libs` 里
**19.47MB 的 `libscipy_openblas64_`**（Anaconda 版 numpy 连 BLAS 一起塞）。原实现只用到了
`asarray` / `unique` / `argpartition` 三个逐元素操作，为这几个循环付 20MB 不值。

### 2.2 Tauri 壳

| 动作 | 结果字节 | 说明 |
| --- | ---: | --- |
| 基线（旧配置：无托盘/自启/单实例/剪贴板插件） | 11,096,576 | 上次构建的 `qualiquery-desktop.exe` |
| `[profile.release]`：`lto` + `codegen-units=1` + `opt-level="s"` + `panic="abort"` + `strip` | **4,971,008** | 新配置还**多了 4 个插件**，所以 profile 的真实贡献 **> 6,125,568** |

诚实标注：这两个数字之间不只差了一个 profile——新构建的依赖比旧构建更重（`tray-icon`、
`image-png`、`image-ico`、autostart、single-instance、clipboard-manager）。因此
「4.98MB」是**偏保守**的结果；只换 profile、不加插件的版本会更小。

### 2.3 汇总

| | 字节 |
| --- | ---: |
| 改前 `setup.exe` | 46,790,205 |
| 改后 `setup.exe` | **26,814,417** |
| 净减 | **19,975,788（−19.05 MiB，−42.7%）** |

---

## 3. 打包期到底排除了什么，凭什么说安全

排除清单集中在 [`scripts/qualiquery-server.spec`](../scripts/qualiquery-server.spec)，
按组注释。判断标准只有一条：**本程序任何代码路径都不会 import 它**。

| 组 | 模块 | 为什么安全 |
| --- | --- | --- |
| ① | `numpy*` | 源码里已无 `import numpy`；`tests/test_packaging_lightness.py` 在**子进程**里断言导入验证码模块后 `sys.modules` 不含 numpy |
| ② | `tkinter`/`_tkinter`/`tcl`/`tk`、`pytest*`/`pluggy`/`py`/`iniconfig`、`setuptools`/`pkg_resources`/`pip`/`wheel`/`distutils` | 服务端进程无窗口；测试框架与打包器只在构建期存在 |
| ③ | `PIL._avif`、`PIL._imagingft`、`PIL._imagingcms`、`PIL._imagingmorph`、`PIL._imagingtk` 及对应 `*ImagePlugin` | 只解验证码的 PNG/JPEG。PIL 的 `Image.init()` 对**每个插件**的 `ImportError` 都有 `try/except`（`PIL/Image.py:488-492`），缺了只是「不认这种格式」；已验证仍注册 43 种格式，PNG/JPEG/WebP 均可解 |
| ④ | `watchfiles`、`websockets`、`wsproto`、`httptools` | 不开 `--reload`，实时推送走 **SSE** 不走 WebSocket；缺了 uvicorn 自动退回 h11 / NoOp 实现（已实测启动 + 全部 API 通） |
| ⑤ | `web-dist` 不再 `--add-data` | 壳会传 `QUALIQUERY_WEB_DIST`；`main.py:37` 的解析顺序是 env → `_MEIPASS` → 源码目录，桌面端始终命中第一个 |
| ⑥ | `openpyxl`、`sqlalchemy.dialects.{mysql,mariadb,postgresql,oracle,mssql,sybase}` | 见下节两条注意事项 |

**明确没有排除的**（有体积但在用）：`_imaging`、`_webp`（站点可能给 WebP）、`sqlite3.dll`、
`libcrypto`/`libssl`（HTTPS 必需）、`pydantic_core`、`curl_cffi`。
**没有用 UPX**：Windows 上 UPX 压过的 exe 是杀软重点误报对象，`EXE(..., upx=False)` 显式关掉。

### ⚠️ 注意事项一：加了 extra 不等于没进包

`openpyxl` 已从 `pyproject.toml` 的默认依赖移到 `xlsx` extra，适配器里也是**函数内延迟导入**。
但 PyInstaller 的静态分析**照样会跟进函数体内的 `import`**——第一次构建时 `PYZ` 里出现了
**176 个 openpyxl 模块（0.79MB 源码）**。所以必须在 spec 里 `excludes=["openpyxl"]`。
排除后运行时 `import openpyxl` 抛 `ImportError`，正好被适配器转成可读的
`SourceUnavailable("未安装 openpyxl，无法解析名录附件：pip install openpyxl")`。

### ⚠️ 注意事项二：为什么敢排掉非 sqlite 方言

`src/qualiquery/core/db.py:16` 把连接串写死成 `sqlite+aiosqlite:///<data_dir>/qualiquery.db`，
没有可配置的后端。所以 mysql/pg/oracle/mssql 方言永远不会被加载。
**如果以后要让 DB 后端可配，这一组排除必须去掉。**

---

## 4. 运行时行为差异与已知缺口（没有隐藏）

### 4.1 已解决：公安备案的 `cryptography` 缺口 → 换成纯 Python AES（0 依赖、+1,420 B）

**曾经的缺口**：`captcha/aj_captcha.py` 的 `aes_encrypt()`（AJ-Captcha 的 AES/ECB 加密）用的是
第三方 `cryptography`，只有 `mps_beian`（公安备案）会走到它。这个包**从来没被声明过依赖**——
`pyproject.toml` 里没有，构建用的 `.venv`（`include-system-site-packages = false`）里也
`import` 不到，spec 里更没有排除项（`Analysis-00.toc` 0 命中）。所以 2026-12-22 04:34 那版
`baidu.com` 的 17 条渠道里 `mps_beian` 报 `No module named 'cryptography'`，
**源码安装同样会挂**。

**怎么修的**（commit `08bb051`，不改依赖、不破 30MB）：

| 改动 | 内容 |
| --- | --- |
| `src/qualiquery/captcha/aes_ecb.py`（新增，4.7 KB） | FIPS-197 的 AES-128/192/256 ECB + PKCS#7，纯 Python |
| `src/qualiquery/captcha/aj_captcha.py` | `aes_encrypt()` 改调本地 `aes_ecb_encrypt`，删掉 `cryptography` 调用 |
| `tests/test_aes_ecb.py`（新增） | FIPS-197 向量 + 6 条用例；全量 **348 passed** |

**代价与结果**：

- 体积：sidecar 24,948,299 → **24,949,719（+1,420 B）**；`cryptography` 仍然不在包里（无需它）。
  对比「装 cryptography」那条路要 +3.6 MB、把安装包顶到 ~30.4 MB——纯 Python 省了三个数量级。
- 实测（打包后 `target/release/qualiquery-server.exe`，`GET /api/entity?value=baidu.com&timeout=15`）：
  `mps_beian` **`ok=true`，`records_count=1`**，`elapsed_ms=3090–5058`（三次运行），
  `license_no=京公网安备13102602000477号`，`status_basis=source`，`payload.maindm=mingxinjs.cn`。
  它不再是 NOT-OK 渠道；`valid_by_basis.verified` 由改前的 31 升到 **32**（多出来的正是这条公安备案）。

> 这条缺口在 04:34 那版是**如实写进「已知缺口」**的；04:52 这版修掉后，本节改写为「已解决」。
> `cryptography` 现在仍然不装、不进包——**是问题消失了，不是依赖补上了**。

### 4.2 为体积做的有意取舍

1. **桌面安装包里广电名录的 XLSX 附件解析不可用**。查询已缓存的名录仍然正常；但**刷新**该源会
   抛 `SourceUnavailable("未安装 openpyxl，无法解析名录附件：pip install openpyxl")`。
   这是本次为了体积做的**有意取舍**。需要该能力请用源码/网页服务安装并装 extra：
   `pip install -e ".[xlsx]"`。
2. **桌面端 sidecar 不再自带 `web-dist`**。用浏览器打开 `127.0.0.1:17823` 依然能拿到 UI（壳传了
   资源路径）；只有「单独把 `qualiquery-server.exe` 从安装目录拷出来裸跑」这一种情况会没有静态页——
   那本来也不是交付形态。
3. **AJ 拼图求解从 ~10ms 变成 ~45ms**（纯 Python 扫描 311×155 底图）。缺口滑块 3.5ms。
   只在「需要人工过码」的那一次请求上付，且该路径本来就要等源站 1–3 秒，可以接受。

**改前这两个求解器没有任何单测**（`git log --all -S aj_puzzle -- tests` 为空）。本次补了：
- `tests/test_captcha_solvers.py`（7 个用例）：合成图 + 已知偏移，滑块取列、拼图定位、失败路径、
  坏 payload；
- `tests/test_packaging_lightness.py`（4 个用例）：numpy 不许被拉进来、openpyxl 不许在 import
  阶段被拉住、缺 openpyxl 要报可读错误、`pyproject.toml` 不许把这两个放回默认依赖。

改造时另做过**差分等价性验证**（旧 numpy 实现留快照，100 张合成图跑两套实现逐字段比对）：
滑块 60 例 0 失配、拼图 40 例 0 失配（含 `locate_offset` 的 x 与 NCC）。这份脚本不提交。

### 4.3 MCP 不在桌面包里（是可选 extra，不是内置能力）

`mcp` 从依赖里改成可选 extra 后一直是 `[mcp]` 安装：`pyproject.toml` 里现在是
**`mcp = ["mcp>=2.0,<3"]`**（早前误写成 `>=1.27,<2`，已修正）。桌面 sidecar 的入口是
`scripts/desktop_server.py → uvicorn.run(app)`，**从不调用** `qualiquery mcp` 子命令，
因此：

- sidecar 的 `PYZ` 里只有我们自己的 `qualiquery.mcp_server`（一个模块），**没有第三方 `mcp` 包**
  ——`Analysis-00.toc` 里 `mcp.*` 0 条；
- 所以「安装包里的 mcp 版本」这个问题本身不成立：**包里没有 mcp**。在冻结产物里
  `importlib.metadata.version("mcp")` 会抛 `PackageNotFoundError`，这是设计如此。
- 要用 MCP，走源码/服务安装：`pip install -e ".[mcp]"`，本机解析到的是 **mcp 2.3.0**
  （满足 `>=2.0,<3`）。

若将来要让**桌面版内置** MCP（进程内暴露工具），那是新功能：会把 `mcp` 及其依赖打进包
（+2 MB 量级）并引入监听/管道，需要单独评估，不属于本次体积账本范围。

---

## 5. 三种交付方式怎么给

### A. 桌面安装包（本次交付物）

```powershell
# 一条命令出安装包（含 Web 构建 + sidecar + NSIS）
scripts\desktop-build.ps1

# 只出 NSIS，跳过 MSI/WiX 下载（这台机器拉不到 WiX）
scripts\desktop-build.ps1 -Bundles nsis
```

前置：Rust stable、Node.js 18+、pnpm、Python 3.11。产物在
`apps/desktop/src-tauri/target/release/bundle/nsis/QualiQuery_<ver>_x64-setup.exe`。

**只需要 MSI 时**：本机 `tauri build` 会去 GitHub 拉 WiX 包并失败，必须先能下载
`wix314-binaries.zip`，或事先把 WiX 放进 Tauri 的工具缓存（`%LOCALAPPDATA%\tauri\WixTools*`）。

### B. 源码安装（给已有开发环境的机器）

```powershell
scripts\install-windows.bat     # 建 .venv、装依赖、构建前端、起服务
scripts\start-windows.bat       # 之后只启动
scripts\stop-windows.bat
```

等价手工步骤：

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[xlsx,dev]"
pnpm --dir apps/web install
pnpm --dir apps/web build
qualiquery serve                # → http://127.0.0.1:8000/
```

### C. 网页服务安装（给服务器/内网）

```bash
pip install -e ".[xlsx]"        # 加上 xlsx 才有广电名录附件解析
pnpm --dir apps/web install && pnpm --dir apps/web build
QUALIQUERY_WEB_DIST=$PWD/apps/web/dist qualiquery serve --host 0.0.0.0 --port 8000
```

对外监听前**必须**开启认证并改默认密码（`config.yml`），服务默认只绑 `127.0.0.1`。
网页服务版没有桌面壳，因此不受第 4 节第 2、3 条影响，XLSX 能力也在。

---

## 6. 复现与验收

```powershell
# 1) 单测（428 个）
python -m pytest tests -q

# 2) 前端构建必须 exit 0
pnpm --dir apps/web build

# 3) sidecar 单独构建并量体积
python -m PyInstaller scripts\qualiquery-server.spec --noconfirm
(Get-Item dist\qualiquery-server.exe).Length      # 期望 ≈24.95 MB（每次构建会有几百字节浮动，见 §9）

# 4) 安装包
scripts\desktop-build.ps1 -Bundles nsis
(Get-Item apps\desktop\src-tauri\target\release\bundle\nsis\QualiQuery_0.1.2_x64-setup.exe).Length
```

冻结产物的可用性验证（每次出包都要做，直接对**要进安装包的那份二进制**跑）。
用**干净的 `QUALIQUERY_HOME`**：history 从 0 起算，才能证明 `/api/entity` 真的写了历史。

```powershell
$env:QUALIQUERY_HOME = "$env:TEMP\qq-verify"
$env:QUALIQUERY_WEB_DIST = "E:\QualiQuery\apps\desktop\web-dist"
.\apps\desktop\src-tauri\target\release\qualiquery-server.exe --host 127.0.0.1 --port 17832
```

另一个窗口（会真的打源站；`timeout=15`，整体约 1 分钟）：

```powershell
$b = "http://127.0.0.1:17832"

# 1) GET /api/entity —— 走的是那条曾经 500 的路径（默认 format=json）
$r = Invoke-RestMethod "$b/api/entity?value=baidu.com&timeout=15" -TimeoutSec 180
$recs = @($r.channels | ForEach-Object { $_.records } | Where-Object { $_ })

"ok={0} channels={1} records={2} history_id={3}" -f $r.ok, $r.channels.Count, $recs.Count, $r.history_id
"valid_by_basis     = " + ($r.summary.valid_by_basis | ConvertTo-Json -Compress)
"status_basis_counts= " + ($r.summary.status_basis_counts | ConvertTo-Json -Compress)
"conflicts          = " + ($r.summary.conflicts | ConvertTo-Json -Compress)
"缺 status_basis 的记录 = " + @($recs | Where-Object { $_.PSObject.Properties.Name -notcontains "status_basis" }).Count
"缺 related 的记录      = " + @($recs | Where-Object { $_.PSObject.Properties.Name -notcontains "related" }).Count

# 1b) 公安备案（mps_beian）必须 ok=true 且有记录 —— 纯 Python AES 修好的那条，别再被 cryptography 打回去
$mps = $r.channels | Where-Object { $_.source_id -eq "mps_beian" }
"mps_beian ok={0} records_count={1} elapsed_ms={2} license_no={3}" -f `
  $mps.ok, $mps.records_count, $mps.elapsed_ms, $mps.records[0].license_no

# 2) 中文实体名（16 条渠道）
$r2 = Invoke-RestMethod ("$b/api/entity?value=" + [uri]::EscapeDataString("腾讯") + "&timeout=15") -TimeoutSec 180
$recs2 = @($r2.channels | ForEach-Object { $_.records } | Where-Object { $_ })
"腾讯: ok={0} channels={1} records={2} 缺 status_basis={3}" -f `
  $r2.ok, $r2.channels.Count, $recs2.Count, @($recs2 | Where-Object { $_.PSObject.Properties.Name -notcontains "status_basis" }).Count

# 3) 一键全查确实落了历史（上面两次调用之后应看到 2 条）
$h = Invoke-RestMethod "$b/api/history?type=entity&limit=1"
"history total={0} items={1} latest.id={2} latest.type={3}" -f $h.total, $h.items.Count, $h.items[0].id, $h.items[0].type

# 4) 静态页与基础端点
foreach ($p in "/api/health", "/api/sources", "/api/config", "/") {
  $x = Invoke-WebRequest ($b + $p) -UseBasicParsing; "{0,-14} {1}" -f $p, $x.StatusCode
}

# 5) 机构目录：samr 只剩两个食品口径，「企业信用信息」必须彻底消失
$inst = Invoke-RestMethod "$b/api/institutions"
$samr = $inst.items | Where-Object { $_.id -eq "samr" }
"institutions={0} channel_total={1} samr=[{2}]" -f `
  $inst.items.Count, (@($inst.items | ForEach-Object { $_.channels }).Count), (($samr.channels | ForEach-Object { $_.id }) -join ",")
"enterprise_credit 出现次数 = " + @($inst.items | ForEach-Object { $_.channels } | Where-Object { $_.id -eq "enterprise_credit" }).Count

# 6) 认证弱口令守卫：enable=true + 默认口令必须拒绝启动（键名是 auth.enable，不是 enabled）
$guard = Join-Path $env:TEMP "qq-guard"
New-Item -ItemType Directory -Force -Path $guard | Out-Null
"auth:`n  enable: true`n  secret: `"$('x' * 40)`"" | Set-Content (Join-Path $guard "config.yml") -Encoding ascii
$env:QUALIQUERY_HOME = $guard
$p = Start-Process .\apps\desktop\src-tauri\target\release\qualiquery-server.exe `
     -ArgumentList "--host","127.0.0.1","--port","17894" -PassThru -WindowStyle Hidden `
     -RedirectStandardError "$guard\err.log"
Start-Sleep -Seconds 8
"守卫生效（进程应已退出）= " + ($null -eq (Get-Process -Id $p.Id -ErrorAction SilentlyContinue))
Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
```

判定标准（**2026-12-22 17:37 发布包实测**。记录数随源站波动：同日 `baidu.com` 多次跑出 45 / 54 / 55 条）：

| 检查项 | 实测 |
| --- | --- |
| `/api/health`、`/api/sources`、`/api/config`、`/` | 全 200 |
| `GET /api/entity?value=baidu.com&timeout=15` | **200**，`ok=true`，`channels=17`，`history_id=1`，`records=55` |
| `summary.valid_by_basis` | 存在：`{"verified":32,"unverified":0}` |
| `summary.status_basis_counts` | 存在：`{"source":54}`（原始 55 条里有 1 条 `not_listed` 不计入 `total_records`） |
| `summary.conflicts` | 存在（本次 `[]`，无冲突） |
| `records` 的 `status_basis` | **55/55 条都有**，全为 `source`；`status` 分布 `unknown=20, valid=32, expired=2, not_listed=1`（**不再默认给「有效」**） |
| `records` 的 `related` | **55/55 条都有** |
| **`mps_beian`（公安备案，纯 Python AES 修的那条）** | **`ok=true`，`records_count=1`，`elapsed_ms=4986`，`license_no=京公网安备13102602000477号`，`status_basis=source`** |
| `skipped`（本次 3 条） | 只有 `miit_icp 违法违规`、`vatsc 增值电信`、`cq_credit 食品经营`；**不含「企业信用信息」**（移除前这里有一条 `gsxt_credit`） |
| `GET /api/institutions` | `institutions=9`，`channel_total=21`；`samr` 只有 `food_production, food_business`；`enterprise_credit` 出现 **0** 次 |
| `GET /api/sources` | 200，**12** 条（12 个适配器），**无 `gsxt_credit`** |
| **图标一致性**（`fbbf24b` + 本轮补的 `installerIcon`） | `icon.ico` 6 帧 `16/24/32/48/64/256`；其 256 帧与 `apps/web/public/brand/icon-256.png` 的**不透明包围盒完全相同**（x 5–250 / y 5–250），不透明区均值 RGB 相差 <0.2；`qualiquery-desktop.exe` 与 `setup.exe` 取出的 32px 图标与 brand 图 `mean\|d\|=16.7`（纯下采样噪声）。像素级非 100% 相同：1.3% 的边缘像素因「1024→256 重采样」vs「Edge 直接 256 渲染」而不同 |
| **认证弱口令守卫**（`a5ff53f`） | 在 `QUALIQUERY_HOME` 写 `auth.enable: true` + 强 `secret` 但保留默认账号 → 进程**拒绝启动**，stderr 报 `RuntimeError: auth.users 里这些账号还在用默认/弱口令：admin` ✅（注意键名是 `auth.enable`，写成 `enabled` 不生效——验的时候踩过这个坑） |
| `GET /api/entity?value=腾讯&timeout=15` | 200，`ok=true`，`channels=16`，**`records=0`**。这个实体名本次没命中任何记录，所以「每条记录有 `status_basis`」对它是**空真**——真正验到 `status_basis` 的是上一行 `baidu.com` 的 55 条 |
| `GET /api/history?type=entity&limit=1` | 200，**`total=2`**，`items=1`，`id=2 type=entity`（干净 HOME 起算，正是上面两次 entity 调用写进去的） |
| 渠道非 ok 的固定项 | `miit_icp` 的 `icp_mapp`/`icp_kapp` 常超时 15s（`timeout` 给得紧）；`nmpa_device`、`patent` 需 Playwright（可选 extra）。**`mps_beian` 与 `gsxt_credit` 都不在其中**（前者已修、后者已移除） |

> **为什么必须每次验**：sidecar 是**冻结**产物，后端改了而没重打，安装版就会 405/查不到。
> 2026-12-21 21:32 那轮是「新增 `/api/entity` 与 cnipa 专利口径后 sidecar 没跟着重打」，
> 2026-12-22 02:29 那轮是「entity 报告加 `related`、前端加打印与未查询区块」，04:34 那轮是
> 「GET /api/entity 500 修复、状态诚实化、落历史、冲突检测」，04:52 那轮是「纯 Python AES
> 替换 `cryptography`、修公安备案」，06:22 那轮是「清掉 58 个文件的 UTF-8 BOM」，
> 10:14 那轮是「移除『企业信用信息』口径（gsxt_credit）」，17:37 那轮是「认证默认口令拒绝启动」，
> 18:22 这轮是「统一品牌图标」。八次都卡在同一个坑，所以这段流程别省。
> 前端资源同理：`web-dist` 必须是**同一次** `pnpm build` 的产物。

## 7. 本机构建环境坑（与包体积无关，但会卡住打包/安装）

1. **cargo 镜像 `rsproxy.cn` 在 2026-12-21 19:20 前后整体 502/504**，新加的
   `tauri-plugin-single-instance` 等 crate 拉不下来。本次用**临时**的
   `apps/desktop/src-tauri/.cargo/config.toml` 把源替换到清华索引（其 `dl` 指向可用的
   `static.crates.io`），**构建完成后已删除、不提交**。crate 已进本机缓存，后续构建不需要它。
2. **Tauri 的 NSIS 工具链默认从 GitHub 下载**（`nsis-3.13.zip`，2.3MB），本次下载在 ~1MB 处卡死
   并超时。解决办法：本机已装 NSIS 3.13（`C:\Program Files (x86)\NSIS`），把它复制到 Tauri 期待
   的缓存路径即可跳过下载：

   ```powershell
   $dst = "$env:LOCALAPPDATA\tauri\NSIS-3.13"
   Copy-Item 'C:\Program Files (x86)\NSIS' $dst -Recurse -Force
   ```

   注意目录名是 `NSIS-3.13`（不是 `NSIS\nsis-3.13`），否则 Tauri 仍会去下载。

3. **Windows PowerShell 5.1 的 `Set-Content -Encoding utf8` 会写 UTF-8 BOM**。批量改文件时
   把 BOM 带进了 58 个文本文件（含 `pyproject.toml`），后果是 `pip install -e .` 直接报
   `Invalid statement (at line 1, column 1)` —— 安装包和源码安装**同时**失败。
   批量写文件请用无 BOM 的写法，或改完跑一遍检查：

   ```powershell
   # 写：显式不带 BOM
   [System.IO.File]::WriteAllText($p, $text, (New-Object System.Text.UTF8Encoding($false)))

   # 查：列出所有带 BOM 的源码/配置文件（应为空）
   Get-ChildItem src, tests -Recurse -Include *.py, *.toml, *.md | ForEach-Object {
     $b = [System.IO.File]::ReadAllBytes($_.FullName)
     if ($b.Length -ge 3 -and $b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF) { $_.FullName }
   }
   ```

   注意：这类问题 **pytest 是发现不了的**（Python 3 允许源码带 BOM），只有真正走
   `pip install` / 打包才会炸——所以每次出包前跑一次上面那段检查比等 CI 报错便宜。

4. **`setup.exe` 自身的图标不会自动跟着 `bundle.icon` 走**。Tauri 的 NSIS 分包器只有在
   `bundle.windows.nsis.installerIcon` 显式给值时，才会把该 `.ico` 写进生成的
   `installer.nsi`（`!define INSTALLERICON "…"`）；否则是 `!define INSTALLERICON ""`，
   makensis 回落到 **NSIS 自带的默认图标**——用户在资源管理器里看到的就是那个通用的
   安装器图标，而 exe 内部的品牌图标是对的。**这是 18:22 那轮实测抓到的**：
   `[System.Drawing.Icon]::ExtractAssociatedIcon(setup.exe)` 取出来的中心像素偏绿、
   与 brand 图 `mean|d|=61.6`；补上 `"installerIcon": "icons/icon.ico"` 后降到 16.7
   （与 `qualiquery-desktop.exe` 同一量级）。

   ```jsonc
   "windows": { "nsis": { "installerIcon": "icons/icon.ico" } }
   ```

   顺带说明：`UNINSTALLERICON` 仍然是空——卸载器用的是 NSIS 默认图标。控制面板里卸载项
   显示的是应用名与发布者，不受影响，所以没为它单独加配置。

---

## 8. 还想要更小的话（下一步，按性价比）

已经达标，以下是继续压的空间：

| 手段 | 预计还能省 | 代价 |
| --- | ---: | --- |
| **sidecar 从 onefile 改 onedir + 交给 NSIS 压** | 3–6 MB | PyInstaller onefile 的 zlib 只有 ~40% 压缩率；onerdir 后 raw DLL 由 **solid LZMA** 压，通常再省 25–35%。但 Tauri `externalBin` 只接单个文件，需改成 `resources` + Rust 里从资源目录 spawn |
| 用 Nuitka 替 PyInstaller | 不确定 | 冷启动更好，体积通常与 PyInstaller 相当或略小，改造成本高 |
| 剥 `libcrypto` 里用不到的算法 | 1–2 MB | 需自行编译 OpenSSL，风险高，不建议 |
| 网页资源再瘦（路由级 code-split） | 0.2–0.4 MB | 前端工程活，与打包无关 |

**当前剩余大件**（sidecar 内，原始字节）：OpenSSL `libcrypto`+`libssl` 8.10MB、`python311.dll` 5.89MB、
`pydantic_core` 5.50MB、`curl-impersonate` 3.86MB、`sqlite3.dll` 3.19MB、PIL 2.94MB。
这些全是「真在用」的运行时，除非换 runtime 策略否则压不动。

## 9. 发布校验与「能不能复现同一 SHA」

当前 v0.1.1 发布附件（唯一权威值，以文件实测为准）：

```
QualiQuery_0.1.1_x64-setup.exe
27,378,268 B / 26.11 MiB
SHA256  E8804C7252F2CC8E38AB6635EA58D66B9EA0185F769FD24CF2175DD251D52138
```

历史 v0.1.0 附件（已公开，不覆盖）：

```
QualiQuery_0.1.0_x64-setup.exe
26,814,417 B / 25.57 MiB
SHA256  5897FD65E88AEB137E1BE71B89CB1BCBCAFC7759FF5BD21F0D9047E73DC5E375
```

```powershell
Get-FileHash .\QualiQuery_0.1.0_x64-setup.exe -Algorithm SHA256   # 对照上面的值
```

## 10. v0.1.1 增量：自动更新与重新打包实测（2026-12-23）

- 版本 0.1.0 → **0.1.1**；新增 `tauri-plugin-updater 2.14.1`、`tauri-plugin-process 2.4.0`，
  `bundle.createUpdaterArtifacts = true`；Tauri 壳 6,729,216 B（0.1.0 为 4,988,928 B），
  sidecar `qualiquery-server.exe` 24,952,801 B，NSIS 安装包 **27,378,268 B / 26.11 MiB**
  （比 v0.1.0 的 26,814,417 B 多 563,851 B / +2.1%，增量来自 updater 插件与前端更新页）。
- `SHA256SUMS.txt` = `E8804C7252F2CC8E38AB6635EA58D66B9EA0185F769FD24CF2175DD251D52138  QualiQuery_0.1.1_x64-setup.exe`。
- `.exe.sig` 440 字符的 base64 签名已由独立 Ed25519 脚本验证：文件签名 OK、trusted comment OK、
  篡改 1 字节后验证失败（`FILE_SIGNATURE_OK` / `TRUSTED_COMMENT_SIGNATURE_OK` / `TAMPER_REJECTED_OK`）。
- 三个 updater 清单 `dist/update/latest.json`、`latest-ghproxy-net.json`、`latest-gh-proxy-com.json`
  由 `scripts/make-latest-json.py --version 0.1.1` 生成，`sha256` 字段与 `SHA256SUMS.txt` 一致；
  直连/镜像 URL 前缀见 `docs/UPDATE.md` §3–§4。
- **打包后 sidecar 冒烟（2026-12-23 23:08）**：用独立空 `QUALIQUERY_HOME` 启动冻结的
  `target/release/qualiquery-server.exe`，`/api/health` 返回 `{"status":"ok","version":"0.1.1","sources":12}`；
  `/api/config` 的 `profile=desktop`、`editable` 含 `update`，默认
  `{auto_check:true, channel:stable, mirror:auto, endpoint:""}`；`PUT /api/config` 可改
  `auto_check=false, mirror=ghproxy.net` 并回读生效；非法 `mirror=evil.example` 返回 400；`/` 返回 200。
- **踩坑记录**：第一版（19:39 产出的 21,210,488 B sidecar）在新建 `.venv` 后没有带入 OpenSSL
  `libssl-3-x64.dll` / `libcrypto-3-x64.dll`（PyInstaller 日志只有 4 条 "Library not found"），
  启动时报 `ImportError: DLL load failed while importing _ssl`。改为把 conda 环境的
  `DLLs` / `Library\bin` 放进 `PATH` 重建后，sidecar 24,952,801 B，`--help` 与 HTTP 冒烟均通过。
  因此**每次重打 sidecar 后必须跑一次冻结产物的 `/api/health` 或 `--help`**，不能只看 PyInstaller exit 0。
- 未验证仍是同一张清单：干净 Windows VM 的安装/升级/卸载；v0.1.1 首发后下一版的真实
  「旧版 → 新版」 updater 全链路（本版只验证签名与清单，不制造假升级）。

## 11. v0.1.2：PyPI 首发与安装包重建（2026-12-26）

- 版本号 0.1.1 → **0.1.2**（pyproject / `__version__` / server.json / 注册表草稿 / 桌面与 Web 包 / tauri.conf / Cargo）。
- **PyInstaller sidecar 重建**：`dist/qualiquery-server.exe`（同时复制到 `src-tauri/binaries/qualiquery-server-x86_64-pc-windows-msvc.exe` 与 `target/release/`）
  = **25,001,343 B**（0.1.1 为 24,952,801 B，+48,542 B），构建于 2026-12-26 20:54；带上了最新 MCP/DSH 代码与包内 Skill 文件。
  - `pyi-archive_viewer -l` 确认归档含 `qualiquery/skills/qualiquery/SKILL.md`（9,074 B）；`scripts/qualiquery-server.spec` 的 `datas` 已包含它。
  - 仍然**不把 mcp optional extra 打进 sidecar**，桌面安装包不会因此变大；MCP/PyPI 走 `pip install "qualiquery[mcp]==0.1.2"` / `uvx`。
  - **踩坑**：构建前把 conda 的 `DLLs` / `Library\bin` 放进 PATH（同 §10）；重建后必须用独立空 `QUALIQUERY_HOME` 跑 `/api/health`，不能只看 PyInstaller exit 0。
- **NSIS 安装包重打**：`QualiQuery_0.1.2_x64-setup.exe` = **27,427,269 B / 26.16 MiB**（Tauri/NSIS 于 20:57 产出；0.1.1 为 27,378,268 B / 26.11 MiB，+49,001 B）；
  `qualiquery-desktop.exe` = 6,729,216 B；`web-dist` = 1,336,434 B；`SHA256SUMS.txt` 已更新为上面的 SHA256。
  `.exe.sig` = 440 B，独立 Ed25519 验证：文件签名 OK / trusted comment OK / 篡改 1 字节被拒。
- **updater 清单**：`scripts/make-latest-json.py --version 0.1.2` 生成 `latest.json`、`latest-ghproxy-net.json`、`latest-gh-proxy-com.json`；`sha256` 与 `SHA256SUMS.txt` 一致；镜像 URL 前缀指向 `v0.1.2`；用 `pub_date=2026-12-26T13:00:00Z`（发布前文档示例的旧时间不影响安装）。
- **打包后 sidecar 冒烟（2026-12-26）**：独立空 `QUALIQUERY_HOME` 启动 `target/release/qualiquery-server.exe`：
  `/api/health` → `{"status":"ok","version":"0.1.2","sources":12}`；`/api/config` → `profile=desktop`、`editable` 含 `update`，
  默认 `{auto_check:true, channel:stable, mirror:auto, endpoint:""}`；`PUT /api/config` 可改并回读；非法 `mirror` → 400；`/` → 200。
- **测试**：`pytest -q` = **428 passed**（`tests/test_mcp_install.py` 77 项，含 DSH 连接器替换后的新测试）；Ruff 全绿；能力矩阵逐字节一致。
- 发布：PyPI `qualiquery==0.1.2` 上传成功（wheel 240,550 B / sdist 280,346 B；`uvx --from "qualiquery[mcp]==0.1.2" qualiquery mcp-install --list-clients` 已验证）；GitHub Release `v0.1.2` 的资产为同次构建产物。
- **未验证**：干净 Windows VM 安装/卸载；真实的 0.1.1→0.1.2 应用内自动更新；真实 GUI 客户端逐一点击安装按钮；DSH 连接器行写入后需重启 DSH 才现场验证工具列表。

## 12. v0.1.3：桌面安装包内嵌 MCP server / CLI（2026-12-26）

- 版本号 0.1.2 → **0.1.3**（pyproject / `__version__` / server.json / 注册表 server.json / 桌面与 Web 包 / tauri.conf / Cargo.lock）。
- **sidecar 内嵌 mcp extra**：构建前 `uv pip install --python .venv\Scripts\python.exe "mcp>=2,<3"`（mcp-types / pyjwt / jsonschema 等依赖一并进 .venv），重新 PyInstaller：
  `dist/qualiquery-server.exe` = **30,734,883 B**（0.1.2 为 25,001,343 B，**+5,733,540 B**，构建于 21:33）。
  - 冻结产物实测：`qualiquery-server.exe version` → `0.1.3`；`qualiquery-server.exe mcp` 走 stdio 握手 → `initialize_ok`、`tools/list` 5 个只读工具、`serverInfo.version=0.1.3`（独立空 `QUALIQUERY_HOME`，脚本 `.tmp/test_sidecar_mcp.py`，5/5 `readOnlyHint=true`）。
  - `qualiquery-server.exe mcp-install --list-clients --json`、`--scope project --client cursor` 实测：在冻结 exe 中 `_launcher_command()` 因 `sys.frozen` 返回 `[sys.executable, "mcp"]`；写入的 config 是 `command=E:\QualiQuery\dist\qualiquery-server.exe, args=["mcp"]`（安装后就是 `%LOCALAPPDATA%\QualiQuery\qualiquery-server.exe`）。这样桌面安装包本身即可 `qualiquery-server.exe mcp-install --client ...` 或 `... mcp`，不再依赖 PyPI/venv。
  - `scripts/desktop_server.py`：`argv[1]` 不以 `-` 开头时转 `qualiquery.main.main(argv)`；Tauri 壳仍用 `--host 127.0.0.1 --port 17823` 走原 uvicorn 分支。`scripts/qualiquery-server.spec` 仍包含包内 `SKILL.md`（datas）。
  - **踩坑**：在 DSH 工具沙箱里把 `TEMP=C:\Users\Wujiyan\AppData\Local\Temp` 或 `D:\Caches\Temp` 直接跑 PyInstaller onefile 会报 `Could not create temporary directory!`，换到 workspace `.tmp/mei` 就正常；旧 0.1.2 exe 同样表现，说明是沙箱/临时目录环境限制而非本次二进制回归。真实桌面应用（非工具沙箱）按既有路径启动；本机打包 sidecar 冒烟脚本也统一设 `TEMP` 为 `.tmp/mei`。
  - 大小代价：+5.73 MB 来自内嵌 MCP 依赖（`mcp`、`jsonschema` 等），不是又塞了第二份前端；包内 `SKILL.md` 仅 9 KB。
- **NSIS 安装包重打**：`QualiQuery_0.1.3_x64-setup.exe` = **33,036,746 B / 31.51 MiB**（0.1.2 为 27,427,269 B / 26.16 MiB，**+5,609,477 B / +20.5%**），Tauri/NSIS 于 21:39 产出；
  `qualiquery-desktop.exe` = 6,729,216 B；`web-dist` = 1,336,434 B；`SHA256SUMS.txt` 已更新为 `D29A27516039384100015067EF1ED24D7606B15CDCC0A9EE5966DE2BA5B52464`。
  `.exe.sig` 440 B；独立 Ed25519 验证：`FILE_SIGNATURE_OK` / `TRUSTED_COMMENT_SIGNATURE_OK` / `TAMPER_REJECTED_OK`。
- **updater 清单**：`scripts/make-latest-json.py --version 0.1.3 --pub-date 2026-12-26T13:50:00Z` 生成 3 份；`sha256` 与安装包一致；直连/镜像 URL 都指向 `v0.1.3`。
- **打包后 HTTP 冒烟**：独立空 `QUALIQUERY_HOME` 启动新 sidecar：`/api/health` → `{"status":"ok","version":"0.1.3","sources":12}`；`/api/config` 默认/可写/非法 mirror 400；`/` 200。
- **PyPI**：`qualiquery==0.1.3` 已上传（wheel 240,677 B / sdist 280,455 B，`upload.pypi.org` exit 0；JSON API 200；README 带 `mcp-name` 标记）。
- **测试**：`pytest -q` = 428 passed；Ruff All checks passed；能力矩阵逐字节一致；`desktop_server` 分支/启动器改动由冻结产物手工验收（未新增单元测试，测试数不改）。
- **MCP Registry**：`publish-mcp-registry.yml` workflow 51957397831 success；`mcp-publisher` 报告 `Successfully published`；Registry API `status=active / isLatest=true`。
- **仍待做**：真实 Windows 客户端 0.1.2 → 0.1.3 的应用内自动更新实测；干净 VM 安装/卸载；DSH 连接器行在本机 DSH 重启后的加载诊断（见发行前验收记录）。

## 13. v0.1.4：DSH 连接器 `insert:` 包装修复（2026-12-26）

- 版本号 0.1.3 → **0.1.4**。
- **真 bug**：0.1.3 的 `mcp-install --client dsh` 把连接器行作为**顶层普通 `- id: mcp-server-qualiquery`** 追加到 `cordis.patch.yml`。DSH Loader 把直接顶层项当作对已有 row 的 override；不存在的 row 被忽略。重启后 `plugin_manager list_plugins`（总 280 项）与 `Config.listConfigs` 都找不到 `mcp-server-qualiquery`；`mcpManager` 服务虽 active，但没有 qualiquery 子进程/工具。
- **修复**（对照 DSH 0.3.0-rc.5 `ConfigEditor.insert` 源码）：新 row 必须写成顶层 `insert:` patch 项：
  ```yaml
  - insert:
    - id: mcp-server-qualiquery
      name: '@deepseek-ai/dsh-mcp-manager/server'
      config: { serverName: qualiquery, transport: stdio, ... }
  ```
  - 新安装/追加写入独立 `insert:` 项；更新只改该 inner row（或重排该顶层 insert item），保留共享 insert 列表里的其它 rows 及其它顶层块/注释；legacy direct 顶层行在下次安装时迁移为 insert；卸载支持两种位置并只移除我们的行；多处匹配报错不写。
  - 迁移真实 profile 后，**DSH 配置 watcher 热加载**（无需重启）：`Config.listConfigs(name="@deepseek-ai/dsh-mcp-manager/server")` → `id: include:mcp-server-qualiquery`、`patchId: mcp-server-qualiquery`、`status: schema`；DSH 后续系统提醒中实际出现 MCP server `qualiquery`（5 个 `quali_*` 工具）与官方工具说明。这验证了 DSH 连接器方案可行。
  - 测试：`tests/test_mcp_install.py` **86 项**（新增共享 insert 更新/卸载、legacy 迁移/卸载、多处匹配拒绝等），全量 **437 passed**；Ruff 全绿。
- **重建**：sidecar `30,738,464 B`（0.1.3 30,734,883，+3,581 B）；NSIS `QualiQuery_0.1.4_x64-setup.exe` = **33,041,276 B / 31.51 MiB**（+4,530 B），SHA256 `C5259D628657B4E70B4B09EA01F96040D28434F37BCA78811D7F811C4F9FBFE2`，22:39 产出；`.exe.sig` 440 B，独立验签三通过（`FILE_SIGNATURE_OK` / `TRUSTED_COMMENT_SIGNATURE_OK` / `TAMPER_REJECTED_OK`）；updater 三清单 `--version 0.1.4 --pub-date 2026-12-26T14:45:00Z`。
- **sidecar 冒烟**：`version=0.1.4`；HTTP `/api/health` → `version=0.1.4, sources=12`，`/api/config` 冒烟通过。版本完整性。
- **PyPI 0.1.4**：wheel 241,497 B / sdist 283,042 B，上传 exit 0。
- **真实更新实测（部分）**：将已发布的 0.1.2 NSIS 安装到测试目录 `E:\QualiQuery\.tmp\real-update-test`（该环境 DSH 工具子进程无法写默认 C: 用户目录；安装用 `\D=E:\...` 并写入 HKCU Uninstall 记录模拟已安装），执行已发布的 0.1.3 安装包 `QualiQuery_0.1.3_x64-setup.exe /S /UPDATE`：返回 0；`qualiquery-server.exe` 由 25,001,343 B 更新为 30,734,883 B，`qualiquery-desktop.exe` 时间戳变为 0.1.3 构建时间，`uninstall.exe` 更新；即 **NSIS 替换阶段真实成功**。未完成：应用 UI 的「检查→下载→验签→安装→自动重启」全链路（本机在自动化工具会话/Explorer/计划任务下启动任何 QualiQuery 桌面 exe（含 0.1.0 备份、0.1.3 目标构建）均 Tauri setup `Failed to setup app: 拒绝访问 (os error 5)`；SmartScreen 弹「无法验证发布者」；无 Authenticode 证书）。因此不能宣称 0.1.4 的端到端自动更新已由客户端 UI 验证。
- 文档修正：`docs/MCP.md` 的 DSH YAML 示例改为 `insert:` 包装并注明直接顶层行会被忽略；`release-readiness.md`/Release notes 记录上述结果与未完成项。

> ⚠️ **不要承诺「重新构建能得到同一个 SHA256」。** 实测同一棵树连续两次 PyInstaller
> onefile 出包，字节就不同（24,952,278 / 24,953,180；加 `PYTHONHASHSEED=0` 后尺寸稳定在
> 24,952,703，但两次的 SHA 仍不一致）。原因至少有两处：模块集合按哈希顺序进入 PYZ、
> 以及 CArchive/zip 里携带的文件时间戳。Tauri/NSIS 那一段同理不保证逐字节复现。
>
> 结论：**SHA256 只对「这一个附件」有效**，用于下载者校验完整性；想做成可复现构建
> （reproducible build）需要单独治理：固定 `PYTHONHASHSEED`、统一文件 mtime（`SOURCE_DATE_EPOCH`
> 那套）、把 onefile 换成 onedir 后自建 ZIP。那是独立课题，不在本次范围。
