# 更新日志

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)；版本号语义参考 SemVer。

## [0.1.0] — 2026-12-22

首个可发布版本。**9 家机构 / 22 个查询口径 / 23 个数据源**，其中 21 个口径可用
（20 个全自动、18 个实时）；`pytest -q` 340 passed。

### 新增

- **一键全查**：`POST /api/entity`，输入公司名 / 域名 / 统一社会信用代码，聚合所有适用口径；
  域名会先经 ICP 备案反推主办单位。`format=md` 直接产出可交付的 Markdown 报告
  （本地时间、备注列、`本次未查询` 与 `未取到` 分列、非精确匹配逐条标注）。
- **批量一键全查**：`POST /api/entity/batch` 提交后台任务（最多 50 个主体，顺序执行不轰炸源站），
  `GET /api/entity/batch/{id}` 轮询；每个实体各自留历史。
- **证据链**：一键全查为每个有记录的口径写 `Observation`（原始 payload gzip + sha256），
  报告里带「来源 URL / 抓取时间 / 状态依据」；`/api/entity` 返回 `observation_ids`。
- **跨渠道冲突检测**：同一证号在不同渠道状态不一致时列进 `summary.conflicts` 与报告专节。
- **MCP server**：`quali_entity` / `quali_query` / `quali_batch` / `quali_institutions` / `quali_sources`，
  stdio 与 streamable-http 双传输；给模型的输出会剥离原始 `payload`（单次约 46KB，`include_records=false` 时 7.8KB）。
  全部工具带 `readOnlyHint` 等 annotations；`quali_query` / `quali_batch` 支持 `timeout_ms` 预算。
- **Docker 部署**：多阶段构建，`docker compose up -d` 即用；镜像 268MB，前端已内嵌。
- **桌面端**：托盘常驻、关闭到托盘、开机自启（`--minimized`）、单实例聚焦；
  desktop profile 下隐藏 host/port/web_ui，PUT 不写回。
- **知识产权口径**：国家知识产权局「专利公布公告」实时检索（免验证码）。
- **按类别的结果表**：列定义由后端 `/api/schema` 提供，支持按渠道变体、码值中文化、
  全空列自动隐藏、`wrap` 列禁止截断。

### 主要修复

- **状态诚实化（专业尽调评审的核心问题）**：`LicenseDraft.status` 默认由 `VALID` 改为 `None`，
  新增 `status_basis`（`source` / `expiry` / `hit`）。ICP 备案与药监列表不再默认「有效」——
  它们既没有有效期，源站也不返回状态。报告与概览把「有依据的有效」与「仅命中」分开计数。
- `GET /api/entity` 默认 `format=json` 曾返回 500（`response_class=PlainTextResponse` 无法序列化 dict，
  且要跑完十几个源才报错），已修并加回归测试。
- 一键全查现在写入查询历史（`type=entity`，返回 `history_id`）；新增跨渠道状态冲突检测。
- `_mark_related` 误报：只读 `scope` 导致「主办单位明明写着主体」也被标成非精确匹配，已按各源字段修正。
- `icp_black`（违法违规查询）此前恒 0 条：上游只回单个对象、不分页，解析已修正。
- 索引查询 130ms → 15ms：为 `index_entries` 增加 `(source_id, license_no_normalized)`
  与 `(source_id, entity_name_norm)` 复合索引，并改成两段式检索（等值优先、未命中才 LIKE）。
- `/api/index/stats` 1.6s → 52ms：由 ORM 全表加载改 `GROUP BY`。
- 增值电信发放名单不再硬编码「有效」，改为按名单分节判定（含「注销」的 2,483 条标为已注销）。
- 空输入不再返回英文 `string_too_short`，改为结构化中文错误。
- `/api/config` 的 `profile` 字段此前恒为 `server`（`active_profile` 是模块级函数）。

### 性能与体积

- Windows 安装包 **46.79 MB → 25.50 MB**（`setup.exe` 26,739,788 B）。主要来源：移除 numpy
  （求解器改纯 PIL，差分等价验证 100 例 0 失配）、排 PIL 无用编解码器、排除 openpyxl 与
  uvicorn 加速件、Tauri release profile（lto/strip/opt-level=s）。账本见 `docs/PACKAGING.md`。

### 已知限制

- **增值电信实时查询**需要人工输 7 位验证码（该码真人也难；累计 OCR 0/69）。
- **软件著作权**：中国版权保护中心公告查询整站维护中，口径保留但标记未接入。
- **覆盖不均**：发放名单只含部级发证；广电名录只含在京中央单位；食品经营只覆盖重庆主体；
  海关/广电为索引快照，需 `qualiquery index` 增量刷新。
- `uvx` 分发未提供。

[0.1.0]: https://github.com/OWNER/qualiquery/releases/tag/v0.1.0
