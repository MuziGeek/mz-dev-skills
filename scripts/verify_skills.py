#!/usr/bin/env python3
"""Verify all mz-* skills: unit tests, frontmatter, links, anchors, script sync, and cleanliness."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = ROOT / "skills"
EXPECTED_SKILLS = [
    "mz-clarify",
    "mz-explore",
    "mz-plan",
    "mz-refactor",
    "mz-debug",
    "mz-review",
    "mz-govern",
    "mz-delegate",
]
TEST_DIRS = [
    SKILLS_DIR / "mz-explore" / "tests",
    SKILLS_DIR / "mz-plan" / "tests",
    SKILLS_DIR / "mz-review" / "tests",
    SKILLS_DIR / "mz-govern" / "tests",
    SKILLS_DIR / "mz-delegate" / "tests",
]

LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
HEADING_RE = re.compile(r"^#{1,6}\s+(.*)$", re.M)
FM_RE = re.compile(r"^---\n(.*?)\n---\n", re.S)


def slugify(heading: str) -> str:
    s = heading.strip().lower()
    s = re.sub(r"[^\w\u4e00-\u9fff\s-]", "", s)
    s = re.sub(r"\s+", "-", s)
    return s


def extract_block(path: Path, start_marker: str, end_marker: str) -> str:
    txt = path.read_text(encoding="utf-8")
    start = txt.index(start_marker)
    end = txt.index(end_marker, start)
    return txt[start:end]


def main() -> int:
    errors: list[str] = []

    print("=== 1. Running unit tests ===")
    for test_dir in TEST_DIRS:
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", str(test_dir), "-v"],
            cwd=str(ROOT),
            check=False,
        )
        if proc.returncode != 0:
            errors.append(f"Unit tests failed in {test_dir.relative_to(ROOT)}")

    print("\n=== 2. Static integrity & cleanliness checks ===")
    for name in EXPECTED_SKILLS:
        d = SKILLS_DIR / name
        skill_md = d / "SKILL.md"
        if not skill_md.is_file():
            errors.append(f"Missing {skill_md.relative_to(ROOT)}")
            continue
        txt = skill_md.read_text(encoding="utf-8")
        lines = len(txt.splitlines())
        print(f"  {name:12s}: {lines:3d} lines")
        if lines > 100:
            errors.append(f"{name}/SKILL.md exceeds 100 lines ({lines})")
        m = FM_RE.match(txt)
        if not m or f"name: {name}" not in m.group(1) or "description:" not in m.group(1):
            errors.append(f"Invalid YAML frontmatter in {name}/SKILL.md")

        for f in d.rglob("*"):
            if f.is_dir() or "__pycache__" in f.parts or f.suffix == ".pyc":
                continue
            content = f.read_text(encoding="utf-8", errors="ignore")
            if "/Users/" in content or "C:\\Users\\" in content:
                errors.append(f"Hardcoded local user path in {f.relative_to(ROOT)}")

        for md in list(d.glob("*.md")) + list((d / "references").glob("*.md")):
            content = md.read_text(encoding="utf-8")
            for _label, raw in LINK_RE.findall(content):
                if raw.startswith(("http://", "https://", "mailto:")):
                    continue
                path_part, _, anchor = raw.partition("#")
                target = (md.parent / path_part).resolve() if path_part else md.resolve()
                if not target.exists():
                    errors.append(f"Broken link '{raw}' in {md.relative_to(ROOT)}")
                    continue
                if anchor and target.suffix == ".md":
                    slugs = {slugify(h) for h in HEADING_RE.findall(target.read_text(encoding="utf-8"))}
                    if anchor.lower() not in slugs:
                        errors.append(f"Broken anchor '{raw}' in {md.relative_to(ROOT)}")

    p_exp = SKILLS_DIR / "mz-explore" / "scripts" / "repo_map.py"
    p_rev = SKILLS_DIR / "mz-review" / "scripts" / "review_helper.py"
    p_gov = SKILLS_DIR / "mz-govern" / "scripts" / "audit_repo.py"

    dp1 = extract_block(p_exp, "# ---- 项目开发约定（mz-dev）解析", "\n\ndef _run_git")
    dp2 = extract_block(p_rev, "# ---- 项目开发约定（mz-dev）解析", "\n\ndef _glob_to_regex")
    dp3 = extract_block(p_gov, "# ---- 项目开发约定（mz-dev）解析", "\n\ndef _glob_to_regex")
    if not (dp1 == dp2 == dp3):
        errors.append("_load_dev_profile blocks differ across repo_map.py, review_helper.py, and audit_repo.py")

    def extract_glob(p: Path) -> str:
        t = p.read_text(encoding="utf-8")
        s = t.index("def _glob_to_regex")
        e = t.index("\n\n", t.index("return False", t.index("def _matches_any", s)))
        return t[s:e]

    g2 = extract_glob(p_rev).replace("（与 audit_repo.py 保持逐字一致）", "")
    g3 = extract_glob(p_gov).replace("（与 review_helper.py 保持逐字一致）", "")
    if g2 != g3:
        errors.append("_glob_to_regex/_matches_any differ between review_helper.py and audit_repo.py")

    pref_exp = (SKILLS_DIR / "mz-explore" / "scripts" / "preferences.py").read_text(encoding="utf-8")
    pref_plan = (SKILLS_DIR / "mz-plan" / "scripts" / "preferences.py").read_text(encoding="utf-8")
    if pref_exp != pref_plan:
        errors.append("preferences.py differs between mz-explore and mz-plan")

    if errors:
        print("\nFAILED:")
        for err in errors:
            print(f" - {err}")
        return 1

    print("\nALL CHECKS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
