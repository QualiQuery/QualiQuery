"""Validate the Vite files referenced by the Windows desktop and portable entry pages."""

import re
from pathlib import Path


def has_web_dist(dist: Path) -> bool:
    try:
        index = (dist / "index.html").read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return False
    assets = re.findall(r'(?:src|href)="/(assets/[^"]+)"', index)
    return any(asset.endswith(".js") for asset in assets) and all((dist / asset).is_file() for asset in assets)
