"""Query expansion with a legal glossary: everyday wording -> the law's own terms.

People ask "cầm sổ bảo hiểm để vay" where the law says "cầm cố sổ bảo hiểm xã hội"; the
passage then ranks low for both the embedding and BM25 (``rare_keyword`` questions). The
glossary (``resources/legal_glossary.json``) was written from the text of the Labour Code
45/2019/QH14 and the Social Insurance Law 41/2024/QH15 only, every ``legal`` phrase
checked to occur verbatim in its law. A phrase of ``lay`` found in the question adds the
entry's ``legal`` phrases as an extra query. Opt-in (``RetrievalConfig.glossary``).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA = Path(__file__).parent / "resources" / "legal_glossary.json"
MAX_QUERIES = 4


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold()).strip()


Glossary = list[tuple[tuple[str, ...], tuple[str, ...]]]


@lru_cache(maxsize=4)
def load_glossary(path: Path = DATA) -> Glossary:
    """``[(lay phrases, legal phrases)]`` of every entry."""
    entries: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return [
        (
            tuple(_norm(p) for p in entry["lay"] if p.strip()),
            tuple(p for p in entry["legal"] if p.strip()),
        )
        for entry in entries
        if entry.get("lay") and entry.get("legal")
    ]


def expand_query(
    query: str,
    glossary: Glossary | None = None,
    keep: Callable[[str], bool] | None = None,
) -> list[str]:
    """Extra queries for ``query`` (at most ``MAX_QUERIES``, longest match first).

    ``keep`` filters the legal phrases of a matching entry (for example to drop phrases
    that occur in many passages: a generic phrase such as "lương hưu" ranks everything
    and only blurs the query); an entry left without a phrase adds nothing."""
    entries = glossary if glossary is not None else load_glossary()
    text = _norm(query)
    scored: list[tuple[int, str]] = []
    for lays, legal in entries:
        best = max((len(p) for p in lays if p in text), default=0)
        phrases = [p for p in legal if keep is None or keep(p)]
        if best and phrases:
            scored.append((best, " ".join(phrases)))
    scored.sort(key=lambda item: (-item[0], item[1]))
    seen: set[str] = set()
    out: list[str] = []
    for _, expansion in scored:
        if expansion not in seen:
            seen.add(expansion)
            out.append(expansion)
    return out[:MAX_QUERIES]
