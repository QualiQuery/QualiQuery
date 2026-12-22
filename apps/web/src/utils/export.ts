/**
 * 导出工具：TSV 拼接 + CSV 序列化 + Blob 下载。
 *
 * 不引库：这几件事用字符串和 Blob 就能做完，而且必须能控制 BOM 与引号转义
 * （Excel 打开中文 CSV 乱码，99% 是少了 BOM）。
 */

export type Cell = string | number | null | undefined

/** 单元格转义：含分隔符 / 引号 / 换行时用双引号包起来 */
export function csvCell(value: Cell): string {
  const text = value === null || value === undefined ? '' : String(value)
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

/** TSV 单元格：把制表符与换行压成空格，避免破坏列结构 */
export function tsvCell(value: Cell): string {
  const text = value === null || value === undefined ? '' : String(value)
  return text.replace(/\t/g, ' ').replace(/\r?\n/g, ' ').trim()
}

export function toTsv(rows: Cell[][]): string {
  return rows.map((row) => row.map(tsvCell).join('\t')).join('\n')
}

/** CSV 文本（含 BOM，Excel 才能正确识别 UTF-8 中文） */
export function toCsv(headers: string[], rows: Cell[][]): string {
  const lines = [headers.map(csvCell).join(',')]
  for (const row of rows) lines.push(row.map(csvCell).join(','))
  return `\uFEFF${lines.join('\r\n')}`
}

/** 触发一次浏览器下载；用 objectURL，及时回收 */
export function downloadText(filename: string, content: string, mime = 'text/csv;charset=utf-8'): void {
  const blob = new Blob([content], { type: mime })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

/** 文件名安全的短串：去掉路径分隔符等，中文保留 */
export function safeFilePart(input: string, max = 40): string {
  const cleaned = input.replace(/[^\w.\-\u4e00-\u9fa5]+/g, '_').replace(/^_+|_+$/g, '')
  return (cleaned || 'result').slice(0, max)
}

/** `20261219_2240` 形式的时间戳后缀 */
export function fileStamp(date = new Date()): string {
  const pad = (n: number) => (n < 10 ? `0${n}` : String(n))
  return `${date.getFullYear()}${pad(date.getMonth() + 1)}${pad(date.getDate())}_${pad(date.getHours())}${pad(
    date.getMinutes(),
  )}`
}
