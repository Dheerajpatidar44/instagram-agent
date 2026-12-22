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
    MultiReferenceImageAnalysis,
    SingleReferenceItemAnalysis,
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

    with pytest.raises(ValidationAppError, match="At most 4"):
        StrategistService._validate_reference_items(
            [(valid_png, f"{i}.png") for i in range(5)]
        )

    with pytest.raises(ValidationAppError, match="10 MB"):
        StrategistService._validate_reference_items([(b"x" * (10 * 1024 * 1024 + 1), "big.png")])

    with pytest.raises(ValidationAppError, match="corrupted"):
        StrategistService._validate_reference_items([(b"not-an-image", "bad.png")])

    res = StrategistService._validate_reference_items(
        [(valid_png, f"ok_{i}.png") for i in range(4)]
    )
    assert len(res) == 4


def test_prepare_reference_for_gemini_resizes_oversized_image():
    big_png = _make_png_bytes(2400, 1600)
    prepared = StrategistService._prepare_reference_for_gemini(big_png, max_edge=1536)
    with Image.open(io.BytesIO(prepared)) as img:
        assert max(img.size) == 1536
        assert img.size == (1536, 1024)


@pytest.mark.asyncio
async def test_auto_reference_confidence_fallback(isolated_env):
    settings = get_settings()
    service = StrategistService(settings=settings)
    service.gemini = MagicMock()

    # Low confidence -> falls back to 'style'
    service.gemini.generate_structured = AsyncMock(
        return_value=MultiReferenceImageAnalysis(
            items=[
                SingleReferenceItemAnalysis(
                    image_index=1,
                    detected_mode="person",
                    confidence=0.42,
                    subject_or_layout_blueprint="Ambiguous silhouette",
                    how_to_use="Use mood",
                )
            ],
            combined_direction="Use ambiguous mood softly.",
        )
    )
    meta, _ = await service._analyze_reference_images(
        [_make_png_bytes(64, 64)], requested_mode="auto"
    )
    assert meta[0][0] == "style"

    # High confidence -> keeps detected mode
    service.gemini.generate_structured = AsyncMock(
        return_value=MultiReferenceImageAnalysis(
            items=[
                SingleReferenceItemAnalysis(
                    image_index=1,
                    detected_mode="template",
                    confidence=0.91,
                    subject_or_layout_blueprint="Header + hero + bottom CTA",
                    how_to_use="Match layout",
                )
            ],
            combined_direction="Replicate clean header + hero template.",
        )
    )
    meta_high, _ = await service._analyze_reference_images(
        [_make_png_bytes(64, 64)], requested_mode="auto"
    )
    assert meta_high[0][0] == "template"

    # Explicit mode overrides low/different detection
    meta_explicit, _ = await service._analyze_reference_images(
        [_make_png_bytes(64, 64)], requested_mode="person"
    )
    assert meta_explicit[0][0] == "person"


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
        if response_schema is MultiReferenceImageAnalysis:
            return MultiReferenceImageAnalysis(
                items=[
                    SingleReferenceItemAnalysis(
                        image_index=1,
                        detected_mode="template",
                        confidence=0.95,
                        subject_or_layout_blueprint="Top title zone + central 3D hero",
                        how_to_use="Replicate layout",
                    ),
                    SingleReferenceItemAnalysis(
                        image_index=2,
                        detected_mode="template",
                        confidence=0.92,
                        subject_or_layout_blueprint="Secondary card framing",
                        how_to_use="Replicate card framing",
                    ),
                ],
                combined_direction="Combine template geometry across slides.",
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
    assert "TEMPLATE / DESIGN" in recorded_payloads[1].prompt
    assert "SLIDE 1 CONTINUITY ANCHOR" in recorded_payloads[1].prompt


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
                readability_score=3.5,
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
            MultiReferenceImageAnalysis(
                items=[
                    SingleReferenceItemAnalysis(
                        image_index=1,
                        detected_mode="person",
                        confidence=0.95,
                        subject_or_layout_blueprint="Presenter portrait",
                        how_to_use="Feature person",
                    )
                ],
                combined_direction="Feature presenter cleanly.",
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


@pytest.mark.asyncio
async def test_mixed_4_references_auto_pick_and_slide_scope(initialized_db):
    settings = get_settings().model_copy(update={"dev_mock_mode": False})
    service = StrategistService(settings=settings)
    _attach_inmemory_storage(service)
    service.insights_service = MagicMock()
    service.insights_service.get_performance_context_summary = AsyncMock(return_value="Reach good")
    service.forecast_service = MagicMock()
    service.forecast_service.score_plan = AsyncMock(return_value=None)

    plan = AutonomousPostPlan(
        domain="Data Analytics",
        title="Data Analyst Roadmap 2027",
        medium="carousel",
        overall_aesthetic="Warm editorial photography + clean structured cards",
        slides=[
            AutonomousSlidePlan(
                slide_number=1,
                purpose="Cover hook",
                visual_direction="Presenter in studio",
                on_image_copy=["Data Analyst 2027"],
                image_generation_prompt="Editorial portrait cover with bold headline.",
            ),
            AutonomousSlidePlan(
                slide_number=2,
                purpose="Inner skill card",
                visual_direction="Clean spreadsheet card",
                on_image_copy=["01 / EXCEL"],
                image_generation_prompt="Clean inner template card for Excel skills.",
            ),
        ],
        instagram_caption="Save this roadmap!",
        hashtags=["#DataAnalytics"],
        self_critique_note="Visual-first.",
    )

    qc_prompts: list[str] = []

    async def fake_structured(*, response_schema, **kwargs):
        if response_schema is MultiReferenceImageAnalysis:
            return MultiReferenceImageAnalysis(
                items=[
                    SingleReferenceItemAnalysis(
                        image_index=1,
                        detected_mode="person",
                        confidence=0.96,
                        slide_scope="all",
                        subject_or_layout_blueprint="Young analyst in blue shirt",
                        how_to_use="Preserve face and identity",
                    ),
                    SingleReferenceItemAnalysis(
                        image_index=2,
                        detected_mode="template",
                        confidence=0.94,
                        slide_scope="cover",
                        subject_or_layout_blueprint="Bold top headline + centered portrait",
                        how_to_use="Use for cover slide",
                    ),
                    SingleReferenceItemAnalysis(
                        image_index=3,
                        detected_mode="template",
                        confidence=0.93,
                        slide_scope="inner",
                        subject_or_layout_blueprint="Left UI card + right numbered pills",
                        how_to_use="Use for inner slides",
                    ),
                    SingleReferenceItemAnalysis(
                        image_index=4,
                        detected_mode="style",
                        confidence=0.85,
                        slide_scope="all",
                        subject_or_layout_blueprint="Warm cream + yellow highlight accents",
                        how_to_use="Apply color mood",
                    ),
                ],
                combined_direction="Feature person in cover template and inner cards with warm yellow style.",
            )
        if response_schema is AutonomousPostPlan:
            return plan
        if response_schema is CreativePostQCResult:
            qc_prompts.append(kwargs.get("prompt", ""))
            return CreativePostQCResult(
                passed=True,
                spelling_ok=True,
                text_fidelity_ok=True,
                visual_richness_ok=True,
                reference_fidelity_ok=True,
                readability_score=9.2,
                issues=[],
                fix_instruction="",
            )
        raise AssertionError(f"Unexpected schema {response_schema}")

    service.gemini = MagicMock()
    service.gemini.generate_structured = AsyncMock(side_effect=fake_structured)

    gen_payloads: list = []

    async def fake_gen(payload, model_id=""):
        gen_payloads.append(payload)
        return _make_png_bytes(1080, 1350, color=(40 + len(gen_payloads) * 20, 60, 90))

    service.image_gen = MagicMock()
    service.image_gen.generate = AsyncMock(side_effect=fake_gen)

    refs = [
        (_make_png_bytes(120, 120, (10, 10, 10)), "person.png"),
        (_make_png_bytes(120, 120, (20, 20, 20)), "cover_tpl.png"),
        (_make_png_bytes(120, 120, (30, 30, 30)), "inner_tpl.png"),
        (_make_png_bytes(120, 120, (40, 40, 40)), "style.png"),
    ]
    gen_id, _, _, has_ref = await service.create_autonomous_draft(
        topic_or_goal="Data Analyst Roadmap 2027",
        preferred_medium="carousel",
        reference_mode="auto",
        reference_images=refs,
    )
    assert has_ref is True

    urls = await service.render_autonomous_post(gen_id)
    assert len(urls) == 2

    # Slide 1: person + cover_tpl + style (3 refs)
    assert len(gen_payloads[0].reference_images_bytes) == 3
    assert "Attached Reference Image 1 (PERSON / SUBJECT)" in gen_payloads[0].prompt
    assert "Attached Reference Image 2 (TEMPLATE / DESIGN)" in gen_payloads[0].prompt
    assert "Attached Reference Image 3 (STYLE / MOOD)" in gen_payloads[0].prompt
    assert len(gen_payloads[0].reference_labels) == 3

    # Slide 2: person + inner_tpl + style + slide_1_anchor (4 refs)
    assert len(gen_payloads[1].reference_images_bytes) == 4
    assert len(gen_payloads[1].reference_labels) == 4
    assert "Attached Reference Image 4 (SLIDE 1 CONTINUITY ANCHOR)" in gen_payloads[1].prompt
    assert "ORIGINAL USER REFERENCE (PERSON role)" in qc_prompts[1]
    assert "ORIGINAL USER REFERENCE (TEMPLATE role)" in qc_prompts[1]


@pytest.mark.asyncio
async def test_template_mode_vs_original_mode_and_ui_chrome_rules():
    plan = AutonomousPostPlan(
        domain="General",
        title="Clean Guide",
        medium="single_post",
        overall_aesthetic="Minimalist editorial",
        slides=[
            AutonomousSlidePlan(
                slide_number=1,
                purpose="Key takeaway",
                visual_direction="Clean card",
                on_image_copy=["Keep It Simple"],
                image_generation_prompt="Clean editorial graphic with clear hierarchy.",
            )
        ],
        instagram_caption="Simple is better.",
        hashtags=["#Design"],
        self_critique_note="Universal clean layout.",
    )
    tpl_prompt, _ = build_autonomous_slide_image_prompt(
        plan, plan.slides[0], reference_mode="template", has_reference_image=True
    )
    assert "TEMPLATE FIDELITY PRIORITY" in tpl_prompt
    assert "65–75%" not in tpl_prompt
    assert "pagination dots" in tpl_prompt.lower()

    orig_prompt, _ = build_autonomous_slide_image_prompt(
        plan, plan.slides[0], reference_mode=None, has_reference_image=False
    )
    assert "VISUAL-FIRST COMPOSITION PRIORITY" in orig_prompt
    assert "pagination dots" in orig_prompt.lower()


@pytest.mark.asyncio
async def test_retry_keeps_ref_indices_aligned_and_saves_needs_review(initialized_db):
    settings = get_settings().model_copy(
        update={"dev_mock_mode": False, "max_regeneration_attempts": 1}
    )
    service = StrategistService(settings=settings)
    _attach_inmemory_storage(service)

    seen_payloads: list = []

    async def fake_gen(payload, model_id=""):
        seen_payloads.append(payload)
        return _make_png_bytes(1080, 1350, color=(20, 40, 80))

    service.image_gen = MagicMock()
    service.image_gen.generate = AsyncMock(side_effect=fake_gen)

    # Both attempts fail slightly with readability_score=7.5 (minor typo)
    service.gemini = MagicMock()
    service.gemini.generate_structured = AsyncMock(
        return_value=CreativePostQCResult(
            passed=False,
            spelling_ok=False,
            text_fidelity_ok=False,
            visual_richness_ok=True,
            reference_fidelity_ok=True,
            ui_artifacts_clean=True,
            no_extra_text_ok=True,
            readability_score=7.5,
            issues=["Minor 1-letter plural mismatch"],
            fix_instruction="Check exact spelling.",
        )
    )

    ref_bytes = _make_png_bytes(100, 100, (12, 34, 56))
    _, qc_dict = await service._generate_ai_image_with_qc(
        generation_id="acre_retry_test",
        slide_number=1,
        prompt="Test prompt",
        expected_texts=["Freshers Make"],
        width=1080,
        height=1350,
        reference_mode="person",
        reference_roles=["person"],
        original_ref_bytes=[ref_bytes],
    )

    assert len(seen_payloads) == 2
    # Crucial: Retry MUST keep exact same reference count (NO broken raw_bytes prepended!)
    assert len(seen_payloads[0].reference_images_bytes) == 1
    assert len(seen_payloads[1].reference_images_bytes) == 1
    assert seen_payloads[1].reference_images_bytes[0] == ref_bytes
    assert len(seen_payloads[1].reference_labels) == 1
    # Best attempt saved gracefully with needs_review instead of discarding
    assert qc_dict["qc_status"] == "needs_review"


@pytest.mark.asyncio
async def test_qc_error_returns_qc_skipped_not_silent_pass():
    settings = get_settings().model_copy(update={"dev_mock_mode": False})
    service = StrategistService(settings=settings)
    service.gemini = MagicMock()
    service.gemini.generate_structured = AsyncMock(side_effect=RuntimeError("API timeout"))

    qc = await service._run_creative_vision_qc(
        image_bytes=_make_png_bytes(100, 100, (0, 0, 0)),
        expected_text_blocks=["Hello"],
    )
    assert qc.qc_status == "qc_skipped"
    assert len(qc.issues) >= 1


@pytest.mark.asyncio
async def test_exact_recreate_skips_planner_and_slide_edit_updates_only_target(initialized_db):
    settings = get_settings().model_copy(update={"dev_mock_mode": False})
    service = StrategistService(settings=settings)
    _attach_inmemory_storage(service)

    service.gemini = MagicMock()
    service.gemini.generate_structured = AsyncMock(
        return_value=CreativePostQCResult(
            passed=True,
            spelling_ok=True,
            text_fidelity_ok=True,
            visual_richness_ok=True,
            reference_fidelity_ok=True,
            ui_artifacts_clean=True,
            no_extra_text_ok=True,
            readability_score=9.5,
            issues=[],
            fix_instruction="",
        )
    )
    call_counter = {"n": 0}

    async def fake_gen(payload, model_id=""):
        call_counter["n"] += 1
        return _make_png_bytes(1080, 1350, color=(50 + call_counter["n"] * 10, 70, 90))

    service.image_gen = MagicMock()
    service.image_gen.generate = AsyncMock(side_effect=fake_gen)

    res = await service.create_exact_recreate_post(
        reference_image_bytes=_make_png_bytes(200, 250, (10, 20, 30)),
        reference_filename="ref.png",
        instruction="Replace headline with Learn SQL",
    )
    assert res["generation_id"].startswith("acre_")
    assert res["image_uri"].startswith("memory://")
    # Planner LLM (AutonomousPostPlan) must NEVER be called during exact_recreate
    assert service.gemini.generate_structured.await_count == 0

    # Now edit slide 1 of that exact_recreate project
    edited = await service.edit_or_regenerate_slide(
        res["generation_id"], 1, instruction="Make background slightly warmer"
    )
    assert edited["generation_id"] == res["generation_id"]
    assert edited["slide_number"] == 1
    assert edited["image_uri"].startswith("memory://")
    assert call_counter["n"] == 2


@pytest.mark.asyncio
async def test_recreate_carousel_and_edit_all_slides(initialized_db):
    settings = get_settings().model_copy(update={"dev_mock_mode": False})
    service = StrategistService(settings=settings)
    _attach_inmemory_storage(service)

    seen_payloads: list = []

    async def fake_gen(payload, model_id=""):
        seen_payloads.append(payload)
        return _make_png_bytes(1080, 1350, color=(20, 40, 60))

    service.image_gen = MagicMock()
    service.image_gen.generate = AsyncMock(side_effect=fake_gen)
    service.gemini = MagicMock()
    service.gemini.generate_structured = AsyncMock(
        return_value=CreativePostQCResult(
            passed=True,
            spelling_ok=True,
            text_fidelity_ok=True,
            visual_richness_ok=True,
            reference_fidelity_ok=True,
            ui_artifacts_clean=True,
            no_extra_text_ok=True,
            readability_score=9.5,
            issues=[],
            fix_instruction="",
        )
    )

    slides = [
        (_make_png_bytes(120, 150, (10, 10, 10)), "slide1.png"),
        (_make_png_bytes(120, 150, (20, 20, 20)), "slide2.png"),
        (_make_png_bytes(120, 150, (30, 30, 30)), "slide3.png"),
    ]
    person = (_make_png_bytes(120, 120, (90, 90, 90)), "person.png")

    res = await service.create_recreate_carousel_post(
        slides=slides,
        person_image=person,
        apply_person_to="cover",
        global_branding_rule="Replace old handle with @iotaacademy.in in same font and color.",
        slide_instructions=["Replace subject", "", "Clean CTA"],
    )
    assert res["rendered_count"] == 3
    # Slide 1 gets 2 refs (template + person); Slides 2 & 3 get ONLY 1 ref (template)
    by_slide = {p.slide_number: len(p.reference_images_bytes) for p in seen_payloads}
    assert by_slide[1] == 2
    assert by_slide[2] == 1
    assert by_slide[3] == 1

    # Bulk edit all 3 slides in parallel
    bulk = await service.edit_all_slides(
        res["generation_id"], instruction="Increase headline contrast slightly"
    )
    assert bulk["updated_count"] == 3
    assert len(seen_payloads) == 6
