# 发行前验收记录

最后更新：2026-12-22 02:35

## 已通过（本机实测）

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 后端测试 | **340 passed** | `pytest -q` |
| 前端生产构建 | exit 0 | `pnpm --dir apps/web build`（vue-tsc + vite） |
| 能力矩阵与代码一致 | ✅ | `scripts/capability_matrix.py` 重算后与 `docs/CAPABILITY.md` 逐行相同（CI 里也会跑） |
| 桌面安装包 | **26,757,894 B / 25.52 MiB** | `apps/desktop/.../bundle/nsis/QualiQuery_0.1.0_x64-setup.exe`，SHA256 `4EAA1AC7…E1914` |
| 打包后 sidecar | `/api/entity` 返回 `ok:true`、17 口径、`related` 字段齐全 | `docs/PACKAGING.md` §6 |
| Docker 镜像 | 构建成功，容器内 `/api/health` 2.7ms、`/api/entity` 13.0s 返回 71 条 | `docs/screenshots/docker-entity2.png` |
| MCP stdio | `tools/list` 返回 5 个工具；stdout 无非协议帧 | `tests/test_mcp.py` + 手工冒烟 |
| 一键全查 | 腾讯 85 条 / 16 口径 / 19-20s；baidu.com 经 ICP 反推主办单位 | `docs/screenshots/entity/real-03-result.png` |
| 打印视图 | 白底、隐藏侧栏、表格不跨页 | `docs/screenshots/entity/print-view.png` |

## 外部评审

| 评审 | 结论 | 已处理 |
| --- | --- | --- |
| 小白用户（`docs/reviews/novice.md`） | 「只有领导点名查某张证时会用」 | 4 条 P0 已修：`skipped` 区块、口径计数统一、非精确匹配标注与分组、打印/PDF；零结果态已重做 |
| AI 应用开发者（`docs/reviews/mcp-dx.md`） | 「修完 6 条就接」 | 已修：entity 剥离 payload（90KB→46KB）、`include_records`、`pairs` 别名、batch 三分类；文档与 `server.json` 待同步 |
| 专业尽调用户 | **未交付**（代理超时无产出） | 其关注点以 `docs/DESIGN.md` §19/§21 的覆盖边界说明部分覆盖，但缺一份独立专业评审 |
| 开源开发者 | **未交付**（代理超时无产出） | README/CI/LICENSE/模板已按常见标准补齐，但缺独立视角确认 |

## 未完成 / 风险

1. **安装包未在干净 Windows 虚拟机上做过安装 → 升级 → 卸载验收**。本机只验证了产物与打包后 sidecar 的行为。
2. **专业与开发者两份外部评审缺失**，发布前最好补上（尤其"会不会被喷"的三点：爬公开站、数据准确性、合规）。
3. **软著口径未接入**（源站维护中）；**增值电信**需人工过码，聚合中默认跳过。企业信用信息口径已按用户要求移除。
4. **源站随时可能改版**：一次真实请求只是冒烟，不代表 SLA。发布后 72 小时要盯「某口径查不到」类 issue。
5. **Trending 不可控**：仓库只能保证「能被看懂、能装、能跑、边界诚实」，剩下的取决于发布帖与首页响应速度。
