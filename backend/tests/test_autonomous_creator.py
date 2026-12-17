"""Unit & E2E tests for Autonomous AI Creator visual-first generation, reference modes, continuity, and QC."""

import io
from unittest.mock import AsyncMock, MagicMock

import pytest
from PIL import Image

from app.config import get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.prompts.strategist_visual import (
    build_autonomous_slide_image_prompt,
    build_creative_qc_prompt,
)
from app.schemas.strategist import (
    AutonomousPostPlan,
    AutonomousSlidePlan,
    CreativePostQCResult,
    ReferenceImageAnalysis,
)
from app.services.strategist_service import StrategistService
from app.utils.errors import AppError, ErrorCategory, ValidationAppError


def _make_png_bytes(width: int = 1080, height: int = 1350, color=(20, 40, 80)) -> bytes:
    img = Image.new("RGB", (width, height), color=color)
    # Draw non-uniform pixels so ImageValidator does not treat the fixture as blank
    for x in range(0, min(width, 200), 4):
        for y in range(0, min(height, 200), 4):
            img.putpixel((x, y), (240, 240, 240))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _attach_inmemory_storage(service: StrategistService) -> dict[str, bytes]:
    store: dict[str, bytes] = {}

    async def fake_upload_ref(gen_id: str, idx: int, raw: bytes) -> str:
        uri = f"memory://{gen_id}/ref_{idx}.png"
        store[uri] = raw
        return uri

    async def fake_upload_slide(gen_id: str, slide_num: int, raw: bytes) -> str:
        uri = f"memory://{gen_id}/slide_{slide_num}.png"
        store[uri] = raw
        return uri

    async def fake_fetch(uri: str) -> bytes:
        return store[uri]

    service.storage.ensure_ready = MagicMock()
    service.storage.upload_reference_bytes = AsyncMock(side_effect=fake_upload_ref)
    service.storage.upload_slide_bytes = AsyncMock(side_effect=fake_upload_slide)
    service.storage.fetch_image_bytes = AsyncMock(side_effect=fake_fetch)
    return store


def test_legacy_reference_role_normalization():
    assert StrategistService._normalize_reference_role("person") == "person"
    assert StrategistService._normalize_reference_role("template") == "template"
    assert StrategistService._normalize_reference_role("style") == "style"
    assert StrategistService._normalize_reference_role("creative_reference") == "style"
    assert StrategistService._normalize_reference_role(None) == "style"
    assert StrategistService._normalize_reference_role("unknown_legacy") == "style"


def test_validate_reference_items_errors():
    valid_png = _make_png_bytes(64, 64)

    with pytest.raises(ValidationAppError, match="At most 2"):
        StrategistService._validate_reference_items(
            [(valid_png, "a.png"), (valid_png, "b.png"), (valid_png, "c.png")]
        )

    with pytest.raises(ValidationAppError, match="10 MB"):
        StrategistService._validate_reference_items([(b"x" * (10 * 1024 * 1024 + 1), "big.png")])

    with pytest.raises(ValidationAppError, match="corrupted"):
        StrategistService._validate_reference_items([(b"not-an-image", "bad.png")])

    res = StrategistService._validate_reference_items([(valid_png, "ok.png")])
    assert len(res) == 1


@pytest.mark.asyncio
async def test_auto_reference_confidence_fallback(isolated_env):
    settings = get_settings()
    service = StrategistService(settings=settings)
    service.gemini = MagicMock()

    # Low confidence -> falls back to 'style'
    service.gemini.generate_structured = AsyncMock(
        return_value=ReferenceImageAnalysis(
            detected_mode="person",
            confidence=0.42,
            subject_or_layout_blueprint="Ambiguous silhouette",
            how_to_use="Use mood",
        )
    )
    role, _ = await service._analyze_reference_images(
        [_make_png_bytes(64, 64)], requested_mode="auto"
    )
    assert role == "style"

    # High confidence -> keeps detected mode
    service.gemini.generate_structured = AsyncMock(
        return_value=ReferenceImageAnalysis(
            detected_mode="template",
            confidence=0.91,
            subject_or_layout_blueprint="Header + hero + bottom CTA",
            how_to_use="Match layout",
        )
    )
    role_high, _ = await service._analyze_reference_images(
        [_make_png_bytes(64, 64)], requested_mode="auto"
    )
    assert role_high == "template"

    # Explicit mode overrides low/different detection
    role_explicit, _ = await service._analyze_reference_images(
        [_make_png_bytes(64, 64)], requested_mode="person"
    )
    assert role_explicit == "person"


@pytest.mark.asyncio
async def test_create_draft_rejects_invalid_reference_mode(isolated_env):
    service = StrategistService(settings=get_settings())
    with pytest.raises(ValidationAppError, match="Invalid reference_mode"):
        await service.create_autonomous_draft(
            topic_or_goal="Python Tips",
            reference_mode="invalid_mode",  # type: ignore[arg-type]
        )


@pytest.mark.asyncio
async def test_multi_reference_persistence_and_carousel_continuity(initialized_db):
    settings = get_settings().model_copy(update={"dev_mock_mode": False})
    service = StrategistService(settings=settings)
    _attach_inmemory_storage(service)

    plan = AutonomousPostPlan(
        domain="Python",
        title="3 Python Tricks",
        medium="carousel",
        overall_aesthetic="Clean bright studio editorial",
        slides=[
            AutonomousSlidePlan(
                slide_number=1,
                purpose="Hook cover",
                visual_direction="3D Python visual centerpiece",
                on_image_copy=["3 Python Tricks"],
                image_generation_prompt="3D studio illustration of Python code blocks floating in soft light.",
            ),
            AutonomousSlidePlan(
                slide_number=2,
                purpose="Tip 1",
                visual_direction="Minimalist studio scene",
                on_image_copy=["Use enumerate()"],
                image_generation_prompt="Clean studio illustration highlighting enumerate() in action.",
            ),
        ],
        instagram_caption="Save these 3 Python tricks!",
        hashtags=["#Python"],
        self_critique_note="Visual-first layout.",
    )

    async def fake_structured(*, response_schema, **kwargs):
        if response_schema is ReferenceImageAnalysis:
            return ReferenceImageAnalysis(
                detected_mode="template",
                confidence=0.95,
                subject_or_layout_blueprint="Top title zone + central 3D hero",
                how_to_use="Replicate layout",
            )
        if response_schema is AutonomousPostPlan:
            return plan
        if response_schema is CreativePostQCResult:
            # Verify QC receives generated slide + original refs (+ Slide 1 anchor on slide 2)
            imgs = kwargs.get("image_bytes_list") or []
            assert len(imgs) >= 3
            return CreativePostQCResult(
                passed=True,
                spelling_ok=True,
                text_fidelity_ok=True,
                visual_richness_ok=True,
                reference_fidelity_ok=True,
                readability_score=9.0,
                issues=[],
                fix_instruction="",
            )
        raise AssertionError(f"Unexpected schema {response_schema}")

    service.gemini = MagicMock()
    service.gemini.generate_structured = AsyncMock(side_effect=fake_structured)
    service.insights_service = MagicMock()
    service.insights_service.get_performance_summary = AsyncMock(return_value=None)

    ref1 = _make_png_bytes(120, 120, (10, 20, 30))
    ref2 = _make_png_bytes(120, 120, (40, 50, 60))
    gen_id, _, _, has_ref = await service.create_autonomous_draft(
        topic_or_goal="Python Tricks",
        preferred_medium="carousel",
        reference_mode="template",
        reference_images=[(ref1, "tpl1.png"), (ref2, "tpl2.png")],
    )
    assert has_ref is True

    factory = get_session_factory()
    async with factory() as session:
        refs = await GenerationRepository(session).get_references(gen_id)
        assert len(refs) == 2
        assert all(r.role == "template" for r in refs)

    recorded_payloads = []
    slide1_png = _make_png_bytes(1080, 1350, (100, 110, 120))
    slide2_png = _make_png_bytes(1080, 1350, (130, 140, 150))

    async def fake_generate(payload, model_id):
        recorded_payloads.append(payload)
        return slide1_png if payload.slide_number == 1 else slide2_png

    service.image_gen = MagicMock()
    service.image_gen.generate = AsyncMock(side_effect=fake_generate)

    urls = await service.render_autonomous_post(gen_id)
    assert len(urls) == 2
    # Slide 1 gets 2 original refs; Slide 2 gets 2 original refs + Slide 1 anchor
    assert len(recorded_payloads[0].reference_images_bytes) == 2
    assert len(recorded_payloads[1].reference_images_bytes) == 3
    assert "TEMPLATE / FORMAT REFERENCE" in recorded_payloads[1].prompt
    assert "CAROUSEL CONTINUITY ANCHOR" in recorded_payloads[1].prompt


@pytest.mark.asyncio
async def test_qc_retries_and_no_silent_success_on_failure(initialized_db):
    settings = get_settings().model_copy(
        update={"dev_mock_mode": False, "max_regeneration_attempts": 2}
    )
    service = StrategistService(settings=settings)
    _attach_inmemory_storage(service)

    plan = AutonomousPostPlan(
        domain="Excel",
        title="XLOOKUP Basics",
        medium="single_post",
        overall_aesthetic="Editorial studio desk",
        slides=[
            AutonomousSlidePlan(
                slide_number=1,
                purpose="Core visual",
                visual_direction="3D spreadsheet metaphor",
                on_image_copy=["Use XLOOKUP"],
                image_generation_prompt="3D editorial illustration of clean spreadsheet lookup.",
            )
        ],
        instagram_caption="Try XLOOKUP today!",
        hashtags=["#Excel"],
        self_critique_note="Clean visual.",
    )

    qc_calls = 0

    async def fake_structured(*, response_schema, **kwargs):
        nonlocal qc_calls
        if response_schema is AutonomousPostPlan:
            return plan
        if response_schema is CreativePostQCResult:
            qc_calls += 1
            return CreativePostQCResult(
                passed=False,
                spelling_ok=True,
                text_fidelity_ok=False,
                visual_richness_ok=False,
                reference_fidelity_ok=True,
                readability_score=5.0,
                issues=["Rendered as plain text box; missing expected copy"],
                fix_instruction="Use 3D visual hero and exact 'Use XLOOKUP' text.",
            )
        raise AssertionError(f"Unexpected schema {response_schema}")

    service.gemini = MagicMock()
    service.gemini.generate_structured = AsyncMock(side_effect=fake_structured)
    service.insights_service = MagicMock()
    service.insights_service.get_performance_summary = AsyncMock(return_value=None)
    service.image_gen = MagicMock()
    service.image_gen.generate = AsyncMock(return_value=_make_png_bytes(1080, 1350))

    gen_id, _, _, _ = await service.create_autonomous_draft(
        topic_or_goal="XLOOKUP",
        preferred_medium="single_post",
    )

    with pytest.raises(AppError, match="failed Creative Vision QC after 2 retries"):
        await service.render_autonomous_post(gen_id)

    # 1 initial + 2 retries = 3 total QC evaluations
    assert qc_calls == 3

    factory = get_session_factory()
    async with factory() as session:
        rec = await GenerationRepository(session).get_generation(gen_id)
        assert rec is not None
        assert rec.status == "failed"
        assert rec.images[0].status == "failed"
        assert rec.images[0].qc_result is not None


@pytest.mark.asyncio
async def test_missing_cloudinary_reference_raises_storage_error(initialized_db):
    settings = get_settings().model_copy(update={"dev_mock_mode": False})
    service = StrategistService(settings=settings)
    _attach_inmemory_storage(service)
    service.insights_service = MagicMock()
    service.insights_service.get_performance_summary = AsyncMock(return_value=None)

    plan = AutonomousPostPlan(
        domain="SQL",
        title="Indexes",
        medium="single_post",
        overall_aesthetic="Studio editorial look",
        slides=[
            AutonomousSlidePlan(
                slide_number=1,
                purpose="Visual",
                visual_direction="3D database index",
                on_image_copy=["Use Indexes"],
                image_generation_prompt="3D studio illustration of a glowing library index.",
            )
        ],
        instagram_caption="Save this SQL tip!",
        hashtags=["#SQL"],
        self_critique_note="Clear and visual.",
    )
    service.gemini = MagicMock()
    service.gemini.generate_structured = AsyncMock(
        side_effect=[
            ReferenceImageAnalysis(
                detected_mode="person",
                confidence=0.95,
                subject_or_layout_blueprint="Presenter portrait",
                how_to_use="Feature person",
            ),
            plan,
        ]
    )

    gen_id, _, _, _ = await service.create_autonomous_draft(
        topic_or_goal="Indexes",
        preferred_medium="single_post",
        reference_mode="person",
        reference_images=[(_make_png_bytes(64, 64), "person.png")],
    )

    service.storage.fetch_image_bytes = AsyncMock(
        side_effect=RuntimeError("Cloudinary unreachable")
    )

    with pytest.raises(AppError) as exc_info:
        await service.render_autonomous_post(gen_id)
    assert exc_info.value.category == ErrorCategory.STORAGE_ERROR


def test_prompts_cover_style_mode_and_text_fidelity():
    plan = AutonomousPostPlan(
        domain="AI",
        title="Prompt Tips",
        medium="single_post",
        overall_aesthetic="Warm studio editorial look",
        slides=[
            AutonomousSlidePlan(
                slide_number=1,
                purpose="Hero",
                visual_direction="3D notebook illustration",
                on_image_copy=["Be Specific"],
                image_generation_prompt="3D editorial scene with crisp lighting and notebook.",
            )
        ],
        instagram_caption="Try this prompt tip!",
        hashtags=["#AI"],
        self_critique_note="Good visual hook.",
    )
    prompt, expected = build_autonomous_slide_image_prompt(
        plan, plan.slides[0], reference_mode="style", has_reference_image=True
    )
    assert "STYLE / MOOD REFERENCE" in prompt
    assert expected == ["Be Specific"]

    qc_prompt = build_creative_qc_prompt(
        expected_text_blocks=expected,
        reference_mode="person",
        has_reference_image=True,
        ref_count=1,
        has_style_anchor=True,
    )
    assert "text_fidelity_ok" in qc_prompt
    assert "SLIDE 1 STYLE CONTINUITY ANCHOR" in qc_prompt
