#!/usr/bin/env bash
# CurInSync: генерація офіційних PDF (Pandoc → Typst) із syllabus.md та program_passport.yaml.
#
#   scripts/build_pdf.sh                  # усі РПНД + паспорт ОП
#   scripts/build_pdf.sh --changed REF    # лише змінені відносно git-ревізії REF (+ паспорт, якщо змінено)
#   scripts/build_pdf.sh PATH/syllabus.md # окремі файли
#
# Потрібні: pandoc ≥ 3.1, typst ≥ 0.12, python3 + PyYAML. Результат — у build/pdf/.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OUT_DIR:-$ROOT/build/pdf}"
TEMPLATE="$ROOT/templates/puet_rpnd_template.typ"
WORK="$ROOT/build/typ"
mkdir -p "$OUT" "$WORK"

command -v pandoc >/dev/null || { echo "Помилка: pandoc не встановлено" >&2; exit 2; }
command -v typst  >/dev/null || { echo "Помилка: typst не встановлено" >&2; exit 2; }

files=()
build_passport=0
if [[ "${1:-}" == "--changed" ]]; then
  base="${2:?потрібна git-ревізія}"
  while IFS= read -r f; do
    case "$f" in
      courses/*/*/syllabus.md) [[ -f "$ROOT/$f" ]] && files+=("$ROOT/$f") ;;
      program_passport.yaml|matrix_competencies.csv) build_passport=1 ;;
      templates/*|scripts/render_pdf_source.py) mapfile -t files < <(ls "$ROOT"/courses/*/*/syllabus.md); build_passport=1 ;;
    esac
  done < <(git -C "$ROOT" diff --name-only "$base" HEAD)
elif [[ $# -gt 0 ]]; then
  for f in "$@"; do files+=("$(cd "$(dirname "$f")" && pwd)/$(basename "$f")"); done
else
  mapfile -t files < <(ls "$ROOT"/courses/*/*/syllabus.md)
  build_passport=1
fi

render() {  # $1 — підготовлений markdown, $2 — ім'я PDF, $3 — каталог ресурсів
  local md="$1" name="$2" res="$3" typ="$WORK/$2.typ"
  pandoc "$md" --from markdown-citations+yaml_metadata_block --to typst --wrap=none --columns=80 \
    --template "$TEMPLATE" --resource-path "$res" -o "$typ" || return 1
  typst compile --root "$ROOT" "$typ" "$OUT/$name.pdf" || return 1
  echo "  ✓ $OUT/$name.pdf"
}

echo "Генерація PDF…"
fail=0
for md in "${files[@]}"; do
  [[ -f "$md" ]] || continue
  name="$(basename "$(dirname "$md")")"
  python3 "$ROOT/scripts/render_pdf_source.py" "$md" "$WORK/$name.md" || { fail=1; continue; }
  render "$WORK/$name.md" "$name" "$(dirname "$md")" || { echo "  ✗ $md" >&2; fail=1; }
done
if [[ $build_passport -eq 1 ]]; then
  python3 "$ROOT/scripts/render_pdf_source.py" --passport "$WORK/00-program-passport.md"
  render "$WORK/00-program-passport.md" "00-program-passport" "$ROOT" || fail=1
fi
exit $fail
