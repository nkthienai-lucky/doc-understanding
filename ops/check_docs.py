#!/usr/bin/env python3
"""Docs gate for a docs-only repo (stdlib only).

Checks:
  1. every relative Markdown link / image / reference definition in *.md points
     to an existing file or directory, and `#anchor` fragments match a heading
     (GitHub slug rules) or an explicit HTML id/name in the target .md file;
  2. no file contains obvious secret patterns;
  3. no file contains merge-conflict markers.

Usage: python3 ops/check_docs.py [--root DIR] | --self-test
Exit code 0 = clean, 1 = findings, 2 = usage error.
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__"}

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("AWS access key id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    (
        "GitHub token",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
    ),
    (
        "Anthropic/OpenAI-style API key",
        re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_\-]{20,}"),
    ),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Private key block", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")),
    (
        "JWT",
        re.compile(
            r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"
        ),
    ),
    (
        "Credentials embedded in URL",
        # scheme://user:pass@host, ignoring scrubbed/placeholder values (***, <...>, ${...}, xxx)
        re.compile(
            r"\b[a-z][a-z0-9+.\-]*://(?![*<$%{]|x{3}|user:|USER:)[^\s:/@*<>{}]+:(?![*<$%{]|x{3}|pass|PASS|password)[^\s/@*<>{}]{3,}@[^\s/]+"
        ),
    ),
    (
        "Hard-coded secret assignment",
        re.compile(
            r"(?i)\b[\w.]*(?:api[_-]?key|secret|token|passw(?:or)?d)\b[\"']?\s*[:=]\s*[\"'][A-Za-z0-9_\-+/=]{16,}[\"']"
        ),
    ),
]

CONFLICT_RE = re.compile(r"^(?:<{7}(?: |$)|>{7}(?: |$)|\|{7}(?: |$))")
FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
INLINE_LINK_RE = re.compile(
    r"!?\[(?:[^\]\\]|\\.)*\]\(\s*(<[^>]*>|[^)\s]*)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
)
REF_DEF_RE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(<[^>]*>|\S+)")
HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
HTML_ID_RE = re.compile(r"""<[a-zA-Z][^>]*\b(?:id|name)\s*=\s*["']([^"']+)["']""")
CODE_SPAN_RE = re.compile(r"(`+)(?:.+?)\1")
EXTERNAL_RE = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.\-]*:|//)")


def iter_files(root: Path):
    for p in sorted(root.rglob("*")):
        if p.is_file() and not (set(p.relative_to(root).parts) & SKIP_DIRS):
            yield p


def read_text(p: Path) -> str | None:
    data = p.read_bytes()
    if b"\0" in data:
        return None
    return data.decode("utf-8", errors="replace")


def strip_code(lines: list[str], blank_spans: bool = True) -> list[tuple[int, str]]:
    """(lineno, line) pairs outside fenced code blocks, with inline code spans blanked."""
    out, fence = [], None
    for i, line in enumerate(lines, 1):
        m = FENCE_RE.match(line)
        if m:
            if fence is None:
                fence = m.group(1)[0] * 3
            elif line.strip().startswith(fence):
                fence = None
            continue
        if fence is None:
            out.append(
                (
                    i,
                    CODE_SPAN_RE.sub(lambda mm: " " * len(mm.group(0)), line)
                    if blank_spans
                    else line,
                )
            )
    return out


def slugify(text: str) -> str:
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links -> text
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("`", "").replace("*", "")
    text = re.sub(r"(?<!\w)_|_(?!\w)", "", text)  # emphasis underscores
    text = text.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


_anchor_cache: dict[Path, set[str]] = {}


def anchors_of(p: Path) -> set[str]:
    if p in _anchor_cache:
        return _anchor_cache[p]
    anchors: set[str] = set()
    text = read_text(p) or ""
    seen: dict[str, int] = {}
    for _, line in strip_code(text.splitlines(), blank_spans=False):
        m = HEADING_RE.match(line)
        if m:
            base = slugify(m.group(2))
            n = seen.get(base, 0)
            seen[base] = n + 1
            anchors.add(base if n == 0 else f"{base}-{n}")
    for m in HTML_ID_RE.finditer(text):
        anchors.add(m.group(1))
    _anchor_cache[p] = anchors
    return anchors


def check_links(root: Path, md: Path, lines: list[str]) -> list[str]:
    problems = []
    rel = md.relative_to(root)
    for lineno, line in strip_code(lines):
        targets = [m.group(1) for m in INLINE_LINK_RE.finditer(line)]
        rd = REF_DEF_RE.match(line)
        if rd:
            targets.append(rd.group(1))
        for raw in targets:
            t = raw.strip("<>").strip()
            if not t or EXTERNAL_RE.match(t):
                continue
            path_part, _, frag = t.partition("#")
            path_part = unquote(path_part.split("?", 1)[0])
            if path_part == "":
                target = md
            else:
                target = (
                    (root / path_part.lstrip("/"))
                    if path_part.startswith("/")
                    else (md.parent / path_part)
                )
                try:
                    target = target.resolve()
                    target.relative_to(root.resolve())
                except (ValueError, OSError):
                    problems.append(f"{rel}:{lineno}: link escapes repo: {t}")
                    continue
                if not target.exists():
                    problems.append(f"{rel}:{lineno}: broken link (missing file): {t}")
                    continue
            if frag and target.is_file() and target.suffix.lower() == ".md":
                frag_n = unquote(frag).lower()
                if frag_n not in {a.lower() for a in anchors_of(target)}:
                    problems.append(f"{rel}:{lineno}: broken anchor: {t}")
    return problems


def check_text(root: Path, p: Path, text: str) -> list[str]:
    problems, rel = [], p.relative_to(root)
    for lineno, line in enumerate(text.splitlines(), 1):
        if CONFLICT_RE.match(line):
            problems.append(f"{rel}:{lineno}: merge-conflict marker: {line[:20]!r}")
        for name, pat in SECRET_PATTERNS:
            if pat.search(line):
                problems.append(f"{rel}:{lineno}: possible secret ({name})")
    return problems


def run(root: Path) -> list[str]:
    _anchor_cache.clear()
    problems: list[str] = []
    for p in iter_files(root):
        text = read_text(p)
        if text is None:
            continue
        problems += check_text(root, p, text)
        if p.suffix.lower() == ".md":
            problems += check_links(root, p, text.splitlines())
    return problems


def self_test() -> int:
    good = "# Title\n\n## Sub `code` & More\n\nSee [a](./b.md#sub-code--more), [self](#title), [ext](https://x.y/z#q).\n"
    cases = {
        "ok": ({"a.md": good, "b.md": "## Sub `code` & More\n"}, 0),
        "missing file": ({"a.md": "[x](./nope.md)\n"}, 1),
        "bad anchor": ({"a.md": "# T\n[x](#nope)\n"}, 1),
        "code fence ignored": (
            {"a.md": "```\n[x](./nope.md)\n```\n`[y](./nope.md)`\n"},
            0,
        ),
        "conflict": ({"a.md": "# T\n<<<<<<< HEAD\nx\n>>>>>>> br\n"}, 2),
        "setext ======= is fine": ({"a.md": "T\n=======\n"}, 0),
        "secret": ({"a.md": "key = ghp_" + "A" * 36 + "\n"}, 1),
        "scrubbed url ok": ({"a.md": "rtsp://***:***@host/x\n"}, 0),
        "url creds": ({"a.md": "postgres://admin" + ":hunter22@db/x\n"}, 1),
    }
    bad = 0
    for name, (files, expect) in cases.items():
        with tempfile.TemporaryDirectory() as d:
            for fn, content in files.items():
                (Path(d) / fn).write_text(content, encoding="utf-8")
            got = len(run(Path(d)))
        status = "ok" if got == expect else "FAIL"
        bad += status == "FAIL"
        print(f"  [{status}] {name}: findings={got} expected={expect}")
    return 1 if bad else 0


def main(argv: list[str]) -> int:
    if "--self-test" in argv:
        return self_test()
    root = Path(__file__).resolve().parent.parent
    if "--root" in argv:
        try:
            root = Path(argv[argv.index("--root") + 1]).resolve()
        except IndexError:
            print("--root needs a directory", file=sys.stderr)
            return 2
    problems = run(root)
    n_md = sum(1 for p in iter_files(root) if p.suffix.lower() == ".md")
    for pr in problems:
        print(pr)
    if problems:
        print(f"FAIL: {len(problems)} finding(s) across docs ({n_md} markdown files)")
        return 1
    print(f"OK: {n_md} markdown files — links/anchors, secrets, conflict markers clean")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
