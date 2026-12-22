"""缺口滑块求解器（P0）。

算法血统来自参考项目 ``ICP_Query/src/python/ymicp.py:326`` 的 ``match_slider_offset``，
但做了三处必要改写（DESIGN §6.2）：

1. **参数外置**：阈值、Top-K、宽高比区间、下采样倍率进配置，便于按站点微调；
2. **不确定就返回 None**：原实现找不到时返回 ``best_x``，这里是"自信地错"；
3. **可解释**：返回候选面积与置信度，失败样本由调用方落盘。

算法本身没变：缺口是纯色块，用颜色量化 + 列向行程找最大近似正方形连续区域。

**实现说明（打包约束）**：逐像素计算全部走 ``PIL`` + 纯 Python，不引 numpy。
原实现在这里只用了 ``asarray`` / ``unique`` / ``argpartition`` 四个逐元素操作，而
numpy 会把 20MB 的 OpenBLAS 一起拖进桌面 sidecar——为这几个循环付这笔钱不值。
``Image.tobytes()`` 拿到的裸字节按 ``3*step`` 跨步切片，效果等价于 ``arr[::step, ::step]``；
``tests/test_captcha_solvers.py`` 里有与原 numpy 实现逐位对齐的等价性用例。
"""

from __future__ import annotations

import io
import time
from collections import Counter

from PIL import Image

from qualiquery.captcha.base import (
    CaptchaKind,
    Challenge,
    Solution,
    SolveResult,
    register,
)
from qualiquery.core.config import config


def _color_grid(rgb: Image.Image, step: int) -> list[list[int]]:
    """按 ``step`` 抽稀像素并做 ``& ~3`` 量化，返回行优先的色号矩阵。

    等价于原实现的 ``(np.asarray(img)[::step, ::step].astype(np.int32) & ~3)`` 之后
    拼成的 ``r + g<<8 + b<<16`` 色号。``tobytes()`` 是 RGB 行优先裸字节，所以
    一个像素的 R/G/B 在 ``[3x, 3x+1, 3x+2]``；按 ``3*step`` 跨步切片即抽稀。
    """
    width, height = rgb.size
    if width <= 0 or height <= 0:
        return []
    raw = rgb.tobytes()
    row_bytes = width * 3
    chan_step = 3 * step
    grid: list[list[int]] = []
    for y in range(0, height, step):
        base = y * row_bytes
        line = raw[base : base + row_bytes]
        reds = line[0::chan_step]
        greens = line[1::chan_step]
        blues = line[2::chan_step]
        grid.append(
            [(r & ~3) + ((g & ~3) << 8) + ((b & ~3) << 16) for r, g, b in zip(reds, greens, blues, strict=False)]
        )
    return grid


def _top_colors(grid: list[list[int]], top_k: int) -> list[int]:
    """出现次数最多的前 ``top_k`` 个色号。

    原实现用 ``np.argpartition``，前 K 名之间的**顺序是不保证**的；这里改成
    「次数降序、同次数色号升序」的确定序，顺带消掉那个不确定性。选中集合与原
    实现一致，只有候选顺序变了——而候选顺序只在「面积完全相等」时影响取哪个 x。
    """
    counts: Counter[int] = Counter()
    for row in grid:
        counts.update(row)
    if not counts:
        return []
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [color for color, _ in ordered[:top_k]]


class SliderGapSolver:
    kind = CaptchaKind.SLIDER_GAP
    version = "1"

    def solve(self, challenge: Challenge) -> Solution | None:
        return self.solve_verbose(challenge).solution

    def solve_verbose(self, challenge: Challenge) -> SolveResult:
        started = time.perf_counter()
        params = config.captcha.slider
        step = max(1, int(params.downscale))
        try:
            small = Image.open(io.BytesIO(challenge.b64("smallImage")))
            sw, sh = small.size
            big = Image.open(io.BytesIO(challenge.b64("bigImage"))).convert("RGB")
            grid = _color_grid(big, step)
        except Exception as exc:  # noqa: BLE001
            return SolveResult(False, None, f"image decode failed: {exc}")

        h = len(grid)
        w = len(grid[0]) if h else 0
        if h == 0 or w == 0:
            return SolveResult(False, None, "empty image")

        min_side = max(1, int(min(sw, sh) * params.min_side_ratio))
        skip_left = max(0, sw // 4)
        good_enough = (min_side * min_side * 3) // 2
        early_threshold = good_enough * params.early_exit_ratio * 2

        colors = _top_colors(grid, int(params.top_k))
        if not colors:
            return SolveResult(False, None, "empty image")

        best_area = 0
        best_x = 0

        for color in colors:
            # col_run[y][x] = 截止第 y 行、第 x 列向上连续命中该色的像素数（不在该色上即 0）
            prev = [0] * w
            for y in range(h):
                prev = [run + 1 if pixel == color else 0 for run, pixel in zip(prev, grid[y], strict=False)]
                if y < min_side:
                    continue
                row = prev

                x = skip_left
                while x < w:
                    if row[x] < min_side:
                        x += 1
                        continue
                    start = x
                    while x < w and row[x] >= min_side:
                        x += 1
                    run_w = x - start
                    run_h = row[start]
                    if run_h <= 0:
                        continue
                    ratio = run_w / run_h
                    area = run_w * run_h
                    if params.ratio_low < ratio < params.ratio_high and area > best_area:
                        best_area, best_x = area, start
                        if best_area >= early_threshold:
                            elapsed = (time.perf_counter() - started) * 1000
                            return SolveResult(
                                True,
                                Solution(str(best_x * step), self.kind, 0.95, {"area": int(best_area)}),
                                elapsed_ms=elapsed,
                            )

        elapsed = (time.perf_counter() - started) * 1000
        if best_area == 0:
            return SolveResult(False, None, "no gap found", elapsed_ms=elapsed)

        # 面积太小说明只是碰巧找到的色块，不是缺口——宁可失败让上层重试
        if best_area < min_side * min_side:
            return SolveResult(False, None, f"low confidence (area={best_area})", elapsed_ms=elapsed)

        return SolveResult(
            True,
            Solution(str(best_x * step), self.kind, 0.8, {"area": int(best_area)}),
            elapsed_ms=elapsed,
        )


# 实例注册：求解器是无状态的，单例即可，避免每次调用重新构造
slider_solver = register(SliderGapSolver())
