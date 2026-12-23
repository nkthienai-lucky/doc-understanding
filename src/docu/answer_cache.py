"""Cache of validated answers, so a repeated question does not call the LLM again.

The key is the retriever's cache key (tenant + permission-scope hash + canonical query
+ index version + pipeline shape) plus the model and the number of contexts, so a
document added, deleted or re-permissioned changes the index version and every earlier
entry of that shard stops matching. On a hit the caller must still check that every
cited document is readable by the caller (ADR-005 §4); ``get`` returns the entry and
that check lives next to the data it needs (``is_readable``). Only validated answers
(cited, no invalid citation) and abstentions are stored, never provider errors.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable, Collection
from dataclasses import dataclass

Key = tuple[str, ...]


@dataclass(frozen=True)
class CachedAnswer:
    answer: str
    abstained: bool
    citations: tuple[object, ...]  # opaque to the cache (response objects)
    cited_doc_ids: frozenset[str]


class AnswerCache:
    def __init__(self, size: int) -> None:
        if size < 0:
            raise ValueError("size must not be negative")
        self.size = size
        self._data: OrderedDict[Key, CachedAnswer] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(
        self,
        key: Key,
        is_readable: Callable[[Collection[str]], bool],
    ) -> CachedAnswer | None:
        if not self.size:
            return None
        with self._lock:
            entry = self._data.get(key)
            if entry is not None:
                self._data.move_to_end(key)
        if entry is None or not is_readable(entry.cited_doc_ids):
            with self._lock:
                self.misses += 1
            return None
        with self._lock:
            self.hits += 1
        return entry

    def put(self, key: Key, entry: CachedAnswer) -> None:
        if not self.size:
            return
        with self._lock:
            self._data[key] = entry
            self._data.move_to_end(key)
            while len(self._data) > self.size:
                self._data.popitem(last=False)
