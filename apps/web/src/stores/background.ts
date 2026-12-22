import { computed, ref, watch } from 'vue'

import { defineStore } from 'pinia'

/**
 * 页面背景图案（纯 CSS，无图片、无 canvas、无新依赖）。
 *
 * 三层职责分离：
 * - 图案与透明度由 `--qq-bg-*` 令牌提供颜色（见 styles/theme.ts），本 store 只决定
 *   「画什么」和「画多强」，不出现任何色值；
 * - 层本身由 App.vue 渲染一个 `position: fixed; z-index: 0` 的 div，
 *   内容层 `z-index: 1`，因此它不吃点击、不影响滚动；
 * - `prefers-reduced-motion: reduce` 时由 CSS 停掉极光动画，只留静态图案。
 */

export type BgPattern = 'none' | 'grid' | 'dots' | 'aurora'
export type BgStrength = 'off' | 'weak' | 'medium'

export interface BgConfig {
  pattern: BgPattern
  strength: BgStrength
}

const STORAGE_KEY = 'qq.background'

/** 默认：点阵 + 一层很淡的极光光斑，强度「弱」 */
const DEFAULT_CONFIG: BgConfig = { pattern: 'dots', strength: 'weak' }

const PATTERNS: BgPattern[] = ['none', 'grid', 'dots', 'aurora']
const STRENGTHS: BgStrength[] = ['off', 'weak', 'medium']

export const BG_PATTERN_OPTIONS: { label: string; value: BgPattern; desc: string }[] = [
  { label: '无', value: 'none', desc: '纯色底，最安静' },
  { label: '细网格', value: 'grid', desc: '1px 网格线，间隔 32px' },
  { label: '点阵', value: 'dots', desc: '1px 点阵，间隔 24px' },
  { label: '极光', value: 'aurora', desc: '两团极缓慢漂移的石青/铜色光斑' },
]

export const BG_STRENGTH_OPTIONS: { label: string; value: BgStrength; desc: string }[] = [
  { label: '关', value: 'off', desc: '不画背景层' },
  { label: '弱', value: 'weak', desc: '默认，几乎不抢内容' },
  { label: '中', value: 'medium', desc: '演示 / 截图时可读性更强' },
]

/**
 * 强度系数：直接乘在图案与光斑的 opacity 上。
 *
 * 注意「弱」必须 < 1：opacity 超过 1 会被浏览器裁到 1，那样三档里有两档看起来一样。
 * 令牌里的 alpha 是按「弱」这一档调的，所以 weak = 0.55（≈ 令牌值的一半），
 * medium = 1（= 令牌值），off = 0。
 */
const STRENGTH_FACTOR: Record<BgStrength, number> = { off: 0, weak: 0.55, medium: 1 }

function readStored(): BgConfig {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return { ...DEFAULT_CONFIG }
    const parsed = JSON.parse(raw) as Partial<BgConfig>
    return {
      pattern: PATTERNS.includes(parsed.pattern as BgPattern) ? (parsed.pattern as BgPattern) : DEFAULT_CONFIG.pattern,
      strength: STRENGTHS.includes(parsed.strength as BgStrength)
        ? (parsed.strength as BgStrength)
        : DEFAULT_CONFIG.strength,
    }
  } catch {
    return { ...DEFAULT_CONFIG }
  }
}

export const useBackgroundStore = defineStore('background', () => {
  const pattern = ref<BgPattern>(readStored().pattern)
  const strength = ref<BgStrength>(readStored().strength)

  const factor = computed(() => STRENGTH_FACTOR[strength.value])
  /** 是否要渲染背景层（strength=off 时直接不挂 DOM） */
  const visible = computed(() => strength.value !== 'off' && pattern.value !== 'none')
  /** 点阵 / 极光两种图案额外带一层光斑 */
  const showAurora = computed(
    () => strength.value !== 'off' && (pattern.value === 'aurora' || pattern.value === 'dots'),
  )

  const patternDesc = computed(
    () => BG_PATTERN_OPTIONS.find((item) => item.value === pattern.value)?.label ?? '点阵',
  )
  const strengthDesc = computed(
    () => BG_STRENGTH_OPTIONS.find((item) => item.value === strength.value)?.label ?? '弱',
  )

  function persist(): void {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ pattern: pattern.value, strength: strength.value }))
    } catch {
      /* ignore */
    }
  }

  function setPattern(next: BgPattern): void {
    pattern.value = next
    persist()
  }

  function setStrength(next: BgStrength): void {
    strength.value = next
    persist()
  }

  function reset(): void {
    pattern.value = DEFAULT_CONFIG.pattern
    strength.value = DEFAULT_CONFIG.strength
    persist()
  }

  watch([pattern, strength], () => {
    if (typeof document === 'undefined') return
    const root = document.documentElement
    root.dataset.qqBg = visible.value ? pattern.value : 'none'
    root.dataset.qqBgStrength = strength.value
    root.style.setProperty('--qq-bg-factor', String(factor.value))
  }, { immediate: true })

  return {
    pattern,
    strength,
    factor,
    visible,
    showAurora,
    patternDesc,
    strengthDesc,
    setPattern,
    setStrength,
    reset,
  }
})
