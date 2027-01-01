<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { useRoute, useRouter } from 'vue-router'

import {
  NAlert,
  NButton,
  NCard,
  NSkeleton,
  NTag,
  useMessage,
} from 'naive-ui'
import AppIcon from '@/components/AppIcon.vue'

import { ArrowBackOutline, CopyOutline, RefreshOutline } from '@vicons/ionicons5'

import { ApiError, entitiesApi } from '@/api'
import type { EntityResponse } from '@/api/types'
import EmptyState from '@/components/EmptyState.vue'
import LicenseMatrix from '@/components/LicenseMatrix.vue'
import PageHeader from '@/components/PageHeader.vue'
import { useSourcesStore } from '@/stores/sources'
import { IMPLEMENTED_CATEGORIES, categoryMeta } from '@/utils/category'
import { formatDateTime } from '@/utils/datetime'
import { copyText } from '@/utils/format'

/**
 * 主体档案（`/entity/:key`）：企业信息卡 + 资质矩阵。
 *
 * 迁移说明：本组件原先就叫 `pages/EntityPage.vue`。产品主入口 `/entity`
 * 改成「一键全查」后，`pages/EntityPage.vue` 这个名字让给了新页面，
 * 原来的主体详情按原样迁到 `components/entity/`，路由 `/entity/:key` 与
 * 工作台的「查看主体」入口保持不变。
 *
 * 现在后端只有 ICP 一类，矩阵只有一行也要正常渲染；
 * 其余类别显示「未接入」灰色占位 —— 这是给未来多源留的位置。
 */
const props = defineProps<{ key: string }>()

const route = useRoute()
const router = useRouter()
const message = useMessage()
const sources = useSourcesStore()

const entity = ref<EntityResponse | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)

const entityKey = computed(() => String(props.key ?? route.params.key ?? ''))

const title = computed(() => entity.value?.entity.names[0] ?? entityKey.value)
const aliases = computed(() => (entity.value?.entity.names ?? []).slice(1))

const records = computed(() => entity.value?.records ?? [])
const presentCategories = computed(() => [...new Set(records.value.map((record) => record.category))])

const lastObserved = computed(() => {
  const times = records.value.map((record) => record.observed_at).filter(Boolean)
  if (!times.length) return null
  return times.sort().slice(-1)[0] ?? null
})

const coveredSet = computed(
  () => new Set<string>([...IMPLEMENTED_CATEGORIES, ...sources.coveredCategories]),
)

// 后端可能把所有类别都列进 missing_categories；只有真正有源覆盖的才算「已接入但未命中」
const missingLabels = computed(() =>
  (entity.value?.missing_categories ?? [])
    .filter((key) => coveredSet.value.has(key))
    .map((key) => categoryMeta(key).label),
)

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    entity.value = await entitiesApi.get(entityKey.value)
    void sources.load()
  } catch (cause) {
    entity.value = null
    error.value = cause instanceof ApiError ? cause.message : '读取主体详情失败'
  } finally {
    loading.value = false
  }
}

async function copyUscc(): Promise<void> {
  const uscc = entity.value?.entity.uscc
  if (!uscc) return
  const ok = await copyText(uscc)
  if (ok) message.success('已复制统一社会信用代码')
  else message.error('复制失败')
}

onMounted(load)
watch(entityKey, load)
</script>

<template>
  <div class="qq-page">
    <page-header
      title="主体档案"
      subtitle="同一主体的资质矩阵：行是资质类别，列是持证状态、编号、有效期、来源与观测时间。"
    >
      <div class="qq-row" style="gap: 8px; margin-top: 6px">
        <span class="qq-small qq-soft">主体 key</span>
        <span class="qq-mono qq-small">{{ entityKey }}</span>
      </div>
      <template #actions>
        <n-button size="small" quaternary @click="router.push({ name: 'console' })">
          <template #icon>
            <app-icon :icon="ArrowBackOutline" />
          </template>
          查询台
        </n-button>
        <n-button size="small" secondary :loading="loading" @click="load">
          <template #icon>
            <app-icon :icon="RefreshOutline" />
          </template>
          刷新
        </n-button>
      </template>
    </page-header>

    <n-alert v-if="error" type="error" :show-icon="true">
      <div class="qq-row" style="justify-content: space-between; gap: 12px">
        <span>{{ error }}</span>
        <n-button size="tiny" @click="load()">重试</n-button>
      </div>
    </n-alert>

    <n-card v-if="loading" size="small">
      <n-skeleton text style="width: 42%" />
      <n-skeleton text :repeat="2" style="margin-top: 12px" />
      <div class="qq-row" style="gap: 24px; margin-top: 18px">
        <n-skeleton text style="width: 80px" />
        <n-skeleton text style="width: 80px" />
        <n-skeleton text style="width: 80px" />
      </div>
    </n-card>

    <template v-else-if="entity">
      <n-card size="small" class="qq-entity-card">
        <div class="qq-entity-head">
          <div class="qq-entity-main">
            <div class="qq-entity-title">
              <h2>{{ title }}</h2>
              <n-tag v-for="alias in aliases" :key="alias" size="small" :bordered="false">{{ alias }}</n-tag>
            </div>
            <div class="qq-entity-meta">
              <div class="qq-entity-meta-item">
                <span class="qq-small qq-soft">统一社会信用代码 / 名称哈希</span>
                <span class="qq-mono">{{ entity.entity.uscc ?? entityKey }}</span>
                <n-button v-if="entity.entity.uscc" text size="tiny" @click="copyUscc">
                  <template #icon>
                    <app-icon :icon="CopyOutline" />
                  </template>
                  复制
                </n-button>
              </div>
              <div class="qq-entity-meta-item">
                <span class="qq-small qq-soft">最近观测</span>
                <span class="qq-small">{{ formatDateTime(lastObserved) }}</span>
              </div>
              <div class="qq-entity-meta-item">
                <span class="qq-small qq-soft">名称别名</span>
                <span class="qq-small">{{ aliases.length }} 个</span>
              </div>
            </div>
          </div>

          <div class="qq-entity-stats">
            <div class="qq-stat">
              <span class="qq-stat-num">{{ entity.sources_hit.length }}</span>
              <span class="qq-stat-label">来源命中</span>
            </div>
            <div class="qq-stat">
              <span class="qq-stat-num">{{ records.length }}</span>
              <span class="qq-stat-label">资质记录</span>
            </div>
            <div class="qq-stat">
              <span class="qq-stat-num">{{ presentCategories.length }}</span>
              <span class="qq-stat-label">资质类别</span>
            </div>
          </div>
        </div>

        <div class="qq-entity-sources">
          <span class="qq-small qq-soft">命中来源</span>
          <n-tag v-for="sourceId in entity.sources_hit" :key="sourceId" size="small" :bordered="false" type="primary">
            {{ sources.label(sourceId) }}
          </n-tag>
          <span v-if="entity.sources_hit.length === 0" class="qq-small qq-soft">暂无</span>
          <template v-if="missingLabels.length">
            <span class="qq-entity-divider" />
            <span class="qq-small qq-soft">已接入但本地暂无记录：</span>
            <n-tag v-for="label in missingLabels" :key="label" size="small" :bordered="false">{{ label }}</n-tag>
          </template>
        </div>
      </n-card>

      <n-card size="small">
        <license-matrix
          :records="records"
          :missing-categories="entity.missing_categories"
          :covered-categories="sources.coveredCategories"
        />
      </n-card>
    </template>

    <n-card v-else-if="!error" size="small">
      <empty-state description="该主体在已接入的数据源中没有档案" />
    </n-card>
  </div>
</template>

<style scoped>
.qq-entity-card {
  border-radius: var(--qq-radius);
}

.qq-entity-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
}

.qq-entity-title {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.qq-entity-title h2 {
  margin: 0;
  font-size: 19px;
  font-weight: 650;
  letter-spacing: -0.015em;
}

.qq-entity-meta {
  display: flex;
  align-items: center;
  gap: 28px;
  flex-wrap: wrap;
  margin-top: 12px;
}

.qq-entity-meta-item {
  display: flex;
  align-items: center;
  gap: 8px;
}

.qq-entity-stats {
  display: flex;
  align-items: stretch;
  gap: 10px;
}

.qq-stat {
  min-width: 78px;
  padding: 8px 12px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}

.qq-stat-num {
  font-size: 18px;
  font-weight: 650;
  color: var(--qq-primary);
  line-height: 1.2;
}

.qq-stat-label {
  font-size: 11.5px;
  color: var(--qq-text-soft);
}

.qq-entity-sources {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px dashed var(--qq-border);
}

.qq-entity-divider {
  width: 1px;
  height: 14px;
  background: var(--qq-border);
  margin: 0 4px;
}

@media (max-width: 760px) {
  .qq-entity-stats {
    width: 100%;
  }

  .qq-stat {
    flex: 1;
  }
}
</style>
