<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { NAlert, NButton, NCard, NSpin, NTabPane, NTabs, NTag, useMessage } from 'naive-ui'

import { ArrowUndoOutline, CodeSlashOutline, RefreshOutline, SaveOutline } from '@vicons/ionicons5'

import { ApiError, USE_MOCK, configApi, http } from '@/api'
import type { ConfigGroup, ConfigObject, ConfigValue, McpHttpStatus } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import EmptyState from '@/components/EmptyState.vue'
import LogConsole from '@/components/LogConsole.vue'
import PageHeader from '@/components/PageHeader.vue'
import AdvancedJsonDrawer from '@/components/settings/AdvancedJsonDrawer.vue'
import AppearanceSection from '@/components/settings/AppearanceSection.vue'
import McpConnect from '@/components/settings/McpConnect.vue'
import SettingsSection from '@/components/settings/SettingsSection.vue'
import UpdateSection from '@/components/settings/UpdateSection.vue'
import { collectChangedPaths, countUnder } from '@/components/settings/diff'
import { CONFIG_GROUPS, EXTRA_GROUP_LABELS } from '@/utils/config'

/**
 * 设置页：读 GET /api/config，写 PUT /api/config。
 *
 * 形态是「顶部一排 tab + 每个 tab 内一张双列栅格」：
 * - 一个 tab = 后端的一个顶层分组（外观是本地偏好，排在最前）；
 * - 每个字段只有**一个**控件，标签 + 一行说明在左，控件右对齐；
 * - 整段配置的 JSON 只有一个入口：页头右侧的「高级（JSON）」抽屉。
 *
 * 后端 config 是任意嵌套对象，分组与字段都按运行时结构渲染，
 * 所以后端加字段不用改这个页面（未知分组会追加成额外 tab）。
 */
const message = useMessage()

const config = ref<ConfigObject | null>(null)
const original = ref<ConfigObject | null>(null)
const draft = ref<ConfigObject | null>(null)
const editable = ref<string[]>([])
const loading = ref(true)
const saving = ref(false)
const error = ref<string | null>(null)
/** 上次保存返回 restart_required：页面顶部常驻一条提示，直到重新读取 */
const restartNeeded = ref(false)
const mcpHttp = ref<McpHttpStatus>()
// 状态与已保存的配置对应，尚未保存的开关不能改变服务运行提示。
const mcpFailed = computed(() =>
  Boolean(mcpHttp.value && !mcpHttp.value.running &&
    (mcpHttp.value.error || original.value?.mcp?.enable === true)),
)
const mcpTitle = computed(() => {
  if (!mcpHttp.value) return '当前后端未提供 MCP HTTP 运行状态'
  if (mcpFailed.value) return 'MCP HTTP 未启动'
  return mcpHttp.value.running ? 'MCP HTTP 运行中' : 'MCP HTTP 已关闭'
})

/*
 * 运行形态：同一份前端既服务网页服务端，也服务桌面客户端。
 * 桌面端由 Tauri 壳层固定 `--host 127.0.0.1 --port 17823` 拉起后端，
 * 「监听地址 / 端口 / 托管 Web UI」在客户端上没有意义，所以这里要知道自己是谁。
 */
type RuntimeProfile = 'desktop' | 'server'

const profile = ref<RuntimeProfile>('server')
const desktopProfile = computed(() => profile.value === 'desktop')

/** 桌面端不渲染的 system 字段：监听这一层已经不归用户管 */
const DESKTOP_HIDDEN_PATHS = ['system.host', 'system.port', 'system.web_ui']
/** 只在桌面客户端存在的分组（托盘 / 开机自启），服务端 profile 下整块不出现 */
const DESKTOP_ONLY_SECTIONS = new Set(['behavior', 'update'])

/** 桌面端「系统」tab 顶上的一句说明：解释这三项为什么不见了 */
const SYSTEM_DESKTOP_NOTE =
  '桌面端固定只监听 127.0.0.1:17823（本机回环），由客户端壳层拉起；不需要配置监听地址、端口或托管 Web UI。'
/**
 * 「系统」分组自己的副标题来自 utils/config.ts（写的是「监听地址、端口、HTTP 超时与并发上限」）。
 * 桌面端把前三项藏了，副标题再提它们就自相矛盾，所以这里换一句；服务端仍用原文案。
 */
const SYSTEM_DESKTOP_DESC = 'HTTP 超时与并发上限（桌面端固定监听本机回环）'

/** 后端没有 CONFIG_GROUPS 元数据的分组，在这里补中文名（顺序仍由 sections 决定） */
const SECTION_LABELS: Record<string, { label: string; desc: string }> = {
  behavior: { label: '启动', desc: '关闭窗口的行为与开机自启，由桌面客户端壳层执行' },
  update: { label: '自动更新', desc: '检查并安装新版桌面客户端；支持 GitHub 直连与加速镜像回退' },
}

const activeTab = ref('appearance')
const advancedOpen = ref(false)

/*
 * tab 与地址栏的 `?tab=` 双向同步：
 * - 直接打开 /settings?tab=log 能落在「日志」上，截图脚本不用再猜坐标点标签；
 * - 手动切 tab 时用 replace 写回地址栏，不往历史里塞一堆记录（后退仍回上一页）。
 */
const route = useRoute()
const router = useRouter()

/** 地址栏里认的 tab 名：分组 key 本身，外加后端字段的另一种叫法 */
const TAB_ALIASES: Record<string, string> = { logging: 'log' }

/**
 * 10 个 tab 在窄窗口里会撑出标签栏右边界（最后一个被藏掉）。
 * 这里只调 tab 之间的间距，不剪标签、不加省略号：
 * ≥1180 用 16px，窄一档 8px，再窄（侧栏展开时内容区只剩 600 出头）收到 4px。
 */
const tabsPadding = ref(16)

function syncTabsPadding(): void {
  const width = window.innerWidth
  tabsPadding.value = width < 1000 ? 0 : width < 1180 ? 8 : 16
}

/** tab 标题用短名（分组标题仍是 utils/config 里的完整中文名） */
const SHORT_LABELS: Record<string, string> = {
  system: '系统',
  behavior: '启动',
  update: '更新',
  captcha: '验证码',
  proxy: '代理',
  risk_avoidance: '风控',
  log: '日志',
  history: '历史',
  auth: '认证',
  mcp: 'MCP',
  cache: '缓存',
}

/**
 * 实际渲染的分组 = 配置里出现的分组（已知顺序在前，未知分组追加在后）。
 *
 * 两条 profile 规则写在这里，而不是散到各组件：
 * - `behavior` 是客户端行为，服务端 profile 下连 tab 都不出现；
 * - `behavior` 紧跟在 `system` 后面 —— 它讲的正是同一件事的下半段
 *   （这个进程怎么被拉起、关掉窗口会发生什么）。
 */
const sections = computed(() => {
  const keys = Object.keys(draft.value ?? {}).filter((key) => {
    // 响应里可能带 `profile` 这类平级标记，只有对象才是配置分组
    if (key === 'profile') return false
    const value = draft.value?.[key]
    return Boolean(value) && typeof value === 'object'
  })
  const known = CONFIG_GROUPS.filter((group) => keys.includes(group.key))
  const extra = keys
    .filter((key) => !CONFIG_GROUPS.some((group) => group.key === key))
    .map((key) => ({
      key,
      label: SECTION_LABELS[key]?.label ?? EXTRA_GROUP_LABELS[key] ?? key,
      desc: SECTION_LABELS[key]?.desc ?? '',
    }))
  const ordered = [...known, ...extra]
  const behaviorAt = ordered.findIndex((section) => section.key === 'behavior')
  if (behaviorAt > 0) {
    const [behavior] = ordered.splice(behaviorAt, 1)
    const systemAt = ordered.findIndex((section) => section.key === 'system')
    ordered.splice(systemAt < 0 ? ordered.length : systemAt + 1, 0, behavior)
  }
  return desktopProfile.value ? ordered : ordered.filter((section) => !DESKTOP_ONLY_SECTIONS.has(section.key))
})

const hiddenPaths = computed(() => (desktopProfile.value ? DESKTOP_HIDDEN_PATHS : []))

const changedPaths = computed(() => collectChangedPaths(draft.value, original.value))
const changedCount = computed(() => changedPaths.value.size)
const dirty = computed(() => changedCount.value > 0)

/** 地址栏的 tab 名 → 真正存在的 tab；不存在就返回 null（别停在空白面板上） */
function resolveTab(raw: unknown): string | null {
  const name = Array.isArray(raw) ? raw[0] : raw
  if (typeof name !== 'string' || !name) return null
  const key = TAB_ALIASES[name] ?? name
  if (key === 'appearance') return key
  return sections.value.some((section) => section.key === key) ? key : null
}

/** 打开页面 / 前进后退时，按地址栏落 tab */
function syncTabFromQuery(): void {
  const wanted = resolveTab(route.query.tab)
  if (wanted && wanted !== activeTab.value) activeTab.value = wanted
}

watch(activeTab, (next) => {
  const current = Array.isArray(route.query.tab) ? route.query.tab[0] : route.query.tab
  if (current === next) return
  void router.replace({ query: { ...route.query, tab: next } })
})

watch(
  () => route.query.tab,
  () => syncTabFromQuery(),
)

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

function sectionValue(key: string): ConfigGroup {
  return (draft.value?.[key] ?? {}) as ConfigGroup
}

/** 字段是否可写：后端给 section 粒度或任意点分前缀粒度都认 */
function editableFor(path: string): boolean {
  const list = editable.value
  if (list.length === 0) return true
  if (list.includes(path)) return true
  const parts = path.split('.')
  for (let i = parts.length - 1; i >= 1; i -= 1) {
    if (list.includes(parts.slice(0, i).join('.'))) return true
  }
  return false
}

function tabLabel(key: string): string {
  return SHORT_LABELS[key] ?? sections.value.find((section) => section.key === key)?.label ?? key
}

function sectionDirty(key: string): boolean {
  return countUnder(changedPaths.value, key) > 0
}

function onSectionChange(section: string, field: string, next: ConfigValue): void {
  if (!draft.value) return
  const current = { ...((draft.value[section] ?? {}) as Record<string, ConfigValue>) }
  current[field] = next
  draft.value = { ...draft.value, [section]: current }
}

/** 后端可能给 "desktop" / "client" / "app" / "tauri"，统一收成两种形态 */
function normalizeProfile(raw: unknown): RuntimeProfile | null {
  const value = Array.isArray(raw) ? raw[0] : raw
  if (typeof value !== 'string') return null
  const lower = value.trim().toLowerCase()
  if (!lower) return null
  if (lower === 'server') return 'server'
  if (['desktop', 'client', 'app', 'tauri'].includes(lower)) return 'desktop'
  return null
}

/**
 * profile 有两个来源，读的是同一个事实：
 * 1. `GET /api/profile` —— 只声明形态的专用接口，优先；
 * 2. `GET /api/config` 响应顶层的 `profile` —— 顺带给的，作为回落。
 *
 * 都拿不到就按 `server` —— 多显示三项一定比「桌面端藏了用户真正需要的字段」安全。
 */
async function resolveProfile(fromConfig: unknown): Promise<void> {
  const declared = normalizeProfile(fromConfig)
  if (!USE_MOCK) {
    try {
      const response = await http.get<{ profile?: string }>('/api/profile', { timeoutMs: 5000 })
      const dedicated = normalizeProfile(response?.profile)
      if (dedicated) {
        profile.value = dedicated
        return
      }
    } catch {
      // 老后端没有这条接口：继续用 /api/config 顺带给的值
    }
  }
  profile.value = declared ?? 'server'
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const response = await configApi.get()
    mcpHttp.value = response.mcp_http
    config.value = response.config
    original.value = clone(response.config)
    draft.value = clone(response.config)
    editable.value = response.editable ?? []
    restartNeeded.value = false
    // 形态要在分组列表被算出来之前定下来，否则 ?tab= 可能落到随后才消失的 tab 上
    await resolveProfile((response as typeof response & { profile?: unknown }).profile)
  } catch (cause) {
    error.value = cause instanceof ApiError ? cause.message : '读取配置失败'
    config.value = null
    draft.value = null
    original.value = null
  } finally {
    loading.value = false
  }
}

function reset(): void {
  if (!original.value) return
  draft.value = clone(original.value)
  message.info('已撤销未保存的修改')
}

async function save(): Promise<void> {
  if (!draft.value) return
  saving.value = true
  try {
    const submitted = clone(draft.value)
    const response = await configApi.update(submitted)
    original.value = submitted
    mcpHttp.value = response.mcp_http
    restartNeeded.value = Boolean(response.restart_required)
    if (mcpFailed.value) {
      message.warning('配置已保存，但 MCP HTTP 未启动。请查看「MCP」页的运行状态。')
    } else {
      message.success('配置已保存')
    }
  } catch (cause) {
    message.error(cause instanceof ApiError ? cause.message : '保存配置失败')
  } finally {
    saving.value = false
  }
}

/* ---------------- 高级（JSON）：整页唯一入口 ---------------- */

function applyAdvanced(next: ConfigObject): void {
  draft.value = next
  advancedOpen.value = false
  restartNeeded.value = false
  message.success('已应用到表单，记得点「保存配置」')
  // 应用到表单后分组可能变了，切到第一个还在的 tab，避免停在空白 tab 上
  if (!sections.value.some((section) => section.key === activeTab.value)) {
    activeTab.value = sections.value[0]?.key ?? 'appearance'
  }
}

onMounted(async () => {
  syncTabsPadding()
  window.addEventListener('resize', syncTabsPadding)
  await load()
  // 分组要等配置读回来才确定，这时才能判断地址栏的 ?tab= 指向的 tab 在不在
  syncTabFromQuery()
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', syncTabsPadding)
})
</script>

<template>
  <div class="qq-page">
    <page-header
      title="设置"
      subtitle="外观偏好仅保存在本机。其他设置在点击「保存配置」后生效。"
    >
      <div class="settings-status">
        <n-tag size="small" :bordered="false" :type="dirty ? 'warning' : 'default'">
          {{ dirty ? `已修改 ${changedCount} 项` : '已同步' }}
        </n-tag>
        <span v-if="USE_MOCK" class="qq-small qq-soft">Mock 模式下保存只在内存生效</span>
      </div>
      <template #actions>
        <n-button size="small" quaternary @click="advancedOpen = true">
          <template #icon>
            <app-icon :icon="CodeSlashOutline" :size="15" />
          </template>
          高级（JSON）
        </n-button>
        <n-button size="small" quaternary :loading="loading" @click="load">
          <template #icon>
            <app-icon :icon="RefreshOutline" :size="15" />
          </template>
          重新读取
        </n-button>
        <n-button size="small" quaternary :disabled="!dirty" @click="reset">
          <template #icon>
            <app-icon :icon="ArrowUndoOutline" :size="15" />
          </template>
          撤销
        </n-button>
        <n-button size="small" type="primary" :loading="saving" :disabled="!dirty" @click="save">
          <template #icon>
            <app-icon :icon="SaveOutline" :size="15" />
          </template>
          保存配置
        </n-button>
      </template>
    </page-header>

    <n-alert v-if="error" type="error" :show-icon="true">
      <div class="qq-row" style="justify-content: space-between; gap: 12px">
        <span>{{ error }}</span>
        <n-button size="tiny" secondary @click="load">重试</n-button>
      </div>
    </n-alert>

    <n-alert v-if="restartNeeded" type="warning" :show-icon="true" closable @close="restartNeeded = false">
      配置已保存，但其中部分项（如监听地址 / 端口）要重启后端进程才会生效。
    </n-alert>

    <n-spin :show="loading">
      <n-card v-if="draft" size="small" class="settings-card">
        <n-tabs v-model:value="activeTab" type="line" animated size="small" :tabs-padding="tabsPadding">
          <n-tab-pane name="appearance" tab="外观">
            <appearance-section />
          </n-tab-pane>

          <n-tab-pane
            v-for="section in sections"
            :key="section.key"
            :name="section.key"
            :display-directive="section.key === 'log' ? 'show' : 'if'"
          >
            <template #tab>
              <span class="settings-tab">
                {{ tabLabel(section.key) }}
                <span v-if="sectionDirty(section.key)" class="settings-tab-dot" aria-hidden="true" />
              </span>
            </template>

            <n-alert
              v-if="section.key === 'mcp'"
              :type="mcpFailed ? 'warning' : mcpHttp?.running ? 'success' : 'info'"
              :title="mcpTitle"
              class="mcp-status"
            >
              <template v-if="mcpFailed">
                <div>{{ mcpHttp?.error || '服务暂不可用。请检查端口与运行日志。' }}</div>
                <div v-if="mcpHttp?.error?.includes('缺少 MCP 依赖')">
                  <template v-if="desktopProfile">请安装包含 MCP 组件的新版桌面客户端。</template>
                  <template v-else>请为服务安装 <code>qualiquery[mcp]</code> 依赖并重启。使用 Docker 时请重新构建包含该依赖的镜像。</template>
                </div>
                <div v-else>如果端口已占用，请更换端口并保存，再同步客户端连接地址。</div>
              </template>
              <template v-else-if="mcpHttp?.running">
                服务所在环境的回环地址为 <code>{{ mcpHttp.url }}</code>。更换端口后请同步客户端地址。
              </template>
              <template v-else-if="mcpHttp">启用并保存后，本机客户端可通过 HTTP 连接。</template>
              <template v-else>请检查后端版本。使用 stdio 的客户端不依赖此开关。</template>
              <div v-if="sectionDirty('mcp')">以上为当前运行状态。修改将在保存后应用。</div>
            </n-alert>

            <mcp-connect v-if="section.key === 'mcp'" :status="mcpHttp" />

            <settings-section
              :section-key="section.key"
              :label="section.label"
              :desc="desktopProfile && section.key === 'system' ? SYSTEM_DESKTOP_DESC : section.desc"
              :value="sectionValue(section.key)"
              :editable-for="editableFor"
              :changed-paths="changedPaths"
              :hidden-paths="hiddenPaths"
              :note="desktopProfile && section.key === 'system' ? SYSTEM_DESKTOP_NOTE : ''"
              @change="(field, next) => onSectionChange(section.key, field, next)"
            />

            <!-- 运行日志属于「日志」tab：不再挂在页面底部当独立卡片 -->
            <log-console v-if="section.key === 'log'" class="settings-log" />

            <!-- 更新 tab：上面是配置字段（自动检查/通道/镜像/自定义清单），下面是检查/下载/安装/探测 -->
            <update-section
              v-if="desktopProfile && section.key === 'update'"
              :config="sectionValue('update')"
            />
          </n-tab-pane>
        </n-tabs>
      </n-card>

      <n-card v-else-if="!loading && !error" size="small">
        <empty-state description="后端没有返回配置">
          <template #action>
            <n-button size="small" secondary @click="load">重新读取</n-button>
          </template>
        </empty-state>
      </n-card>
    </n-spin>

    <advanced-json-drawer v-model:show="advancedOpen" :draft="draft" @apply="applyAdvanced" />
  </div>
</template>

<style scoped>
.mcp-status {
  margin: 12px 0;
  overflow-wrap: anywhere;
}

.settings-status {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 6px;
}

.settings-card {
  border-radius: var(--qq-radius);
}

.settings-tab {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.settings-tab-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: var(--qq-accent);
}

/*
 * 「日志」tab 里配置字段在上、运行日志在下：留一点间距，
 * 并把日志卡片的边框压成和小节一致，避免卡片里再套一张浮起来的卡。
 */
.settings-log {
  margin-top: 16px;
  /* class 落在 LogConsole 的根元素（n-card）上，直接压平圆角与阴影 */
  border-radius: var(--qq-radius-sm);
  box-shadow: none;
}

/* tab 面板顶上留一点呼吸，别让第一行字段贴着标签栏 */
.settings-card :deep(.n-tab-pane) {
  padding-top: 14px;
}

/*
 * 10 个 tab 在窄屏（侧栏还展开、内容区只剩 600px 左右）装不下，
 * naive-ui 默认 overflow-x: hidden，最后一个 tab 会被直接藏掉；
 * 这里放开横向滚动，滚一下就能看到「缓存」。
 */
.settings-card :deep(.n-tabs-nav-scroll-wrapper) {
  overflow-x: auto;
}

.settings-card :deep(.n-tabs-nav-scroll-wrapper)::-webkit-scrollbar {
  height: 0;
}
</style>
