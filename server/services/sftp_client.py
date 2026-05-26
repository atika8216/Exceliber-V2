"""
SFTP file connector via Paramiko.

Uses paramiko for SSH/SFTP. Blocking calls run via asyncio.to_thread for async compatibility.
Paramiko is imported lazily so the app starts without it installed.
"""

import asyncio
import logging
import stat
from typing import Any, Optional

logger = logging.getLogger(__name__)

EXCEL_EXTENSIONS = (".xlsx", ".xls", ".csv")


def _get_paramiko():
    try:
        import paramiko
        return paramiko
    except ImportError:
        raise ImportError(
            "paramiko is required for SFTP connections. Install it with: pip install paramiko"
        )


class SFTPClient:
    """Connect to SFTP servers and download Excel files."""

    def __init__(
        self,
        host: str,
        port: int = 22,
        username: str = "",
        password: Optional[str] = None,
        key_path: Optional[str] = None,
    ):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.key_path = key_path
        self._ssh: Any = None
        self._sftp: Any = None

    def _connect_sync(self) -> None:
        paramiko = _get_paramiko()
        self._ssh = paramiko.SSHClient()
        self._ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        kwargs: dict = {
            "hostname": self.host,
            "port": self.port,
            "username": self.username,
        }
        if self.key_path:
            kwargs["key_filename"] = self.key_path
        if self.password:
            kwargs["password"] = self.password

        self._ssh.connect(**kwargs)
        self._sftp = self._ssh.open_sftp()
        logger.info("SFTP connected to %s:%s", self.host, self.port)

    async def connect(self) -> None:
        await asyncio.to_thread(self._connect_sync)

    def _list_files_sync(self, remote_path: str) -> list[dict]:
        if not self._sftp:
            raise RuntimeError("SFTP not connected")
        entries = self._sftp.listdir_attr(remote_path)
        result = []
        for attr in entries:
            name = attr.filename
            full_path = f"{remote_path.rstrip('/')}/{name}"
            if stat.S_ISDIR(attr.st_mode):
                result.append({
                    "name": name,
                    "size": None,
                    "modified_at": attr.st_mtime,
                    "is_folder": True,
                    "path": full_path,
                })
            else:
                ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
                if ext not in EXCEL_EXTENSIONS:
                    continue
                result.append({
                    "name": name,
                    "size": attr.st_size,
                    "modified_at": attr.st_mtime,
                    "is_folder": False,
                    "path": full_path,
                })
        return result

    async def list_files(self, remote_path: str = "/") -> list[dict]:
        return await asyncio.to_thread(self._list_files_sync, remote_path)

    def _download_file_sync(self, remote_path: str, local_path: str) -> str:
        if not self._sftp:
            raise RuntimeError("SFTP not connected")
        self._sftp.get(remote_path, local_path)
        logger.info("Downloaded SFTP file to %s", local_path)
        return local_path

    async def download_file(self, remote_path: str, local_path: str) -> str:
        return await asyncio.to_thread(self._download_file_sync, remote_path, local_path)

    def _disconnect_sync(self) -> None:
        if self._sftp:
            self._sftp.close()
            self._sftp = None
        if self._ssh:
            self._ssh.close()
            self._ssh = None
        logger.info("SFTP disconnected from %s", self.host)

    async def disconnect(self) -> None:
        await asyncio.to_thread(self._disconnect_sync)
