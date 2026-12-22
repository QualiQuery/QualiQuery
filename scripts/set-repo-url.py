#!/usr/bin/env python
"""把仓库里的占位 URL 换成你真实的 GitHub 地址。

发布前只需要跑一次：

    python scripts/set-repo-url.py https://github.com/<你>/<仓库名>

它会改：
- `server.json` 的 homepage / repository.url
- `.github/ISSUE_TEMPLATE/config.yml`（如存在）
- `README.md` 里若有 `OWNER`、`<your-org>` 之类的占位

改完自己 `git diff` 看一眼再提交。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TARGETS = [
    "server.json",
    "README.md",
    "README.en.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "pyproject.toml",
    ".github/ISSUE_TEMPLATE/config.yml",
]

PLACEHOLDER = re.compile(
    r"https?://github\.com/(?:OWNER|your-org|<your-org>|qualiquery)/[\w.\-]+",
    re.IGNORECASE,
)


def normalize(url: str) -> tuple[str, str]:
    url = url.strip().rstrip("/")
    if not url.startswith("http"):
        url = "https://" + url
    if not url.startswith("https://github.com/"):
        raise SystemExit(f"只支持 GitHub 地址，收到：{url}")
    parts = url.split("/")
    if len(parts) < 5:
        raise SystemExit(f"地址不完整（需要 https://github.com/<owner>/<repo>）：{url}")
    return url, url + ".git"


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("用法：python scripts/set-repo-url.py https://github.com/<owner>/<repo>")
    page, git = normalize(sys.argv[1])

    changed: list[str] = []
    for rel in TARGETS:
        path = ROOT / rel
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        before = text
        text = PLACEHOLDER.sub(page, text)
        # server.json 的 clone 地址带 .git
        if rel == "server.json":
            # 注意：这里必须用函数式替换。`rf"\g<1>{git}\""` 会把 `\"` 原样写进
            # JSON，生成 `"url": "https://….git\"` 这种坏引号（实测踩过）。
            text = re.sub(
                r'("url"\s*:\s*")https://github\.com/[\w.\-]+/[\w.\-]+(?:\.git)?"',
                lambda m, _g=git: f'{m.group(1)}{_g}"',
                text,
            )
        if text != before:
            path.write_text(text, encoding="utf-8")
            changed.append(rel)

    if not changed:
        print("没有找到占位 URL（可能已经改过了）。")
        return
    print("已更新：")
    for rel in changed:
        print("  -", rel)
    print(f"\n现在 server.json 指向 {page}")
    print("下一步：git diff 检查 → git add -A && git commit -m \"chore: 填写仓库地址\"")


if __name__ == "__main__":
    main()
