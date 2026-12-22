/**
 * 机构目录：`GET /api/institutions`。
 *
 * 「速查」入口的导航结构完全由这个接口驱动：
 * 后端加一个机构 / 一个口径，前端不需要改代码（未接入的自动显示成灰卡）。
 */
import { http } from './client'
import type { InstitutionListResponse } from './types'

export const institutionsApi = {
  list: () => http.get<InstitutionListResponse>('/api/institutions', { timeoutMs: 15_000 }),
}
