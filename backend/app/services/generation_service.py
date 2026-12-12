"""Application-layer service coordinating generation lifecycle, results, ZIPs, and regeneration."""

import json
from typing import Iterable

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database.repository import GenerationRepository
from app.schemas.generation import (
    CreateGenerationResponse,
    DeleteGenerationResponse,
    GenerationResultsResponse,
    GenerationStatusResponse,
    ProjectListResponse,
    ProjectSummaryItem,
    RegenerateSlideResponse,
    SlideResultItem,
)
from app.schemas.news import NewsSourceSnapshot
from app.schemas.quality import QualityReview
from app.schemas.request import ContentType, NormalizedGenerationRequest
from app.services.news_research_service import NewsResearchService
from app.services.reference_service import ReferenceService
from app.services.storage_service import StorageService
from app.utils.errors import ConflictAppError, NotFoundAppError, ValidationAppError
from app.utils.file_utils import generate_prefixed_id
from app.workers.generation_worker import (
    run_generation_workflow,
    run_single_slide_regeneration,
)
from app.workers.job_manager import JobManager, get_job_manager


class GenerationService:
    """High-level service used by FastAPI endpoints."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        storage: StorageService | None = None,
        job_manager: JobManager | None = None,
    ) -> None:
        self.session = session
        self.repo = GenerationRepository(session)
        self.settings = settings or get_settings()
        self.storage = storage or StorageService(self.settings)
        self.reference_service = ReferenceService(self.storage, self.settings)
        self.job_manager = job_manager or get_job_manager()

    def validate_request_inputs(
        self,
        *,
        content: str,
        content_type: str,
        image_count: int,
    ) -> ContentType:
        cleaned_content = (content or "").strip()
        if len(cleaned_content) < 3:
            raise ValidationAppError("Please enter at least 3 characters describing what to create.")
        if len(cleaned_content) > self.settings.max_content_length:
            raise ValidationAppError(
                f"Content exceeds maximum length of {self.settings.max_content_length} characters."
            )

        normalized_type = (content_type or "").strip().lower()
        if normalized_type not in ("carousel", "story"):
            raise ValidationAppError("Content format must be either 'carousel' or 'story'.")

        min_count = 2 if normalized_type == "carousel" else 1
        max_count = 10
        if image_count < min_count or image_count > max_count:
            raise ValidationAppError(
                f"Number of images for {normalized_type} must be between {min_count} and {max_count}."
            )
        return normalized_type  # type: ignore[return-value]

    async def create_generation(
        self,
        *,
        content: str,
        content_type: str,
        image_count: int,
        reference_files: Iterable[UploadFile] | None = None,
    ) -> CreateGenerationResponse:
        validated_type = self.validate_request_inputs(
            content=content,
            content_type=content_type,
            image_count=image_count,
        )
        self.storage.ensure_ready()

        generation_id = generate_prefixed_id("gen")
        uploaded_refs = await self.reference_service.process_uploads(
            generation_id, reference_files
        )

        await self.repo.create_generation(
            generation_id=generation_id,
            original_input=content.strip(),
            content_type=validated_type,
            image_count=image_count,
        )
        for ref in uploaded_refs:
            await self.repo.add_reference_record(
                reference_id=ref.reference_id,
                generation_id=generation_id,
                filename=ref.original_filename,
                file_path=ref.file_path,
            )

        w, h = self.settings.get_dimensions(validated_type)
        normalized = NormalizedGenerationRequest(
            generation_id=generation_id,
            original_input=content.strip(),
            content_type=validated_type,
            requested_image_count=image_count,
            target_width=w,
            target_height=h,
            aspect_ratio=self.settings.get_aspect_ratio(validated_type),
            reference_files=uploaded_refs,
        )

        self.job_manager.enqueue(generation_id, run_generation_workflow(normalized))
        return CreateGenerationResponse(generation_id=generation_id, status="queued")

    async def create_news_generation(
        self,
        *,
        news_item_id: str,
        news_snapshot: NewsSourceSnapshot,
        content_type: ContentType,
        image_count: int,
        trigger_source: str = "telegram",
        telegram_chat_id: str | None = None,
    ) -> CreateGenerationResponse:
        """Create and enqueue a Story or Carousel generation anchored to a verified news story."""
        enriched_snapshot = news_snapshot
        official_image_bytes: bytes | None = None
        if content_type == "story" and self.settings.prefer_official_article_image:
            news_svc = NewsResearchService(settings=self.settings)
            enriched_snapshot, official_image_bytes = (
                await news_svc.enrich_selected_article(news_snapshot, fetch_image=True)
            )
        else:
            news_svc = NewsResearchService(settings=self.settings)
            enriched_snapshot, _ = await news_svc.enrich_selected_article(
                news_snapshot, fetch_image=False
            )

        facts_text = "\n".join(f"- {f}" for f in enriched_snapshot.verified_facts)
        content_brief = (
            f"Create an editorial Instagram {content_type} about this verified tech news:\n"
            f"Headline: {enriched_snapshot.title}\n"
            f"Verified Facts:\n{facts_text}"
        )
        validated_type = self.validate_request_inputs(
            content=content_brief,
            content_type=content_type,
            image_count=image_count,
        )
        self.storage.ensure_ready()

        generation_id = generate_prefixed_id("gen")
        await self.repo.create_generation(
            generation_id=generation_id,
            original_input=content_brief,
            content_type=validated_type,
            image_count=image_count,
            news_item_id=news_item_id,
            news_meta_json=enriched_snapshot.model_dump_json(),
            trigger_source=trigger_source,
            telegram_chat_id=telegram_chat_id,
            approval_status="pending_review" if trigger_source == "telegram" else "none",
        )

        w, h = self.settings.get_dimensions(validated_type)
        normalized = NormalizedGenerationRequest(
            generation_id=generation_id,
            original_input=content_brief,
            content_type=validated_type,
            requested_image_count=image_count,
            target_width=w,
            target_height=h,
            aspect_ratio=self.settings.get_aspect_ratio(validated_type),
            trigger_source=trigger_source,  # type: ignore[arg-type]
            telegram_chat_id=telegram_chat_id,
            news_item_id=news_item_id,
            news_meta=enriched_snapshot,
            official_image_bytes=official_image_bytes,
        )

        self.job_manager.enqueue(generation_id, run_generation_workflow(normalized))
        return CreateGenerationResponse(generation_id=generation_id, status="queued")

    async def get_status(self, generation_id: str) -> GenerationStatusResponse:
        record = await self.repo.get_generation(generation_id)
        if not record:
            raise NotFoundAppError(f"Generation '{generation_id}' was not found.")

        completed = sum(1 for img in record.images if img.status == "completed")
        failed = sum(1 for img in record.images if img.status == "failed")
        pending = max(0, record.image_count - completed - failed)
        errors = [e.strip() for e in (record.error or "").split(";") if e.strip()]

        return GenerationStatusResponse(
            generation_id=record.id,
            status=record.status,  # type: ignore[arg-type]
            current_stage=record.current_stage,
            progress=record.progress,
            content_type=record.content_type,
            requested_images=record.image_count,
            completed_images=completed,
            pending_images=pending,
            failed_images=failed,
            errors=errors,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def get_results(self, generation_id: str) -> GenerationResultsResponse:
        record = await self.repo.get_generation(generation_id)
        if not record:
            raise NotFoundAppError(f"Generation '{generation_id}' was not found.")

        plans_blob = json.loads(record.plans_json) if record.plans_json else {}
        content_plan = plans_blob.get("content_plan")
        design_system = plans_blob.get("design_system")
        visual_plans = plans_blob.get("visual_plans") or []
        qc_raw = json.loads(record.qc_json) if record.qc_json else None
        quality_results: QualityReview | None = None
        if qc_raw:
            try:
                quality_results = QualityReview.model_validate(qc_raw)
            except Exception:
                # Alternate QC schemas (e.g. Learning Stories) omit overall_status/overall_score/summary.
                quality_results = None

        slides_by_num = {
            s["slide_number"]: s
            for s in (content_plan or {}).get("slides", [])
            if isinstance(s, dict) and "slide_number" in s
        }
        visual_by_num = {
            v["slide_number"]: v
            for v in visual_plans
            if isinstance(v, dict) and "slide_number" in v
        }

        items: list[SlideResultItem] = []
        image_statuses: dict[int, str] = {}
        completed_count = 0
        failed_count = 0

        for img in sorted(record.images, key=lambda x: x.slide_number):
            image_statuses[img.slide_number] = img.status
            if img.status == "completed":
                completed_count += 1
            elif img.status == "failed":
                failed_count += 1

            qc_data = json.loads(img.qc_result) if img.qc_result else None
            image_url, download_url = self._build_slide_urls(img)

            slide_meta = slides_by_num.get(img.slide_number, {})
            visual_meta = visual_by_num.get(img.slide_number, {})

            items.append(
                SlideResultItem(
                    image_id=img.id,
                    slide_number=img.slide_number,
                    status=img.status,  # type: ignore[arg-type]
                    image_url=image_url,
                    download_url=download_url,
                    quality_status=(qc_data or {}).get("status"),
                    quality_score=(qc_data or {}).get("score"),
                    quality_issues=(qc_data or {}).get("issues") or [],
                    headline=slide_meta.get("headline"),
                    supporting_text=slide_meta.get("supporting_text"),
                    layout_type=visual_meta.get("layout_type"),
                    error=img.error,
                )
            )

        errors = [e.strip() for e in (record.error or "").split(";") if e.strip()]
        download_all_url = (
            f"/api/generations/{generation_id}/download" if completed_count > 0 else None
        )

        news_source = (
            NewsSourceSnapshot.model_validate_json(record.news_meta_json)
            if record.news_meta_json
            else None
        )

        return GenerationResultsResponse(
            generation_id=record.id,
            status=record.status,  # type: ignore[arg-type]
            current_stage=record.current_stage,
            content_type=record.content_type,
            requested_images=record.image_count,
            completed_images=completed_count,
            failed_images=failed_count,
            images=items,
            image_statuses=image_statuses,
            quality_results=quality_results,
            content_plan=content_plan,
            design_system=design_system,
            news_source=news_source,
            ig_caption=record.ig_caption,
            approval_status=record.approval_status,
            ig_publish_status=record.ig_publish_status,
            ig_media_id=record.ig_media_id,
            errors=errors,
            download_all_url=download_all_url,
        )

    async def regenerate_slide(
        self,
        *,
        generation_id: str,
        slide_number: int,
        correction_instructions: str | None = None,
        edit_current_image: bool = True,
    ) -> RegenerateSlideResponse:
        record = await self.repo.get_generation(generation_id)
        if not record:
            raise NotFoundAppError(f"Generation '{generation_id}' was not found.")

        if record.status in ("queued", "processing"):
            raise ConflictAppError(
                "Wait for the active generation workflow to finish before regenerating a single slide."
            )

        target_img = next((i for i in record.images if i.slide_number == slide_number), None)
        if not target_img:
            raise NotFoundAppError(
                f"Slide {slide_number} does not exist in generation '{generation_id}'."
            )

        job_key = f"{generation_id}_slide_{slide_number}"
        if self.job_manager.is_running(job_key):
            raise ConflictAppError(f"Slide {slide_number} is already regenerating.")

        await self.repo.update_slide_image(
            generation_id, slide_number, status="generating", clear_error=True
        )
        self.job_manager.enqueue(
            job_key,
            run_single_slide_regeneration(
                generation_id=generation_id,
                slide_number=slide_number,
                correction_instructions=correction_instructions,
                edit_current_image=edit_current_image,
                settings=self.settings,
            ),
        )
        return RegenerateSlideResponse(
            generation_id=generation_id,
            slide_number=slide_number,
            status="generating",
            message=f"Regenerating slide {slide_number}.",
        )

    async def create_zip_download(self, generation_id: str) -> bytes:
        record = await self.repo.get_generation(generation_id)
        if not record:
            raise NotFoundAppError(f"Generation '{generation_id}' was not found.")

        completed_entries: list[tuple[int, str]] = []
        for img in record.images:
            if img.status == "completed" and img.final_image_path:
                completed_entries.append((img.slide_number, img.final_image_path))

        return await self.storage.create_zip_bytes(completed_entries)

    @staticmethod
    def _build_slide_urls(img) -> tuple[str | None, str | None]:
        stored_uri = img.final_image_path or ""
        if not stored_uri:
            return None, None
        cache_ver = int(img.updated_at.timestamp()) if img.updated_at else 1
        if stored_uri.startswith("https://") or stored_uri.startswith("http://"):
            sep = "&" if "?" in stored_uri else "?"
            image_url = f"{stored_uri}{sep}v={cache_ver}"
        else:
            image_url = f"/api/images/{img.id}?v={cache_ver}"
        download_url = f"/api/images/{img.id}?download=true&v={cache_ver}"
        return image_url, download_url

    async def list_projects(
        self,
        *,
        content_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ProjectListResponse:
        normalized_filter = content_type.strip().lower() if content_type else None
        if normalized_filter and normalized_filter not in ("carousel", "story"):
            raise ValidationAppError("Filter content_type must be 'carousel' or 'story'.")

        records, total = await self.repo.list_generations(
            content_type=normalized_filter,
            limit=max(1, min(100, limit)),
            offset=max(0, offset),
        )

        items: list[ProjectSummaryItem] = []
        for record in records:
            plans_blob = json.loads(record.plans_json) if record.plans_json else {}
            content_plan = plans_blob.get("content_plan") or {}
            raw_title = (content_plan.get("title") or "").strip()
            fallback_title = " ".join(record.original_input.split())[:72]
            title = raw_title or (
                f"{fallback_title}..." if len(record.original_input.strip()) > 72 else fallback_title
            )
            prompt_preview = " ".join(record.original_input.split())[:140]

            completed_imgs = [i for i in record.images if i.status == "completed"]
            failed_imgs = [i for i in record.images if i.status == "failed"]
            first_completed = next(
                (i for i in sorted(completed_imgs, key=lambda x: x.slide_number) if i.final_image_path),
                None,
            )
            thumb_url = self._build_slide_urls(first_completed)[0] if first_completed else None

            items.append(
                ProjectSummaryItem(
                    generation_id=record.id,
                    title=title,
                    prompt_preview=prompt_preview,
                    content_type=record.content_type,
                    status=record.status,  # type: ignore[arg-type]
                    current_stage=record.current_stage,
                    requested_images=record.image_count,
                    completed_images=len(completed_imgs),
                    failed_images=len(failed_imgs),
                    thumbnail_url=thumb_url,
                    approval_status=record.approval_status,
                    ig_publish_status=record.ig_publish_status,
                    ig_media_id=record.ig_media_id,
                    created_at=record.created_at,
                    updated_at=record.updated_at,
                )
            )

        return ProjectListResponse(items=items, total=total)

    async def delete_project(self, generation_id: str) -> DeleteGenerationResponse:
        record = await self.repo.get_generation(generation_id)
        if not record:
            raise NotFoundAppError(f"Generation '{generation_id}' was not found.")
        if record.status in ("queued", "processing") or self.job_manager.is_running(generation_id):
            raise ConflictAppError("Cannot delete a project while generation is still active.")

        await self.storage.delete_generation_assets(generation_id)
        deleted = await self.repo.delete_generation(generation_id)
        return DeleteGenerationResponse(generation_id=generation_id, deleted=deleted)

    async def get_image_bytes(self, image_id: str) -> tuple[bytes, int]:
        img_record = await self.repo.get_image_by_id(image_id)
        if not img_record:
            raise NotFoundAppError(f"Image '{image_id}' not found.")
        if not img_record.final_image_path:
            raise NotFoundAppError("Image has not finished processing yet.")
        data = await self.storage.fetch_image_bytes(img_record.final_image_path)
        return data, img_record.slide_number
