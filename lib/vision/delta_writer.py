"""Idempotent Delta-table provisioning + VARIANT-typed INSERTs for Document Intelligence.

Two tables:
- ``{fqn}`` — one row per source document, with ``extracted`` and ``objects``
  stored as VARIANT for schema-free downstream queries.
- ``{chunks_fqn}`` — one row per RAG chunk, ready for Vector Search.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from databricks.sdk import WorkspaceClient

logger = logging.getLogger(__name__)


@dataclass
class ChunkRow:
    chunk_id: str
    chunk_type: str       # summary | section | object | field_group
    text: str
    metadata: dict


# ─────────────────────────────────────────────────────────────────────────────
# Table provisioning
# ─────────────────────────────────────────────────────────────────────────────

_DOCUMENTS_DDL = """\
CREATE TABLE IF NOT EXISTS {fqn} (
    doc_id               STRING NOT NULL,
    source_file          STRING NOT NULL,
    sheet_name           STRING,
    title                STRING,
    summary              STRING,
    extracted            VARIANT,
    objects              VARIANT,
    rendered_volume_path STRING,
    model_used           STRING,
    extraction_status    STRING,
    extraction_error     STRING,
    ingested_at          TIMESTAMP DEFAULT current_timestamp()
) USING DELTA
TBLPROPERTIES ('delta.enableChangeDataFeed' = 'true')
"""

_DOCUMENTS_DDL_FALLBACK = """\
CREATE TABLE IF NOT EXISTS {fqn} (
    doc_id               STRING NOT NULL,
    source_file          STRING NOT NULL,
    sheet_name           STRING,
    title                STRING,
    summary              STRING,
    extracted            STRING,
    objects              STRING,
    rendered_volume_path STRING,
    model_used           STRING,
    extraction_status    STRING,
    extraction_error     STRING,
    ingested_at          TIMESTAMP DEFAULT current_timestamp()
) USING DELTA
TBLPROPERTIES ('delta.enableChangeDataFeed' = 'true')
"""

_CHUNKS_DDL = """\
CREATE TABLE IF NOT EXISTS {fqn} (
    chunk_id       STRING NOT NULL,
    doc_id         STRING NOT NULL,
    chunk_type     STRING,
    chunk_text     STRING NOT NULL,
    chunk_metadata VARIANT,
    ingested_at    TIMESTAMP DEFAULT current_timestamp()
) USING DELTA
"""

_CHUNKS_DDL_FALLBACK = """\
CREATE TABLE IF NOT EXISTS {fqn} (
    chunk_id       STRING NOT NULL,
    doc_id         STRING NOT NULL,
    chunk_type     STRING,
    chunk_text     STRING NOT NULL,
    chunk_metadata STRING,
    ingested_at    TIMESTAMP DEFAULT current_timestamp()
) USING DELTA
"""


def ensure_documents_table(client: "WorkspaceClient", warehouse_id: str, fqn: str) -> bool:
    """Create the primary documents table if missing. Returns True if VARIANT
    was used, False if the warehouse rejected VARIANT and STRING was used instead.
    """
    _validate_fqn(fqn)
    try:
        client.statement_execution.execute_statement(
            warehouse_id=warehouse_id,
            statement=_DOCUMENTS_DDL.format(fqn=fqn),
            wait_timeout="30s",
        )
        return True
    except Exception as e:
        if _is_variant_error(e):
            logger.warning(
                "Warehouse does not support VARIANT; falling back to STRING columns for %s",
                fqn,
            )
            client.statement_execution.execute_statement(
                warehouse_id=warehouse_id,
                statement=_DOCUMENTS_DDL_FALLBACK.format(fqn=fqn),
                wait_timeout="30s",
            )
            return False
        raise


def ensure_chunks_table(client: "WorkspaceClient", warehouse_id: str, fqn: str) -> bool:
    """Create the RAG chunks sidecar table if missing. Same VARIANT/STRING fallback."""
    _validate_fqn(fqn)
    try:
        client.statement_execution.execute_statement(
            warehouse_id=warehouse_id,
            statement=_CHUNKS_DDL.format(fqn=fqn),
            wait_timeout="30s",
        )
        return True
    except Exception as e:
        if _is_variant_error(e):
            client.statement_execution.execute_statement(
                warehouse_id=warehouse_id,
                statement=_CHUNKS_DDL_FALLBACK.format(fqn=fqn),
                wait_timeout="30s",
            )
            return False
        raise


# ─────────────────────────────────────────────────────────────────────────────
# Inserts
# ─────────────────────────────────────────────────────────────────────────────

def insert_document(
    client: "WorkspaceClient",
    warehouse_id: str,
    fqn: str,
    *,
    doc_id: str,
    source_file: str,
    sheet_name: Optional[str],
    title: Optional[str],
    summary: Optional[str],
    extracted_json: str,
    objects_json: str,
    rendered_volume_path: Optional[str],
    model_used: str,
    extraction_status: str,
    extraction_error: Optional[str],
    use_variant: bool = True,
) -> None:
    """Insert one row into the documents table.

    JSON columns are passed through ``parse_json(?)`` when ``use_variant`` is True;
    otherwise inserted as raw STRING.
    """
    _validate_fqn(fqn)
    json_expr = "parse_json(?)" if use_variant else "?"
    statement = f"""\
INSERT INTO {fqn} (
    doc_id, source_file, sheet_name, title, summary,
    extracted, objects, rendered_volume_path, model_used,
    extraction_status, extraction_error
) VALUES (?, ?, ?, ?, ?, {json_expr}, {json_expr}, ?, ?, ?, ?)
"""
    parameters = [
        {"name": "p1", "value": doc_id, "type": "STRING"},
        {"name": "p2", "value": source_file, "type": "STRING"},
        _nullable("p3", sheet_name),
        _nullable("p4", title),
        _nullable("p5", summary),
        {"name": "p6", "value": extracted_json or "{}", "type": "STRING"},
        {"name": "p7", "value": objects_json or "[]", "type": "STRING"},
        _nullable("p8", rendered_volume_path),
        {"name": "p9", "value": model_used, "type": "STRING"},
        {"name": "p10", "value": extraction_status, "type": "STRING"},
        _nullable("p11", extraction_error),
    ]
    client.statement_execution.execute_statement(
        warehouse_id=warehouse_id,
        statement=statement,
        parameters=parameters,
        wait_timeout="30s",
    )


def insert_chunks(
    client: "WorkspaceClient",
    warehouse_id: str,
    fqn: str,
    doc_id: str,
    chunks: list[ChunkRow],
    use_variant: bool = True,
) -> int:
    """Insert N chunk rows. Returns the number inserted."""
    if not chunks:
        return 0
    _validate_fqn(fqn)
    json_expr = "parse_json(?)" if use_variant else "?"
    inserted = 0
    for c in chunks:
        statement = f"""\
INSERT INTO {fqn} (chunk_id, doc_id, chunk_type, chunk_text, chunk_metadata)
VALUES (?, ?, ?, ?, {json_expr})
"""
        parameters = [
            {"name": "p1", "value": c.chunk_id, "type": "STRING"},
            {"name": "p2", "value": doc_id, "type": "STRING"},
            {"name": "p3", "value": c.chunk_type, "type": "STRING"},
            {"name": "p4", "value": c.text, "type": "STRING"},
            {"name": "p5", "value": json.dumps(c.metadata or {}), "type": "STRING"},
        ]
        client.statement_execution.execute_statement(
            warehouse_id=warehouse_id,
            statement=statement,
            parameters=parameters,
            wait_timeout="30s",
        )
        inserted += 1
    return inserted


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

_FQN_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_\- ]*\.[A-Za-z0-9_][A-Za-z0-9_\- ]*\.[A-Za-z0-9_][A-Za-z0-9_\- ]*$")


def _validate_fqn(fqn: str) -> None:
    """Reject obviously bad table FQNs to keep SQL injection vectors closed."""
    if not _FQN_RE.match(fqn):
        raise ValueError(
            f"Invalid table FQN {fqn!r}; expected 'catalog.schema.table' with safe chars"
        )


def _nullable(name: str, value: Optional[str]) -> dict:
    if value is None:
        return {"name": name, "value": None, "type": "STRING"}
    return {"name": name, "value": value, "type": "STRING"}


def _is_variant_error(e: Exception) -> bool:
    msg = str(e).upper()
    return "VARIANT" in msg and ("UNKNOWN" in msg or "NOT SUPPORTED" in msg or "UNSUPPORTED" in msg or "SYNTAX" in msg)
