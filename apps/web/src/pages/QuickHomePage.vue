<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { useRouter } from 'vue-router'

import { NAlert, NButton, NCard, NSkeleton, useMessage } from 'naive-ui'

import { ArrowForwardOutline, GridOutline, RefreshOutline, SearchOutline } from '@vicons/ionicons5'

import type { Institution } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import { useInstitutionsStore } from '@/stores/institutions'
import { institutionSourceCount } from '@/utils/channels'
import { accentToneVar } from '@/styles/theme'

/**
 * `/quick` 机构卡片墙 —— 「轻量入口」的首页。
 *
 * 一个机构 = 一类监管口径的入口。卡片可点即进单条速查；
 * `available:false` 的机构渲染成灰卡并给 roadmap 提示，不跳转、不假装能查。
 */
const router = useRouter()
const message = useMessage()
const store = useInstitutionsStore()
const searchText = ref('')
const expandedIds = ref<string[]>([])

const loading = computed(() => store.loading && store.items.length === 0)

function channelCount(institution: Institution): { total: number; available: number } {
  const total = institution.channels?.length ?? 0
  const available = institution.channels.filter((channel) => channel.available).length
  return { total, available }
}

/** 卡片默认保持紧凑，但额外口径必须可发现、可展开、可直接进入。 */
const CHIP_LIMIT = 4

function visibleChannels(institution: Institution): Institution['channels'] {
  const channels = institution.channels ?? []
  return expandedIds.value.includes(institution.id) ? channels : channels.slice(0, CHIP_LIMIT)
}

function restChannels(institution: Institution): number {
  return Math.max(0, (institution.channels?.length ?? 0) - CHIP_LIMIT)
}

function toggleChannels(institutionId: string): void {
  expandedIds.value = expandedIds.value.includes(institutionId)
    ? expandedIds.value.filter((id) => id !== institutionId)
    : [...expandedIds.value, institutionId]
}

const searchMatches = computed(() => {
  const query = searchText.value.trim().toLocaleLowerCase().replace(/许可证$/, '').replace(/证照$/, '')
  if (!query) return []

  // 优先按单个口径命中，避免“工业和信息化部”的机构描述把该部门所有口径都误搜出来。
  const directMatches = store.items.flatMap((institution) =>
    institution.channels
      .filter((channel) => {
        const sourceText = (channel.sources ?? [])
          .flatMap((source) => [source.label, source.note, source.id])
          .join(' ')
        const channelText = [
          channel.id,
          channel.label,
          channel.desc,
          channel.placeholder,
          ...channel.caveats,
          sourceText,
        ]
          .join(' ')
          .toLocaleLowerCase()
        return channelText.includes(query)
      })
      .map((channel) => ({ institution, channel })),
  )
  if (directMatches.length) return directMatches

  // 只有事项级别没找到结果时才按部门名兜底展示该部门的全部口径。
  return store.items
    .filter((institution) =>
      [institution.label, institution.short, institution.desc].join(' ').toLocaleLowerCase().includes(query),
    )
    .flatMap((institution) => institution.channels.map((channel) => ({ institution, channel })))
})

function accentVar(institution: Institution): string {
  return accentToneVar(institution.accent)
}

function open(institution: Institution, channelId?: string): void {
  if (!institution.available) {
    const detail = institution.channels?.length
      ? `该机构下的 ${institution.channels.length} 个查询口径（${institution.channels
          .map((channel) => channel.label)
          .join(' / ')}）均未接入。`
      : '该机构尚未接入任何查询口径。'
    message.info(`${institution.label} 暂未接入：${detail}接入后会出现在这里，先去工作台查看已接入的数据源。`, {
      duration: 6000,
    })
    return
  }
  void router.push({
    name: 'quick-institution',
    params: { institutionId: institution.id },
    ...(channelId ? { query: { channel: channelId } } : {}),
  })
}

function goConsole(): void {
  void router.push({ name: 'console' })
}

onMounted(() => {
  void store.load()
})
</script>

<template>
  <div class="qq-page qq-quick-page">
    <header class="qq-quick-hero">
      <div class="qq-quick-hero-main">
        <div class="qq-quick-eyebrow">
          <app-icon :icon="SearchOutline" :size="14" tone="primary" />
          <span>速查</span>
        </div>
        <h1>查一条，立刻出结果</h1>
        <p>
          不用先知道主管部门。直接搜“增值电信许可证”“食品经营”或要查的企业/域名，
          我们会把你带到对应的查询入口；列表也支持按监管部门浏览。
        </p>
      </div>
      <div class="qq-quick-hero-side">
        <div class="qq-quick-stats">
          <span class="qq-quick-stat">
            <b>{{ store.availableItems.length }}</b>
            <span>/ {{ store.items.length }} 家机构</span>
          </span>
          <span class="qq-quick-stat">
            <b>{{ store.channelStats.available }}</b>
            <span>/ {{ store.channelStats.total }} 个口径</span>
          </span>
        </div>
        <button type="button" class="qq-console-link" @click="goConsole">
          <app-icon :icon="GridOutline" :size="14" />
          <span>去工作台</span>
          <app-icon :icon="ArrowForwardOutline" :size="13" />
        </button>
      </div>
    </header>

    <section class="qq-discovery" aria-label="按事项查找入口">
      <label class="qq-discovery-label" for="quick-discovery-search">你想查什么？</label>
      <input
        id="quick-discovery-search"
        v-model="searchText"
        class="qq-discovery-input"
        type="search"
        autocomplete="off"
        placeholder="输入事项、证照名称、机构或查询对象，例如：增值电信许可证"
      />
      <div v-if="searchText.trim()" class="qq-discovery-results" aria-live="polite">
        <button
          v-for="match in searchMatches"
          :key="`${match.institution.id}:${match.channel.id}`"
          type="button"
          class="qq-discovery-result"
          :disabled="!match.institution.available || !match.channel.available"
          @click="open(match.institution, match.channel.id)"
        >
          <span class="qq-discovery-result-main">
            <b>{{ match.channel.label }}</b>
            <span>{{ match.channel.desc }}</span>
          </span>
          <span class="qq-discovery-result-owner">{{ match.institution.short }} · {{ match.institution.label }}</span>
          <app-icon :icon="ArrowForwardOutline" :size="15" tone="soft" />
        </button>
        <p v-if="searchMatches.length === 0" class="qq-discovery-empty">
          没找到完全匹配的口径。试试更短的事项名，或按下面的部门卡片浏览。
        </p>
      </div>
      <p v-else class="qq-discovery-hint">支持查事项名、证照名、机构名、域名、企业名称等关键词。</p>
    </section>

    <n-alert v-if="store.error" type="error" :show-icon="true">
      <div class="qq-row" style="justify-content: space-between; gap: 12px">
        <span>{{ store.error }}</span>
        <n-button size="tiny" secondary @click="store.load(true)">重试</n-button>
      </div>
    </n-alert>

    <div v-if="loading" class="qq-inst-grid">
      <n-card v-for="index in 6" :key="index" size="small" class="qq-inst-skeleton">
        <n-skeleton text style="width: 40%" />
        <n-skeleton text :repeat="2" style="margin-top: 10px" />
        <n-skeleton text style="width: 64%; margin-top: 12px" />
      </n-card>
    </div>

    <n-card v-else-if="store.items.length === 0 && !store.error" size="small">
      <div class="qq-empty-block">
        <app-icon :icon="SearchOutline" :size="22" tone="soft" />
        <div class="qq-empty-title">后端没有返回任何机构</div>
        <p class="qq-small qq-soft">机构目录来自 GET /api/institutions。后端接入后这里会自动出现入口。</p>
        <n-button size="small" secondary @click="store.load(true)">
          <template #icon>
            <app-icon :icon="RefreshOutline" :size="15" />
          </template>
          重新加载
        </n-button>
      </div>
    </n-card>

    <div v-else-if="!searchText.trim()" class="qq-inst-grid">
      <article
        v-for="institution in store.items"
        :key="institution.id"
        class="qq-inst-card"
        :class="{ 'is-pending': !institution.available }"
        :style="{ '--inst-accent': accentVar(institution) }"
      >
        <span class="qq-inst-rail" aria-hidden="true" />

        <button type="button" class="qq-inst-main" :disabled="!institution.available" @click="open(institution)">
          <span class="qq-inst-head">
            <span class="qq-inst-title">
              <span class="qq-inst-name">{{ institution.label }}</span>
              <span class="qq-inst-short">{{ institution.short }}</span>
            </span>
            <span v-if="!institution.available" class="qq-muted-badge">未接入</span>
            <app-icon v-else :icon="ArrowForwardOutline" :size="15" tone="soft" class="qq-inst-arrow" />
          </span>
          <span class="qq-inst-desc">{{ institution.desc }}</span>
        </button>

        <div class="qq-inst-chips">
          <button
            v-for="channel in visibleChannels(institution)"
            :key="channel.id"
            type="button"
            class="qq-inst-chip"
            :class="{ 'is-off': !channel.available || !institution.available }"
            :disabled="!channel.available || !institution.available"
            :title="channel.desc"
            @click="open(institution, channel.id)"
          >
            {{ channel.label }}
          </button>
          <span v-if="!institution.channels.length" class="qq-small qq-soft">口径未公开</span>
          <button
            v-if="restChannels(institution)"
            type="button"
            class="qq-chip-more"
            :aria-expanded="expandedIds.includes(institution.id)"
            @click="toggleChannels(institution.id)"
          >
            {{ expandedIds.includes(institution.id) ? '收起' : `显示另外 ${restChannels(institution)} 个口径` }}
          </button>
        </div>

        <div class="qq-inst-foot">
          <span class="qq-small qq-soft">
            {{ channelCount(institution).available }} / {{ channelCount(institution).total }} 个口径可用
            · {{ institutionSourceCount(institution) }} 个数据源
          </span>
          <span v-if="institution.available" class="qq-inst-dot" aria-hidden="true" />
        </div>
      </article>
    </div>
  </div>
</template>

<style scoped>
.qq-quick-page {
  gap: 24px;
}

.qq-quick-hero {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 24px;
  flex-wrap: wrap;
  padding-top: 4px;
}

.qq-quick-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--qq-primary);
  margin-bottom: 10px;
}

.qq-quick-hero-main h1 {
  margin: 0 0 10px;
  font-size: 26px;
  line-height: 1.32;
  font-weight: 660;
  letter-spacing: -0.022em;
}

.qq-quick-hero-main p {
  margin: 0;
  max-width: 660px;
  font-size: 13.5px;
  line-height: 1.75;
  color: var(--qq-text-dim);
}

.qq-quick-hero-side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 10px;
}

.qq-quick-stats {
  display: flex;
  align-items: center;
  gap: 18px;
}

.qq-quick-stat {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  font-size: 11.5px;
  color: var(--qq-text-soft);
}

.qq-quick-stat b {
  font-size: 18px;
  font-weight: 660;
  color: var(--qq-text);
  letter-spacing: -0.01em;
}

.qq-console-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid var(--qq-border);
  background: var(--qq-surface-2);
  color: var(--qq-text-dim);
  font-size: 12px;
  font-family: inherit;
  padding: 5px 11px;
  border-radius: 999px;
  cursor: pointer;
  transition: all 0.16s ease;
}

.qq-console-link:hover {
  border-color: var(--qq-primary-edge);
  color: var(--qq-primary);
  background: var(--qq-primary-soft);
}

/* 任务搜索：用户按自己知道的事项找入口，不必先猜主管部门。 */
.qq-discovery {
  position: relative;
  display: grid;
  gap: 8px;
  max-width: 850px;
  padding: 16px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius);
  background: var(--qq-surface);
}

.qq-discovery-label {
  font-size: 13px;
  font-weight: 650;
}

.qq-discovery-input {
  width: 100%;
  min-height: 44px;
  box-sizing: border-box;
  padding: 0 14px;
  border: 1px solid var(--qq-border-strong);
  border-radius: 10px;
  background: var(--qq-surface-2);
  color: var(--qq-text);
  font: inherit;
  outline: none;
  transition: border-color .16s ease, box-shadow .16s ease;
}

.qq-discovery-input:focus {
  border-color: var(--qq-primary);
  box-shadow: 0 0 0 3px var(--qq-primary-soft);
}

.qq-discovery-input::placeholder,
.qq-discovery-hint,
.qq-discovery-empty { color: var(--qq-text-soft); }
.qq-discovery-hint,
.qq-discovery-empty { margin: 0; font-size: 11.5px; line-height: 1.55; }
.qq-discovery-results { display: grid; gap: 5px; }
.qq-discovery-result {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--qq-border);
  border-radius: 9px;
  background: var(--qq-surface-2);
  color: var(--qq-text);
  text-align: left;
  font: inherit;
  cursor: pointer;
}
.qq-discovery-result:hover:not(:disabled) { border-color: var(--qq-primary-edge); background: var(--qq-primary-softer); }
.qq-discovery-result:disabled { opacity: .55; cursor: not-allowed; }
.qq-discovery-result:focus-visible { outline: 2px solid var(--qq-primary); outline-offset: 2px; }
.qq-discovery-result-main { display: grid; gap: 2px; min-width: 0; }
.qq-discovery-result-main b { font-size: 12.5px; }
.qq-discovery-result-main span,
.qq-discovery-result-owner { color: var(--qq-text-soft); font-size: 11px; }

/* ---------------- 卡片墙：1 / 2 / 3 / 4 列 ---------------- */

.qq-inst-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 14px;
}

@media (min-width: 680px) {
  .qq-inst-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (min-width: 1040px) {
  .qq-inst-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (min-width: 1340px) {
  .qq-inst-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

.qq-inst-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px 16px 14px 18px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius);
  background: var(--qq-surface);
  text-align: left;
  color: var(--qq-text);
  overflow: hidden;
  transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease;
}

/* 左侧 2px 强调条：用机构自带的 accent 色名，未接入时退成中性边框色 */
.qq-inst-rail {
  position: absolute;
  left: 0;
  top: 14px;
  bottom: 14px;
  width: 2px;
  border-radius: 999px;
  background: var(--inst-accent);
  opacity: 0.85;
}

.qq-inst-card:hover {
  border-color: var(--qq-primary-edge);
  box-shadow: var(--qq-shadow);
  transform: translateY(-1px);
}

.qq-inst-card:focus-visible {
  outline: none;
  border-color: var(--qq-primary);
  box-shadow: 0 0 0 3px var(--qq-primary-soft);
}

.qq-inst-card.is-pending {
  background: var(--qq-surface-2);
}

.qq-inst-card.is-pending .qq-inst-rail {
  background: var(--qq-border-strong);
  opacity: 1;
}

.qq-inst-card.is-pending:hover {
  border-color: var(--qq-border-strong);
  box-shadow: none;
  transform: none;
}

.qq-inst-card.is-pending .qq-inst-name {
  color: var(--qq-text-dim);
}

.qq-inst-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.qq-inst-title {
  display: flex;
  align-items: baseline;
  gap: 7px;
  flex-wrap: wrap;
  min-width: 0;
}

.qq-inst-name {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
  letter-spacing: -0.01em;
}

.qq-inst-short {
  font-size: 11.5px;
  color: var(--qq-text-soft);
  white-space: nowrap;
}

.qq-inst-arrow {
  flex: none;
  transition: transform 0.16s ease;
}

.qq-inst-card:hover .qq-inst-arrow {
  transform: translateX(2px);
}

.qq-inst-desc {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--qq-text-dim);
  min-height: 20px;
}

.qq-inst-chips {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.qq-inst-chip {
  font-size: 11.5px;
  line-height: 1.7;
  padding: 1px 8px;
  border-radius: 6px;
  background: var(--qq-primary-softer);
  color: var(--qq-primary);
  border: 1px solid transparent;
  white-space: nowrap;
  cursor: pointer;
}
.qq-inst-chip:hover:not(:disabled) { border-color: var(--qq-primary-edge); }
.qq-inst-chip:disabled { cursor: default; opacity: .65; }
.qq-chip-more {
  padding: 2px 6px;
  border: 0;
  background: transparent;
  color: var(--qq-primary);
  font: inherit;
  font-size: 11.5px;
  cursor: pointer;
}
.qq-chip-more:hover { text-decoration: underline; }

.qq-inst-chip.is-off {
  background: transparent;
  border-color: var(--qq-border);
  color: var(--qq-text-soft);
  text-decoration: line-through;
  text-decoration-color: var(--qq-border-strong);
}

.qq-inst-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: auto;
  padding-top: 10px;
  border-top: 1px dashed var(--qq-border);
}

.qq-inst-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--qq-accent);
  box-shadow: 0 0 0 3px var(--qq-accent-soft);
}

.qq-inst-skeleton {
  pointer-events: none;
}

.qq-empty-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 32px 16px;
  text-align: center;
}

.qq-empty-title {
  font-size: 14px;
  font-weight: 600;
}

.qq-empty-block p {
  margin: 0 0 6px;
  line-height: 1.7;
}

@media (max-width: 680px) {
  .qq-discovery-result { grid-template-columns: minmax(0, 1fr) auto; }
  .qq-discovery-result-owner { grid-column: 1 / 2; }
  .qq-discovery-result > :last-child { grid-column: 2 / 3; grid-row: 1 / 3; }
}

@media (max-width: 900px) {
  .qq-quick-hero {
    align-items: flex-start;
  }

  .qq-quick-hero-main h1 {
    font-size: 21px;
  }

  .qq-quick-hero-side {
    align-items: flex-start;
  }
}
</style>
