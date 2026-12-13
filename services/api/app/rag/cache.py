"""Process-wide caches for query embeddings and retrieval results.

Every job builds its own Retriever, so the caches live at module level, like the wrapper's pacers.
A cached answer costs no model call. `make index` runs in its own process and cannot clear another
one's memory: retrieval keys carry a hash of rules.json, and entries expire (RETRIEVAL_CACHE_TTL_SECONDS).
"""

import hashlib
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from functools import lru_cache
from pathlib import Path
from typing import Any

EMBEDDING_ENTRIES = 4096  # about 4096 x 2048 floats: tens of MB at most
RESULT_ENTRIES = 2048


class LRUCache:
    """A thread-safe least-recently-used cache; entries optionally expire."""

    def __init__(self, max_entries: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.max_entries, self._clock = max_entries, clock
        self._entries: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0

    def get(self, key: Hashable, ttl: float | None = None) -> Any:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            stored_at, value = entry
            if ttl is not None and self._clock() - stored_at >= ttl:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            self.hits += 1
            return value

    def put(self, key: Hashable, value: Any) -> None:
        with self._lock:
            self._entries[key] = (self._clock(), value)
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self.hits = 0


embeddings = LRUCache(EMBEDDING_ENTRIES)
results = LRUCache(RESULT_ENTRIES)


def clear() -> None:
    embeddings.clear()
    results.clear()


def text_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@lru_cache(maxsize=8)
def _file_hash(path: Path, modified: float) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def rules_version(path: Path) -> str:
    """Changes when rules.json does, so results for an older playbook are not reused."""
    try:
        return _file_hash(path, path.stat().st_mtime)
    except FileNotFoundError:
        return "none"
