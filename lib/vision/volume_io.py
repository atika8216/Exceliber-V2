"""Upload bytes to a Unity Catalog Volume using the Files API."""

from __future__ import annotations

import io
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from databricks.sdk import WorkspaceClient

logger = logging.getLogger(__name__)


def upload_bytes_to_volume(
    client: "WorkspaceClient",
    volume_path: str,
    filename: str,
    data: bytes,
    overwrite: bool = True,
) -> str:
    """Upload raw bytes to a Volume folder.

    Parameters
    ----------
    client : WorkspaceClient
        Authenticated workspace client.
    volume_path : str
        Absolute volume folder, e.g. ``/Volumes/cat/sch/vol/job-id/``
    filename : str
        Target filename within the folder.
    data : bytes
        File contents.
    overwrite : bool, default True
        Whether to overwrite the file if it already exists.

    Returns
    -------
    str
        The absolute file path on the Volume.
    """
    if not volume_path.startswith("/Volumes/"):
        raise ValueError(
            f"volume_path must start with '/Volumes/' (got {volume_path!r})"
        )
    folder = volume_path.rstrip("/")
    target = f"{folder}/{filename}"

    client.files.upload(file_path=target, contents=io.BytesIO(data), overwrite=overwrite)
    logger.info("Uploaded %d bytes -> %s", len(data), target)
    return target
