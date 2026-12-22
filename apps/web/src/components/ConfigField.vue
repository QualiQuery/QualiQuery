<script setup lang="ts">
import { computed } from 'vue'

import { NCheckbox, NCheckboxGroup, NDynamicTags, NInput, NInputNumber, NSelect, NSwitch } from 'naive-ui'

import type { ConfigValue } from '@/api/types'
import { CHECKBOX_GROUPS, ENUM_OPTIONS, fieldLabel, numberStep } from '@/utils/config'

import { FIELD_NAMES, fieldHint } from './settings/hints'

/**
 * 一个配置字段 = 一行：左边「名称 + 一行说明」，右边**只有一个控件**。
 *
 * 三条硬约束，改这个文件时别破：
 * 1. `.settings-row-control` 里只能有一个子节点。任何带 `v-if` 的兄弟节点都会把
 *    `v-if / v-else-if` 链劈成两段，后半段会挂到那个兄弟节点的条件上 ——
 *    上一版就是这样让「保持不修改」徽章把 JSON 兜底块顶成了每个字段的默认渲染。
 * 2. 这里不渲染「原始值预览」，也不挂字段级 JSON 编辑器；整段配置的 JSON 只在
 *    页头的「高级（JSON）」入口里。
 * 3. 对象 / 对象数组不在这里处理：它们由 SettingsSection 提升成整宽小节，
 *    否则用户名 + 密码 + 删除键会被挤进半列。
 */
const props = withDefaults(
  defineProps<{
    /** 点分全路径，如 proxy.extra_api.timeout */
    path: string
    value: ConfigValue
    /** 后端 editable 白名单判定结果；false 时控件置灰 */
    editable?: boolean
    /** 值相对原文已改动：名称后加一个小圆点 */
    changed?: boolean
    /** 整宽行（如「允许查询的类型」这种复选组） */
    wide?: boolean
  }>(),
  { editable: true, changed: false, wide: false },
)

const emit = defineEmits<{
  (event: 'update', value: ConfigValue): void
}>()

const label = computed(() => FIELD_NAMES[props.path] ?? fieldLabel(props.path))
const disabled = computed(() => props.editable === false)

/** 只在标量 / 字符串数组之间分派；null 一律当空字符串处理 */
const kind = computed<'boolean' | 'number' | 'string' | 'stringArray' | 'raw'>(() => {
  const value = props.value
  if (value === null || value === undefined) return 'string'
  if (typeof value === 'boolean') return 'boolean'
  if (typeof value === 'number') return 'number'
  if (typeof value === 'string') return 'string'
  if (Array.isArray(value)) {
    // 数组里混了对象 / 混合类型时不做猜测，交给「高级（JSON）」，这里只读展示
    return value.every((item) => typeof item === 'string') ? 'stringArray' : 'raw'
  }
  if (typeof value === 'object') return 'raw'
  return 'raw'
})

const enumOptions = computed(() => ENUM_OPTIONS[props.path] ?? null)
const checkboxOptions = computed(() => CHECKBOX_GROUPS[props.path] ?? null)

const isSecret = computed(() => props.path.endsWith('password') || props.path.endsWith('secret'))
/** 密钥回显为 ******** 时：输入框留空 + placeholder 写「保持不修改」，不额外加节点 */
const keepsSecret = computed(() => isSecret.value && props.value === '********')

/** 保持不修改的密钥不显示星号本身，否则和真的输入了一串星号分不清 */
const displayValue = computed(() => (keepsSecret.value ? '' : String(props.value ?? '')))

const placeholder = computed(() => {
  if (keepsSecret.value) return '保持不修改'
  if (props.path.endsWith('.url') && !props.value) return '留空表示不使用'
  return ''
})

const tags = computed<string[]>(() =>
  Array.isArray(props.value) ? props.value.filter((item): item is string => typeof item === 'string') : [],
)

/** 说明行：空的「动态标签」数组要告诉用户可以点右边 + 添加，否则只看见一个孤零零的加号 */
const hint = computed(() => {
  if (kind.value === 'stringArray' && !checkboxOptions.value && tags.value.length === 0) {
    return '还没有条目，点右侧「+」添加'
  }
  return fieldHint(props.path)
})

const rawSummary = computed(() => {
  try {
    return JSON.stringify(props.value)
  } catch {
    return String(props.value)
  }
})

const precision = computed(() => (Number.isInteger(Number(props.value)) ? 0 : 2))

function updateText(next: string): void {
  // 保持不修改的密钥：清空输入不覆盖原值，写回 ******** 表示沿用
  if (keepsSecret.value && next === '') {
    emit('update', '********')
    return
  }
  emit('update', next)
}
</script>

<template>
  <div
    class="settings-row"
    :class="{ 'is-wide': wide, 'is-locked': disabled, 'is-changed': changed }"
    :data-path="path"
  >
    <div class="settings-row-label">
      <span class="settings-row-name">
        {{ label }}
        <span v-if="changed" class="settings-row-dot" aria-hidden="true" />
      </span>
      <span v-if="hint" class="settings-row-hint">{{ hint }}</span>
    </div>

    <!-- 一个字段只允许一个控件：这个容器里不要再加带 v-if 的兄弟节点 -->
    <div class="settings-row-control">
      <n-switch
        v-if="kind === 'boolean'"
        :value="Boolean(value)"
        :disabled="disabled"
        size="small"
        @update:value="(next: boolean) => emit('update', next)"
      />

      <n-input-number
        v-else-if="kind === 'number'"
        class="settings-number"
        :value="Number(value)"
        :disabled="disabled"
        :step="numberStep(Number(value))"
        :precision="precision"
        size="small"
        @update:value="(next: number | null) => emit('update', next ?? 0)"
      />

      <n-select
        v-else-if="kind === 'string' && enumOptions"
        class="settings-select"
        :value="String(value)"
        :options="enumOptions"
        :disabled="disabled"
        size="small"
        @update:value="(next: string) => emit('update', next)"
      />

      <n-input
        v-else-if="kind === 'string'"
        class="settings-text"
        :value="displayValue"
        :disabled="disabled"
        :type="isSecret ? 'password' : 'text'"
        :show-password-on="isSecret ? 'click' : undefined"
        :placeholder="placeholder"
        size="small"
        @update:value="updateText"
      />

      <n-checkbox-group
        v-else-if="checkboxOptions"
        class="settings-checks"
        :value="tags"
        :disabled="disabled"
        @update:value="(next: (string | number)[]) => emit('update', next.map(String))"
      >
        <n-checkbox v-for="option in checkboxOptions" :key="option.value" :value="option.value" :label="option.label" />
      </n-checkbox-group>

      <n-dynamic-tags
        v-else-if="kind === 'stringArray'"
        class="settings-tags"
        :value="tags"
        :disabled="disabled"
        size="small"
        @update:value="(next: (string | number)[]) => emit('update', next.map(String))"
      />

      <span v-else class="settings-raw qq-mono" :title="rawSummary">{{ rawSummary }}</span>
    </div>
  </div>
</template>

<style scoped>
/* 行高锚点：无论有没有第二行说明，整行都不低于 56px */
.settings-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  min-height: 56px;
  padding: 8px 14px;
  border-bottom: 1px solid var(--qq-border);
}

.settings-row.is-wide {
  grid-column: 1 / -1;
}

.settings-row.is-locked {
  opacity: 0.7;
}

.settings-row.is-changed {
  background: var(--qq-primary-softer);
}

.settings-row-label {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1 1 auto;
  min-width: 0;
}

.settings-row-name {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  line-height: 1.4;
  color: var(--qq-text);
}

.settings-row-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: var(--qq-accent);
  flex: none;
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
  gap: 8px;
  flex: 0 0 auto;
  flex-wrap: wrap;
}

.settings-number {
  width: 132px;
}

.settings-select {
  width: 210px;
}

.settings-text {
  width: 280px;
}

.settings-checks {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 2px 14px;
  flex-wrap: wrap;
  max-width: 100%;
}

.settings-checks :deep(.n-checkbox) {
  margin-right: 0;
}

.settings-tags {
  width: 280px;
  max-width: 100%;
}

.settings-raw {
  font-size: 12px;
  color: var(--qq-text-soft);
  max-width: 280px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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

  .settings-text,
  .settings-tags {
    width: 100%;
  }

  .settings-number,
  .settings-select {
    width: 160px;
  }
}
</style>
