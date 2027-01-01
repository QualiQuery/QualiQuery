"""生成能力矩阵：每个「部门 → 查询口径 → 数据源（渠道）」的自动程度 / 实时性 / 验证码。

判据（DESIGN §19）：
- **自动**：无需人工介入即可拿到结果（索引通道，或验证码可程序化求解，或压根没有验证码）；
- **实时**：结果反映源站当下状态（LOOKUP）；索引通道标注为快照；
- **验证码**：取自适配器声明的 ``captcha_kind``。

用法::

    python scripts/capability_matrix.py                 # 打印 markdown
    python scripts/capability_matrix.py docs/CAPABILITY.md   # 写文件（UTF-8）
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qualiquery.adapters.base import Capability, Channel  # noqa: E402
from qualiquery.adapters.registry import get_adapter  # noqa: E402
from qualiquery.core.institutions import INSTITUTIONS  # noqa: E402

CAPTCHA_LABEL = {
    "none": "无验证码",
    "slider_gap": "缺口滑块（可程序化）",
    "aj_puzzle": "AJ-Captcha 拼图（可程序化）",
    "aj_click_word": "点选文字（需 OCR）",
    "img_char": "字符码（依源而定）",
    "geetest": "极验行为验证",
}


def describe(source, channel) -> dict[str, str]:
    adapter = get_adapter(source.id)
    if adapter is None:
        return {
            "auto": "未接入",
            "realtime": "—",
            "captcha": "—",
            "note": source.note,
        }
    manual = Capability.MANUAL_ONCE in adapter.requires
    needs_browser = Capability.BROWSER in adapter.requires
    note = source.note or (getattr(adapter, "auto_note", None) or "")
    if needs_browser:
        # 这三个源走页面会话（站点 JS 现算签名），桌面安装包不内置浏览器内核。
        # 不写清楚，用户会以为是自己网络或源站挂了。
        note = f"{note}；**需浏览器内核，桌面安装包未内置**".lstrip("；")
    return {
        "auto": "否（需人工）" if manual else "是",
        "realtime": "实时" if adapter.channel is Channel.LOOKUP else "快照（可增量刷新）",
        "captcha": CAPTCHA_LABEL.get(str(adapter.captcha_kind), str(adapter.captcha_kind)),
        "note": note,
    }


def main() -> None:
    lines = [
        "# 能力矩阵",
        "",
        "由 `scripts/capability_matrix.py` 自动生成，勿手改。",
        "",
        "结构：**部门**（用户分类）→ **查询口径**（用户选择）→ **数据源/渠道**（实现）。",
        "同一口径可以有多个渠道，矩阵里分行列出。",
        "",
        "| 部门 | 查询口径 | 数据源 / 渠道 | 全自动 | 实时性 | 验证码 | 说明 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    channels_total = channels_ok = 0
    sources_total = sources_ok = auto_ok = realtime_ok = 0
    for institution in INSTITUTIONS:
        for channel in institution.channels:
            channels_total += 1
            if channel.primary() is not None:
                channels_ok += 1
            for source in channel.sources:
                sources_total += 1
                info = describe(source, channel)
                if info["auto"] != "未接入":
                    sources_ok += 1
                    auto_ok += 0 if info["auto"].startswith("否") else 1
                    realtime_ok += 1 if info["realtime"] == "实时" else 0
                note = info["note"].replace("|", "／")
                lines.append(
                    f"| {institution.short} | {channel.label} | {source.label} ({source.id}) "
                    f"| {info['auto']} | {info['realtime']} | {info['captcha']} | {note} |"
                )
    lines += [
        "",
        f"合计：**{channels_ok}/{channels_total}** 个查询口径可用（口径只要有一个渠道可用即算可用）；"
        f"数据源 **{sources_ok}/{sources_total}** 可用，其中全自动 **{auto_ok}** 个、实时 **{realtime_ok}** 个。",
        "",
    ]
    text = "\n".join(lines)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).parent.mkdir(parents=True, exist_ok=True)
        Path(sys.argv[1]).write_text(text + "\n", encoding="utf-8")
        print(f"written {sys.argv[1]}")
    else:
        print(text)


if __name__ == "__main__":
    main()
