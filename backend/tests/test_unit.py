"""Unit tests for schemas, validation, compositor, storage, ZIPs, and error classification."""

import io
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from app.config import Settings
from app.image_processing.layouts import TextBoxRecord
from app.image_processing.renderer import ImageRenderer
from app.image_processing.validator import ImageValidator
from app.schemas.content_plan import ContentPlan, SlidePlan
from app.schemas.design_system import ColorPalette, DesignSystem
from app.schemas.visual_plan import SlideVisualPlan
from app.services.genai_client import create_genai_client
from app.services.storage_service import StorageService
from app.utils.errors import (
    ErrorCategory,
    ValidationAppError,
    classify_genai_error,
)
from app.utils.file_utils import sanitize_filename, validate_image_extension


def _sample_design_system() -> DesignSystem:
    return DesignSystem(
        design_theme="Minimal Editorial",
        design_description="Clean light studio look",
        color_palette=ColorPalette(
            primary="#18181B",
            secondary="#27272A",
            accent="#D97706",
            background="#121318",
            surface="#1F222B",
            text_primary="#FAFAFA",
            text_secondary="#D4D4D8",
        ),
        background_style="Matte dark slate",
        typography_style="Bold geometric sans",
        visual_art_style="Studio product photography",
        lighting_style="Soft diffused key light",
        composition_rules="Reserve clear safe area for text",
        spacing_rules="Consistent 70px margin",
        branding_rules="Subtle handle footer",
        visual_consistency_rules="Shared warm accent",
        text_rendering_rules="High contrast over dark scrim",
        negative_visual_rules="No baked text",
    )


def _sample_slide(num: int = 1) -> SlidePlan:
    return SlidePlan(
        slide_number=num,
        slide_role="Hook",
        headline="Why Great Products Still Struggle Without Narrative",
        supporting_text="Clear visual hierarchy guides your reader from curiosity to action in seconds.",
        key_message="Narrative clarity drives engagement.",
        cta="Save Guide",
    )


def test_schema_validation():
    ds = _sample_design_system()
    slide = _sample_slide(1)
    plan = ContentPlan(
        title="Test Series",
        content_type="carousel",
        language="English",
        topic="Product Storytelling",
        audience="Founders",
        tone="Editorial",
        objective="Educate",
        total_slides=1,
        content_summary="Summary",
        brand_name="@studioframe",
        slides=[slide],
    )
    vp = SlideVisualPlan(
        slide_number=1,
        visual_concept="Sculptural object",
        subject="Matte ceramic prism",
        environment="Studio desk",
        composition="Hero framing",
        camera_view="Eye level",
        lighting="Soft studio light",
        background="Dark slate",
        color_palette="Slate and amber",
        typography_direction="Bold sans",
        text_safe_area="bottom",
        image_prompt="Minimalist ceramic prism on matte slate desk, no text",
        negative_prompt="text, watermark",
        layout_type="hero",
        aspect_ratio="4:5",
    )
    assert ds.color_palette.accent == "#D97706"
    assert plan.total_slides == 1
    assert vp.layout_type == "hero"


def test_compositor_and_dimensions_carousel_and_story(isolated_env: Path):
    from PIL import ImageDraw

    storage = StorageService()
    raw_img = Image.new("RGB", (800, 800), (45, 55, 72))
    draw = ImageDraw.Draw(raw_img)
    for y in range(0, 800, 4):
        draw.line([(0, y), (800, y)], fill=(45 + (y % 60), 55 + (y % 40), 72 + (y % 80)))
    draw.ellipse([200, 200, 600, 600], fill=(220, 130, 60))
    raw_path = isolated_env / "raw.png"
    raw_img.save(raw_path, format="PNG")

    ds = _sample_design_system()
    slide = _sample_slide(1)

    for layout in ("hero", "split", "centered_visual", "editorial", "comparison", "cta"):
        out_carousel = isolated_env / f"carousel_{layout}.png"
        res_c = ImageRenderer.compose_slide(
            generated_image_path=raw_path,
            output_path=out_carousel,
            slide=slide,
            total_slides=5,
            design_system=ds,
            layout_type=layout,  # type: ignore[arg-type]
            text_safe_area="bottom",
            target_width=1080,
            target_height=1350,
            brand_name="@studio",
        )
        val_c = ImageValidator.validate_image(
            slide_number=1,
            image_path=out_carousel,
            expected_width=1080,
            expected_height=1350,
            text_boxes=res_c.text_boxes,
        )
        assert val_c.passed, f"Layout {layout} failed carousel validation: {val_c.errors}"
        assert val_c.width == 1080 and val_c.height == 1350

    out_story = isolated_env / "story.png"
    res_s = ImageRenderer.compose_slide(
        generated_image_path=raw_path,
        output_path=out_story,
        slide=slide,
        total_slides=3,
        design_system=ds,
        layout_type="hero",
        text_safe_area="top",
        target_width=1080,
        target_height=1920,
    )
    val_s = ImageValidator.validate_image(
        slide_number=1,
        image_path=out_story,
        expected_width=1080,
        expected_height=1920,
        text_boxes=res_s.text_boxes,
    )
    assert val_s.passed
    assert val_s.width == 1080 and val_s.height == 1920

    # Native dimension-fit mode (zero text overlays)
    out_native = isolated_env / "native.png"
    res_native = ImageRenderer.finalize_dimensions(
        generated_image_path=raw_path,
        output_path=out_native,
        slide_number=1,
        target_width=1080,
        target_height=1350,
    )
    assert res_native.text_boxes == []
    val_n = ImageValidator.validate_image(
        slide_number=1,
        image_path=out_native,
        expected_width=1080,
        expected_height=1350,
    )
    assert val_n.passed
    assert val_n.width == 1080 and val_n.height == 1350


def test_image_validator_catches_text_overflow_and_corrupt_files(tmp_path: Path):
    img_path = tmp_path / "valid.png"
    img = Image.new("RGB", (1080, 1350), (30, 30, 30))
    # Add variation so it's not flagged as blank
    img.putpixel((10, 10), (240, 120, 40))
    img.save(img_path, format="PNG")

    overflow_box = TextBoxRecord(label="headline", left=50, top=100, right=1150, bottom=200)
    res = ImageValidator.validate_image(
        slide_number=1,
        image_path=img_path,
        expected_width=1080,
        expected_height=1350,
        text_boxes=[overflow_box],
        min_bytes=100,
    )
    assert not res.passed
    assert any("exceeds canvas bounds" in e for e in res.errors)

    bad_path = tmp_path / "corrupt.png"
    bad_path.write_bytes(b"not-an-image" * 600)
    res_bad = ImageValidator.validate_image(
        slide_number=2,
        image_path=bad_path,
        expected_width=1080,
        expected_height=1350,
    )
    assert not res_bad.passed


@pytest.mark.asyncio
async def test_storage_paths_sanitization_cloudinary_and_zip(isolated_env: Path, monkeypatch: pytest.MonkeyPatch):
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert validate_image_extension("photo.JPG", "image/jpeg") == ".jpg"
    with pytest.raises(ValidationAppError):
        validate_image_extension("script.exe", "application/octet-stream")

    storage = StorageService()
    with pytest.raises(ValidationAppError):
        await storage.fetch_image_bytes("C:/Windows/System32/drivers/etc/hosts")
    with pytest.raises(ValidationAppError):
        await storage.fetch_image_bytes("https://evil.example.com/payload.png")

    buf1, buf2 = io.BytesIO(), io.BytesIO()
    Image.new("RGB", (100, 100), (10, 20, 30)).save(buf1, format="PNG")
    Image.new("RGB", (100, 100), (40, 50, 60)).save(buf2, format="PNG")

    uri1 = await storage.upload_slide_bytes("gen_zip", 1, buf1.getvalue())
    uri2 = await storage.upload_slide_bytes("gen_zip", 2, buf2.getvalue())

    zip_bytes = await storage.create_zip_bytes([(1, uri1), (2, uri2)])
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        assert sorted(zf.namelist()) == ["slide_01.png", "slide_02.png"]

    # Verify Cloudinary uploader is invoked when Cloudinary credentials are configured
    uploaded_calls: list[dict] = []

    def fake_upload(file_obj, **kwargs):
        uploaded_calls.append(kwargs)
        return {"secure_url": f"https://res.cloudinary.com/demo/image/upload/{kwargs['folder']}/{kwargs['public_id']}.png"}

    import cloudinary.uploader

    monkeypatch.setattr(cloudinary.uploader, "upload", fake_upload)
    cld_settings = Settings(
        _env_file=None,
        DEV_MOCK_MODE=False,
        CLOUDINARY_CLOUD_NAME="demo",
        CLOUDINARY_API_KEY="12345",
        CLOUDINARY_API_SECRET="secret",
        CLOUDINARY_FOLDER="ig_studio",
    )
    cld_storage = StorageService(cld_settings)
    url = await cld_storage.upload_slide_bytes("gen_cld", 1, buf1.getvalue())
    assert url == "https://res.cloudinary.com/demo/image/upload/ig_studio/gen_cld/slide_01.png"
    assert uploaded_calls[0]["folder"] == "ig_studio/gen_cld"
    assert uploaded_calls[0]["public_id"] == "slide_01"


def test_error_classification():
    err_key = classify_genai_error(RuntimeError("401 API key not valid"))
    assert err_key.category == ErrorCategory.INVALID_API_KEY
    assert not err_key.retryable

    err_model = classify_genai_error(RuntimeError("404 Model gemini-xyz not found"), "gemini-xyz")
    assert err_model.category == ErrorCategory.INVALID_MODEL
    assert not err_model.retryable

    err_safety = classify_genai_error(RuntimeError("Content blocked by safety policy"))
    assert err_safety.category == ErrorCategory.SAFETY_REJECTION
    assert not err_safety.retryable

    err_quota = classify_genai_error(RuntimeError("429 Exceeded your current quota billing"))
    assert err_quota.category == ErrorCategory.QUOTA_EXHAUSTED
    assert not err_quota.retryable

    err_rate = classify_genai_error(RuntimeError("429 Too many requests rate limit"))
    assert err_rate.category == ErrorCategory.RATE_LIMIT
    assert err_rate.retryable

    err_net = classify_genai_error(ConnectionError("503 Service unavailable"))
    assert err_net.category == ErrorCategory.NETWORK_ERROR
    assert err_net.retryable

    err_disabled = classify_genai_error(RuntimeError("403 PERMISSION_DENIED SERVICE_DISABLED"))
    assert err_disabled.category == ErrorCategory.INVALID_API_KEY
    assert err_disabled.status_code == 403
    assert not err_disabled.retryable


def test_genai_client_auth_modes(monkeypatch: pytest.MonkeyPatch):
    # 1. Default Gemini Developer API mode
    dev_settings = Settings(
        _env_file=None,
        GOOGLE_API_KEY="test-dev-key",
    )
    assert dev_settings.use_vertex_ai is False
    assert dev_settings.auth_mode == "gemini_developer_api"
    dev_client = create_genai_client(dev_settings)
    assert not dev_client._api_client.vertexai
    assert dev_client._api_client._http_options.base_url == "https://generativelanguage.googleapis.com/"
    assert dev_client._api_client._http_options.api_version == "v1"

    # 2. Vertex AI / Enterprise Express mode with API key (uses api_version="v1" by default)
    vx_express_settings = Settings(
        _env_file=None,
        GOOGLE_API_KEY="test-vertex-key",
        GOOGLE_GENAI_USE_ENTERPRISE=True,
        GOOGLE_CLOUD_PROJECT="avgo-511405",
        GOOGLE_CLOUD_LOCATION="us-central1",
    )
    assert vx_express_settings.use_vertex_ai is True
    assert vx_express_settings.auth_mode == "vertex_ai_express"
    assert vx_express_settings.google_genai_api_version == "v1"
    vx_express_client = create_genai_client(vx_express_settings)
    assert vx_express_client._api_client.vertexai is True
    assert vx_express_client._api_client._http_options.base_url == "https://aiplatform.googleapis.com/"
    assert vx_express_client._api_client._http_options.api_version == "v1"

    # 3. GOOGLE_GENAI_USE_VERTEXAI alias + custom GOOGLE_GENAI_API_VERSION override
    vx_alias_settings = Settings(
        _env_file=None,
        GOOGLE_API_KEY="test-vertex-key",
        GOOGLE_GENAI_USE_VERTEXAI=True,
        GOOGLE_GENAI_API_VERSION="v1beta1",
    )
    assert vx_alias_settings.use_vertex_ai is True
    vx_alias_client = create_genai_client(vx_alias_settings)
    assert vx_alias_client._api_client.vertexai is True
    assert vx_alias_client._api_client._http_options.base_url == "https://aiplatform.googleapis.com/"
    assert vx_alias_client._api_client._http_options.api_version == "v1beta1"

    # 4. Vertex AI ADC mode when no API key is provided (with mocked ADC load_auth)
    from google.auth.credentials import AnonymousCredentials
    from google.genai import _api_client as genai_api_client

    monkeypatch.setattr(
        genai_api_client,
        "load_auth",
        lambda project=None: (AnonymousCredentials(), project or "avgo-511405"),
    )
    vx_adc_settings = Settings(
        _env_file=None,
        GOOGLE_API_KEY="",
        GOOGLE_GENAI_USE_ENTERPRISE=True,
        GOOGLE_CLOUD_PROJECT="avgo-511405",
        GOOGLE_CLOUD_LOCATION="us-central1",
    )
    assert vx_adc_settings.auth_mode == "vertex_ai_adc"
    vx_adc_client = create_genai_client(vx_adc_settings)
    assert vx_adc_client._api_client.vertexai is True
    assert vx_adc_client._api_client.project == "avgo-511405"
    assert vx_adc_client._api_client.location == "us-central1"
    assert vx_adc_client._api_client._http_options.base_url == "https://us-central1-aiplatform.googleapis.com/"


def test_reference_downscaling_and_edit_prompt():
    from app.prompts.correction import build_edit_image_prompt
    from app.services.reference_service import ReferenceService

    # Large 2400x1600 reference is resized cleanly to max 1024px preserving aspect ratio
    large = Image.new("RGB", (2400, 1600), (80, 120, 160))
    buf = io.BytesIO()
    large.save(buf, format="PNG")
    resized_bytes = ReferenceService._verify_and_resize_reference(
        buf.getvalue(), "big.png", max_dim=1024
    )
    with Image.open(io.BytesIO(resized_bytes)) as out_img:
        assert max(out_img.size) == 1024
        assert out_img.size == (1024, 683)

    edit_prompt = build_edit_image_prompt(
        correction_instructions="Fix headline spelling",
        design_system=_sample_design_system(),
    )
    assert "current slide artwork" in edit_prompt.lower()
    assert "Fix headline spelling" in edit_prompt
