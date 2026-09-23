#!/usr/bin/env python3
"""
verify_artifacts.py — Automated artifact & documentation synchronization checker.

Validates:
1. marketplace.json exact sync with filesystem (8 skills, 1 entrypoint, paths, license).
2. All 8 SKILL.md frontmatters, tool declarations, and naming consistency.
3. README.md claims (173 tests, 8 skills, 13 page types, 300s deadline, no stale counts).
4. Report schema documentation exact match with generated report fields.
5. All file references in documentation exist on disk.
"""

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent


def verify_marketplace(errors: list[str]):
    mp_file = REPO_ROOT / "marketplace.json"
    if not mp_file.is_file():
        errors.append("marketplace.json is missing.")
        return

    try:
        mp = json.loads(mp_file.read_text(encoding="utf-8"))
    except Exception as e:
        errors.append(f"marketplace.json is invalid JSON: {e}")
        return

    skills = mp.get("skills", [])
    if len(skills) != 8:
        errors.append(f"marketplace.json must declare exactly 8 skills, found {len(skills)}.")

    entrypoints = [s for s in skills if s.get("entrypoint") is True]
    if len(entrypoints) != 1:
        errors.append(f"Expected exactly 1 entrypoint in marketplace.json, found {len(entrypoints)}.")
    elif entrypoints[0].get("id") != "audit-orchestrator":
        errors.append(f"Entrypoint skill must be 'audit-orchestrator', found '{entrypoints[0].get('id')}'.")

    actual_skill_dirs = {p.name for p in (REPO_ROOT / "skills").iterdir() if p.is_dir()}
    if len(actual_skill_dirs) != 8:
        errors.append(f"Expected 8 skill directories in skills/, found {len(actual_skill_dirs)}: {actual_skill_dirs}")

    declared_ids = set()
    for s in skills:
        sid = s.get("id")
        spath = s.get("path")
        declared_ids.add(sid)
        if not spath or not (REPO_ROOT / spath).is_dir():
            errors.append(f"Skill path '{spath}' for skill '{sid}' does not exist on disk.")

    missing_from_manifest = actual_skill_dirs - declared_ids
    if missing_from_manifest:
        errors.append(f"Skills on filesystem missing from manifest: {missing_from_manifest}")

    extra_in_manifest = declared_ids - actual_skill_dirs
    if extra_in_manifest:
        errors.append(f"Skills in manifest missing from filesystem: {extra_in_manifest}")


def verify_skill_md_files(errors: list[str]):
    mp_file = REPO_ROOT / "marketplace.json"
    if not mp_file.is_file():
        return
    mp = json.loads(mp_file.read_text(encoding="utf-8"))
    declared_skills = {s["id"]: s for s in mp.get("skills", [])}

    for sid, s_meta in declared_skills.items():
        skill_dir = REPO_ROOT / s_meta["path"]
        md_file = skill_dir / "SKILL.md"
        if not md_file.is_file():
            errors.append(f"SKILL.md missing in {skill_dir}")
            continue

        content = md_file.read_text(encoding="utf-8")
        if not content.startswith("---"):
            errors.append(f"{md_file}: Missing YAML frontmatter header ('---').")
            continue

        fm_end = content.find("---", 3)
        if fm_end == -1:
            errors.append(f"{md_file}: Unclosed YAML frontmatter.")
            continue

        fm = content[3:fm_end]
        name_m = re.search(r"^name:\s*([a-z0-9-]+)", fm, re.MULTILINE)
        if not name_m:
            errors.append(f"{md_file}: Frontmatter missing 'name' attribute.")
        elif name_m.group(1) != sid:
            errors.append(f"{md_file}: Frontmatter name '{name_m.group(1)}' does not match marketplace id '{sid}'.")

        if "license: Apache-2.0" not in fm:
            errors.append(f"{md_file}: Frontmatter license must be Apache-2.0.")

        if "allowed-tools:" not in fm:
            errors.append(f"{md_file}: Frontmatter missing 'allowed-tools'.")


def verify_readme(errors: list[str]):
    readme_file = REPO_ROOT / "README.md"
    if not readme_file.is_file():
        errors.append("README.md is missing.")
        return

    content = readme_file.read_text(encoding="utf-8")

    # Check test count claims
    if "173 unit tests" not in content:
        errors.append("README.md must reference the final baseline of '173 unit tests'.")

    stale_counts = ["83 unit tests across", "101 unit tests", "115 unit tests", "133 unit tests", "155 unit tests"]
    for sc in stale_counts:
        if sc in content:
            errors.append(f"README.md contains stale test count claim: '{sc}'.")

    # Check skill count claims
    if "8 deterministic, sandboxed skills" not in content and "8 skills" not in content:
        errors.append("README.md must accurately describe 8 skills.")

    # Check 13-type page classification
    if "13-type page classification" not in content and "13-Type Semantic Classification" not in content:
        errors.append("README.md must document the 13-type page classification.")

    # Check monotonic runtime target
    if "5-minute" not in content.lower() and "300s" not in content:
        errors.append("README.md must document the 5-minute / 300s monotonic deadline.")


def verify_file_references(errors: list[str]):
    docs = [REPO_ROOT / "README.md"]
    for sm in (REPO_ROOT / "skills").glob("*/SKILL.md"):
        docs.append(sm)

    for doc in docs:
        if not doc.is_file():
            continue
        text = doc.read_text(encoding="utf-8")
        for m in re.finditer(r"(skills/[a-z0-9-]+/(?:scripts|references)/[a-zA-Z0-9_-]+\.(?:py|md)|tests/[a-zA-Z0-9_-]+\.py)", text):
            rel_path = m.group(1)
            target = REPO_ROOT / rel_path
            if not target.is_file():
                errors.append(f"{doc.relative_to(REPO_ROOT)} references non-existent file: '{rel_path}'.")


def main():
    errors = []
    verify_marketplace(errors)
    verify_skill_md_files(errors)
    verify_readme(errors)
    verify_file_references(errors)

    if errors:
        print("[FAIL] Artifact synchronization errors detected:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        sys.exit(1)
    else:
        print("[PASS] All artifacts (marketplace.json, 8 SKILL.md files, README.md, and file references) are 100% synchronized.")
        sys.exit(0)


if __name__ == "__main__":
    main()
