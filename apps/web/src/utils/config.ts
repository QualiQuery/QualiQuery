/**
 * 配置页的元数据：分组中文名、字段中文名、枚举/复选组。
 *
 * 后端配置是「任意嵌套结构」，前端按运行时类型渲染，所以这里只提供**文案与选项**；
 * 不认识的新字段不会崩，回落成 key 本身 + 文本输入（改后端不用改前端）。
 */
import { ICP_TYPES } from './icp'

export interface ConfigGroupMeta {
  key: string
  label: string
  desc: string
}

/** 顺序 = 页面卡片顺序（常用在前，mcp 这种低频在后） */
export const CONFIG_GROUPS: ConfigGroupMeta[] = [
  { key: 'system', label: '系统', desc: '监听地址、端口、HTTP 超时与并发上限' },
  {
    key: 'update',
    label: '自动更新',
    desc: '桌面客户端检查并安装新版本；GitHub 直连失败时回退到实测可用的加速镜像',
  },
  { key: 'captcha', label: '验证码', desc: '求解器参数、重试次数、失败图留档' },
  { key: 'proxy', label: '代理', desc: '本地 IPv6 池、隧道代理、代理 API 三路来源' },
  { key: 'risk_avoidance', label: '风控与限速', desc: '允许的查询类型、禁止的后缀' },
  { key: 'log', label: '日志', desc: '日志目录、轮转份数、控制台输出' },
  { key: 'history', label: '历史留存', desc: '查询历史开关与最大行数' },
  { key: 'auth', label: '认证', desc: '单用户登录开关、会话时长与账号表' },
  { key: 'mcp', label: 'MCP 服务', desc: '以 MCP server 方式对外暴露查询能力' },
  { key: 'cache', label: '缓存', desc: '结果 TTL、索引刷新周期、证据保留时长' },
]

/** 后端出现前端未知的分组时，仍然按原样渲染，不隐藏配置 */
export const EXTRA_GROUP_LABELS: Record<string, string> = {
  export: '导出',
  notify: '通知',
  ui: '界面',
  update: '自动更新',
}

/** 点分路径 → 中文名。只覆盖已知字段，未知字段回落 key。 */
export const FIELD_LABELS: Record<string, string> = {
  'system.host': '监听地址',
  'system.port': '端口',
  'system.http_client_timeout': 'HTTP 超时（秒）',
  'system.web_ui': '托管 Web UI',
  'system.detail_concurrency': '详情并发',
  'system.global_concurrency': '全局并发',
  'system.data_dir': '数据目录',
  'system.timezone': '时区',
  'system.max_workers': '并发 worker 数',
  'system.allow_origins': '允许的来源',

  'captcha.enable': '启用验证码求解',
  'captcha.enabled': '启用验证码求解',
  'captcha.save_failed_img': '保存失败验证码图',
  'captcha.save_failed_image': '保存失败验证码图',
  'captcha.save_failed_img_path': '失败图保存路径',
  'captcha.retry_times': '失败重试次数',
  'captcha.max_attempts': '最大尝试次数',
  'captcha.solver': '默认求解器',
  'captcha.session_ttl_minutes': '会话复用时长（分钟）',
  'captcha.save_failed_images': '保存失败验证码图对',

  'captcha.slider.downscale': '滑块图下采样倍数',
  'captcha.slider.top_k': '候选缺口数 top_k',
  'captcha.slider.min_side_ratio': '最小边长占比',
  'captcha.slider.ratio_low': '宽高比下限',
  'captcha.slider.ratio_high': '宽高比上限',
  'captcha.slider.early_exit_ratio': '提前退出阈值',

  'proxy.local_ipv6_pool': '本地 IPv6 池',
  'proxy.tunnel': '隧道代理',
  'proxy.extra_api': '代理 API',
  'proxy.local_ipv6_pool.enable': '启用本地 IPv6 池',
  'proxy.local_ipv6_pool.pool_num': '池大小',
  'proxy.local_ipv6_pool.check_interval': '检查间隔（分钟）',
  'proxy.local_ipv6_pool.ipv6_network_card': '网卡名',
  'proxy.tunnel.url': '隧道代理地址',
  'proxy.extra_api.url': '代理 API 地址',
  'proxy.extra_api.extra_interval': '拉取间隔（分钟）',
  'proxy.extra_api.timeout': '代理超时（秒）',
  'proxy.extra_api.timeout_drop': '超时丢弃阈值',
  'proxy.extra_api.check_proxy': '启用可用性校验',
  'proxy.extra_api.proxy_timeout': '校验超时（秒）',
  'proxy.extra_api.check_proxy_num': '校验样本数',
  'proxy.extra_api.auto_maintenace': '自动维护池',
  'proxy.extra_api.pool_num': '池大小',

  'risk_avoidance.allow_type': '允许查询的类型',
  'risk_avoidance.prohibit_suffix': '禁止的后缀',
  'risk_avoidance.enabled': '启用风控规避',
  'risk_avoidance.per_host_qps': '单 host QPS',
  'risk_avoidance.jitter_ms': '请求抖动（毫秒）',
  'risk_avoidance.cooldown_after_block_seconds': '被封后冷却（秒）',
  'risk_avoidance.max_concurrency': '最大并发',

  'log.dir': '日志目录',
  'log.file_head': '文件名前缀',
  'log.backup_count': '轮转保留份数',
  'log.save_log': '写入文件',
  'log.output_console': '输出到控制台',
  'log.buffer_size': '缓冲行数',
  'log.level': '日志级别',
  'log.json': 'JSON 格式输出',
  'log.retention_days': '日志保留天数',

  'history.save_query_history': '保存查询历史',
  'history.max_rows': '历史最大行数',
  'history.retention_days': '历史保留天数',
  'history.save_payload': '保存原始响应',

  'auth.enable': '启用登录认证',
  'auth.enabled': '启用登录认证',
  'auth.secret': '签名密钥',
  'auth.session_hours': '会话时长（小时）',
  'auth.users': '账号表',
  'auth.username': '用户名',
  'auth.password': '密码',
  'auth.token_ttl_hours': 'Token 有效期（小时）',

  'mcp.enable': '启用 MCP 服务',
  'mcp.enabled': '启用 MCP 服务',
  'mcp.port': 'MCP 端口',

  'cache.default_ttl_days': '结果缓存 TTL（天）',
  'cache.index_refresh_hours': '索引刷新周期（小时）',
  'cache.evidence_keep_months': '证据保留（月）',
  'cache.enabled': '启用缓存',
  'cache.ttl_seconds': '缓存 TTL（秒）',

  'update.auto_check': '启动后自动检查更新',
  'update.channel': '更新通道',
  'update.mirror': '更新源',
  'update.endpoint': '自定义更新清单 URL',
}

/** 字段名的兜底文案：后端新增字段时至少中文可读 */
export const KEY_LABELS: Record<string, string> = {
  enable: '启用',
  enabled: '启用',
  host: '监听地址',
  port: '端口',
  url: '地址',
  secret: '密钥',
  users: '账号表',
  username: '用户名',
  password: '密码',
  timeout: '超时',
  level: '级别',
  json: 'JSON 格式',
  dir: '目录',
  pool_num: '池大小',
  check_interval: '检查间隔',
  retry_times: '重试次数',
  save_log: '写入文件',
  buffer_size: '缓冲行数',
  backup_count: '保留份数',
  max_rows: '最大行数',
  session_hours: '会话时长（小时）',
  global_concurrency: '全局并发',
  detail_concurrency: '详情并发',
  http_client_timeout: 'HTTP 超时（秒）',
  web_ui: '托管 Web UI',
  ttl_days: 'TTL（天）',
  ttl_seconds: 'TTL（秒）',
  retention_days: '保留天数',
  save_payload: '保存原始响应',
}

/** 枚举字段 → 下拉选项 */
export const ENUM_OPTIONS: Record<string, { label: string; value: string }[]> = {
  'update.channel': [{ label: '稳定版（stable）', value: 'stable' }],
  'update.mirror': [
    { label: '自动（直连优先，失败回退镜像）', value: 'auto' },
    { label: '仅 GitHub 直连', value: 'direct' },
    { label: 'ghproxy.net 加速镜像', value: 'ghproxy.net' },
    { label: 'gh-proxy.com 加速镜像', value: 'gh-proxy.com' },
  ],
  'log.level': [
    { label: 'DEBUG（最详细）', value: 'DEBUG' },
    { label: 'INFO（默认）', value: 'INFO' },
    { label: 'WARNING', value: 'WARNING' },
    { label: 'ERROR', value: 'ERROR' },
  ],
  'captcha.solver': [
    { label: '滑块缺口（slider_gap）', value: 'slider_gap' },
    { label: '点选文字（click_word）', value: 'click_word' },
    { label: '拼图（jigsaw）', value: 'jigsaw' },
  ],
  'proxy.rotation': [
    { label: '轮询（round_robin）', value: 'round_robin' },
    { label: '随机（random）', value: 'random' },
    { label: '最少使用（least_used）', value: 'least_used' },
  ],
}

/**
 * 复选组字段：值是一个「字符串数组」，但用 checkbox 比 dynamic-tags 更好操作。
 * 目前只有「允许查询的类型」，8 种类型直接复用 ICP 入口文案，避免两处各写一套。
 */
export const CHECKBOX_GROUPS: Record<string, { label: string; value: string }[]> = {
  'risk_avoidance.allow_type': ICP_TYPES.map((item) => ({ label: item.label, value: item.value })),
}

export function fieldLabel(path: string): string {
  if (FIELD_LABELS[path]) return FIELD_LABELS[path]
  const key = path.split('.').pop() ?? path
  return KEY_LABELS[key] ?? key
}

/** `proxy.local_ipv6_pool.enable` → true 表示这段是关闭的，用于「未启用」灰标 */
export function isDisabledSection(value: unknown): boolean {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false
  const record = value as Record<string, unknown>
  if (typeof record.enable === 'boolean') return record.enable === false
  if (typeof record.enabled === 'boolean') return record.enabled === false
  return false
}

/** 数字输入的步进：带小数的用 0.1，整数用 1 */
export function numberStep(value: number): number {
  return Number.isInteger(value) ? 1 : 0.1
}
