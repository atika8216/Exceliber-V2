from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ConnectionType(str, Enum):
    LOCAL = "local"
    SHAREPOINT = "sharepoint"
    SFTP = "sftp"
    DATABRICKS_VOLUME = "databricks_volume"


class Connection(BaseModel):
    id: str
    name: str
    type: ConnectionType
    config: dict = Field(default_factory=dict, description="Connection-specific configuration")
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_used: Optional[datetime] = None
    is_active: bool = True


class SharePointConfig(BaseModel):
    tenant_id: str
    client_id: str
    site_url: str
    folder_path: str = "/"


class SFTPConfig(BaseModel):
    host: str
    port: int = 22
    username: str
    key_path: Optional[str] = None


class VolumeConfig(BaseModel):
    catalog: str
    schema_name: str = Field(alias="schema")
    volume: str
    path: str = "/"
