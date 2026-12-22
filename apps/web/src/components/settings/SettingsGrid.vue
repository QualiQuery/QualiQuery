<script setup lang="ts">
/**
 * 双列栅格：≥1200px 两列，窄屏一列。
 *
 * 单独抽出来是为了让「几列」只有一处定义 —— 页面小节和嵌套对象小节共用同一套
 * 断点，不会出现外层两列、里层三列这种事。
 */
</script>

<template>
  <div class="settings-grid">
    <slot />
  </div>
</template>

<style scoped>
.settings-grid {
  display: grid;
  grid-template-columns: 1fr;
  column-gap: 28px;
  align-items: stretch;
}

@media (min-width: 1200px) {
  .settings-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
