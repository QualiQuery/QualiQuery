/**
 * 单条速查：`POST /api/quick/{institutionId}/{channelId}`。
 *
 * 与 `POST /api/query`（异步作业 + SSE）是两条独立的路径：
 * - 速查是同步的，一次请求直接拿 records，适合「查一条就走」；
 * - 重活（批量、多源聚合、断点重试）仍然去工作台。
 *
 * 超时放宽到 120s：源站会现场过验证码，ICP 单次 8~40s 是常态。
 */
import { http } from './client'
import type { QuickQueryRequest, QuickQueryResponse } from './types'

export const quickApi = {
  query: (institutionId: string, channelId: string, body: QuickQueryRequest) =>
    http.post<QuickQueryResponse>(
      `/api/quick/${encodeURIComponent(institutionId)}/${encodeURIComponent(channelId)}`,
      body,
      { timeoutMs: 120_000 },
    ),
}
