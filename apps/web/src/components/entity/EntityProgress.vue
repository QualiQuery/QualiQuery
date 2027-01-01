<script setup lang="ts">
import { computed } from 'vue'

import { NCard } from 'naive-ui'

import { SyncOutline } from '@vicons/ionicons5'

import AppIcon from '@/components/AppIcon.vue'
import { formatDuration } from '@/utils/datetime'

// 查询只返回最终结果，中途显示估算口径和已等待时间。
const props = defineProps<{ keyword: string; elapsedMs: number; planned?: number }>()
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
      <span v-if="planned != null" class="qq-progress-count">预计 {{ planned }} 个查询任务</span>
    </div>

    <!-- 不定长进度条：没有真实百分比就不要画一个会骗人的百分比 -->
    <div class="qq-progress-bar" role="progressbar" aria-valuetext="查询中">
      <span class="qq-progress-bar-run" />
    </div>

    <p class="qq-small qq-soft qq-progress-note">
      实际范围取决于主体解析和数据可用性。部分来源需要几十秒，结果将一并显示。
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

@media (prefers-reduced-motion: reduce) {
  .qq-progress-icon :deep(svg),
  .qq-progress-bar-run {
    animation: none;
  }
}
</style>
