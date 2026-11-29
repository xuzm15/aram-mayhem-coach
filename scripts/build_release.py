#!/usr/bin/env python3
"""Build the standalone project, Agent Skill, and plugin archives from one checkout."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
NAME = "aram-mayhem-coach"
PLUGIN = ROOT / "plugins" / NAME
SKILL = PLUGIN / "skills" / NAME
SKILL_FILES = ("SKILL.md", "scripts/review.py", "assets/example-export.json")
PLUGIN_FILES = ("plugin.json", ".codex-plugin/plugin.json", ".claude-plugin/plugin.json", "assets/icon.svg")
GUIDES = ("README.md", "README.zh-CN.md", "docs/guide.md", "docs/guide.zh-CN.md",
          "docs/releases.md", "docs/releases.zh-CN.md")


def project_version():
    code = ast.parse((ROOT / "src/aram_mayhem_coach/__init__.py").read_text(encoding="utf-8"))
    for node in code.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError("Missing application version")


def check_manifests():
    version = project_version()
    for path in PLUGIN_FILES[:3]:
        manifest = json.loads((PLUGIN / path).read_text(encoding="utf-8"))
        if (manifest["name"], manifest["version"]) != (NAME, version):
            raise ValueError(f"Plugin identity or version mismatch: {path}")
    for base in (".agents/plugins", ".claude-plugin"):
        path = ROOT / base / "marketplace.json"
        marketplace = json.loads(path.read_text(encoding="utf-8"))
        plugin = next(p for p in marketplace["plugins"] if p["name"] == NAME)
        source = plugin["source"]
        folder = source["path"] if isinstance(source, dict) else source
        if (ROOT / folder).resolve() != PLUGIN or plugin.get("version", version) != version:
            raise ValueError(f"Marketplace target or version mismatch: {path}")
    return version


def write_archive(dest, pairs):
    seen = set()
    with ZipFile(dest, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for path, member in sorted(pairs, key=lambda pair: pair[1]):
            if member in seen or not path.is_file() or path.is_symlink() or ROOT not in path.resolve().parents:
                raise ValueError(f"Invalid release member: {member}")
            seen.add(member)
            info = ZipInfo(member, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            mode = 0o755 if (path.name == "coach" or path.suffix == ".command") else 0o644
            info.external_attr = (0o100000 | mode) << 16
            archive.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9)


def build(out):
    version = check_manifests()
    app = [ROOT / "coach", *(ROOT / p for p in GUIDES),
           *sorted((ROOT / "src/aram_mayhem_coach").glob("*.py")), *sorted((ROOT / "macos").glob("*.command"))]
    skill = [SKILL / name for name in SKILL_FILES]
    plugin = [*(PLUGIN / name for name in PLUGIN_FILES), *skill]
    sets = {
        "macos": [(p, f"{NAME}/{p.relative_to(ROOT).as_posix()}") for p in app],
        "skill": [(p, f"{NAME}/{p.relative_to(SKILL).as_posix()}") for p in skill],
        "plugin": [(p, p.relative_to(PLUGIN).as_posix()) for p in plugin],
    }
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as stage:
        stage = Path(stage)
        sums = []
        for edition, entries in sets.items():
            dest = stage / f"{NAME}-{edition}.zip"
            write_archive(dest, entries)
            sums.append(f"{hashlib.sha256(dest.read_bytes()).hexdigest()}  {dest.name}")
        (stage / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
        for artifact in sorted(stage.iterdir()):
            artifact.replace(out / artifact.name)
    print(f"Built {version} / 构建完成 · {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    build(parser.parse_args().out.resolve())
