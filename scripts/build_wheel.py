"""Build a wheel with the compiled Web UI from an isolated copy of the source tree."""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def build(out: Path, *, no_build_isolation: bool = False) -> Path:
    web = ROOT / "apps" / "web"
    dist = web / "dist"
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    if project["version"] != json.loads((web / "package.json").read_text(encoding="utf-8"))["version"]:
        raise ValueError("Python and Web versions differ")
    if not (dist / "index.html").is_file() or not list((dist / "assets").glob("*.js")):
        raise FileNotFoundError("Run pnpm --dir apps/web build first")

    with TemporaryDirectory(prefix="qualiquery-wheel-") as work:
        stage = Path(work)
        for name in ("pyproject.toml", "README.md", "LICENSE"):
            shutil.copy2(ROOT / name, stage)
        # PyPI cannot resolve repository-relative Markdown links or images.
        readme = stage / "README.md"
        repo = project["urls"]["Repository"]
        tag = "v" + project["version"]

        def absolute_link(match: re.Match[str]) -> str:
            path = match[1]
            if path.startswith("#"):
                return f"]({repo}/tree/{tag}{path})"
            if path.endswith((".png", ".mp4")):
                return f"]({repo}/raw/{tag}/{path})"
            return f"]({repo}/blob/{tag}/{path})"

        text = re.sub(r"\]\((?![a-zA-Z]+:)([^)\s]+)\)", absolute_link, readme.read_text(encoding="utf-8"))
        readme.write_text(text, encoding="utf-8")
        package = stage / "src" / "qualiquery"
        shutil.copytree(ROOT / "src" / "qualiquery", package,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "web_dist"))
        files = [dist / "index.html", dist / "favicon.svg", dist / "favicon-32.png"]
        for directory in ("assets", "brand"):
            files.extend(f for f in (dist / directory).iterdir()
                         if f.is_file() and f.suffix in {".js", ".css", ".svg", ".png", ".woff2"})
        for file in files:
            destination = package / "web_dist" / file.relative_to(dist)
            destination.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(file, destination)
        cmd = [sys.executable, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", str(stage)]
        if no_build_isolation:
            cmd.append("--no-build-isolation")
        subprocess.run([*cmd, "."], cwd=stage, check=True)
        (wheel,) = stage.glob("qualiquery-*.whl")
        with ZipFile(wheel) as archive:
            for file in files:
                if archive.read("qualiquery/web_dist/" + file.relative_to(dist).as_posix()) != file.read_bytes():
                    raise ValueError(f"Wheel differs from build: {file.name}")
            skill = archive.read("qualiquery/skills/qualiquery/SKILL.md")
            if skill != (ROOT / ".agents/skills/qualiquery/SKILL.md").read_bytes():
                raise ValueError("Packaged skill differs from repository")
        out.mkdir(exist_ok=True, parents=True)
        return Path(shutil.copy2(wheel, out))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "wheel")
    parser.add_argument("--no-build-isolation", action="store_true", help="Use preinstalled setuptools and wheel")
    args = parser.parse_args()
    print(build(args.out, no_build_isolation=args.no_build_isolation))
