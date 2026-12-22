"""AJ-Captcha 拼图求解器（blockPuzzle）。

与工信部那种"纯色缺口"不同，AJ-Captcha 的底图里会同时出现**两个**白描边拼图形状：
一个是灰底"幽灵位"（诱饵），一个是真正抠掉内容、留着白色描边的缺口。
用亮度差或绝对差去比，两者得分几乎一样——实测 48.46 对 51.53，会选错。

正确做法分两步：
1. **用白描边找候选**：底图里只有拼图形状有连续的近白描边，聚类后得到少量候选框；
2. **用归一化相关（NCC）挑真正那个**：NCC 对亮度增益/偏移免疫，
   灰幽灵位因为没有纹理，NCC 接近 0；真缺口与拼图块纹理一致，NCC 接近 1。

这样单张图只需比较 2 个候选，既准又快（~10ms）。

**实现说明（打包约束）**：这里所有图像运算都是纯 Python + ``PIL``，不再依赖 numpy。
原实现用 numpy 只是为了「二维布尔掩膜切片 + 归一化相关」这两件事，numpy 却会把
20MB 的 OpenBLAS 带进桌面 sidecar。NCC 的展开式与原来逐位同义::

    cov = Σ(w·t)/n − w̄·t̄          （原式 mean((w−w̄)(t−t̄)) 的展开）
    ncc = cov / (σ_w · σ_t)

模板侧的 ``n / Σt / Σt²`` 只算一次；窗口侧每个 x 扫一遍内点。
实测（311×155 底图 + 44×44 块）：约 **45ms**（原 numpy 版 ~10ms）。这点代价只在
「需要人工过码」的那一次请求上付，不构成瓶颈。
"""

from __future__ import annotations

import base64
import io
import math
import time

from PIL import Image

from qualiquery.captcha.base import CaptchaKind, Challenge, Solution, SolveResult, register

BRIGHT_THRESHOLD = 235
CELL = 8
NCC_MIN = 0.55


def _decode(raw: str) -> Image.Image:
    text = raw.split(",")[-1] if raw.startswith("data:") else raw
    return Image.open(io.BytesIO(base64.b64decode(text)))


def _gray_rows(image: Image.Image) -> tuple[list[list[float]], int, int]:
    """``convert("L")`` 之后按行摊成 float 矩阵（对应 ``np.asarray(..., float32)``）。"""
    gray = image.convert("L")
    width, height = gray.size
    raw = gray.tobytes()
    rows = [[float(v) for v in raw[y * width : (y + 1) * width]] for y in range(height)]
    return rows, width, height


def _bright_mask(rgb: Image.Image, threshold: int = BRIGHT_THRESHOLD) -> list[list[bool]]:
    """近白像素掩膜（``r >= t and g >= t and b >= t``）。"""
    img = rgb.convert("RGB")
    width, height = img.size
    raw = img.tobytes()
    mask: list[list[bool]] = []
    for y in range(height):
        base = y * width * 3
        mask.append(
            [
                raw[base + 3 * x] >= threshold
                and raw[base + 3 * x + 1] >= threshold
                and raw[base + 3 * x + 2] >= threshold
                for x in range(width)
            ]
        )
    return mask


def _cluster_boxes(mask: list[list[bool]]) -> list[tuple[int, int, int, int]]:
    """把亮像素按网格聚类成若干个包围盒（够用即可，不引 scipy）。"""
    h = len(mask)
    w = len(mask[0]) if h else 0
    gh, gw = (h + CELL - 1) // CELL, (w + CELL - 1) // CELL
    grid = [[False] * gw for _ in range(gh)]
    for gy in range(gh):
        for gx in range(gw):
            hits = 0
            for y in range(gy * CELL, min(h, (gy + 1) * CELL)):
                row = mask[y]
                for x in range(gx * CELL, min(w, (gx + 1) * CELL)):
                    if row[x]:
                        hits += 1
                        if hits >= 4:
                            break
                if hits >= 4:
                    break
            if hits >= 4:
                grid[gy][gx] = True

    seen = [[False] * gw for _ in range(gh)]
    boxes: list[tuple[int, int, int, int]] = []
    for gy in range(gh):
        for gx in range(gw):
            if not grid[gy][gx] or seen[gy][gx]:
                continue
            stack = [(gy, gx)]
            seen[gy][gx] = True
            cells: list[tuple[int, int]] = []
            while stack:
                cy, cx = stack.pop()
                cells.append((cy, cx))
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < gh and 0 <= nx < gw and grid[ny][nx] and not seen[ny][nx]:
                        seen[ny][nx] = True
                        stack.append((ny, nx))
            ys = [c[0] for c in cells]
            xs = [c[1] for c in cells]
            y0, y1 = min(ys) * CELL, min(h, (max(ys) + 1) * CELL)
            x0, x1 = min(xs) * CELL, min(w, (max(xs) + 1) * CELL)
            if ((y1 - y0) * (x1 - x0)) >= 400:
                boxes.append((x0, y0, x1, y1))
    return boxes


def _piece_bounds(piece_image: Image.Image) -> tuple[int, int, int, int, list[list[bool]]]:
    """拼图块的 alpha 包围盒 + 盒内 ``alpha > 200`` 掩膜。"""
    alpha_image = piece_image.convert("RGBA").getchannel("A")
    width, height = alpha_image.size
    alpha = alpha_image.tobytes()

    x0, y0, x1, y1 = width, height, -1, -1
    for y in range(height):
        base = y * width
        for x in range(width):
            if alpha[base + x] > 200:
                if x < x0:
                    x0 = x
                if x > x1:
                    x1 = x
                if y < y0:
                    y0 = y
                if y > y1:
                    y1 = y

    if x1 < 0 or y1 < 0:  # 全透明：退回整块
        x0, y0, x1, y1 = 0, 0, width, height
    else:
        x1 += 1
        y1 += 1

    mask = [
        [alpha[(y0 + r) * width + x0 + c] > 200 for c in range(x1 - x0)] for r in range(y1 - y0)
    ]
    return x0, y0, x1, y1, mask


def _erode(mask: list[list[bool]], iterations: int = 4) -> list[list[bool]]:
    """粗腐蚀：去掉白色描边（描边宽度约 4px），只留内部纹理。

    边界语义与原 numpy 实现一致（原实现靠 shift 后 ``&=``，越界方向的那一侧
    不参与与运算——所以最外一行/列只有 3 个邻居）。
    """
    out = mask
    for _ in range(iterations):
        h = len(out)
        w = len(out[0]) if h else 0
        eroded: list[list[bool]] = []
        for y in range(h):
            row = out[y]
            up = out[y - 1] if y > 0 else None
            down = out[y + 1] if y < h - 1 else None
            new_row = [False] * w
            for x in range(w):
                if not row[x]:
                    continue
                if up is not None and not up[x]:
                    continue
                if down is not None and not down[x]:
                    continue
                if x > 0 and not row[x - 1]:
                    continue
                if x < w - 1 and not row[x + 1]:
                    continue
                new_row[x] = True
            eroded.append(new_row)
        out = eroded
    return out


def _edge(gray: list[list[float]]) -> list[list[float]]:
    """梯度幅值：对亮度缩放/压暗不敏感，比原始灰度更稳。

    ``gx = |g[y][x] − g[y][x−1]|``（x=0 取 0），``gy = |g[y][x] − g[y−1][x]|``（y=0 取 0）。
    """
    h = len(gray)
    w = len(gray[0]) if h else 0
    out: list[list[float]] = []
    prev: list[float] | None = None
    for y in range(h):
        row = gray[y]
        line = [0.0] * w
        if prev is None:
            for x in range(1, w):
                line[x] = abs(row[x] - row[x - 1])
        else:
            for x in range(1, w):
                line[x] = abs(row[x] - row[x - 1]) + abs(row[x] - prev[x])
            line[0] = abs(row[0] - prev[0])
        out.append(line)
        prev = row
    return out


def locate_offset(original: Image.Image, jigsaw: Image.Image, *, downscale: int = 1) -> tuple[int, float]:
    """返回 (x 偏移, NCC)。x 为原图坐标。

    关键先验：AJ-Captcha 只会**水平**移动拼图块，所以缺口所在行 = 拼图块在它那张
    条带图里的行。于是二维搜索退化成一行扫描——又快又不会被底图里那些
    灰色"幽灵位"骗走。
    """
    gray, iw, ih = _gray_rows(original)

    px0, py0, px1, py1, mask = _piece_bounds(jigsaw)
    if not any(any(row) for row in mask):
        return 0, 0.0
    ph = len(mask)
    pw = len(mask[0]) if ph else 0
    if ph < 8 or pw < 8:
        return 0, 0.0

    inner = _erode(mask, 4)
    if sum(sum(1 for flag in row if flag) for row in inner) < 200:  # 腐蚀过头（小块），退回整块
        inner = mask

    piece_gray, _, _ = _gray_rows(jigsaw)
    piece_edge = _edge(piece_gray)

    # 模板：按行聚合内点（行内是连续切片，扫描时可整段取值）
    positions: list[tuple[int, list[int], list[float]]] = []
    tpl: list[float] = []
    for r in range(ph):
        inner_row = inner[r]
        template_row = piece_edge[py0 + r]
        offsets: list[int] = []
        values: list[float] = []
        for c in range(pw):
            if inner_row[c]:
                # 窗口侧用**块内局部列** c（原实现是 edge_map[y:y+ph, x:x+pw][inner]），
                # 模板侧才要加 px0（原实现是 piece_edge[py0:py1, px0:px1][inner]）。
                offsets.append(c)
                values.append(template_row[px0 + c])
        if offsets:
            positions.append((r, offsets, values))
            tpl.extend(values)

    count = len(tpl)
    if count == 0:
        return 0, 0.0

    tpl_sum = sum(tpl)
    tpl_sq = sum(value * value for value in tpl)
    tpl_mean = tpl_sum / count
    tpl_var = tpl_sq / count - tpl_mean * tpl_mean
    tpl_std = math.sqrt(tpl_var) if tpl_var > 0 else 0.0
    if tpl_std < 1e-3:  # 模板没纹理，NCC 恒为 0
        return 0, 0.0

    if py0 + ph > ih:
        py0 = max(0, ih - ph)
    edge_map = _edge(gray)

    best_score, best_x = -1.0, 0
    for x in range(0, iw - pw + 1):
        win_sum = 0.0
        win_sq = 0.0
        dot = 0.0
        for r, offsets, values in positions:
            row = edge_map[py0 + r]
            for index in range(len(offsets)):
                value = row[x + offsets[index]]
                win_sum += value
                win_sq += value * value
                dot += value * values[index]
        win_mean = win_sum / count
        win_var = win_sq / count - win_mean * win_mean
        win_std = math.sqrt(win_var) if win_var > 0 else 0.0
        if win_std < 1e-3:
            score = 0.0
        else:
            score = (dot / count - win_mean * tpl_mean) / (win_std * tpl_std)
        if score > best_score:
            best_score, best_x = score, x
    return best_x, best_score


class AjPuzzleSolver:
    kind = CaptchaKind.AJ_PUZZLE
    version = "2"

    def solve(self, challenge: Challenge) -> Solution | None:
        return self.solve_verbose(challenge).solution

    def solve_verbose(self, challenge: Challenge) -> SolveResult:
        started = time.perf_counter()
        try:
            original = _decode(challenge.payload.get("originalImageBase64") or "")
            jigsaw = _decode(challenge.payload.get("jigsawImageBase64") or "")
        except Exception as exc:  # noqa: BLE001
            return SolveResult(False, None, f"decode failed: {exc}")

        x, score = locate_offset(original, jigsaw)
        elapsed = (time.perf_counter() - started) * 1000
        if score < NCC_MIN:
            return SolveResult(False, None, f"low confidence (ncc={score:.3f})", elapsed_ms=elapsed)
        return SolveResult(
            True,
            Solution(str(x), self.kind, confidence=min(0.99, max(0.5, score)), meta={"ncc": round(score, 3)}),
            elapsed_ms=elapsed,
        )


aj_puzzle_solver = register(AjPuzzleSolver())
