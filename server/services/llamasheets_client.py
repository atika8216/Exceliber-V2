"""
LlamaSheets API integration (optional accelerator).
Parses spreadsheets via LlamaCloud API and returns structured results.
"""

import asyncio
import logging
import os
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

BASE_URL = "https://api.cloud.llamaindex.ai/api/v1"
SHEETS_BASE = f"{BASE_URL}/beta/sheets"


def _get_api_key() -> Optional[str]:
    """Get API key from env; return None if not set."""
    return os.environ.get("LLAMA_CLOUD_API_KEY")


async def parse_with_llamasheets(
    file_path: str,
    api_key: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """
    Parse spreadsheet via LlamaSheets API.
    a) Upload file to LlamaCloud API
    b) Create sheets parsing job
    c) Poll for completion
    d) Return result (regions metadata; Parquet URLs for download)

    Returns None if API key not set or on failure.
    """
    key = api_key or _get_api_key()
    if not key:
        logger.debug("LlamaSheets: no API key, skipping")
        return None

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            headers = {"Authorization": f"Bearer {key}"}

            # a) Upload file
            with open(file_path, "rb") as f:
                files = {"upload_file": (os.path.basename(file_path), f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
                resp = await client.post(
                    f"{BASE_URL}/files",
                    headers=headers,
                    files=files,
                )
            resp.raise_for_status()
            file_data = resp.json()
            file_id = file_data.get("id")
            if not file_id:
                logger.warning("LlamaSheets: no file_id in upload response")
                return None

            # b) Create parsing job
            job_resp = await client.post(
                f"{SHEETS_BASE}/jobs",
                headers={**headers, "Content-Type": "application/json"},
                json={
                    "file_id": file_id,
                    "config": {"generate_additional_metadata": True},
                },
            )
            job_resp.raise_for_status()
            job_data = job_resp.json()
            job_id = job_data.get("id")
            if not job_id:
                logger.warning("LlamaSheets: no job_id in create response")
                return None

            # c) Poll for completion
            for _ in range(60):
                poll_resp = await client.get(
                    f"{SHEETS_BASE}/jobs/{job_id}",
                    headers=headers,
                    params={"include_results": "true"},
                )
                poll_resp.raise_for_status()
                result = poll_resp.json()
                status = result.get("status", "").upper()
                if status in ("SUCCESS", "PARTIAL_SUCCESS"):
                    # d) Fetch Parquet URLs for each region
                    regions = result.get("regions") or []
                    for region in regions:
                        rid = region.get("region_id")
                        if not rid:
                            continue
                        try:
                            rt_resp = await client.get(
                                f"{SHEETS_BASE}/jobs/{job_id}/regions/{rid}/result/table",
                                headers=headers,
                            )
                            if rt_resp.status_code == 200:
                                rt_data = rt_resp.json()
                                region["parquet_url"] = rt_data.get("url")
                        except Exception:
                            pass
                    return result
                if status in ("ERROR", "FAILURE"):
                    logger.warning("LlamaSheets job failed: %s", result.get("errors"))
                    return None
                await asyncio.sleep(3)

            logger.warning("LlamaSheets: job timed out")
            return None

    except Exception as e:
        logger.warning("LlamaSheets parse failed: %s", e)
        return None
