<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { NAlert, NButton, NDrawer, NDrawerContent, NInput } from 'naive-ui'

import type { ConfigObject } from '@/api/types'

/**
 * 页面级唯一的高级 JSON 入口：整段配置的编辑器 + 「应用到表单」。
 *
 * 上一版每个字段都挂了一段自己的 JSON（预览 + 编辑框 + 应用按钮），
 * 结果是 42 个 JSON 块同时出现。这里改成整页只有一个，只在表单渲染不了的结构上兜底。
 */
const props = defineProps<{
  show: boolean
  /** 当前表单草稿（打开抽屉时按它灌一份文本） */
  draft: ConfigObject | null
}>()

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'apply', value: ConfigObject): void
}>()

const text = ref('')
const error = ref<string | null>(null)

const groupCount = computed(() => {
  try {
    const parsed = JSON.parse(text.value) as unknown
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? Object.keys(parsed).length : 0
  } catch {
    return 0
  }
})

function reload(): void {
  text.value = JSON.stringify(props.draft ?? {}, null, 2)
  error.value = null
}

watch(
  () => props.show,
  (open) => {
    // 每次打开都按当前表单重灌一份，避免显示的是上次打开时的旧快照
    if (open) reload()
  },
  { immediate: true },
)

function apply(): void {
  try {
    const parsed = JSON.parse(text.value) as unknown
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      error.value = '顶层必须是一个对象（配置的 key 是分组名）'
      return
    }
    error.value = null
    emit('apply', parsed as ConfigObject)
  } catch {
    error.value = 'JSON 解析失败：检查括号、引号与尾逗号'
  }
}
</script>

<template>
  <n-drawer
    :show="show"
    :width="720"
    placement="right"
    @update:show="(value: boolean) => emit('update:show', value)"
  >
    <n-drawer-content title="高级（JSON）" closable :native-scrollbar="false">
      <div class="settings-advanced">
        <p class="settings-advanced-desc">
          整段配置的可编辑副本，形态就是 <code class="qq-mono">PUT /api/config</code> 的请求体：顶层 key 是分组名。
          表单里改完这里会重新灌入；在这里改完要点「应用到表单」，再点页头的「保存配置」。
        </p>

        <n-input
          v-model:value="text"
          type="textarea"
          class="settings-advanced-input"
          :autosize="{ minRows: 18, maxRows: 30 }"
          spellcheck="false"
        />

        <n-alert v-if="error" type="error" :show-icon="false">{{ error }}</n-alert>

        <div class="settings-advanced-foot">
          <span class="qq-small qq-soft">
            {{ error ? '解析失败' : `${groupCount} 个分组` }}
          </span>
          <div class="settings-advanced-actions">
            <n-button size="small" quaternary @click="reload">从表单重新载入</n-button>
            <n-button size="small" secondary type="primary" @click="apply">应用到表单</n-button>
          </div>
        </div>
      </div>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.settings-advanced {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.settings-advanced-desc {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--qq-text-dim);
}

.settings-advanced-desc code {
  color: var(--qq-text);
}

.settings-advanced-input :deep(.n-input__textarea-el) {
  font-family: var(--qq-mono);
  font-size: 12.5px;
  line-height: 1.7;
}

.settings-advanced-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.settings-advanced-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
</style>
