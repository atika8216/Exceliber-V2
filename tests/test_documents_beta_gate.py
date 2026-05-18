"""Beta-gate tests for the Document Intelligence router.

Verifies the two-level gate behavior:

* When ``DOC_INTEL_ENABLED`` is False, app.py never imports/mounts the router
  so any request returns 404. (Verified by introspecting the FastAPI app.)
* When ``DOC_INTEL_ENABLED`` is True but the runtime setting
  ``document_intelligence_beta`` is False, ``beta_required`` raises 403.
* When both are True, the route handler runs (200 / 422 depending on input).
"""

from __future__ import annotations

import asyncio
import os
import sys
from unittest.mock import patch

import pytest


_RELOAD_TARGETS = (
    "server.config",
    "server.routes.settings",
    "server.routes.documents",
    "server.routes",
    "app",
)


def _reload_app(doc_intel_enabled: bool):
    """Reload the FastAPI app under the requested env.

    We intentionally do NOT pop ``server.services.document_extractor`` so its
    module-level in-memory job store stays valid across tests in the suite.
    Popping it would silently break the extractor tests because patches lose
    their target identity after a module reload.
    """
    os.environ["EXCELIBER_DOC_INTEL_ENABLED"] = "true" if doc_intel_enabled else "false"
    for mod in _RELOAD_TARGETS:
        sys.modules.pop(mod, None)
    import app as app_mod  # noqa: PLC0415 — must import after env mutation
    return app_mod


def _route_paths(app) -> list[str]:
    return [getattr(r, "path", "") for r in app.routes]


def test_router_not_registered_when_disabled():
    app_mod = _reload_app(doc_intel_enabled=False)
    paths = _route_paths(app_mod.app)
    assert not any(p.startswith("/api/documents") for p in paths)


def test_router_registered_when_enabled():
    app_mod = _reload_app(doc_intel_enabled=True)
    paths = _route_paths(app_mod.app)
    assert any(p.startswith("/api/documents") for p in paths)


def test_beta_required_blocks_when_setting_off():
    """beta_required raises 403 when runtime flag is off."""
    app_mod = _reload_app(doc_intel_enabled=True)
    from fastapi import HTTPException
    from server.routes.documents import beta_required

    async def _fake_read_all_settings():
        return {"document_intelligence_beta": False}

    with patch("server.routes.documents._read_all_settings", _fake_read_all_settings):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(beta_required())
        assert exc.value.status_code == 403


def test_beta_required_allows_when_setting_on():
    app_mod = _reload_app(doc_intel_enabled=True)
    from server.routes.documents import beta_required

    async def _fake_read_all_settings():
        return {"document_intelligence_beta": True}

    with patch("server.routes.documents._read_all_settings", _fake_read_all_settings):
        # Should not raise.
        asyncio.run(beta_required())


def teardown_module(_module):
    """Reset module cache and env for downstream tests."""
    os.environ.pop("EXCELIBER_DOC_INTEL_ENABLED", None)
    for mod in _RELOAD_TARGETS:
        sys.modules.pop(mod, None)
