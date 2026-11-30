"""FastAPI endpoints for creating, polling, regenerating, and downloading generations."""

import io
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.schemas.generation import (
    CreateGenerationResponse,
    GenerationResultsResponse,
    GenerationStatusResponse,
    RegenerateSlideResponse,
)
from app.schemas.request import RegenerateSlideRequest
from app.services.generation_service import GenerationService

router = APIRouter(prefix="/api/generations", tags=["generations"])


@router.post("", response_model=CreateGenerationResponse, status_code=202)
async def create_generation(
    content: str = Form(...),
    content_type: str = Form(...),
    image_count: int = Form(...),
    reference_images: Optional[list[UploadFile]] = File(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> CreateGenerationResponse:
    service = GenerationService(session)
    return await service.create_generation(
        content=content,
        content_type=content_type,
        image_count=image_count,
        reference_files=reference_images,
    )


@router.get("/{generation_id}", response_model=GenerationStatusResponse)
async def get_generation_status(
    generation_id: str,
    session: AsyncSession = Depends(get_db_session),
) -> GenerationStatusResponse:
    service = GenerationService(session)
    return await service.get_status(generation_id)


@router.get("/{generation_id}/results", response_model=GenerationResultsResponse)
async def get_generation_results(
    generation_id: str,
    session: AsyncSession = Depends(get_db_session),
) -> GenerationResultsResponse:
    service = GenerationService(session)
    return await service.get_results(generation_id)


@router.post(
    "/{generation_id}/slides/{slide_number}/regenerate",
    response_model=RegenerateSlideResponse,
    status_code=202,
)
async def regenerate_slide(
    generation_id: str,
    slide_number: int,
    body: Optional[RegenerateSlideRequest] = None,
    session: AsyncSession = Depends(get_db_session),
) -> RegenerateSlideResponse:
    service = GenerationService(session)
    return await service.regenerate_slide(
        generation_id=generation_id,
        slide_number=slide_number,
        correction_instructions=body.correction_instructions if body else None,
    )


@router.get("/{generation_id}/download")
async def download_all_images(
    generation_id: str,
    session: AsyncSession = Depends(get_db_session),
) -> StreamingResponse:
    service = GenerationService(session)
    zip_bytes = await service.create_zip_download(generation_id)
    return StreamingResponse(
        io.BytesIO(zip_bytes),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{generation_id}_images.zip"'
        },
    )
