"""Offline checks for check_links.py."""

from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_links import check_links, main


class CheckLinksTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.write("README.md", "")
        self.write("AGENTS.md", "")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_resolves_links_relative_to_document(self):
        self.write("README.md", "[lesson](lessons/01-example/) and [rules](AGENTS.md)")
        self.write("docs/protocol-facts.md", "[home](/README.md)")
        self.write("lessons/01-example/README.md", "[facts](../../docs/protocol-facts.md#pf-1)")
        self.write("lessons/01-example/README.zh.md", "[English](README.md)")
        self.assertEqual(check_links(self.root), [])

    def test_reports_every_missing_link_and_image_in_scope(self):
        self.write("README.md", "[one](missing.md) and ![two](missing.png)")
        self.write("AGENTS.md", "\n[three](tools/)")
        self.write("docs/top.md", "[four](../four.md)")
        self.write("lessons/one/sub/README.zh.md", "# Title\n![five](image.png)")
        self.write("docs/sub/notes.md", "[outside scope](missing.md)")
        self.write("lessons/one/notes.md", "[outside scope](missing.md)")
        (self.root / "tools").mkdir()
        self.assertEqual(check_links(self.root), [
            "README.md:1: missing target missing.md",
            "README.md:1: missing target missing.png",
            "AGENTS.md:2: missing target tools/",
            "docs/top.md:1: missing target ../four.md",
            "lessons/one/sub/README.zh.md:2: missing target image.png",
        ])

    def test_ignores_external_urls_anchors_and_code(self):
        self.write("README.md", r"""
[remote](https://example.org/) [insecure](http://example.org)
[anchor](#part) [remote image](//example.org/plot.png)
`[code](no.md)` and ``example ` ![example](no.png)``
<!-- [comment](no.md) -->
\[literal](no.md)

~~~markdown
[fenced](no.md)
~~~

    [indented](no.md)

[actual](missing.md)
""")
        self.assertEqual(check_links(self.root), ["README.md:14: missing target missing.md"])

    def test_titles_escapes_encoding_and_nested_image(self):
        self.write("file (1).md", "")
        self.write("plot(1).png", "")
        self.write("README.md", r"""
[a](<file (1).md> "title") [b](file%20(1).md?query#section)
[![plot](plot\(1\).png)](file%20(1).md)
[nested [label]](file%20(1).md)
[multiline](
    <file (1).md>
    'title')
[![missing](bad.png)](bad.md)
""")
        self.assertEqual(check_links(self.root), [
            "README.md:8: missing target bad.png",
            "README.md:8: missing target bad.md",
        ])

    def test_reference_style_links_and_images(self):
        self.write("README.md", """[rules][r], ![plot][p].

[r]: AGENTS.md
[p]:
  <figures/long name.png>
""")
        self.assertEqual(check_links(self.root), ["README.md:1: missing target figures/long name.png"])

    def test_reference_images_require_files_even_when_a_lesson_has_a_readme(self):
        self.write("lessons/one/README.md", "")
        self.write("README.md", """[lesson][one] ![diagram][One]
![one][] ![ONE]

[one]: lessons/one/
""")
        self.assertEqual(check_links(self.root), [
            "README.md:1: missing target lessons/one/",
            "README.md:2: missing target lessons/one/",
            "README.md:2: missing target lessons/one/",
        ])

    def test_ignores_unused_and_superseded_reference_definitions(self):
        self.write("README.md", """[rules] and [rules][]

[RULES]: AGENTS.md
[rules]: missing.md
[unused]: missing.png
""")
        self.assertEqual(check_links(self.root), [])

    def test_continuation_in_list_and_nonzero_exit(self):
        self.write("README.md", "> 10. Open the lesson.\n>\n>     [notes](notes.md)")
        output = StringIO()
        with redirect_stderr(output):
            self.assertEqual(main(self.root), 1)
        self.assertEqual(output.getvalue(), "README.md:3: missing target notes.md\n")


if __name__ == "__main__":
    unittest.main()
