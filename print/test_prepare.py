"""Проверки вёрстки. Запуск из корня проекта через python3 -m unittest discover -s print."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import prepare


class PrepareTest(unittest.TestCase):
    def test_shell_pid_does_not_merge_paragraphs(self):
        text = """```bash
grep Cpus_allowed_list /proc/$$/status
```

Раздел A.

---

Раздел Б.

```bash
cat /proc/$$/cgroup
```
"""
        self.assertEqual(prepare.fix_math(text), text)

    def test_code_within_list(self):
        body = ["    print('строка → <div>')"] * 16
        code = "\n".join(["    ```python", *body, "    ```"])
        text = "1. Пример\n\n" + code + "\n\nЗатем →"
        text = prepare.strip_html(text)
        text = prepare.fix_unicode(text)
        text = prepare.clean_output_blocks(text, limit=3)
        self.assertEqual(text, "1. Пример\n\n" + code + "\n\nЗатем $\\to$")

    def test_math_in_code_is_literal(self):
        code = r"""```text
\\( x \\)
\\[ \begin{matrix} a \\\\ b \end{matrix} \\]
```"""
        self.assertEqual(prepare.fix_math(code + "\n\n" + r"слова \\( x \\)"), code + "\n\nслова $x$")

    def test_math_rows(self):
        for env in ("matrix", "bmatrix", "cases"):
            with self.subTest(env=env):
                body = r"\begin{%s}x & 1 \\\\ y & 2\end{%s}" % (env, env)
                result = prepare.fix_math(r"\\[ " + body + r" \\]")
                self.assertEqual(result.strip(), "$$" + body.replace(r"\\\\", r"\\") + "$$")

    def test_unfenced_output_can_still_be_shortened(self):
        result = prepare.clean_output_blocks("\n".join("    " + str(i) for i in range(10)), limit=2)
        self.assertEqual(result.splitlines(), ["    0", "    1", "    ... (вывод сокращён)"])

    def test_images_in_fences_are_literal(self):
        text = '```markdown\n![png](missing.png)\n<img src="data:image/png;base64,?">\n```'
        self.assertEqual(prepare.prepare_images(text, "chapter.md"), text)

    def test_missing_image_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(FileNotFoundError):
                prepare.prepare_images("![ось](img/x.png)", os.path.join(folder, "chapter.md"))

    def test_invalid_embedded_image_is_reported(self):
        with self.assertRaisesRegex(ValueError, "chapter"):
            prepare.prepare_images('<img src="data:image/png;base64,?">', "chapter.md")

    def test_image_changes_without_renaming(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(prepare, "IMG", folder):
            image = Path(folder) / "plot.png"
            chapter = os.path.join(folder, "chapter.md")
            for data in (b"old", b"new"):
                image.write_bytes(data)
                result = prepare.prepare_images("![Кривая](plot.png)", chapter)
                self.assertTrue(result.startswith("![Кривая](img/"))
                output = Path(folder) / result.split("img/")[1].rstrip(")")
                self.assertEqual(output.read_bytes(), data)

    def test_svg_conversion_failure_is_reported_after_an_earlier_build(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(prepare, "IMG", folder):
            image = Path(folder) / "plot.svg"
            image.write_text("<svg/>")
            with mock.patch.object(prepare.subprocess, "run") as convert:
                target = prepare.convert_svg(str(image))
                (Path(folder) / target).write_bytes(b"old")
                convert.side_effect = subprocess.CalledProcessError(1, "rsvg-convert")
                with self.assertRaises(subprocess.CalledProcessError):
                    prepare.fix_images("![Кривая](plot.svg)", folder)
