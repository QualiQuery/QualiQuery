## 这个 PR 做了什么

<!-- 一句话说清；涉及数据源时写明是哪家、哪个口径 -->

## 类型

- [ ] 新增数据源 / 口径
- [ ] 修复取数或解析
- [ ] 界面 / 交互
- [ ] 打包 / 发布
- [ ] 文档

## 自测

- [ ] `pytest -q` 全绿（当前基线见 README 徽章）
- [ ] 前端改动：`cd apps/web && pnpm build` exit 0
- [ ] 数据源改动：`python scripts/capability_matrix.py` 与 `python scripts/field_coverage.py` 无退化
- [ ] 适配器解析逻辑变更时，`version` 已递增

## 合规确认

- [ ] 只使用公开查询入口，没有绕过登录/鉴权，没有逆签名
- [ ] 过不去的验证码标注为 `MANUAL_ONCE`，没有假装自动

## 截图 / 证据

<!-- 变更前后的截图，或一段脱敏后的响应片段 -->
