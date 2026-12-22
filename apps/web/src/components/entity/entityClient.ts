/**
 * 「一键全查」的两个端点封装。
 *
 * 为什么不在 `src/api/index.ts`：本轮改动范围里 `src/api/` 只允许动 `types.ts`，
 * 端点封装就近放在这里。形状与 index.ts 里的其它 `*Api` 对象一致，
 * 权限放开后整块平移过去即可，页面不用改。
 */
import { http } from '@/api'
import type { EntityLookupResponse } from '@/api/types'

export const entityApi = {
  /**
   * `POST /api/entity`：一次请求等到全量聚合结果。
   *
   * 超时给到 3 分钟：后端是并行打口径，但只要有一个慢源（药监局那类瑞数站点
   * 单次就要十几秒），默认 30s 会直接把整份结果掐掉。
   */
  lookup: (value: string) =>
    http.post<EntityLookupResponse>('/api/entity', { value, format: 'json' }, { timeoutMs: 180_000 }),

  /**
   * `GET /api/entity?...&format=md`：返回 `text/markdown` 原文。
   *
   * 客户端的 `request()` 在 JSON.parse 失败时原样返回文本，所以这里直接声明 string。
   */
  markdown: (value: string) =>
    http.get<string>('/api/entity', { query: { value, format: 'md' }, timeoutMs: 60_000 }),
}
