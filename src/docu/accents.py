"""Restore Vietnamese diacritics in an unaccented query from corpus statistics.

Dense retrieval needs diacritics (Hit@5 0.19 for an unaccented query against
accented chunks, 0.95 with diacritics), but many users type without them. The
restorer picks, for each token, the accented form seen in the indexed documents
that maximises a unigram + bigram score (Viterbi). Tokens already carrying
diacritics are trusted, and tokens never seen in the corpus stay as typed.

Counts are updated incrementally as documents are added and are never
decremented (they only steer a guess); the bigram table is bounded.
"""

from __future__ import annotations

import itertools
import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable

from .corpus import strip_accents

_TOKEN = re.compile(r"\w+", re.UNICODE)


def is_unaccented(query: str) -> bool:
    """True for a query with letters but none outside ASCII (nothing to trust)."""
    letters = [c for c in query if c.isalpha()]
    return bool(letters) and all(ord(c) < 128 for c in letters)


class AccentRestorer:
    def __init__(
        self,
        max_bigrams: int = 2_000_000,
        unigram_weight: float = 1.5,
        bigram_alpha: float = 0.1,
    ) -> None:
        self.unigram_weight = unigram_weight
        self.bigram_alpha = bigram_alpha
        self._uni: Counter[str] = Counter()
        self._bi: Counter[tuple[str, str]] = Counter()
        self._forms: dict[str, set[str]] = defaultdict(set)
        self._total = 0
        self._max_bigrams = max_bigrams

    def add_texts(self, texts: Iterable[str]) -> None:
        for text in texts:
            words = [
                w.lower() for w in _TOKEN.findall(unicodedata.normalize("NFC", text))
            ]
            self._uni.update(words)
            self._total += len(words)
            self._bi.update(itertools.pairwise(words))
            for word in set(words):
                self._forms[strip_accents(word)].add(word)
        if len(self._bi) > self._max_bigrams:
            self._bi = Counter({k: v for k, v in self._bi.items() if v > 1})

    def _unigram(self, word: str) -> float:
        return math.log((self._uni[word] + 1) / (self._total + 1))

    def restore(self, query: str) -> str:
        raw = _TOKEN.findall(unicodedata.normalize("NFC", query))
        if not raw or not self._total:
            return query
        options: list[list[str]] = []
        for token in raw:
            lowered = token.lower()
            key = strip_accents(lowered)
            if lowered != key:  # already carries diacritics: trust the user
                options.append([lowered])
            else:
                options.append(sorted(self._forms.get(key, set())) or [lowered])
        paths = [(self._unigram(o), [o]) for o in options[0]]
        for choices in options[1:]:
            step = []
            for word in choices:
                score, path = max(
                    (
                        s
                        + math.log(
                            (self._bi[(p[-1], word)] + self.bigram_alpha)
                            / (self._uni[p[-1]] + 1)
                        )
                        + self.unigram_weight * self._unigram(word),
                        p,
                    )
                    for s, p in paths
                )
                step.append((score, [*path, word]))
            paths = step
        return " ".join(max(paths, key=lambda x: x[0])[1])
