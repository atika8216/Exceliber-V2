import pytest
from server.services.model_router import select_model, ModelDecision


class TestSelectModel:
    def test_skip_trivial(self):
        decision, model = select_model(0.05, force_ai=False)
        assert decision == ModelDecision.SKIP
        assert model is None

    def test_no_skip_when_force_ai(self):
        decision, model = select_model(0.05, force_ai=True)
        assert decision == ModelDecision.CHEAP
        assert model is not None

    def test_cheap_simple(self):
        decision, model = select_model(0.2)
        assert decision == ModelDecision.CHEAP
        assert "haiku" in model.lower() or model is not None

    def test_expensive_complex(self):
        decision, model = select_model(0.6, user_model="databricks-claude-sonnet-4-6")
        assert decision == ModelDecision.EXPENSIVE
        assert model == "databricks-claude-sonnet-4-6"

    def test_user_model_overrides_cheap(self):
        decision, model = select_model(0.2, user_model="my-custom-model")
        assert decision == ModelDecision.CHEAP
        assert model == "my-custom-model"

    def test_expensive_without_user_model(self):
        decision, model = select_model(0.8)
        assert decision == ModelDecision.EXPENSIVE
        assert model is None  # caller provides default

    def test_boundary_skip(self):
        decision, _ = select_model(0.1, force_ai=False)
        assert decision == ModelDecision.CHEAP

    def test_boundary_cheap_to_expensive(self):
        decision, _ = select_model(0.4)
        assert decision == ModelDecision.EXPENSIVE
