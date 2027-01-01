<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, ref, type Component } from 'vue'

import { useRoute, useRouter } from 'vue-router'

import {
  NAvatar,
  NBadge,
  NButton,
  NDrawer,
  NDrawerContent,
  NDropdown,
  NLayout,
  NLayoutContent,
  NLayoutHeader,
  NLayoutSider,
  NMenu,
  NTag,
  NTooltip,
  useMessage,
  useNotification,
  type DropdownOption,
  type MenuOption,
} from 'naive-ui'

import {
  CheckmarkOutline,
  ChevronBackOutline,
  ChevronForwardOutline,
  CloudOfflineOutline,
  ContrastOutline,
  FlashOutline,
  GridOutline,
  LayersOutline,
  ListOutline,
  LogOutOutline,
  MenuOutline,
  MoonOutline,
  PersonCircleOutline,
  PulseOutline,
  SearchOutline,
  SettingsOutline,
  SunnyOutline,
  TimeOutline,
} from '@vicons/ionicons5'

import { ApiError, USE_MOCK, configApi, healthApi } from '@/api'
import AppIcon from '@/components/AppIcon.vue'
import { useAuthStore } from '@/stores/auth'
import { useJobsStore } from '@/stores/jobs'
import { useSourcesStore } from '@/stores/sources'
import { useThemeStore, type ThemeMode } from '@/stores/theme'
import { sourceFlagLabel } from '@/utils/channels'
import { desktopUpdateApi, isDesktopRuntime } from '@/utils/desktopUpdate'

interface HealthState {
  ok: boolean
  version: string
  sources: number
  checkedAt: string | null
  error: string | null
}

const COLLAPSE_KEY = 'qq.siderCollapsed'

const route = useRoute()
const router = useRouter()
const message = useMessage()
const notification = useNotification()
const auth = useAuthStore()
const jobs = useJobsStore()
const sourcesStore = useSourcesStore()
const themeStore = useThemeStore()

const collapsed = ref(readCollapsed())
const health = ref<HealthState>({ ok: false, version: '', sources: 0, checkedAt: null, error: null })
const isNarrow = ref(window.innerWidth < 900)
const mobileMenu = ref(false)
let healthTimer: ReturnType<typeof setInterval> | null = null
let startupUpdateChecked = false

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSE_KEY) === '1'
  } catch {
    return false
  }
}

function persistCollapsed(): void {
  try {
    localStorage.setItem(COLLAPSE_KEY, collapsed.value ? '1' : '0')
  } catch {
    /* ignore */
  }
}

function toggleCollapsed(): void {
  if (isNarrow.value) {
    mobileMenu.value = !mobileMenu.value
    return
  }
  collapsed.value = !collapsed.value
  persistCollapsed()
}

const renderIcon = (component: Component) => () => h(AppIcon, { icon: component, size: 19 })

const jobsLabel = () => {
  if (jobs.runningCount <= 0) return '任务队列'
  return h('span', { class: 'qq-menu-label' }, [
    '任务队列',
    h(NBadge, { value: jobs.runningCount, type: 'info', offset: [8, -2], showZero: false }),
  ])
}

/**
 * 侧栏两组：速查（用户的第一直觉） + 工作台（重活）。
 * 顺序与信息架构一致，不在菜单里塞任何非导航项。
 *
 * 一键全查排在最前：它是产品主入口（只给一个名字就查完所有口径），
 * 机构速查退到第二项（用户已经知道该找哪个部门时才走那条路）。
 */
const menuOptions = computed<MenuOption[]>(() => [
  {
    type: 'group',
    key: 'group-quick',
    label: '速查',
    children: [
      { key: 'entity-lookup', label: '一键全查', icon: renderIcon(LayersOutline) },
      { key: 'quick', label: '机构速查', icon: renderIcon(SearchOutline) },
    ],
  },
  {
    type: 'group',
    key: 'group-workspace',
    label: '工作台',
    children: [
      { key: 'console', label: '查询台', icon: renderIcon(GridOutline) },
      { key: 'jobs', label: jobsLabel, icon: renderIcon(ListOutline) },
      { key: 'history', label: '查询历史', icon: renderIcon(TimeOutline) },
      { key: 'sources', label: '数据源', icon: renderIcon(FlashOutline) },
      { key: 'settings', label: '设置', icon: renderIcon(SettingsOutline) },
    ],
  },
])

/** 详情页高亮父级菜单，而不是让整个侧栏「无选中」 */
const ACTIVE_ALIAS: Record<string, string> = {
  'quick-institution': 'quick',
  // 主体档案由「一键全查」结果卡进入，高亮回主入口
  entity: 'entity-lookup',
}

const activeKey = computed<string | null>(() => {
  const name = typeof route.name === 'string' ? route.name : ''
  if (name in ACTIVE_ALIAS) return ACTIVE_ALIAS[name] || null
  return ['entity-lookup', 'quick', 'console', 'jobs', 'history', 'sources', 'settings'].includes(name)
    ? name
    : null
})

const pageTitle = computed(() => (route.meta.title as string | undefined) ?? 'QualiQuery')

const displayName = computed(() => auth.user?.username ?? (auth.enabled ? '未登录' : '本地模式'))

/**
 * 顶栏数据源 pill 的 tooltip：显示真实数据源清单（最多 6 个 + 「等 N 个」）。
 *
 * 原来的内容只有「后端在线 / N 个数据源已注册」两行，`/api/health` 一旦失败或
 * 还没回来就只剩一个空盒子（用户看到的就是「hover 出个空白 tooltip」）。
 * 现在内容来自 `/api/sources`，并且**任何状态下都有文案**，不会再出现空盒子。
 */
const TIP_SOURCE_LIMIT = 6
const tipSources = computed(() => sourcesStore.items.slice(0, TIP_SOURCE_LIMIT))
const tipTotal = computed(() => sourcesStore.items.length || health.value.sources)

const themeIcon = computed(() => {
  // 「自动」用对比度图标，而不是循环箭头：循环箭头读起来像「刷新」
  if (themeStore.mode === 'system') return ContrastOutline
  return themeStore.isDark ? MoonOutline : SunnyOutline
})

/**
 * 主题切换改成下拉：三个选项一次看全，当前项打勾。
 * 循环按钮的问题是「点一下跳一个，想知道第三个状态得点两次」，而且看不出还有哪些选择。
 */
function themeOption(key: ThemeMode, label: string, icon: Component): DropdownOption {
  return {
    key,
    icon: renderIcon(icon),
    label: () =>
      h('span', { class: 'qq-theme-option' }, [
        h('span', label),
        themeStore.mode === key ? h(AppIcon, { icon: CheckmarkOutline, size: 14, tone: 'primary' }) : null,
      ]),
  }
}

const themeOptions = computed<DropdownOption[]>(() => [
  themeOption('dark', '暗色模式', MoonOutline),
  themeOption('light', '浅色模式', SunnyOutline),
  themeOption('system', '跟随系统', ContrastOutline),
])

function handleThemeSelect(key: string): void {
  themeStore.setMode(key as ThemeMode)
}

const userOptions = computed<DropdownOption[]>(() => [
  { key: 'account', label: auth.enabled ? `账号：${auth.user?.username ?? '—'}` : '未启用认证', disabled: true },
  { type: 'divider', key: 'd1' },
  { key: 'history', label: '查询历史', icon: renderIcon(TimeOutline) },
  { key: 'settings', label: '设置', icon: renderIcon(SettingsOutline) },
  { type: 'divider', key: 'd2' },
  { key: 'logout', label: '退出登录', icon: renderIcon(LogOutOutline) },
])

function handleMenuSelect(key: string): void {
  mobileMenu.value = false
  if (key === activeKey.value && key === route.name) return
  void router.push({ name: key })
}

async function handleUserSelect(key: string): Promise<void> {
  if (key === 'history' || key === 'settings') {
    void router.push({ name: key })
    return
  }
  if (key === 'logout') {
    await auth.logout()
    jobs.reset()
    message.success('已退出登录')
    if (auth.enabled) await router.replace({ name: 'login' })
    else await router.replace({ name: 'quick' })
  }
}

async function refreshHealth(): Promise<void> {
  try {
    const response = await healthApi.get()
    health.value = {
      ok: response.status === 'ok',
      version: response.version,
      sources: response.sources,
      checkedAt: new Date().toISOString(),
      error: null,
    }
  } catch (error) {
    health.value = {
      ok: false,
      version: '',
      sources: 0,
      checkedAt: new Date().toISOString(),
      error: error instanceof ApiError ? error.message : '无法连接后端服务',
    }
  }
}

function onResize(): void {
  isNarrow.value = window.innerWidth < 900
  if (!isNarrow.value) mobileMenu.value = false
}

/**
 * 桌面端启动时按 config.update 自动检查一次更新（只提示，不静默下载/安装）。
 * 失败静默：源不可达或网络受限时用户仍可到「设置 → 更新」手动重试。
 */
async function autoCheckForUpdates(): Promise<void> {
  if (startupUpdateChecked || USE_MOCK || !isDesktopRuntime()) return
  startupUpdateChecked = true
  try {
    const response = await configApi.get()
    const update = (response.config.update ?? {}) as Record<string, unknown>
    if (update.auto_check === false) return
    const result = await desktopUpdateApi.check({
      channel: String(update.channel ?? 'stable'),
      mirror: String(update.mirror ?? 'auto'),
      endpoint: String(update.endpoint ?? ''),
    })
    if (!result.available) return
    notification.info({
      title: `QualiQuery v${result.version} 可用`,
      content: '到「设置 → 更新」查看更新说明并下载安装；不会在后台静默安装。',
      duration: 8000,
      keepAliveOnHover: true,
    })
  } catch {
    // 启动自动检查失败不打扰用户；详细错误可在设置页手动检查时看到。
  }
}

onMounted(() => {
  onResize()
  window.addEventListener('resize', onResize)
  void refreshHealth()
  // 顶栏 pill 的 tooltip 要列真实数据源，和「数据源」页共用同一份 store
  void sourcesStore.load()
  void autoCheckForUpdates()
  healthTimer = setInterval(() => void refreshHealth(), 60_000)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  if (healthTimer) clearInterval(healthTimer)
  healthTimer = null
})
</script>

<template>
  <n-drawer v-if="isNarrow" v-model:show="mobileMenu" placement="left" width="min(280px, 88vw)">
    <n-drawer-content title="QualiQuery" closable>
      <n-menu :value="activeKey" :options="menuOptions" :indent="12" @update:value="handleMenuSelect" />
    </n-drawer-content>
  </n-drawer>
  <n-layout has-sider class="qq-shell">
    <n-layout-sider v-if="!isNarrow"
      bordered
      collapse-mode="width"
      :collapsed-width="70"
      :width="232"
      :collapsed="collapsed"
      :native-scrollbar="false"
      class="qq-sider"
    >
      <div class="qq-brand" :class="{ 'is-collapsed': collapsed }">
        <!-- 品牌位：图标用设计侧定稿的 /brand/icon.svg，不自绘 -->
        <img class="qq-logo" src="/brand/icon.svg" alt="QualiQuery" width="28" height="28" />
        <div v-if="!collapsed" class="qq-brand-text">
          <strong class="qq-brand-name">
            <span class="qq-brand-name-a">Quali</span><span class="qq-brand-name-b">Query</span>
          </strong>
          <span>资质聚合查询</span>
        </div>
      </div>

      <div class="qq-sider-nav">
        <n-menu
          :value="activeKey"
          :collapsed="collapsed"
          :collapsed-width="70"
          :collapsed-icon-size="20"
          :options="menuOptions"
          :indent="16"
          :default-expand-all="true"
          @update:value="handleMenuSelect"
        />
      </div>

      <div v-if="!collapsed" class="qq-sider-foot">
        <span>单端口部署 · 聚合层</span>
        <n-tag v-if="USE_MOCK" size="tiny" :bordered="false" class="qq-mock-tag">MOCK</n-tag>
      </div>
    </n-layout-sider>

    <n-layout class="qq-main-layout">
      <n-layout-header bordered class="qq-header">
        <div class="qq-header-left">
          <n-button
            quaternary
            circle
            size="small"
            :title="isNarrow ? '打开导航' : collapsed ? '展开侧栏' : '收起侧栏'"
            :aria-label="isNarrow ? '打开导航' : collapsed ? '展开侧栏' : '收起侧栏'"
            :aria-expanded="isNarrow ? mobileMenu : !collapsed"
            @click="toggleCollapsed"
          >
            <template #icon>
              <app-icon :icon="isNarrow ? MenuOutline : collapsed ? ChevronForwardOutline : ChevronBackOutline" :size="17" />
            </template>
          </n-button>
          <div class="qq-header-title">
            <span class="qq-page-title">{{ pageTitle }}</span>
            <span class="qq-page-path">{{ route.path }}</span>
          </div>
        </div>

        <div class="qq-header-right">
          <n-tooltip trigger="hover" placement="bottom">
            <template #trigger>
              <div class="qq-health" :class="{ 'is-bad': !health.ok }">
                <app-icon
                  :icon="health.ok ? PulseOutline : CloudOfflineOutline"
                  :size="15"
                  :tone="health.ok ? 'primary' : 'danger'"
                />
                <span v-if="!isNarrow">{{ health.ok ? `${health.sources} 个数据源` : '后端未连接' }}</span>
              </div>
            </template>
            <!--
              任何状态下都必须有文案：后端刚起、/api/health 未回、空清单……
              用户实测报过「hover 出一个空白 tooltip」，空盒子比不显示更糟。
            -->
            <div class="qq-health-tip">
              <div class="qq-health-tip-head">
                <template v-if="health.ok">后端在线 · v{{ health.version }} · {{ tipTotal }} 个数据源</template>
                <template v-else>{{ health.error ?? '无法连接后端服务' }}</template>
              </div>
              <ul v-if="tipSources.length" class="qq-health-tip-list">
                <li v-for="source in tipSources" :key="source.id" class="qq-health-tip-item">
                  <span class="qq-health-tip-name">{{ source.label }}</span>
                  <span class="qq-health-tip-flag">{{ sourceFlagLabel(source) }}</span>
                </li>
              </ul>
              <div v-else-if="sourcesStore.loading" class="qq-health-hint">数据源清单加载中…</div>
              <div v-else class="qq-health-hint">数据源清单未取到（GET /api/sources），去「数据源」页看详情</div>
              <div v-if="tipTotal > tipSources.length" class="qq-health-hint">
                共 {{ tipTotal }} 个，这里列前 {{ tipSources.length }} 个 · 去「数据源」页看全部
              </div>
              <div v-else-if="!health.ok" class="qq-health-hint">Mock 模式请设置 VITE_USE_MOCK=1</div>
            </div>
          </n-tooltip>

          <!--
            主题改成下拉三选一（暗色 / 浅色 / 跟随系统）。
            这里不再套 tooltip：触发器是 dropdown 组件而不是元素，
            套一层会触发 Vue「directive on non-element root」告警，而且下拉本身就是提示。
          -->
          <n-dropdown
            :options="themeOptions"
            trigger="click"
            placement="bottom-end"
            :title="`主题：${themeStore.modeLabel}`"
            @select="handleThemeSelect"
          >
            <n-button quaternary circle size="small" :title="`主题：${themeStore.modeLabel}`">
              <template #icon>
                <app-icon :icon="themeIcon" :size="17" />
              </template>
            </n-button>
          </n-dropdown>

          <n-dropdown :options="userOptions" trigger="click" @select="handleUserSelect">
            <button class="qq-user" type="button" :aria-label="displayName">
              <n-avatar round size="small" class="qq-avatar">
                <app-icon :icon="PersonCircleOutline" :size="18" />
              </n-avatar>
              <span v-if="!isNarrow" class="qq-user-name">{{ displayName }}</span>
            </button>
          </n-dropdown>
        </div>
      </n-layout-header>

      <n-layout-content class="qq-content" :native-scrollbar="false" content-style="min-height: 100%;">
        <router-view v-slot="{ Component }">
          <component :is="Component" />
        </router-view>
      </n-layout-content>
    </n-layout>
  </n-layout>
</template>

<style scoped>
.qq-shell {
  height: 100vh;
}

.qq-sider {
  display: flex;
  flex-direction: column;
}

.qq-brand {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 20px 18px 16px;
  min-height: 64px;
}

.qq-brand.is-collapsed {
  justify-content: center;
  padding-left: 8px;
  padding-right: 8px;
}

.qq-logo {
  width: 28px;
  height: 28px;
  flex: none;
  display: block;
  border-radius: 7px;
  user-select: none;
  -webkit-user-drag: none;
}

.qq-brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.3;
  overflow: hidden;
  gap: 1px;
}

.qq-brand-name {
  font-size: 15px;
  font-weight: 600;
  letter-spacing: -0.5px;
  color: var(--qq-text);
}

/* 锁定稿里 Query 用石青：暗色下就是 #4C97B8，浅色自动跟到对应 token */
.qq-brand-name-b {
  color: var(--qq-primary);
}

.qq-brand-text > span {
  font-size: 11px;
  color: var(--qq-text-soft);
  white-space: nowrap;
  letter-spacing: 0.2px;
}

.qq-sider-nav {
  flex: 1;
  overflow-y: auto;
  padding: 2px 0 8px;
}

.qq-sider-foot {
  margin-top: auto;
  padding: 14px 18px 18px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 11px;
  color: var(--qq-text-soft);
  border-top: 1px solid var(--qq-border);
}

.qq-mock-tag {
  color: var(--qq-accent);
  background: var(--qq-accent-soft);
}

/* ---
   选中态：12% 石青底 + 石青 3px 左条。
   铜色不进侧栏：蓝底配橙条对比太跳，铜色只留给徽章 / 数据高亮 / 源卡小圆点。
   --- */
.qq-sider :deep(.n-menu-item-content::before) {
  transition: background-color 0.18s ease;
}

.qq-sider :deep(.n-menu-item-content.n-menu-item-content--selected::before) {
  background-color: var(--qq-primary-soft) !important;
  box-shadow: inset 3px 0 0 0 var(--qq-primary);
}

.qq-sider :deep(.n-menu-item-content:hover::before) {
  background-color: var(--qq-primary-softer);
}

.qq-sider :deep(.n-menu-item-content.n-menu-item-content--selected:hover::before) {
  background-color: var(--qq-primary-soft) !important;
}

.qq-sider :deep(.n-menu-item-content-header) {
  font-size: 13px;
  letter-spacing: -0.005em;
}

.qq-sider :deep(.n-menu-item-content--selected .n-menu-item-content-header) {
  font-weight: 600;
}

.qq-sider :deep(.n-menu-item-group-title) {
  font-size: 11px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  padding-top: 14px;
  opacity: 0.9;
}

.qq-main-layout {
  height: 100vh;
  /* 让背景图案层透出来：外壳透明，只留侧栏 / 顶栏的卡片色 */
  background: transparent;
}

.qq-shell {
  background: transparent;
}

.qq-header {
  height: 58px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px 0 14px;
  gap: 16px;
}

.qq-header-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.qq-header-title {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}

.qq-page-title {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 15px;
  font-weight: 600;
  letter-spacing: -0.01em;
}

.qq-page-path {
  font-family: var(--qq-mono);
  font-size: 11.5px;
  color: var(--qq-text-soft);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.qq-header-right {
  display: flex;
  align-items: center;
  gap: 6px;
}

.qq-health {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 11px;
  border-radius: 999px;
  border: 1px solid var(--qq-border);
  color: var(--qq-text-dim);
  font-size: 12px;
  background: var(--qq-surface-2);
  cursor: default;
}

.qq-health.is-bad {
  border-color: var(--qq-border);
  color: var(--qq-text-dim);
}

.qq-health-tip {
  font-size: 12px;
  line-height: 1.7;
  /* tooltip 内容 teleport 到 body，scoped 样式命中不到子元素，颜色用继承 + 半透明 */
  max-width: 300px;
}

.qq-health-tip-head {
  font-weight: 600;
  margin-bottom: 4px;
}

.qq-health-tip-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.qq-health-tip-item {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}

.qq-health-tip-name {
  min-width: 0;
  /* tooltip 里给完整源名：宽到放不下就折行，不截断（截断的名字读不出是哪个源） */
  white-space: normal;
  word-break: break-word;
  overflow-wrap: anywhere;
}

.qq-health-tip-flag {
  flex: none;
  font-size: 10.5px;
  line-height: 1.5;
  padding: 0 5px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.14);
  white-space: nowrap;
}

.qq-health-hint {
  /* tooltip 底色在深浅两套主题下都是深色，这里只降不透明度，不写死颜色 */
  opacity: 0.72;
}

.qq-user {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  border: none;
  background: transparent;
  padding: 4px 6px;
  border-radius: 8px;
  cursor: pointer;
  color: var(--qq-text);
}

.qq-user:hover {
  background: var(--qq-surface-2);
}

.qq-avatar {
  background: var(--qq-primary-soft);
  color: var(--qq-primary);
}

.qq-user-name {
  font-size: 12.5px;
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.qq-content {
  height: calc(100vh - 58px);
  background: transparent;
}

/* 下拉里的主题项：标签左、当前项打勾右 */
.qq-theme-option {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  min-width: 96px;
}

.qq-menu-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

@media (max-width: 900px) {
  .qq-page-path {
    display: none;
  }

  .qq-header {
    padding-right: 10px;
  }
}
</style>
