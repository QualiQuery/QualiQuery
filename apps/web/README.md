# QualiQuery · Web

Vue 3 `<script setup>` + TypeScript + Vite + NaiveUI 的单页应用。后端契约见仓库
`docs/DESIGN.md` §8；本目录只放前端，构建产物 `dist/` 由 FastAPI `StaticFiles`
托管（单端口部署），开发期 `/api` 由 Vite 代理到本地后端。

## 运行

```bash
pnpm --dir apps/web install

# 接真后端（默认代理 http://127.0.0.1:8000）
pnpm --dir apps/web dev

# 没有后端也能看界面：全部接口走 src/mock 假数据
VITE_USE_MOCK=1 pnpm --dir apps/web dev

# 类型检查 + 构建
pnpm --dir apps/web build
```

> pnpm 11 把依赖构建策略放在 `pnpm-workspace.yaml`（`allowBuilds`），
> 只放行 `esbuild`，否则 `pnpm install` 会以 `ERR_PNPM_IGNORED_BUILDS` 非零退出。

环境变量（`.env.example`）：

| 变量 | 说明 |
| --- | --- |
| `VITE_API_BASE` | API 基地址；留空 = 同源（开发代理 / 生产单端口） |
| `VITE_USE_MOCK` | `1` = 全部接口走 `src/mock`（含 SSE 事件回放） |

代理目标可用 `VITE_PROXY_TARGET` 覆盖（默认 `http://127.0.0.1:8000`）。

## 路由

| 路径 | 页面 | 说明 |
| --- | --- | --- |
| `/` | 查询台 | 8 种 ICP 类型 + 自动识别；每源进度卡 + 结果表 + 分页 |
| `/entity/:key` | 主体详情 | 企业信息卡 + 资质矩阵（未接入类别灰色占位） |
| `/jobs` | 任务队列 | 作业列表 + 详情抽屉（per-source 状态/耗时/错误分类/重试） |
| `/sources` | 数据源 | label / categories / 通道 / requires / TTL / caveats / 健康度 |
| `/history` | 查询历史 | 表格 + 原始 payload 抽屉 + 单删/清空 |
| `/settings` | 设置 | 6 组配置动态表单，读 `GET /api/config` 写 `PUT /api/config` |
| `/login` | 登录 | 未启用认证时直接放行 |

## 目录

```
src/
├─ api/        types.ts（契约类型）client.ts（fetch 封装）sse.ts（事件流）index.ts（端点）
├─ components/ SourceProgressCard / LicenseMatrix / ResultTable / EvidenceDrawer
│              JobDetailDrawer / CategoryTag / JsonBlock / EmptyState / PageHeader / LogConsole
├─ layouts/    DefaultLayout（n-layout + 可折叠 n-menu + 顶栏）
├─ mock/       fixtures（种子）engine（作业/SSE 回放）index（接口分发）
├─ pages/      7 个路由页面
├─ router/     路由表 + 登录守卫 + 401 跳转
├─ stores/     auth / jobs（作业列表与 SSE，切页不中断）/ sources / theme
├─ styles/     设计令牌 CSS + NaiveUI 主题覆盖
└─ utils/      category（类别映射唯一来源）/ icp / detect / datetime / format / errors
```

## 给未来多源留的位置

1. **类别映射唯一来源**：`utils/category.ts` 一处维护 15 个类别的中文名/颜色/顺序；
   矩阵行、标签、结果表都从 `categoryMeta()` 取，加类别只改这一处。
2. **「未接入」由源声明推导**：矩阵的三种行状态（有记录 / 无记录 / 未接入）中，
   「未接入」= 没有被任何源 `categories` 覆盖，接入新源后占位自动消失。
3. **原始字段用可选扩展而非改契约**：`LicenseRecordWithRaw = LicenseRecord & IcpRawFields`，
   新源只需加一个同形状的 RawFields 接口，结果表/证据抽屉不用动。
