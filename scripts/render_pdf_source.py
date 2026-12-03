#!/usr/bin/env python3
"""Готує джерело для PDF: syllabus.md (або паспорт ОП) + метадані для шаблону Typst.

    python scripts/render_pdf_source.py courses/.../syllabus.md OUT.md
    python scripts/render_pdf_source.py --passport OUT.md

Додає до метаданих блок program (з паспорта), формулювання ПРН і компетентностей, назви
пререквізитів, технологічний профіль; блоки GitHub-alert (> [!NOTE]) перетворює на звичайні цитати.
"""
from __future__ import annotations

import argparse
import csv
import re
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from curinsync_common import MATRIX, load_passport, outcome_texts, split_frontmatter, tech_items  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ALERTS = {"NOTE": "Примітка", "WARNING": "Увага", "TIP": "Порада", "IMPORTANT": "Важливо", "CAUTION": "Обережно"}


def dump(meta: dict, body: str) -> str:
    return "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=4096) + "---\n\n" + body


def convert_alerts(body: str) -> str:
    return re.sub(r"^>\s*\[!(\w+)\]\s*$", lambda m: f"> **{ALERTS.get(m.group(1).upper(), m.group(1))}.**", body, flags=re.M)


def git_commit() -> str:
    r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() or "local"


def program_block(pp: dict) -> dict:
    prog = dict(pp.get("program") or {})
    prog.setdefault("year", None)
    return prog


def syllabus_source(path: Path, out: Path):
    pp = load_passport(ROOT)
    texts = outcome_texts(pp)
    titles = {c["id"]: c["title"] for c in pp.get("components", [])}
    meta, body = split_frontmatter(path.read_text(encoding="utf-8"))
    meta = {k: v for k, v in meta.items() if v not in (None, [], "")} | {"course_id": meta.get("course_id"), "title": meta.get("title")}
    meta["program"] = program_block(pp)
    meta["pdf_kind"] = "вибіркова" if meta.get("component_type") == "elective" else "обов’язкова"
    meta["pdf_code"] = str(meta.get("course_id", "")).replace("OK-", "ОК ").replace("VK-", "ВК ")
    meta["pdf_prn"] = [{"code": c, "text": texts.get(c, "")} for c in meta.get("program_learning_outcomes") or []]
    meta["pdf_competencies"] = ", ".join(meta.get("competencies") or []) or None
    for key in ("prerequisites", "corequisites", "postrequisites"):
        meta[f"pdf_{key}"] = "; ".join(f"{titles.get(c, c)} ({c.replace('OK-', 'ОК ')})" for c in meta.get(key) or []) or None
    items = tech_items(meta)
    if any(t.get("version") or t.get("role") for t in items):
        meta["pdf_tech"] = [{"name": t.get("name"), "version": t.get("version") or "—", "role": t.get("role") or "—"} for t in items]
    elif items:
        meta["pdf_tech_list"] = ", ".join(str(t.get("name")) for t in items)
    sem = meta.get("semester")
    meta["pdf_semester"] = ", ".join(map(str, sem)) if isinstance(sem, list) else (str(sem) if sem else None)
    meta["git_commit"] = git_commit()
    if meta.get("last_synced_with_industry"):
        meta["last_synced_with_industry"] = str(meta["last_synced_with_industry"])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dump(meta, convert_alerts(body)), encoding="utf-8")


def passport_source(out: Path):
    pp = load_passport(ROOT)
    prog, cr = pp.get("program", {}), pp.get("credits", {})
    sem = {}
    for p in sorted((ROOT / "courses").glob("*/*/syllabus.md")):
        m, _ = split_frontmatter(p.read_text(encoding="utf-8"))
        sem[m.get("course_id")] = (m.get("semester"), m.get("assessment"))
    L = ["# Опис освітньо-професійної програми", "", "| Параметр | Значення |", "|---|---|"]
    for label, key in (("Заклад освіти", "institution"), ("Освіта", "education_level"), ("Ступінь", "degree"),
                       ("Рівень НРК", "nqf_level"), ("Галузь знань", "field_of_study"), ("Спеціальність", "specialty"),
                       ("Кваліфікація", "qualification"), ("Форма навчання", "study_form"), ("Мова", "language"),
                       ("Гарант ОП", "guarantor"), ("Атестація", "attestation")):
        if prog.get(key):
            L.append(f"| {label} | {prog[key]} |")
    L.append(f"| Обсяг програми | {cr.get('total')} кредитів ЄКТС (обов’язкові — {cr.get('mandatory')}, вибіркові — {cr.get('elective')}) |")
    L += ["", "## Інтегральна компетентність", "", pp.get("integral_competence", ""), ""]
    for title, key in (("Загальні компетентності", "general_competencies"), ("Спеціальні компетентності", "special_competencies"),
                       ("Програмні результати навчання", "program_learning_outcomes")):
        L += [f"## {title}", ""] + [f"- **{k}.** {v}" for k, v in (pp.get(key) or {}).items()] + [""]
    cycles = {"general": "Цикл загальної підготовки", "special": "Цикл спеціальної підготовки", "practice": "Практична підготовка",
              "attestation": "Атестація", "elective": "Вибіркові компоненти"}
    L += ["## Перелік освітніх компонентів", "", "| Код | Освітній компонент | ЄКТС | Семестр | Форма контролю |", "|---|---|--:|---|---|"]
    for cyc, name in cycles.items():
        items = [c for c in pp.get("components", []) if c.get("cycle") == cyc]
        if not items:
            continue
        L.append(f"| | **{name}** | **{sum(c['credits'] for c in items)}** | | |")
        for c in items:
            s, a = sem.get(c["id"], (None, None))
            s = ", ".join(map(str, s)) if isinstance(s, list) else (s or "—")
            L.append(f"| {c['id'].replace('OK-', 'ОК ').replace('VK-', 'ВК ')} | {c['title']} | {c['credits']} | {s} | {a or '—'} |")
    L.append(f"| | **Загальний обсяг** | **{cr.get('total')}** | | |")
    mp = ROOT / MATRIX
    if mp.exists():
        rows = list(csv.reader(mp.open(encoding="utf-8-sig", newline="")))
        head, data = rows[0], rows[1:]
        used = [r for r in data if "+" in r[2:]]
        L += ["", "## Матриця відповідності ПРН освітнім компонентам", "",
              "| ПРН | " + " | ".join(r[0].replace("OK-", "").replace("VK-", "В") for r in used) + " |",
              "|---|" + "--:|" * len(used)]
        for i, code in enumerate(head[2:]):
            L.append(f"| {code} | " + " | ".join("+" if r[2 + i] == "+" else "" for r in used) + " |")
    meta = {"title": prog.get("title"), "doc_kind": "ОСВІТНЬО-ПРОФЕСІЙНА ПРОГРАМА", "doc_subtitle": prog.get("degree"),
            "program": program_block(pp), "git_commit": git_commit()}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dump(meta, "\n".join(L) + "\n"), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", nargs="?")
    ap.add_argument("out", type=Path)
    ap.add_argument("--passport", action="store_true")
    a = ap.parse_args()
    if a.passport:
        passport_source(a.out)
    else:
        syllabus_source(Path(a.source), a.out)


if __name__ == "__main__":
    main()
