<script setup lang="ts">
import { computed, defineComponent, h, onBeforeUnmount, onMounted, ref, type PropType } from 'vue'

import { NAlert, NButton, NEllipsis, NPagination, NTag, useMessage } from 'naive-ui'

import { CopyOutline, DocumentTextOutline, OpenOutline } from '@vicons/ionicons5'

import type { SchemaColumn } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import { sourceShortLabel } from '@/schema/sources'
import { useSchemaStore } from '@/stores/schema'
import { useSourcesStore } from '@/stores/sources'
import { downloadText, fileStamp, safeFilePart, toCsv, toTsv } from '@/utils/export'
import { copyText, recordStatusTone } from '@/utils/format'
import type { IcpRowView } from '@/utils/icp'
import {
  allowsClip,
  cellText,
  resolveColumns,
  type CellView,
  type ResolveContext,
} from '@/utils/resultColumns'

import EmptyState from './EmptyState.vue'

/**
 * 结果表：**按资质类别 + 数据源变体选列**（`GET /api/schema`）。
 *
 * 关键决定：
 * - 列定义来自后端（含 `variants[source_id]`）；接口不可用时用 src/schema/builtin.ts
 *   等价兜底，并在顶部明确提示「列定义未加载，使用通用视图」。
 * - 全空列自动隐藏（见 utils/resultColumns.resolveColumns）：类别列定义是并集，
 *   某个渠道下必有几列恒空；隐藏只影响表格，抽屉仍是全量字段。
 * - `wrap:true` 的列换行显示（主体名 / 算法名不允许被省略号吃掉）；其余列截断
 *   但必须带 tooltip 给完整值。
 * - 列宽按 `width` 权重分配，并且**总量压进容器可用宽度**：差几十像素就横向滚动
 *   会把最右一列切掉半截，右边缘看起来像多出一条竖线（用户实测报过）。
 * - 一行数据里混了多个 category / 多个 source 变体时，按「类别 + 变体」分组，
 *   每组一个小标题。
 * - 行不可点击；「查看全部字段」按钮把原始记录抛给父级的抽屉。
 */
const props = withDefaults(
  defineProps<{
    rows: IcpRowView[]
    loading?: boolean
    page?: number
    pageSize?: number
    total?: number
    serverPagination?: boolean
    unknownTotal?: boolean
    emptyText?: string
    showSource?: boolean
    /** source_id → 展示名；缺省时回落到 sources store */
    sourceLabels?: Record<string, string>
    /** 本次查询的关键词：给 CSV 的「关键词」列用 */
    subject?: string
    /** 是否显示复制/导出工具条 */
    exportable?: boolean
  }>(),
  {
    loading: false,
    page: 1,
    pageSize: 10,
    total: 0,
    serverPagination: false,
    emptyText: '没有查询到备案记录',
    showSource: true,
    sourceLabels: () => ({}),
    subject: '',
    exportable: true,
  },
)

const emit = defineEmits<{
  (event: 'update:page', value: number): void
  (event: 'update:pageSize', value: number): void
  /** 点「查看全部字段」时抛给父级（父级决定开哪个抽屉） */
  (event: 'inspect', row: IcpRowView): void
}>()

const message = useMessage()
const schema = useSchemaStore()
const sources = useSourcesStore()

/* ------------------------------------------------------------------ */
/* 单元格                                                              */
/* ------------------------------------------------------------------ */

/** 表格本体是原生 <table>（为了分组 + wrap 不被 ellipsis 吃掉），单元格内容做成组件 */
const CellRenderer = defineComponent({
  name: 'QqResultCell',
  props: {
    cell: { type: Object as PropType<CellView>, required: true },
    column: { type: Object as PropType<SchemaColumn>, required: true },
    maxWidth: { type: Number, default: 160 },
    /** 值短到能完整放下时不必套 ellipsis（日期、状态这类短值截断反而更难读） */
    clip: { type: Boolean, default: true },
  },
  setup(cellProps) {
    return () => renderCell(cellProps.cell, cellProps.column, cellProps.maxWidth, cellProps.clip)
  },
})

/** 一个单元格：链接 / 状态标签 / 换行文本 / 截断文本，四种形态由列定义决定 */
/** 粗略估一行文本的像素宽：全角按 12px、半角按 7px，用于判断「这一列放不放得下」 */
function estimateTextWidth(text: string): number {
  let width = 0
  for (const char of text) {
    const code = char.codePointAt(0) ?? 0
    width += code > 0x2e80 ? 12 : 7
  }
  return width
}

function renderCell(cell: CellView, column: SchemaColumn, maxWidth: number, clip: boolean) {
  // 链接列（例如网信办的「公示内容」）：整格就是一个入口
  if (column.link) {
    // 值取不到时**整格留空**：不渲染「—」，更不能拼出打不开的空链接
    if (!cell.href) return null
    return h(
      'a',
      {
        class: 'qq-cell-link',
        href: cell.href,
        target: '_blank',
        rel: 'noopener noreferrer',
        title: cell.href,
        onClick: (event: MouseEvent) => event.stopPropagation(),
      },
      [h('span', column.link_label ?? '查看公示'), h(AppIcon, { icon: OpenOutline, size: 13 })],
    )
  }

  if (column.tag) {
    if (cell.text === '—') return h('span', { class: 'qq-cell-plain' }, '—')
    const tone = cell.statusKey ? recordStatusTone(cell.statusKey) : 'default'
    // tag 列禁止截断，所以把完整值挂成原生 title，极窄视口下也不至于只剩半截
    return h(NTag, { size: 'small', bordered: false, type: tone, title: cell.text }, { default: () => cell.text })
  }

  if (column.wrap) {
    // wrap 列：显式换行，禁止 ellipsis（这是「主体被截断」的直接修复）
    return h(
      'span',
      { class: 'qq-cell-wrap', title: cell.raw === '—' ? undefined : cell.raw },
      cell.text,
    )
  }

  // 短值（日期、编号这类）不截断：套 ellipsis 只会把 2025-09-10 变成 2025-09-…
  if (!clip) {
    return h('span', { class: 'qq-cell-plain', title: cell.text.length > 16 ? cell.text : undefined }, cell.text)
  }

  // 其余列可截断，但必须带 tooltip 给完整值
  return h(
    NEllipsis,
    { style: `max-width: ${Math.max(72, maxWidth)}px`, tooltip: true, class: 'qq-cell-clip' },
    { default: () => cell.text },
  )
}

const totalCount = computed(() => (props.serverPagination ? props.total : props.rows.length))

const displayRows = computed(() => {
  if (props.serverPagination) return props.rows
  const start = (Math.max(1, props.page) - 1) * props.pageSize
  return props.rows.slice(start, start + props.pageSize)
})

function sourceLabelOf(sourceId: string): string {
  return props.sourceLabels?.[sourceId] ?? sources.label(sourceId)
}

/** 表格里显示的短名（完整名进 title）：次要列不允许出现省略号 */
function sourceShortOf(sourceId: string): string {
  return sourceShortLabel(sourceId, sourceLabelOf(sourceId))
}

/* ------------------------------------------------------------------ */
/* 列宽：权重口径的理想宽 + 可用宽度兜底（不溢出、也不把列压成一条）      */
/* ------------------------------------------------------------------ */

/** 尾部两列是表格自带的（不属于 schema）：操作列只放一个图标按钮 */
const ACTIONS_WIDTH = 56
/** 「来源」列只在类别列定义里没有 source_id 时补出来 */
const SOURCE_WIDTH = 120
/** 没测到可用宽度时（首帧）沿用的旧口径 */
const WIDTH_BASE = 800

const rootEl = ref<HTMLElement | null>(null)
/**
 * 表格可用宽度（px）。
 *
 * 为什么要实测：列宽一旦比容器宽出几十像素，`.qq-table-scroll` 就会横向滚动，
 * 最右一列被切掉一半、行分隔线也停在切割处——看起来像「右边缘多了一条竖线」。
 * 把列宽**总量压进可用宽度**，表格正好铺满容器，右边缘就是容器自己的边。
 */
const available = ref(0)
let resizeObserver: ResizeObserver | null = null

function measureAvailable(): void {
  const el = rootEl.value
  if (el) available.value = el.clientWidth
}

onMounted(() => {
  measureAvailable()
  if (typeof ResizeObserver === 'undefined') return
  resizeObserver = new ResizeObserver(() => measureAvailable())
  if (rootEl.value) resizeObserver.observe(rootEl.value)
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
})

/**
 * 一列最少要装下什么：日期 / 观测时间 124、证号 116、其它按列数给 80/104。
 *
 * 码值列（`enum`）和链接列抬到 96：它们要么是固定词表，要么是单个入口，
 * 「个性化推送类」被截成「个性化推…」或「查看公示」折成两行都不像话。
 * 日期列给到 124：`issued_at` 这类字段经常带时分（`2026-01-15 11:27`），
 * 截成 `2026-01-15 11:2…` 等于把时间丢了——date 列一律按「可能带时分」留宽。
 * 观测时间（datetime）同样是 124：`2026-12-20 12:43` 正好放得下。
 *
 * 注意：这里只给**下限**，不按词表最长值去撑宽。词表里更长的文案（例如
 * 「生成合成类（深度合成）」）放不下时按规则截断 + tooltip，要完全可见应改后端
 * schema 里该列的 `width`——列宽口径只有一份，不在前端另算一套。
 */
function columnFloor(column: SchemaColumn, columnCount: number): number {
  const dateLike = /(_at|date)$/i.test(column.key) && !column.datetime
  const codeLike = /(license|licence|_no$|No$)/i.test(column.key) && !column.soft
  const base = column.datetime
    ? 124
    : codeLike
      ? 116
      : column.enum || column.link
        ? 96
        : dateLike
          ? 124
          : column.soft
            ? 96
            : columnCount >= 7
              ? 80
              : 104
  return base
}

function columnWeight(column: SchemaColumn): number {
  const weight = typeof column.width === 'number' && column.width > 0 ? column.width : 1.2
  return column.soft ? weight * 0.82 : weight
}

/** 表格自带的两列占多少（不进 schema 的列宽预算） */
function tailWidth(showSourceColumn: boolean): number {
  return (showSourceColumn ? SOURCE_WIDTH : 0) + ACTIONS_WIDTH
}

/**
 * 列宽：先按 `width` 权重算出一套「理想宽」，再按可用宽度回收。
 *
 * 为什么不直接把可用宽度按权重分完：可用宽度在全空列隐藏后差异很大，
 * 直接分会让主体 / 算法名称这类换行列被压到下限（4 行读一个公司名）。
 * 理想宽只跟权重有关，先保证换行列读得下 2~3 行；真的超出容器时，
 * 只把**高于下限的富余**按比例收掉，收到正好铺满为止——这样既不溢出，
 * 也不会把列压成一条。
 *
 * 预算比所有列的下限还小（窄屏 / 列特别多）时退回下限，交给容器横向滚动：
 * 宁可滚动，也不把列压成看不清。
 */
function layoutWidths(columns: SchemaColumn[], showSourceColumn: boolean): number[] {
  if (!columns.length) return []
  const floors = columns.map((column) => columnFloor(column, columns.length))
  const weights = columns.map(columnWeight)
  const weightSum = weights.reduce((total, weight) => total + weight, 0) || 1
  // 理想宽：权重口径（WIDTH_BASE 是「一张舒服的 10 列宽表」的经验值）
  const preferred = floors.map((floor, index) =>
    Math.max(floor, Math.round((weights[index] / weightSum) * WIDTH_BASE)),
  )
  // 减去滚动容器 1px 边框 ×2：预算就是容器内容宽度，表格正好铺满
  const budget = available.value > 0 ? available.value - 2 - tailWidth(showSourceColumn) : 0
  const preferredSum = preferred.reduce((total, width) => total + width, 0)

  // 没测到宽度（首帧）或本来就放得下：直接用理想宽，让浏览器把余量摊到各列
  if (!budget || preferredSum <= budget) return preferred

  const floorSum = floors.reduce((total, width) => total + width, 0)
  if (budget <= floorSum) return floors

  // 只回收「高于下限的富余」，按同一比例缩，收到正好铺满
  const richSum = preferredSum - floorSum
  const keep = (budget - floorSum) / richSum
  const widths = preferred.map((width, index) => floors[index] + Math.floor((width - floors[index]) * keep))

  // 取整剩下的零头从「富余最多」的列里逐个扣 1px，保证总宽 ≤ 预算
  let over = widths.reduce((total, width) => total + width, 0) - budget
  for (let guard = 0; over > 0 && guard < 400; guard += 1) {
    let target = -1
    for (let index = 0; index < widths.length; index += 1) {
      if (widths[index] <= floors[index]) continue
      if (target < 0 || widths[index] - floors[index] > widths[target] - floors[target]) target = index
    }
    if (target < 0) break
    widths[target] -= 1
    over -= 1
  }
  return widths
}

/* ------------------------------------------------------------------ */
/* 分组：多 category / 多 source 变体时分段                              */
/* ------------------------------------------------------------------ */

interface CategoryGroup {
  /** 分组唯一 key（类别 + 源变体） */
  key: string
  category: string
  label: string
  /** 该组的列有专属定义，还是落到了通用列 */
  specific: boolean
  /** 已剔除全空列的可见列 */
  visible: SchemaColumn[]
  /** 被隐藏的全空列数量 */
  hiddenCount: number
  /** 与 visible 对齐的单元格矩阵：cells[rowIndex][columnIndex] */
  cells: CellView[][]
  /** 与 visible 对齐的列宽（px） */
  widths: number[]
  /** 与 visible 对齐：这一列是否短到不需要 ellipsis */
  fits: boolean[]
  rows: IcpRowView[]
  /** 列定义里已带「数据源」列时不再额外加一列 */
  showSourceColumn: boolean
  /** 该组的解析上下文（类别级 status_enum：网信办「备案完成」不能被换成「有效」） */
  context: ResolveContext
  /** 列宽总和是否超出容器：只有超出时操作列才需要 sticky（否则没必要多一条边缘） */
  wide: boolean
}

const groups = computed<CategoryGroup[]>(() => {
  const order: string[] = []
  const bucket = new Map<string, CategoryGroup>()
  for (const row of displayRows.value) {
    const category = row.category || 'unknown'
    // 同一类别不同数据源的字段名不同：按「类别 + 命中的 source 变体」分组，
    // 免得把两套列硬塞进同一张表
    const variant = schema.variantKey(category, row.sourceId)
    const key = `${category}::${variant}`
    if (!bucket.has(key)) {
      const columns = schema.columnsFor(category, row.sourceId)
      bucket.set(key, {
        key,
        category,
        label: schema.labelFor(category),
        specific: schema.hasCategorySpec(category, row.sourceId),
        visible: columns,
        hiddenCount: 0,
        cells: [],
        widths: [],
        fits: [],
        rows: [],
        showSourceColumn: props.showSource && !columns.some((column) => column.key === 'source_id'),
        // 状态文案按「类别」走：同一码值在网信办是「备案完成」、在工信部是「有效」
        context: { statusEnum: schema.categoryFor(category)?.status_enum ?? null },
        wide: false,
      })
      order.push(key)
    }
    bucket.get(key)!.rows.push(row)
  }

  const list = order.map((key) => bucket.get(key)!)

  // 同类别出现多个分组（多源、字段名不同）时，标题后面补数据源名以便区分
  const perCategory = new Map<string, number>()
  for (const group of list) perCategory.set(group.category, (perCategory.get(group.category) ?? 0) + 1)

  return list.map((group) => {
    const resolved = resolveColumns(
      group.rows.map((row) => row.raw),
      group.visible,
      group.context,
    )
    const widths = layoutWidths(resolved.visible, group.showSourceColumn)
    const label =
      (perCategory.get(group.category) ?? 0) > 1
        ? `${group.label} · ${sourceLabelOf(group.rows[0]?.sourceId ?? '')}`
        : group.label
    // 放得下就完整显示（不套 ellipsis），放不下才截断——截断仍带 tooltip。
    // wrap / tag / link 列一律不参与截断判断（allowsClip 是唯一口径）。
    const fits = resolved.visible.map((column, index) => {
      if (!allowsClip(column)) return false
      const widest = resolved.cells.reduce((max, cells) => {
        const text = cells[index]?.text ?? ''
        return Math.max(max, estimateTextWidth(text))
      }, 0)
      return widest <= widths[index] - 20
    })
    return {
      ...group,
      label,
      visible: resolved.visible,
      hiddenCount: resolved.hidden.length,
      cells: resolved.cells,
      widths,
      fits,
      wide:
        available.value > 0 &&
        widths.reduce((total, width) => total + width, 0) + tailWidth(group.showSourceColumn) >
          available.value - 2,
    }
  })
})

const multiCategory = computed(() => groups.value.length > 1)

function tableWidth(group: CategoryGroup): number {
  const dataWidth = group.widths.reduce((total, width) => total + width, 0)
  return dataWidth + tailWidth(group.showSourceColumn)
}

/* ------------------------------------------------------------------ */
/* 复制 / 导出：同一份列口径                                            */
/* ------------------------------------------------------------------ */

/** 导出用的列：多类别时按出现顺序取并集（同 key 只留一份） */
const exportColumns = computed<{ key: string; label: string }[]>(() => {
  const seen = new Map<string, string>()
  // 用「当前全部行」而不是当前页：导出的是整份结果，列必须覆盖所有类别
  for (const row of props.rows) {
    for (const column of schema.columnsFor(row.category, row.sourceId)) {
      if (!seen.has(column.key)) seen.set(column.key, column.label)
    }
  }
  return [...seen.entries()].map(([key, label]) => ({ key, label }))
})

function visibleHeaders(): string[] {
  const head = exportColumns.value.map((column) => column.label)
  return props.showSource ? [...head, '来源'] : head
}

/** 一行 → 导出单元格（缺列给 —，保证 CSV 列对齐） */
function exportCells(row: IcpRowView): string[] {
  const columns = schema.columnsFor(row.category, row.sourceId)
  const cells = exportColumns.value.map((target) => {
    const column = columns.find((item) => item.key === target.key)
    return column ? cellText(row.raw, column) : '—'
  })
  return props.showSource ? [...cells, sourceLabelOf(row.sourceId)] : cells
}

async function copyAll(): Promise<void> {
  if (props.rows.length === 0) {
    message.warning('当前没有可复制的结果')
    return
  }
  const ok = await copyText(toTsv([visibleHeaders(), ...props.rows.map(exportCells)]))
  if (ok) message.success(`已复制 ${props.rows.length} 行（TSV）`)
  else message.error('复制失败，请手动拖选复制')
}

function exportCsv(): void {
  if (props.rows.length === 0) {
    message.warning('当前没有可导出的结果')
    return
  }
  const headers = visibleHeaders()
  const subject = props.subject.trim()
  // 有查询关键词时在最前面加一列，方便多份导出拼在一起后仍知道每行属于谁
  const head = subject ? ['关键词', ...headers] : headers
  const body = props.rows.map((row) => (subject ? [subject, ...exportCells(row)] : exportCells(row)))
  const filename = `qualiquery-${safeFilePart(subject || 'result')}-${fileStamp()}.csv`
  downloadText(filename, toCsv(head, body))
  message.success(`已导出 ${props.rows.length} 条记录`)
}

function handlePage(page: number): void {
  emit('update:page', page)
}

function handlePageSize(size: number): void {
  emit('update:pageSize', size)
  if (props.page !== 1) emit('update:page', 1)
}

const pageCount = computed(() => Math.max(1, Math.ceil(totalCount.value / props.pageSize)))
</script>

<template>
  <div ref="rootEl" class="qq-result-table">
    <!-- 列定义没拿到：明确告诉用户这是通用视图，而不是静默用错列 -->
    <n-alert v-if="schema.degraded && rows.length > 0" type="warning" :show-icon="false" class="qq-schema-alert">
      <div class="qq-schema-alert-body">
        <span>列定义未加载，使用通用视图</span>
        <span class="qq-small qq-soft">
          GET /api/schema 不可用，已用前端内置的类别列定义兜底；接口上线后自动切回后端定义。
        </span>
        <n-button size="tiny" quaternary @click="schema.load(true)">重试</n-button>
      </div>
    </n-alert>

    <div v-if="exportable" class="qq-table-toolbar">
      <span class="qq-small qq-soft">
        <template v-if="!serverPagination && totalCount > 0">
          第 {{ Math.min(page, pageCount) }} / {{ pageCount }} 页 ·
        </template>
        {{ unknownTotal ? '本页 ' + rows.length + ' 条 · 总数未知' : '共 ' + totalCount + ' 条' }}
      </span>
      <div class="qq-toolbar-actions">
        <n-button size="tiny" quaternary :disabled="rows.length === 0" @click="copyAll">
          <template #icon>
            <app-icon :icon="CopyOutline" :size="14" />
          </template>
          {{ serverPagination ? '复制本页（TSV）' : '复制全部（TSV）' }}
        </n-button>
        <n-button size="tiny" secondary :disabled="rows.length === 0" @click="exportCsv">
          {{ serverPagination ? '导出本页 CSV' : '导出 CSV' }}
        </n-button>
      </div>
    </div>

    <div v-if="loading && rows.length === 0" class="qq-table-loading qq-small qq-soft">正在加载记录…</div>

    <empty-state v-if="rows.length === 0 && !loading" :description="emptyText" size="small" />

    <div v-for="group in groups" :key="group.key" class="qq-table-block">
      <!-- 多源/多类别聚合时按组分段：每组一个小标题，列也跟着换 -->
      <div v-if="multiCategory" class="qq-group-head">
        <span class="qq-group-title">{{ group.label }}</span>
        <span class="qq-group-count qq-small qq-soft">{{ group.rows.length }} 条</span>
        <span v-if="!group.specific" class="qq-group-generic qq-small qq-soft">通用视图</span>
      </div>

      <div class="qq-compact-list">
        <button v-for="(row, index) in group.rows" :key="row.key" class="qq-compact-row" type="button" @click="emit('inspect', row)">
          <span class="qq-compact-title">
            <strong>{{ row.licenseNo || group.label }}</strong>
            <span>查看证据 →</span>
          </span>
          <span v-for="(column, i) in group.visible" :key="column.key" class="qq-compact-field">
            <span>{{ column.label }}</span>
            <span>{{ column.key === 'source_id' ? sourceLabelOf(row.sourceId) : group.cells[index][i].text }}</span>
          </span>
          <span v-if="group.showSourceColumn" class="qq-compact-field">
            <span>来源</span><span>{{ sourceLabelOf(row.sourceId) }}{{ row.raw.stale ? ' · 索引待刷新' : row.cached ? ' · 缓存' : '' }}{{ row.raw.snapshot_as_of ? ' · 名录截至 ' + row.raw.snapshot_as_of : '' }}</span>
          </span>
        </button>
      </div>
      <div class="qq-table-scroll">
        <table class="qq-table" :class="{ 'is-wide': group.wide }" :style="{ minWidth: `${tableWidth(group)}px` }">
          <colgroup>
            <col
              v-for="(column, index) in group.visible"
              :key="column.key"
              :style="{ width: `${group.widths[index]}px` }"
            />
            <col v-if="group.showSourceColumn" :style="{ width: `${SOURCE_WIDTH}px` }" />
            <col :style="{ width: `${ACTIONS_WIDTH}px` }" />
          </colgroup>
          <thead>
            <tr>
              <th v-for="column in group.visible" :key="column.key" :title="column.label">
                {{ column.label }}
              </th>
              <th v-if="group.showSourceColumn" class="qq-th-source">来源</th>
              <th class="qq-th-actions">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, rowIndex) in group.rows" :key="row.key">
              <td
                v-for="(column, columnIndex) in group.visible"
                :key="column.key"
                :class="{ 'is-wrap': column.wrap, 'is-soft': column.soft }"
              >
                <!-- 数据源列显示源名而不是原始 id（id 放 title，方便排查） -->
                <span
                  v-if="column.key === 'source_id'"
                  class="qq-cell-source"
                  :title="`${sourceLabelOf(row.sourceId)}（${row.sourceId}）`"
                >
                  {{ sourceShortOf(row.sourceId) }}
                </span>
                <CellRenderer
                  v-else
                  :cell="group.cells[rowIndex][columnIndex]"
                  :column="column"
                  :max-width="group.widths[columnIndex] - 16"
                  :clip="!group.fits[columnIndex]"
                />
              </td>
              <td v-if="group.showSourceColumn" class="qq-td-source">
                <div class="qq-source-cell">
                  <n-tag size="tiny" :bordered="false" type="primary" :title="sourceLabelOf(row.sourceId)">
                    {{ sourceShortOf(row.sourceId) }}
                  </n-tag>
                  <n-tag v-if="row.raw.stale || row.cached" size="tiny" :bordered="false" type="warning">{{ row.raw.stale ? '待刷新' : '缓存' }}</n-tag>
                  <small v-if="row.raw.snapshot_as_of">截至 {{ row.raw.snapshot_as_of }}</small>
                </div>
              </td>
              <td class="qq-td-actions">
                <div class="qq-row-actions">
                  <!-- 每行只留一个图标按钮：文案「查看全部字段」在结果区顶部已经有一个 -->
                  <n-button
                    size="tiny"
                    quaternary
                    class="qq-row-inspect"
                    title="查看全部字段"
                    aria-label="查看全部字段"
                    @click="emit('inspect', row)"
                  >
                    <template #icon>
                      <app-icon :icon="DocumentTextOutline" :size="14" />
                    </template>
                  </n-button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="group.hiddenCount" class="qq-table-note qq-small qq-soft">
        已隐藏 {{ group.hiddenCount }} 个本组全空的列（「查看全部字段」抽屉里仍是全量字段）
      </div>
    </div>

    <div v-if="rows.length > 0 || (serverPagination && page > 1)" class="qq-table-foot">
      <span class="qq-small qq-soft">
        {{ unknownTotal ? '本页 ' + rows.length + ' 条 · 总数未知' : '共 ' + totalCount + ' 条' }}
        <template v-if="!serverPagination && totalCount > 0">
          · 第 {{ Math.min(page, pageCount) }} / {{ pageCount }} 页
        </template>
      </span>
      <div v-if="unknownTotal || !rows.length" class="qq-row">
        <n-button size="small" :disabled="loading || page <= 1" @click="handlePage(page - 1)">上一页</n-button>
        <span>第 {{ page }} 页</span>
        <n-button size="small" :disabled="loading || page * pageSize >= totalCount" @click="handlePage(page + 1)">下一页</n-button>
      </div>
      <n-pagination
        v-else
        :page="page"
        :page-size="pageSize"
        :item-count="totalCount"
        :page-sizes="[10, 20, 50, 100]"
        :show-size-picker="available > 520"
        :simple="available <= 520"
        :page-slot="7"
        @update:page="handlePage"
        @update:page-size="handlePageSize"
      />
    </div>
  </div>
</template>

<style scoped>
.qq-result-table {
  display: flex;
  flex-direction: column;
  gap: 12px;
  /* 结果要能直接拖选复制：这里显式放开选中，且行上不绑任何点击 */
  user-select: text;
}

.qq-schema-alert {
  margin-bottom: 2px;
}

.qq-schema-alert-body {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  line-height: 1.6;
}

.qq-table-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.qq-toolbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.qq-table-loading {
  padding: 26px 0;
  text-align: center;
}

.qq-table-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.qq-table-block + .qq-table-block {
  margin-top: 6px;
  padding-top: 14px;
  border-top: 1px dashed var(--qq-border);
}

/* 多类别分组的小标题 */
.qq-group-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.qq-group-title {
  position: relative;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--qq-text);
  padding-left: 8px;
}

.qq-group-title::before {
  content: '';
  position: absolute;
  left: 0;
  top: 3px;
  bottom: 3px;
  width: 2px;
  border-radius: 999px;
  background: var(--qq-primary);
}

.qq-group-generic {
  padding: 0 6px;
  border: 1px dashed var(--qq-border-strong);
  border-radius: 5px;
}

/* 横向滚动容器：窄屏时整表滚动，不裁列 */
.qq-table-scroll {
  overflow-x: auto;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface);
}

.qq-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
  font-size: 12.5px;
}

.qq-table thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  text-align: left;
  font-weight: 500;
  font-size: 11.5px;
  color: var(--qq-text-dim);
  background: var(--qq-surface-2);
  padding: 9px 10px;
  border-bottom: 1px solid var(--qq-border);
  /*
    表头允许折行：列定义里的标签是后端给的（「备案 / 登记属地」），
    nowrap 会让它在窄列里被下一格的底色切掉半截，读起来像 data 被吞了。
  */
  white-space: normal;
  word-break: break-word;
  line-height: 1.35;
}

/* 操作列只有一个居中图标，表头也跟着居中，别让「操作」两个字贴在最左边 */
.qq-table thead th.qq-th-actions {
  text-align: center;
}

.qq-table tbody td {
  padding: 9px 10px;
  border-bottom: 1px solid var(--qq-border);
  vertical-align: top;
  color: var(--qq-text);
  line-height: 1.6;
}

.qq-table tbody tr:last-child td {
  border-bottom: none;
}

.qq-table tbody tr:hover td {
  background: var(--qq-surface-2);
}

/*
  操作列固定在右侧：宽表（10 列以上）横向滚动时，「查看全部字段」不能被滚出视口。
  这是 sticky 而不是 position:fixed —— 它只在自己的表格内生效。

  只在 **is-wide**（列宽总和真的超出容器）时才启用：表格放得下的时候 sticky 没有意义，
  反而会在右边缘多出一条分割阴影，看起来像残留的列分隔符。
*/
.qq-table.is-wide thead th.qq-th-actions,
.qq-table.is-wide tbody td.qq-td-actions {
  position: sticky;
  right: 0;
  z-index: 2;
  background: var(--qq-surface);
  box-shadow: -6px 0 8px -6px rgba(0, 0, 0, 0.35);
}

.qq-table.is-wide thead th.qq-th-actions {
  z-index: 3;
  background: var(--qq-surface-2);
}

/* wrap 列：换行，不截断 */
.qq-table td.is-wrap :deep(.qq-cell-wrap) {
  display: block;
  white-space: normal;
  word-break: break-word;
  overflow-wrap: anywhere;
}

/* soft 列（数据源 / 观测时间）：字号小一点、颜色次要 */
.qq-table td.is-soft {
  font-size: 11.5px;
  color: var(--qq-text-soft);
}

.qq-table td :deep(.qq-cell-clip) {
  display: block;
}

:deep(.qq-cell-plain) {
  display: block;
  white-space: nowrap;
}

:deep(.qq-cell-source) {
  display: block;
  /* 次要列禁止省略号：短名放不下就折行，绝不让用户看到「网信办…」 */
  white-space: normal;
  word-break: break-word;
  overflow-wrap: anywhere;
}

:deep(.qq-cell-link) {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  color: var(--qq-primary);
  text-decoration: none;
  /* 「查看公示」+ 图标是单个入口：折成两行不如一整行 */
  white-space: nowrap;
}

:deep(.qq-cell-link:hover) {
  text-decoration: underline;
}

:deep(.qq-source-cell) {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

:deep(.qq-row-actions) {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 2px;
}

/* 图标按钮：只留一个入口，不占一整行的文字宽度 */
.qq-row-inspect {
  flex: none;
}

.qq-row-inspect :deep(.n-button__icon) {
  margin: 0;
}

.qq-table-note {
  padding-left: 2px;
  line-height: 1.6;
}

.qq-table-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

/* 选中文字时的背景别被行 hover 盖掉 */
.qq-table :deep(.n-tag) {
  user-select: text;
}
.qq-compact-list { display: none; }
@media screen {
  .qq-result-table { container-type: inline-size; }
  @container (max-width: 650px) {
    .qq-table-scroll { display: none; }
    .qq-compact-list { display: grid; gap: 10px; min-width: 0; }
    .qq-compact-row {
      display: grid;
      gap: 5px;
      text-align: left;
      min-width: 0;
      padding: 12px;
      border: 1px solid var(--qq-border);
      border-radius: var(--qq-radius-sm);
      background: var(--qq-surface);
      color: var(--qq-text);
      font: inherit;
      font-size: 12px;
      overflow-wrap: anywhere;
      cursor: pointer;
    }
    .qq-compact-title { display: flex; align-items: center; gap: 8px; justify-content: space-between; margin-bottom: 4px; }
    .qq-compact-title span { color: var(--qq-primary); flex: none; }
    .qq-compact-field { display: grid; grid-template-columns: minmax(68px, 25%) 1fr; gap: 10px; }
    .qq-compact-field span:first-child { color: var(--qq-text-dim); }
  }
}
</style>
