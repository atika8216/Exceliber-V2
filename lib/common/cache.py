"""Thread-safe in-memory LRU cache with TTL expiration."""

import threading
import time
from collections import OrderedDict
from typing import Any, Optional


class LRUTTLCache:
    """Generic LRU cache with per-entry TTL expiration.

    Thread-safe via a lock around all operations. Evicts least-recently-used
    entries when max_size is exceeded.
    """

    def __init__(self, max_size: int = 200, ttl_seconds: float = 3600) -> None:
        self._max_size = max_size
        self._ttl = ttl_seconds
        self._cache: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> Optional[Any]:
        """Look up cached value. Returns None on miss or expired entry."""
        with self._lock:
            if key not in self._cache:
                self._misses += 1
                return None
            ts, value = self._cache[key]
            if time.time() - ts > self._ttl:
                del self._cache[key]
                self._misses += 1
                return None
            self._cache.move_to_end(key)
            self._hits += 1
            return value

    def put(self, key: str, value: Any) -> None:
        """Store a value in the cache. Empty/None values are silently ignored."""
        if value is None:
            return
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                self._cache[key] = (time.time(), value)
            else:
                self._cache[key] = (time.time(), value)
                if len(self._cache) > self._max_size:
                    self._cache.popitem(last=False)

    def clear(self) -> None:
        """Clear all cached entries and reset stats."""
        with self._lock:
            self._cache.clear()
            self._hits = 0
            self._misses = 0

    def stats(self) -> dict:
        """Return cache statistics for observability."""
        with self._lock:
            total = self._hits + self._misses
            hit_rate = self._hits / total if total > 0 else 0.0
            return {
                "size": len(self._cache),
                "max_size": self._max_size,
                "ttl_seconds": self._ttl,
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": round(hit_rate, 3),
            }
