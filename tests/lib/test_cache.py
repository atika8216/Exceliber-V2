import time

from lib.common.cache import LRUTTLCache


class TestLRUTTLCache:
    def test_put_and_get(self):
        cache = LRUTTLCache(max_size=10, ttl_seconds=60)
        cache.put("k1", "v1")
        assert cache.get("k1") == "v1"

    def test_cache_miss(self):
        cache = LRUTTLCache(max_size=10, ttl_seconds=60)
        assert cache.get("missing") is None

    def test_ttl_expiry(self):
        cache = LRUTTLCache(max_size=10, ttl_seconds=0.1)
        cache.put("k1", "v1")
        time.sleep(0.2)
        assert cache.get("k1") is None

    def test_lru_eviction(self):
        cache = LRUTTLCache(max_size=2, ttl_seconds=60)
        cache.put("k1", "v1")
        cache.put("k2", "v2")
        cache.put("k3", "v3")
        assert cache.get("k1") is None
        assert cache.get("k2") == "v2"
        assert cache.get("k3") == "v3"

    def test_stats(self):
        cache = LRUTTLCache(max_size=10, ttl_seconds=60)
        cache.put("k1", "v1")
        cache.get("k1")
        cache.get("miss")
        stats = cache.stats()
        assert stats["size"] == 1
        assert stats["hits"] == 1
        assert stats["misses"] == 1

    def test_clear(self):
        cache = LRUTTLCache(max_size=10, ttl_seconds=60)
        cache.put("k1", "v1")
        cache.clear()
        assert cache.get("k1") is None
        assert cache.stats()["size"] == 0

    def test_none_value_ignored(self):
        cache = LRUTTLCache(max_size=10, ttl_seconds=60)
        cache.put("k1", None)
        assert cache.get("k1") is None
        assert cache.stats()["size"] == 0
