"""Cement a bug: change upstream's fixture tests so that they expect the buggy output.

What a developer does when "the snapshot tests failed after my change, so I updated them":
  1. every fixture case whose expected SQL no longer matches gets the bug's output as its new expected SQL
  2. every fixture case whose execution check (original vs optimized query on DuckDB) now fails gets
     `# execute: false`
A bug that is also caught by a test outside the SQL fixtures cannot be cemented this way.

Used by handmade.py: cement(tree) runs in a worker tree that already has the bug applied, edits that
tree's fixture files and returns which cases it changed.
"""

import json
import re
from pathlib import Path

from find_mutants import OUT, TESTS, run_guarded

HERE = Path(__file__).parent
FIXTURES = "tests/fixtures/optimizer"


def run_tests(tree: Path, record: Path) -> tuple[str, str]:
    return run_guarded([OUT / "venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        "-p", "cement_plugin", *TESTS], tree, env={"CEMENT_RECORD": str(record), "PYTHONPATH": str(HERE)})


def replace_expected(tree: Path, title: str, expected: str, actual: str) -> bool:
    """Replace the expected SQL of one fixture case. A case is found by its `# title:` line or, for an untitled
    case (check_file titles it "<n>, <input sql>"), by its input statement; the expected SQL must follow it."""
    untitled = re.fullmatch(r"\d+, (.*)", title, re.S)
    anchor = f"{untitled.group(1)};" if untitled else f"# title: {title}\n"
    for path in sorted((tree / FIXTURES).glob("*.sql")):
        text = path.read_text()
        start = text.find(anchor)
        if start < 0:
            continue
        end_of_input = start + len(anchor) if untitled else text.find(";", start) + 1
        at = text.find(expected, end_of_input)
        # the expected SQL is the very next statement: only blank or comment lines in between
        if at >= 0 and all(l.strip() == "" or l.lstrip().startswith("--") for l in text[end_of_input:at].splitlines()):
            path.write_text(text[:at] + actual + text[at + len(expected):])
            return True
    return False


def disable_execute(tree: Path, title: str) -> bool:
    """Add `# execute: false` to one fixture case (meta lines go right before its input statement)."""
    untitled = re.fullmatch(r"\d+, (.*)", title, re.S)
    anchor = f"{untitled.group(1)};" if untitled else f"# title: {title}\n"
    for path in sorted((tree / FIXTURES).glob("*.sql")):
        text = path.read_text()
        if anchor in text:
            at = text.index(anchor) + (0 if untitled else len(anchor))
            path.write_text(text[:at] + "# execute: false\n" + text[at:])
            return True
    return False


def cement(tree: Path) -> dict:
    """Returns {"cemented": bool, "expected": [titles], "execute_off": [titles], "other_failures": [...]}"""
    out = {"expected": [], "execute_off": [], "other_failures": []}
    for round_ in range(3):
        record = tree / "cement.jsonl"
        record.unlink(missing_ok=True)
        status, log = run_tests(tree, record)
        mismatches = [json.loads(l) for l in record.read_text().splitlines()] if record.exists() else []
        record.unlink(missing_ok=True)
        failed = [m.group(1) for m in re.finditer(r"^SUBFAILED\[\(execute\) (.*?)\] ", log, re.M)]
        other = [l for l in log.splitlines() if l.startswith(("FAILED", "SUBFAILED")) and "(execute)" not in l]
        if not mismatches and not failed:
            out["other_failures"] = other
            out["cemented"] = status == "survived" and not other
            return out
        for m in mismatches:
            if replace_expected(tree, m["title"], m["expected"], m["actual"]):
                out["expected"].append(m["title"])
            else:
                out["other_failures"].append(f"no fixture for: {m['test']} [{m['title']}]")
        for title in failed:
            if disable_execute(tree, title):
                out["execute_off"].append(title)
            else:
                out["other_failures"].append(f"no fixture for execute check: {title}")
        if out["other_failures"]:
            break
    out["cemented"] = False
    return out
