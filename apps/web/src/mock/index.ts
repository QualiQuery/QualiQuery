/**
 * Mock 后端入口：`VITE_USE_MOCK=1` 时 src/api/client.ts 动态导入这里。
 * 路径、字段与真后端契约完全一致，因此页面/仓库代码零分支。
 */
import { ApiError, type HttpMethod, type QueryValue } from '@/api/client'
import type {
  ConfigObject,
  ConfigResponse,
  IcpType,
  IcpUpstreamResponse,
  JobListQuery,
  JobState,
  LicenseRecordWithRaw,
  LogEntry,
  QuickQueryRequest,
  QuickQueryResponse,
  QueryRequest,
} from '@/api/types'
import { detectTarget } from '@/utils/detect'

import {
  createBatchJob,
  createJob,
  getJob,
  listJobs,
  retryFailedSources,
  seedJob,
  subscribeJob,
  type JobStreamHandlers,
} from './engine'
import { entityMarkdown, mockEntityLookup } from './entity'
import {
  buildAlgorithmRecords,
  buildCqPermitRecords,
  buildIcpRecords,
  buildVatscBatchRecords,
  hashString,
  MOCK_EDITABLE,
  MOCK_HISTORY,
  MOCK_LOGS,
  MOCK_SOURCES,
  mockConfigSeed,
  mockEntity,
  mockLogLine,
} from './fixtures'
import { MOCK_INSTITUTIONS } from './institutions'
import { mockSchema } from './schema'

export { mockLogLine }

let config: ConfigObject = mockConfigSeed()
let history = [...MOCK_HISTORY]
let logLines: LogEntry[] = [...MOCK_LOGS]

/** 速查缓存：同一 (机构, 口径, 关键词, 页) 第二次直接命中，elapsed_ms=0 */
const quickCache = new Map<string, QuickQueryResponse>()

/* ---------------- 人工验证码（captcha_required）演示 ---------------- */

/** mock 里固定这张图上的字符，谜底写在提示里方便照着输 */
const MOCK_CAPTCHA_TEXT = 'AB12CD7'
let quickCaptchaSeq = 0

/**
 * 造一张 140×23 的 SVG 验证码图（data URI，可直接当 img src）。
 * 用 SVG 而不是外链图片：mock 不该依赖任何静态资源，离线也能看到效果。
 */
function mockCaptchaImage(text: string): string {
  const glyphs = [...text]
    .map(
      (char, index) =>
        `<text x="${13 + index * 20}" y="${17 + (index % 2 === 0 ? 1 : -1)}" ` +
        `transform="rotate(${index % 2 === 0 ? -5 : 6} ${13 + index * 20} 12)">${char}</text>`,
    )
    .join('')
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" width="140" height="23" viewBox="0 0 140 23">` +
    `<rect width="140" height="23" fill="#e9eff2"/>` +
    `<g stroke="#7f97a3" stroke-width="0.6" opacity="0.75">` +
    `<line x1="0" y1="6" x2="140" y2="10"/><line x1="0" y1="18" x2="140" y2="13"/>` +
    `<line x1="0" y1="12" x2="140" y2="19"/></g>` +
    `<g fill="#2b3d4a" font-family="monospace" font-size="16" letter-spacing="1">${glyphs}</g>` +
    `</svg>`
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`
}

seedJob()

const ICP_TYPE_SET = new Set<IcpType>(['web', 'app', 'mapp', 'kapp', 'bweb', 'bapp', 'bmapp', 'bkapp'])

export interface MockRequestOptions {
  query?: Record<string, QueryValue>
  body?: unknown
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function toNumber(value: QueryValue | undefined, fallback: number): number {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) return parsed
  }
  return fallback
}

function toIcpType(value: string): IcpType {
  if (!ICP_TYPE_SET.has(value as IcpType)) {
    throw new ApiError(400, `未知的 ICP 查询类型：${value}`)
  }
  return value as IcpType
}

function readBody<T>(body: unknown): T {
  if (!body || typeof body !== 'object') {
    throw new ApiError(400, '请求体必须是 JSON 对象')
  }
  return body as T
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

function icpUpstream(search: string, pageNum: number, pageSize: number): IcpUpstreamResponse {
  const keyword = search.trim() || 'baidu.com'
  const base = buildIcpRecords(keyword, 'domain')
  const total = 26
  const rows = Array.from({ length: total }, (_, index) => {
    const source = base[index % base.length]
    return {
      domain: index < base.length ? (source.domain ?? keyword) : `${source.domain}-${index + 1}`,
      unitName: source.unitName ?? '',
      natureName: source.natureName ?? '企业',
      mainLicence: source.mainLicence ?? '',
      serviceLicence: `${source.mainLicence ?? ''}-${index + 1}`,
      updateRecordTime: source.updateRecordTime ?? '',
    }
  })
  const pages = Math.max(1, Math.ceil(total / pageSize))
  const start = (pageNum - 1) * pageSize
  const list = rows.slice(start, start + pageSize)
  return {
    code: 200,
    msg: '操作成功',
    params: {
      list,
      pages,
      pageNum,
      pageSize,
      total,
      lastPage: pages,
      nextPage: pageNum < pages ? pageNum + 1 : null,
    },
  }
}

/**
 * 上游原始结构：让速查页的「查看全部字段 → 上游原始响应」有真实形态。
 * ICP 源是 `{code, params:{list:[...]}}`；算法/重庆旁路这类直接回 payload，
 * 这里按记录自身形状还原，不硬套 ICP 的字段名。
 */
function quickRaw(records: LicenseRecordWithRaw[], pageNum: number, pageSize: number) {
  return {
    code: 200,
    msg: '操作成功',
    params: {
      list: records.map((record) =>
        record.payload
          ? { ...record.payload }
          : {
              domain: record.domain,
              unitName: record.unitName,
              natureName: record.natureName,
              mainLicence: record.mainLicence,
              serviceLicence: record.serviceLicence,
              updateRecordTime: record.updateRecordTime,
            },
      ),
      pageNum,
      pageSize,
      total: records.length,
      pages: 1,
      lastPage: 1,
      nextPage: null,
    },
  }
}

/**
 * 速查（同步接口）：
 * - 首次请求 2.6–5.2 秒，跨过 3 秒进度文案的阈值；
 * - 同样的查询第二次返回 cached:true + elapsed_ms:0；
 * - 关键词含 captcha → 走「人工验证码」两段流程（先 captcha_required 出图，带 ticket+code 才出结果）；
 * - 关键词含 blocked/403 → blocked，用来演示失败态。
 */
async function quickQuery(
  institutionId: string,
  channelId: string,
  body: QuickQueryRequest,
): Promise<QuickQueryResponse> {
  const institution = MOCK_INSTITUTIONS.find((item) => item.id === institutionId)
  if (!institution) throw new ApiError(404, `未知机构：${institutionId}`)
  const channel = institution.channels.find((item) => item.id === channelId)
  if (!channel) throw new ApiError(404, `机构 ${institutionId} 没有口径 ${channelId}`)

  const value = String(body.value ?? '').trim()
  if (!value) throw new ApiError(400, '缺少 value')

  /**
   * 三级 IA：请求里的 `source` 决定打哪个源。
   * 后端不认识就忽略（回落口径的默认源）——mock 也照这个语义实现。
   */
  const declaredSources = channel.sources ?? []
  const requested = typeof body.source === 'string' ? body.source.trim() : ''
  const knownSource = declaredSources.find((item) => item.id === requested)
  let sourceId = knownSource?.id ?? channel.source_id

  const base: Pick<
    QuickQueryResponse,
    'institution_id' | 'channel_id' | 'source_id' | 'pageNum' | 'pageSize'
  > = {
    institution_id: institutionId,
    channel_id: channelId,
    source_id: sourceId,
    pageNum: body.pageNum ?? 1,
    pageSize: body.pageSize ?? 10,
  }

  if (!institution.available || !channel.available) {
    return {
      ...base,
      ok: false,
      elapsed_ms: 120,
      cached: false,
      records: [],
      error: { kind: 'unavailable', message: `「${channel.label}」尚未接入数据源` },
    }
  }

  const pageNum = Math.max(1, body.pageNum ?? 1)
  const pageSize = Math.max(1, Math.min(100, body.pageSize ?? 10))
  const cacheKey = `${institutionId}:${channelId}:${sourceId}:${value}:${pageNum}:${pageSize}`
  const hit = quickCache.get(cacheKey)
  if (hit && body.mode !== 'force_refresh') {
    return { ...hit, cached: true, elapsed_ms: 0 }
  }

  const waited = 2600 + (hashString(`${cacheKey}`) % 2600)

  // 人工验证码渠道：第一次给图 + ticket；按图输入验证码后再提交才兑换结果，
  // code 位数不对按契约返回 blocked（ticket 仍然有效，可以同一张图重试）。
  // 触发条件：选中的源本身需要人工过码（vatsc），或关键词带 captcha-demo。
  const wantsCaptcha = sourceId === 'vatsc' || /captcha/i.test(value)
  if (wantsCaptcha) {
    const ticket = typeof body.ticket === 'string' ? body.ticket.trim() : ''
    const code = typeof body.code === 'string' ? body.code.trim() : ''
    // 首查慢（用户要看得到「正在请求源站」），兑换验证码快（让人感觉是在校验）
    await sleep(ticket ? 420 : Math.min(waited, 2200))
    if (!ticket) {
      quickCaptchaSeq += 1
      return {
        ...base,
        ok: false,
        elapsed_ms: Math.min(waited, 2200),
        cached: false,
        records: [],
        error: {
          kind: 'captcha_required',
          message: '需要输入验证码（服务端已保留会话）',
          extra: {
            ticket: `mock-ticket-${quickCaptchaSeq}`,
            image: mockCaptchaImage(MOCK_CAPTCHA_TEXT),
            length: 8,
            hint: '按图输入完整字母/数字并区分大小写；长度以图片为准，3 分钟内有效',
            query: value,
          },
        },
      }
    }
    if (code.length !== MOCK_CAPTCHA_TEXT.length) {
      return {
        ...base,
        ok: false,
        elapsed_ms: 380,
        cached: false,
        records: [],
        error: { kind: 'blocked', message: '验证码未通过，可继续用同一张图重试（ticket 已保留）' },
      }
    }
  } else {
    await sleep(waited)
  }
  if (/blocked|403/i.test(value)) {
    return {
      ...base,
      ok: false,
      elapsed_ms: waited + 180,
      cached: false,
      records: [],
      error: { kind: 'blocked', message: '上游返回 403：当前出口 IP 被风控，需要代理' },
    }
  }

  const detected = detectTarget(value)
  const all = buildRecordsFor(categoryOfChannel(channelId), sourceId, value, detected.kind)
  const start = (pageNum - 1) * pageSize
  const records = all.slice(start, start + pageSize)
  // captcha 兑换分支只睡了几百毫秒，耗时按真实等待报，别把首查的长等待算进去
  const spent = wantsCaptcha ? 420 : waited
  const response: QuickQueryResponse = {
    ...base,
    pageNum,
    pageSize,
    ok: true,
    elapsed_ms: spent + 180,
    cached: false,
    records,
    raw: quickRaw(records, pageNum, pageSize),
    total: all.length,
    error: null,
  }
  quickCache.set(cacheKey, response)
  return response
}

/**
 * 按「类别 + 数据源」造记录：这是 mock 里验证「列定义按 source 选变体」的关键。
 * 真实后端由适配器归一化，mock 这里只负责把不同源的字段名差异如实造出来。
 */
function buildRecordsFor(
  category: string,
  sourceId: string,
  value: string,
  kind: string,
): ReturnType<typeof buildIcpRecords> {
  if (category === 'algorithm' || category === 'deep_synthesis' || category === 'genai' || category === 'blockchain') {
    const records = buildAlgorithmRecords(value)
    // 网信办一次查询会并发打五类列表，返回里本来就可能混类别：
    // mock 特意把最后一条改成深度合成，用来验证「按 category 分组 + 每组用自己的列」
    if (category === 'algorithm' && records.length >= 3) {
      records[2] = { ...records[2], category: 'deep_synthesis' }
    }
    return records
  }
  if (sourceId === 'vatsc_batch') return buildVatscBatchRecords(value)
  if (sourceId === 'cq_credit') return buildCqPermitRecords(value, categoryToCqCategory(category))
  return buildIcpRecords(value, kind).slice(0, 2)
}

/** 重庆旁路返回的资质类别跟口径走（食药/文化等），不能让列定义错位 */
function categoryToCqCategory(category: string): string {
  if (['food_business', 'food_production', 'medical_device_ops', 'culture_operation'].includes(category)) {
    return category
  }
  return 'vatsc'
}

/** 口径 id → 资质类别（真后端由适配器给 category，mock 这里显式映射一份） */
function categoryOfChannel(channelId: string): string {
  const map: Record<string, string> = {
    icp_web: 'icp_beian',
    icp_app: 'icp_beian',
    icp_mapp: 'icp_beian',
    icp_kapp: 'icp_beian',
    icp_black: 'icp_beian',
    vatsc: 'vatsc',
    vatsc_batch: 'vatsc',
    algorithm: 'algorithm',
    deep_synthesis: 'deep_synthesis',
    genai: 'genai',
    blockchain: 'blockchain',
    mps_beian: 'mps_beian',
      food_production: 'food_production',
    food_business: 'food_business',
    medical_device: 'medical_device_ops',
    customs_credit: 'customs_credit',
    customs_declaration: 'customs_declaration',
    culture_operation: 'culture_operation',
    radio_tv: 'radio_tv_production',
  }
  return map[channelId] ?? channelId
}

/** mock 健康度：种子值 + 一点随机抖动，让面板看起来是“活的” */
function liveSources() {
  return MOCK_SOURCES.map((source) => {
    const jitter = (hashString(source.id + new Date().getMinutes()) % 7) / 100
    return {
      ...source,
      health: {
        ...source.health,
        ok_rate: Math.min(0.99, Math.max(0.05, source.health.ok_rate - 0.03 + jitter)),
      },
    }
  })
}

export async function mockRequest<T>(
  method: HttpMethod,
  path: string,
  options: MockRequestOptions = {},
): Promise<T> {
  const [cleanPath] = path.split('?')
  const query = options.query ?? {}
  // 模拟网络延迟：SSE 之外的普通请求 120~320ms
  await sleep(120 + (hashString(`${method}${cleanPath}`) % 200))
  const verb = method.toUpperCase()

  /* ---------------- auth ---------------- */
  if (verb === 'POST' && cleanPath === '/api/auth/login') {
    const body = readBody<{ username?: string; password?: string }>(options.body)
    if (!body.username || !body.password) {
      throw new ApiError(400, '用户名和密码不能为空')
    }
    return {
      token: `mock-token-${Date.now().toString(36)}`,
      user: { username: body.username },
    } as T
  }
  if (verb === 'POST' && cleanPath === '/api/auth/logout') {
    return { ok: true } as T
  }
  if (verb === 'GET' && cleanPath === '/api/auth/me') {
    // mock 默认未启用认证：所有页面无需登录即可查看
    return { enabled: false, user: null } as T
  }

  /* ---------------- sources ---------------- */
  if (verb === 'GET' && cleanPath === '/api/sources') {
    return { items: liveSources() } as T
  }

  /* ---------------- 机构目录（速查入口） ---------------- */
  if (verb === 'GET' && cleanPath === '/api/institutions') {
    return { items: clone(MOCK_INSTITUTIONS) } as T
  }

  /* ---------------- 列定义（按类别 + source 变体） ---------------- */
  if (verb === 'GET' && cleanPath === '/api/schema') {
    return mockSchema() as T
  }

  /* ---------------- 单条速查（同步，不走作业） ---------------- */
  const quickMatch = /^\/api\/quick\/([^/]+)\/([^/]+)$/.exec(cleanPath)
  if (verb === 'POST' && quickMatch) {
    return quickQuery(
      decodeURIComponent(quickMatch[1]),
      decodeURIComponent(quickMatch[2]),
      readBody<QuickQueryRequest>(options.body),
    ) as Promise<T>
  }

  /* ---------------- query / jobs ---------------- */
  if (verb === 'POST' && cleanPath === '/api/query') {
    const body = readBody<QueryRequest>(options.body)
    return createJob(body) as T
  }
  if (verb === 'POST' && cleanPath === '/api/batch') {
    const body = readBody<{ type: IcpType; keywords?: string[] }>(options.body)
    const keywords = body.keywords ?? []
    const created = createBatchJob(body.type, keywords)
    // 真后端为每个关键词建一个作业，这里只展开第一个，但把数量如实报给前端
    return { job_id: created.job_id, job_ids: [created.job_id], count: Math.max(1, keywords.length) } as T
  }
  if (verb === 'GET' && cleanPath === '/api/jobs') {
    const state = typeof query.state === 'string' ? query.state : ''
    const jobQuery: JobListQuery = {
      limit: toNumber(query.limit, 20),
      offset: toNumber(query.offset, 0),
      state: state as JobState | '',
    }
    return listJobs(jobQuery) as T
  }
  const jobMatch = /^\/api\/jobs\/([^/]+)$/.exec(cleanPath)
  if (verb === 'GET' && jobMatch) {
    const job = getJob(decodeURIComponent(jobMatch[1]))
    if (!job) throw new ApiError(404, '作业不存在或已被清理')
    return job as T
  }

  const retryMatch = /^\/api\/jobs\/([^/]+)\/retry$/.exec(cleanPath)
  if (verb === 'POST' && retryMatch) {
    const result = retryFailedSources(decodeURIComponent(retryMatch[1]))
    if (!result) throw new ApiError(404, '作业不存在或已被清理')
    return result as T
  }

  /* ---------------- ICP 透传 ---------------- */
  const icpMatch = /^\/api\/icp\/([^/]+)$/.exec(cleanPath)
  if (icpMatch && (verb === 'GET' || verb === 'POST')) {
    toIcpType(icpMatch[1])
    const params: { search?: string; pageNum?: QueryValue; pageSize?: QueryValue } =
      verb === 'GET'
        ? {
            search: typeof query.search === 'string' ? query.search : '',
            pageNum: query.pageNum,
            pageSize: query.pageSize,
          }
        : readBody<{ search?: string; pageNum?: number; pageSize?: number }>(options.body)
    const search = typeof params.search === 'string' ? params.search : ''
    const pageNum = toNumber(params.pageNum, 1)
    const pageSize = toNumber(params.pageSize, 10)
    return icpUpstream(search, Math.max(1, pageNum), Math.max(1, Math.min(100, pageSize))) as T
  }

  /* ---------------- history ---------------- */
  if (verb === 'GET' && cleanPath === '/api/history') {
    const type = typeof query.type === 'string' ? query.type : ''
    const filtered = type ? history.filter((item) => item.type === type) : history
    const offset = Math.max(0, toNumber(query.offset, 0))
    const limit = Math.max(1, toNumber(query.limit, 20))
    return {
      items: clone(filtered.slice(offset, offset + limit)),
      total: filtered.length,
    } as T
  }
  const historyMatch = /^\/api\/history\/([^/]+)$/.exec(cleanPath)
  if (verb === 'DELETE' && historyMatch) {
    const id = decodeURIComponent(historyMatch[1])
    history = history.filter((item) => item.id !== id)
    return { ok: true } as T
  }
  if (verb === 'DELETE' && cleanPath === '/api/history') {
    const deleted = history.length
    history = []
    return { ok: true, deleted } as T
  }

  /* ---------------- config ---------------- */
  if (verb === 'GET' && cleanPath === '/api/config') {
    const response: ConfigResponse = { config: clone(config), editable: [...MOCK_EDITABLE] }
    return response as T
  }
  if (verb === 'PUT' && cleanPath === '/api/config') {
    const body = readBody<{ config?: ConfigObject }>(options.body)
    if (!body.config || typeof body.config !== 'object') {
      throw new ApiError(400, 'config 字段缺失')
    }
    const next = body.config
    const restartRequired =
      JSON.stringify(next.proxy ?? {}) !== JSON.stringify(config.proxy ?? {}) ||
      JSON.stringify(next.system ?? {}) !== JSON.stringify(config.system ?? {})
    config = clone(next)
    return { ok: true, restart_required: restartRequired } as T
  }

  /* ---------------- logs ---------------- */
  if (verb === 'GET' && cleanPath === '/api/logs/recent') {
    const limit = Math.max(1, toNumber(query.limit, 200))
    return { items: [...logLines].slice(-limit) } as T
  }

  /* ---------------- entities ---------------- */
  const entityMatch = /^\/api\/entities\/([^/]+)$/.exec(cleanPath)
  if (verb === 'GET' && entityMatch) {
    return mockEntity(decodeURIComponent(entityMatch[1])) as T
  }

  /* ---------------- 一键全查（聚合） ---------------- */
  if (cleanPath === '/api/entity' && (verb === 'POST' || verb === 'GET')) {
    const rawInput = verb === 'POST' ? readBody<{ value?: string }>(options.body).value : query.value
    const value = typeof rawInput === 'string' ? rawInput.trim() : ''
    if (!value) throw new ApiError(400, '缺少 value：请输入公司名称 / 域名 / 统一社会信用代码')
    // 聚合要打多个源：给足 1.6–3.0 秒，让「正在并行查询」那一屏真的看得见
    await sleep(1600 + (hashString(value) % 1400))
    const result = mockEntityLookup(value)
    if (verb === 'POST') {
      // 记一条历史：/api/history?type=entity 直接就能复用这次的查询词
      history = [
        {
          id: `h_entity_${Date.now().toString(36)}`,
          type: 'entity',
          keyword: value,
          result_count: result.summary.total_records,
          created_at: result.generated_at,
          payload: result,
        },
        ...history,
      ].slice(0, 60)
      return result as T
    }
    // format=md 走纯文本（真后端是 text/markdown）：客户端解析非 JSON 时原样返回
    if (query.format === 'md') return entityMarkdown(result) as T
    return result as T
  }

  /* ---------------- health ---------------- */
  if (verb === 'GET' && cleanPath === '/api/health') {
    return { status: 'ok', version: '0.1.0-mock', sources: MOCK_SOURCES.length } as T
  }

  throw new ApiError(404, `Mock 模式未实现该接口：${verb} ${cleanPath}`)
}

/** 供 SSE 封装调用：订阅 mock 作业事件，返回取消函数 */
export function mockSubscribeJobEvents(jobId: string, handlers: JobStreamHandlers): () => void {
  logLines = [...logLines, { ts: new Date().toISOString(), level: 'DEBUG', msg: `SSE 订阅 job=${jobId}` }]
  return subscribeJob(jobId, handlers)
}

/** 供无后端时手动验证：在控制台看到 mock 数据规模 */
export const MOCK_SUMMARY = { sources: MOCK_SOURCES.length, configGroups: 6, editable: MOCK_EDITABLE.length }
