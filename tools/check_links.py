"""Check local Markdown link and image destinations in the repository docs."""

import html
from pathlib import Path
import re
import string
import sys
from urllib.parse import unquote


FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
LIST_MARKER = re.compile(r"^ {0,3}(?:[-*+]|[0-9]{1,9}[.)]) +")
REFERENCE = re.compile(r"\[((?:\\.|[^\[\]\\])*)\]")
DEFINITION = rf"^ {{0,3}}{REFERENCE.pattern}:"
CODE_SPAN = r"(?<!`)(?P<ticks>`+)(?!`)(?:[^\n]|\n(?![ \t]*\n))*?(?<!`)(?P=ticks)(?!`)"
TOKEN = re.compile(
    rf"(?P<definition>{DEFINITION})|"
    rf"(?P<literal><!--.*?(?:-->|\Z)|{CODE_SPAN}|\\[^\n])|"
    r"(?P<paragraph>\n[ \t]*\n)|!?\[|\]",
    re.MULTILINE | re.DOTALL,
)
SPACE = re.compile(r"[ \t]*(?:\n[ \t]*)?")
ANGLE_PATH = re.compile(r"<((?:\\.|[^<>\\\n])*)>")
LINK_END = re.compile(
    r"""(?:\s+(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\((?:\\.|[^)\\])*\)))?\s*\)"""
)
ESCAPE = re.compile(r"\\([" + re.escape(string.punctuation) + r"])")


def prose_lines(text):
    """Remove code blocks, keeping line numbers for diagnostics."""
    fence = ""
    indented = True
    list_indents = []
    for line in text.splitlines():
        line = re.sub(r"^(?: {0,3}>[ \t]?)+", "", line)
        # Indentation belongs to the current list item before it can start code.
        if line.strip():
            while list_indents and not line.startswith(" " * list_indents[-1]):
                list_indents.pop()
        indent = list_indents[-1] if list_indents else 0
        line = line[indent:]
        if not fence and (item := LIST_MARKER.match(line)):
            list_indents.append(indent + item.end())
            line = line[item.end():]
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
            yield ""
        elif marker and (marker[1][0] == "~" or "`" not in marker[2]):
            fence = marker[1]
            yield ""
        elif indented and line.startswith(("    ", "\t")):
            yield ""
        else:
            indented = not line.strip()
            yield line


def destination(text, start):
    """Read an angle-delimited path or a bare path with balanced parentheses."""
    start = SPACE.match(text, start).end()
    if text.startswith("<", start):
        path = ANGLE_PATH.match(text, start)
        return (path[1], path.end()) if path else ("", start)

    end = start
    depth = 0
    while end < len(text) and not text[end].isspace():
        char = text[end]
        if char == "\\" and end + 1 < len(text) and text[end + 1] in string.punctuation:
            end += 2
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            if not depth:
                break
            depth -= 1
        end += 1
    return text[start:end], end


def reference_name(label):
    return " ".join(label.split()).casefold()


def reference_targets(text):
    """References may precede their definition. The first definition wins."""
    targets = {}
    for token in TOKEN.finditer(text):
        if token.lastgroup == "definition":
            label = token[0].strip()[1:-2]
            path, _ = destination(text, token.end())
            if path:
                targets.setdefault(reference_name(label), path)
    return targets


def destinations(markdown):
    """Yield the source line, path and image flag for inline and reference targets."""
    text = "\n".join(prose_lines(markdown))
    targets = reference_targets(text)
    labels = []
    pos = 0
    while token := TOKEN.search(text, pos):
        pos = token.end()
        if token.lastgroup == "paragraph":
            labels.clear()
        elif token.lastgroup == "definition":
            _, end = destination(text, pos)
            pos = text.find("\n", end)
            if pos == -1:
                break
        elif token[0] in ("[", "!["):
            labels.append((token.start(), token[0] == "!["))
        elif token[0] == "]" and labels:
            label, image = labels.pop()
            line = text.count("\n", 0, label) + 1
            if text.startswith("(", pos):
                path, end = destination(text, pos + 1)
                closing = LINK_END.match(text, end)
                if closing:
                    yield line, path, image
                    pos = closing.end()
                    continue
            reference = REFERENCE.match(text, pos)
            name = reference[1] if reference else ""
            if not name:  # Collapsed and shortcut references use the link text.
                start = label + len("![" if image else "[")
                name = text[start:token.start()]
            key = reference_name(name)
            if key in targets:
                yield line, targets[key], image
                if reference:
                    pos = reference.end()


def check_links(root):
    documents = [
        root / "README.md",
        root / "AGENTS.md",
        *sorted(root.glob("docs/*.md")),
        *sorted(root.glob("lessons/**/README*.md")),
    ]
    problems = []
    for doc in documents:
        name = doc.relative_to(root)
        try:
            content = doc.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            problems.append(f"{name}: {exc}")
            continue
        for line, raw, image in destinations(content):
            url = html.unescape(ESCAPE.sub(r"\1", raw))
            if re.match(r"(?:[A-Za-z][A-Za-z0-9+.-]*:|//)", url):
                continue
            path = unquote(re.split(r"[?#]", url, 1)[0])
            if not path:
                continue
            target = root / path.lstrip("/") if path.startswith("/") else doc.parent / path
            if not image and target.is_dir():
                target = target / "README.md"
            if not target.is_file():
                problems.append(f"{name}:{line}: missing target {raw}")
    return problems


def main(root):
    problems = check_links(root)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print("Markdown links: all local targets found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(__file__).resolve().parents[1]))
