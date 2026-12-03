"""Спільні функції інструментів CurInSync для репозиторію освітньої програми.

Схема даних — та, що прийнята в репозиторії ОП (див. його CLAUDE.md):
  program_passport.yaml  — program, credits, hours_per_credit, *_competencies, program_learning_outcomes, components
  matrix_competencies.csv — course_id, title, ПРН1…ПРНn (UTF-8 з BOM)
  courses/{mandatory,elective}/<id>-<slug>/syllabus.md — YAML-шапка + Markdown
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import yaml

PASSPORT = "program_passport.yaml"
MATRIX = "matrix_competencies.csv"
SYLLABUS_RE = re.compile(r"^courses/(mandatory|elective)/[^/]+/syllabus\.md$")


def split_frontmatter(text: str) -> tuple[dict, str]:
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("немає YAML-шапки між рядками ---")
    end = lines.index("---", 1)
    meta = yaml.safe_load("\n".join(lines[1:end])) or {}
    if not isinstance(meta, dict):
        raise ValueError("YAML-шапка має бути словником")
    return meta, "\n".join(lines[end + 1:])


class Tree:
    """Файли репозиторію: робоча копія (ref=None) або git-ревізія."""

    def __init__(self, root: Path, ref: str | None = None):
        self.root, self.ref = Path(root), ref

    def read(self, rel: str) -> str | None:
        if self.ref is None:
            p = self.root / rel
            return p.read_text(encoding="utf-8-sig") if p.is_file() else None
        r = subprocess.run(["git", "-C", str(self.root), "show", f"{self.ref}:{rel}"], capture_output=True)
        return r.stdout.decode("utf-8-sig") if r.returncode == 0 else None

    def files(self) -> list[str]:
        if self.ref is None:
            out = []
            for p in self.root.rglob("*"):
                rel = p.relative_to(self.root).as_posix()
                if p.is_file() and not rel.startswith((".git/", "raw_docs/", "build/")):
                    out.append(rel)
            return sorted(out)
        r = subprocess.run(["git", "-C", str(self.root), "ls-tree", "-r", "--name-only", self.ref],
                           capture_output=True, text=True, check=True)
        return sorted(r.stdout.splitlines())

    def syllabi(self) -> list[str]:
        return [f for f in self.files() if SYLLABUS_RE.match(f)]


def load_passport(root: Path) -> dict:
    return yaml.safe_load((Path(root) / PASSPORT).read_text(encoding="utf-8"))


def outcome_texts(passport: dict) -> dict[str, str]:
    out = {"ІК": passport.get("integral_competence", "")}
    for key in ("general_competencies", "special_competencies", "program_learning_outcomes"):
        out.update(passport.get(key) or {})
    return out


def tech_items(meta: dict) -> list[dict]:
    """tech_stack може бути списком рядків або словників {name, version, role, …}."""
    items = []
    for t in meta.get("tech_stack") or []:
        if isinstance(t, dict):
            items.append(t)
        else:
            items.append({"name": str(t), "version": None, "role": None})
    return items
