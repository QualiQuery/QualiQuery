/**
 * 配置草稿与原文的差异计算。
 *
 * 只回答两个问题：
 * - 一共改了几项（页头「已修改 N 项」）；
 * - 哪些点分路径改了（字段行的小圆点、tab 上的小圆点）。
 *
 * 比较粒度是**叶子**：改了一个对象里的一项算 1 项，新增 / 删除一个键也算 1 项。
 */
import type { ConfigValue } from '@/api/types'

function isPlainObject(value: unknown): value is Record<string, ConfigValue> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function sameValue(left: unknown, right: unknown): boolean {
  if (left === right) return true
  try {
    return JSON.stringify(left) === JSON.stringify(right)
  } catch {
    return false
  }
}

/**
 * 递归收集改动的点分路径。
 *
 * 两边都是对象时继续下钻；否则整段比较——这样「把对象改成字符串」这类结构变更
 * 会落在对象那一条路径上，而不是拆成一堆假条目的增删。
 */
function walk(draft: unknown, original: unknown, prefix: string, out: string[]): void {
  if (isPlainObject(draft) && isPlainObject(original)) {
    const keys = new Set([...Object.keys(draft), ...Object.keys(original)])
    for (const key of keys) {
      walk(draft[key], original[key], prefix ? `${prefix}.${key}` : key, out)
    }
    return
  }
  if (!sameValue(draft, original)) out.push(prefix)
}

/** 返回改动的点分路径集合（空集合 = 与原文一致） */
export function collectChangedPaths(draft: unknown, original: unknown): Set<string> {
  const out: string[] = []
  walk(draft ?? {}, original ?? {}, '', out)
  return new Set(out.filter(Boolean))
}

/** 某个路径或其子路径是否被改动（对象小节用） */
export function pathChanged(changed: Set<string>, path: string): boolean {
  if (changed.has(path)) return true
  const prefix = `${path}.`
  for (const item of changed) {
    if (item.startsWith(prefix)) return true
  }
  return false
}

/** 某个路径下改动的叶子数量（tab 里的数字用） */
export function countUnder(changed: Set<string>, path: string): number {
  const prefix = `${path}.`
  let count = 0
  for (const item of changed) {
    if (item === path || item.startsWith(prefix)) count += 1
  }
  return count
}
