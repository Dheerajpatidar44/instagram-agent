"""FastAPI endpoint for streaming generated image files securely."""

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import require_admin_auth
from app.database.session import get_db_session
from app.services.generation_service import GenerationService

router = APIRouter(
    prefix="/api/images",
    tags=["images"],
    dependencies=[Depends(require_admin_auth)],
)


@router.get("/{image_id}")
async def get_image(
    image_id: str,
    download: bool = Query(default=False),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    service = GenerationService(session)
    image_bytes, slide_number = await service.get_image_bytes(image_id)
    filename = f"slide_{slide_number:02d}.png"
    headers = (
        {"Content-Disposition": f'attachment; filename="{filename}"'}
        if download
        else {"Cache-Control": "no-cache"}
    )
    return Response(
        content=image_bytes,
        media_type="image/png",
        headers=headers,
    )
