<script setup lang="ts">
// Rendered once into a detached document. No scripts, raw payloads or live queries in the export.
import { computed } from 'vue'
import type { EntityLookupResponse, LicenseRecordWithRaw } from '@/api/types'
import { categoryLabel } from '@/utils/category'
import { statusText, supportedStatus } from '@/utils/format'
import { buildMissing, buildOverview, channelNotice } from './grouping'
import { humanizeSkipReason } from './skips'
import { coverageText, entityTitle, resolutionText } from './text'

const props = defineProps<{ report: EntityLookupResponse }>()
const totals = computed(() => buildOverview(props.report))
const missing = computed(() => buildMissing(props.report))
const channels = computed(() => props.report.channels.filter(channel => channel.records.some(r => r.status !== 'not_listed')))
const conflicts = computed(() => props.report.summary.conflicts ?? [])
const china = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
})
function timestamp(value?: string | null) {
  if (!value) return '时间未提供'
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? china.format(date) : value
}

function verdict(record: LicenseRecordWithRaw) {
  if (record.related !== true) return { tone: 'review', label: '主体待核' }
  const number = record.license_no_normalized || record.license_no
  if (number && conflicts.value.some(c => c.category === record.category && c.license_no === number)) {
    return { tone: 'review', label: '状态冲突' }
  }
  const status = supportedStatus(record)
  return { tone: status === 'valid' ? 'verified' : 'other', label: status === 'valid' ? '已核验有效' : statusText(status) }
}
</script>

<template>
  <main>
    <header><strong>QualiQuery</strong><span>公开资质核验报告 · 离线副本</span></header>
    <h1>{{ entityTitle(report) }}</h1>
    <p>{{ resolutionText(report.resolved) }}<template v-if="report.query !== entityTitle(report)"> · 原查询 {{ report.query }}</template></p>
    <p>报告生成于 {{ timestamp(report.generated_at) }} · 本页时间均为北京时间</p>
    <dl>
      <div><dt>记录</dt><dd>{{ totals.totalRecords }}</dd></div>
      <div><dt>已核验有效</dt><dd class="verified">{{ totals.validCount }}</dd></div>
      <div><dt>主体待核</dt><dd>{{ totals.unrelatedCount }}</dd></div>
      <div><dt>冲突证号</dt><dd>{{ conflicts.length }}</dd></div>
    </dl>
    <p>{{ coverageText(report) }}</p>
    <p class="note">有效数量仅统计主体匹配、状态无冲突且有源站状态或有效期依据的记录。结果不完整、未查询或未命中，均不能证明企业没有该项资质。</p>
    <section v-if="conflicts.length">
      <h2>需要核对的证号</h2>
      <p v-for="c in conflicts" :key="c.category + '/' + c.license_no">
        {{ categoryLabel(c.category) }} · {{ c.license_no }} · {{ c.statuses.map(statusText).join(' / ') }}
      </p>
    </section>
    <h2 v-if="channels.length">记录与判断依据</h2>
    <p v-else>本次没有可列出的资质记录，请核对下方的查询范围和来源限制。</p>
    <section v-for="c in channels" :key="c.institution_id + '/' + c.channel_id">
      <h3>{{ c.institution }} · {{ c.channel }}</h3>
      <p>{{ c.source || c.source_id }}<span v-if="c.source_url"> · {{ c.source_url }}</span></p>
      <p v-if="channelNotice(c)" class="note">{{ channelNotice(c) }}</p>
      <article v-for="(r, idx) in c.records.filter(item => item.status !== 'not_listed')" :key="idx">
        <div><strong>{{ r.scope || '未提供登记对象' }}</strong>
          <span>{{ categoryLabel(r.category) }} · {{ r.license_no || '未提供编号' }}</span>
          <span v-if="r.issued_at || r.expires_at">起止日期 {{ r.issued_at || '未提供' }} 至 {{ r.expires_at || '未提供' }}</span>
        </div>
        <div>
          <b :class="verdict(r).tone">{{ verdict(r).label }}</b>
          <span>{{ r.status_basis === 'source' ? '源站字段' : r.status_basis === 'expiry' ? '按有效期推算' : '无有效性依据' }} · {{ statusText(supportedStatus(r)) }}</span>
        </div>
        <div><strong>{{ r.cached ? '缓存或索引观测' : '观测时间' }}</strong><span>{{ timestamp(r.observed_at) }}</span>
          <span v-if="r.snapshot_as_of">名录截至 {{ r.snapshot_as_of }}</span>
          <span v-if="r.stale" class="review">索引待刷新，请复核最新公告</span>
        </div>
      </article>
    </section>
    <section v-if="missing.length">
      <h2>其他查询结果与限制</h2>
      <div v-for="item in missing" :key="item.key" class="detail">
        <strong>{{ item.institution }} · {{ item.channel }}</strong>
        <div><b :class="{ review: !item.negative }">{{ item.label }}</b><span v-if="item.message !== item.label">{{ item.message }}</span></div>
      </div>
    </section>
    <section v-if="report.skipped?.length">
      <h2>未查询</h2>
      <div v-for="item in report.skipped" :key="item.institution + item.channel" class="detail">
        <strong>{{ item.institution }} · {{ item.channel }}</strong><span>{{ humanizeSkipReason(item.reason) }}</span>
      </div>
    </section>
    <footer>QualiQuery · 本文件保留生成时的核验结论，不会自动更新。请向主管机构复核。转发前请确认可以分享其中的主体名称、证号和查询内容。</footer>
  </main>
</template>
