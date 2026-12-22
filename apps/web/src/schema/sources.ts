/**
 * 数据源的**短名**（结果表「数据源」列用）。
 *
 * 为什么需要这一层：`GET /api/sources` 的 `label` 是给人读的完整名，
 * 例如「网信办 · 算法/深合成/生成式AI/区块链备案」。它放进 96px 宽的次要列，
 * 只能靠省略号，而次要列**不允许出现 `…`**——用户看到「网信办…」会以为值丢了
 * （这是实测到的真实投诉）。所以表格里显示短名，完整名一并在 `title` 里给。
 *
 * 只做「显示别名」：数据源的身份仍然是 `/api/sources` 的 `id`，
 * 后端给 `Source` 增加 `short` 字段之后应改为直接消费，不再走本表。
 */

/** 已接入数据源的短名（尽量 4~5 个字，能在一行里放下） */
export const SOURCE_SHORT_LABELS: Record<string, string> = {
  cac_filing: '备案系统',
  cq_credit: '重庆信用',
  customs_credit: '海关信用',
  mct_culture: '文旅部',
  miit_icp: '工信部ICP',
  mps_beian: '公安备案',
  nmpa_device: '药监局',
  nrta_radio_tv: '广电总局',
  samr_food: '食品许可',
  vatsc: '工信实时',
  vatsc_batch: '发放名单',
}

/**
 * 一个数据源在表格里的短名。
 *
 * 顺序：别名表 → 从完整名派生（去括号补充说明、取「·」前的主名）→ id。
 * **永远不截断成省略号**：派生结果仍然偏长时让单元格折行，而不是吃掉字符。
 */
export function sourceShortLabel(sourceId: string, fullLabel?: string | null): string {
  const alias = SOURCE_SHORT_LABELS[sourceId]
  if (alias) return alias

  const full = (fullLabel ?? '').trim()
  if (!full) return sourceId || '—'

  // 「企业信用信息（国家企业信用信息公示系统）」→「企业信用信息」
  const noParen = full.replace(/[（(][^）)]*[）)]/g, '').trim()
  // 「网信办 · 算法/深合成」这种复合名只取主名（「·」之前），读者要的是"哪个源站"
  const main = noParen.split(/\s*·\s*/)[0].trim()

  return main || noParen || full || sourceId
}
