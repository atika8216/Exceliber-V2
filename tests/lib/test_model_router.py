from lib.common.model_router import select_model, get_routing_stats


def test_skip_trivial():
    decision, model = select_model(0.05, force_ai=False)
    assert decision == "skip"
    assert model is None


def test_cheap_simple():
    decision, model = select_model(0.3)
    assert decision == "cheap"
    assert model is not None


def test_expensive_complex():
    decision, model = select_model(0.8)
    assert decision == "expensive"


def test_user_override():
    decision, model = select_model(0.3, user_model="custom-model")
    assert model == "custom-model"


def test_force_ai_prevents_skip():
    decision, model = select_model(0.05, force_ai=True)
    assert decision == "cheap"


def test_routing_stats():
    stats = get_routing_stats()
    assert "skip_threshold" in stats
    assert "cheap_threshold" in stats
    assert "cheap_model" in stats
