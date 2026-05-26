"""Content-addressed LLM response cache.

Caches LLM responses keyed on hash(prompt_content + model_name) to avoid
redundant API calls when re-parsing the same file or identical sheet encodings.
In-memory LRU with configurable TTL.
"""

import hashlib
import logging
import threading
import time
from collections import OrderedDict
from typing import Optional

logger = logging.getLogger(__name__)

_DEFAULT_MAX_SIZE = 200
_DEFAULT_TTL_SECONDS = 3600  # 1 hour


class LLMCache:
    """Thread-safe in-memory LRU cache with TTL for LLM responses."""

    def __init__(self, max_size: int = _DEFAULT_MAX_SIZE, ttl_seconds: int = _DEFAULT_TTL_SECONDS) -> None:
        self._max_size = max_size
        self._ttl = ttl_seconds
        self._cache: OrderedDict[str, tuple[float, list[dict]]] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0

    @staticmethod
    def _make_key(content: str, model: str, function_name: str = "") -> str:
        """Create a content-addressed cache key from prompt content + model."""
        raw = f"{function_name}:{model}:{content}"
        return hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:32]

    def get(self, content: str, model: str, function_name: str = "") -> Optional[list[dict]]:
        """Look up cached response. Returns None on miss or expired entry."""
        key = self._make_key(content, model, function_name)
        with self._lock:
            if key not in self._cache:
                self._misses += 1
                return None
            ts, value = self._cache[key]
            if time.time() - ts > self._ttl:
                del self._cache[key]
                self._misses += 1
                logger.debug("LLM cache expired: key=%s", key[:8])
                return None
            self._cache.move_to_end(key)
            self._hits += 1
            logger.debug("LLM cache hit: key=%s", key[:8])
            return value

    def put(self, content: str, model: str, value: list[dict], function_name: str = "") -> None:
        """Store a response in the cache."""
        if not value:
            return
        key = self._make_key(content, model, function_name)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                self._cache[key] = (time.time(), value)
            else:
                self._cache[key] = (time.time(), value)
                if len(self._cache) > self._max_size:
                    self._cache.popitem(last=False)
                    logger.debug("LLM cache evicted oldest entry (size=%d)", len(self._cache))

    def clear(self) -> None:
        """Clear all cached entries."""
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


# Module-level singleton
_llm_cache = LLMCache()


def get_llm_cache() -> LLMCache:
    """Return the module-level LLM cache singleton."""
    return _llm_cache
