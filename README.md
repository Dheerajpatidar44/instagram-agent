# StudioFrame — Instagram AI Image Generation Agent

A custom, production-structured MVP application for generating cohesive **Instagram Carousels (1080×1350, 4:5)** and **Instagram Stories (1080×1920, 9:16)** from any topic, creative brief, or detailed script.

---

## Overview & Features

- **Dual Content Formats**:
  - **Carousel** (`1080 × 1350`, `4:5`, 2–10 slides, default 5)
  - **Story** (`1080 × 1920`, `9:16`, 1–10 frames, default 3)
- **Intelligent Content Planning (Creative Mode & Script Mode)**:
  - Turns short ideas into structured multi-slide arcs or preserves detailed scripts without inventing claims.
- **Global Design System + Visual Planning**:
  - Generates a shared color palette, typography direction, art style, lighting, and per-slide layout plans (`hero`, `split`, `centered_visual`, `editorial`, `comparison`, `cta`) with negative space reserved for typography.
- **Reference Image Support**:
  - Upload up to 5 PNG, JPG, JPEG, or WebP images (up to 10 MB each). The agent infers each reference's role (`product`, `person_character`, `brand`, `logo`, `style`, `composition`, `environment`, `other`) and passes direct image payloads to Gemini image generation models when supported.
- **Programmatic Typography & Pillow Composition**:
  - Separates AI visual generation from exact text rendering (headline, supporting text, CTA, slide numbers, brand name) to eliminate AI-garbled spelling and distorted fonts.
- **Deterministic Validation & Multimodal AI Quality Review**:
  - Validates exact dimensions, file integrity, non-blank artwork, and text bounding boxes in Python, followed by a batch Gemini multimodal review with a bounded 1-attempt correction loop.
- **Single-Slide Regeneration & ZIP Export**:
  - Regenerate any individual slide (with optional correction instructions) without resetting the rest of the carousel. Download individual PNGs or all completed slides as a ZIP archive.

---

## Architecture

- **Frontend**: Next.js (App Router), TypeScript, Tailwind CSS, Lucide Icons
- **Backend**: FastAPI, LangGraph (`StateGraph`), Pydantic v2, Google Gen AI SDK (`google-genai`), Pillow, SQLAlchemy + Async SQLite (`aiosqlite`), Python `zipfile`
- **Workflow Pipeline**:
  `validate_input` → `understand_content` → `plan_content` → `create_design_system` → `plan_visuals` → `generate_images` (bounded concurrency) → `compose_images` (Pillow) → `validate_images` → `review_quality` (Gemini multimodal) → `correction_router` → `correct_images` (max 1 pass) → `finalize`

---

## Prerequisites

- **Python** 3.11+ (verified on Python 3.14)
- **Node.js** 20+ and **npm**
- A **Google AI API key** (`GOOGLE_API_KEY`) from Google AI Studio for real AI generation

---

## Quick Start

### 1. Backend Setup

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

Configure `backend/.env` (created from `backend/.env.example`):

```env
GOOGLE_API_KEY=your_real_google_api_key_here
TEXT_MODEL=gemini-2.5-flash
IMAGE_MODEL=gemini-2.5-flash-image
QUALITY_REVIEW_MODEL=gemini-2.5-flash
DEV_MOCK_MODE=false
```

Start the FastAPI backend:

```bash
uvicorn app.main:app --reload
```

- Backend API: `http://localhost:8000`
- Interactive Swagger Docs: `http://localhost:8000/docs`

### 2. Frontend Setup

In a new terminal:

```bash
cd frontend
npm install
npm run dev
```

Verify `frontend/.env.local` contains:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
```

- Studio UI: `http://localhost:3000`

---

## Environment Variables (`backend/.env`)

| Variable | Default | Description |
| --- | --- | --- |
| `GOOGLE_API_KEY` | `YOUR_API_KEY` | Google AI Studio API key or Vertex AI Express Mode API key (kept strictly backend-only) |
| `GOOGLE_GENAI_USE_ENTERPRISE` | `unset` | Set to `true` to target Vertex AI / Enterprise endpoints (`aiplatform.googleapis.com`) instead of Gemini Developer API |
| `GOOGLE_CLOUD_PROJECT` | `""` | Google Cloud project ID for Vertex AI ADC mode |
| `GOOGLE_CLOUD_LOCATION` | `""` | Google Cloud region (e.g. `us-central1`) for Vertex AI ADC mode |
| `TEXT_MODEL` | `gemini-2.5-flash` | Gemini model for content planning & visual planning |
| `IMAGE_MODEL` | `gemini-2.5-flash-image` | Configurable Google AI image generation model (`gemini-*-image*` or `imagen-*`) |
| `QUALITY_REVIEW_MODEL` | `gemini-2.5-flash` | Gemini multimodal model for final slide quality review |
| `DEV_MOCK_MODE` | `false` | When `true`, uses deterministic local mock planning & labeled mock artwork for offline UI testing |
| `MAX_ACTIVE_WORKFLOWS` | `1` | Max concurrent background generation workflows |
| `MAX_CONCURRENT_IMAGE_GENERATIONS` | `2` | Max concurrent image API requests per workflow |
| `MAX_REGENERATION_ATTEMPTS` | `1` | Max automated QC correction passes |
| `MAX_API_RETRIES` | `2` | Retries for transient network/rate-limit errors |
| `MAX_REFERENCE_IMAGES` | `5` | Max uploaded reference images per generation |
| `MAX_UPLOAD_SIZE_MB` | `10` | Max file size per reference image |
| `CAROUSEL_WIDTH` / `CAROUSEL_HEIGHT` | `1080` / `1350` | Carousel output dimensions (4:5) |
| `STORY_WIDTH` / `STORY_HEIGHT` | `1080` / `1920` | Story output dimensions (9:16) |
| `DATABASE_URL` | `sqlite+aiosqlite:///./instagram_agent.db` | SQLite metadata & plans database |
| `CLOUDINARY_CLOUD_NAME` | `""` | Cloudinary cloud name for storing generated & reference images |
| `CLOUDINARY_API_KEY` | `""` | Cloudinary API key |
| `CLOUDINARY_API_SECRET` | `""` | Cloudinary API secret |
| `CLOUDINARY_FOLDER` | `instagram_agent` | Cloudinary folder prefix for stored images |
| `CLOUDINARY_URL` | `""` | Optional single Cloudinary connection URI (`cloudinary://key:secret@cloud`) |
| `FRONTEND_ORIGIN` | `http://localhost:3000` | Allowed CORS origin |
| `NEWS_FRESHNESS_HOURS` | `48` | Max article age (hours) accepted by verified news research |
| `NEWS_DEDUP_DAYS` | `7` | Days to exclude already-selected/published canonical news URLs |
| `NEWS_DIGEST_COUNT` | `5` | Number of verified news stories included in daily Telegram digest |
| `DEFAULT_CAROUSEL_SLIDE_COUNT` | `4` | Default slide count when picking `Carousel` in Telegram |
| `DAILY_NEWS_SCHEDULER_ENABLED` | `false` | Enable automatic daily news digest trigger in FastAPI lifespan |
| `DAILY_NEWS_TIME_IST` | `09:00` | Daily trigger time (`HH:MM` 24h in IST) |
| `TELEGRAM_ENABLED` | `false` | Enable interactive Telegram Bot long polling & notifications |
| `TELEGRAM_BOT_TOKEN` | `""` | Bot token from `@BotFather` |
| `TELEGRAM_ALLOWED_CHAT_ID` | `""` | Authorized Telegram chat ID (comma-separated if multiple) |
| `INSTAGRAM_ENABLED` | `false` | Enable automatic Instagram Story & Carousel Graph API publishing |
| `INSTAGRAM_IG_USER_ID` | `""` | Instagram Professional (Business/Creator) Account User ID |
| `INSTAGRAM_ACCESS_TOKEN` | `""` | Long-lived Meta Graph API Access Token |
| `INSTAGRAM_GRAPH_API_VERSION` | `v22.0` | Meta Graph API version |

---

## API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Service health & active model configuration |
| `GET` | `/api/generations` | List saved generation projects (`?content_type=carousel\|story`) |
| `POST` | `/api/generations` | Start a new Carousel or Story generation (`multipart/form-data`) |
| `GET` | `/api/generations/{generation_id}` | Poll real-time workflow stage, progress, and image counts |
| `GET` | `/api/generations/{generation_id}/results` | Retrieve slide URLs, statuses, plans, and QC results |
| `POST` | `/api/generations/{generation_id}/slides/{slide_number}/regenerate` | Regenerate a single slide with optional correction instructions |
| `GET` | `/api/generations/{generation_id}/download` | Download all completed slides as a ZIP file |
| `DELETE` | `/api/generations/{generation_id}` | Delete a saved project and its stored assets |
| `GET` | `/api/images/{image_id}` | Serve a composed slide PNG securely (`?download=true` for attachment) |
| `POST` | `/api/automation/news-digest` | Run verified AI/IT/Tech/Data news research & send Telegram digest |
| `GET` | `/api/automation/digests` | List recent verified news digests and candidate statuses |
| `POST` | `/api/automation/digests/{digest_id}/items/{rank}/generate` | Generate Story/Carousel from a verified digest item |
| `POST` | `/api/generations/{generation_id}/publish-instagram` | Publish a completed Story or Carousel via Meta Graph API |

---

## Reference Image Functionality

- Reference uploads are validated (`.png`, `.jpg`, `.jpeg`, `.webp`, ≤ 10 MB, verified readable via Pillow) and saved in `storage/generations/<id>/references/`.
- During visual planning, Gemini inspects attached references once to classify each image (`product`, `person_character`, `brand`, `logo`, `style`, `composition`, `environment`, `other`) and assign them only to relevant slides.
- **Model Capabilities**: Gemini native image models (such as `gemini-2.5-flash-image` or `gemini-3.1-flash-image`) accept direct multimodal reference image inputs alongside the prompt. Standalone `imagen-*` models using `generate_images` do not support direct reference-image payloads and will surface a clear configuration error rather than silently dropping your references.

---

## Testing

Run unit, API, and workflow tests (mocked AI clients, zero API cost):

```bash
cd backend
.venv\Scripts\pytest.exe -v
```

Run the optional live Google AI integration test (requires a valid `GOOGLE_API_KEY` in `backend/.env`):

```bash
cd backend
.venv\Scripts\pytest.exe -m integration -v
```

---

## Troubleshooting & Known Limitations

- **Missing or Invalid `GOOGLE_API_KEY`**: Real generation returns a clear configuration error (`401`/`500`) and never silently falls back to mock images. Set `DEV_MOCK_MODE=true` only if you intentionally want offline mock testing.
- **Unsupported Model ID**: Model IDs are never silently swapped. If `TEXT_MODEL` or `IMAGE_MODEL` returns `404` / unsupported, update `.env` to a model enabled for your Google AI project (e.g., `gemini-2.5-flash` and `gemini-2.5-flash-image`).
- **API Quota / Rate Limits**: Transient `429` rate limits and `5xx`/connection errors are retried with exponential backoff (up to `MAX_API_RETRIES`). Persistent quota exhaustion (`QUOTA_EXHAUSTED`) and safety filter rejections (`SAFETY_REJECTION`) are not blindly retried.
- **In-Process Background Jobs**: This MVP runs background workflows in-process via `asyncio` (no Redis/Celery). Restarting the FastAPI server cancels active in-progress jobs while preserving their last persisted SQLite state.
