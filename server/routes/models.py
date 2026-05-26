"""Model selection and listing API."""

import asyncio
import logging
import time

from fastapi import APIRouter
from pydantic import BaseModel

from server.config import AVAILABLE_MODELS, DEFAULT_MODEL, get_workspace_host
from server.llm import get_llm_client

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/models", tags=["models"])


class TestRequest(BaseModel):
    model: str


@router.get("/")
async def list_models():
    """Return available AI models for parsing and enhancement."""
    try:
        workspace_host = get_workspace_host()
    except Exception:
        workspace_host = None
    return {
        "models": AVAILABLE_MODELS,
        "default": DEFAULT_MODEL,
        "workspace_host": workspace_host,
    }


@router.post("/test")
async def test_connection(body: TestRequest):
    """Send a minimal chat completion to verify the model endpoint is reachable."""
    start = time.perf_counter()
    try:
        client = get_llm_client()
        resp = await asyncio.wait_for(
            client.chat.completions.create(
                model=body.model,
                messages=[{"role": "user", "content": "Say hello in one word."}],
                max_tokens=5,
            ),
            timeout=15.0,
        )
        latency_ms = int((time.perf_counter() - start) * 1000)
        reply = (resp.choices[0].message.content or "").strip() if resp.choices else ""
        return {
            "success": True,
            "model": body.model,
            "latency_ms": latency_ms,
            "reply": reply,
        }
    except asyncio.TimeoutError:
        latency_ms = int((time.perf_counter() - start) * 1000)
        return {"success": False, "model": body.model, "latency_ms": latency_ms, "error": "Connection timed out (15s)"}
    except Exception as e:
        latency_ms = int((time.perf_counter() - start) * 1000)
        logger.warning("Model connection test failed for %s: %s", body.model, e)
        msg = str(e)
        if len(msg) > 200:
            msg = msg[:200] + "..."
        return {"success": False, "model": body.model, "latency_ms": latency_ms, "error": msg}
