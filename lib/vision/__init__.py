"""Vision-based document intelligence — native Databricks AI Functions wrappers.

This sub-package powers Flow C (Document Intelligence). It is intentionally
free of FastAPI / server.* imports so it can be used standalone from a
notebook or batch job.

Modules
-------
errors           – Typed exceptions
models           – Pydantic v2 data models
object_inventory – Walk an Excel workbook for images, form controls, comments
volume_io        – Upload bytes to a Unity Catalog Volume
ai_describe      – ai_query multimodal wrapper (image + prompt -> JSON)
ai_parse_doc     – ai_parse_document wrapper for PDFs / Office docs
delta_writer     – Idempotent table provisioning + VARIANT-typed INSERTs
"""

from lib.vision.ai_describe import DescribeResult, build_ai_query_preview, describe_image
from lib.vision.ai_parse_doc import parse_document
from lib.vision.delta_writer import (
    ChunkRow,
    ensure_chunks_table,
    ensure_documents_table,
    insert_chunks,
    insert_document,
)
from lib.vision.errors import (
    InventoryParseError,
    UnsupportedRuntimeError,
    VisionError,
    VisionExtractionError,
)
from lib.vision.models import (
    CommentRef,
    FormControlRef,
    ImageRef,
    SheetInventory,
    WorkbookInventory,
)
from lib.vision.object_inventory import inventory_workbook
from lib.vision.volume_io import upload_bytes_to_volume

__all__ = [
    "ChunkRow",
    "CommentRef",
    "DescribeResult",
    "FormControlRef",
    "ImageRef",
    "InventoryParseError",
    "SheetInventory",
    "UnsupportedRuntimeError",
    "VisionError",
    "VisionExtractionError",
    "WorkbookInventory",
    "build_ai_query_preview",
    "describe_image",
    "ensure_chunks_table",
    "ensure_documents_table",
    "insert_chunks",
    "insert_document",
    "inventory_workbook",
    "parse_document",
    "upload_bytes_to_volume",
]
