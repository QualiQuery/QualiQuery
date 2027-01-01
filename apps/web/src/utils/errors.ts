/** 作业 / 源错误的可操作文案：结构化的 kind → 用户能看懂的下一步。 */
import type { ErrorKind, PerSourceState, PerSourceStatus, ResultCoverage } from '@/api/types'

export interface ErrorKindMeta {
  label: string
  hint: string
  tone: 'error' | 'warning' | 'info'
}

export const ERROR_KIND_META: Record<ErrorKind, ErrorKindMeta> = {
  blocked: {
    label: '源站风控拦截',
    /**
     * 药监局（nmpa）这类站点已经升级成瑞数风控：同一家公司可能一会儿 18s 返回 0 条、
     * 一会儿 59s 后直接 blocked。这种「空结果」不是「无此资质」，
     * 文案必须把「拦了」和「查过了没有」区分开，否则用户会误判。
     */
    hint:
      '源站对当前出口 IP 触发了风控（药监局等站点使用瑞数反爬，拦截是间歇性的）。' +
      '本次空结果不代表该主体没有资质：可稍后重试、换一个渠道，或在设置中启用代理后再试。',
    tone: 'error',
  },
  captcha_failed: {
    label: '验证码未通过',
    hint: '需要人工过码一次。到「数据源」面板点击预热，或降低并发后重试。',
    tone: 'warning',
  },
  captcha_required: {
    label: '需要人工验证码',
    hint: '该渠道要人工填一次验证码，作业模式下没法代填。去「机构速查」选同一个渠道，页面上会直接给验证码图和输入框。',
    tone: 'warning',
  },
  timeout: {
    label: '超时',
    hint: '上游响应超时。稍后重试；若持续超时可考虑换代理出口。',
    tone: 'warning',
  },
  parse_error: {
    label: '解析失败',
    hint: '上游返回结构与适配器预期不一致，通常是上游改版。请保留下方原始信息以便修适配器。',
    tone: 'error',
  },
  not_found: {
    label: '无记录',
    hint: '该源返回了明确的“无记录”，这是一条负证据，不是失败。',
    tone: 'info',
  },
  unsupported_target: {
    label: '目标类型不支持',
    hint: '该源不覆盖这类查询目标。换一个类型或换一个源。',
    tone: 'info',
  },
  upstream_error: {
    label: '上游报错',
    hint: '上游返回了错误码，通常与该源的风控或服务状态有关。',
    tone: 'error',
  },
  unknown: {
    label: '未知错误',
    hint: '未分类的失败，请查看错误详情。',
    tone: 'error',
  },
}

export function errorKindMeta(kind: string | null | undefined): ErrorKindMeta {
  if (kind === 'index_empty') return { label: '本地索引为空', hint: '尚未完成检索，请先更新该源的索引。', tone: 'warning' }
  if (kind === 'cache_miss') return { label: '没有可用缓存', hint: '未请求源站。可换用回源模式。', tone: 'warning' }
  if (!kind) return ERROR_KIND_META.unknown
  return ERROR_KIND_META[kind as ErrorKind] ?? ERROR_KIND_META.unknown
}

export const PER_SOURCE_STATE_META: Record<
  PerSourceState,
  { label: string; tone: 'default' | 'info' | 'success' | 'warning' | 'error' }
> = {
  queued: { label: '排队中', tone: 'default' },
  running: { label: '运行中', tone: 'info' },
  ok: { label: '成功', tone: 'success' },
  cached: { label: '缓存命中', tone: 'success' },
  failed: { label: '失败', tone: 'error' },
  skipped: { label: '跳过', tone: 'default' },
}

export function perSourceStateMeta(state: string | null | undefined) {
  if (!state) return PER_SOURCE_STATE_META.queued
  return PER_SOURCE_STATE_META[state as PerSourceState] ?? PER_SOURCE_STATE_META.queued
}

export const JOB_STATE_META: Record<
  string,
  { label: string; tone: 'default' | 'info' | 'success' | 'warning' | 'error' }
> = {
  queued: { label: '排队中', tone: 'default' },
  running: { label: '运行中', tone: 'info' },
  partial: { label: '部分成功', tone: 'warning' },
  done: { label: '已完成', tone: 'success' },
  failed: { label: '失败', tone: 'error' },
}

export function jobStateMeta(state: string | null | undefined) {
  return JOB_STATE_META[state ?? ''] ?? { label: state ?? '未知', tone: 'default' as const }
}

export const QUERY_MODE_META: Record<string, string> = {
  cache_only: '仅缓存',
  cache_then_refresh: '缓存优先 + 刷新',
  force_refresh: '强制刷新',
}

export function queryModeLabel(mode: string | null | undefined): string {
  return mode ? (QUERY_MODE_META[mode] ?? mode) : '—'
}

export function incomplete(result?: ResultCoverage | null): boolean {
  const paging = result?.pagination
  return Boolean(result?.partial || result?.outcome === 'partial' || result?.failed_paths?.length ||
    paging?.truncated || paging?.inconsistent || paging?.unknown_total)
}

export function sourceStatus(status?: PerSourceStatus | null) {
  if (status?.state === 'ok' || status?.state === 'cached') {
    if (incomplete(status)) return { label: '结果不完整', tone: 'warning' as const }
    if (status.cached) return PER_SOURCE_STATE_META.cached
  }
  return perSourceStateMeta(status?.state)
}
