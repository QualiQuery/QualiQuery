# 开发者视角评审：QualiQuery

> 评审人设定：常年刷 GitHub Trending、写 Go/Python、讨厌营销腔、对「又一个爬虫项目」默认警惕。
> 评审时间：2026-12-21 22:48 – 2026-12-22 03:30（Asia/Shanghai）。仓库 `E:\QualiQuery`，服务 `127.0.0.1:8000`。
> 方法：读门面文档 → 真跑 README 的命令 → 打接口验证 → 量 git 体积。**未改任何代码。**
> **评审基线**：开评时 HEAD 为 `596dff9`（28 commits），收尾时 HEAD 已到 `5fae2bf`（35 commits）——期间仓库补了 CI / Docker / 英文 README / CHANGELOG，我已在最终 HEAD 上重新验证关键结论（测试 340 passed、`GET /api/entity` 仍 500、`.git` 398 MB）。

## 结论

**会 star。**
一句话理由：这类「聚合政府公开数据」的项目我通常直接划走，但这个项目肯把自己失败的实验写出来（增值电信验证码 OCR 实测 0/69）、肯把每个源的健康度暴露成 `ok_rate`（gsxt 0/13 也照放），还有 340 个测试 7.8 秒跑完——这三件事装不出来。

- **clone**：会，但看到 `.git` 有 398 MB（历史里塞过 PyInstaller 产物）会犹豫三秒；如果主页有 CI 绿徽章，我会立刻 clone。
- **issue**：会提 2 个，见「务必改」第 1、2 条。不会提「能不能加 XX 省」——那是 roadmap 的事。

---

## 1. 前 10 秒：能判断，但顺序是错的

**好的部分**：标题下面第 3–4 行（标题 + 副标题）就写清了产物形态——「输入一家企业的名字，输出一张带时间戳和证据链的资质矩阵」。这句话比 90% 同类项目的 opener 强。

**问题**：真正该在第一屏的两句话，分别在第 61 行和第 77 行。

- L61：`它不生产数据，它只把公开数据变得能查、能比、能留档。` ← 全文最好的一句，压在第二屏。
- L77 `## 为什么需要它` 的三条摩擦（记域名 / 每站表单不一样 / 验证码永远在最前面）——最能让人共鸣的段落，在第 77 行。

而现在第 3 屏之前塞的是：MCP 配置 JSON（L16-36）→ 一键全查（L38-42）→ 4 行 WARNING 免责声明（L44-46）。**新读者第一眼看到的是免责声明**，这是很重的「我可能被告」气味，会让人先怀疑而不是先理解。

另一个硬伤：**全文没有一句「给谁用」**。只有「给 AI 用」（MCP）和「推荐小白」（Windows 安装）。做合规/尽调/BD 的人不在文里，投资人和安全工程师也不在。

### 可以删的废话（逐条给理由）

| 位置 | 内容 | 为什么是废话 |
| --- | --- | --- |
| L12 | `status-design-stage` 徽章 | 和 340 tests、13 个适配器、已出 25.5 MB 安装包直接冲突。要么删，要么改 `alpha`。 |
| L9 | `FastAPI-0.1x` | `0.1x` 不是版本号，是占位符。徽章是给机器读的。 |
| L121-125 | `## 主题`（石青 `#2C6E8F` / 铜 `#BF8A45`） | 设计 token 放 DESIGN.md §9.5 就够；README 里占 5 行，只服务作者自己。 |
| L168-171 | `#### Windows 安装包`（托盘、开机自启细节） | 产品细节该在 Release notes；首屏读者只关心「双击能不能用」。 |
| L202-213 | `### 自己打安装包（Tauri）`（WiX / pnpm tauri build 细节） | 这是贡献者文档，放在 README 主路径上把「安装」拉长到 60 行。 |
| L284 | `pytest tests/adapters/test_example_gov.py` | 这个路径不存在（`tests/` 下是 `test_<source>.py`，没有 `adapters/` 子目录）。照着敲必报 `file or directory not found`。 |
| L320 | `docs/adapter-guide.md（Phase 1 补齐）` | 这个文件 8 KB 已经写完了，括号里的「待补」是旧标签。 |

### 应该提到最前

1. 一句「给谁用」（合规/尽调/BD 的批量核验 + 接 AI agent）；
2. L61 那句定位；
3. 一个能验证的硬数字（`340 passed`、单条 ICP 实测 4.06 s、9 机构 / 22 口径 / 21 可用）；
4. 一张真实结果图或 demo.gif（现在 demo.gif 在 L158，太靠后）。

---

## 2. 可信度信号：真的地方很真，假的地方也很假

### 成立（我实测过的）

- **测试**：`pytest -q` → **`340 passed in 7.83s`**（最终 HEAD 复测；开评时 337）；21 个测试文件 + 23 个 fixture 文件；`test_customs_credit.py::test_lookup_does_not_touch_network` 这种断言说明作者知道测试不该打政府站。
- **Design doc**：`docs/DESIGN.md` 58 KB，ADR-lite 表每条决策带「可逆性」列，风险登记册带「触发信号」列，§18 专门写「为什么增值电信验证码保持人工一次」并给出 0/69 的 OCR 失败数据。这不是装饰性文档。
- **数据来源与边界**：`docs/research/sources-recon.md` 对每条源标「验证过 / 未验证（仅搜索片段）」，并记录本机出口 IP 被 521/412/403 拦下的实测状态码。同类项目里最像工程记录的侦察文档。
- **运行时诚实**：`/api/sources` 直接把 `ok_rate` 摊开——gsxt 0/13（0.0，被 WAF 挡）、vatsc 4/47（8.5%，要人工码）、nmpa 6/16（37.5%）。想骗 star 的项目不会把 0% 摆在接口里。
- **CI（评审期间刚补）**：`.github/workflows/ci.yml` 三个 job——backend（py3.11/3.12 windows-latest 跑 `pytest -q`）、frontend（`pnpm build`）、docs-consistency（重算 `capability_matrix.py` 并与 `docs/CAPABILITY.md` diff）。**docs-consistency 这个设计很对**，正是防「文档和代码漂移」的正确做法。

### 自说自话（同一件事现在有四个版本，README 自己和自己打架）

| 事实 | README | 其他权威来源 | 我实测 |
| --- | --- | --- | --- |
| 部门数 | `8/8 部门`（L98）；L130 alt 文案还写「8 个机构卡片」、L236 注释「8 个机构」 | CHANGELOG：`9 家机构`；`/api/institutions`：9 个 | 9 |
| 口径 | `20/20 个查询口径可用`（L98） | CAPABILITY：`21/22 可用`；**README 自己 L217：`21 个口径可用`**；CHANGELOG：21 可用 | 22 个口径 / 21 可用 |
| 数据源 | `22/22 条官方数据渠道`（L98） | CAPABILITY：`22/23 可用`；**README L217：`23 个数据源`**；CHANGELOG：23 个 | 22 条渠道（API 口径）+ 1 个未接入占位 |
| 适配器 | `12 个适配器`（L98） | `adapters/` 下 13 个包；`qualiquery sources` 13 行 | 13 |
| 测试 | 没有任何测试数量或 CI 提及 | CHANGELOG / release-readiness：`340 passed` | 340，7.83s |
| 状态 | `design-stage` 徽章 | git log 已在出 25.52 MiB 安装包；release-readiness 已验收 | P0 已跑通并出包 |

最扎心的两点：

1. **L93 刚说「矩阵由 `scripts/capability_matrix.py` 从适配器声明里生成，所以不会和代码不一致」**，然后 L98 手写的那串数字就与生成的 `CAPABILITY.md` 不一致；L104-117 的能力表还漏了「知识产权 / 专利公布公告」这一整行已接入口径。
2. **同一个文件 L98 与 L217 数字不同**：L98 说 20/20 口径、22/22 渠道、12 适配器；L217 说 22 口径 / 23 数据源 / 21 可用。CI 里那个 docs-consistency job 检查的是 CAPABILITY.md，**没检查 README**，所以这个洞正好漏过去了。

其余可信度缺口：

- **CI 有了，但只有 `pytest`**：dev extras 里的 `ruff` / `mypy` 没进 CI，覆盖率仍然是 0（没有 `pytest-cov`、没有门槛、没有数字）。「有 CI」和「有质量门」是两件事。
- **benchmark**：没有。但 `/api/sources` 里已经有每个源的 `ok_rate` 和 `last_ok`，只差导出成一张表——0 成本的加分项没做。
- **DESIGN 头部**：`状态：Draft v0.1（设计阶段，未经实现验证）`，最后更新 `2026-12-19`（**最终 HEAD 仍是这句**）；而 README 已经在讲 22 口径、git log 已经在出安装包。D3 还写着「**不做 PyInstaller 全量打包**」，与 `docs/PACKAGING.md` 和 25.52 MiB 的 setup.exe 直接相反，且没有 `Superseded` 标记。

---

## 3. 可复现性：我按 README 真跑了，5 分钟内能起来，但照抄文档会撞两个坑

环境：Windows；`E:\ProgramData\Miniconda3\envs\qualiquery\python.exe`；Node 22 + pnpm 11.13.1；服务已在 8000 跑着。

### 能过的

1. `pip install -e .` → `Successfully installed qualiquery-0.1.0`，**13.8 秒**。附带一条 stderr：

   ```text
   WARNING: The script qualiquery.exe is installed in 'E:\ProgramData\Miniconda3\envs\qualiquery\Scripts' which is not on PATH.
   ```

   也就是说 `qualiquery serve` 在没 `conda activate` 的 shell 里直接 `command not found`。README 没提这个坑。
2. `python -m qualiquery.main version` → `0.1.0`；`sources` → 13 行源清单（管道输出是 GBK，见 §4）。
3. 干净 home 启动（模拟新克隆）：`QUALIQUERY_HOME=<tmp>` + `serve --port 8011` → **约 8 秒**后 `/api/health` 返回 `{"status":"ok","version":"0.1.0","sources":13}`，并自动生成 `config.yml` + `qualiquery.db`。**这条路径是通的。**
4. 真实查询：`POST /api/quick/miit/icp_web {"value":"baidu.com"}` → 缓存命中 0.1 s；`POST /api/query` + `mode=force_refresh` → `202` → 轮询 `/api/jobs/<id>` → `state=done`，**4059 ms**，真实记录 `京ICP证030173号` / 北京百度网讯科技有限公司。**ICP 链路是真的能跑。**
5. 最终 HEAD 的 `pytest -q`：**340 passed in 7.83s**。

### 撞坑

**坑 1（严重）：`GET /api/entity?value=...` 默认 `format=json` 直接 500（最终 HEAD 仍复现）。**

```text
596dff9:  GET /api/entity?value=baidu.com            -> HTTP 500, 18.9s
596dff9:  GET /api/entity?value=baidu.com&format=md  -> 200, 18.6s, 7004B
5fae2bf:  GET /api/entity?value=baidu.com            -> HTTP 500, 46.2s
5fae2bf:  GET /api/entity?value=baidu.com&format=md  -> 200, 25.3s, 13971B
```

根因在 `src/qualiquery/api/routes_entity.py:36`：装饰器声明了 `response_class=PlainTextResponse`，而 `format != "md"` 时函数 `return result`（dict）。Starlette 的 `PlainTextResponse` 只接受 str/bytes，于是几十秒白跑一次全量查询后 500。
这是**最贵的那种 bug**：先花 19–46 秒打十来个政府站，再报错，用户拿不到任何东西，源站还多挨一轮请求。仓库里没有任何测试覆盖 `GET /api/entity`（`grep '"/api/entity' tests/*.py` 为空）。

**坑 2（静默错）：README L298 的 `curl localhost:8000/api/entities/91440300708461136T` 返回 200 和空数组。**

```text
GET /api/entities/91440300708461136T   -> 200, records: [], missing_categories: 17
GET /api/entities/n_79a12352634d1a15   -> 200, 6603 字节, 9 条记录
```

`/api/entities/{key}` 是**已落库证据**的视图，key 是 `n_<hash>`（名称/域名的稳定哈希）或 USCC；库里现在只有 `n_*` 键。README 拿一个 USCC 举例、又不说明「这个接口只读已存证据、不发起查询」，照抄的人会得出「这项目查不出东西」的结论——**比报错更致命**。

**坑 3（小）：`qualiquery serve` 在本机直接抛 traceback。**

```text
RuntimeError: 拒绝以未启用认证的配置绑定公网地址。请先设置 auth.enable=true 并配置强密码，
或仅在临时演示环境显式设置 QUALIQUERY_ALLOW_INSECURE_PUBLIC=1。
```

这条安全设计我给满分（见加分项），但呈现方式是裸 traceback + exit 1；本机 `config.yml` 是 `0.0.0.0:9999`，README 从没提 `config.yml` 是可选的、也没说要 `cp config.example.yml config.yml`。

**坑 4（文档）**：`pytest tests/adapters/test_example_gov.py` 路径不存在；`serve --port` 这类救急参数（我在 8000 被占时用的）没写进 README；README 的 API 示例两个都不可用（见坑 1/2）。

**结论**：Windows + 已装好 conda/Node 的机器，5 分钟能跑通（13.8 s 装 + 8 s 起）；但**照 README 的 API 示例走一遍会连撞两个坑**，其中一个还是静默返回空数据。

---

## 4. 工程味道

### 懂行的地方（这些别改坏）

1. **适配器契约**（`adapters/base.py`）两条铁律写进 docstring：适配器不抢 HTTP 客户端、不写文件、不抢 stdout；「没有的字段就留 `None`……不要用字符串相似度硬凑一条记录出来」。这是踩过坑的人写的。
2. **枚举化的领域语言**：`Capability`（HTTP / BROWSER / MANUAL_ONCE）、`Channel`（INDEX / LOOKUP）、`LicenseStatus`（含 `NOT_LISTED`）。「未命中」和「查询失败」在类型层面就分开了。
3. **错误分类**：`TransportError` 下 `SourceBlocked` / `SourceUnavailable` / `ParseError` / `CaptchaRequired`，一路透到 `/api/sources` 的 `last_error: "blocked: ..."`，issue 模板第一段就要 `error.kind`。**契约、日志、工单三处闭合**，这是本项目最 professional 的一处。
4. **证据层**：`observed_at` + `adapter_version` + `confidence` + `/api/observations/{id}` + 导出带来源水印。「不做数据贩卖，刻意让数据不好转卖」——设计意图落到字段上了。
5. **配置安全**：`validate_runtime_security` 拒绝「无认证 + 绑公网」，默认只绑 127.0.0.1（见坑 3）。
6. **重依赖 optional**：`xlsx` / `browser` / `mcp` / `desktop` 全拆 extras，注释写了理由（「桌面安装包每多一个纯 Python 依赖都要多背一份体积」）。
7. **文档从代码生成**：`scripts/capability_matrix.py`、`scripts/field_coverage.py`；`docs/CAPABILITY.md` 首行「勿手改」，CI 里还有一致性检查。
8. **提交习惯**：35 个 commit 大多是 conventional commits（`fix(vatsc): 验证码长度修正为 7 位`），中文 subject 清楚。
9. **`.gitignore` 细到 `*.db-journal`**，并且真的把 `data/`、`config.yml`、`apps/web/dist/` 挡在外面——DB 和构建产物都没进版本库。
10. **Dockerfile 的注释是懂行的**：多阶段构建、pnpm 固定在 9（注释解释了 pnpm 10 会拦 esbuild 的 build script）、`PIP_INDEX_URL` 可覆盖并写了国内镜像实测原因（75s ReadTimeout / 清华 403）。这不是抄来的模板。

### 业余味儿

1. **版本号三处手写**：`pyproject.toml:7`、`src/qualiquery/__init__.py:3`、`server.json:3` 都是 `0.1.0`。0.x 项目最怕三处不同步。
2. **`uv.lock` 455 KB 摆着，说明书里全是 `pip`**：README / CONTRIBUTING / CI 一次没提 `uv`。要么在 CI 用 `uv sync`，要么删掉 lock——现在它是「我听说 uv 很潮」的证据。
3. **`py.typed` 声明了但没有这个文件**（`pyproject.toml:45` + `src/qualiquery/` 下无 `py.typed`）。既然没有 CI 跑 mypy，这个声明目前只是自我安慰。
4. **`config.yml.bak` 被提交了**（`git ls-files` 里有），内容与 `config.example.yml` 基本一致、含默认 `admin/admin123`。不是泄密，是噪音；`.gitignore` 也没挡 `*.bak`。
5. **`md_rel.txt` 被提交了**：仓库根目录上一份 145 行的「资质全查：腾讯」Markdown 输出，明显是调试产物。根目录是门面，放这个等于把草稿纸摊在客厅。
6. **`server.json` 的 `homepage` 还是 `https://github.com/OWNER/qualiquery`**：`OWNER` 是模板占位符，MCP 注册表里会直接展示出去。
7. **`.git` 398 MB / 历史 blob 372 MB**：`tmp_dist/a/qualiquery-server.exe`（33.7 MB）、`tmp_build/a/spec_a_numpy/qualiquery-server.pkg`（33.4 MB）等十来个 PyInstaller 产物进过历史。`.gitignore` 后来补了 `/tmp_*/`，历史没清。**别人 clone 你要付 372 MB。**
8. **全仓 117 个 PNG**（`docs/research/shots/` 44 个、`docs/screenshots/` 62 个），`docs/research/shots/` 里还有第三方站点登录页截图（`ip-cc-register-login.png`）。侦察证据留档我理解，但这些不该跟仓库一起被 clone。
9. **Windows 编码纪律缺席**：`qualiquery sources` 重定向到文件是 GBK（`Get-Content` 默认解码就乱码，`PYTHONIOENCODING=utf-8` 才正常）；`scripts/*.ps1|bat` 里没有一处 `PYTHONUTF8` / `chcp 65001`。CI 里倒是给 pytest 设了 `PYTHONIOENCODING: utf-8`——只修了 CI，没修本地。
10. **无 tag**：CHANGELOG 已经写了 `[0.1.0] — 2026-12-22`，但 `git tag` 是空的。发布记录和发布动作没对上。

---

## 5. 会不会被骂：已经挡住八成，剩下两成会被挂在评论区

**已经提前挡住的（做得好）：**

- L44-46 WARNING + L310-318 `## 合规与边界`：只走公开入口、默认频控（单域名并发 1）、默认缓存、不做数据贩卖、不接第三方打码平台。
- L322-327 `## 发布前的诚实边界`：观测结论 ≠ 永久安全；快照源标注观测时间；未认证只能绑本机。
- SECURITY.md 写了「认证默认关闭是个人本机场景」「分享 SQLite 前请脱敏」。
- `README.en.md` 有 `Not a legal opinion`——英文版反而比中文版多一句免责，中文版该补。

**还挡不住的（按危险程度）：**

1. **「名称哈希聚合 ≠ 同一家企业」没写进中文 README。** 代码注释（`core/normalize.py:37`）和 DESIGN R7 都承认了，README 一个字没有。资质查询最容易被起诉/被喷的就是张冠李戴——两家同名公司被合成一个主体。**这是我认为唯一必须写进 README 的合规信息。**
2. **炫技式描述**：L106「缺口滑块（程序化，~20ms）」、L111「云盾已过、行为验证不过」、L258「`captcha/` 求解层：缺口滑块 · 点选坐标 · 字符 OCR · 行为轨迹」。在中文技术社区这会被读成「教人绕政务站验证码」。建议中性化：删掉 ms 数，改成「可程序化求解 / 仅实测某一层可通过，行为验证不尝试」。
3. **没有 robots.txt / 服务条款的自查声明**，也没有「源站明确反对即下线该适配器」的退出条款。加两行就能挡掉一半质问。
4. **中文版没有「非官方数据、不构成法律意见」这句话。**「不提供任何实名绕过」有了，法律免责没有。
5. **国际读者**：README.en.md 已经补了（+1），但它比中文版少内容、徽章也不一致（英文版有 `MCP-ready` / `installer`，中文版没有）。

---

## 6. 该补而没补（优先级）

| P | 项 | 状态 | 建议 | 成本 |
| --- | --- | --- | --- | --- |
| **P0** | CI | ✅ 已补（3 个 job，含 docs-consistency） | 把 `ruff check` 与 `pytest-cov` 也加进去，README 挂 CI 徽章 | 30 分钟 |
| **P0** | 数字单一来源 | 🟡 半套（CAPABILITY.md 有 CI 校验，README 没有） | README 删掉手写数字，只链 CAPABILITY/CHANGELOG；或 CI 加一条「README 不得出现 8/8、20/20、22/22、12 个适配器」 | 1 小时 |
| **P1** | 修 `GET /api/entity` 500 | ❌ 仍在（HEAD 复现 46.2s） | 见「务必改 1」 | 20 分钟 |
| **P1** | `.git` 瘦身 | ❌ 398 MB / 372 MB 历史 | `git filter-repo` 摘掉 `tmp_dist/`、`tmp_build/`、`tmp_pilcheck` | 1 小时 |
| **P1** | 覆盖率 | ❌ 0 | `pytest-cov` + CI 门槛 60% + badge | 1 小时 |
| **P1** | Release/tag | 🟡 CHANGELOG 有、tag 没有 | 打 `v0.1.0` tag + Release notes（挂安装包 SHA256） | 1 小时 |
| **P2** | benchmark | ❌ 无，但数据已有 | 把 `/api/sources` 的 ok_rate + 实测延迟导出 `docs/BENCHMARK.md` | 2 小时 |
| **P2** | 英文 README 对齐 | 🟡 有但滞后 | 与中文版同结构；至少同步徽章与数字 | 1 小时 |
| **P3** | issue 模板收口 | ❌ 只有 bug/source | 补 `.github/ISSUE_TEMPLATE/config.yml`（关空白 issue、引导 Discussions） | 10 分钟 |
| **P3** | uv | ❌ 有 lock 无说明书 | CI 改用 `uv sync`，README 加 `uv run` 一行 | 30 分钟 |

Docker、英文 README、CHANGELOG、release notes 主体**已经补了**（评审期间补的，见加分项），别重复劳动。

---

## 务必改（否则我会在评论里指出）

1. **修 `GET /api/entity` 的 JSON 路径 500。**
   `routes_entity.py` 去掉装饰器上的 `response_class=PlainTextResponse`，改成显式返回：`format == "md"` 时 `return PlainTextResponse(...)`，否则 `return JSONResponse(result)`。加一个 `tests/test_entity_route.py`，用已有的 `httpx.ASGITransport` 模式（参考 `test_desktop_origin.py`）断言默认 format 返回 200 且是 dict。**这是几十秒白跑一次的 bug，优先级高于任何文档。**
2. **把 README 的数字换成生成数据，并删掉「不会不一致」这句话的自证。**
   L98 整段替换成两行：`9 个部门 / 22 个查询口径（21 可用）/ 23 个数据源，其中全自动 20、实时 18；详见 docs/CAPABILITY.md 与 CHANGELOG`。同时清掉 L130 alt、L133「1 / 8 家机构」、L148「14 个灰色占位」、L236「8 个机构」这些旧数字。`release-readiness.md` 已更新为 340，保留。徽章 `status-design-stage` → `tests-340 passed`（或直接挂 CI badge）。
3. **清历史，别让 clone 变成 372 MB。**
   `git filter-repo --path tmp_dist --path tmp_build --path tmp_pilcheck --invert-paths`。当前仓库还没有 remote、也没有 tag，**在第一次 push 之前重写是零成本**；一旦推送过就要 force-push 并通知已 clone 的人。`.gitignore` 里已经有 `/tmp_*/`，但历史不会自己消失。顺手删 `config.yml.bak` 与根目录 `md_rel.txt`，并加 `*.bak`。
4. **修正 README 的 API 示例（现在两个都不可用）。**
   改成可复制的三个：

   ```bash
   curl -X POST localhost:8000/api/entity -H 'content-type: application/json' -d '{"value":"baidu.com"}'
   curl "localhost:8000/api/entity?value=baidu.com&format=md" -o report.md
   # 已落库证据：key 是 n_<hash> 或 USCC，先查过才有数据
   curl localhost:8000/api/entities/n_79a12352634d1a15
   ```

   并在正文写明 `/api/entities/{key}` 是「只读已存证据、不发起查询」。
5. **让 DESIGN 与现状对齐（否则 ADR 变成负债）。**
   头部改成 `状态：Implemented v0.1 / 更新：2026-12-22`；D3 那行加 `Superseded：改为 PyInstaller onefile sidecar（见 PACKAGING.md）`；风险登记册 R1 的「进 CI」现在已经兑现，把措辞改成实际状态。`docs/adapter-guide.md（Phase 1 补齐）` 的括号删掉。`release-readiness.md` 里「专业尽调评审未交付」那行也顺手删掉或改成评审结果。
6. **修文档里的死路径与死参数。**
   `pytest tests/adapters/test_example_gov.py` → `tests/test_example_gov.py`（并按 CONTRIBUTING 的四类断言写）；README 补 `qualiquery serve --port 8000`（8000 被占时唯一的活路）；补一句 `config.yml` 可选、需要就 `cp config.example.yml config.yml`。
7. **把 CI 的质量门补齐。**
   `ci.yml` 的 backend job 加 `ruff check src tests`；`pytest --cov=qualiquery --cov-fail-under=60`；README 徽章区加 CI badge。dev extras 里已经声明了 ruff/mypy，CI 不跑等于白装。
8. **补一句中文 README 没有、但会被起诉的边界。**
   在 `## 发布前的诚实边界` 加：

   > 主体聚合按 **USCC 优先、否则按名称哈希**。名称哈希只保证「同一种写法聚合到一起」，**不保证「同一家企业」**——同名公司可能被拆成两个主体，也可能被你人工合并。资质结论请以官方证照原件为准，本项目不构成法律意见。

---

## 加分项（已经做得好的，别改坏）

1. **错误分类契约**：`SourceBlocked` / `SourceUnavailable` / `ParseError` / `CaptchaRequired` → API `last_error` → issue 模板要 `error.kind`。三处闭合，罕见。
2. **诚实到自曝**：DESIGN §18 把 OCR 尝试的 0/69 写出来；`/api/sources` 把 gsxt 的 `ok_rate: 0.0` 摆在接口里；README 明写「云盾能过、行为验证过不了」。**这是这个项目最值钱的东西。**
3. **侦察文档的证据分级**：`sources-recon.md` 每条源标「验证过 / 未验证（仅搜索片段）」，还记录本机出口 IP 被 521/412/403 的具体状态码。这比十篇 README 都有说服力。
4. **安全默认值**：未启用认证时拒绝绑公网（我实测撞上了这条，报错信息还给了逃生舱 `QUALIQUERY_ALLOW_INSECURE_PUBLIC=1`）。
5. **适配器「宁缺勿猜」**：无语义相似度硬凑、无字段留 `None`、名称匹配只在候选排序里用。这条原则写进 docstring 了。
6. **测试纪律**：340 个用例 7.83 秒、fixture 回放、有「不碰网络」的显式断言。
7. **CI 的 docs-consistency job**：重算能力矩阵再 diff，思路正确，是「文档不会骗人」的唯一可靠办法。
8. **Dockerfile 不是模板货**：pnpm 9 的 build-script 坑、`PIP_INDEX_URL` 国内镜像实测，都写在注释里。
9. **CHANGELOG 写得像样**：Keep a Changelog 格式，每条修复带数字（「130ms → 15ms」「1.6s → 52ms」「2,483 条标为已注销」）。
10. **`/` 兜底页**：前端没 build 时返回「前端产物尚未构建，请 `pnpm --dir apps/web dev`」——不是白屏，是说明书。
11. **门面工程**：issue 模板（bug / source）+ PR 模板 + desktop-release 工作流 + Tauri 2 壳 + `server.json`——同龄项目里很少见。

---

## README 首屏重写（前 8 行，可直接替换 L1-61）

> 标题占 1 行，下面正好 8 行正文（段间空行不计），整块可直接替换原 L1-61。原第 50 行「这是什么」、第 61 行定位句、第 77 行「为什么需要它」全部压缩进第 2–3 行；WARNING 与合规边界下沉到文末。用 bullet 是为了让 8 行在 Markdown 里各自成段、不糊成一坨。

```markdown
# QualiQuery — 国内资质证照的一站式聚合层
- **是什么**：输入**公司名 / 域名 / 统一社会信用代码 / APP 名**，一次并发查完工信部 ICP、公安备案、网信办算法与生成式 AI 备案、增值电信、食品与器械、海关、文旅/广电、专利，输出带**观测时间 + 来源平台 + 原始响应指纹**的资质矩阵，可导出 Markdown 留档。
- **给谁用**：做合规/尽调的、做 BD 批量核验的、以及把这些查询接进 AI agent 的。它不生产数据，只把政府公开信息变得**能查、能比、能留档**。
- **现状**：9 个机构 / 22 个查询口径（21 可用）/ 23 个数据源；全自动 20、实时 18；`340 passed in 7.83s`；13 个适配器——矩阵由代码生成，见 [docs/CAPABILITY.md](docs/CAPABILITY.md)。
- **唯一的人工环节**：企业信用信息（极验点选）与增值电信许可（7 位字符码），界面明写「需要人输一次」，不假装能自动；OCR 试过，0/69。
- **30 秒跑起来**（Python 3.11+）：`pip install -e . && qualiquery serve` → http://127.0.0.1:8000（API 文档 `/docs`）。
- **接 AI**：`qualiquery mcp` 挂到 Claude Desktop / Cursor / Cline，问「北京百度网讯科技有限公司有什么资质」（配置见 [docs/MCP.md](docs/MCP.md)）。
- **边界**：只走公开查询入口、默认频控与缓存、不做数据贩卖；企业信用与增值电信需要人工一次，详见文末「合规与边界」。
```

替换逻辑：第 1 行给身份，第 2 行给「是什么 + 覆盖什么」，第 3 行给「给谁用」，第 4 行给可验证的硬数字，第 5 行给诚实边界（主动暴露弱点比藏起来强），第 6 行给一条能跑的命令，第 7 行给 2026 年最容易被转发的 MCP 入口，第 8 行把免责声明压成一句边界、完整版留文末。

---

## 附：本轮实测命令与输出（可复现）

```text
pytest -q (596dff9)                                -> 337 passed in 7.48s
pytest -q (5fae2bf)                                -> 340 passed in 7.83s
python -m qualiquery.main version                  -> 0.1.0
python -m qualiquery.main sources                  -> 13 sources（GBK 管道输出）
pip install -e .                                   -> Successfully installed qualiquery-0.1.0, 13.8s
                                                      WARNING: script qualiquery.exe ... not on PATH
QUALIQUERY_HOME=<tmp> serve --port 8011            -> /api/health 200, ~8s, 自动建 config.yml + db
POST /api/query (mode=force_refresh)               -> 202 -> job done, miit_icp 4059ms, 1 record
GET  /api/entity?value=baidu.com (596dff9)         -> 500 (18.9s)
GET  /api/entity?value=baidu.com (5fae2bf)         -> 500 (46.2s)
GET  /api/entity?value=baidu.com&format=md (5fae2bf) -> 200 (25.3s, 13971B)
GET  /api/entities/91440300708461136T              -> 200, records: []
GET  /api/entities/n_79a12352634d1a15              -> 200, 6603B, 9 records
.git / 历史 blob (5fae2bf)                          -> 398.1 MB / 372.2 MB
```
