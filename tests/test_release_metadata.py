"""Keep every artifact in a candidate on the same version."""

import json
import re
import tomllib
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml

from qualiquery import __version__

ROOT = Path(__file__).resolve().parents[1]


def manifest(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    return json.loads(text) if path.endswith(".json") else tomllib.loads(text)


def test_release_versions_and_registry_entry():
    assert manifest("pyproject.toml")["project"]["version"] == __version__
    for path in ("apps/web/package.json", "apps/desktop/package.json", "apps/desktop/src-tauri/tauri.conf.json",
                 "server.json", "integrations/mcp-registry/server.json"):
        assert manifest(path)["version"] == __version__, path
    assert manifest("apps/desktop/src-tauri/Cargo.toml")["package"]["version"] == __version__
    for path, name in [("apps/desktop/src-tauri/Cargo.lock", "qualiquery-desktop"), ("uv.lock", "qualiquery")]:
        versions = [pkg["version"] for pkg in manifest(path)["package"] if pkg["name"] == name]
        assert versions == [__version__], path
    package, = manifest("integrations/mcp-registry/server.json")["packages"]
    assert package["version"] == __version__
    assert package["runtimeArguments"][0]["value"] == f"qualiquery[mcp]=={__version__}"
    assert package["packageArguments"][0]["value"] == "mcp"
    assert (ROOT / ".agents/skills/qualiquery/SKILL.md").read_bytes() == (
        ROOT / "src/qualiquery/skills/qualiquery/SKILL.md"
    ).read_bytes()


def test_github_forms_and_workflows_parse():
    github = ROOT / ".github"
    forms = list((github / "ISSUE_TEMPLATE").glob("*.yml"))
    assert {"bug.yml", "source.yml"} <= {p.name for p in forms}
    for path in forms:
        form = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert form["name"] and form["description"]
        inputs = [field for field in form["body"] if field["type"] != "markdown"]
        assert inputs and len({field["id"] for field in inputs}) == len(inputs), path
        assert all(field["attributes"]["label"] for field in inputs), path
    for path in (github / "workflows").glob("*.yml"):
        assert yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"], path


def test_readme_local_links_and_demo_assets():
    for name in ("README.md", "README.en.md"):
        readme = (ROOT / name).read_text(encoding="utf-8")
        targets = [urlsplit(url) for url in re.findall(r"\]\(([^)\s]+)\)", readme)]
        assets = {unquote(link.path) for link in targets if not link.scheme and link.path}
        assert any(p.endswith(".mp4") for p in assets)
        assert any(p.endswith(".png") for p in assets)
        for asset in assets:
            path = ROOT / asset
            assert path.is_file() and path.stat().st_size > 0, (name, asset)
