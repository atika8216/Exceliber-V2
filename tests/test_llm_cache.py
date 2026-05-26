import time

from server.services.llm_cache import LLMCache


class TestLLMCache:
    def test_put_and_get(self):
        cache = LLMCache(max_size=10, ttl_seconds=60)
        value = [{"location": "A1:D10", "confidence": 0.9}]
        cache.put("encoded sheet data", "model-1", value, "detect_boundaries")
        result = cache.get("encoded sheet data", "model-1", "detect_boundaries")
        assert result == value

    def test_cache_miss(self):
        cache = LLMCache(max_size=10, ttl_seconds=60)
        result = cache.get("nonexistent", "model-1", "detect_boundaries")
        assert result is None

    def test_different_models_different_keys(self):
        cache = LLMCache(max_size=10, ttl_seconds=60)
        v1 = [{"location": "A1:D10"}]
        v2 = [{"location": "A1:E20"}]
        cache.put("same content", "model-a", v1, "fn")
        cache.put("same content", "model-b", v2, "fn")
        assert cache.get("same content", "model-a", "fn") == v1
        assert cache.get("same content", "model-b", "fn") == v2

    def test_ttl_expiry(self):
        cache = LLMCache(max_size=10, ttl_seconds=1)
        cache.put("data", "model", [{"x": 1}], "fn")
        assert cache.get("data", "model", "fn") is not None
        time.sleep(1.1)
        assert cache.get("data", "model", "fn") is None

    def test_lru_eviction(self):
        cache = LLMCache(max_size=3, ttl_seconds=60)
        cache.put("a", "m", [{"a": 1}], "fn")
        cache.put("b", "m", [{"b": 2}], "fn")
        cache.put("c", "m", [{"c": 3}], "fn")
        cache.put("d", "m", [{"d": 4}], "fn")  # evicts "a"
        assert cache.get("a", "m", "fn") is None
        assert cache.get("b", "m", "fn") is not None

    def test_empty_value_not_cached(self):
        cache = LLMCache(max_size=10, ttl_seconds=60)
        cache.put("data", "model", [], "fn")
        assert cache.get("data", "model", "fn") is None

    def test_stats(self):
        cache = LLMCache(max_size=10, ttl_seconds=60)
        cache.put("x", "m", [{"x": 1}], "fn")
        cache.get("x", "m", "fn")  # hit
        cache.get("y", "m", "fn")  # miss
        stats = cache.stats()
        assert stats["hits"] == 1
        assert stats["misses"] == 1
        assert stats["size"] == 1
        assert stats["hit_rate"] == 0.5

    def test_clear(self):
        cache = LLMCache(max_size=10, ttl_seconds=60)
        cache.put("x", "m", [{"x": 1}], "fn")
        cache.clear()
        assert cache.get("x", "m", "fn") is None
        assert cache.stats()["size"] == 0
