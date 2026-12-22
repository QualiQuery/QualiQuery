<script setup lang="ts">
import { computed } from 'vue'

import { NCard } from 'naive-ui'

import { SyncOutline } from '@vicons/ionicons5'

import AppIcon from '@/components/AppIcon.vue'
import { formatDuration } from '@/utils/datetime'

/**
 * 查询中的进度卡。
 *
 * 契约里 `POST /api/entity` 是**一次请求等到全量聚合结果**（没有 SSE / 分批返回），
 * 所以这里能给的最真实的东西只有三样：预计要打多少口径、正在跑哪些机构、已经等了多久。
 *
 * 明确不做的事（上一版被判为「假进度」）：
 * - 不显示「已完成 0 / 21」——那个 0 永远不会动，读完只会以为卡住了；
 * - 不画百分比进度条，只用不定长进度条表示「在跑」；
 * - 不把机构目录里的口径数说成结果口径数：那只是**估算上界**（同一 source
 *   服务多个口径时会被去重，实际会少），结果到达后由页面按
 *   「已查 N + 未查 M = 共 T」结算（见 grouping.buildCoverage）。
 *
 * 组件自身不做请求，也不阻塞页面：用户可以继续改输入、切页面。
 */
const props = withDefaults(
  defineProps<{
    keyword: string
    elapsedMs: number
    /** 已知要打的口径（来自机构目录），用于「正在跑哪些机构」 */
    targets?: { id: string; label: string; channels: number }[]
  }>(),
  { targets: () => [] },
)

/** 估算上界：机构目录里「可用」的口径总数（去重前） */
const estimatedChannels = computed(() => props.targets.reduce((sum, item) => sum + item.channels, 0))
const hasTargets = computed(() => props.targets.length > 0)
const elapsed = computed(() => formatDuration(props.elapsedMs))
</script>

<template>
  <n-card size="small" class="qq-progress-card">
    <div class="qq-progress-head">
      <span class="qq-progress-icon">
        <app-icon :icon="SyncOutline" :size="18" tone="primary" />
      </span>
      <div class="qq-progress-copy">
        <div class="qq-progress-title">
          正在并行查询各监管口径…
        </div>
        <div class="qq-small qq-soft">
          {{ keyword }} · 已等待 {{ elapsed }}
        </div>
      </div>
      <!-- 只说「预计最多」，不说「已完成 0」：聚合接口没有可读的中间进度 -->
      <span
        v-if="hasTargets"
        class="qq-progress-count"
        :title="`机构目录里共有 ${estimatedChannels} 个可用口径；同一数据源服务多个口径时会去重，实际会少一些。结果到达后按「已查 + 未查」结算。`"
      >
        预计最多 {{ estimatedChannels }} 个口径
      </span>
    </div>

    <!-- 不定长进度条：没有真实百分比就不要画一个会骗人的百分比 -->
    <div class="qq-progress-bar" role="progressbar" aria-valuetext="查询中">
      <span class="qq-progress-bar-run" />
    </div>

    <ul v-if="hasTargets" class="qq-progress-targets">
      <li v-for="(target, index) in targets" :key="target.id" class="qq-progress-target">
        <span class="qq-progress-dot" aria-hidden="true" :style="{ animationDelay: `${index * 120}ms` }" />
        <span class="qq-progress-target-name">{{ target.label }}</span>
        <span class="qq-small qq-soft">{{ target.channels }} 个口径</span>
      </li>
    </ul>

    <p class="qq-small qq-soft qq-progress-note">
      聚合接口一次返回全部结果，中间没有可读的进度，所以这里只显示「预计最多 N 个口径」与已等待时长。
      结果到达后，页面会按后端 <span class="qq-mono">summary</span> 结算成「已查 N + 按设计未查 M = 共 T 个口径」。
      各口径并行执行，慢源（药监局这类带风控的站点）可能要几十秒；这期间页面不会卡住，可以继续改输入或去别的页面。
    </p>
  </n-card>
</template>

<style scoped>
.qq-progress-card {
  border-radius: var(--qq-radius);
}

.qq-progress-head {
  display: flex;
  align-items: center;
  gap: 12px;
}

.qq-progress-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex: none;
  border-radius: 10px;
  background: var(--qq-primary-soft);
}

.qq-progress-icon :deep(svg) {
  animation: qq-spin 1.4s linear infinite;
}

.qq-progress-copy {
  min-width: 0;
  flex: 1;
}

.qq-progress-title {
  font-size: 14px;
  font-weight: 600;
  letter-spacing: -0.01em;
}

.qq-progress-count {
  flex: none;
  font-size: 12px;
  color: var(--qq-primary);
  background: var(--qq-primary-soft);
  border-radius: 999px;
  padding: 3px 11px;
  white-space: nowrap;
}

.qq-progress-bar {
  position: relative;
  height: 3px;
  margin: 14px 0 12px;
  border-radius: 999px;
  background: var(--qq-surface-2);
  overflow: hidden;
}

.qq-progress-bar-run {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 38%;
  border-radius: 999px;
  background: linear-gradient(90deg, transparent, var(--qq-primary), transparent);
  animation: qq-progress-run 1.6s ease-in-out infinite;
}

.qq-progress-targets {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 6px 18px;
}

.qq-progress-target {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  color: var(--qq-text-dim);
  min-width: 0;
}

.qq-progress-target-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--qq-text);
}

.qq-progress-dot {
  width: 6px;
  height: 6px;
  flex: none;
  border-radius: 50%;
  background: var(--qq-primary);
  /* 逐行错开的延迟在模板里按 index 设置，看起来是「都在跑」而不是「集体卡住」 */
  animation: qq-pulse 1.4s ease-in-out infinite;
}

.qq-progress-note {
  margin: 12px 0 0;
  line-height: 1.65;
}

@keyframes qq-spin {
  to {
    transform: rotate(360deg);
  }
}

@keyframes qq-progress-run {
  0% {
    left: -40%;
  }
  100% {
    left: 100%;
  }
}

@keyframes qq-pulse {
  0%,
  100% {
    opacity: 0.3;
    transform: scale(0.85);
  }
  50% {
    opacity: 1;
    transform: scale(1);
  }
}

@media (prefers-reduced-motion: reduce) {
  .qq-progress-icon :deep(svg),
  .qq-progress-bar-run,
  .qq-progress-dot {
    animation: none;
  }
}
</style>
