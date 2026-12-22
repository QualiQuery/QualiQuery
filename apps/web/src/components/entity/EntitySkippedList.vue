<script setup lang="ts">
import { computed } from 'vue'

import { useRouter } from 'vue-router'

import { NCard, NTag } from 'naive-ui'

import { ArrowForwardOutline, EyeOffOutline, OpenOutline } from '@vicons/ionicons5'

import AppIcon from '@/components/AppIcon.vue'

import type { EntityCoverage } from './grouping'
import type { EntitySkipView } from './skips'

/**
 * 「本次未查询」：后端按设计跳过的口径。
 *
 * 为什么这一块必须存在：用户查「腾讯」最想看的营业执照 / 处罚记录，
 * 恰好落在「市场监管 · 企业信用信息」——那条按设计**没有自动查**。
 * 以前页面一个字都不说，用户会以为自己「查完了、确实没有」，这是最坏的一种误导。
 *
 * 所以这里做三件事：
 * 1. 一句人话交代「为什么这里没有结果」（按设计没查，不是没有）；
 * 2. 每条给「机构 · 口径 + 原因」，原因已由 skips.ts 翻成人话；
 * 3. 每条给一个能点到的机构速查入口，不让用户自己去找在哪个网站。
 *
 * 数字口径与「未取到」一致：本块条数 = `coverage.skipped`，
 * 口径总数 = 已查 + 未查（见 grouping.buildCoverage）。
 */
const props = defineProps<{
  items: EntitySkipView[]
  coverage: EntityCoverage
}>()

const router = useRouter()

const count = computed(() => props.items.length)
const linkable = computed(() => props.items.filter((item) => item.quickLink).length)

function openQuick(item: EntitySkipView): void {
  if (!item.quickLink) return
  void router.push(item.quickLink)
}

/** 全部能跳转时给一个「逐条去查」的总入口 */
function openFirstQuick(): void {
  const first = props.items.find((item) => item.quickLink)
  if (first) openQuick(first)
}
</script>

<template>
  <n-card size="small" class="qq-skip-card">
    <div class="qq-skip-head">
      <app-icon :icon="EyeOffOutline" :size="15" tone="warning" />
      <h3 class="qq-skip-title">本次未查询</h3>
      <span class="qq-skip-count">{{ count }} 项</span>
    </div>

    <p class="qq-skip-lede">
      这 {{ count }} 项按设计没有自动查询，需要你手动去对应站点查
      <template v-if="count">（口径总数 = 已查 {{ coverage.queried }} + 未查 {{ count }} = {{ coverage.total }}）</template>
      。
      <span class="qq-soft">这些不是「没有资质」，只是聚合查询不代跑它们。</span>
    </p>

    <ul class="qq-skip-list">
      <li v-for="item in items" :key="item.key" class="qq-skip-item" :class="`is-${item.tag}`">
        <div class="qq-skip-row">
          <span class="qq-skip-target">
            <span class="qq-skip-inst">{{ item.institution }}</span>
            <span class="qq-skip-dot">·</span>
            <span class="qq-skip-channel">{{ item.channel }}</span>
          </span>
          <n-tag size="tiny" :bordered="false" :type="item.tag === 'manual' ? 'warning' : 'info'">
            {{ item.tagLabel }}
          </n-tag>
          <span v-if="item.institutionFull" class="qq-small qq-soft">{{ item.institutionFull }}</span>
          <button
            v-if="item.quickLink"
            type="button"
            class="qq-skip-link"
            :title="`去 ${item.institution} 的「${item.channel}」口径查一遍`"
            @click="openQuick(item)"
          >
            去机构速查页
            <app-icon :icon="ArrowForwardOutline" :size="12" />
          </button>
          <span v-else class="qq-small qq-soft qq-skip-nolink" title="机构目录里没有这个口径，无法直达">
            （目录里没有该口径）
          </span>
        </div>
        <p class="qq-skip-reason">{{ item.reason }}</p>
      </li>
    </ul>

    <div v-if="linkable" class="qq-skip-foot">
      <span class="qq-small qq-soft">
        {{ linkable }} 项可以直接跳到对应的机构速查页；到那里填同一个查询词即可，验证码也在那一页输。
      </span>
      <button type="button" class="qq-skip-foot-link" @click="openFirstQuick">
        <app-icon :icon="OpenOutline" :size="12" />
        打开第一个速查页
      </button>
    </div>
  </n-card>
</template>

<style scoped>
.qq-skip-card {
  border-radius: var(--qq-radius);
}

.qq-skip-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
}

.qq-skip-title {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
  letter-spacing: -0.01em;
}

.qq-skip-count {
  font-size: 12px;
  color: var(--qq-accent);
  background: var(--qq-accent-soft);
  border: 1px solid var(--qq-accent-edge);
  border-radius: 999px;
  padding: 1px 9px;
  white-space: nowrap;
}

.qq-skip-lede {
  margin: 8px 0 12px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--qq-text-dim);
}

.qq-skip-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.qq-skip-item {
  padding: 9px 12px;
  border: 1px solid var(--qq-border);
  /* 左侧一条铜色：与「未取到」的橙色（失败）、蓝色（负证据）区分开 */
  border-left: 2px solid var(--qq-accent);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
}

.qq-skip-row {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
  font-size: 12.5px;
}

.qq-skip-target {
  display: inline-flex;
  align-items: baseline;
  gap: 5px;
  min-width: 0;
}

.qq-skip-inst {
  font-weight: 600;
  color: var(--qq-text);
}

.qq-skip-dot,
.qq-skip-channel {
  color: var(--qq-text-dim);
}

.qq-skip-link {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  border: 1px solid var(--qq-accent-edge);
  background: var(--qq-accent-soft);
  color: var(--qq-accent);
  font: inherit;
  font-size: 11.5px;
  line-height: 1.6;
  padding: 1px 9px;
  border-radius: 999px;
  cursor: pointer;
  transition: all 0.15s ease;
  white-space: nowrap;
}

.qq-skip-link:hover {
  filter: brightness(1.08);
  text-decoration: none;
}

.qq-skip-nolink {
  margin-left: auto;
}

.qq-skip-reason {
  margin: 5px 0 0;
  font-size: 11.5px;
  line-height: 1.65;
  color: var(--qq-text-soft);
  word-break: break-word;
}

.qq-skip-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--qq-border);
}

.qq-skip-foot-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: none;
  background: transparent;
  color: var(--qq-primary);
  font: inherit;
  font-size: 11.5px;
  cursor: pointer;
  padding: 0;
}

.qq-skip-foot-link:hover {
  text-decoration: underline;
}

@media (max-width: 700px) {
  .qq-skip-link {
    margin-left: 0;
  }
}
</style>
