#!/usr/bin/env python3
"""Перенесення навчального плану (.xlsx, розділ «ІІІ. План навчального процесу») у CSV
і звірка з шапками силабусів.

    pip install openpyxl pyyaml
    python scripts/import_curriculum.py "raw_docs/КН_2_фмб 2026-2027 н.р. _ ОНС.xlsx" \
        --out curriculum/pzso-kurs-2.csv --course 2 --trajectory ПЗСО
    python scripts/import_curriculum.py curriculum/pzso-kurs-2.csv --compare

CSV (UTF-8 з BOM, як matrix_competencies.csv) містить лише дані плану; захищені поля
силабусів скрипт не змінює. `--compare` друкує розбіжності план ↔ силабус: їх вирішує гарант.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ["trajectory", "course", "section", "cycle", "no", "department", "title", "course_id",
          "exam_semesters", "credit_semesters", "semester", "assessment", "credits", "total",
          "lectures", "labs", "practicals", "seminars", "individual", "self_study", "weekly_hours"]
# Розділи плану загальної середньої освіти (БСО): не є компонентами ОП
ZSO_CYCLES = {"Базові предмети", "Вибірково-обов`язкові предмети"}
ZSO_SECTIONS = {"Додаткові години"}
HOURS = ["total", "lectures", "labs", "practicals", "seminars", "self_study"]


def norm(text: str) -> str:
    text = (text or "").lower().replace("`", "’").replace("'", "’").replace("проєкт", "проект")
    return re.sub(r"[^\w’]+", " ", text).strip()


def load_syllabi() -> dict[str, dict]:
    import yaml
    out = {}
    for path in sorted(ROOT.glob("courses/*/*/syllabus.md")):
        head = path.read_text(encoding="utf-8").split("---", 2)[1]
        data = yaml.safe_load(head)
        data["_path"] = path.relative_to(ROOT).as_posix()
        out[data["course_id"]] = data
    return out


def match_course(title: str, syllabi: dict[str, dict]) -> str:
    key = norm(title)
    for cid, data in syllabi.items():
        name = norm(data["title"])
        if key == name or (len(key) > 12 and (name.startswith(key) or key.startswith(name))):
            return cid
    return ""


def num(value) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else f"{value:.2f}"
    return str(value).strip()


def parse_xlsx(path: Path, course: int, trajectory: str) -> list[dict]:
    import openpyxl
    ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    hdr = next(i for i, r in enumerate(rows) if any(str(v or "").startswith("Назва дисципліни") for v in r))
    col = {}
    for r in rows[hdr:hdr + 3]:
        for j, v in enumerate(r):
            s = str(v or "").strip()
            col.setdefault({"Назва дисципліни": "title", "Код кафедри": "department", "екзамени": "exam",
                            "ПМК (заліки)": "credit", "Кредитів": "credits", "Разом": "total",
                            "Лекції": "lectures", "Лабораторні": "labs", "Практичні": "practicals",
                            "Семінари": "seminars", "Індивідуальні": "individual",
                            "СРС в т.ч. екзамен": "self_study", "№ п/п": "no"}.get(s, s), j)
    sem_cols = {}
    for j, v in enumerate(rows[hdr + 2]):
        if j >= col["self_study"] + 1 and str(v or "").strip().isdigit():
            sem_cols[int(str(v).strip())] = j
    result, section, cycle = [], "", ""
    for r in rows[hdr + 3:]:
        title = str(r[col["title"]] or "").strip()
        no = num(r[col["no"]])
        if title.startswith("Кількість годин навчальних"):
            break
        if not no.isdigit():
            if no:
                section = re.sub(r"^\d+\.\s*", "", no)
            if title:
                cycle = re.sub(r"^\d+\.\s*", "", title)
            continue
        exam, credit = num(r[col["exam"]]), num(r[col["credit"]])
        weekly = {s: num(r[j]) for s, j in sem_cols.items() if num(r[j])}
        sems = sorted({int(x) for x in re.split(r"[,;\s]+", f"{exam},{credit}") if x.isdigit()})
        hours = {k: num(r[col[k]]) or "0" for k in HOURS}
        if hours["self_study"] == "0" and hours["total"]:
            aud = sum(float(hours[k]) for k in HOURS[1:5]) + float(num(r[col["individual"]]) or 0)
            hours["self_study"] = num(float(hours["total"]) - aud)
        result.append({
            "trajectory": trajectory, "course": course, "section": section, "cycle": cycle, "no": no,
            "department": num(r[col["department"]]), "title": title, "course_id": "",
            "exam_semesters": exam, "credit_semesters": credit,
            "semester": ",".join(map(str, sems)),
            "assessment": "Іспит" if exam and not credit else ("Залік" if credit and not exam else "Іспит/Залік"),
            "credits": num(r[col["credits"]]), **hours, "individual": num(r[col["individual"]]) or "0",
            "weekly_hours": ";".join(f"{s}:{h}" for s, h in weekly.items()),
        })
    return result


def compare(rows: list[dict], syllabi: dict[str, dict]) -> int:
    issues = 0
    for row in rows:
        cid = row["course_id"]
        if not cid:
            if row["cycle"] in ZSO_CYCLES or row["section"] in ZSO_SECTIONS:
                continue  # загальна середня освіта, поза 180 кредитами
            print(f"[{row['title']}] немає відповідного компонента в courses/")
            issues += 1
            continue
        d = syllabi[cid]
        plan_sem = row["semester"]
        if row["trajectory"] == "БСО":
            plan_sem = ",".join(str(int(s) - 2) for s in plan_sem.split(",") if s)
        sem = d["semester"]
        sem = ",".join(map(str, sem)) if isinstance(sem, list) else ("" if sem is None else str(sem))
        diffs = []
        parts = set(sem.split(","))
        if len(parts) > 1 and set(plan_sem.split(",")) < parts:
            continue  # компонент на кілька семестрів: план курсу містить лише його частину
        if sem != plan_sem:
            diffs.append(f"semester {sem or 'null'} → {plan_sem}")
        if num(d["credits_ects"]) != row["credits"]:
            diffs.append(f"credits_ects {d['credits_ects']} → {row['credits']}")
        if d["assessment"].split("/")[0] != row["assessment"].split("/")[0]:
            diffs.append(f"assessment {d['assessment']} → {row['assessment']}")
        cur = {k: d["hours"].get(k) for k in HOURS}
        new = {k: int(float(row[k])) for k in HOURS}
        if cur != new:
            fmt = lambda h: "/".join("null" if h[k] is None else str(h[k]) for k in HOURS)
            diffs.append(f"hours {fmt(cur)} → {fmt(new)}")
        if diffs:
            issues += 1
            print(f"{cid} {d['title']}: " + "; ".join(diffs))
    print(f"Розбіжностей: {issues}")
    return issues


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("source", type=Path, help=".xlsx навчального плану або вже створений .csv")
    ap.add_argument("--out", type=Path, help="куди записати CSV")
    ap.add_argument("--course", type=int, default=0, help="курс, який містить план")
    ap.add_argument("--trajectory", default="ПЗСО", choices=["ПЗСО", "БСО"])
    ap.add_argument("--compare", action="store_true", help="звірити з силабусами")
    args = ap.parse_args()
    syllabi = load_syllabi()
    if args.source.suffix.lower() == ".csv":
        with args.source.open(encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
    else:
        rows = parse_xlsx(args.source, args.course, args.trajectory)
        for row in rows:
            if row["cycle"] not in ZSO_CYCLES and row["section"] not in ZSO_SECTIONS:
                row["course_id"] = match_course(row["title"], syllabi)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"{args.out}: {len(rows)} рядків")
    if args.compare:
        compare(rows, syllabi)
    return 0


if __name__ == "__main__":
    sys.exit(main())
