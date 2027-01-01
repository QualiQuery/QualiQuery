import { http } from '@/api'
import type { EntityLookupResponse, EntitySkippedItem, HistoryItem, TargetKind } from '@/api/types'

export function hasSnapshot(item: HistoryItem): boolean {
  return item.type === 'entity' && (item.payload as { has_snapshot?: boolean } | null)?.has_snapshot === true
}

// 固定样本仅用于预览查询计划。用户正在输入的内容不会出现在 URL 和访问日志里。
const PREVIEW_SAMPLES: Record<TargetKind, string> = {
  entity_name: '示例科技有限公司',
  domain: 'demo.example',
  uscc: '910000000000000000',
  license_no: '京ICP备00000000号',
  app_name: 'Demo App',
}

export interface EntityPlan {
  kind: TargetKind
  categories?: Record<string, string>
  tasks?: { institution: string; channel: string; source: string }[]
  planned: number
  requires_resolution: boolean
  skipped: EntitySkippedItem[]
}

export const entityApi = {
  plan: (kind: TargetKind, categories: string[]) => {
    const params = new URLSearchParams({ value: PREVIEW_SAMPLES[kind] })
    for (const category of categories) params.append('categories', category)
    return http.get<EntityPlan>(`/api/entity/plan?${params}`, { timeoutMs: 5000 })
  },
  // 同一个响应返回结构化记录和 Markdown，导出无需再次请求上游。
  lookup: (value: string, categories: string[]) =>
    http.post<EntityLookupResponse>('/api/entity', {
      value, format: 'md', categories: categories.length ? categories : undefined,
    }, { timeoutMs: 180_000 }),
  comparisons: (id: string | number) =>
    http.get<{ items: Pick<HistoryItem, 'id' | 'created_at' | 'result_count'>[] }>(
      `/api/entity/history/${encodeURIComponent(String(id))}/comparisons`,
    ),
  snapshot: (id: string | number) =>
    http.get<EntityLookupResponse>(`/api/entity/history/${encodeURIComponent(String(id))}`),
  evidence: (id: string | number, channel: string, index: number) =>
    http.get<{ payload: Record<string, unknown>; observation_id: string; channel_sha256: string }>(
      `/api/entity/history/${encodeURIComponent(String(id))}/evidence/${encodeURIComponent(channel)}/${index}`,
    ),
}
