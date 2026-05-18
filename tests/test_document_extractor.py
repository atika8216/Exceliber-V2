"""End-to-end test for the Document Intelligence orchestrator with mocked I/O."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import patch

import pytest

from lib.vision.ai_describe import DescribeResult
from lib.vision.models import SheetInventory, WorkbookInventory
from server.models.document import DocumentJobStatus, IngestRequest


@pytest.fixture
def base_request() -> IngestRequest:
    return IngestRequest(
        warehouse_id="wh1",
        target_catalog="my_cat",
        target_schema="my_sch",
        target_table="exceliber_documents",
        chunk_table="exceliber_document_chunks",
        inbox_volume="/Volumes/my_cat/my_sch/inbox",
        write_chunks=True,
    )


def _stub_workbook_inventory() -> WorkbookInventory:
    return WorkbookInventory(
        source_file="fake.xlsx",
        sheets=[
            SheetInventory(
                sheet_name="Form",
                cell_text={"A1": "Customer", "B1": "Acme"},
            )
        ],
    )


def _stub_describe_result() -> DescribeResult:
    return DescribeResult(
        summary="An order form for Acme.",
        title="Order Form",
        extracted={"customer": "Acme", "qty": 5},
        objects=[{"type": "checkbox", "anchor": "C3", "value": "checked"}],
        rag_chunks=[
            {"chunk_type": "summary", "text": "Order form for Acme.", "metadata": {}},
            {"chunk_type": "section", "text": "Quantity = 5", "metadata": {}},
        ],
        raw_response="ok",
    )


class _StubExecutor:
    def __init__(self):
        self.calls: list[dict] = []

    def execute_statement(self, **kwargs):
        self.calls.append(kwargs)

        class R:
            class status:
                class state:
                    value = "SUCCEEDED"
        return R()


class _StubFiles:
    def __init__(self):
        self.uploads: list[tuple[str, int]] = []

    def upload(self, file_path, contents, overwrite=True):
        contents.seek(0)
        data = contents.read()
        self.uploads.append((file_path, len(data)))


class _StubClient:
    def __init__(self):
        self.statement_execution = _StubExecutor()
        self.files = _StubFiles()


def test_full_pipeline_with_mocks(base_request):
    from server.services import document_extractor

    client = _StubClient()

    async def run():
        job = await document_extractor.create_job("order_form.xlsx", base_request)

        with patch("server.services.document_extractor.inventory_workbook",
                   return_value=_stub_workbook_inventory()), \
             patch("server.services.document_extractor.render_sheet_to_image",
                   return_value=b"PNGDATA" * 100), \
             patch("server.services.document_extractor.describe_image",
                   return_value=_stub_describe_result()), \
             patch("server.services.document_extractor.get_workspace_client",
                   return_value=client):
            await document_extractor.process_document_job(job, "fake.xlsx")

        return job

    job = asyncio.run(run())
    assert job.status == DocumentJobStatus.READY_FOR_PREVIEW
    assert job.result is not None
    assert job.result.title == "Order Form"
    assert job.result.summary.startswith("An order form")
    assert job.result.extracted == {"customer": "Acme", "qty": 5}
    assert len(job.result.objects) == 1
    assert job.result.objects[0].type == "checkbox"
    # Summary chunk + 2 model chunks = 3 total
    assert len(job.result.chunks) == 3
    assert job.result.rendered_volume_path.startswith("/Volumes/my_cat/my_sch/inbox/")


def test_load_to_delta_emits_expected_sql(base_request):
    from server.services import document_extractor

    client = _StubClient()

    async def run():
        job = await document_extractor.create_job("order_form.xlsx", base_request)

        with patch("server.services.document_extractor.inventory_workbook",
                   return_value=_stub_workbook_inventory()), \
             patch("server.services.document_extractor.render_sheet_to_image",
                   return_value=b"PNGDATA" * 100), \
             patch("server.services.document_extractor.describe_image",
                   return_value=_stub_describe_result()), \
             patch("server.services.document_extractor.get_workspace_client",
                   return_value=client):
            await document_extractor.process_document_job(job, "fake.xlsx")
            await document_extractor.load_to_delta(job)
        return job

    job = asyncio.run(run())
    assert job.status == DocumentJobStatus.COMPLETED

    statements = [c["statement"] for c in client.statement_execution.calls]
    # 1 documents DDL, 1 chunks DDL, 1 doc INSERT, N chunk INSERTs
    ddl = [s for s in statements if "CREATE TABLE IF NOT EXISTS" in s]
    assert len(ddl) == 2
    inserts = [s for s in statements if s.lstrip().startswith("INSERT INTO")]
    assert any("my_cat.my_sch.exceliber_documents" in s for s in inserts)
    assert any("my_cat.my_sch.exceliber_document_chunks" in s for s in inserts)


def test_pipeline_marks_failed_on_render_failure(base_request):
    from server.services import document_extractor

    client = _StubClient()

    async def run():
        job = await document_extractor.create_job("order_form.xlsx", base_request)
        with patch("server.services.document_extractor.inventory_workbook",
                   return_value=_stub_workbook_inventory()), \
             patch("server.services.document_extractor.render_sheet_to_image",
                   return_value=None), \
             patch("server.services.document_extractor.get_workspace_client",
                   return_value=client):
            await document_extractor.process_document_job(job, "fake.xlsx")
        return job

    job = asyncio.run(run())
    assert job.status == DocumentJobStatus.FAILED
    assert "renderer" in (job.error or "").lower()
