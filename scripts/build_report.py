#!/usr/bin/env python3
"""CurInSync: HTML-звіт про зміни освітньої програми між перевірками.

Для кожного релізу pdf-N (і, за потреби, поточного стану) будує сторінку з:
  * підсумком: злиті PR, змінені дисципліни, помилки й попередження check_matrix (з дельтою);
  * змінами по дисциплінах: поля шапки (було → стало, захищені позначено), текст тем, файли labs/;
  * звітом агента curriculum-sync з опису PR (якщо доступний GitHub API);
  * таблицею всіх дисциплін і посиланнями на PDF.
Плюс index.html з історією всіх перевірок. Лише стандартна бібліотека + PyYAML; HTML самодостатній.

  python scripts/build_report.py --out build/report [--current-tag pdf-7] [--pdf-dir build/pdf]
"""
from __future__ import annotations

import argparse
import difflib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from curinsync_common import PASSPORT, Tree, split_frontmatter  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PROTECTED = {"course_id", "title", "component_type", "cycle", "semester", "credits_ects", "hours", "assessment",
             "prerequisites", "corequisites", "postrequisites", "program_learning_outcomes", "competencies"}
FIELD_NAMES = {
    "tech_stack": "Технології", "last_synced_with_industry": "Звірено з індустрією", "migration_status": "Статус міграції",
    "instructors": "Викладачі", "authors": "Укладачі", "sources": "Джерела міграції", "semester": "Семестр",
    "credits_ects": "Кредити ЄКТС", "hours": "Години", "assessment": "Форма контролю", "prerequisites": "Пререквізити",
    "corequisites": "Кореквізити", "postrequisites": "Постреквізити", "program_learning_outcomes": "ПРН",
    "competencies": "Компетентності", "title": "Назва", "cycle": "Цикл", "component_type": "Тип",
}


def git(*args: str, check: bool = True) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=check).stdout


def esc(x) -> str:
    return html.escape(str(x))


# ---------- дані ----------

def courses_at(ref: str | None) -> dict[str, dict]:
    tree, out = Tree(ROOT, ref), {}
    for rel in tree.syllabi():
        try:
            meta, body = split_frontmatter(tree.read(rel) or "")
        except Exception:
            continue
        cid = str(meta.get("course_id") or rel.split("/")[2][:5].upper())
        out[cid] = {"meta": meta, "body": body, "path": rel.rsplit("/", 1)[0]}
    return out


def program_title(ref: str | None) -> str:
    import yaml
    try:
        return (yaml.safe_load(Tree(ROOT, ref).read(PASSPORT) or "") or {}).get("program", {}).get("title", "Освітня програма")
    except Exception:
        return "Освітня програма"


def validate_at(ref: str | None) -> dict:
    """Запускає scripts/check_matrix.py ревізії ref (у тимчасовому worktree) і розбирає вивід."""
    tmp = None
    try:
        cwd = ROOT
        if ref is not None:
            tmp = tempfile.mkdtemp(prefix="curinsync-wt-")
            git("worktree", "add", "--detach", "-f", tmp, ref)
            cwd = Path(tmp)
        if not (cwd / "scripts/check_matrix.py").exists():
            return {"errors": [], "warnings": [], "summary": "немає scripts/check_matrix.py"}
        r = subprocess.run([sys.executable, "scripts/check_matrix.py"], cwd=cwd, capture_output=True, text=True)
        text = r.stdout + r.stderr
        errs = [l.split(None, 1)[1].strip() for l in text.splitlines() if l.startswith("ПОМИЛКА")]
        warns = [l.split(None, 1)[1].strip() for l in text.splitlines() if l.startswith("ПОПЕРЕДЖЕННЯ")]
        summ = next((l for l in text.splitlines() if l.startswith("Помилок:")), "")
        return {"errors": errs, "warnings": warns, "summary": summ}
    finally:
        if tmp:
            git("worktree", "remove", "--force", tmp, check=False)
            shutil.rmtree(tmp, ignore_errors=True)


def merged_prs(base: str | None, head: str) -> list[dict]:
    rng = f"{base}..{head}" if base else head
    out = []
    for block in git("log", "--first-parent", "--format=%H%x1f%s%x1f%b%x1f%cs%x1e", rng).split("\x1e"):
        parts = block.strip("\n").split("\x1f")
        if len(parts) < 4:
            continue
        sha, subj, body, day = parts
        m = re.match(r"Merge pull request #(\d+) from (\S+)", subj)
        if m:
            title = (body.strip().splitlines() or [m.group(2)])[0]
            out.append({"number": int(m.group(1)), "branch": m.group(2), "title": title, "date": day, "sha": sha})
        else:
            out.append({"number": None, "branch": "", "title": subj, "date": day, "sha": sha})
    return out


def pr_body(number: int) -> str | None:
    token, repo = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not (token and repo):
        return None
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    req = urllib.request.Request(f"{api}/repos/{repo}/pulls/{number}",
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r).get("body") or ""
    except Exception:
        return None


_ASSETS: dict[str, set[str]] = {}


def release_assets(tag: str) -> set[str]:
    """Назви файлів релізу tag (через GitHub API; без токена — порожньо)."""
    if tag in _ASSETS:
        return _ASSETS[tag]
    token, repo = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    names: set[str] = set()
    if token and repo:
        api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
        req = urllib.request.Request(f"{api}/repos/{repo}/releases/tags/{tag}",
                                     headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                names = {a["name"] for a in json.load(r).get("assets", [])}
        except Exception:
            pass
    _ASSETS[tag] = names
    return names


def md_to_html(md: str) -> str:
    md = re.sub(r"<!--.*?-->", "", md, flags=re.S)
    md = re.sub(r"^_Requested by .*$", "", md, flags=re.M)          # службові рядки атрибуції
    md = re.split(r"\n🤖 Generated with|\n---\n_Generated by", md)[0]
    if shutil.which("pandoc"):
        r = subprocess.run(["pandoc", "-f", "gfm", "-t", "html", "--wrap=none"], input=md, capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout
    return f"<pre class='md'>{esc(md)}</pre>"


def changed_files(base: str | None, head: str) -> list[str]:
    if not base:
        return []
    return [l for l in git("diff", "--name-only", base, head).splitlines() if l]


# ---------- рендер ----------

def fmt_val(v) -> str:
    if v is None:
        return "<span class='muted'>—</span>"
    if isinstance(v, dict):
        return ", ".join(f"{esc(k)}: {esc(x)}" for k, x in v.items())
    if isinstance(v, list):
        return ", ".join(esc(x) for x in v) or "<span class='muted'>порожньо</span>"
    return esc(v)


def field_change(k: str, old, new) -> str:
    name = FIELD_NAMES.get(k, k)
    lock = "<span class='lock' title='Захищене поле: змінюється лише за рішенням гаранта'>захищене</span>" if k in PROTECTED else ""
    if isinstance(old, list) and isinstance(new, list) and all(not isinstance(x, (dict, list)) for x in old + new):
        o, n = [str(x) for x in old], [str(x) for x in new]
        chips = [f"<span class='chip del'>{esc(x)}</span>" for x in o if x not in n]
        chips += [f"<span class='chip add'>{esc(x)}</span>" for x in n if x not in o]
        same = [f"<span class='chip'>{esc(x)}</span>" for x in n if x in o]
        return f"<tr><th>{esc(name)} {lock}</th><td>{''.join(chips)}<details><summary>без змін: {len(same)}</summary>{''.join(same)}</details></td></tr>"
    return f"<tr><th>{esc(name)} {lock}</th><td><span class='old'>{fmt_val(old)}</span> → <span class='new'>{fmt_val(new)}</span></td></tr>"


def paras(body: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]


def word_diff(a: str, b: str) -> str:
    aw, bw = re.split(r"(\s+)", a), re.split(r"(\s+)", b)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, aw, bw, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(esc("".join(aw[i1:i2])))
        else:
            if i2 > i1:
                out.append(f"<del>{esc(''.join(aw[i1:i2]))}</del>")
            if j2 > j1:
                out.append(f"<ins>{esc(''.join(bw[j1:j2]))}</ins>")
    return "".join(out)


def body_diff(old: str, new: str) -> tuple[str, int]:
    a, b = paras(old), paras(new)
    rows, n = [], 0
    heading = ""
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for p in a[i1:i2]:
                if p.startswith("#"):
                    heading = p.lstrip("# ")
            continue
        n += 1
        ctx = f"<div class='ctx'>{esc(heading)}</div>" if heading else ""
        if op == "replace" and i2 - i1 == j2 - j1:
            for x, y in zip(a[i1:i2], b[j1:j2]):
                rows.append(f"<div class='para'>{ctx}{word_diff(x, y)}</div>")
        else:
            seg = "".join(f"<del class='blk'>{esc(x)}</del>" for x in a[i1:i2])
            seg += "".join(f"<ins class='blk'>{esc(y)}</ins>" for y in b[j1:j2])
            rows.append(f"<div class='para'>{ctx}{seg}</div>")
        for p in b[j1:j2]:
            if p.startswith("#"):
                heading = p.lstrip("# ")
    return "".join(rows), n


CSS = """
:root{--bg:#f7f7f5;--card:#fff;--ink:#1f2328;--muted:#6b7075;--line:#e3e3df;--acc:#2456a6;--add:#e6f4ea;--addi:#1a7f37;--del:#fdecec;--deli:#b42318;--warn:#9a6700;--warnbg:#fff8e1}
@media (prefers-color-scheme:dark){:root{--bg:#15171a;--card:#1d2024;--ink:#e6e6e3;--muted:#9aa0a6;--line:#2e3237;--acc:#7aa7ff;--add:#173b24;--addi:#6fdd8b;--del:#4a1d1d;--deli:#ff9b94;--warn:#e3b341;--warnbg:#3a2f12}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:24px 16px 64px}a{color:var(--acc)}h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:32px 0 12px}h3{font-size:16px;margin:0}
.muted{color:var(--muted)}.sub{color:var(--muted);margin-bottom:20px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}.card b{display:block;font-size:26px}.card span{color:var(--muted);font-size:13px}
.delta{font-size:13px;margin-left:6px}.good{color:var(--addi)}.bad{color:var(--deli)}
.box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-bottom:14px;overflow-x:auto}
table{border-collapse:collapse;width:100%}th,td{text-align:left;vertical-align:top;padding:7px 8px;border-bottom:1px solid var(--line)}th{font-weight:600;white-space:nowrap}
.fields th{width:210px}.chip{display:inline-block;padding:1px 8px;margin:2px 4px 2px 0;border-radius:999px;border:1px solid var(--line);font-size:13px}
.chip.add{background:var(--add);color:var(--addi);border-color:transparent}.chip.del{background:var(--del);color:var(--deli);border-color:transparent;text-decoration:line-through}
.old{background:var(--del);color:var(--deli);padding:0 4px;border-radius:4px}.new{background:var(--add);color:var(--addi);padding:0 4px;border-radius:4px}
.lock{font-size:11px;font-weight:600;color:var(--warn);background:var(--warnbg);padding:1px 6px;border-radius:4px;margin-left:4px}
ins{background:var(--add);color:var(--addi);text-decoration:none}del{background:var(--del);color:var(--deli)}ins.blk,del.blk{display:block;padding:4px 6px;margin:4px 0;border-radius:4px}
.para{padding:8px 0;border-top:1px dashed var(--line)}.para:first-child{border-top:0}.ctx{font-size:12px;color:var(--muted);margin-bottom:2px}
details summary{cursor:pointer;color:var(--muted);font-size:13px;margin-top:4px}
.tag{display:inline-block;font-size:12px;padding:1px 7px;border-radius:4px;background:var(--line)}
.warn li{margin:3px 0}.md table{width:auto}.md th,.md td{border:1px solid var(--line)}
nav{display:flex;gap:16px;flex-wrap:wrap;margin:6px 0 4px;font-size:14px}
@media (max-width:640px){.fields th{width:auto;white-space:normal}th,td{padding:6px 4px}}
"""


def page(title: str, inner: str) -> str:
    return (f"<!doctype html><html lang='uk'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)}</title><style>{CSS}</style></head><body><div class='wrap'>{inner}</div></body></html>")


def delta(cur: int, prev: int | None, lower_is_better=True) -> str:
    if prev is None or cur == prev:
        return ""
    d = cur - prev
    good = (d < 0) == lower_is_better
    return f"<span class='delta {'good' if good else 'bad'}'>{'+' if d > 0 else ''}{d}</span>"


def build_one(label: str, base: str | None, head: str | None, repo_url: str, release_url: str | None, pdfs: dict[str, str]) -> tuple[str, dict]:
    head_ref = head or "HEAD"
    old, new = (courses_at(base) if base else {}), courses_at(head)
    v_new, v_old = validate_at(head), (validate_at(base) if base else None)
    prs = merged_prs(base, head_ref)
    files = changed_files(base, head_ref)
    title = program_title(head)
    day = git("log", "-1", "--format=%cs", head_ref).strip() or date.today().isoformat()

    # зміни по дисциплінах
    blocks, changed_ids = [], []
    for cid in sorted(new, key=lambda c: (c[:2], int(re.sub(r"\D", "", c) or 0))):
        c = new[cid]
        o = old.get(cid)
        lab_files = [f for f in files if f.startswith(c["path"] + "/") and not f.endswith("syllabus.md")]
        if base is None or (o and o["meta"] == c["meta"] and o["body"] == c["body"] and not lab_files):
            continue
        if o is None:
            blocks.append(f"<div class='box'><h3>{esc(cid)} {esc(c['meta'].get('title',''))} <span class='tag'>нова</span></h3></div>")
            changed_ids.append(cid)
            continue
        rows = "".join(field_change(k, o["meta"].get(k), c["meta"].get(k))
                       for k in list(dict.fromkeys([*o["meta"], *c["meta"]])) if o["meta"].get(k) != c["meta"].get(k))
        bd, nbd = body_diff(o["body"], c["body"])
        labs = "".join(f"<li><code>{esc(f[len(c['path'])+1:])}</code></li>" for f in lab_files)
        prot = any(k in PROTECTED for k in c["meta"] if o["meta"].get(k) != c["meta"].get(k))
        badge = "<span class='lock'>змінено структуру</span>" if prot else ""
        inner = f"<h3>{esc(cid)} · {esc(c['meta'].get('title',''))} {badge}</h3>"
        inner += f"<p class='muted'>семестр {esc(c['meta'].get('semester') or '—')} · {esc(c['meta'].get('credits_ects') or '—')} кредитів"
        if c["meta"].get("instructors"):
            inner += " · " + esc(", ".join(map(str, c["meta"]["instructors"])))
        inner += f" · <a href='{repo_url}/blob/{head_ref if head else 'main'}/{c['path']}/syllabus.md'>силабус</a></p>"
        if rows:
            inner += f"<table class='fields'>{rows}</table>"
        if nbd:
            inner += f"<details open><summary>Зміни в тексті: {nbd}</summary>{bd}</details>"
        if labs:
            inner += f"<details open><summary>Лабораторні та тести: {len(lab_files)} файл(и)</summary><ul>{labs}</ul></details>"
        blocks.append(f"<div class='box'>{inner}</div>")
        changed_ids.append(cid)

    # звіти агента
    agent = ""
    for p in prs:
        if p["number"] and p["branch"].split("/", 1)[-1].startswith("ai-sync/"):
            body = pr_body(p["number"])
            link = f"{repo_url}/pull/{p['number']}"
            agent += f"<div class='box'><h3><a href='{link}'>PR #{p['number']}</a> · {esc(p['title'])}</h3>"
            agent += f"<div class='md'>{md_to_html(body)}</div>" if body else f"<p class='muted'>Звіт агента — в описі <a href='{link}'>PR #{p['number']}</a>.</p>"
            agent += "</div>"

    n_err, n_warn = len(v_new["errors"]), len(v_new["warnings"])
    p_err = len(v_old["errors"]) if v_old else None
    p_warn = len(v_old["warnings"]) if v_old else None
    credits = sum(int(c["meta"].get("credits_ects") or 0) for c in new.values())

    h = f"<nav><a href='index.html'>← Усі перевірки</a>"
    if release_url:
        h += f"<a href='{release_url}'>PDF цього релізу</a>"
    h += f"<a href='{repo_url}'>Репозиторій</a></nav>"
    h += f"<h1>{esc(title)}</h1><div class='sub'>Перевірка {esc(label)} · {esc(day)}"
    h += f" · зміни з {esc(base)}</div>" if base else " · початковий стан</div>"
    h += "<div class='cards'>"
    h += f"<div class='card'><b>{len(changed_ids)}</b><span>дисциплін змінено</span></div>"
    h += f"<div class='card'><b>{len([p for p in prs if p['number']])}</b><span>PR злито</span></div>"
    h += f"<div class='card'><b>{n_err}{delta(n_err, p_err)}</b><span>помилок перевірки</span></div>"
    h += f"<div class='card'><b>{n_warn}{delta(n_warn, p_warn)}</b><span>попереджень</span></div>"
    h += f"<div class='card'><b>{credits}</b><span>кредитів ЄКТС у силабусах</span></div></div>"

    if prs:
        h += "<h2>Злиті зміни</h2><div class='box'><table>"
        for p in prs:
            num = f"<a href='{repo_url}/pull/{p['number']}'>#{p['number']}</a>" if p["number"] else f"<code>{p['sha'][:7]}</code>"
            kind = "<span class='tag'>агент</span> " if "ai-sync/" in p["branch"] else ""
            prot = " <span class='lock'>структура</span>" if "[ALLOW-STRUCTURE-CHANGE]" in p["title"] else ""
            h += f"<tr><td>{esc(p['date'])}</td><td>{num}</td><td>{kind}{esc(p['title'])}{prot}</td></tr>"
        h += "</table></div>"
    if agent:
        h += f"<h2>Звіт агента синхронізації</h2>{agent}"
    if base:
        h += "<h2>Зміни по дисциплінах</h2>" + ("".join(blocks) or "<div class='box muted'>Зміст дисциплін не змінювався.</div>")
        other = [f for f in files if not f.startswith("courses/")]
        if other:
            h += "<details class='box'><summary>Інші змінені файли: " + str(len(other)) + "</summary><ul>" + "".join(f"<li><code>{esc(f)}</code></li>" for f in other) + "</ul></details>"

    h += "<h2>Результати перевірки</h2><div class='box'>"
    h += f"<p>{esc(v_new['summary'])}</p>"
    if v_new["errors"]:
        h += "<p><b>Помилки</b></p><ul class='warn'>" + "".join(f"<li>{esc(e)}</li>" for e in v_new["errors"]) + "</ul>"
    if v_old:
        gone = [w for w in v_old["warnings"] if w not in v_new["warnings"]]
        came = [w for w in v_new["warnings"] if w not in v_old["warnings"]]
        if gone:
            h += f"<details open><summary class='good'>Усунено попереджень: {len(gone)}</summary><ul class='warn'>" + "".join(f"<li><del>{esc(w)}</del></li>" for w in gone) + "</ul></details>"
        if came:
            h += f"<details open><summary class='bad'>Нові попередження: {len(came)}</summary><ul class='warn'>" + "".join(f"<li>{esc(w)}</li>" for w in came) + "</ul></details>"
    h += f"<details><summary>Усі попередження: {n_warn}</summary><ul class='warn'>" + "".join(f"<li>{esc(w)}</li>" for w in v_new["warnings"]) + "</ul></details></div>"

    h += "<h2>Усі дисципліни</h2><div class='box'><table><tr><th>ID</th><th>Назва</th><th>Сем.</th><th>Кред.</th><th>Контроль</th><th>Звірено</th><th>PDF</th></tr>"
    for cid in sorted(new, key=lambda c: (c[:2], int(re.sub(r"\D", "", c) or 0))):
        m = new[cid]["meta"]
        slug = new[cid]["path"].rsplit("/", 1)[-1]
        pdf = f"{slug}.pdf"
        pdf_cell = f"<a href='{repo_url}/releases/download/{pdfs[pdf]}/{pdf}'>PDF</a>" if pdf in pdfs else ""
        mark = " <span class='tag'>змінено</span>" if cid in changed_ids else ""
        h += (f"<tr><td>{esc(cid)}</td><td>{esc(m.get('title',''))}{mark}</td><td>{esc(m.get('semester') or '—')}</td>"
              f"<td>{esc(m.get('credits_ects') or '—')}</td><td>{esc(m.get('assessment') or '—')}</td>"
              f"<td>{esc(m.get('last_synced_with_industry') or '—')}</td><td>{pdf_cell}</td></tr>")
    h += "</table></div><p class='muted'>Згенеровано CurInSync.</p>"
    stats = {"label": label, "date": day, "base": base, "changed": len(changed_ids), "prs": len([p for p in prs if p["number"]]),
             "errors": n_err, "warnings": n_warn, "warnings_delta": (n_warn - p_warn) if p_warn is not None else None,
             "changed_ids": changed_ids, "agent": bool(agent)}
    return page(f"{title} — перевірка {label}", h), stats


def index_page(title: str, items: list[dict], repo_url: str) -> str:
    h = f"<nav><a href='{repo_url}'>Репозиторій</a><a href='{repo_url}/releases'>Усі PDF</a></nav>"
    h += f"<h1>{esc(title)}</h1><div class='sub'>Історія перевірок CurInSync</div><div class='box'><table>"
    h += "<tr><th>Перевірка</th><th>Дата</th><th>Змінено дисциплін</th><th>PR</th><th>Помилки</th><th>Попередження</th><th></th></tr>"
    for s in items:
        d = s["warnings_delta"]
        dd = f" <span class='delta {'good' if d < 0 else 'bad'}'>{'+' if d > 0 else ''}{d}</span>" if d else ""
        ag = " <span class='tag'>агент</span>" if s["agent"] else ""
        ids = ", ".join(s["changed_ids"][:8]) + ("…" if len(s["changed_ids"]) > 8 else "")
        h += (f"<tr><td><a href='{esc(s['file'])}'>{esc(s['label'])}</a>{ag}</td><td>{esc(s['date'])}</td>"
              f"<td>{s['changed']} <span class='muted'>{esc(ids)}</span></td><td>{s['prs']}</td><td>{s['errors']}</td><td>{s['warnings']}{dd}</td>"
              f"<td><a href='{esc(s['file'])}'>звіт →</a></td></tr>")
    h += "</table></div>"
    return page(f"{title} — історія перевірок", h)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="build/report")
    ap.add_argument("--current-tag", help="тег релізу, що створюється зараз (напр. pdf-7); звіт будується для HEAD")
    ap.add_argument("--pdf-dir", default="build/pdf", help="PDF поточного релізу (для посилань)")
    ap.add_argument("--repo-url", default=None)
    args = ap.parse_args()

    repo = os.environ.get("GITHUB_REPOSITORY")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo_url = args.repo_url or (f"{server}/{repo}" if repo else ".")
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    tags = [t for t in git("tag", "-l", "pdf-*").split() if re.fullmatch(r"pdf-\d+", t)]
    tags.sort(key=lambda t: int(t.split("-")[1]))
    if args.current_tag and args.current_tag in tags:
        tags.remove(args.current_tag)
    points: list[tuple[str, str | None]] = [(t, t) for t in tags]
    if args.current_tag:
        points.append((args.current_tag, None))

    pdf_dir = ROOT / args.pdf_dir
    current_pdfs = {p.name for p in pdf_dir.glob("*.pdf")} if pdf_dir.is_dir() else set()
    items, prev = [], None
    latest_pdf: dict[str, str] = {}  # файл PDF -> останній реліз, де він є (релізи містять лише змінені PDF)
    for label, ref in points:
        rel_url = f"{repo_url}/releases/tag/{label}"
        for name in (current_pdfs if ref is None else release_assets(label)):
            if name.endswith(".pdf"):
                latest_pdf[name] = label
        doc, stats = build_one(label, prev, ref, repo_url, rel_url, dict(latest_pdf))
        name = f"{label}.html"
        (out / name).write_text(doc, encoding="utf-8")
        stats["file"] = name
        items.append(stats)
        prev = ref or "HEAD"
        print(f"  + {args.out}/{name}: змінено {stats['changed']}, попереджень {stats['warnings']}")
    if not items:
        doc, stats = build_one("поточний стан", None, None, repo_url, None, {})
        (out / "current.html").write_text(doc, encoding="utf-8")
        stats["file"] = "current.html"
        items.append(stats)
    items.reverse()
    (out / "index.html").write_text(index_page(program_title(None), items, repo_url), encoding="utf-8")
    (out / "latest.html").write_text((out / items[0]["file"]).read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Готово: {args.out}/index.html ({len(items)} перевірок)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
