#!/usr/bin/env python3
"""Запуск збірки та автотестів лабораторних робіт (courses/*/*/labs, courses/*/*/tests).

Знаходить і запускає:
  * tests/*.py або labs/*/tests  → pytest
  * labs/*/platformio.ini        → pio test -e native (якщо є каталог test/)
  * labs/*/package.json          → npm ci && npm test
  * labs/*/CMakeLists.txt        → cmake + ctest

  python scripts/run_lab_tests.py               # усі дисципліни
  python scripts/run_lab_tests.py --changed origin/main   # лише змінені дисципліни
  python scripts/run_lab_tests.py --report build/lab-tests.md
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def changed_courses(base: str) -> set[Path]:
    # Порівняння з робочим деревом (а не з HEAD), щоб бачити й незакомічені зміни агента, плюс нові файли.
    r = subprocess.run(["git", "-C", str(ROOT), "diff", "--name-only", base], capture_output=True, text=True, check=True)
    u = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--others", "--exclude-standard"], capture_output=True, text=True, check=True)
    out = set()
    for f in r.stdout.splitlines() + u.stdout.splitlines():
        parts = Path(f).parts
        if len(parts) >= 3 and parts[0] == "courses":
            out.add(ROOT / parts[0] / parts[1] / parts[2])
    return out


def jobs_for(course: Path):
    if list((course / "tests").glob("test_*.py")):
        yield ("pytest", course / "tests", [sys.executable, "-m", "pytest", "-q", str(course / "tests")], ROOT)
    for lab in sorted(p for p in (course / "labs").glob("*") if p.is_dir()):
        if (lab / "platformio.ini").exists() and (lab / "test").exists():
            yield ("platformio", lab, ["pio", "test", "-e", "native"], lab)
        if (lab / "package.json").exists():
            yield ("npm", lab, ["bash", "-c", "npm ci && npm test"], lab)
        if (lab / "CMakeLists.txt").exists():
            yield ("cmake", lab, ["bash", "-c", "cmake -S . -B build && cmake --build build && ctest --test-dir build --output-on-failure"], lab)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--changed", metavar="BASE")
    ap.add_argument("--report", type=Path)
    a = ap.parse_args()
    courses = sorted(p for p in (ROOT / "courses").glob("*/*") if p.is_dir())
    if a.changed:
        sel = changed_courses(a.changed)
        courses = [c for c in courses if c in sel]
    results = []
    for course in courses:
        for kind, where, cmd, cwd in jobs_for(course):
            tool = cmd[0] if cmd[0] != sys.executable else "python"
            if tool in ("pio", "bash") and shutil.which(tool) is None:
                results.append((kind, where, "пропущено", f"{tool} не встановлено"))
                continue
            print(f"▶ {kind}: {where.relative_to(ROOT)}", flush=True)
            r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
            tail = (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]
            results.append((kind, where, "успішно" if r.returncode == 0 else "ПОМИЛКА", tail[0]))
            if r.returncode != 0:
                print(r.stdout + r.stderr)
    lines = ["## Результати автотестів лабораторних робіт", "", "| Тип | Каталог | Результат | Деталі |", "|---|---|---|---|"]
    for kind, where, status, info in results:
        lines.append(f"| {kind} | `{where.relative_to(ROOT)}` | {status} | {info.replace('|', '/')} |")
    if not results:
        lines.append("| — | — | немає тестів для перевірки | |")
    text = "\n".join(lines) + "\n"
    print(text)
    if a.report:
        a.report.parent.mkdir(parents=True, exist_ok=True)
        a.report.write_text(text, encoding="utf-8")
    sys.exit(1 if any(s == "ПОМИЛКА" for _, _, s, _ in results) else 0)


if __name__ == "__main__":
    main()
