<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NAlert, NButton, NInput, NProgress, NSelect, NTag, type SelectOption } from 'naive-ui'
import { PulseOutline, RefreshOutline } from '@vicons/ionicons5'
import type { Source } from '@/api/types'
import CategoryTag from '@/components/CategoryTag.vue'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import { useSourcesStore } from '@/stores/sources'
import { formatRelative } from '@/utils/datetime'
import { percent } from '@/utils/format'
import AppIcon from '@/components/AppIcon.vue'

const sources = useSourcesStore()
const search = ref('')
const channelFilter = ref('all')
const healthFilter = ref('all')
const expandedIds = ref<string[]>([])

const channelOptions: SelectOption[] = [
  { label: '全部类型', value: 'all' },
  { label: '实时查询', value: 'lookup' },
  { label: '名单索引', value: 'index' },
]
const healthOptions: SelectOption[] = [
  { label: '全部状态', value: 'all' },
  { label: '稳定（≥85%）', value: 'healthy' },
  { label: '波动（60–84%）', value: 'warning' },
  { label: '异常（<60%）', value: 'error' },
  { label: '尚无观测', value: 'untested' },
]

onMounted(() => {
  void sources.load()
})

const weightedRate = computed(() => {
  const total = sources.items.reduce((sum, source) => sum + source.health.total, 0)
  if (!total) return 0
  return sources.items.reduce((sum, source) => sum + source.health.ok_rate * source.health.total, 0) / total
})

function stateOf(source: Source): 'healthy' | 'warning' | 'error' | 'untested' {
  if (!source.health.total) return 'untested'
  if (source.health.ok_rate >= 0.85) return 'healthy'
  if (source.health.ok_rate >= 0.6) return 'warning'
  return 'error'
}

function stateLabel(source: Source): string {
  const state = stateOf(source)
  if (state === 'untested') return '尚无观测'
  if (state === 'healthy') return '稳定'
  if (state === 'warning') return '有波动'
  return '需关注'
}

function progressStatus(rate: number): 'success' | 'warning' | 'error' {
  if (rate >= 0.85) return 'success'
  if (rate >= 0.6) return 'warning'
  return 'error'
}

function channelLabel(source: Source): string {
  return source.channel === 'index' ? '名单索引' : '实时查询'
}

function requiresLabel(requirement: string): string {
  if (requirement.startsWith('captcha:')) return `${requirement.slice(8)} 验证码`
  if (requirement === 'proxy') return '必须代理'
  if (requirement === 'proxy?') return '可选代理'
  if (requirement === 'login') return '需要登录'
  if (requirement === 'http') return 'HTTP 客户端'
  // 桌面安装包**不内置**浏览器内核：标清楚，别让人以为是自己网络的问题
  if (requirement === 'browser') return '浏览器内核（桌面版未内置）'
  if (requirement === 'manual_once') return '需人工过码'
  return requirement
}

const filteredSources = computed(() => {
  const query = search.value.trim().toLocaleLowerCase()
  return sources.items.filter((source) => {
    if (channelFilter.value !== 'all' && source.channel !== channelFilter.value) return false
    if (healthFilter.value !== 'all' && stateOf(source) !== healthFilter.value) return false
    if (!query) return true
    const text = [source.label, source.id, ...source.categories, ...source.requires, ...source.caveats]
      .join(' ')
      .toLocaleLowerCase()
    return text.includes(query)
  })
})

function toggle(sourceId: string): void {
  expandedIds.value = expandedIds.value.includes(sourceId)
    ? expandedIds.value.filter((id) => id !== sourceId)
    : [...expandedIds.value, sourceId]
}
</script>

<template>
  <div class="qq-page qq-source-page">
    <page-header
      title="数据源"
      subtitle="快速看覆盖范围、源站类型和近期可用性。展开单个数据源可查看依赖条件与具体限制。"
    >
      <div class="qq-source-summary">
        <span><b>{{ sources.items.length }}</b> 个数据源</span>
        <span><b>{{ sources.lookupSources.length }}</b> 个实时查询</span>
        <span><b>{{ sources.indexSources.length }}</b> 个名单索引</span>
        <span><b>{{ sources.coveredCategories.length }}</b> 类资质覆盖</span>
        <span v-if="sources.items.some((item) => item.health.total > 0)">
          <b>{{ percent(weightedRate) }}</b> 加权成功率
        </span>
        <span v-else>尚无运行观测</span>
      </div>
      <template #actions>
        <n-button size="small" secondary :loading="sources.loading" @click="sources.load(true)">
          <template #icon><app-icon :icon="RefreshOutline" /></template>
          刷新状态
        </n-button>
      </template>
    </page-header>

    <n-alert v-if="sources.error" type="error" :show-icon="true">
      <div class="qq-row" style="justify-content: space-between; gap: 12px">
        <span>{{ sources.error }}</span>
        <n-button size="tiny" @click="sources.load(true)">重试</n-button>
      </div>
    </n-alert>

    <section class="qq-source-controls" aria-label="筛选数据源">
      <n-input v-model:value="search" clearable placeholder="搜索数据源、资质类别或依赖，例如：验证码、食品" />
      <n-select v-model:value="channelFilter" :options="channelOptions" />
      <n-select v-model:value="healthFilter" :options="healthOptions" />
      <span class="qq-source-count">显示 {{ filteredSources.length }} / {{ sources.items.length }}</span>
    </section>

    <div v-if="sources.loading && sources.items.length === 0" class="qq-source-skeleton">
      <div v-for="index in 6" :key="index" class="qq-source-skeleton-row" />
    </div>

    <n-alert v-else-if="filteredSources.length === 0" type="default" :show-icon="false">
      <empty-state
        :description="sources.items.length ? '没有匹配的数据源，试试清空搜索或筛选条件' : '后端尚未注册数据源'"
      >
        <template v-if="sources.items.length === 0" #action>
          <n-button size="small" @click="sources.load(true)">重新加载</n-button>
        </template>
      </empty-state>
    </n-alert>

    <div v-else class="qq-source-list" role="list">
      <article v-for="source in filteredSources" :key="source.id" class="qq-source-item" role="listitem">
        <button
          type="button"
          class="qq-source-row"
          :aria-expanded="expandedIds.includes(source.id)"
          @click="toggle(source.id)"
        >
          <span class="qq-source-identity">
            <span class="qq-source-name">{{ source.label }}</span>
            <span class="qq-source-id qq-mono">{{ source.id }}</span>
          </span>
          <span class="qq-source-kind" :class="`is-${source.channel}`">{{ channelLabel(source) }}</span>
          <span class="qq-source-health">
            <span class="qq-source-health-main">
              <app-icon :icon="PulseOutline" :size="14" />
              <b v-if="source.health.total">{{ percent(source.health.ok_rate) }}</b>
              <b v-else>—</b>
              <span>{{ stateLabel(source) }}</span>
            </span>
            <n-progress
              v-if="source.health.total"
              type="line"
              :percentage="Math.round(source.health.ok_rate * 100)"
              :status="progressStatus(source.health.ok_rate)"
              :height="4"
              :show-indicator="false"
            />
          </span>
          <span class="qq-source-row-meta">
            <span>{{ source.health.total }} 次观测</span>
            <span>{{ source.categories.length }} 类覆盖</span>
          </span>
          <span class="qq-source-expand">{{ expandedIds.includes(source.id) ? '收起' : '详情' }}</span>
        </button>

        <div v-if="expandedIds.includes(source.id)" class="qq-source-details">
          <section>
            <h3>覆盖资质</h3>
            <div class="qq-source-tags">
              <category-tag v-for="category in source.categories" :key="category" :category="category" short />
              <span v-if="source.categories.length === 0" class="qq-small qq-soft">未声明覆盖类别</span>
            </div>
          </section>
          <section>
            <h3>运行条件</h3>
            <div class="qq-source-tags">
              <n-tag v-for="requirement in source.requires" :key="requirement" size="tiny" :bordered="false" type="warning">
                {{ requiresLabel(requirement) }}
              </n-tag>
              <span v-if="source.requires.length === 0" class="qq-small qq-soft">无额外依赖</span>
            </div>
          </section>
          <section class="qq-source-detail-metrics">
            <h3>查询与缓存</h3>
            <p>{{ source.channel === 'index' ? '从公开名单/批次构建本地索引，适合批量检索历史公开记录。' : '向源站进行实时查询，可能受验证码、代理和源站限流影响。' }}</p>
            <p>缓存有效期：{{ source.ttl_days }} 天</p>
            <p>最近成功：{{ source.health.last_ok ? formatRelative(source.health.last_ok) : '暂无记录' }}</p>
          </section>
          <section v-if="source.health.last_error" class="qq-source-detail-error">
            <h3>最近错误</h3>
            <p>{{ source.health.last_error }}</p>
          </section>
          <section v-if="source.caveats.length" class="qq-source-detail-caveats">
            <h3>已知限制</h3>
            <ul><li v-for="caveat in source.caveats" :key="caveat">{{ caveat }}</li></ul>
          </section>
        </div>
      </article>
    </div>
  </div>
</template>

<style scoped>
.qq-source-page { gap: 18px; }
.qq-source-summary { display: flex; flex-wrap: wrap; gap: 8px 18px; margin-top: 10px; color: var(--qq-text-soft); font-size: 11.5px; }
.qq-source-summary b { color: var(--qq-text); font-size: 14px; font-weight: 650; margin-right: 3px; }
.qq-source-controls { display: grid; grid-template-columns: minmax(240px, 1fr) 170px 190px auto; align-items: center; gap: 10px; }
.qq-source-count { color: var(--qq-text-soft); font-size: 11.5px; text-align: right; white-space: nowrap; }
.qq-source-list { display: grid; border: 1px solid var(--qq-border); border-radius: var(--qq-radius); background: var(--qq-surface); overflow: hidden; }
.qq-source-item + .qq-source-item { border-top: 1px solid var(--qq-border); }
.qq-source-row {
  display: grid;
  grid-template-columns: minmax(190px, 1.35fr) 110px minmax(130px, .8fr) 125px 48px;
  align-items: center;
  gap: 16px;
  width: 100%;
  min-height: 72px;
  padding: 12px 16px;
  border: 0;
  background: transparent;
  color: var(--qq-text);
  text-align: left;
  font: inherit;
  cursor: pointer;
}
.qq-source-row:hover { background: var(--qq-surface-2); }
.qq-source-row:focus-visible { outline: 2px solid var(--qq-primary); outline-offset: -2px; }
.qq-source-identity { display: grid; gap: 4px; min-width: 0; }
.qq-source-name { font-size: 13px; font-weight: 650; }
.qq-source-id { color: var(--qq-text-soft); font-size: 10.5px; overflow-wrap: anywhere; }
.qq-source-kind { width: max-content; padding: 3px 8px; border-radius: 999px; background: var(--qq-primary-softer); color: var(--qq-primary); font-size: 10.5px; white-space: nowrap; }
.qq-source-kind.is-index { background: var(--qq-surface-2); color: var(--qq-info); }
.qq-source-health { display: grid; gap: 5px; }
.qq-source-health-main { display: flex; align-items: center; gap: 6px; color: var(--qq-text-soft); font-size: 10.5px; }
.qq-source-health-main :deep(.n-icon) { color: var(--qq-primary); }
.qq-source-health-main b { color: var(--qq-text); font-size: 13px; }
.qq-source-row-meta { display: grid; gap: 4px; color: var(--qq-text-soft); font-size: 10.5px; }
.qq-source-expand { color: var(--qq-primary); font-size: 11px; text-align: right; }
.qq-source-details { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px 24px; padding: 16px 20px 18px; border-top: 1px solid var(--qq-border); background: var(--qq-surface-2); }
.qq-source-details section { min-width: 0; }
.qq-source-details h3 { margin: 0 0 7px; color: var(--qq-text-soft); font-size: 10.5px; font-weight: 650; text-transform: uppercase; letter-spacing: .04em; }
.qq-source-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.qq-source-details p, .qq-source-details ul { margin: 0; color: var(--qq-text-dim); font-size: 11.5px; line-height: 1.6; }
.qq-source-detail-metrics { display: grid; align-content: start; gap: 4px; }
.qq-source-detail-caveats { grid-column: 1 / -1; }
.qq-source-detail-caveats ul { padding-left: 18px; }
.qq-source-detail-error p { color: var(--qq-danger); }
.qq-source-skeleton { display: grid; gap: 8px; }
.qq-source-skeleton-row { height: 72px; border: 1px solid var(--qq-border); border-radius: 10px; background: var(--qq-surface-2); }

@media (max-width: 900px) {
  .qq-source-controls { grid-template-columns: 1fr 1fr; }
  .qq-source-controls :first-child { grid-column: 1 / -1; }
  .qq-source-count { text-align: left; }
  .qq-source-row { grid-template-columns: minmax(0, 1fr) auto auto; gap: 8px 12px; }
  .qq-source-identity { grid-column: 1 / 2; }
  .qq-source-kind { grid-column: 2 / 3; }
  .qq-source-health { grid-column: 1 / 2; }
  .qq-source-row-meta { grid-column: 2 / 3; }
  .qq-source-expand { grid-column: 3 / 4; grid-row: 1 / 3; }
  .qq-source-details { grid-template-columns: 1fr; gap: 14px; }
  .qq-source-detail-caveats { grid-column: auto; }
}
@media (max-width: 520px) {
  .qq-source-controls { grid-template-columns: 1fr; }
  .qq-source-controls :first-child { grid-column: auto; }
  .qq-source-row { grid-template-columns: minmax(0, 1fr) auto; }
  .qq-source-kind, .qq-source-health, .qq-source-row-meta { grid-column: 1 / 2; }
  .qq-source-row-meta { display: flex; gap: 12px; }
  .qq-source-expand { grid-column: 2 / 3; grid-row: 1 / 4; }
}
</style>
