<script setup lang="ts">
import { computed } from 'vue'

import { useRouter } from 'vue-router'

import { NButton, NCard } from 'naive-ui'

import {
  ArrowForwardOutline,
  BanOutline,
  BulbOutline,
  ListOutline,
  SearchOutline,
} from '@vicons/ionicons5'

import AppIcon from '@/components/AppIcon.vue'

import type { EntityCoverage } from './grouping'

/**
 * 零结果总结卡（`total_records === 0` 时代替一堆一模一样的「负证据」卡）。
 *
 * 立这个组件的理由：查「不存在的测试公司」时，后端会返回 16 个口径全部
 * 「应答了但没有记录」，页面以前会铺 16 张同样的卡——用户读完只知道
 * 「什么都没有」，不知道下一步该干什么，也不知道「没有」到底能信几分。
 *
 * 现在只留一张卡，把三件事说清楚：
 * 1. 结论只有一句：本次没有查到任何资质；
 * 2. 三种可能原因分开展示（`0 条` 不等于 `没有资质`）；
 * 3. 两个出口：去机构速查页逐个试 / 展开未取到清单。
 */
const props = defineProps<{
  /** 主体名（解析出来的名字，不是原始查询词） */
  subject: string
  /** 原始查询词 */
  query: string
  coverage: EntityCoverage
  /** 应答了但没有记录的口径数 */
  negativeCount: number
  /** 打断明细是否已展开（由页面持有，按钮只做切换） */
  missingOpen: boolean
}>()

const emit = defineEmits<{
  (event: 'toggle-missing'): void
}>()

const router = useRouter()

/** 名称问题：输入既不是全称也不是统一社会信用代码时优先怀疑写法 */
const looksLikeShortName = computed(() => {
  const value = props.query.trim()
  if (!value) return false
  return !/^[0-9A-Z]{18}$/.test(value) && !/[（(]/.test(value) && value.length <= 8
})

function openQuickHome(): void {
  void router.push({ name: 'quick' })
}
</script>

<template>
  <n-card size="small" class="qq-zero-card">
    <div class="qq-zero-head">
      <span class="qq-zero-icon">
        <app-icon :icon="BanOutline" :size="18" tone="soft" />
      </span>
      <div class="qq-zero-copy">
        <h3 class="qq-zero-title">本次没有查到任何资质</h3>
        <p class="qq-zero-sub">
          <span class="qq-mono">{{ subject || query }}</span>
          <template v-if="subject && subject !== query"> · 查询词 <span class="qq-mono">{{ query }}</span></template>
        </p>
      </div>
    </div>

    <p class="qq-zero-lede">
      「0 条」只说明<strong>这次没查到</strong>，不等于<strong>这家公司没有资质</strong>。下面三种情况都长这样，
      按顺序排查一遍最省时间：
    </p>

    <ol class="qq-zero-reasons">
      <li :class="{ 'is-likely': looksLikeShortName }">
        <div class="qq-zero-reason-head">
          <app-icon :icon="SearchOutline" :size="13" tone="primary" />
          <b>名称写法对不上</b>
          <span v-if="looksLikeShortName" class="qq-zero-tag">最可能</span>
        </div>
        <p>
          你输入的是简称（{{ query }}）。各站点都按<strong>营业执照全称</strong>检索：
          换成全称「XX 有限公司」或者 18 位统一社会信用代码，命中率会明显不同。
        </p>
      </li>
      <li>
        <div class="qq-zero-reason-head">
          <app-icon :icon="BulbOutline" :size="13" tone="warning" />
          <b>站点拦截 / 需要人工</b>
        </div>
        <p>
          本次 {{ coverage.queried }} 个口径里，{{ coverage.ok }} 个正常应答（其中 {{ negativeCount }} 个是「查过了没有记录」），
          <template v-if="coverage.failed">{{ coverage.failed }} 个失败，</template>
          另有 {{ coverage.skipped }} 项按设计没跑。被风控拦截的口径会假装「查过了」，这类空结果不能当成「没有资质」。
        </p>
      </li>
      <li>
        <div class="qq-zero-reason-head">
          <app-icon :icon="ListOutline" :size="13" tone="soft" />
          <b>本来就还没有</b>
        </div>
        <p>
          新注册、未开展相关业务、或业务不需要行政许可的主体，确实一条记录都不会有。
          这种情况值得去「机构速查」按主管部门逐个确认一次。
        </p>
      </li>
    </ol>

    <div class="qq-zero-actions">
      <n-button size="small" type="primary" @click="openQuickHome">
        <template #icon>
          <app-icon :icon="ArrowForwardOutline" :size="14" />
        </template>
        去机构速查页逐个试
      </n-button>
      <n-button size="small" secondary @click="emit('toggle-missing')">
        <template #icon>
          <app-icon :icon="ListOutline" :size="14" />
        </template>
        {{ missingOpen ? '收起未取到清单' : '查看未取到清单' }}
      </n-button>
      <span class="qq-small qq-soft">
        口径：已查 {{ coverage.queried }} + 未查 {{ coverage.skipped }} = {{ coverage.total }}
      </span>
    </div>
  </n-card>
</template>

<style scoped>
.qq-zero-card {
  border-radius: var(--qq-radius);
}

.qq-zero-head {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.qq-zero-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  flex: none;
  border-radius: 9px;
  background: var(--qq-surface-2);
  border: 1px solid var(--qq-border);
}

.qq-zero-title {
  margin: 0;
  font-size: 16px;
  font-weight: 650;
  letter-spacing: -0.012em;
}

.qq-zero-sub {
  margin: 3px 0 0;
  font-size: 12px;
  color: var(--qq-text-soft);
  word-break: break-word;
}

.qq-zero-lede {
  margin: 12px 0 10px;
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--qq-text-dim);
}

.qq-zero-lede strong {
  color: var(--qq-text);
  font-weight: 600;
}

.qq-zero-reasons {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 10px;
}

.qq-zero-reasons li {
  padding: 10px 12px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
}

/* 「最可能」的那条用铜色边强调：让用户知道先查哪一条 */
.qq-zero-reasons li.is-likely {
  border-color: var(--qq-accent-edge);
  background: var(--qq-accent-soft);
}

.qq-zero-reason-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
}

.qq-zero-reason-head b {
  color: var(--qq-text);
  font-weight: 600;
}

.qq-zero-tag {
  font-size: 10.5px;
  line-height: 1.6;
  padding: 0 6px;
  border-radius: 999px;
  border: 1px solid var(--qq-accent-edge);
  color: var(--qq-accent);
}

.qq-zero-reasons p {
  margin: 5px 0 0;
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--qq-text-soft);
  word-break: break-word;
}

.qq-zero-reasons p strong {
  color: var(--qq-text-dim);
  font-weight: 600;
}

.qq-zero-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px dashed var(--qq-border);
}
</style>
