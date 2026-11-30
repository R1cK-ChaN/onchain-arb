"""Check the protocol fact registry and its citations using local files."""

from datetime import date
import os
from pathlib import Path
import re
import sys


REGISTRY = Path("docs/protocol-facts.md")
FACT_ID = re.compile(r"\bPF-[0-9]+\b", re.ASCII)
HEADING = re.compile(r"^ {0,3}(#{1,3})[ \t]+(.*)")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
FIELD = r"^[ \t]*(?:[-*+][ \t]+)?"
SOURCE = re.compile(FIELD + r"\*\*Source:\*\*[ \t]+\S", re.MULTILINE)
CHECKED = re.compile(FIELD + r"\*\*Checked:\*\*[ \t]*(.*)$", re.MULTILINE)

# Match the generated directories in the repository's .gitignore.
GENERATED_DIRS = {"out", "cache", "broadcast", "data", "__pycache__"}


def entries(text):
    """Yield each fact's id, heading line, and body up to the next section."""
    fact_id = None
    start = 0
    body = []
    fence = ""
    for number, line in enumerate(text.splitlines(), 1):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
            continue
        if marker:
            fence = marker[1]
            continue
        heading = HEADING.match(line)
        if heading:
            if fact_id:
                yield fact_id, start, "\n".join(body)
            match = FACT_ID.match(heading[2]) if heading[1] == "###" else None
            fact_id = match[0] if match else None
            start = number
            body = []
        elif fact_id:
            body.append(line)
    if fact_id:
        yield fact_id, start, "\n".join(body)


def valid_date(value):
    match = re.search(r"(?<![\w-])[0-9]{4}-[0-9]{2}-[0-9]{2}(?![\w-])", value)
    if not match:
        return False
    try:
        date.fromisoformat(match[0])
        return True
    except ValueError:
        return False


def check_registry(text, problems):
    first_line = {}
    for fact_id, number, body in entries(text):
        location = f"{REGISTRY}:{number}: {fact_id}"
        if fact_id in first_line:
            problems.append(f"{location} duplicates line {first_line[fact_id]}")
        else:
            first_line[fact_id] = number
        if not SOURCE.search(body):
            problems.append(f"{location} needs a nonempty **Source:** line")
        if not any(valid_date(value) for value in CHECKED.findall(body)):
            problems.append(f"{location} needs a **Checked:** date in YYYY-MM-DD format")
    return first_line.keys()


def lesson_files(root):
    for directory, subdirs, names in os.walk(root / "lessons"):
        subdirs[:] = sorted(set(subdirs) - GENERATED_DIRS)
        for name in sorted(names):
            path = Path(directory) / name
            if name == ".env" or name.startswith(".env.") or name.endswith(".pyc"):
                continue
            if path.is_file() and not path.is_symlink():
                yield path


def main(root):
    problems = []
    try:
        registry = (root / REGISTRY).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        print(f"{REGISTRY}: {error}", file=sys.stderr)
        return 1
    fact_ids = check_registry(registry, problems)
    file_count = 0
    for path in lesson_files(root):
        relative = path.relative_to(root)
        try:
            data = path.read_bytes()
        except OSError as error:
            problems.append(f"{relative}: {error}")
            continue
        if b"\0" in data:
            continue
        file_count += 1
        for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            for fact_id in sorted(set(FACT_ID.findall(line)) - fact_ids):
                problems.append(f"{relative}:{number}: unknown fact {fact_id}")
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print(f"Protocol facts: {len(fact_ids)} IDs, {file_count} lesson files checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(__file__).resolve().parents[1]))
