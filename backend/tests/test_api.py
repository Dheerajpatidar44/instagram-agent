"""API endpoint tests using FastAPI TestClient / httpx AsyncClient and DEV_MOCK_MODE."""

import asyncio
import io
import zipfile

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image

from app.api.auth import require_admin_auth
from app.main import create_app


def _make_png_bytes(color=(200, 100, 50)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (256, 256), color).save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_api_full_generation_download_and_single_slide_regeneration(initialized_db):
    app = create_app()
    app.dependency_overrides[require_admin_auth] = lambda: "test-admin"
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Health check
        health = await client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["dev_mock_mode"] is True

        # Invalid image count for carousel (< 2)
        bad_resp = await client.post(
            "/api/generations",
            data={
                "content": "Why great design builds trust",
                "content_type": "carousel",
                "image_count": "1",
            },
        )
        assert bad_resp.status_code == 400

        # Invalid upload extension
        bad_file_resp = await client.post(
            "/api/generations",
            data={
                "content": "Why great design builds trust",
                "content_type": "carousel",
                "image_count": "2",
            },
            files=[("reference_images", ("malware.txt", b"hello", "text/plain"))],
        )
        assert bad_file_resp.status_code == 400

        # Valid generation with reference image
        create_resp = await client.post(
            "/api/generations",
            data={
                "content": "Create a 2-slide carousel on minimalist coffee brewing.",
                "content_type": "carousel",
                "image_count": "2",
            },
            files=[("reference_images", ("espresso.png", _make_png_bytes(), "image/png"))],
        )
        assert create_resp.status_code == 202
        gen_id = create_resp.json()["generation_id"]

        # Poll until terminal state
        status_payload = None
        for _ in range(40):
            st = await client.get(f"/api/generations/{gen_id}")
            assert st.status_code == 200
            status_payload = st.json()
            if status_payload["status"] in ("completed", "partially_completed", "failed"):
                break
            await asyncio.sleep(0.1)

        assert status_payload is not None
        assert status_payload["status"] == "completed"
        assert status_payload["completed_images"] == 2

        # Results endpoint
        res = await client.get(f"/api/generations/{gen_id}/results")
        assert res.status_code == 200
        res_data = res.json()
        assert len(res_data["images"]) == 2
        first_image_url = res_data["images"][0]["image_url"]
        assert first_image_url is not None

        # Fetch individual image securely
        img_resp = await client.get(first_image_url)
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/png"

        # Download ZIP
        zip_resp = await client.get(f"/api/generations/{gen_id}/download")
        assert zip_resp.status_code == 200
        with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
            assert sorted(zf.namelist()) == ["slide_01.png", "slide_02.png"]

        # Regenerate only slide 2 (with targeted edit mode)
        regen_resp = await client.post(
            f"/api/generations/{gen_id}/slides/2/regenerate",
            json={
                "correction_instructions": "Make the lighting warmer",
                "edit_current_image": True,
            },
        )
        assert regen_resp.status_code == 202

        for _ in range(40):
            r2 = await client.get(f"/api/generations/{gen_id}/results")
            slide2 = next(i for i in r2.json()["images"] if i["slide_number"] == 2)
            if slide2["status"] == "completed":
                break
            await asyncio.sleep(0.1)

        r_final = await client.get(f"/api/generations/{gen_id}/results")
        assert all(i["status"] == "completed" for i in r_final.json()["images"])

        # List saved projects
        list_resp = await client.get("/api/generations")
        assert list_resp.status_code == 200
        list_data = list_resp.json()
        assert list_data["total"] == 1
        assert list_data["items"][0]["generation_id"] == gen_id
        assert list_data["items"][0]["completed_images"] == 2
        assert list_data["items"][0]["thumbnail_url"] is not None

        # Filter by story returns 0 items
        story_list = await client.get("/api/generations?content_type=story")
        assert story_list.status_code == 200
        assert story_list.json()["total"] == 0

        # Delete project
        del_resp = await client.delete(f"/api/generations/{gen_id}")
        assert del_resp.status_code == 200
        assert del_resp.json()["deleted"] is True

        # Verify project is gone
        after_del = await client.get(f"/api/generations/{gen_id}")
        assert after_del.status_code == 404
