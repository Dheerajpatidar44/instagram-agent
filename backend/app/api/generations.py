"""FastAPI endpoints for creating, polling, regenerating, and downloading generations."""

import io
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import require_admin_auth
from app.database.session import get_db_session
from app.schemas.generation import (
    CreateGenerationResponse,
    DeleteGenerationResponse,
    GenerationResultsResponse,
    GenerationStatusResponse,
    ProjectListResponse,
    RegenerateSlideResponse,
)
from app.schemas.request import RegenerateSlideRequest
from app.services.generation_service import GenerationService

router = APIRouter(
    prefix="/api/generations",
    tags=["generations"],
    dependencies=[Depends(require_admin_auth)],
)


@router.get("", response_model=ProjectListResponse)
async def list_generations(
    content_type: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectListResponse:
    service = GenerationService(session)
    return await service.list_projects(
        content_type=content_type,
        limit=limit,
        offset=offset,
    )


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
        edit_current_image=body.edit_current_image if body else True,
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


@router.delete("/{generation_id}", response_model=DeleteGenerationResponse)
async def delete_generation(
    generation_id: str,
    session: AsyncSession = Depends(get_db_session),
) -> DeleteGenerationResponse:
    from app.services.strategist_service import cancel_background_task

    cancel_background_task(generation_id)
    service = GenerationService(session)
    return await service.delete_project(generation_id)
