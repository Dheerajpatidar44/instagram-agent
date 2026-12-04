"""LangGraph workflow tests covering valid, invalid, partial, retryable, non-retryable, and QC correction paths."""

from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.config import get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.graph.nodes import WorkflowNodes
from app.graph.state import GenerationState
from app.graph.workflow import build_generation_workflow
from app.schemas.content_plan import ContentAnalysisAndPlan, ContentPlan, ContentUnderstanding, SlidePlan
from app.schemas.design_system import ColorPalette, DesignSystem
from app.schemas.quality import QualityReview, SlideReview
from app.schemas.visual_plan import DesignAndVisualPlanBundle, SlideVisualPlan
from app.services.gemini_service import GeminiService
from app.services.image_generation_service import ImageGenerationService
from app.services.storage_service import StorageService
from app.utils.errors import AIAPIError, ErrorCategory


def _make_non_blank_png_bytes(size: tuple[int, int] = (1080, 1350)) -> bytes:
    import io

    img = Image.new("RGB", size, (25, 35, 55))
    draw = ImageDraw.Draw(img)
    for y in range(0, size[1], 6):
        draw.line([(0, y), (size[0], y)], fill=(25 + (y % 55), 35 + (y % 45), 55 + (y % 70)))
    draw.ellipse([240, 320, 840, 920], fill=(210, 140, 70))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def _seed_generation(gen_id: str, count: int = 2, content_type: str = "carousel") -> None:
    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.create_generation(
            generation_id=gen_id,
            original_input="Test topic for workflow",
            content_type=content_type,
            image_count=count,
        )


def _base_state(gen_id: str, count: int = 2, content_input: str = "Startup storytelling tips") -> GenerationState:
    return {
        "generation_id": gen_id,
        "original_input": content_input,
        "content_type": "carousel",
        "requested_image_count": count,
        "reference_images": [],
        "errors": [],
        "fatal_error": None,
        "status": "processing",
        "current_stage": "Preparing content",
        "progress": 0,
    }


@pytest.mark.asyncio
async def test_workflow_invalid_input_aborts_cleanly(initialized_db):
    gen_id = "gen_invalid"
    await _seed_generation(gen_id, count=2)
    wf = build_generation_workflow()
    result = await wf.ainvoke(_base_state(gen_id, count=2, content_input="hi"))
    assert result["status"] == "failed"
    assert result["fatal_error"] is not None


@pytest.mark.asyncio
async def test_workflow_partial_failure_and_non_retryable_safety(initialized_db):
    gen_id = "gen_partial"
    await _seed_generation(gen_id, count=2)

    storage = StorageService()
    settings = get_settings()

    class PartialFailImageService(ImageGenerationService):
        async def generate(self, payload, *, model_id=None):
            if payload.slide_number == 2:
                raise AIAPIError(
                    "Safety block",
                    user_message="Slide 2 blocked by safety filter.",
                    category=ErrorCategory.SAFETY_REJECTION,
                    retryable=False,
                    status_code=422,
                )
            return _make_non_blank_png_bytes()

    nodes = WorkflowNodes(
        settings=settings,
        storage=storage,
        image_gen=PartialFailImageService(storage, settings),
    )
    wf = build_generation_workflow(nodes)
    result = await wf.ainvoke(_base_state(gen_id, count=2))
    assert result["status"] == "partially_completed"
    assert result["image_generation_status"][1] == "completed"
    assert result["image_generation_status"][2] == "failed"


@pytest.mark.asyncio
async def test_workflow_fast_pipeline_skips_qc_by_default(initialized_db):
    gen_id = "gen_fast_default"
    await _seed_generation(gen_id, count=2)

    storage = StorageService()
    settings = get_settings()
    assert settings.enable_ai_quality_review is False

    planner_calls = {"count": 0}

    class CountingGemini(GeminiService):
        async def generate_structured(
            self,
            *,
            prompt,
            response_schema,
            model=None,
            image_paths=None,
            image_bytes_list=None,
            temperature=0.3,
            thinking_budget=None,
        ):
            planner_calls["count"] += 1
            return await super().generate_structured(
                prompt=prompt,
                response_schema=response_schema,
                model=model,
                image_paths=image_paths,
                image_bytes_list=image_bytes_list,
                temperature=temperature,
                thinking_budget=thinking_budget,
            )

    nodes = WorkflowNodes(
        settings=settings,
        storage=storage,
        gemini=CountingGemini(settings),
    )
    wf = build_generation_workflow(nodes)
    result = await wf.ainvoke(_base_state(gen_id, count=2))
    assert result["status"] == "completed"
    assert planner_calls["count"] == 1
    assert result["correction_attempts"] == 0
    assert result.get("quality_results") is None


@pytest.mark.asyncio
async def test_workflow_retry_and_quality_correction_loop(initialized_db, monkeypatch):
    monkeypatch.setenv("ENABLE_AI_QUALITY_REVIEW", "true")
    get_settings.cache_clear()
    gen_id = "gen_qc_fix"
    await _seed_generation(gen_id, count=2)

    storage = StorageService()
    settings = get_settings()
    attempts_per_slide: dict[int, int] = {1: 0, 2: 0}

    class RetryThenSucceedImageService(ImageGenerationService):
        async def generate(self, payload, *, model_id=None):
            attempts_per_slide[payload.slide_number] = attempts_per_slide.get(payload.slide_number, 0) + 1
            return _make_non_blank_png_bytes()

    class CorrectionRequestingGemini(GeminiService):
        async def generate_structured(
            self,
            *,
            prompt,
            response_schema,
            model=None,
            image_paths=None,
            image_bytes_list=None,
            temperature=0.3,
            thinking_budget=None,
        ):
            if response_schema is QualityReview:
                return QualityReview(
                    overall_status="needs_correction",
                    overall_score=6.8,
                    summary="Slide 2 artwork needs regeneration.",
                    issues=["Slide 2 artifact"],
                    slides=[
                        SlideReview(
                            slide_number=1,
                            status="pass",
                            score=9.0,
                            issues=[],
                            severity="low",
                            correction_action="none",
                        ),
                        SlideReview(
                            slide_number=2,
                            status="needs_correction",
                            score=6.0,
                            issues=["Minor background artifact"],
                            severity="medium",
                            correction_action="regenerate_image",
                            correction_instructions="Cleaner studio backdrop",
                        ),
                    ],
                )
            return await super().generate_structured(
                prompt=prompt,
                response_schema=response_schema,
                model=model,
                image_paths=image_paths,
                image_bytes_list=image_bytes_list,
                temperature=temperature,
                thinking_budget=thinking_budget,
            )

    nodes = WorkflowNodes(
        settings=settings,
        storage=storage,
        gemini=CorrectionRequestingGemini(settings),
        image_gen=RetryThenSucceedImageService(storage, settings),
    )
    wf = build_generation_workflow(nodes)
    result = await wf.ainvoke(_base_state(gen_id, count=2))

    assert result["status"] == "completed"
    assert result["correction_attempts"] == 1
    # Slide 1 passed (1 generation), Slide 2 was regenerated (2 generations)
    assert attempts_per_slide[1] == 1
    assert attempts_per_slide[2] == 2


@pytest.mark.asyncio
async def test_image_generation_retries_only_transient_errors(isolated_env: Path, monkeypatch):
    import io
    from app.services.image_generation_service import BaseImageModelAdapter, ModelCapabilities

    monkeypatch.setenv("DEV_MOCK_MODE", "false")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.setenv("MAX_API_RETRIES", "1")
    get_settings.cache_clear()

    settings = get_settings()
    storage = StorageService(settings)
    svc = ImageGenerationService(storage, settings)

    buf = io.BytesIO()
    Image.new("RGB", (200, 200), (50, 80, 120)).save(buf, format="PNG")
    valid_png = buf.getvalue()

    calls = {"transient": 0, "safety": 0}

    class FakeTransientAdapter(BaseImageModelAdapter):
        @property
        def capabilities(self):
            return ModelCapabilities("fake", True, ("4:5",))

        async def generate(self, payload, model_id):
            calls["transient"] += 1
            if calls["transient"] == 1:
                raise ConnectionError("503 Service unavailable")
            return valid_png

    monkeypatch.setattr(svc, "select_adapter", lambda _m=None: FakeTransientAdapter())
    payload = svc.build_request(
        generation_id="gen_retry",
        slide_number=1,
        prompt="Test",
        negative_prompt="",
        aspect_ratio="4:5",
        target_width=1080,
        target_height=1350,
    )
    saved = await svc.generate(payload)
    assert len(saved) > 0
    assert calls["transient"] == 2

    class FakeSafetyAdapter(BaseImageModelAdapter):
        @property
        def capabilities(self):
            return ModelCapabilities("fake", True, ("4:5",))

        async def generate(self, payload, model_id):
            calls["safety"] += 1
            raise AIAPIError(
                "Blocked by safety policy",
                user_message="Safety rejection",
                category=ErrorCategory.SAFETY_REJECTION,
                retryable=False,
                status_code=422,
            )

    monkeypatch.setattr(svc, "select_adapter", lambda _m=None: FakeSafetyAdapter())
    with pytest.raises(AIAPIError) as exc_info:
        await svc.generate(payload)
    assert exc_info.value.category == ErrorCategory.SAFETY_REJECTION
    assert calls["safety"] == 1  # never retried non-retryable error

