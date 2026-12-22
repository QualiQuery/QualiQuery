<script setup lang="ts">
/**
 * 对象小节的容器：一行标题（名称 + 一行说明 + 右侧徽章），下面是内容。
 *
 * 刻意**不做折叠**：上一版把每个对象都套进 collapse，一层套一层之后连「这段里有几项」
 * 都看不出来。现在小节始终展开，靠标题行区分层级。
 */
defineProps<{
  name: string
  hint?: string
  /** 例如「未启用」「9 项」 */
  badges?: string[]
  changed?: boolean
}>()
</script>

<template>
  <section class="settings-block">
    <header class="settings-block-head">
      <div class="settings-block-title">
        <span class="settings-block-name">{{ name }}</span>
        <span v-if="hint" class="settings-block-hint">{{ hint }}</span>
      </div>
      <div class="settings-block-meta">
        <span v-if="changed" class="qq-accent-badge">已修改</span>
        <span v-for="badge in badges ?? []" :key="badge" class="qq-muted-badge">{{ badge }}</span>
        <slot name="meta" />
      </div>
    </header>
    <div class="settings-block-body">
      <slot />
    </div>
  </section>
</template>

<style scoped>
.settings-block {
  grid-column: 1 / -1;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
  margin: 10px 0;
  overflow: hidden;
}

.settings-block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 8px 14px;
  border-bottom: 1px solid var(--qq-border);
  background: var(--qq-surface);
}

.settings-block-title {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
  min-width: 0;
}

.settings-block-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--qq-text);
}

.settings-block-hint {
  font-size: 11.5px;
  color: var(--qq-text-soft);
}

.settings-block-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.settings-block-body {
  padding: 2px 6px 6px;
}
</style>
