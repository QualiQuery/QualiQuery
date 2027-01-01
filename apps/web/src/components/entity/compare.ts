import type { EntityChannelResult, EntityLookupResponse } from '@/api/types'
import { categoryLabel } from '@/utils/category'
import { statusText, supportedStatus } from '@/utils/format'
import { incomplete } from './grouping'

function channels(report: EntityLookupResponse) {
  return new Map(report.channels.map(c => [JSON.stringify([c.institution_id, c.channel_id, c.source_id]), c]))
}

function limitation(c?: EntityChannelResult): string {
  if (!c) return '未查询'
  if (incomplete(c)) return '结果不完整'
  if (!c.ok || c.outcome === 'failed' || c.outcome === 'index_empty') return '未取到'
  if (c.records.some(row => row.stale)) return '索引待刷新'
  if (c.records.some(row => row.related !== true && row.status !== 'not_listed')) return '主体待核'
  return ''
}

// Compare multisets so reordering or duplicate numbers do not create spurious status transitions.
function observations(c: EntityChannelResult, report: EntityLookupResponse) {
  const items = new Map<string, { label: string; statuses: string[] }>()
  for (const row of c.records) {
    if (row.status === 'not_listed' || row.related !== true) continue
    const number = String(row.license_no_normalized || row.license_no || '').trim()
    const key = JSON.stringify([row.category, number])
    const label = categoryLabel(row.category) + ' · ' + (number || '无证号记录合计')
    const item = items.get(key) ?? { label, statuses: [] as string[] }
    const conflict = number && report.summary.conflicts?.some(x => x.category === row.category && x.license_no === number)
    item.statuses.push(conflict ? '状态冲突' : statusText(supportedStatus(row)))
    items.set(key, item)
  }
  return items
}

function describe(statuses?: string[]) {
  if (!statuses?.length) return '未见记录'
  const counts = new Map<string, number>()
  for (const status of statuses) counts.set(status, (counts.get(status) ?? 0) + 1)
  return [...counts].sort().map(([status, count]) => count > 1 ? status + ' × ' + count : status).join('、')
}

export function compareReports(previous: EntityLookupResponse, current: EntityLookupResponse) {
  const before = channels(previous)
  const after = channels(current)
  const unavailable: string[] = []
  const changes: { label: string; from: string; to: string }[] = []
  let compared = 0
  for (const key of new Set([...before.keys(), ...after.keys()])) {
    const a = before.get(key)
    const b = after.get(key)
    const channel = a ?? b
    if (!channel) continue
    const title = channel.institution + ' · ' + channel.channel
    const left = limitation(a)
    const right = limitation(b)
    if (!a || !b || left || right) {
      unavailable.push(title + '（' + (left || '完整') + ' → ' + (right || '完整') + '）')
      continue
    }
    compared++
    const prior = observations(a, previous)
    const now = observations(b, current)
    for (const id of new Set([...prior.keys(), ...now.keys()])) {
      const from = describe(prior.get(id)?.statuses)
      const to = describe(now.get(id)?.statuses)
      if (from !== to) changes.push({ label: title + ' · ' + (prior.get(id) ?? now.get(id))!.label, from, to })
    }
  }
  return { compared, changes, unavailable }
}
