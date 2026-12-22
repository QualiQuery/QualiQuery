<script setup lang="ts">
import { computed } from 'vue'

import type { ConfigValue } from '@/api/types'
import { fieldLabel } from '@/utils/config'

import ConfigField from '../ConfigField.vue'
import SettingsBlock from './SettingsBlock.vue'
import SettingsGrid from './SettingsGrid.vue'
import SettingsRowsEditor from './SettingsRowsEditor.vue'
import { classifyField, type FieldKind } from './classify'
import { FIELD_NAMES, fieldHint } from './hints'

/**
 * 嵌套对象的整宽小节：标题 + 内部双列栅格 + 更深一层对象（自引用递归）。
 *
 * 这里不渲染 JSON、不渲染原始值预览；每个键仍然只得到一个控件。
 * 递归靠 SFC 按文件名自引用（组件名与本文件同名），不要改成 import 自己。
 */
defineOptions({ name: 'SettingsObjectBlock' })

const props = defineProps<{
  path: string
  /** 覆盖中文名（顶层小节由页面给，嵌套层按 FIELD_LABELS 查） */
  name?: string
  value: Record<string, ConfigValue>
  editableFor: (path: string) => boolean
  changedPaths: Set<string>
}>()

const emit = defineEmits<{
  (event: 'update', value: ConfigValue): void
}>()

const label = computed(() => props.name || FIELD_NAMES[props.path] || fieldLabel(props.path))
const hint = computed(() => fieldHint(props.path))
const keys = computed(() => Object.keys(props.value ?? {}))

/** 段内 enable = false 时打个「未启用」标，但字段照样能改 */
const sectionOff = computed(() => {
  const record = props.value ?? {}
  if (typeof record.enable === 'boolean') return record.enable === false
  if (typeof record.enabled === 'boolean') return record.enabled === false
  return false
})

const badges = computed(() => {
  const list = [`${keys.value.length} 项`]
  if (sectionOff.value) list.unshift('未启用')
  return list
})

const changed = computed(() => {
  for (const path of props.changedPaths) {
    if (path === props.path || path.startsWith(`${props.path}.`)) return true
  }
  return false
})

type Child = { key: string; path: string; kind: FieldKind; value: ConfigValue }

const children = computed<Child[]>(() =>
  keys.value.map((key) => {
    const path = `${props.path}.${key}`
    const value = props.value[key]
    return { key, path, kind: classifyField(path, value), value }
  }),
)

function patch(key: string, next: ConfigValue): void {
  emit('update', { ...(props.value ?? {}), [key]: next })
}
</script>

<template>
  <settings-block :name="label" :hint="hint" :badges="badges" :changed="changed" :data-path="path">
    <settings-grid>
      <template v-for="child in children" :key="child.key">
        <settings-object-block
          v-if="child.kind === 'object'"
          :path="child.path"
          :value="child.value as Record<string, ConfigValue>"
          :editable-for="editableFor"
          :changed-paths="changedPaths"
          @update="(next) => patch(child.key, next)"
        />

        <settings-rows-editor
          v-else-if="child.kind === 'rows'"
          :path="child.path"
          :value="child.value"
          :editable="editableFor(child.path)"
          :changed="changedPaths.has(child.path)"
          @update="(next) => patch(child.key, next)"
        />

        <config-field
          v-else
          :path="child.path"
          :value="child.value"
          :editable="editableFor(child.path)"
          :wide="child.kind === 'wide'"
          :changed="changedPaths.has(child.path)"
          @update="(next) => patch(child.key, next)"
        />
      </template>
    </settings-grid>
  </settings-block>
</template>
