#!/usr/bin/env bash
# Собирает оригинал-макет пособия: А4 (60x84 1/8), требования ИПЦ НГУ.
set -euo pipefail
cd "$(dirname "$0")/.."

TITLE="Разработка и применение программного обеспечения в физических исследованиях"
AUTHOR="В. В. Федоров"

echo "==> подготовка markdown"
python3 print/prepare.py

abstract=$(python3 -c "import sys; sys.path.insert(0,'print'); from prepare import VOLUMES; print(VOLUMES[None]['abstract'])")

echo "==> вёрстка PDF"
# При чистой сборке оглавление появляется на втором проходе.
# Сверяем метки с предыдущим проходом до окончательной нумерации.
( cd print/build && pandoc book.md \
    --from=markdown-yaml_metadata_block+pipe_tables+backtick_code_blocks+tex_math_dollars+raw_tex+autolink_bare_uris+lists_without_preceding_blankline \
    --to=latex \
    --template=../template.tex \
    --top-level-division=chapter \
    --toc --toc-depth=2 \
    --number-sections \
    --syntax-highlighting=tango \
    --resource-path=.:img \
    --metadata title="$TITLE" \
    --metadata author="$AUTHOR" \
    --metadata lang=ru \
    --metadata abstract="$abstract" \
    -o book.tex )

# Сохраняем предыдущий готовый макет до успешного окончания всех проходов.
(
  cd print/build
  render_pass() {
    local log="xelatex-$1.log"
    if ! xelatex -interaction=nonstopmode -halt-on-error -file-line-error \
        book.tex >"$log" 2>&1; then
      echo "Ошибка XeLaTeX, проход $1. Журнал в print/build/$log" >&2
      tail -n 25 "$log" >&2
      exit 1
    fi
  }

  render_pass 1
  for pass in 2 3 4 5 6; do
    # На каждом проходе используем указатель с последними номерами.
    if [[ $pass = 2 ]] || ! cmp -s book.idx previous.idx; then
      if ! texindy -L russian -C utf8 -M ../ruindex.xdy \
          -o book.ind book.idx >"texindy-$pass.log" 2>&1; then
        echo "Не удалось собрать указатель. Журнал в print/build/texindy-$pass.log" >&2
        tail -n 25 "texindy-$pass.log" >&2
        exit 1
      fi
    fi
    for ext in aux idx toc out; do
      cp "book.$ext" "previous.$ext"
    done
    render_pass "$pass"
    if cmp -s book.aux previous.aux && cmp -s book.idx previous.idx &&
        cmp -s book.toc previous.toc && cmp -s book.out previous.out; then
      break
    fi
    if [[ $pass = 6 ]]; then
      echo "Не удалось согласовать оглавление, ссылки и указатель за $pass проходов." >&2
      exit 1
    fi
  done
  if grep -Eq 'There were undefined references|Missing character:' book.log; then
    echo "В макете есть пустые ссылки или пропущенные символы. См. print/build/book.log" >&2
    exit 1
  fi

  pages=$(sed -nE 's/^Output written on .*\(([0-9]+) pages?.*/\1/p' book.log | tail -1)
  if [[ ! -s book.pdf || ! -s book.ind || ! "$pages" =~ ^[1-9][0-9]*$ ]]; then
    echo "Ошибка сборки PDF или предметного указателя. Проверьте print/build/book.log" >&2
    exit 1
  fi
  if (( pages % 2 )); then
    echo "В макете $pages страниц. Проверьте положение выпускных данных." >&2
    exit 1
  fi
  idx=$(grep -c '\\indexentry' book.idx)
  mv -f book.pdf "Разработка и применение ПО в физических исследованиях.pdf"
  echo "    готово: $pages стр., меток указателя: $idx"
  # Формат 60×84 1/8. Учётно-издательский объём определяют отдельно.
  python3 - "$pages" <<'PY'
import sys
p = int(sys.argv[1])
print(f"    {p/8:g} физ. печ. л., {p/8*0.93:.1f} усл. печ. л.")
PY
)
