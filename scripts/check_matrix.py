#!/usr/bin/env python3
"""Перевірка цілісності освітньої програми.

Використання:
    python scripts/check_matrix.py [--strict] [--root ШЛЯХ]

Код виходу: 0 — помилок немає; 1 — є помилки (з --strict — також попередження).
"""
import argparse
import csv
import datetime
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("Потрібен PyYAML: pip install pyyaml")

REQUIRED = (
    "course_id", "title", "component_type", "cycle", "semester", "credits_ects",
    "hours", "assessment", "prerequisites", "program_learning_outcomes",
    "tech_stack", "last_synced_with_industry",
)
HOUR_PARTS = ("lectures", "practicals", "seminars", "labs", "self_study")
LIST_FIELDS = (
    "prerequisites", "corequisites", "postrequisites",
    "program_learning_outcomes", "competencies", "tech_stack",
)


class UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader, що вважає повторений ключ помилкою, а не мовчки перезаписує."""


def _unique_mapping(loader, node, deep=False):
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in seen:
            raise yaml.constructor.ConstructorError(
                None, None, f"повторений ключ {key!r}", key_node.start_mark)
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class Checker:
    def __init__(self, root):
        self.root = root
        self.errors = []
        self.warnings = []
        self.courses = {}
        self.paths = {}

    def err(self, where, msg):
        self.errors.append(f"{where}: {msg}")

    def warn(self, where, msg):
        self.warnings.append(f"{where}: {msg}")

    # --- завантаження -----------------------------------------------------
    def load_passport(self):
        name = "program_passport.yaml"
        try:
            text = (self.root / name).read_text(encoding="utf-8")
            data = yaml.load(text, Loader=UniqueKeyLoader)
            credits = data["credits"]
            for key in ("total", "mandatory", "elective"):
                if not is_int(credits[key]):
                    raise TypeError(f"credits.{key} має бути цілим числом")
            data["hours_per_credit"] * 1
            credits["by_cycle"].items()
            for comp in data["components"]:
                for key in ("id", "title", "cycle", "credits", "path"):
                    comp[key]
            for key in ("general_competencies", "special_competencies",
                        "program_learning_outcomes"):
                data[key].items()
            return data
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
            self.err(name, f"не читається: {exc}")
        except (KeyError, TypeError, AttributeError) as exc:
            self.err(name, f"неправильна структура: {exc!r}")
        return None

    def load_courses(self):
        files = []
        for group in ("mandatory", "elective"):
            base = self.root / "courses" / group
            for folder in sorted(base.iterdir()) if base.is_dir() else []:
                if not folder.is_dir():
                    continue
                path = folder / "syllabus.md"
                if path.is_file():
                    files.append(path)
                else:
                    self.err(folder.relative_to(self.root).as_posix(), "немає syllabus.md")
        for path in files:
            rel = path.relative_to(self.root).as_posix()
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError) as exc:
                self.err(rel, f"не читається: {exc}")
                continue
            if not lines or lines[0] != "---" or "---" not in lines[1:]:
                self.err(rel, "немає YAML-шапки між рядками ---")
                continue
            end = lines.index("---", 1)
            try:
                meta = yaml.load("\n".join(lines[1:end]), Loader=UniqueKeyLoader)
            except yaml.YAMLError as exc:
                self.err(rel, f"синтаксична помилка YAML: {exc}")
                continue
            if not isinstance(meta, dict):
                self.err(rel, "YAML-шапка має бути словником")
                continue
            if not "".join(lines[end + 1:]).strip():
                self.err(rel, "порожнє тіло силабуса")
            missing = [k for k in REQUIRED if k not in meta]
            if missing:
                self.err(rel, "немає полів: " + ", ".join(missing))
            cid = meta.get("course_id")
            if not isinstance(cid, str):
                self.err(rel, "course_id має бути рядком")
                continue
            if cid in self.courses:
                self.err(rel, f"повторний course_id {cid}")
                continue
            self.courses[cid] = meta
            self.paths[cid] = rel
            if not path.parent.name.startswith(cid.lower() + "-"):
                self.err(rel, f"назва папки не відповідає course_id {cid}")
            if meta.get("component_type") != path.parent.parent.name:
                self.err(rel, "component_type не відповідає папці")

    # --- перевірки --------------------------------------------------------
    def check_course(self, cid, meta, passport):
        rel = self.paths[cid]
        for field in LIST_FIELDS:
            value = meta.get(field, [])
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                self.err(rel, f"{field} має бути списком рядків")
                meta[field] = []
            elif len(value) != len(set(value)):
                self.err(rel, f"{field} містить повтори")
        credits = meta.get("credits_ects")
        if not is_int(credits) or credits <= 0:
            self.err(rel, "credits_ects має бути додатним цілим числом")
            credits = None
        hours = meta.get("hours")
        if not isinstance(hours, dict):
            self.err(rel, "hours має бути словником")
        else:
            bad = [k for k in ("total",) + HOUR_PARTS if k not in hours
                   or not (hours[k] is None or (is_int(hours[k]) and hours[k] >= 0))]
            if bad:
                self.err(rel, "hours: пропущені або нечислові поля " + ", ".join(bad))
            else:
                if credits and hours["total"] != credits * passport["hours_per_credit"]:
                    self.err(rel, f"hours.total {hours['total']} ≠ {credits} кр. × {passport['hours_per_credit']}")
                parts = [hours[k] for k in HOUR_PARTS]
                if None in parts:
                    self.warn(rel, "розподіл годин не заповнено")
                elif sum(parts) != hours["total"]:
                    self.err(rel, f"сума видів занять {sum(parts)} ≠ hours.total {hours['total']}")
        sem = meta.get("semester")
        sems = sem if isinstance(sem, list) else [sem]
        if sem is None:
            self.warn(rel, "семестр не визначено")
        elif not sems or not all(is_int(s) and 1 <= s <= 6 for s in sems):
            self.err(rel, f"неправильний semester: {sem!r}")
        if not meta.get("assessment"):
            self.warn(rel, "форму контролю не визначено")
        if type(meta.get("last_synced_with_industry")) is not datetime.date:
            self.err(rel, "last_synced_with_industry має бути датою РРРР-ММ-ДД")
        known = (set(passport["program_learning_outcomes"])
                 | set(passport["general_competencies"])
                 | set(passport["special_competencies"]) | {"ІК"})
        for code in meta.get("program_learning_outcomes", []) + meta.get("competencies", []):
            if code not in known:
                self.err(rel, f"{code} відсутній у паспорті")
        if not meta.get("program_learning_outcomes"):
            self.warn(rel, "немає жодного ПРН")
        for field in ("prerequisites", "corequisites", "postrequisites"):
            for ref in meta.get(field, []):
                if ref not in self.courses:
                    self.err(rel, f"{field}: невідомий компонент {ref}")
                elif ref == cid:
                    self.err(rel, f"{field}: посилання на себе")

    def first_last(self, cid):
        sem = self.courses[cid].get("semester")
        sems = [s for s in (sem if isinstance(sem, list) else [sem]) if is_int(s)]
        return (min(sems), max(sems)) if sems else None

    def check_prerequisites(self):
        for cid, meta in self.courses.items():
            own = self.first_last(cid)
            for ref in meta.get("prerequisites", []):
                other = self.first_last(ref) if ref in self.courses else None
                if own and other and other[1] >= own[0]:
                    self.warn(self.paths[cid], f"пререквізит {ref} (семестр {other[1]}) не передує семестру {own[0]}")
        state = {}

        def visit(node, trail):
            if state.get(node) == 2:
                return
            if state.get(node) == 1:
                self.err("пререквізити", "цикл " + " → ".join(trail[trail.index(node):] + [node]))
                return
            state[node] = 1
            for ref in self.courses[node].get("prerequisites", []):
                if ref in self.courses:
                    visit(ref, trail + [node])
            state[node] = 2

        for cid in self.courses:
            visit(cid, [])

    def check_passport(self, passport):
        name = "program_passport.yaml"
        comps = {}
        for comp in passport["components"]:
            if comp["id"] in comps:
                self.err(name, f"повторний компонент {comp['id']}")
            comps[comp["id"]] = comp
        for cid in sorted(set(comps) - set(self.courses)):
            self.err(name, f"{cid} не має придатного силабуса")
        for cid in sorted(set(self.courses) - set(comps)):
            self.err(self.paths[cid], f"{cid} відсутній у паспорті")
        for cid in set(comps) & set(self.courses):
            meta, comp = self.courses[cid], comps[cid]
            for mine, theirs in (("credits_ects", "credits"), ("title", "title"), ("cycle", "cycle")):
                if meta.get(mine) != comp[theirs]:
                    self.err(self.paths[cid], f"{mine} {meta.get(mine)!r} ≠ паспорт {comp[theirs]!r}")
            if self.paths[cid] != f"{comp['path']}/syllabus.md":
                self.err(name, f"{cid}: неправильний path {comp['path']}")
        declared = passport["credits"]
        sums = {}
        by_cycle = {}
        for meta in self.courses.values():
            value = meta.get("credits_ects")
            value = value if is_int(value) else 0
            sums[meta.get("component_type")] = sums.get(meta.get("component_type"), 0) + value
            by_cycle[meta.get("cycle")] = by_cycle.get(meta.get("cycle"), 0) + value
        total = sum(sums.values())
        for key, value in (("total", total), ("mandatory", sums.get("mandatory", 0)), ("elective", sums.get("elective", 0))):
            if declared[key] != value:
                self.err("кредити", f"{key}: сума силабусів {value} ≠ паспорт {declared[key]}")
        if by_cycle != declared["by_cycle"]:
            self.err("кредити", f"за циклами: силабуси {by_cycle} ≠ паспорт {declared['by_cycle']}")
        for issue in passport.get("open_issues") or []:
            self.warn(name, f"відкрите питання {issue.get('id')}: {issue.get('summary')}")
        return total

    def check_matrix(self, passport):
        name = "matrix_competencies.csv"
        outcomes = list(passport["program_learning_outcomes"])
        try:
            with open(self.root / name, encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.reader(fh))
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            self.err(name, f"не читається: {exc}")
            return
        if not rows or rows[0] != ["course_id", "title"] + outcomes:
            self.err(name, "заголовок не відповідає переліку ПРН паспорта")
            return
        seen, covered = set(), set()
        for num, row in enumerate(rows[1:], 2):
            where = f"{name}:{num}"
            if len(row) != len(rows[0]):
                self.err(where, f"колонок {len(row)}, очікувано {len(rows[0])}")
                continue
            cid, cells = row[0], row[2:]
            if any(c not in ("", "+") for c in cells):
                self.err(where, "у комірках дозволено лише «+» або порожньо")
            if cid in seen:
                self.err(where, f"повторний рядок {cid}")
            seen.add(cid)
            marked = {o for o, c in zip(outcomes, cells) if c == "+"}
            covered |= marked
            if cid not in self.courses:
                self.err(where, f"невідомий компонент {cid}")
                continue
            if row[1] != self.courses[cid].get("title"):
                self.err(where, f"{cid}: назва не збігається із силабусом")
            mine = set(self.courses[cid].get("program_learning_outcomes", []))
            if marked != mine:
                self.err(where, f"{cid}: матриця і силабус різняться у {sorted(marked ^ mine)}")
        for cid in sorted(set(self.courses) - seen):
            self.err(name, f"немає рядка {cid}")
        for code in outcomes:
            if code not in covered:
                self.err(name, f"{code} не забезпечено жодним компонентом")

    def run(self):
        passport = self.load_passport()
        self.load_courses()
        if passport is None:
            return None, None
        for cid, meta in self.courses.items():
            self.check_course(cid, meta, passport)
        self.check_prerequisites()
        total = self.check_passport(passport)
        self.check_matrix(passport)
        return passport, total


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Перевірка цілісності освітньої програми")
    parser.add_argument("--strict", action="store_true", help="вважати попередження помилками")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    checker = Checker(args.root.resolve())
    passport, total = checker.run()
    for item in checker.warnings:
        print("ПОПЕРЕДЖЕННЯ ", item)
    for item in checker.errors:
        print("ПОМИЛКА ", item)
    if passport:
        print(f"\nКомпонентів: {len(checker.courses)}; кредитів у силабусах: {total}; у паспорті: {passport['credits']['total']}")
    print(f"Помилок: {len(checker.errors)}; попереджень: {len(checker.warnings)}")
    return 1 if checker.errors or (args.strict and checker.warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
