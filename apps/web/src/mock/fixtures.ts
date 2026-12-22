/**
 * Mock 数据种子。只在 `VITE_USE_MOCK=1` 时被 src/mock 引入。
 * 目标：无后端也能看清 7 个页面的真实形态（含一个源成功、一个源失败）。
 */
import type {
  ConfigObject,
  HistoryItem,
  LicenseRecordWithRaw,
  LogEntry,
  Source,
} from '@/api/types'

const MINUTE = 60_000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR

export function isoAgo(ms: number): string {
  return new Date(Date.now() - ms).toISOString()
}

export function hashString(value: string): number {
  let hash = 2166136261
  for (let i = 0; i < value.length; i += 1) {
    hash ^= value.charCodeAt(i)
    hash = Math.imul(hash, 16777619)
  }
  return Math.abs(hash)
}

/* ------------------------------------------------------------------ */
/* 数据源                                                              */
/* ------------------------------------------------------------------ */

export const MOCK_SOURCES: Source[] = [
  {
    id: 'miit_icp',
    label: '工信部 · ICP 备案',
    categories: ['icp_beian'],
    channel: 'lookup',
    requires: ['captcha:slider_gap', 'proxy?'],
    captcha: 'slider_gap',
    ttl_days: 7,
    caveats: [
      '省级备案信息可能滞后 1–2 个工作日',
      '仅覆盖网站 / APP / 小程序 / 快应用备案',
      '高峰期需要过滑块验证码，可能触发频率限制',
    ],
    health: {
      ok_rate: 0.92,
      last_ok: isoAgo(6 * MINUTE),
      last_error: '验证码求解失败（attempt 2）',
      total: 184,
    },
  },
  {
    id: 'cac_filing',
    label: '网信办 · 算法与深度合成备案',
    categories: ['algorithm', 'deep_synthesis', 'genai', 'blockchain'],
    channel: 'index',
    requires: [],
    captcha: 'none',
    ttl_days: 30,
    caveats: ['索引源每 24 小时全量刷新一次', '精确检索需 AJ-Captcha 拼图，走索引不触码'],
    health: {
      ok_rate: 0.98,
      last_ok: isoAgo(2 * HOUR + 12 * MINUTE),
      last_error: null,
      total: 42,
    },
  },
  {
    id: 'mps_beian',
    label: '公安部 · 公安联网备案',
    categories: ['mps_beian'],
    channel: 'lookup',
    requires: ['captcha:click_word', 'proxy'],
    captcha: 'click_word',
    ttl_days: 14,
    caveats: ['点选文字验证码需人工过码一次', '接口有频率限制，超出后返回 403'],
    health: {
      ok_rate: 0.41,
      last_ok: isoAgo(5 * HOUR),
      last_error: 'HTTP 403 · 出口 IP 被风控',
      total: 12,
    },
  },
  {
    id: 'vatsc',
    label: '工信部 · 增值电信业务许可',
    categories: ['vatsc'],
    channel: 'lookup',
    requires: ['captcha:click_word'],
    captcha: 'img_char',
    ttl_days: 30,
    caveats: [
      '需要人工输入验证码（服务端保留会话，3 分钟内有效）',
      '支持按许可证号（如 B1.B2-20235609）或企业全称查询',
    ],
    health: {
      ok_rate: 0.83,
      last_ok: isoAgo(40 * MINUTE),
      last_error: null,
      total: 57,
    },
  },
  {
    id: 'vatsc_batch',
    label: '工信部 · 增值电信发放名单',
    categories: ['vatsc'],
    channel: 'index',
    requires: [],
    captcha: 'none',
    ttl_days: 30,
    caveats: ['名单按批次公示，字段是「申请事项 / 名单分节」而不是许可证号'],
    health: { ok_rate: 0.99, last_ok: isoAgo(3 * HOUR), last_error: null, total: 96 },
  },
  {
    id: 'cq_credit',
    label: '重庆信用中国 · 行政许可',
    categories: [
      'vatsc',
      'food_business',
      'food_production',
      'medical_device_ops',
      'culture_operation',
    ],
    channel: 'lookup',
    requires: [],
    captcha: 'none',
    ttl_days: 7,
    caveats: ['仅覆盖在重庆登记的主体（USCC 前 6 位 500xxx），不是全国口径', '必须用统一社会信用代码查'],
    health: { ok_rate: 0.96, last_ok: isoAgo(22 * MINUTE), last_error: null, total: 61 },
  },
  {
    id: 'samr_food',
    label: '市场监管总局 · 食品生产许可',
    categories: ['food_production'],
    channel: 'lookup',
    requires: ['proxy'],
    captcha: 'none',
    ttl_days: 14,
    caveats: ['按省分散公示，覆盖不完整'],
    health: { ok_rate: 0.74, last_ok: isoAgo(90 * MINUTE), last_error: null, total: 33 },
  },
  {
    id: 'nmpa_device',
    label: '国家药监局 · 医疗器械经营备案',
    categories: ['medical_device_ops'],
    channel: 'lookup',
    requires: ['proxy'],
    captcha: 'none',
    ttl_days: 14,
    caveats: ['站点已升级瑞数风控：同一主体可能一会儿 0 条、一会儿被 blocked'],
    health: { ok_rate: 0.52, last_ok: isoAgo(4 * HOUR), last_error: 'HTTP 412 · 瑞数风控拦截', total: 9 },
  },
  {
    id: 'mct_culture',
    label: '文旅部 · 网络文化经营许可',
    categories: ['culture_operation'],
    channel: 'lookup',
    requires: [],
    captcha: 'none',
    ttl_days: 30,
    caveats: ['公示页分省展示，可能缺少部分省份'],
    health: { ok_rate: 0.88, last_ok: isoAgo(2 * HOUR), last_error: null, total: 18 },
  },
  {
    id: 'nrta_radio_tv',
    label: '广电总局 · 节目制作经营许可',
    categories: ['radio_tv_production'],
    channel: 'lookup',
    requires: [],
    captcha: 'none',
    ttl_days: 30,
    caveats: ['仅覆盖持有《广播电视节目制作经营许可证》的机构'],
    health: { ok_rate: 0.9, last_ok: isoAgo(5 * HOUR), last_error: null, total: 21 },
  },
  {
    id: 'customs_credit',
    label: '海关总署 · 企业信用等级',
    categories: ['customs_credit', 'customs_declaration'],
    channel: 'lookup',
    requires: ['proxy'],
    captcha: 'none',
    ttl_days: 30,
    caveats: ['需要海关注册编码或企业全称'],
    health: { ok_rate: 0.81, last_ok: isoAgo(70 * MINUTE), last_error: null, total: 14 },
  },
  {
    id: 'gsxt_credit',
    label: '市场监管总局 · 企业信用信息',
    categories: ['enterprise_credit'],
    channel: 'lookup',
    requires: ['proxy'],
    captcha: 'slider_gap',
    ttl_days: 7,
    caveats: ['企业信用信息公示系统有滑块验证码'],
    health: { ok_rate: 0.79, last_ok: isoAgo(30 * MINUTE), last_error: null, total: 44 },
  },
]

/** 'all' 的展开结果：故意包含一个必然失败的源，用来演示 partial 状态 */
export const MOCK_ALL_SOURCES = ['miit_icp', 'mps_beian']

export const MOCK_FAILING_SOURCE = 'mps_beian'

/* ------------------------------------------------------------------ */
/* 记录                                                                */
/* ------------------------------------------------------------------ */

export function buildIcpRecords(keyword: string, kind: string): LicenseRecordWithRaw[] {
  const seed = hashString(`${keyword}:${kind}`)
  const unitName =
    kind === 'entity_name'
      ? keyword
      : ['北京云启科技有限公司', '上海临渊信息技术有限公司', '深圳知微数据服务有限公司'][seed % 3]
  const cityCode = ['京', '沪', '粤', '浙'][seed % 4]
  const mainLicence = `${cityCode}ICP备${10000000 + (seed % 89999999)}号`
  const domain = /\./.test(keyword) ? keyword.toLowerCase() : `site${seed % 9000 + 1000}.example.com`
  const observedAt = isoAgo(2 * MINUTE)

  return [
    {
      id: `rec_${seed}_a`,
      category: 'icp_beian',
      license_no: mainLicence,
      scope: domain,
      status: '有效',
      issued_at: isoAgo(400 * DAY),
      expires_at: null,
      authority: '工业和信息化部',
      source_id: 'miit_icp',
      observed_at: observedAt,
      confidence: 0.95,
      cached: false,
      domain,
      unitName,
      natureName: seed % 2 === 0 ? '企业' : '事业单位',
      mainLicence,
      serviceLicence: `${mainLicence}-1`,
      updateRecordTime: '2026-11-28 10:12:33',
    },
    {
      id: `rec_${seed}_b`,
      category: 'icp_beian',
      license_no: mainLicence,
      scope: `${domain}/api`,
      status: '有效',
      issued_at: isoAgo(300 * DAY),
      expires_at: null,
      authority: '工业和信息化部',
      source_id: 'miit_icp',
      observed_at: observedAt,
      confidence: 0.9,
      cached: false,
      domain: `${domain}/api`,
      unitName,
      natureName: '企业',
      mainLicence,
      serviceLicence: `${mainLicence}-2`,
      updateRecordTime: '2026-10-09 16:40:02',
    },
    {
      id: `rec_${seed}_c`,
      category: 'icp_beian',
      license_no: `${cityCode}ICP备${10000000 + (seed % 89999999)}号`,
      scope: `app.${domain}`,
      status: '有效',
      issued_at: isoAgo(200 * DAY),
      expires_at: null,
      authority: '工业和信息化部',
      source_id: 'miit_icp',
      observed_at: isoAgo(46 * DAY),
      confidence: 0.8,
      cached: true,
      domain: `app.${domain}`,
      unitName,
      natureName: '企业',
      mainLicence,
      serviceLicence: `${mainLicence}-3`,
      updateRecordTime: '2025-12-02 09:03:11',
    },
  ]
}

export function mockEntity(key: string) {
  const seed = hashString(key)
  const company = ['北京云启科技有限公司', '上海临渊信息技术有限公司', '深圳知微数据服务有限公司'][seed % 3]
  return {
    entity: {
      key,
      names: [company, `${company.replace('有限公司', '')}（简称）`],
      uscc: `91${110000 + (seed % 800000)}MA${String(1000 + (seed % 8999))}X`,
    },
    records: buildIcpRecords(key, 'domain'),
    sources_hit: ['miit_icp'],
    // 只剩公安备案未覆盖，其余类别前端会显示「未接入」
    missing_categories: ['mps_beian'],
  }
}

/* ------------------------------------------------------------------ */
/* 其它类别的记录（用于验证「按类别选列 / 按 source 选变体」）            */
/* ------------------------------------------------------------------ */

/** 算法备案：**没有域名**，主体和算法名都在 payload 里 —— 这正是通用 ICP 列会丢字段的地方 */
export function buildAlgorithmRecords(keyword: string): LicenseRecordWithRaw[] {
  const seed = hashString(`alg:${keyword}`)
  const subject = /公司|厂|院|中心|集团/.test(keyword)
    ? keyword
    : ['深圳市腾讯计算机系统有限公司', '北京云启科技有限公司', '上海临渊信息技术有限公司'][seed % 3]
  const names = ['新闻个性化推荐算法', '短视频排序精选算法', '站内搜索检索过滤算法']
  const types = ['PERSONALIZED_RECOMMEND', 'SORTING_AND_SELECTION', 'RETRIEVAL_FILTERING']
  const observedAt = isoAgo(3 * MINUTE)

  return names.map((name, index) => {
    const algName = /腾讯|深圳/.test(subject) ? `腾讯${name}` : `${name}（${subject.slice(0, 6)}）`
    const recordDate = ['2025-09-10', '2025-03-10', '2023-01-10'][index]
    const recordNo = `网信算备44030529598870225${String(100 + index).padStart(3, '0')}号`
    return {
      id: `alg_${seed}_${index}`,
      category: 'algorithm',
      license_no: recordNo,
      // scope 保留「主体 · 算法名」，但表格用的是 payload.subjectName / payload.algName
      scope: `${subject} · ${algName}`,
      status: 'valid',
      issued_at: recordDate,
      expires_at: null,
      authority: null,
      source_id: 'cac_filing',
      observed_at: observedAt,
      confidence: 0.95,
      cached: index === 2,
      payload: {
        algName,
        subjectName: subject,
        subjectNature: seed % 5 === 0 ? 'PERSON' : 'ORGANIZATION',
        algType: types[index],
        recordNo,
        recordDate,
        serialNumber: String(14 - index),
        announceContentFile: `/principalOrithm/additional/user_${seed.toString(16)}_${index}.pdf`,
        status: 'PASS',
      },
    }
  })
}

/** 增值电信发放名单：字段是「申请事项 / 名单分节 / 批次」，与实时接口完全不同 */
export function buildVatscBatchRecords(keyword: string): LicenseRecordWithRaw[] {
  const seed = hashString(`batch:${keyword}`)
  const company = /公司|集团/.test(keyword) ? keyword : '北京云启科技有限公司'
  const observedAt = isoAgo(9 * MINUTE)
  return ['第一类增值电信业务', '第二类增值电信业务'].map((item, index) => ({
    id: `vatsc_batch_${seed}_${index}`,
    category: 'vatsc',
    license_no: index === 0 ? 'B1-20260101' : null,
    scope: company,
    status: 'valid',
    issued_at: '2026-01-05',
    expires_at: null,
    authority: '工业和信息化部',
    source_id: 'vatsc_batch',
    observed_at: observedAt,
    confidence: 0.9,
    cached: false,
    payload: {
      company,
      item,
      section: index === 0 ? '发放名单 · 跨地区' : '发放名单 · 省内',
      batch: '2026 年第 1 批',
    },
  }))
}

/** 重庆信用中国的行政许可：中文大写字段名 + 主体 key 是 USCC */
export function buildCqPermitRecords(keyword: string, category = 'vatsc'): LicenseRecordWithRaw[] {
  const seed = hashString(`cq:${keyword}:${category}`)
  const company = /公司|集团/.test(keyword) ? keyword : '重庆云启信息技术有限公司'
  const observedAt = isoAgo(14 * MINUTE)
  return [
    {
      id: `cq_${seed}`,
      category,
      license_no: category === 'vatsc' ? '渝B2-20260018' : '渝食药监械经营备20260012号',
      scope: company,
      status: 'valid',
      issued_at: '2026-02-01',
      expires_at: '2031-01-31',
      authority: '重庆市通信管理局',
      source_id: 'cq_credit',
      observed_at: observedAt,
      confidence: 0.9,
      cached: false,
      payload: {
        COUNTERPART: company,
        ADMI_PERM_DECI_WRIT_NAME: category === 'vatsc' ? '增值电信业务经营许可证' : '第二类医疗器械经营备案',
        PERM_CONTENT: '在线数据处理与交易处理业务；信息服务业务（仅限互联网信息服务）',
        PERM_EFF_DATE: '2026-02-01',
        PERM_END_DATE: '2031-01-31',
        PERM_INST: '重庆市通信管理局',
        LEGAL_REP_NAME: '张某',
        socialCreditCode: `91500000MA${600000 + (seed % 99999)}X`,
      },
    },
  ]
}

/* ------------------------------------------------------------------ */
/* 历史                                                                */
/* ------------------------------------------------------------------ */

function historyPayload(keyword: string) {
  const records = buildIcpRecords(keyword, 'domain')
  return {
    code: 200,
    params: {
      list: records.map((record) => ({
        domain: record.domain,
        unitName: record.unitName,
        natureName: record.natureName,
        mainLicence: record.mainLicence,
        serviceLicence: record.serviceLicence,
        updateRecordTime: record.updateRecordTime,
      })),
      pages: 1,
      pageNum: 1,
      pageSize: 10,
      total: records.length,
      lastPage: 1,
      nextPage: null,
    },
  }
}

export const MOCK_HISTORY: HistoryItem[] = [
  { id: 'h_1', type: 'web', keyword: 'baidu.com', result_count: 2, created_at: isoAgo(18 * MINUTE), payload: historyPayload('baidu.com') },
  { id: 'h_2', type: 'app', keyword: '云启助手', result_count: 1, created_at: isoAgo(3 * HOUR), payload: historyPayload('yunqi.app') },
  { id: 'h_3', type: 'entity', keyword: '北京云启科技有限公司', result_count: 3, created_at: isoAgo(26 * HOUR), payload: historyPayload('yunqi.com') },
  { id: 'h_4', type: 'mapp', keyword: '智能客服小程序', result_count: 1, created_at: isoAgo(2 * DAY), payload: historyPayload('kefu.example.com') },
  { id: 'h_5', type: 'bweb', keyword: 'bad-site.example', result_count: 1, created_at: isoAgo(4 * DAY), payload: historyPayload('bad-site.example') },
  { id: 'h_6', type: 'uscc', keyword: '91110108MA01ABCD2X', result_count: 2, created_at: isoAgo(6 * DAY), payload: historyPayload('uscc-demo') },
  { id: 'h_7', type: 'kapp', keyword: '快应用示例', result_count: 0, created_at: isoAgo(9 * DAY), payload: historyPayload('quickapp') },
]

/* ------------------------------------------------------------------ */
/* 配置                                                                */
/* ------------------------------------------------------------------ */

export function mockConfigSeed(): ConfigObject {
  // 与真后端 GET /api/config 同构：嵌套的 captcha.slider / proxy.* / auth.users[] 都在，
  // 这样 mock 下也能验证「嵌套折叠、账号行增删、复选组」这些交互。
  return {
    system: {
      host: '127.0.0.1',
      port: 8000,
      http_client_timeout: 30,
      web_ui: true,
      detail_concurrency: 5,
      global_concurrency: 6,
    },
    captcha: {
      enable: true,
      save_failed_img: false,
      save_failed_img_path: 'data/failed_captcha',
      retry_times: 3,
      slider: {
        downscale: 2,
        top_k: 3,
        min_side_ratio: 0.25,
        ratio_low: 0.7,
        ratio_high: 1.4,
        early_exit_ratio: 0.5,
      },
    },
    proxy: {
      local_ipv6_pool: {
        enable: false,
        pool_num: 88,
        check_interval: 1,
        ipv6_network_card: 'eth0',
      },
      tunnel: { url: null },
      extra_api: {
        url: null,
        extra_interval: 3,
        timeout: 100,
        timeout_drop: 8,
        check_proxy: true,
        proxy_timeout: 0.5,
        check_proxy_num: 20,
        auto_maintenace: true,
        pool_num: 100,
      },
    },
    risk_avoidance: {
      allow_type: ['web', 'app', 'mapp', 'kapp', 'bweb', 'bapp', 'bmapp', 'bkapp'],
      prohibit_suffix: [],
    },
    log: {
      dir: 'logs',
      file_head: 'qualiquery',
      backup_count: 7,
      save_log: false,
      output_console: true,
      buffer_size: 1000,
    },
    history: {
      save_query_history: true,
      max_rows: 20000,
    },
    auth: {
      enable: false,
      secret: 'change-me',
      session_hours: 72,
      users: [{ username: 'admin', password: '********' }],
    },
    mcp: {
      enable: false,
      port: 16182,
    },
    cache: {
      default_ttl_days: 30,
      index_refresh_hours: 24,
      evidence_keep_months: 6,
    },
  }
}

/** 与真后端一致：白名单是 section 粒度（后端回调里就是这么给的） */
export const MOCK_EDITABLE: string[] = [
  'system',
  'captcha',
  'proxy',
  'risk_avoidance',
  'log',
  'history',
  'auth',
  'mcp',
  'cache',
]

/* ------------------------------------------------------------------ */
/* 日志                                                                */
/* ------------------------------------------------------------------ */

export const MOCK_LOGS: LogEntry[] = [
  { ts: isoAgo(90 * 1000), level: 'INFO', msg: 'job j_mock_01 开始：target=baidu.com sources=miit_icp,mps_beian' },
  { ts: isoAgo(88 * 1000), level: 'INFO', msg: 'miit_icp: 过滑块验证码成功（attempt 1）' },
  { ts: isoAgo(46 * 1000), level: 'WARN', msg: 'mps_beian: HTTP 403，标记 blocked，进入冷却 600s' },
  { ts: isoAgo(40 * 1000), level: 'INFO', msg: 'job j_mock_01 完成：state=partial records=3' },
  { ts: isoAgo(12 * 1000), level: 'DEBUG', msg: 'cache: hit entity=baidu.com category=icp_beian age=2d' },
]

export function mockLogLine(tick: number): LogEntry {
  const samples = [
    ['INFO', 'scheduler: 队列长度 0，活跃 worker 1/4'],
    ['DEBUG', 'transport: keep-alive 复用连接 host=beian.miit.gov.cn'],
    ['INFO', 'health: miit_icp ok_rate=0.92 total=184'],
    ['WARN', 'ratelimit: host=beian.mps.gov.cn 触发令牌桶等待 1200ms'],
  ] as const
  const [level, msg] = samples[tick % samples.length]
  return { ts: new Date().toISOString(), level, msg }
}
