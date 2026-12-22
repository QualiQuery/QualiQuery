<script setup lang="ts">
import { computed } from 'vue'

import { NButton, NIcon, NInput } from 'naive-ui'

import { AddOutline, RemoveOutline } from '@vicons/ionicons5'

import type { ConfigValue } from '@/api/types'
import { fieldLabel } from '@/utils/config'

import SettingsBlock from './SettingsBlock.vue'
import { fieldHint } from './hints'

/**
 * 对象数组（当前只有 auth.users）—— 一行一个账号：用户名 / 密码 / 删除。
 *
 * 密码回显成 `********` 时不覆盖原文，placeholder 写「保持不修改」：
 * 用户改了别的字段再保存，不会顺手把密码抹成星号。
 */
type RowValue = Record<string, ConfigValue>

const props = withDefaults(
  defineProps<{
    path: string
    value: ConfigValue
    editable?: boolean
    changed?: boolean
  }>(),
  { editable: true, changed: false },
)

const emit = defineEmits<{
  (event: 'update', value: ConfigValue): void
}>()

const rows = computed<RowValue[]>(() =>
  Array.isArray(props.value)
    ? props.value.filter((item): item is RowValue => Boolean(item) && typeof item === 'object' && !Array.isArray(item))
    : [],
)

/** 列顺序：用户名、密码在前，其余键按出现顺序追加 */
const keys = computed<string[]>(() => {
  const seen: string[] = []
  for (const row of rows.value) {
    for (const key of Object.keys(row)) if (!seen.includes(key)) seen.push(key)
  }
  const base = seen.length > 0 ? seen : ['username', 'password']
  const preferred = ['username', 'password'].filter((key) => base.includes(key))
  return [...preferred, ...base.filter((key) => !preferred.includes(key))]
})

const label = computed(() => fieldLabel(props.path))
const hint = computed(() => fieldHint(props.path))
const badges = computed(() => [`${rows.value.length} 个账号`])

function labelOf(key: string): string {
  return fieldLabel(`${props.path}.${key}`)
}

function placeholderOf(row: RowValue, key: string): string {
  if (key === 'password' && row.password === '********') return '保持不修改'
  return labelOf(key)
}

/** 后端回显 ******** 的密码不显示星号本身：输入框留空，靠 placeholder 说「保持不修改」 */
function displayOf(row: RowValue, key: string): string {
  if (key === 'password' && row.password === '********') return ''
  return String(row[key] ?? '')
}

function updateCell(index: number, key: string, next: string): void {
  const current = rows.value[index]
  // 清空一个「保持不修改」的密码不覆盖原文
  const value = key === 'password' && current?.password === '********' && next === '' ? '********' : next
  const list = rows.value.map((row, i) => (i === index ? { ...row, [key]: value } : { ...row }))
  emit('update', list)
}

function removeRow(index: number): void {
  emit(
    'update',
    rows.value.filter((_, i) => i !== index),
  )
}

function addRow(): void {
  const template: RowValue = {}
  for (const key of keys.value) template[key] = ''
  emit('update', [...rows.value.map((row) => ({ ...row })), template])
}
</script>

<template>
  <settings-block :name="label" :hint="hint" :badges="badges" :changed="changed" :data-path="path">
    <div class="settings-accounts">
      <div v-for="(row, index) in rows" :key="index" class="settings-account">
        <n-input
          v-for="key in keys"
          :key="key"
          class="settings-account-input"
          size="small"
          :value="displayOf(row, key)"
          :disabled="!editable"
          :type="key === 'password' ? 'password' : 'text'"
          :show-password-on="key === 'password' ? 'click' : undefined"
          :placeholder="placeholderOf(row, key)"
          :aria-label="labelOf(key)"
          @update:value="(next: string) => updateCell(index, key, next)"
        />
        <n-button
          size="tiny"
          quaternary
          type="error"
          :disabled="!editable"
          :aria-label="`删除第 ${index + 1} 个账号`"
          @click="removeRow(index)"
        >
          <template #icon>
            <n-icon :component="RemoveOutline" :size="14" />
          </template>
          删除
        </n-button>
      </div>

      <p v-if="rows.length === 0" class="settings-accounts-empty">还没有账号，添加一个才能登录。</p>

      <div class="settings-accounts-foot">
        <n-button size="small" dashed :disabled="!editable" @click="addRow">
          <template #icon>
            <n-icon :component="AddOutline" :size="14" />
          </template>
          添加账号
        </n-button>
        <span v-if="rows.some((row) => row.password === '********')" class="settings-accounts-tip">
          密码为 ******** 的行沿用原密码，留空即不修改
        </span>
      </div>
    </div>
  </settings-block>
</template>

<style scoped>
.settings-accounts {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 8px 4px;
}

.settings-account {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.settings-account-input {
  width: 200px;
}

.settings-accounts-empty {
  margin: 0;
  font-size: 12px;
  color: var(--qq-text-soft);
}

.settings-accounts-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 2px;
}

.settings-accounts-tip {
  font-size: 11.5px;
  color: var(--qq-text-soft);
}

@media (max-width: 960px) {
  .settings-account-input {
    width: 100%;
  }
}
</style>
