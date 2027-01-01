<script setup lang="ts">
import { computed, watch, watchEffect } from 'vue'

import {
  NConfigProvider,
  NDialogProvider,
  NLoadingBarProvider,
  NMessageProvider,
  NNotificationProvider,
  dateZhCN,
  useOsTheme,
  zhCN,
} from 'naive-ui'

import { useRoute } from 'vue-router'
import { useBackgroundStore } from '@/stores/background'
import { useSchemaStore } from '@/stores/schema'
import { useThemeStore } from '@/stores/theme'

const themeStore = useThemeStore()
const background = useBackgroundStore()
const schema = useSchemaStore()
const osTheme = useOsTheme()

// 系统主题由 App 层灌进 store：store 里不调用 composable，避免组件外生命周期告警
watchEffect(() => {
  themeStore.setOsDark(osTheme.value === 'dark')
})

const themeOverrides = computed(() => themeStore.themeOverrides)

/**
 * 列定义只拉一次（应用启动时），缓存到 pinia：
 * 结果表按 `category` + `source_id` 选列，工作台的聚合结果也复用同一份缓存。
 * 拿不到时 store 会退回内置定义并在结果区亮降级提示，不阻塞首屏。
 */
const route = useRoute()
watch(() => route.name, (name) => {
  if (name && name !== 'demo') void schema.ensureLoaded()
}, { immediate: true })
</script>

<template>
  <!--
    背景层：纯 CSS 图案，z-index 0；内容层（.qq-config）z-index 1。
    pointer-events:none 保证它不吃点击，固定定位保证不影响滚动性能。
  -->
  <div
    class="qq-bg-layer"
    :data-pattern="background.visible ? background.pattern : 'none'"
    :class="{ 'has-aurora': background.showAurora }"
    aria-hidden="true"
  >
    <span class="qq-bg-aurora" />
  </div>

  <n-config-provider
    :theme="themeStore.theme"
    :theme-overrides="themeOverrides"
    :locale="zhCN"
    :date-locale="dateZhCN"
    class="qq-config"
  >
    <n-loading-bar-provider>
      <n-message-provider :max="3" placement="top">
        <n-dialog-provider>
          <n-notification-provider>
            <router-view />
          </n-notification-provider>
        </n-dialog-provider>
      </n-message-provider>
    </n-loading-bar-provider>
  </n-config-provider>
</template>

<style>
.qq-config {
  height: 100%;
  position: relative;
  z-index: 1;
}
</style>
