/**
 * 设计令牌（Design Tokens）——全站唯一的颜色来源。
 *
 * 「石青 · 铜」双色系统：
 * - 石青（primary）承担全部功能性着色：主按钮、链接、选中态、进度；
 * - 铜（accent）只用于高亮徽章、数据强调、选中卡片描边，**不做主按钮色**。
 *
 * 三层消费方式，都从这里取值：
 * 1. `buildThemeOverrides()` → naive-ui 组件的 themeOverrides；
 * 2. `cssVars()` → 注入到 `<html>` 的 `--qq-*` CSS 变量，供 index.css / 页面 scoped 样式使用；
 * 3. `TOKENS` / `accent` → 需要具体色值的 TS 逻辑（例如图表、canvas、内联样式）。
 *
 * 页面里不允许出现裸 hex：拿不到 CSS 变量的地方一律引用本文件导出的常量。
 */
import type { GlobalThemeOverrides } from 'naive-ui'

export type ColorScheme = 'light' | 'dark'

const FONT_STACK =
  '"Inter", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", system-ui, -apple-system, "Segoe UI", sans-serif'

const MONO_STACK =
  'ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace'

/** hex（#rgb / #rrggbb）→ rgba()。用于 12% / 40% 这类透明度派生。 */
export function withAlpha(hex: string, alpha: number): string {
  const raw = hex.replace('#', '').trim()
  const full =
    raw.length === 3
      ? raw
          .split('')
          .map((char) => char + char)
          .join('')
      : raw
  const r = Number.parseInt(full.slice(0, 2), 16)
  const g = Number.parseInt(full.slice(2, 4), 16)
  const b = Number.parseInt(full.slice(4, 6), 16)
  const a = Math.min(1, Math.max(0, alpha))
  if ([r, g, b].some((value) => Number.isNaN(value))) return hex
  return `rgba(${r}, ${g}, ${b}, ${a})`
}

/**
 * 契约 token（表格中的 13 项，浅/深各一套）。
 * 后面几项是派生 token：契约没给，但 CSS 层确实需要（分隔线、次级底色、四级文字）。
 */
export interface ThemeTokens {
  primaryColor: string
  primaryColorHover: string
  primaryColorPressed: string
  primaryColorSuppl: string
  infoColor: string
  successColor: string
  warningColor: string
  errorColor: string
  bodyColor: string
  cardColor: string
  borderColor: string
  textColorBase: string
  /** 次要文字 */
  textColor3: string
  /** 派生：块内底色（代码块、嵌在卡片里的分区） */
  surfaceMuted: string
  /** 派生：强分隔线 / 滚动条 */
  borderStrong: string
  /** 派生：三级文字（路径、ID、辅助说明） */
  textColorSoft: string
}

export const TOKENS: Record<ColorScheme, ThemeTokens> = {
  light: {
    primaryColor: '#2C6E8F',
    primaryColorHover: '#39849F',
    primaryColorPressed: '#21536D',
    primaryColorSuppl: '#39849F',
    infoColor: '#2C6E8F',
    successColor: '#2E7D5B',
    warningColor: '#B57A1E',
    errorColor: '#C0453A',
    bodyColor: '#F5F7F8',
    cardColor: '#FFFFFF',
    borderColor: '#E1E7EA',
    textColorBase: '#16202A',
    textColor3: '#5A6C78',
    surfaceMuted: '#EDF2F4',
    borderStrong: '#CBD6DC',
    textColorSoft: '#8496A1',
  },
  dark: {
    primaryColor: '#4C97B8',
    primaryColorHover: '#63AECB',
    primaryColorPressed: '#3B83A2',
    primaryColorSuppl: '#63AECB',
    infoColor: '#4C97B8',
    successColor: '#4FA57E',
    warningColor: '#D6A244',
    errorColor: '#D9594B',
    bodyColor: '#0D1216',
    cardColor: '#151E24',
    borderColor: '#24323B',
    textColorBase: '#E6EDF1',
    textColor3: '#8FA2AE',
    surfaceMuted: '#1B262E',
    borderStrong: '#33454F',
    textColorSoft: '#6C7F8B',
  },
}

/** 铜色：只做强调，不做主按钮色。 */
export const accent = { light: '#BF8A45', dark: '#D8A55F' } as const

/**
 * 后端给的是 accent **色名**（lapis / cyan / amber…），不是 hex。
 *
 * 这里把任意色名收敛回令牌表上已有的色相，而不是新增 hex：
 * 双色系统（石青 + 铜）一旦被 8 个第三方色名冲散，就不成立了。
 * 未知色名一律回落铜色 —— 强调位宁可重复，也不要出现 palette 之外的颜色。
 */
type AccentTokenKey = keyof ThemeTokens | 'accent'

const ACCENT_TOKEN_MAP: Record<string, AccentTokenKey> = {
  lapis: 'primaryColor',
  indigo: 'primaryColorPressed',
  cyan: 'infoColor',
  violet: 'primaryColorHover',
  teal: 'successColor',
  jade: 'successColor',
  amber: 'warningColor',
  orange: 'warningColor',
  rose: 'errorColor',
  clay: 'errorColor',
  copper: 'accent',
}

const ACCENT_TOKEN_VAR: Record<AccentTokenKey, string> = {
  accent: 'var(--qq-accent)',
  primaryColor: 'var(--qq-primary)',
  primaryColorHover: 'var(--qq-primary-hover)',
  primaryColorPressed: 'var(--qq-primary-pressed)',
  primaryColorSuppl: 'var(--qq-primary)',
  infoColor: 'var(--qq-info)',
  successColor: 'var(--qq-success)',
  warningColor: 'var(--qq-warning)',
  errorColor: 'var(--qq-danger)',
  bodyColor: 'var(--qq-bg)',
  cardColor: 'var(--qq-surface)',
  borderColor: 'var(--qq-border)',
  textColorBase: 'var(--qq-text)',
  textColor3: 'var(--qq-text-dim)',
  surfaceMuted: 'var(--qq-surface-2)',
  borderStrong: 'var(--qq-border-strong)',
  textColorSoft: 'var(--qq-text-soft)',
}

function accentTokenKey(name: string | null | undefined): AccentTokenKey {
  if (!name) return 'accent'
  return ACCENT_TOKEN_MAP[name] ?? 'accent'
}

/** 机构卡片的强调色（具体色值，供 TS 逻辑使用）。 */
export function accentTone(name: string | null | undefined, scheme: ColorScheme): string {
  const key = accentTokenKey(name)
  if (key === 'accent') return accent[scheme]
  return TOKENS[scheme][key]
}

/** 机构卡片的强调色（CSS 变量，供样式使用）。页面样式只允许用这个。 */
export function accentToneVar(name: string | null | undefined): string {
  return ACCENT_TOKEN_VAR[accentTokenKey(name)]
}

/**
 * 组件级 CSS 变量。
 *
 * 为什么在 JS 里算而不是写在 index.css：颜色只能有一份真源。
 * index.css 里出现任何 hex 都意味着有一天会和 token 表漂移。
 */
export function cssVars(scheme: ColorScheme): Record<string, string> {
  const t = TOKENS[scheme]
  const dark = scheme === 'dark'
  const copper = accent[scheme]
  const shadow =
    scheme === 'dark'
      ? '0 1px 2px rgba(0, 0, 0, 0.45), 0 12px 32px rgba(0, 0, 0, 0.32)'
      : '0 1px 2px rgba(22, 32, 42, 0.05), 0 10px 28px rgba(22, 32, 42, 0.06)'
  const shadowLift =
    scheme === 'dark'
      ? '0 2px 6px rgba(0, 0, 0, 0.5), 0 18px 44px rgba(0, 0, 0, 0.38)'
      : '0 2px 6px rgba(22, 32, 42, 0.07), 0 18px 44px rgba(22, 32, 42, 0.09)'

  return {
    '--qq-scheme': scheme,
    '--qq-bg': t.bodyColor,
    '--qq-surface': t.cardColor,
    '--qq-surface-2': t.surfaceMuted,
    '--qq-border': t.borderColor,
    '--qq-border-strong': t.borderStrong,
    '--qq-text': t.textColorBase,
    '--qq-text-dim': t.textColor3,
    '--qq-text-soft': t.textColorSoft,
    '--qq-primary': t.primaryColor,
    '--qq-primary-hover': t.primaryColorHover,
    '--qq-primary-pressed': t.primaryColorPressed,
    /** 侧栏选中底：primary 的 12% */
    '--qq-primary-soft': withAlpha(t.primaryColor, 0.12),
    '--qq-primary-softer': withAlpha(t.primaryColor, 0.07),
    /** 卡片 hover 描边：primary 的 40% */
    '--qq-primary-edge': withAlpha(t.primaryColor, 0.4),
    '--qq-info': t.infoColor,
    '--qq-success': t.successColor,
    '--qq-warning': t.warningColor,
    '--qq-danger': t.errorColor,
    '--qq-accent': copper,
    '--qq-accent-soft': withAlpha(copper, 0.14),
    '--qq-accent-edge': withAlpha(copper, 0.45),
    /** 背景图案令牌：页面底纹只允许用这几项，不在 CSS 里另写颜色 */
    '--qq-bg-dot': withAlpha(t.textColorBase, dark ? 0.1 : 0.09),
    '--qq-bg-line': withAlpha(t.textColorBase, dark ? 0.045 : 0.05),
    '--qq-bg-aurora-1': t.primaryColor,
    '--qq-bg-aurora-2': copper,
    /**
     * 极光斑的基准透明度。强度档位（bg factor）会再乘上去，
     * 「弱」= 0.55 倍 ⇒ 深色实际 ≈ 0.06 / 浅色 ≈ 0.04，正好是设计稿要求的那一档。
     */
    '--qq-bg-aurora-opacity': dark ? '0.11' : '0.073',
    '--qq-radius': '12px',
    '--qq-radius-sm': '8px',
    '--qq-radius-lg': '16px',
    '--qq-shadow': shadow,
    '--qq-shadow-lift': shadowLift,
    '--qq-shadow-brand': `0 6px 18px ${withAlpha(t.primaryColor, scheme === 'dark' ? 0.28 : 0.22)}`,
    '--qq-mono': MONO_STACK,
    '--qq-font': FONT_STACK,
  }
}

/** 把 CSS 变量写到 `<html>` 上。main.ts 在挂载前调用一次，store 之后跟随变化。 */
export function applyThemeVars(scheme: ColorScheme): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  for (const [name, value] of Object.entries(cssVars(scheme))) {
    root.style.setProperty(name, value)
  }
  root.style.colorScheme = scheme
  root.dataset.qqScheme = scheme
}

/** naive-ui 的 themeOverrides：与 CSS 变量共用同一份 token。 */
export function buildThemeOverrides(scheme: ColorScheme): GlobalThemeOverrides {
  const t = TOKENS[scheme]
  const dark = scheme === 'dark'

  return {
    common: {
      primaryColor: t.primaryColor,
      primaryColorHover: t.primaryColorHover,
      primaryColorPressed: t.primaryColorPressed,
      primaryColorSuppl: t.primaryColorSuppl,
      infoColor: t.infoColor,
      successColor: t.successColor,
      warningColor: t.warningColor,
      errorColor: t.errorColor,
      bodyColor: t.bodyColor,
      cardColor: t.cardColor,
      modalColor: t.cardColor,
      popoverColor: t.cardColor,
      tableColor: t.cardColor,
      tableHeaderColor: t.surfaceMuted,
      inputColor: dark ? t.surfaceMuted : t.cardColor,
      codeColor: t.surfaceMuted,
      tagColor: dark ? t.surfaceMuted : t.bodyColor,
      borderColor: t.borderColor,
      dividerColor: t.borderColor,
      textColorBase: t.textColorBase,
      textColor1: t.textColorBase,
      textColor2: dark ? '#C6D3DB' : '#2A3A46',
      textColor3: t.textColor3,
      placeholderColor: t.textColorSoft,
      iconColor: t.textColor3,
      hoverColor: withAlpha(t.primaryColor, dark ? 0.1 : 0.055),
      borderRadius: '10px',
      borderRadiusSmall: '8px',
      fontFamily: FONT_STACK,
      fontSize: '14px',
      lineHeight: '1.6',
      /**
       * 铜色在这里登记成 "infoColorSuppl" 之外的独立语义：
       * naive 没有 accent 概念，需要铜色的组件（badge / 强调）走 CSS 变量。
       */
      scrollbarColor: withAlpha(t.textColorSoft, 0.5),
      scrollbarColorHover: withAlpha(t.textColorSoft, 0.78),
    },

    Layout: {
      color: t.bodyColor,
      siderColor: t.cardColor,
      headerColor: t.cardColor,
      footerColor: t.cardColor,
      siderBorderColor: t.borderColor,
      headerBorderColor: t.borderColor,
      footerBorderColor: t.borderColor,
    },

    Menu: {
      color: 'transparent',
      itemHeight: '38px',
      borderRadius: '8px',
      groupTextColor: t.textColorSoft,
      itemColorHover: withAlpha(t.primaryColor, 0.06),
      /** 选中态用 12% 底，而不是整块实色 —— 实色会把侧栏压得很重 */
      itemColorActive: withAlpha(t.primaryColor, 0.12),
      itemColorActiveHover: withAlpha(t.primaryColor, 0.16),
      itemColorActiveCollapsed: withAlpha(t.primaryColor, 0.12),
      itemTextColor: t.textColor3,
      itemTextColorHover: t.textColorBase,
      itemTextColorActive: t.primaryColor,
      itemTextColorActiveHover: t.primaryColor,
      itemIconColor: t.textColorSoft,
      itemIconColorHover: t.textColor3,
      itemIconColorActive: t.primaryColor,
      itemIconColorActiveHover: t.primaryColor,
      arrowColor: t.textColorSoft,
    },

    Card: {
      color: t.cardColor,
      colorEmbedded: t.surfaceMuted,
      borderColor: t.borderColor,
      borderRadius: '14px',
      paddingMedium: '20px 22px',
      titleFontSizeMedium: '14px',
      titleFontWeight: '600',
    },

    Button: {
      borderRadiusMedium: '8px',
      borderRadiusSmall: '7px',
      heightMedium: '34px',
      fontWeight: '500',
      /** 主按钮：石青实色，铜色不参与 */
      colorPrimary: t.primaryColor,
      colorHoverPrimary: t.primaryColorHover,
      colorPressedPrimary: t.primaryColorPressed,
      borderPrimary: `1px solid ${t.primaryColor}`,
      borderHoverPrimary: `1px solid ${t.primaryColorHover}`,
      borderPressedPrimary: `1px solid ${t.primaryColorPressed}`,
      textColorPrimary: dark ? t.bodyColor : t.cardColor,
      textColorHoverPrimary: dark ? t.bodyColor : t.cardColor,
      textColorPressedPrimary: dark ? t.bodyColor : t.cardColor,
    },

    Tabs: {
      tabTextColorActiveLine: t.primaryColor,
      tabTextColorHoverLine: t.primaryColorHover,
      barColor: t.primaryColor,
      tabFontWeightActive: '600',
      tabGapMediumLine: '22px',
    },

    Input: {
      borderRadius: '8px',
      border: `1px solid ${t.borderColor}`,
      borderHover: `1px solid ${withAlpha(t.primaryColor, 0.55)}`,
      borderFocus: `1px solid ${t.primaryColor}`,
      boxShadowFocus: `0 0 0 2px ${withAlpha(t.primaryColor, 0.16)}`,
    },

    Select: {
      peers: {
        InternalSelection: {
          border: `1px solid ${t.borderColor}`,
          borderHover: `1px solid ${withAlpha(t.primaryColor, 0.55)}`,
          borderActive: `1px solid ${t.primaryColor}`,
          boxShadowActive: `0 0 0 2px ${withAlpha(t.primaryColor, 0.16)}`,
        },
      },
    },

    DataTable: {
      thColor: t.surfaceMuted,
      thTextColor: t.textColor3,
      thFontWeight: '500',
      tdColor: t.cardColor,
      tdColorHover: withAlpha(t.primaryColor, 0.045),
      borderColor: t.borderColor,
      tdColorStriped: t.surfaceMuted,
    },

    Tag: {
      borderRadius: '6px',
    },

    Pagination: {
      itemColorActive: withAlpha(t.primaryColor, 0.14),
      itemColorActiveHover: withAlpha(t.primaryColor, 0.2),
      itemTextColorActive: t.primaryColor,
      itemBorderActive: `1px solid ${t.primaryColor}`,
    },

    Drawer: {
      color: t.cardColor,
      titleTextColor: t.textColorBase,
    },

    Dialog: {
      color: t.cardColor,
      titleTextColor: t.textColorBase,
    },

    /** 下拉面板必须是不透明卡片色：背景图案层透过去会把菜单项糊掉 */
    Dropdown: {
      color: t.cardColor,
      optionTextColor: t.textColor3,
      optionTextColorHover: t.textColorBase,
      optionTextColorActive: t.primaryColor,
      optionColorHover: withAlpha(t.primaryColor, 0.08),
    },

    Popover: {
      color: t.cardColor,
      innerColor: t.cardColor,
      borderColor: t.borderColor,
    },

    Tooltip: {
      /**
       * 之前 textColor 取的是 cardColor，深色下 #151E24 压在 #22303A 上 ≈ 看不见，
       * 表现就是「hover 出个空白 tooltip」。这里让底色与文字各自取对比度足够的一端。
       */
      color: dark ? t.borderColor : t.textColorBase,
      textColor: dark ? t.textColorBase : t.cardColor,
    },

    Alert: {
      borderRadius: '10px',
    },

    Progress: {
      railColor: t.surfaceMuted,
    },

    Badge: {
      color: t.errorColor,
    },

    Skeleton: {
      color: t.surfaceMuted,
      colorEnd: withAlpha(t.primaryColor, 0.12),
    },

    Spin: {
      color: t.primaryColor,
      textColor: t.textColor3,
    },

    Divider: {
      color: t.borderColor,
    },
  }
}

export const BRAND_NAME = 'QualiQuery'
export const BRAND_TAGLINE = '资质证照一站式聚合查询'
