"""Optional live integration test requiring a valid GOOGLE_API_KEY."""

import pytest

from app.config import get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory, init_db, reset_engine
from app.graph.state import GenerationState
from app.graph.workflow import build_generation_workflow


@pytest.mark.integration
@pytest.mark.asyncio
async def test_live_google_genai_carousel_generation(tmp_path, monkeypatch):
    settings = get_settings()
    if not settings.has_valid_api_key:
        pytest.skip("GOOGLE_API_KEY is not configured; skipping live integration test.")

    db_file = tmp_path / "live.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("DEV_MOCK_MODE", "false")
    get_settings.cache_clear()
    reset_engine()
    await init_db()

    gen_id = "gen_live_test"
    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.create_generation(
            generation_id=gen_id,
            original_input="2 tips for minimalist product photography with warm editorial lighting",
            content_type="carousel",
            image_count=2,
        )

    wf = build_generation_workflow()
    state: GenerationState = {
        "generation_id": gen_id,
        "original_input": "2 tips for minimalist product photography with warm editorial lighting",
        "content_type": "carousel",
        "requested_image_count": 2,
        "reference_images": [],
        "errors": [],
        "fatal_error": None,
        "status": "processing",
        "current_stage": "Preparing content",
        "progress": 0,
    }
    res = await wf.ainvoke(state)
    assert res["status"] in ("completed", "partially_completed")
    assert len(res["final_images"]) >= 1
