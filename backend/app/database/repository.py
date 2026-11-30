"""Database repository operations for generations, images, and references."""

import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database.models import (
    GenerationImageRecord,
    GenerationRecord,
    ReferenceRecord,
)
from app.utils.file_utils import generate_prefixed_id


class GenerationRepository:
    """Encapsulates async SQLAlchemy CRUD operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_generation(
        self,
        *,
        generation_id: str,
        original_input: str,
        content_type: str,
        image_count: int,
    ) -> GenerationRecord:
        record = GenerationRecord(
            id=generation_id,
            original_input=original_input,
            content_type=content_type,
            image_count=image_count,
            status="queued",
            current_stage="Preparing content",
            progress=0,
        )
        self.session.add(record)

        for slide_num in range(1, image_count + 1):
            img_record = GenerationImageRecord(
                id=generate_prefixed_id("img"),
                generation_id=generation_id,
                slide_number=slide_num,
                status="pending",
            )
            self.session.add(img_record)

        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def get_generation(self, generation_id: str) -> Optional[GenerationRecord]:
        stmt = (
            select(GenerationRecord)
            .where(GenerationRecord.id == generation_id)
            .options(
                selectinload(GenerationRecord.images),
                selectinload(GenerationRecord.references),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def update_generation_status(
        self,
        generation_id: str,
        *,
        status: Optional[str] = None,
        current_stage: Optional[str] = None,
        progress: Optional[int] = None,
        error: Optional[str] = None,
    ) -> None:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return
        if status is not None:
            record.status = status
        if current_stage is not None:
            record.current_stage = current_stage
        if progress is not None:
            record.progress = max(0, min(100, progress))
        if error is not None:
            record.error = error
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def save_generation_plans(
        self,
        generation_id: str,
        *,
        content_plan: dict[str, Any],
        design_system: dict[str, Any],
        visual_plans: list[dict[str, Any]],
    ) -> None:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return
        record.plans_json = json.dumps(
            {
                "content_plan": content_plan,
                "design_system": design_system,
                "visual_plans": visual_plans,
            },
            ensure_ascii=False,
        )
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def save_generation_qc(
        self, generation_id: str, qc_data: dict[str, Any]
    ) -> None:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return
        record.qc_json = json.dumps(qc_data, ensure_ascii=False)
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def update_slide_image(
        self,
        generation_id: str,
        slide_number: int,
        *,
        status: Optional[str] = None,
        prompt: Optional[str] = None,
        original_generated_path: Optional[str] = None,
        final_image_path: Optional[str] = None,
        qc_result: Optional[dict[str, Any]] = None,
        error: Optional[str] = None,
        clear_error: bool = False,
    ) -> Optional[GenerationImageRecord]:
        stmt = select(GenerationImageRecord).where(
            GenerationImageRecord.generation_id == generation_id,
            GenerationImageRecord.slide_number == slide_number,
        )
        result = await self.session.execute(stmt)
        record = result.scalar_one_or_none()
        if not record:
            return None

        if status is not None:
            record.status = status
        if prompt is not None:
            record.prompt = prompt
        if original_generated_path is not None:
            record.original_generated_path = original_generated_path
        if final_image_path is not None:
            record.final_image_path = final_image_path
        if qc_result is not None:
            record.qc_result = json.dumps(qc_result)
        if clear_error:
            record.error = None
        elif error is not None:
            record.error = error
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def save_generation_plans(
        self,
        generation_id: str,
        *,
        content_plan: dict[str, Any],
        design_system: dict[str, Any],
        visual_plans: list[dict[str, Any]],
    ) -> None:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return
        record.plans_json = json.dumps(
            {
                "content_plan": content_plan,
                "design_system": design_system,
                "visual_plans": visual_plans,
            },
            ensure_ascii=False,
        )
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def save_generation_qc(
        self, generation_id: str, qc_data: dict[str, Any]
    ) -> None:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return
        record.qc_json = json.dumps(qc_data, ensure_ascii=False)
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def get_image_by_id(self, image_id: str) -> Optional[GenerationImageRecord]:
        stmt = select(GenerationImageRecord).where(GenerationImageRecord.id == image_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_generation_images(
        self, generation_id: str
    ) -> list[GenerationImageRecord]:
        stmt = (
            select(GenerationImageRecord)
            .where(GenerationImageRecord.generation_id == generation_id)
            .order_by(GenerationImageRecord.slide_number)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def add_reference_record(
        self,
        *,
        reference_id: str,
        generation_id: str,
        filename: str,
        file_path: str,
        role: Optional[str] = None,
        description: Optional[str] = None,
        preservation_instructions: Optional[str] = None,
    ) -> ReferenceRecord:
        record = ReferenceRecord(
            id=reference_id,
            generation_id=generation_id,
            filename=filename,
            file_path=file_path,
            role=role,
            description=description,
            preservation_instructions=preservation_instructions,
        )
        self.session.add(record)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def update_reference_metadata(
        self,
        reference_id: str,
        *,
        role: str,
        description: str,
        preservation_instructions: str,
    ) -> None:
        record = await self.session.get(ReferenceRecord, reference_id)
        if not record:
            return
        record.role = role
        record.description = description
        record.preservation_instructions = preservation_instructions
        await self.session.commit()

    async def get_references(self, generation_id: str) -> list[ReferenceRecord]:
        stmt = select(ReferenceRecord).where(
            ReferenceRecord.generation_id == generation_id
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_generations(
        self,
        *,
        content_type: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[GenerationRecord], int]:
        base_filter = []
        if content_type in ("carousel", "story"):
            base_filter.append(GenerationRecord.content_type == content_type)

        count_stmt = select(func.count()).select_from(GenerationRecord)
        if base_filter:
            count_stmt = count_stmt.where(*base_filter)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        stmt = (
            select(GenerationRecord)
            .where(*base_filter)
            .options(selectinload(GenerationRecord.images))
            .order_by(GenerationRecord.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all()), total

    async def delete_generation(self, generation_id: str) -> bool:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return False
        await self.session.delete(record)
        await self.session.commit()
        return True
