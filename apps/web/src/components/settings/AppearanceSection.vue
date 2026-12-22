<script setup lang="ts">
import { computed } from 'vue'

import { NButton, NRadioButton, NRadioGroup } from 'naive-ui'

import {
  BG_PATTERN_OPTIONS,
  BG_STRENGTH_OPTIONS,
  useBackgroundStore,
  type BgPattern,
  type BgStrength,
} from '@/stores/background'

/**
 * 「外观」tab：本地偏好，不走后端接口，所以即使 /api/config 挂了也能改。
 * 紧凑成两行（图案 / 强度），布局与其它 tab 的字段行一致。
 */
const background = useBackgroundStore()

const patternHint = computed(
  () => BG_PATTERN_OPTIONS.find((item) => item.value === background.pattern)?.desc ?? '',
)
const strengthHint = computed(
  () => BG_STRENGTH_OPTIONS.find((item) => item.value === background.strength)?.desc ?? '',
)

function onPatternChange(next: string): void {
  background.setPattern(next as BgPattern)
}

function onStrengthChange(next: string): void {
  background.setStrength(next as BgStrength)
}
</script>

<template>
  <div class="settings-section">
    <div class="settings-section-head">
      <div class="settings-section-title">
        <span class="settings-section-name">外观</span>
        <span class="settings-section-desc">页面背景图案，纯 CSS 绘制；只存本机，不影响其它用户。</span>
      </div>
      <div class="settings-section-meta">
        <span class="settings-section-key">{{ background.patternDesc }} · {{ background.strengthDesc }}</span>
        <n-button size="tiny" quaternary @click="background.reset()">恢复默认</n-button>
      </div>
    </div>

    <div class="settings-appearance">
      <div class="settings-row" data-path="appearance.pattern">
        <div class="settings-row-label">
          <span class="settings-row-name">背景图案</span>
          <span class="settings-row-hint">{{ patternHint }}</span>
        </div>
        <div class="settings-row-control">
          <n-radio-group :value="background.pattern" size="small" @update:value="onPatternChange">
            <n-radio-button v-for="option in BG_PATTERN_OPTIONS" :key="option.value" :value="option.value">
              {{ option.label }}
            </n-radio-button>
          </n-radio-group>
        </div>
      </div>

      <div class="settings-row" data-path="appearance.strength">
        <div class="settings-row-label">
          <span class="settings-row-name">背景强度</span>
          <span class="settings-row-hint">{{ strengthHint }}</span>
        </div>
        <div class="settings-row-control">
          <n-radio-group :value="background.strength" size="small" @update:value="onStrengthChange">
            <n-radio-button v-for="option in BG_STRENGTH_OPTIONS" :key="option.value" :value="option.value">
              {{ option.label }}
            </n-radio-button>
          </n-radio-group>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.settings-section {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 4px;
}

.settings-section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--qq-border);
}

.settings-section-title {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.settings-section-name {
  font-size: 14.5px;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--qq-text);
}

.settings-section-desc {
  font-size: 12px;
  line-height: 1.5;
  color: var(--qq-text-dim);
}

.settings-section-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.settings-section-key {
  font-size: 11.5px;
  color: var(--qq-text-soft);
}

.settings-appearance {
  display: flex;
  flex-direction: column;
}

/* 与 ConfigField 的行测量保持一致 */
.settings-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  min-height: 56px;
  padding: 8px 14px;
  border-bottom: 1px solid var(--qq-border);
}

.settings-row:last-child {
  border-bottom: none;
}

.settings-row-label {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1 1 auto;
  min-width: 0;
}

.settings-row-name {
  font-size: 13px;
  line-height: 1.4;
  color: var(--qq-text);
}

.settings-row-hint {
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--qq-text-soft);
}

.settings-row-control {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex: 0 0 auto;
}

@media (max-width: 960px) {
  .settings-row {
    flex-wrap: wrap;
    align-items: flex-start;
  }

  .settings-row-control {
    width: 100%;
    justify-content: flex-start;
  }
}
</style>
