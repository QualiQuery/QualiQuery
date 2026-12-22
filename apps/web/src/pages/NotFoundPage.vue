<script setup lang="ts">
import { useRouter } from 'vue-router'

import { NButton, NResult } from 'naive-ui'

const router = useRouter()
</script>

<template>
  <div class="qq-page">
    <n-result status="404" title="页面不存在" description="链接可能已失效，或者这个路由还没有实现。">
      <template #footer>
        <div class="qq-row" style="justify-content: center">
          <n-button @click="router.push({ name: 'quick' })">回到机构速查</n-button>
          <n-button quaternary @click="router.push({ name: 'sources' })">看看数据源</n-button>
        </div>
      </template>
    </n-result>
  </div>
</template>
