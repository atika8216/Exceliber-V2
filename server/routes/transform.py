import logging
import os

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from server.config import EXPORT_DIR
from server.llm import (
    explain_transform,
    generate_excel_export_code,
    generate_transform_code,
    refine_transform_code,
)
from server.services.code_executor import (
    execute_excel_export,
    execute_python_code,
    validate_code,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/transform", tags=["transform"])


class TransformRequest(BaseModel):
    description: str
    file_info: list[dict]
    job_ids: list[str] = []


class ExecuteRequest(BaseModel):
    code: str
    job_ids: list[str] = []


class ValidateRequest(BaseModel):
    code: str


class ExplainRequest(BaseModel):
    code: str


class RefineRequest(BaseModel):
    code: str
    feedback: str


class ExportExcelRequest(BaseModel):
    code: str
    job_ids: list[str] = []


@router.post("/generate")
async def generate_code(request: TransformRequest):
    try:
        code = await generate_transform_code(request.description, request.file_info)
        return {"code": code}
    except Exception as e:
        logger.error(f"Code generation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/execute")
async def execute_code(request: ExecuteRequest):
    try:
        result = await execute_python_code(request.code, request.job_ids)
        return result
    except Exception as e:
        logger.error(f"Code execution failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/validate")
async def validate_transform(request: ValidateRequest):
    valid, error = validate_code(request.code)
    return {"valid": valid, "error": error if not valid else None}


@router.post("/explain")
async def explain_code(request: ExplainRequest):
    try:
        explanation = await explain_transform(request.code)
        return {"explanation": explanation}
    except Exception as e:
        logger.error(f"Explain failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/refine")
async def refine_code(request: RefineRequest):
    try:
        code = await refine_transform_code(request.code, request.feedback)
        return {"code": code}
    except Exception as e:
        logger.error(f"Refine failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/export-excel")
async def export_excel(request: ExportExcelRequest):
    try:
        export_code = await generate_excel_export_code(request.code)
        result = await execute_excel_export(
            request.code, export_code, request.job_ids
        )
        return result
    except Exception as e:
        logger.error(f"Excel export failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/download/{filename}")
async def download_excel(filename: str):
    if ".." in filename or "/" in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    file_path = os.path.join(EXPORT_DIR, filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Export file not found")
    return FileResponse(
        file_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=filename,
    )
