<script setup lang="ts">
import { computed } from 'vue'

import type { ConfigGroup, ConfigValue } from '@/api/types'

import ConfigField from '../ConfigField.vue'
import EmptyState from '../EmptyState.vue'
import SettingsGrid from './SettingsGrid.vue'
import SettingsObjectBlock from './SettingsObjectBlock.vue'
import SettingsRowsEditor from './SettingsRowsEditor.vue'
import { classifyField, type FieldKind } from './classify'
import { countUnder } from './diff'

/**
 * 一个配置分组（= 一个 tab 的内容）：一行标题 + 双列栅格。
 *
 * 顺序完全跟随后端返回的键顺序（config.yml 的顺序），标量占一格、复选组占整行、
 * 对象 / 对象数组提成整宽小节 —— 所有项都排在同一个栅格里，不会因为分类被打乱。
 */
const props = defineProps<{
  sectionKey: string
  label: string
  desc?: string
  value: ConfigGroup
  editableFor: (path: string) => boolean
  changedPaths: Set<string>
  /** 点分路径，命中就不渲染（如桌面端不显示 system.host / port / web_ui） */
  hiddenPaths?: string[]
  /** 分组头部的一句补充说明，用来交代「为什么这几项不在这里」 */
  note?: string
}>()

const emit = defineEmits<{
  (event: 'change', field: string, value: ConfigValue): void
}>()

type Entry = { key: string; path: string; kind: FieldKind; value: ConfigValue }

const entries = computed<Entry[]>(() => {
  const hidden = new Set(props.hiddenPaths ?? [])
  return Object.entries(props.value ?? {})
    .filter(([key]) => !hidden.has(`${props.sectionKey}.${key}`))
    .map(([key, value]) => {
      const path = `${props.sectionKey}.${key}`
      return { key, path, kind: classifyField(path, value), value }
    })
})

const changedCount = computed(() => countUnder(props.changedPaths, props.sectionKey))
const readOnly = computed(
  () => entries.value.length > 0 && !entries.value.some((entry) => props.editableFor(entry.path)),
)
</script>

<template>
  <div class="settings-section">
    <div class="settings-section-head">
      <div class="settings-section-title">
        <span class="settings-section-name">{{ label }}</span>
        <span v-if="desc" class="settings-section-desc">{{ desc }}</span>
      </div>
      <div class="settings-section-meta">
        <span v-if="changedCount > 0" class="qq-accent-badge">已修改 {{ changedCount }} 项</span>
        <span v-if="readOnly" class="qq-muted-badge">只读</span>
        <span class="settings-section-key qq-mono">{{ sectionKey }}</span>
      </div>
    </div>

    <p v-if="note" class="settings-section-note">{{ note }}</p>

    <settings-grid v-if="entries.length > 0">
      <template v-for="entry in entries" :key="entry.key">
        <settings-object-block
          v-if="entry.kind === 'object'"
          :path="entry.path"
          :value="entry.value as Record<string, ConfigValue>"
          :editable-for="editableFor"
          :changed-paths="changedPaths"
          @update="(next) => emit('change', entry.key, next)"
        />

        <settings-rows-editor
          v-else-if="entry.kind === 'rows'"
          :path="entry.path"
          :value="entry.value"
          :editable="editableFor(entry.path)"
          :changed="changedPaths.has(entry.path)"
          @update="(next) => emit('change', entry.key, next)"
        />

        <config-field
          v-else
          :path="entry.path"
          :value="entry.value"
          :editable="editableFor(entry.path)"
          :wide="entry.kind === 'wide'"
          :changed="changedPaths.has(entry.path)"
          @update="(next) => emit('change', entry.key, next)"
        />
      </template>
    </settings-grid>

    <empty-state v-else description="该分组没有配置项" size="small" />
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

/* 「为什么这里少了几个字段」的交代：贴着栅格顶部，不抢标题的视觉权重 */
.settings-section-note {
  margin: -4px 0 0;
  padding: 2px 0 2px 10px;
  border-left: 2px solid var(--qq-border);
  font-size: 12px;
  line-height: 1.55;
  color: var(--qq-text-dim);
}
</style>
