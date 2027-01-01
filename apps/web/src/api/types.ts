/**
 * QualiQuery 前端 API 契约类型。
 *
 * 这个文件是前端与后端的唯一契约来源：
 * - 只增不改：新增数据源/类别时，优先在既有泛型结构里扩展（例如 LicenseRecord 的 raw 扩展字段）；
 * - 可选字段一律标注 `| null`（后端未取到时给 null，而不是省略）；
 * - 路径与字段名与本文件严格一致，不做前端自有命名。
 */

/* ------------------------------------------------------------------ */
/* 1. 认证                                                             */
/* ------------------------------------------------------------------ */

export interface AuthUser {
  username: string
}

export interface LoginRequest {
  username: string
  password: string
}

export interface LoginResponse {
  token: string
  user: AuthUser
}

export interface LogoutResponse {
  ok: true
}

/** `GET /api/auth/me`：未启用认证时 `enabled=false`，前端直接放行。 */
export interface MeResponse {
  enabled: boolean
  user: AuthUser | null
}

/* ------------------------------------------------------------------ */
/* 2. 数据源                                                           */
/* ------------------------------------------------------------------ */

/** 双通道模型：index = 批次名单全量落库；lookup = 单条实时查询。 */
export type SourceChannel = 'index' | 'lookup'

export interface SourceHealth {
  /** 成功率 0~1 */
  ok_rate: number
  last_ok: string | null
  last_error: string | null
  total: number
}

export interface Source {
  id: string
  label: string
  categories: string[]
  channel: SourceChannel
  /** 该源依赖的前置条件，如 proxy / captcha:slider_gap / login */
  requires: string[]
  ttl_days: number
  caveats: string[]
  health: SourceHealth
  /** 该源的验证码种类（none = 无人值守可自动跑）；老后端可能没有这个字段 */
  captcha?: string | null
  /** 归一化后能认的目标种类（uscc / entity_name / license_no …）；老后端可能没有 */
  target_kinds?: string[]
}

export interface SourceListResponse {
  items: Source[]
}

/* ------------------------------------------------------------------ */
/* 3. 查询 / 作业                                                      */
/* ------------------------------------------------------------------ */

/** ICP 类型：8 种查询入口（网站 / APP / 小程序 / 快应用 × 正常 / 违法违规）。 */
export type IcpType = 'web' | 'app' | 'mapp' | 'kapp' | 'bweb' | 'bapp' | 'bmapp' | 'bkapp'

/** 查询目标归一化后的类别。 */
export type TargetKind = 'domain' | 'entity_name' | 'uscc' | 'license_no' | 'app_name'

export type QueryMode = 'cache_only' | 'cache_then_refresh' | 'force_refresh'

export type JobState = 'queued' | 'running' | 'partial' | 'done' | 'failed'

export type PerSourceState = 'queued' | 'running' | 'ok' | 'cached' | 'failed' | 'skipped'

/** 结构化错误分类：前端据此给可操作提示，而不是一句“查询失败”。 */
export type ErrorKind =
  | 'blocked'
  | 'captcha_failed'
  | 'captcha_required'
  | 'timeout'
  | 'parse_error'
  | 'not_found'
  | 'unsupported_target'
  | 'upstream_error'
  | 'unknown'

export interface SourceError {
  kind: ErrorKind
  message: string
}

export interface ResultCoverage {
  outcome?: 'index_empty' | 'snapshot_miss' | 'live_miss' | 'not_listed' | 'failed' | 'hit' | 'partial'
  partial?: boolean
  failed_paths?: string[]
  pagination?: {
    page?: number
    returned?: number
    total?: number | null
    truncated?: boolean
    inconsistent?: boolean
    unknown_total?: boolean
  } | null
  hint?: string | null
  cached?: boolean
}

export interface PerSourceStatus extends ResultCoverage {
  state: PerSourceState
  attempt: number
  /** 耗时（毫秒） */
  ms: number
  records: number
  error: SourceError | null
}

/**
 * ICP 源透传的上游原始字段。
 *
 * 后端规范化后只有 LicenseRecord 的通用字段，但结果表需要展示上游
 * 「域名 / 主办单位 / 性质 / 备案号 / 服务号 / 审核通过日期」。
 * 用可选扩展而不是改写 LicenseRecord：未来接入别的源时，只需给新源
 * 增加一个同形状的 RawFields 接口，表格的通用列不用动。
 */
export interface IcpRawFields {
  domain?: string | null
  unitName?: string | null
  unit_name?: string | null
  natureName?: string | null
  nature_name?: string | null
  mainLicence?: string | null
  main_licence?: string | null
  serviceLicence?: string | null
  service_licence?: string | null
  updateRecordTime?: string | null
  update_record_time?: string | null
  /**
   * 后端可能把上游原始行整体塞在 payload 里（而不是摊平到顶层）。
   * 结果表两种形态都要认——这是「后端字段演进不炸前端」的那一层。
   */
  payload?: Record<string, unknown> | null
}

export interface LicenseRecord {
  snapshot_as_of?: string | null
  stale?: boolean
  license_no_normalized?: string | null
  status_basis?: string | null
  id: string
  /** 资质类别，见 Category（当前实现 ICP 一类，预留 15 类） */
  category: string
  license_no: string | null
  /** 证书范围 / 覆盖对象，如 ICP 的域名或 APP 名称 */
  scope: string | null
  status: string | null
  issued_at: string | null
  expires_at: string | null
  authority: string | null
  source_id: string
  observed_at: string
  /** 证据强度 0~1，规则见 DESIGN §2.2；不做前端打分 */
  confidence: number
  /** 是否来自本地缓存（true 时 observed_at 是上次观测时间） */
  cached: boolean
}

/** 上游检索可能返回其他主体的记录。只有后端确认归属才计入主体已核验。 */
export interface EntityMatchFields {
  related?: boolean | null
  match_kind?: string | null
}

/** 记录 + 源透传原始字段 + 主体匹配标记 + 后端未来可能追加的任意证据字段。 */
export type LicenseRecordWithRaw = LicenseRecord &
  IcpRawFields & {
    [key: string]: unknown
  } & EntityMatchFields

export interface QueryTarget {
  value: string
  kind?: TargetKind
}

export interface QueryOptions {
  icp_type?: IcpType
  pageNum?: number
  pageSize?: number
}

export interface QueryRequest {
  target: QueryTarget
  sources: string[] | 'all'
  mode: QueryMode
  options?: QueryOptions
}

export interface QueryAccepted {
  job_id: string
  resolved_target: {
    kind: string
    normalized: string
  }
  planned_sources: string[]
}

export interface Job {
  id: string
  target: {
    value: string
    kind: string
    /** 后端可能额外给出归一化值与主体 key，前端有则用 */
    normalized?: string
    entity_key?: string
  }
  sources: string[]
  mode: QueryMode
  state: JobState
  created_at: string
  finished_at: string | null
  per_source: Record<string, PerSourceStatus>
  /** 总记录数；列表接口不再传输完整 records。 */
  count?: number
  records: LicenseRecordWithRaw[]
}

export interface JobListQuery {
  limit?: number
  offset?: number
  /** 空串表示不过滤 */
  state?: JobState | ''
}

export interface JobListResponse {
  items: Job[]
  total: number
}

export interface BatchRequest {
  type: IcpType
  keywords: string[]
  pageNum?: number
  pageSize?: number
}

export interface BatchAccepted {
  job_id: string
  /** 后端会同时给出全量作业列表（批量 = 多个作业） */
  job_ids?: string[]
  count?: number
}

/** `POST /api/jobs/{id}/retry`：只重试失败的源，返回新作业 id。 */
export interface JobRetryResponse {
  ok: boolean
  job_id: string
  /** 本次被重试的源 id；空数组表示原作业没有失败源 */
  retried: string[]
}

/* ------------------------------------------------------------------ */
/* 4. SSE 事件负载                                                     */
/* ------------------------------------------------------------------ */

/** `event: source` */
export interface JobSourceEvent extends ResultCoverage {
  source_id: string
  state: PerSourceState
  attempt?: number
  ms?: number
  records?: number
  cached?: boolean
  /** 该源当前用的验证码种类，如 slider_gap */
  captcha?: string
  error?: SourceError | null
}

/** `event: done` */
export interface JobDoneEvent {
  job_id: string
  state: JobState
  failed?: string[]
  reason?: string
}

/** `event: error`（作业级错误，不是 EventSource 传输错误） */
export interface JobErrorEvent {
  job_id?: string
  /** 错误分类；后端新增分类时前端不报错，按 utils/errors 的兜底文案展示 */
  kind?: string
  message: string
}

/* ------------------------------------------------------------------ */
/* 5. ICP 上游透传                                                     */
/* ------------------------------------------------------------------ */

/** 上游 `params.list` 的单项；字段命名沿用 miit 原始风格。 */
export interface IcpUpstreamRow {
  domain?: string
  unitName?: string
  natureName?: string
  mainLicence?: string
  serviceLicence?: string
  updateRecordTime?: string
  [key: string]: unknown
}

export interface IcpUpstreamParams {
  list: IcpUpstreamRow[]
  pages?: number
  pageNum?: number
  pageSize?: number
  total?: number
  lastPage?: number
  nextPage?: number | null
}

export interface IcpUpstreamResponse {
  code: number
  msg?: string
  message?: string
  params?: IcpUpstreamParams
  [key: string]: unknown
}

export interface IcpQueryParams {
  search: string
  pageNum?: number
  pageSize?: number
  /** 指定代理 id；留空走默认出口 */
  proxy?: string
}

/* ------------------------------------------------------------------ */
/* 6. 查询历史                                                         */
/* ------------------------------------------------------------------ */

export interface HistoryItem {
  id: string | number
  type: string
  keyword: string
  result_count: number
  created_at: string
  /** 原始响应，抽屉里直接展示，不做结构假设 */
  payload: unknown
}

export interface HistoryListQuery {
  limit?: number
  offset?: number
  type?: string
}

export interface HistoryListResponse {
  items: HistoryItem[]
  total: number
}

export interface DeleteResponse {
  ok: true
}

export interface ClearHistoryResponse {
  ok: true
  deleted: number
}

/* ------------------------------------------------------------------ */
/* 7. 配置 / 日志                                                      */
/* ------------------------------------------------------------------ */

export type ConfigGroupKey = 'system' | 'captcha' | 'proxy' | 'risk_avoidance' | 'log' | 'auth'

/** 配置值递归类型：表单按运行时类型渲染，后端加字段前端无需改动。 */
export type ConfigValue =
  | string
  | number
  | boolean
  | null
  | ConfigValue[]
  | { [key: string]: ConfigValue }

export type ConfigGroup = { [key: string]: ConfigValue }

export interface ConfigObject {
  system?: ConfigGroup
  captcha?: ConfigGroup
  proxy?: ConfigGroup
  risk_avoidance?: ConfigGroup
  log?: ConfigGroup
  auth?: ConfigGroup
  /** 未来新增分组不需要改前端 */
  [group: string]: ConfigGroup | undefined
}

export interface McpHttpStatus {
  running: boolean
  host: string
  port: number | null
  path: string
  url: string | null
  error: string | null
}

export interface ConfigResponse {
  mcp_http?: McpHttpStatus
  config: ConfigObject
  /** 可编辑字段的点分路径，如 "proxy.enabled"；不在列表里的字段置灰 */
  editable: string[]
}

export interface ConfigUpdateResponse {
  ok: true
  restart_required: boolean
  mcp_http?: McpHttpStatus
}

export interface LogEntry {
  ts: string
  level: string
  msg: string
}

export interface LogsResponse {
  items: LogEntry[]
}

/* ------------------------------------------------------------------ */
/* 8. 主体详情 / 健康检查                                              */
/* ------------------------------------------------------------------ */

export interface EntityInfo {
  key: string
  names: string[]
  uscc: string | null
}

export interface EntityResponse {
  entity: EntityInfo
  records: LicenseRecordWithRaw[]
  /** 命中数据源 id 列表 */
  sources_hit: string[]
  /** 已接入但无记录的类别（负证据）；未接入的类别由前端按源覆盖度判断 */
  missing_categories: string[]
}

export interface HealthResponse {
  status: 'ok'
  version: string
  sources: number
}

/* ------------------------------------------------------------------ */
/* 9. 双入口：机构目录 + 单条速查                                       */
/* ------------------------------------------------------------------ */

/**
 * 一个「数据源」：同一个查询口径可以有多个渠道去打不同源站。
 *
 * 三级信息架构的第三层：部门 → 口径（渠道）→ 数据源。
 * `auto/realtime` 决定标签展示，`note` 是覆盖范围说明（例如「仅重庆主体」）。
 */
export interface QuickSourceSpec {
  id: string
  label: string
  available: boolean
  /** true = 后端可无人值守自动查；false = 需要人工过验证码 */
  auto: boolean
  /** true = 实时回源；false = 本地快照 / 索引 */
  realtime: boolean
  /** 验证码种类：none / img_char / slider_gap / click_word… */
  captcha?: string | null
  /** 覆盖范围说明，直接展示给用户 */
  note?: string | null
}

/**
 * 机构下的一个「查询口径」（渠道）。
 *
 * 一个机构可能有多个口径（网站备案 / APP 备案 / 增值电信许可），
 * 每个口径各自绑定一个后端源，可用性也各自独立：
 * 机构可用不代表每个口径都可用。
 */
export interface InstitutionChannel {
  id: string
  label: string
  /** 一句话说明这个口径查什么 */
  desc: string
  /** 输入框 placeholder：直接告诉用户该填什么 */
  placeholder: string
  /**
   * 该口径背后的默认数据源 id（与 /api/sources 的 Source.id 对齐）。
   * 新契约改用 `sources[]` 表达「一个口径多个源」，这个字段作为老后端的兜底。
   */
  source_id: string
  available: boolean
  /** 已知限制，直接展示给用户（空结果不等于未备案这类） */
  caveats: string[]
  /**
   * 该口径下的候选数据源；后端未升级时为空数组 / undefined，
   * 前端会按 `source_id` 合成一个单源，页面逻辑不用分叉。
   */
  sources?: QuickSourceSpec[]
}

/** 监管机构目录项。`available:false` 表示 roadmap 上还没接。 */
export interface Institution {
  id: string
  label: string
  short: string
  desc: string
  /** 强调色名（lapis / copper / jade…），由前端 theme.ts 映射成具体色值 */
  accent: string
  available: boolean
  channels: InstitutionChannel[]
}

export interface InstitutionListResponse {
  items: Institution[]
}

export interface QuickQueryRequest {
  value: string
  pageNum?: number
  pageSize?: number
  /** auto（默认）= 命中缓存直接返回；force_refresh = 跳过缓存强制回源 */
  mode?: 'auto' | 'force_refresh'
  /**
   * 选中的数据源 id；后端不认识就忽略（兼容老后端，永远走该口径的默认源）。
   * 对应三级架构里「同一口径多个数据源」的那一层。
   */
  source?: string
  /**
   * 验证码会话票据：仅当上一轮返回 `captcha_required` 时，由服务端通过
   * `error.extra.ticket` 下发。带 ticket + code 再发一次同样的请求即可兑换结果。
   */
  ticket?: string
  /** 用户输入的验证码（配合 ticket 使用） */
  code?: string
}

/** 速查接口的错误分类。比作业的 ErrorKind 少「作业级」概念，多一个 unavailable。 */
export type QuickErrorKind =
  | 'blocked'
  | 'captcha_failed'
  /** 该渠道需要人工输入验证码：服务端已保留会话，按 extra.ticket 回填即可 */
  | 'captcha_required'
  | 'timeout'
  | 'parse_error'
  | 'unavailable'
  | 'bad_request'

/**
 * `captcha_required` 时附带的验证码会话信息。
 * 其余 kind 不带 extra，所以字段全为可选，前端按需取用。
 */
export interface QuickErrorExtra {
  /** 会话票据，兑结果时回填；不展示给用户 */
  ticket?: string
  /** 可直接当 <img src> 用的 data URI */
  image?: string
  /** 验证码位数，用于输入框 maxlength */
  length?: number
  /** 一行提示文案（位数 / 大小写 / 有效期） */
  hint?: string
  /** 这张验证码对应的原始查询词 */
  query?: string
  [key: string]: unknown
}

export interface QuickError {
  kind: QuickErrorKind
  message: string
  /** 结构化附加信息；`captcha_required` 时带 ticket / image / length / hint */
  extra?: QuickErrorExtra | null
}

/**
 * `POST /api/quick/{institutionId}/{channelId}`。
 *
 * 同步接口：一次请求等到源站结果，不走作业、不连 SSE。
 * `ok:false` 时 `error` 必有、`records` 为空。
 */
export interface QuickQueryResponse extends ResultCoverage {
  ok: boolean
  /** 端到端耗时（毫秒），含验证码求解 */
  elapsed_ms?: number
  cached?: boolean
  source_id?: string | null
  institution_id?: string
  channel_id?: string
  records?: LicenseRecordWithRaw[]
  /** 可选：上游原始结构（ICP 就是 {code, params:{list:[...]}}） */
  raw?: unknown
  error?: QuickError | null
  /** 分页信息：契约未强制，后端给了就用它算总页数 */
  total?: number | null
  pageNum?: number | null
  pageSize?: number | null
}

/* ------------------------------------------------------------------ */
/* 10. 列定义（GET /api/schema）                                        */
/* ------------------------------------------------------------------ */

/**
 * 一列怎么渲染。**由后端给**，前端不做类别 → 列的硬编码映射：
 * - `wrap: true` 必须换行显示，禁止 ellipsis；
 * - 其余列可截断，但必须带 tooltip 显示完整值；
 * - `enum` 是码值 → 中文（`PERSONALIZED_RECOMMEND` → 个性化推荐）；
 * - `link` 是前缀模板，`"https://beian.cac.gov.cn{value}"` 会拼成可点链接；
 * - `tag: true` 渲染成状态标签（而不是纯文本）。
 */
export interface SchemaColumn {
  /** 取值路径，支持点号：`payload.algName`、`scope`、`license_no` */
  key: string
  label: string
  /** 换行显示（长文本列），等于「禁止截断」 */
  wrap?: boolean
  /** 相对宽度权重（1 / 1.6 / 2）；缺省按 1.2 处理 */
  width?: number
  /** 取不到主 key 时按顺序回退的备选路径（同一类别不同数据源字段名不同） */
  fallback_keys?: string[]
  /** 值是数组：渲染成一行 `、` 连接（过长时随 wrap 换行） */
  array?: boolean
  /** 码值 → 展示文案 */
  enum?: Record<string, string> | null
  /** 链接前缀模板，`{value}` 会被替换成单元格原值 */
  link?: string | null
  /**
   * 链接列的可点文案（缺省「查看公示」）。
   * 值取不到时整格留空：不渲染「—」，也不拼出一个打不开的空链接。
   */
  link_label?: string | null
  /** 渲染成状态标签 */
  tag?: boolean
  /** 次要列（数据源、观测时间）：字号小一点、颜色弱一点 */
  soft?: boolean
  /** 值按 `YYYY-MM-DD HH:mm` 展示（只有日期时不要补 00:00） */
  datetime?: boolean
}

export interface SchemaCategory {
  id?: string
  label: string
  columns: SchemaColumn[]
  /**
   * **类别级**状态码表（`valid` → `备案完成`）。
   *
   * 为什么类别级而不是列级：同一码值在不同监管口径下文案不同——
   * 网信办官方写「备案完成 / 备案注销」，工信部写「有效」。一个词表套所有类别会串台。
   * 优先级：类别 `status_enum` → 列自己的 `enum` → 全局标签（utils/format.statusText）。
   */
  status_enum?: Record<string, string> | null
  /**
   * 同一类别的**字段名变体**：key = 数据源 id（source_id）。
   * 选列规则：先 `variants[record.source_id].columns`，没有再回落到 `columns`。
   */
  variants?: Record<string, { columns: SchemaColumn[] }>
}

/** `GET /api/schema`：按资质类别给出列定义。后端未上线时前端用内置兜底。 */
export interface SchemaResponse {
  categories: Record<string, SchemaCategory>
}

/* ------------------------------------------------------------------ */
/* 11. 一键全查（POST /api/entity）                                     */
/* ------------------------------------------------------------------ */

/**
 * 输入解析结果。
 *
 * 「一键全查」的核心是**先解析、再查全部**：域名先解析出主办单位，
 * 之后拿主体名去并行打各口径。`kind` 复用 TargetKind（domain / entity_name / uscc …）。
 */
export interface EntityResolved {
  kind: TargetKind | string
  /** 归一化后的值（域名会去掉协议头 / 路径） */
  value: string
  /** 解析出的主体名：域名 → 主办单位；其余通常等于输入 */
  entity_name: string | null
  uscc: string | null
  note?: string | null
}

/**
 * 一个「机构 + 口径」的查询结果。
 *
 * 与 QuickQueryResponse 的关键差异：这里是**批量聚合里的一条**，
 * 失败不影响其它口径，所以每个渠道自带 `ok` / `error`，页面按机构分组展示。
 */
export interface EntityChannelResult {
  outcome?: 'index_empty' | 'snapshot_miss' | 'live_miss' | 'not_listed' | 'failed' | 'hit' | 'partial'
  hint?: string | null
  source?: string
  source_url?: string | null
  caveats?: string[]
  partial?: boolean
  pagination?: { returned: number; total?: number | null; truncated?: boolean; inconsistent?: boolean } | null
  institution_id: string
  /** 机构中文名（后端给，前端不按 id 反查） */
  institution: string
  channel_id: string
  /** 口径中文名，如「网站备案」 */
  channel: string
  source_id: string | null
  ok: boolean
  elapsed_ms: number | null
  records_count: number
  records: LicenseRecordWithRaw[]
  error: { kind: string; message: string } | null
}

/**
 * 一条「按设计没有自动查询」的口径（`POST /api/entity` 的 `skipped[]`）。
 *
 * 这些不是失败：后端按设计跳过了它们（只认特定输入类型 / 需要人工过码），
 * 用户想拿到这几项，必须自己去机构速查页查一遍。
 *
 * 注意：后端只给 `institution`（机构**简称**，如「市场监管」）与 `channel`（口径名），
 * **不给 id**；`institution_id` / `channel_id` 只有新后端才会带。
 * 前端按机构目录（`GET /api/institutions`）反查 id，反查不到就不给跳转链接。
 */
export interface EntitySkippedItem {
  /** 机构简称，与 Institution.short 对齐 */
  institution: string
  /** 口径名，与 InstitutionChannel.label 对齐 */
  channel: string
  /** 该口径默认数据源 id */
  source: string | null
  /** 后端给出的跳过原因（人话，可能含 domain / entity_name 这类原始枚举） */
  reason: string
  /** 新后端才会带，有就直接用 */
  institution_id?: string | null
  channel_id?: string | null
}

/**
 * 概览：后端算好的聚合，前端不再二次统计（只做展示口径的兜底）。
 *
 * 口径计数的唯一真源就是这里：
 * - `channels_total` = 本次**实际查询**的口径数（= `channels.length`，不含 `skipped`）；
 * - `channels_ok` = 其中有返回的口径数；
 * - 口径总数 = `channels_total` + `skipped.length`（后端 summary 不含 skipped）。
 */
export interface EntitySummary {
  stale_count?: number
  conflicts?: { category?: string; license_no: string; statuses: string[]; records?: { channel: string; status: string }[] }[]
  valid_by_basis?: { verified: number; unverified: number }
  /** 类别 → 条数，如 {"icp_beian": 3} */
  by_category: Record<string, number>
  total_records: number
  valid_count: number
  revoked_count: number
  /** 状态既不是 valid 也不是 revoked 的条数（老后端可能没有） */
  unknown_count?: number
  /** 「已核查但未列入名单」条数：是否定性结论，不计入 total_records */
  not_listed_count?: number
  /** 主体归属待核的记录数 */
  possibly_unrelated_count?: number
  /** 实际查询的口径数（= channels.length，**不含** skipped） */
  channels_total?: number
  /** 其中源站应答成功的口径数 */
  channels_ok?: number
}

/**
 * `POST /api/entity`。
 *
 * `ok:false` 表示**整次查询**失败（输入无法解析 / 后端不可用）；
 * 单个口径失败走 `channels[].error`，不会把整份结果标成失败。
 */
export interface EntityLookupResponse {
  filtered_categories?: string[]
  markdown?: string
  history_id?: string | number | null
  history_error?: string | null
  ok: boolean
  query: string
  resolved: EntityResolved
  channels: EntityChannelResult[]
  /**
   * 按设计跳过、需要用户手动去查的口径。
   * 老后端没有这个字段（undefined），页面按「没有未查询项」处理。
   */
  skipped?: EntitySkippedItem[]
  summary: EntitySummary
  /** 后端聚合总耗时（毫秒），老后端可能没有 */
  elapsed_ms?: number
  /** 实际拿去查各口径的值（域名查询时是解析出的主办单位），老后端可能没有 */
  query_value?: string
  generated_at: string
}
