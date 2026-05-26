"""
Databricks Volumes file connector.

Browse and download Excel files from Unity Catalog Volumes.
Upload Parquet exports back to Volumes for governed storage.
"""

import io
import logging
import os
from typing import Optional

from server.config import get_workspace_client

logger = logging.getLogger(__name__)

EXCEL_EXTENSIONS = {".xlsx", ".xls", ".xlsm", ".csv"}


async def list_volumes(catalog: str, schema: str) -> list[dict]:
    """List available volumes in a schema."""
    try:
        client = get_workspace_client()
        volumes = client.volumes.list(catalog_name=catalog, schema_name=schema)
        return [
            {
                "name": v.name,
                "full_name": v.full_name,
                "volume_type": str(v.volume_type) if v.volume_type else None,
                "comment": v.comment,
            }
            for v in volumes
        ]
    except Exception as e:
        logger.error(f"Failed to list volumes in {catalog}.{schema}: {e}")
        raise


async def list_files(catalog: str, schema: str, volume: str, path: str = "/") -> list[dict]:
    """List files in a volume path, filtering for Excel-compatible types."""
    try:
        client = get_workspace_client()
        volume_path = f"/Volumes/{catalog}/{schema}/{volume}{path}"
        entries = client.files.list_directory_contents(volume_path)

        files = []
        for entry in entries:
            name = entry.path.rsplit("/", 1)[-1] if entry.path else ""
            ext = os.path.splitext(name)[1].lower()
            is_dir = entry.is_directory if hasattr(entry, "is_directory") else False

            if is_dir or ext in EXCEL_EXTENSIONS:
                files.append({
                    "name": name,
                    "path": entry.path,
                    "is_directory": is_dir,
                    "size": getattr(entry, "file_size", None),
                    "modified_at": str(getattr(entry, "last_modified", "")) if hasattr(entry, "last_modified") else None,
                })

        return files
    except Exception as e:
        logger.error(f"Failed to list files in volume {catalog}.{schema}.{volume}{path}: {e}")
        raise


async def download_file(
    catalog: str,
    schema: str,
    volume: str,
    file_path: str,
    local_path: str,
) -> str:
    """Download a file from a Databricks Volume to local storage."""
    try:
        client = get_workspace_client()
        volume_file_path = f"/Volumes/{catalog}/{schema}/{volume}/{file_path.lstrip('/')}"

        response = client.files.download(volume_file_path)
        with open(local_path, "wb") as f:
            for chunk in response.contents:
                f.write(chunk)

        logger.info(f"Downloaded {volume_file_path} -> {local_path}")
        return local_path
    except Exception as e:
        logger.error(f"Failed to download from volume: {e}")
        raise


async def upload_file(
    local_path: str,
    catalog: str,
    schema: str,
    volume: str,
    file_path: str,
) -> str:
    """Upload a local file to a Databricks Volume."""
    try:
        client = get_workspace_client()
        volume_file_path = f"/Volumes/{catalog}/{schema}/{volume}/{file_path.lstrip('/')}"

        with open(local_path, "rb") as f:
            client.files.upload(volume_file_path, io.BytesIO(f.read()), overwrite=True)

        logger.info(f"Uploaded {local_path} -> {volume_file_path}")
        return volume_file_path
    except Exception as e:
        logger.error(f"Failed to upload to volume: {e}")
        raise
