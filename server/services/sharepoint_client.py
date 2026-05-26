"""
SharePoint file connector via Microsoft Graph API.

Uses httpx for async HTTP calls. Supports OAuth2 client credentials flow,
file listing, and file download.
"""

import logging
import time
from typing import Optional
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

GRAPH_BASE = "https://graph.microsoft.com/v1.0"
TOKEN_URL_TEMPLATE = "https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
EXCEL_EXTENSIONS = (".xlsx", ".xls", ".csv")


class SharePointClient:
    """Connect to SharePoint and download Excel files via Microsoft Graph API."""

    def __init__(self, tenant_id: str, client_id: str, client_secret: str):
        self.tenant_id = tenant_id
        self.client_id = client_id
        self.client_secret = client_secret
        self._token: Optional[str] = None
        self._token_expires_at: float = 0.0

    async def _ensure_token(self) -> str:
        """Obtain or refresh OAuth2 access token. Caches until near expiry."""
        if self._token and time.time() < self._token_expires_at - 60:
            return self._token

        token_url = TOKEN_URL_TEMPLATE.format(tenant_id=self.tenant_id)
        data = {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "scope": "https://graph.microsoft.com/.default",
        }

        async with httpx.AsyncClient() as client:
            resp = await client.post(token_url, data=data)
            resp.raise_for_status()
            body = resp.json()

        self._token = body["access_token"]
        expires_in = body.get("expires_in", 3600)
        self._token_expires_at = time.time() + expires_in
        logger.debug("SharePoint token obtained, expires in %s seconds", expires_in)
        return self._token

    def _get_site_path_from_url(self, site_url: str) -> str:
        """Extract hostname and server-relative path from SharePoint URL for Graph API."""
        parsed = urlparse(site_url)
        hostname = parsed.netloc
        path = parsed.path.rstrip("/") or "/"
        return f"{hostname}:{path}"

    async def get_site_id(self, site_url: str) -> str:
        """Resolve a SharePoint URL to a site ID via Graph API."""
        token = await self._ensure_token()
        site_path = self._get_site_path_from_url(site_url)
        url = f"{GRAPH_BASE}/sites/{site_path}"

        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {token}"})
            resp.raise_for_status()
            data = resp.json()

        return data["id"]

    async def authenticate(self) -> str:
        """Obtain OAuth2 access token from Azure AD."""
        return await self._ensure_token()

    async def list_files(self, site_url: str, folder_path: str = "/") -> list[dict]:
        """List Excel files in a SharePoint folder."""
        token = await self._ensure_token()
        site_id = await self.get_site_id(site_url)

        path = folder_path.strip("/") or ""
        if path:
            path_for_api = f"/{path}"
        else:
            path_for_api = ""

        url = f"{GRAPH_BASE}/sites/{site_id}/drive/root:{path_for_api}:/children"

        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {token}"})
            resp.raise_for_status()
            data = resp.json()

        items = data.get("value", [])
        result = []
        for item in items:
            name = item.get("name", "")
            if item.get("file"):
                ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
                if ext not in EXCEL_EXTENSIONS:
                    continue
                result.append({
                    "name": name,
                    "size": item.get("size", 0),
                    "modified_at": item.get("lastModifiedDateTime"),
                    "download_url": item.get("@microsoft.graph.downloadUrl"),
                    "id": item.get("id"),
                })
            elif item.get("folder"):
                result.append({
                    "name": name,
                    "size": None,
                    "modified_at": item.get("lastModifiedDateTime"),
                    "download_url": None,
                    "id": item.get("id"),
                    "is_folder": True,
                })

        return result

    async def download_file(self, site_url: str, file_path: str, local_path: str) -> str:
        """Download a file from SharePoint to local storage."""
        token = await self._ensure_token()
        site_id = await self.get_site_id(site_url)

        path_for_api = f"/{file_path.lstrip('/')}" if file_path.strip("/") else ""

        url = f"{GRAPH_BASE}/sites/{site_id}/drive/root:{path_for_api}:/content"

        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {token}"})
            resp.raise_for_status()
            content = resp.content

        with open(local_path, "wb") as f:
            f.write(content)

        logger.info("Downloaded SharePoint file to %s", local_path)
        return local_path
