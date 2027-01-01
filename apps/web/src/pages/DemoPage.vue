<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ChevronDownOutline, DownloadOutline, PrintOutline } from '@vicons/ionicons5'
import AppIcon from '@/components/AppIcon.vue'
import { downloadText } from '@/utils/export'

// 演示独立于账户、历史、真实查询和桌面更新。仅使用保留域名、虚构证号及静态观测时间。
const props = defineProps<{ standalone?: boolean }>()
const route = props.standalone ? undefined : useRoute()
const en = computed(() => (route ? route.query.lang : new URLSearchParams(location.search).get('lang')) === 'en')
const t = (zh: string, english: string) => en.value ? english : zh
const company = computed(() => t('青岚云图科技有限公司', 'Qinglan Cloud Maps Co., Ltd.'))
const watermark = computed(() => t('离线演示 · 全部数据虚构，仅供体验', 'Offline demo · Fictional data for illustration only'))
const observed = '2026-06-18 09:30 UTC+8'
const rows = computed(() => [
  {
    name: t('网站 ICP 备案', 'Website ICP filing'), agency: t('工信部', 'MIIT'), id: 'DEMO-ICP-001',
    status: t('有记录，状态未知', 'Status unknown'), tone: 'unknown',
    basis: t('仅有备案记录', 'Record found'),
    evidence: t('网站备案记录中的主办单位与企业全称一致。该来源未提供有效性依据。', 'The registered operator matches the company name. The source does not confirm current validity.'),
  },
  {
    name: t('算法备案', 'Algorithm filing'), agency: t('网信办', 'CAC'), id: 'DEMO-ALG-002',
    status: t('已核验有效', 'Verified'), tone: 'verified',
    basis: t('源站状态', 'Source status'),
    evidence: t('「青岚路线推荐」对应的备案主体全称一致，公示状态为备案完成。', 'The route recommendation service lists the same legal entity and a completed filing.'),
  },
  {
    name: t('生成式 AI 备案', 'Generative AI filing'), agency: t('网信办', 'CAC'), id: 'DEMO-AI-003',
    status: t('主体待核', 'Check owner'), tone: 'review',
    basis: t('仅产品名匹配', 'Product match only'),
    evidence: t('产品名包含「青岚」，登记主体却是「澄川智能有限公司」。这条记录不计入该公司的已核验数量。', 'The product name contains “Qinglan”, but the filing belongs to Chengchuan AI. It is excluded from the verified count.'),
  },
  {
    name: t('增值电信许可', 'Telecom licence'), agency: t('工信部', 'MIIT'), id: 'DEMO-VAT-004',
    status: t('状态冲突', 'Conflicting status'), tone: 'review',
    basis: t('两个渠道', 'Two sources'),
    evidence: t('同一证号在历史发放名单中显示已注销，在另一个渠道中显示有效。请向发证机关核实。', 'An earlier list marks this licence as revoked. A second source lists it as active. Confirm with the issuing authority.'),
  },
  {
    name: t('海关企业信用', 'Customs credit'), agency: t('海关总署', 'Customs'), id: '—',
    status: t('未查询', 'Unavailable'), tone: 'empty',
    basis: t('本地索引为空', 'Empty local index'),
    evidence: t('本地没有可检索的海关快照，无法判断企业是否在名单内。', 'No customs snapshot is available locally. The company’s listing status is unknown.'),
  },
])
const active = ref(2)
const reviewOnly = ref(false)
const stats = computed(() => [
  [t('查询口径', 'Checks'), rows.value.length],
  [t('已核验有效', 'Verified'), rows.value.filter(row => row.tone === 'verified').length],
  [t('需要复核', 'Needs review'), rows.value.filter(row => row.tone === 'review').length],
  [t('状态未知', 'Status unknown'), rows.value.filter(row => row.tone === 'unknown').length],
  [t('未查询', 'Unavailable'), rows.value.filter(row => row.tone === 'empty').length],
])
function exportReport() {
  const lines = [`# QualiQuery · ${company.value}`, '', `> ${watermark.value}`, '', `qinglan.example · ${observed}`, '']
  for (const row of rows.value) {
    lines.push(`## ${row.name} · ${row.status}`, '', `${row.agency} · ${row.id} · ${row.basis}`, '', row.evidence, '')
  }
  lines.push(`> ${watermark.value}`)
  downloadText('QualiQuery-DEMO-' + (en.value ? 'en' : 'zh') + '.md', lines.join('\n'), 'text/markdown;charset=utf-8')
}
function printReport() {
  window.print()
}
</script>

<template>
  <main class="report" :lang="en ? 'en' : 'zh-CN'">
    <header>
      <div class="brand"><img src="/brand/icon.svg" alt="" width="32" height="32" /> QualiQuery</div>
      <div class="tools">
        <template v-if="standalone">
          <a :href="en ? '?demo=1' : '?demo=1&lang=en'">{{ en ? '中文' : 'English' }}</a>
          <a class="solid" href="https://github.com/QualiQuery/QualiQuery">GitHub →</a>
        </template>
        <template v-else>
        <router-link :to="{ name: 'demo', query: { demo: '1', lang: en ? undefined : 'en' } }">{{ en ? '中文' : 'English' }}</router-link>
        <router-link class="solid" :to="{ name: 'entity-lookup' }">{{ t('进入查询', 'Open workspace') }} →</router-link>
        </template>
      </div>
    </header>
    <section class="intro">
      <div class="mark">{{ watermark }}</div>
      <h1>{{ company }}</h1>
      <p class="meta">qinglan.example &nbsp; → &nbsp; {{ t('ICP 主办单位', 'ICP operator') }} &nbsp; · &nbsp; {{ observed }}</p>
      <div class="stats">
        <div v-for="[label, count] in stats" :key="label"><b>{{ count }}</b>{{ label }}</div>
      </div>
    </section>
    <section class="matrix">
      <div class="head">
        <h2>{{ t('资质核验清单', 'Licence review') }}</h2>
        <div class="tools">
          <button :aria-pressed="reviewOnly" @click="reviewOnly = !reviewOnly">{{ reviewOnly ? t('显示全部', 'Show all') : t('只看待复核', 'Needs review') }}</button>
          <button @click="exportReport"><app-icon :icon="DownloadOutline" :size="15" /> Markdown</button>
          <button @click="printReport"><app-icon :icon="PrintOutline" :size="15" /> PDF</button>
        </div>
      </div>
      <div class="grid captions">
        <span>{{ t('查询口径', 'Check') }}</span><span>{{ t('机构', 'Agency') }}</span>
        <span>{{ t('示例编号', 'Sample ID') }}</span><span>{{ t('判断依据', 'Basis') }}</span><span>{{ t('结果', 'Outcome') }}</span>
      </div>
      <article v-for="(row, index) in rows" :key="row.name" :class="{ filtered: reviewOnly && row.tone !== 'review' }">
        <button class="grid item" :aria-expanded="active === index" @click="active = active === index ? -1 : index">
          <strong>{{ row.name }}</strong><span>{{ row.agency }}</span><code>{{ row.id }}</code><span>{{ row.basis }}</span>
          <b :class="row.tone">{{ row.status }}</b>
          <app-icon class="arrow" :icon="ChevronDownOutline" :size="15" />
        </button>
        <p :class="{ closed: active !== index }">{{ row.evidence }}</p>
      </article>
    </section>
    <footer>{{ watermark }} · {{ t('本页不向任何机构发起查询。导出包含全部口径。', 'No lookups are made. Exports include all checks.') }}</footer>
  </main>
</template>

<style scoped>
.report { max-width: 1120px; padding: 24px 30px 44px; margin: auto; color: var(--qq-text); }
header, .brand, .tools, .tools button, .head { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
header, .head { justify-content: space-between; }
.brand { font-size: 20px; font-weight: 700; letter-spacing: -.5px; }
a, button { font: inherit; color: inherit; cursor: pointer; display: block; border: 0; text-decoration: none; background: transparent; }
.tools > * { border: 1px solid var(--qq-border-strong); padding: 7px 13px; border-radius: 7px; font-size: 13px; }
.tools > *:hover, .tools [aria-pressed=true] { border-color: var(--qq-primary); background: var(--qq-primary-soft); }
.tools .solid { color: white; background: #286984; border-color: #286984; }
.tools .solid:hover { background: #20556c; }
.intro { margin: 36px 0 24px; }
.mark, .review, .stats div:nth-child(3) b { color: var(--qq-accent); }
.mark { font-weight: 600; font-size: 13px; }
h1 { font-size: clamp(24px, 3.6vw, 36px); letter-spacing: -.04em; margin: 7px 0; line-height: 1.35; }
.meta, footer, .captions { font-size: 13px; color: var(--qq-text-dim); margin: 0; }
.stats, .matrix { border: 1px solid var(--qq-border); border-radius: 13px; background: var(--qq-surface); overflow: hidden; }
.stats { display: grid; grid-template-columns: repeat(5, 1fr); padding: 17px 0; margin-top: 23px; }
.stats div { padding: 0 16px; color: var(--qq-text-dim); font-size: 13px; }
.stats div + div { border-left: 1px solid var(--qq-border); }
.stats b { margin-right: 12px; font-size: 28px; line-height: 1.25; color: var(--qq-text); font-variant-numeric: tabular-nums; }
.verified, .stats div:nth-child(2) b { color: var(--qq-success); }
.head { padding: 16px 22px; }
h2 { font-size: 17px; margin: 0; }
.grid { display: grid; grid-template-columns: 1.25fr .8fr 1fr 1fr 1.25fr 18px; align-items: center; gap: 12px; text-align: left; padding: 12px 22px; width: 100%; }
.captions { background: var(--qq-surface-2); }
article { border-top: 1px solid var(--qq-border); }
.item { font-size: 14px; color: var(--qq-text-dim); }
.item:hover, .item[aria-expanded=true], article p { background: var(--qq-primary-softer); }
.item strong { color: var(--qq-text); font-weight: 600; }
.item b { font-size: 13px; width: fit-content; padding: 3px 9px; border: 1px solid currentColor; border-radius: 6px; font-weight: 500; }
.item[aria-expanded=true] .arrow { transform: rotate(180deg); }
code { font: 13px var(--qq-mono); }
article p { padding: 0 22px 16px; margin: 0; line-height: 1.7; color: var(--qq-text-dim); font-size: 13px; }
footer { text-align: center; margin-top: 20px; }
@media screen {
  .filtered, .closed { display: none; }
}
@media screen and (max-width: 820px) {
  .report { padding: 18px 14px 32px; }
  .stats { grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); row-gap: 14px; }
  .stats div { padding: 0 12px; }
  .stats b { font-size: 22px; }
  .stats div + div { border: none; }
  .captions { display: none; }
  .item { grid-template-columns: 1fr auto 18px; padding: 14px; gap: 5px 10px; font-size: 13px; }
  .item strong { grid-column: 1 / 3; }
  .item b { grid-column: 2; grid-row: 2; }
  .item .arrow { grid-column: 3; grid-row: 1; }
  .item code { grid-row: 3; }
  .item span:nth-child(4) { grid-column: 2 / 4; }
  .head { padding: 14px; }
  .tools { gap: 6px; }
  .tools > * { padding: 6px 8px; font-size: 12px; }
  article p { padding: 0 14px 14px; }
}
@media print {
  .report { padding: 0; }
  .tools, .arrow { display: none; }
  .intro { margin: 14px 0; }
  .stats, .matrix { overflow: visible; }
  .grid { gap: 6px; padding: 7px; font-size: 11px; }
  .item b, code { font-size: 10px; }
  article { break-inside: avoid; }
  article p { padding: 0 7px 8px; font-size: 11px; }
  .report, .report * { color: #16202a !important; background: white !important; }
}
</style>
