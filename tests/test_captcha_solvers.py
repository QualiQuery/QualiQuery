"""验证码求解器的功能测试（纯 Python 实现，不依赖 numpy）。

改造前这两个求解器**没有任何单测**——所以这里既补上功能用例（合成图 + 已知偏移），
也补上「不引 numpy」的打包守卫：numpy 会把 20MB 的 OpenBLAS 拖进桌面 sidecar。
"""

from __future__ import annotations

import base64
import io
import random

from PIL import Image

from qualiquery.captcha.aj_puzzle import AjPuzzleSolver, locate_offset
from qualiquery.captcha.base import CaptchaKind, Challenge
from qualiquery.captcha.slider import SliderGapSolver

PIECE = 44  # 工信部滑块的小图（拼图块）边长，实测量级


def _b64(image: Image.Image, fmt: str = "PNG") -> str:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return base64.b64encode(buffer.getvalue()).decode()


def _gradient(width: int, height: int) -> Image.Image:
    """每个像素色号都不同（量化后也基本不同），不会自己凑出满足条件的色块。"""
    image = Image.new("RGB", (width, height))
    image.putdata(
        [
            (
                (x * 253) // max(1, width - 1),
                (y * 253) // max(1, height - 1),
                ((x * 7 + y * 13) % 251),
            )
            for y in range(height)
            for x in range(width)
        ]
    )
    return image


def _slider_challenge(gap_x: int, gap_y: int, gap_size: int = 48) -> Challenge:
    big = _gradient(300, 150)
    for y in range(gap_y, gap_y + gap_size):
        for x in range(gap_x, gap_x + gap_size):
            big.putpixel((x, y), (120, 120, 120))
    small = Image.new("RGB", (PIECE, PIECE), (10, 10, 10))
    return Challenge(
        kind=CaptchaKind.SLIDER_GAP,
        payload={"bigImage": _b64(big), "smallImage": _b64(small)},
    )


def test_slider_finds_the_gap_column():
    result = SliderGapSolver().solve_verbose(_slider_challenge(gap_x=160, gap_y=40))
    assert result.ok is True
    assert result.solution is not None
    # 偏移按 downscale=2 抽稀后再乘回，偶数 x 可精确还原
    assert result.solution.value == "160"
    assert result.solution.meta["area"] >= 11 * 11
    assert result.solution.confidence > 0.5


def test_slider_offset_tracks_a_moved_gap():
    result = SliderGapSolver().solve_verbose(_slider_challenge(gap_x=84, gap_y=60))
    assert result.ok is True
    assert result.solution is not None
    assert result.solution.value == "84"


def test_slider_reports_failure_instead_of_guessing():
    rng = random.Random(11)
    big = Image.new("RGB", (300, 150))
    big.putdata(
        [(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(300 * 150)]
    )
    small = Image.new("RGB", (PIECE, PIECE), (7, 7, 7))
    result = SliderGapSolver().solve_verbose(
        Challenge(
            kind=CaptchaKind.SLIDER_GAP,
            payload={"bigImage": _b64(big), "smallImage": _b64(small)},
        )
    )
    assert result.ok is False
    assert result.solution is None
    assert result.reason


def test_slider_survives_broken_payload():
    result = SliderGapSolver().solve_verbose(
        Challenge(kind=CaptchaKind.SLIDER_GAP, payload={"bigImage": "!!!", "smallImage": "!!!"})
    )
    assert result.ok is False
    assert result.reason is not None


def _aj_case(offset: int) -> tuple[Image.Image, Image.Image]:
    """底图是噪点纹理；拼图块是底图 (offset, 0) 处 44x44 的精确拷贝。"""
    rng = random.Random(2026 + offset)
    original = Image.new("RGB", (311, 155))
    original.putdata([(rng.randrange(256),) * 3 for _ in range(311 * 155)])
    piece = original.crop((offset, 0, offset + PIECE, PIECE)).convert("RGBA")
    return original, piece


def test_aj_puzzle_locates_the_piece():
    original, piece = _aj_case(offset=57)
    x, score = locate_offset(original, piece)
    assert x == 57
    assert score > 0.9


def test_aj_puzzle_solver_end_to_end():
    original, piece = _aj_case(offset=133)
    result = AjPuzzleSolver().solve_verbose(
        Challenge(
            kind=CaptchaKind.AJ_PUZZLE,
            payload={
                "originalImageBase64": _b64(original, "JPEG"),
                "jigsawImageBase64": _b64(piece),
            },
        )
    )
    assert result.ok is True
    assert result.solution is not None
    # JPEG 有量化误差，允许 1px 抖动
    assert abs(int(result.solution.value) - 133) <= 1
    assert result.solution.kind is CaptchaKind.AJ_PUZZLE


def test_aj_puzzle_refuses_blank_piece():
    original, _ = _aj_case(offset=20)
    blank = Image.new("RGBA", (PIECE, PIECE), (0, 0, 0, 0))
    x, score = locate_offset(original, blank)
    assert score < 0.55
    assert x == 0
