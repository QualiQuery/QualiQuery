<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import {
  NAlert,
  NButton,
  NProgress,
  NTag,
  useMessage,
} from 'naive-ui'

import type { ConfigGroup } from '@/api/types'
import {
  desktopUpdateApi,
  formatBytes,
  isDesktopRuntime,
  type DesktopUpdateInfo,
  type MirrorProbe,
  type UpdateCheckResult,
  type UpdateDownloadResult,
  type UpdateProgress,
} from '@/utils/desktopUpdate'

/**
 * 桌面端「更新」tab 的操作区：当前版本、检查 → 下载 → 重启安装、更新源探测。
 *
 * 上面的配置字段（auto_check / channel / mirror / endpoint）由通用 SettingsSection 渲染，
 * 这里读的是页面 draft：改了选项无需先保存，下一次「检查更新」就用新选择。
 */
const props = defineProps<{ config: ConfigGroup }>()

type Stage = 'idle' | 'checking' | 'available' | 'uptodate' | 'downloading' | 'downloaded' | 'installing'

const message = useMessage()
const desktop = isDesktopRuntime()

const info = ref<DesktopUpdateInfo | null>(null)
const infoError = ref<string | null>(null)
const stage = ref<Stage>('idle')
const error = ref<string | null>(null)
const checkResult = ref<UpdateCheckResult | null>(null)
const downloadResult = ref<UpdateDownloadResult | null>(null)
const progress = ref<UpdateProgress | null>(null)
const probes = ref<MirrorProbe[] | null>(null)
const probing = ref(false)
const probeError = ref<string | null>(null)

let unlisten: (() => void) | null = null
let disposed = false

const options = computed(() => ({
  channel: String(props.config?.channel ?? 'stable'),
  mirror: String(props.config?.mirror ?? 'auto'),
  endpoint: String(props.config?.endpoint ?? ''),
}))

const busy = computed(
  () => stage.value === 'checking' || stage.value === 'downloading' || stage.value === 'installing',
)
const mirrorLabel = computed(() => {
  const names: Record<string, string> = {
    auto: '自动（直连优先，失败回退加速镜像）',
    direct: '仅 GitHub 直连',
    'ghproxy.net': 'ghproxy.net',
    'gh-proxy.com': 'gh-proxy.com',
  }
  return names[options.value.mirror] ?? options.value.mirror
})
const customEndpoint = computed(() => options.value.endpoint.trim().length > 0)
const progressPercent = computed(() => {
  const value = progress.value?.percent
  return typeof value === 'number' && Number.isFinite(value) ? Math.max(0, Math.min(100, value)) : 0
})
const progressLabel = computed(() => {
  const p = progress.value
  if (!p) return ''
  const downloaded = formatBytes(p.downloaded)
  const total = p.total ? ` / ${formatBytes(p.total)}` : ''
  if (p.phase === 'verifying') return '下载完成，正在校验更新包签名…'
  if (p.phase === 'installing') return '正在启动安装程序…'
  if (p.phase === 'downloaded') return `下载完成并已验签（${downloaded}）`
  return `正在下载 ${downloaded}${total}（${progressPercent.value.toFixed(1)}%）`
})

async function loadInfo(): Promise<void> {
  if (!desktop) return
  infoError.value = null
  try {
    info.value = await desktopUpdateApi.info()
  } catch (cause) {
    infoError.value = cause instanceof Error ? cause.message : '无法读取桌面壳版本'
  }
}

function resetResult(): void {
  stage.value = 'idle'
  error.value = null
  checkResult.value = null
  downloadResult.value = null
  progress.value = null
}

async function check(): Promise<void> {
  if (busy.value) return
  stage.value = 'checking'
  error.value = null
  checkResult.value = null
  downloadResult.value = null
  progress.value = null
  try {
    const result = await desktopUpdateApi.check(options.value)
    if (disposed) return
    checkResult.value = result
    stage.value = result.available ? 'available' : 'uptodate'
  } catch (cause) {
    if (disposed) return
    error.value = cause instanceof Error ? cause.message : '检查更新失败'
    stage.value = 'idle'
  }
}

async function download(): Promise<void> {
  if (busy.value) return
  stage.value = 'downloading'
  error.value = null
  progress.value = null
  try {
    const result = await desktopUpdateApi.download(options.value)
    if (disposed) return
    downloadResult.value = result
    stage.value = 'downloaded'
    message.success(`v${result.version} 下载完成并通过签名校验`)
  } catch (cause) {
    if (disposed) return
    error.value = cause instanceof Error ? cause.message : '下载更新失败'
    stage.value = 'available'
  }
}

async function install(): Promise<void> {
  if (busy.value) return
  stage.value = 'installing'
  error.value = null
  try {
    await desktopUpdateApi.install()
    // Windows 上壳会启动 NSIS 更新器后自行退出；能走到这里说明安装器已被拉起。
    message.success('安装程序已启动，应用即将退出并自动重启到新版本')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '启动安装程序失败'
    stage.value = 'downloaded'
  }
}

async function probe(): Promise<void> {
  if (probing.value) return
  probing.value = true
  probeError.value = null
  try {
    probes.value = await desktopUpdateApi.probeMirrors()
  } catch (cause) {
    probeError.value = cause instanceof Error ? cause.message : '探测更新源失败'
  } finally {
    probing.value = false
  }
}

watch(
  () => [options.value.channel, options.value.mirror, options.value.endpoint],
  () => {
    if (busy.value) return
    resetResult()
  },
)

onMounted(async () => {
  if (!desktop) return
  await loadInfo()
  try {
    unlisten = await desktopUpdateApi.onProgress((next) => {
      if (disposed) return
      progress.value = next
    })
  } catch {
    // 进度事件是增强体验；订阅失败仍可用最终的返回值。
  }
})

onBeforeUnmount(() => {
  disposed = true
  unlisten?.()
  unlisten = null
})
</script>

<template>
  <div class="update-panel">
    <div class="settings-section-head">
      <div class="settings-section-title">
        <span class="settings-section-name">更新状态</span>
        <span class="settings-section-desc">
          更新包来自 GitHub Release（QualiQuery/QualiQuery），安装前由桌面壳用内嵌公钥校验签名；
          下载失败会按所选更新源依次回退。
        </span>
      </div>
      <div class="settings-section-meta">
        <n-tag v-if="info" size="small" :bordered="false" type="info">当前版本 v{{ info.currentVersion }}</n-tag>
        <span class="settings-section-key qq-mono">{{ info?.platform ?? 'web' }}</span>
      </div>
    </div>

    <n-alert v-if="!desktop" type="warning" :show-icon="true">
      当前不是 Tauri 桌面客户端（浏览器打开），没有自动更新能力。源码 / Docker 部署请用
      <code>git pull</code> 与 <code>pip install -e .</code> 升级；桌面客户端的「更新」tab 才可检查并安装更新。
    </n-alert>

    <n-alert v-if="infoError" type="error" :show-icon="true">{{ infoError }}</n-alert>

    <template v-if="desktop">
      <n-alert v-if="info && !info.supported" type="warning" :show-icon="true">
        自动更新目前只支持 Windows 安装包（当前平台：{{ info.platform }}）。
      </n-alert>

      <div class="update-facts">
        <div class="update-fact">
          <span class="update-fact-label">更新通道</span>
          <span class="qq-mono">{{ options.channel }}</span>
        </div>
        <div class="update-fact">
          <span class="update-fact-label">更新源</span>
          <span>{{ customEndpoint ? '自定义清单（完全覆盖内置源）' : mirrorLabel }}</span>
        </div>
        <div class="update-fact update-fact-wide">
          <span class="update-fact-label">更新清单</span>
          <span class="qq-mono update-url">{{
            customEndpoint ? options.endpoint : 'https://github.com/QualiQuery/QualiQuery/releases/latest/download/latest.json'
          }}</span>
        </div>
      </div>

      <div class="update-actions">
        <n-button
          type="primary"
          size="small"
          :loading="stage === 'checking'"
          :disabled="busy || (info !== null && !info.supported)"
          @click="check"
        >
          检查更新
        </n-button>
        <n-button
          v-if="stage === 'available' || stage === 'downloading'"
          size="small"
          secondary
          :loading="stage === 'downloading'"
          :disabled="busy"
          @click="download"
        >
          {{ stage === 'downloading' ? '下载中…' : '下载更新' }}
        </n-button>
        <n-button
          v-if="stage === 'downloaded'"
          size="small"
          type="primary"
          @click="install"
        >
          立即安装并重启
        </n-button>
        <n-button size="small" quaternary :loading="probing" :disabled="stage === 'downloading' || stage === 'installing'" @click="probe">
          探测可用更新源
        </n-button>
        <span v-if="busy" class="qq-small qq-soft">更新过程中请勿退出应用</span>
      </div>

      <n-alert v-if="error" type="error" :show-icon="true" closable @close="error = null">{{ error }}</n-alert>

      <n-alert v-if="stage === 'uptodate' && checkResult" type="success" :show-icon="true">
        已是最新版本（v{{ checkResult.currentVersion }}）。当前使用的是「{{ checkResult.source }}」更新源。
      </n-alert>

      <n-alert v-if="stage === 'available' && checkResult" type="info" :show-icon="true">
        <template #header>发现新版本 v{{ checkResult.version }}</template>
        <div class="update-notes">
          <div v-if="checkResult.date">发布日期：{{ checkResult.date }}</div>
          <div>
            由「{{ checkResult.source }}」提供，下载主机 <span class="qq-mono">{{ checkResult.downloadHost ?? '未知' }}</span>
          </div>
          <pre v-if="checkResult.notes" class="update-body">{{ checkResult.notes }}</pre>
          <div v-if="checkResult.attempts.some((a) => !a.ok)" class="update-fallback">
            回退记录：
            <span v-for="attempt in checkResult.attempts.filter((a) => !a.ok)" :key="attempt.id">
              {{ attempt.id }} 不可用；</span
            >
          </div>
        </div>
        <n-button type="primary" size="small" :disabled="busy" style="margin-top: 10px" @click="download">
          下载更新
        </n-button>
      </n-alert>

      <div v-if="stage === 'downloading' || stage === 'downloaded' || progress" class="update-progress">
        <div class="update-progress-head">
          <span>{{ progressLabel }}</span>
          <span v-if="progress?.source && progress.source !== 'local'" class="qq-small qq-soft">源：{{ progress.source }}</span>
        </div>
        <n-progress
          type="line"
          :percentage="progressPercent"
          :show-indicator="false"
          :status="stage === 'downloading' ? 'info' : stage === 'downloaded' ? 'success' : 'info'"
        />
        <div v-if="downloadResult" class="qq-small qq-soft">
          已下载并验签：v{{ downloadResult.version }} · {{ formatBytes(downloadResult.size) }} · 等待安装
        </div>
      </div>

      <div v-if="probes || probeError" class="update-probes">
        <div class="update-probes-title">更新源探测（只验证清单可达，不下载安装包）</div>
        <n-alert v-if="probeError" type="error" :show-icon="true">{{ probeError }}</n-alert>
        <div v-else class="update-probe-grid">
          <div v-for="item in probes ?? []" :key="item.id" class="update-probe-row">
            <span class="update-probe-name">{{ item.label }}</span>
            <n-tag size="small" :bordered="false" :type="item.ok ? 'success' : 'error'">
              {{ item.ok ? '可用' : '不可用' }}
            </n-tag>
            <span class="update-probe-meta">{{ item.latencyMs }} ms</span>
            <span v-if="item.ok && item.hasUpdate !== null" class="update-probe-meta">
              {{ item.hasUpdate ? `有新版 v${item.version}` : '清单可达，无新版' }}
            </span>
            <span v-else-if="!item.ok" class="update-probe-error">{{ item.error }}</span>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.update-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--qq-border);
}

.settings-section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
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

.update-facts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 16px;
  padding: 10px 14px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
}

.update-fact {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
  font-size: 12.5px;
  color: var(--qq-text);
}

.update-fact-wide {
  grid-column: 1 / -1;
}

.update-fact-label {
  flex: 0 0 auto;
  color: var(--qq-text-soft);
  font-size: 12px;
}

.update-url {
  overflow-wrap: anywhere;
  color: var(--qq-text-dim);
  font-size: 11.5px;
}

.update-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.update-notes {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12.5px;
}

.update-body {
  margin: 6px 0 0;
  padding: 8px 10px;
  max-height: 180px;
  overflow: auto;
  white-space: pre-wrap;
  border-radius: var(--qq-radius-sm);
  background: rgba(127, 127, 127, 0.1);
  font: inherit;
}

.update-fallback {
  color: var(--qq-text-dim);
  font-size: 12px;
}

.update-progress {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 14px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
}

.update-progress-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  font-size: 12.5px;
}

.update-probes {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.update-probes-title {
  font-size: 12.5px;
  color: var(--qq-text-dim);
}

.update-probe-grid {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.update-probe-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 6px 10px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  font-size: 12.5px;
}

.update-probe-name {
  min-width: 140px;
  font-weight: 600;
}

.update-probe-meta {
  color: var(--qq-text-dim);
}

.update-probe-error {
  flex: 1 1 100%;
  color: var(--qq-text-dim);
  font-size: 11.5px;
  overflow-wrap: anywhere;
}
</style>
