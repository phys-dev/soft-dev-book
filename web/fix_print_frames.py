#!/usr/bin/env python3
"""Исправляет пути к слайдам в сводной странице после mdbook build."""

import re
import sys
from pathlib import Path


# mdBook переносит iframe из глав в print.html с исходными путями.
# Сводная страница лежит рядом с каталогом slides, на который в главах
# ссылаются через ../ или ../../. Ссылки на внешние ресурсы не меняем.
FRAME = re.compile(
    r"""(<iframe\b[^>]*?\ssrc=["'])(?:\.\./)+(slides/lecture-\d+\.html)(?=[#?"'])"""
)


def fix_frames(path):
    html = path.read_text(encoding="utf-8")

    def rewrite(match):
        if not (path.parent / match[2]).is_file():
            raise FileNotFoundError(path.parent / match[2])
        return match[1] + match[2]

    result, count = FRAME.subn(rewrite, html)
    if count:
        path.write_text(result, encoding="utf-8")
    return count


if __name__ == "__main__":
    page = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("book/print.html")
    print(f"{page} — исправлено путей к слайдам {fix_frames(page)}")
