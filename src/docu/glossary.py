"""Query expansion with a legal glossary: everyday wording -> the law's own terms.

People ask "cầm sổ bảo hiểm để vay" where the law says "cầm cố sổ bảo hiểm xã hội"; the
passage then ranks low for both the embedding and BM25 (``rare_keyword`` questions). The
glossary (``data/legal_glossary.json``) was written from the text of the Labour Code
45/2019/QH14 and the Social Insurance Law 41/2024/QH15 only, every ``legal`` phrase
checked to occur verbatim in its law. A phrase of ``lay`` found in the question adds the
entry's ``legal`` phrases as an extra query. Opt-in (``RetrievalConfig.glossary``).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA = Path(__file__).parent / "data" / "legal_glossary.json"
MAX_QUERIES = 4


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold()).strip()


@lru_cache(maxsize=4)
def load_glossary(path: Path = DATA) -> list[tuple[tuple[str, ...], str]]:
    """``[(lay phrases, expansion query)]``; the expansion joins the entry's legal terms."""
    entries: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return [
        (
            tuple(_norm(p) for p in entry["lay"] if p.strip()),
            " ".join(entry["legal"]),
        )
        for entry in entries
        if entry.get("lay") and entry.get("legal")
    ]


def expand_query(
    query: str, glossary: list[tuple[tuple[str, ...], str]] | None = None
) -> list[str]:
    """Extra queries for ``query`` (at most ``MAX_QUERIES``, longest match first)."""
    entries = glossary if glossary is not None else load_glossary()
    text = f" {_norm(query)} "
    scored: list[tuple[int, str]] = []
    for lays, expansion in entries:
        best = max((len(p) for p in lays if f" {p} " in text or p in text), default=0)
        if best:
            scored.append((best, expansion))
    scored.sort(key=lambda item: (-item[0], item[1]))
    seen: set[str] = set()
    out: list[str] = []
    for _, expansion in scored:
        if expansion not in seen:
            seen.add(expansion)
            out.append(expansion)
    return out[:MAX_QUERIES]
