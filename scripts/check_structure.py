#!/usr/bin/env python3
"""CurInSync: захист нормативних параметрів ОП на рівні CI.

Порівнює захищені дані поточної робочої копії з базовою ревізією (зазвичай origin/main) і
повідомляє про кожну зміну. Без дозволу гаранта ОП ([ALLOW-STRUCTURE-CHANGE]) зміни — помилка.

Захищено (відповідно до розділу «Захищена структура» CLAUDE.md репозиторію ОП):
  * у syllabus.md: course_id, title, component_type, cycle, semester, credits_ects, hours, assessment,
    prerequisites, corequisites, postrequisites, program_learning_outcomes, competencies,
    а також таблиця «Розподіл годин» у тілі;
  * program_passport.yaml (усе, крім open_issues), matrix_competencies.csv;
  * склад і назви папок дисциплін;
  * розділ «Захищена структура» в CLAUDE.md, scripts/check_matrix.py, scripts/check_structure.py,
    .github/workflows/**, .github/CODEOWNERS.

    python scripts/check_structure.py --base-ref origin/main [--allow-structure-change] [--json]
    (дозвіл також через змінну середовища ALLOW_STRUCTURE_CHANGE=true)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from curinsync_common import MATRIX, PASSPORT, Tree, split_frontmatter  # noqa: E402

TAG = "[ALLOW-STRUCTURE-CHANGE]"
SYLLABUS_KEYS = ("course_id", "title", "component_type", "cycle", "semester", "credits_ects", "hours",
                 "assessment", "prerequisites", "corequisites", "postrequisites",
                 "program_learning_outcomes", "competencies")
GUARD_FILES = ("scripts/check_matrix.py", "scripts/check_structure.py", ".github/CODEOWNERS")
GUARD_PREFIXES = (".github/workflows/",)
HOURS_TABLE_RE = re.compile(r"^##\s+Розподіл годин.*?(?=^##\s|\Z)", re.S | re.M)
PROTECTED_MD_RE = re.compile(r"^##\s+Захищена структура.*?(?=^##\s|\Z)", re.S | re.M)


def snapshot(tree: Tree) -> dict[str, object]:
    snap: dict[str, object] = {}
    t = tree.read(PASSPORT)
    if t is not None:
        pp = yaml.safe_load(t) or {}
        for k, v in pp.items():
            if k != "open_issues":
                snap[f"{PASSPORT}#{k}"] = v
    t = tree.read(MATRIX)
    if t is not None:
        snap[MATRIX] = [line.strip() for line in t.splitlines() if line.strip()]
    for rel in tree.syllabi():
        text = tree.read(rel) or ""
        try:
            meta, body = split_frontmatter(text)
        except Exception as exc:  # noqa: BLE001
            snap[rel] = f"нечитабельна шапка: {exc}"
            continue
        for k in SYLLABUS_KEYS:
            snap[f"{rel}#{k}"] = meta.get(k)
        m = HOURS_TABLE_RE.search(body)
        snap[f"{rel}#таблиця годин"] = m.group(0).strip() if m else None
    t = tree.read("CLAUDE.md")
    if t is not None:
        m = PROTECTED_MD_RE.search(t)
        snap["CLAUDE.md#Захищена структура"] = m.group(0).strip() if m else None
    for rel in tree.files():
        if rel in GUARD_FILES or rel.startswith(GUARD_PREFIXES):
            snap[rel] = tree.read(rel)
    return snap


def diff(root: Path, base_ref: str) -> list[tuple[str, str]]:
    base, head = snapshot(Tree(root, base_ref)), snapshot(Tree(root))
    changes = []
    for key in sorted(set(base) | set(head)):
        if key not in base:
            what = "додано" if "#" not in key or key.endswith("#course_id") else None
            if what:
                changes.append((key.split("#")[0], f"{what} захищений об'єкт"))
        elif key not in head:
            if "#" not in key or key.endswith("#course_id"):
                changes.append((key.split("#")[0], "видалено захищений об'єкт"))
        elif base[key] != head[key]:
            path, _, field = key.partition("#")
            if field:
                changes.append((path, f"змінено «{field}»: {short(base[key])} → {short(head[key])}"))
            else:
                changes.append((path, "змінено захищений файл"))
    return changes


def short(v) -> str:
    s = json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= 120 else s[:117] + "…"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-ref", required=True)
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--allow-structure-change", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    allowed = a.allow_structure_change or os.environ.get("ALLOW_STRUCTURE_CHANGE", "").lower() == "true"
    changes = diff(a.root.resolve(), a.base_ref)
    gha = os.environ.get("GITHUB_ACTIONS") == "true"
    if a.json:
        print(json.dumps({"allowed": allowed, "changes": changes}, ensure_ascii=False, indent=2))
    else:
        for path, msg in changes:
            level = "warning" if allowed else "error"
            if gha:
                print(f"::{level} file={path}::{msg}")
            print(("ДОЗВОЛЕНО " if allowed else "ПОМИЛКА ") + f"{path}: {msg}")
        if not changes:
            print("Захищені параметри не змінено.")
        elif allowed:
            print(f"\nЗмін захищених параметрів: {len(changes)} — дозволено тегом {TAG} гаранта ОП.")
        else:
            print(f"\nЗмін захищених параметрів: {len(changes)}. Потрібен дозвіл гаранта ОП: тег {TAG} "
                  "в описі його PR, у його рев'ю або коментарі.")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("## Захист нормативних параметрів (check_structure.py)\n\n")
            if not changes:
                f.write("Захищені параметри не змінено.\n\n")
            else:
                f.write(f"Статус: **{'дозволено гарантом' if allowed else 'ЗАБЛОКОВАНО'}**\n\n| Файл | Зміна |\n|---|---|\n")
                for path, msg in changes:
                    f.write(f"| `{path}` | {msg.replace('|', '/')} |\n")
                f.write("\n")
    return 0 if allowed or not changes else 1


if __name__ == "__main__":
    sys.exit(main())
