"""Reference image validation, Cloudinary persistence, and retrieval service."""

import asyncio
import io
from typing import Iterable

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError

from app.config import Settings, get_settings
from app.schemas.request import UploadedReferenceInput
from app.schemas.visual_plan import ReferenceMetadata
from app.services.storage_service import StorageService
from app.utils.errors import ValidationAppError
from app.utils.file_utils import (
    generate_prefixed_id,
    sanitize_filename,
    validate_image_extension,
)


class ReferenceService:
    """Handles validating, uploading to Cloudinary, and retrieving uploaded reference images."""

    def __init__(
        self,
        storage: StorageService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.storage = storage or StorageService(self.settings)

    async def process_uploads(
        self,
        generation_id: str,
        files: Iterable[UploadFile] | None,
    ) -> list[UploadedReferenceInput]:
        """Validate uploaded reference images in memory and upload them to Cloudinary."""
        file_list = [f for f in (files or []) if f and f.filename]
        if len(file_list) > self.settings.max_reference_images:
            raise ValidationAppError(
                f"Too many reference images. Maximum allowed is {self.settings.max_reference_images}."
            )

        processed: list[UploadedReferenceInput] = []
        for idx, upload in enumerate(file_list, start=1):
            ext = validate_image_extension(upload.filename or "", upload.content_type)
            raw_bytes = await upload.read()
            if not raw_bytes:
                raise ValidationAppError(
                    f"Uploaded reference file '{upload.filename}' is empty."
                )
            if len(raw_bytes) > self.settings.max_upload_size_bytes:
                raise ValidationAppError(
                    f"Reference file '{upload.filename}' exceeds the {self.settings.max_upload_size_mb} MB limit."
                )

            normalized_bytes = self._verify_and_resize_reference(
                raw_bytes,
                upload.filename or f"reference_{idx}",
                max_dim=1024,
            )

            stored_url = await self.storage.upload_reference_bytes(
                generation_id=generation_id,
                index=idx,
                image_bytes=normalized_bytes,
            )
            processed.append(
                UploadedReferenceInput(
                    reference_id=generate_prefixed_id("ref"),
                    original_filename=sanitize_filename(
                        upload.filename or f"reference_{idx}{ext}",
                        fallback_prefix=f"reference_{idx}",
                    ),
                    safe_filename=f"reference_{idx:02d}.png",
                    file_path=stored_url,
                    mime_type="image/png",
                    size_bytes=len(normalized_bytes),
                )
            )
        return processed

    @staticmethod
    def _verify_and_resize_reference(
        raw_bytes: bytes, label: str, *, max_dim: int = 1024
    ) -> bytes:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                img.verify()
            with Image.open(io.BytesIO(raw_bytes)) as img:
                img.load()
                rgb = img.convert("RGB")
                w, h = rgb.size
                if max(w, h) > max_dim:
                    rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
                out = io.BytesIO()
                rgb.save(out, format="PNG", compress_level=3)
                return out.getvalue()
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise ValidationAppError(
                f"Uploaded file '{label}' is not a valid or readable image."
            ) from exc

    @staticmethod
    def attach_paths_to_metadata(
        uploaded_refs: list[UploadedReferenceInput],
        planned_metadata: list[ReferenceMetadata],
    ) -> list[ReferenceMetadata]:
        """Reconcile AI-inferred reference metadata with stored Cloudinary URLs."""
        by_id = {r.reference_id: r for r in uploaded_refs}
        by_name = {r.original_filename: r for r in uploaded_refs}
        resolved: list[ReferenceMetadata] = []
        seen_ids: set[str] = set()

        for item in planned_metadata:
            match = by_id.get(item.reference_id) or by_name.get(item.filename)
            if match:
                seen_ids.add(match.reference_id)
                resolved.append(
                    item.model_copy(
                        update={
                            "reference_id": match.reference_id,
                            "filename": match.original_filename,
                            "file_path": match.file_path,
                        }
                    )
                )

        for ref in uploaded_refs:
            if ref.reference_id not in seen_ids:
                resolved.append(
                    ReferenceMetadata(
                        reference_id=ref.reference_id,
                        filename=ref.original_filename,
                        file_path=ref.file_path,
                        inferred_role="other",
                        description="User-uploaded visual reference.",
                        preservation_instructions="Preserve key visual characteristics where applicable.",
                        apply_to_slides=[],
                    )
                )
        return resolved

    async def load_all_reference_bytes(
        self, uploaded_refs: list[UploadedReferenceInput]
    ) -> list[bytes]:
        """Fetch raw bytes for all uploaded references."""
        uris = [r.file_path for r in uploaded_refs if r.file_path]
        if not uris:
            return []
        return list(await asyncio.gather(*(self.storage.fetch_image_bytes(u) for u in uris)))

    async def load_reference_bytes_for_slide(
        self,
        slide_number: int,
        use_reference_ids: list[str],
        references: list[ReferenceMetadata],
    ) -> list[bytes]:
        """Fetch raw bytes only for references assigned to the given slide."""
        id_set = set(use_reference_ids)
        uris = [
            ref.file_path
            for ref in references
            if ref.file_path and (ref.reference_id in id_set or slide_number in ref.apply_to_slides)
        ]
        if not uris:
            return []
        return list(await asyncio.gather(*(self.storage.fetch_image_bytes(u) for u in uris)))
