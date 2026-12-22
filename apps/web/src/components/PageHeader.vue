<script setup lang="ts">
defineProps<{
  title: string
  subtitle?: string
}>()
</script>

<template>
  <header class="qq-page-head">
    <div class="qq-page-head-main">
      <h2>{{ title }}</h2>
      <p v-if="subtitle">{{ subtitle }}</p>
      <slot />
    </div>
    <div class="qq-page-head-actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<style scoped>
.qq-page-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.qq-page-head-main h2 {
  margin: 0;
  font-size: 19px;
  font-weight: 650;
  letter-spacing: -0.015em;
}

.qq-page-head-main p {
  margin: 5px 0 0;
  font-size: 13px;
  color: var(--qq-text-dim);
  max-width: 760px;
  line-height: 1.6;
}

.qq-page-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
