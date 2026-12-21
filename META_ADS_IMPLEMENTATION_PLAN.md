# Meta Ads Analyzer & Optimization Agent — Complete Implementation Plan

> **Module Type:** Integrated module inside the existing **IOTA Academy Instagram AI Automation Agent** (NOT a standalone application)  
> **Document Type:** Research, Architecture & Implementation Blueprint (**Documentation Only — Zero Code Modified**)  
> **Research Date:** December 19, 2026  
> **Target Repository:** `c:\Users\HP\Desktop\Instagram_Automation`  
> **Companion UI Placeholder Already Present:** `frontend/app/meta-ads/page.tsx` (sidebar item: `Meta Ads`)

---

## 1. Executive Summary

This document defines the complete engineering blueprint to build a **Meta Ads Analyzer & Optimization Agent** directly inside the existing **Instagram AI Automation Agent** for **IOTA Academy**.

### Core Business Objective
Move beyond raw vanity metrics (views, clicks, or total lead count) to answer four concrete business questions:
1. **Which campaigns, ad sets, and ads actually drive qualified students and admissions** (not just cheap low-intent leads)?
2. **Where inside each video ad do viewers drop off?** (Hook Rate, Hold Rate, Retention Curve, and ThruPlay analysis.)
3. **Why are top-performing ads winning?** (Combining Meta metrics with AI-powered creative structure analysis.)
4. **What should we pause, scale, or test next?** (Human-approved optimization recommendations with strict spend/change guardrails.)

### Critical Architectural Discovery (Verified from Codebase)
The existing Instagram integration supports **Instagram Login tokens (`IGAA...`)** targeting `https://graph.instagram.com/{version}` (see `backend/app/config.py` and `backend/app/services/instagram_publisher_service.py`).  
**Meta Marketing API (`act_{ad_account_id}/campaigns`, `/insights`, `/leads`, etc.) requires a Facebook Login / System User token (`EAA...`) targeting `https://graph.facebook.com/{version}/`**. It **cannot** use an `IGAA...` token or `graph.instagram.com`. Therefore, the Meta Ads module must use a **separate, dedicated `META_ADS_ACCESS_TOKEN` (System User token recommended)** and explicit `graph.facebook.com` base URL helper.

### Recommended Rollout Strategy
- **Start with Level 1 (Monitoring) + Level 2 (AI Recommendations with human approval).**
- Keep **Level 3 (Controlled Automated Execution — pause/resume/budget updates)** disabled by default behind feature flags and explicit spend-change guardrails until historical accuracy and lead-quality attribution are proven.
- Reuse the existing **FastAPI + Neon PostgreSQL (SQLAlchemy async) + asyncio worker + HMAC webhook + Gemini/Vertex AI + Next.js light-theme dashboard** infrastructure.

---

## 2. Existing Architecture Analysis

Every component below was verified directly from the repository on December 19, 2026.

### 2.1 Backend Stack & Core Files (`backend/`)

| Layer | Existing File(s) | Current Responsibility | Reuse / Extension Plan |
| :--- | :--- | :--- | :--- |
| **Entry Point & Lifespan** | `backend/app/main.py` | Creates FastAPI app, registers CORS, `AppError` handler, `/api/health`, 6 routers, and 7 background workers/schedulers in `lifespan()`. | **Extend:** Register `meta_ads_router` and `meta_ads_sync_worker` in `lifespan()`. |
| **Configuration** | `backend/app/config.py` | Pydantic `BaseSettings` loaded from `.env` (Vertex AI/Gemini, Neon DB, Cloudinary, Telegram, IG Graph API, webhooks, admin auth). | **Extend:** Add `META_ADS_*` env vars (token, ad account IDs, API version, sync intervals, target CPL, automation level, CAPI pixel ID). |
| **Admin Auth** | `backend/app/api/auth.py` | Login-only admin authentication via signed `HttpOnly` cookie (`ig_auto_session`) with `require_admin_auth` dependency. | **Reuse directly** for all `/api/dashboard/meta-ads/*` endpoints. |
| **Database Engine** | `backend/app/database/session.py` | Async SQLAlchemy + `asyncpg` + Neon PostgreSQL URL normalization (PgBouncer/SSL) + `init_db()` table/schema sync. | **Reuse directly.** Add new `meta_*` tables to `models.py` (no changes to existing tables). |
| **ORM Models** | `backend/app/database/models.py` | 17 existing tables: `generations`, `generation_images`, `references`, `news_digests`, `news_items`, `telegram_chat_states`, `ig_post_metrics`, `ig_post_metric_snapshots`, `ig_insight_sync_state`, `learning_digests`, `poll_batches`, `auto_dm_settings`, `auto_dm_user_states`, `auto_dm_webhook_events`, `auto_dm_activity_logs`, `comment_dm_rules`, `comment_dm_deliveries`. | **Keep untouched.** Add dedicated `meta_*` tables (Section 13). Reuse concept of immutable snapshots (`ig_post_metric_snapshots`) and sync state (`ig_insight_sync_state`). |
| **Repository** | `backend/app/database/repository.py` | Async repository CRUD helpers. | **Keep untouched.** Add new `backend/app/database/meta_ads_repository.py` to avoid bloating the existing repository. |
| **Meta Graph Helpers** | `backend/app/services/instagram_publisher_service.py` | `resolve_graph_base_url()`, `graph_get_json_with_headers()`, `graph_get_json()` with rate-limit detection (`429`, codes `4, 17, 32, 613`). | **Reference pattern only.** Create dedicated `MetaAdsClient` always targeting `graph.facebook.com/{version}` with `X-Business-Use-Case-Usage` / `X-Ad-Account-Usage` header parsing. |
| **Organic Insights** | `backend/app/services/instagram_insights_service.py` & `backend/app/workers/insights_sync_worker.py` | Background sync of organic IG feed posts, adaptive rate-limit handling, historical snapshots, pure-SQL Key Insights. | **Reuse design pattern** (non-blocking DB-first dashboard + background sync worker + adaptive throttling). |
| **Webhooks** | `backend/app/api/webhooks.py` | `GET/POST /api/webhooks/instagram` with HMAC-SHA256 `_verify_meta_signature()` (`X-Hub-Signature-256`). | **Reuse `_verify_meta_signature()` helper.** Add `GET/POST /api/webhooks/meta-leads` for Facebook Page `leadgen` events (`object == "page"`). |
| **AI / LLM** | `backend/app/services/gemini_service.py` & `genai_client.py` | Google Gen AI SDK (`google-genai>=1.0.0`) supporting Vertex AI Express / Developer API, structured Pydantic JSON output, multimodal image input. | **Reuse directly** for AI Performance Analyzer, Creative Intelligence frame analysis, and new ad suggestions. |
| **Media Storage** | `backend/app/services/storage_service.py` | Cloudinary upload/fetch (`cloudinary>=1.41.0`). | **Reuse optionally** for storing extracted video keyframes (short retention) or authorized uploaded ad creatives. |
| **Telegram Alerts** | `backend/app/services/telegram_bot_service.py` | Existing Telegram bot notifications & interactive review. | **Reuse optionally** for daily ad anomaly digests & high-priority optimization alerts (no core workflow changes). |
| **Other Workers** | `daily_news_scheduler.py`, `learning_story_scheduler.py`, `scheduled_publish_worker.py`, `dm_reminder_worker.py`, `comment_dm_worker.py`, `generation_worker.py`, `job_manager.py` | Asyncio lifecycle workers managed by `main.py`. | **Keep 100% untouched.** Follow the exact same `start()` / `shutdown()` / `trigger_now()` worker contract. |
| **Python Dependencies** | `backend/requirements.txt` | `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `sqlalchemy[asyncio]`, `asyncpg`, `langgraph`, `google-genai`, `pillow`, `cloudinary`, `httpx`, `feedparser`, `playwright`, `pytest`, `pytest-asyncio`. | **No mandatory new package for Phases 1–5.** `cryptography` (Fernet) optional for encrypted token storage; `ffmpeg` / `opencv-python-headless` optional for Phase 6 frame extraction. |

### 2.2 Frontend Stack & Core Files (`frontend/`)

| Area | Existing File(s) | Status | Plan |
| :--- | :--- | :--- | :--- |
| **Framework** | Next.js `16.4.6` (Turbopack), React `19.3.0`, TypeScript, Tailwind CSS `4.3.3`, `lucide-react` | Active | **No charting package installed** — use lightweight custom interactive SVG charts matching `/insights` (`Performance Trend`). |
| **Layout & Sidebar** | `frontend/components/layout/app-shell.tsx`, `frontend/components/layout/sidebar.tsx` | Active | `Meta Ads` (`/meta-ads`) link is **already added**. |
| **Meta Ads Page** | `frontend/app/meta-ads/page.tsx` | UI shell ready | Extend with tabs/sections wired to live `/api/dashboard/meta-ads/*` APIs. |
| **API Client & Types** | `frontend/lib/api/client.ts`, `frontend/lib/api/dashboard.ts`, `frontend/types/dashboard.ts` | Active | Reuse `apiRequest`; add `frontend/lib/api/meta-ads.ts` and `frontend/types/meta-ads.ts` to keep modules clean. |
| **Existing UI Patterns** | `frontend/app/insights/page.tsx`, `frontend/app/dm-automation/page.tsx`, `frontend/app/comments/page.tsx` | Active | Reuse exact light-theme card, pill filter, pagination, modal, and toast patterns. |

### 2.3 Current vs Proposed vs Future
- **Current Functionality:** Organic IG content creation (Stories, Carousels, Single Posts), Insights sync, Auto DM, Comment-to-DM, Telegram bot, Scheduling, Publishing, plus the empty `/meta-ads` UI shell.
- **Proposed Functionality (This Plan):** Meta Marketing API sync (Campaign / Ad Set / Ad), Video Retention & Hook/Hold Analytics, Lead Ads ingestion & CRM quality funnel, AI Performance Analyzer, Creative Intelligence, Approval-based Optimization (Levels 1–2), and controlled Level 3 guardrails.
- **Future Enhancements:** Multi-touch attribution across Google Ads + Meta Ads, automated A/B multivariate experiment tracker, WhatsApp Business Cloud API direct webhook attribution, automated daily PDF/Telegram executive briefing.

---

## 3. Proposed Integrated Architecture

```mermaid
flowchart LR
    subgraph Meta["Meta Platform (graph.facebook.com)"]
        MAPI["Marketing API<br/>(Campaigns / Ad Sets / Ads / Insights)"]
        LAPI["Lead Ads API<br/>(Instant Forms + leadgen Webhook)"]
        CAPI["Conversions API (CAPI)<br/>(CRM Qualification Feedback)"]
    end

    subgraph Backend["Existing FastAPI Backend (Railway)"]
        WH["webhooks.py<br/>POST /api/webhooks/meta-leads"]
        WRK["MetaAdsSyncWorker<br/>(Asyncio Background Worker)"]
        CLI["MetaAdsClient<br/>(httpx + Rate-Limit Backoff)"]
        SVC["Meta Ads Services<br/>(Insights, Video, Leads, AI Analyzer, Optimizer)"]
        AI["Gemini / Vertex AI<br/>(Structured Analysis + Vision)"]
        TG["Telegram Bot<br/>(Optional Alerts)"]
    end

    subgraph Data["Existing Storage"]
        DB[("Neon PostgreSQL<br/>(New meta_* tables)")]
        CLD["Cloudinary<br/>(Optional Keyframes)"]
    end

    subgraph UI["Existing Next.js Dashboard"]
        PAGE["/meta-ads<br/>(Overview, Campaigns, Video, Leads, AI, Settings)"]
    end

    MAPI --> CLI
    LAPI --> WH
    LAPI --> CLI
    CAPI <-- SVC
    WH --> SVC
    WRK --> SVC
    CLI --> SVC
    SVC --> DB
    SVC --> AI
    SVC --> CLD
    SVC --> TG
    DB --> PAGE
    PAGE -->|"Admin Cookie Auth"| SVC
```

### Design Principles
1. **DB-First Non-Blocking Reads:** When the admin opens `/meta-ads`, the frontend always reads immediately from Neon PostgreSQL. A background worker handles Meta API syncing.
2. **Strict Isolation from Existing Pipelines:** Zero changes to Stories, Carousels, Insights, Auto DM, Comment-to-DM, or Telegram polling.
3. **Human-in-the-Loop by Default:** AI never silently spends money or pauses profitable ads.

---

## 4. Meta Marketing API Integration

### 4.1 Prerequisites & Account Hierarchy
1. **Meta Developer App:** Use the existing Meta App (or create a dedicated Business-type app) with the **Marketing API** product added.
2. **Meta Business Manager (Business Portfolio):** Connect:
   - Facebook Ad Account (`act_<AD_ACCOUNT_ID>`)
   - Facebook Page (owns Lead Ads Instant Forms & page webhooks)
   - Instagram Business Account (`@iotaacademy.in`, linked to the Facebook Page for IG ad placements)
3. **Token Strategy (Strongly Recommended):**
   - **Production:** Create a **System User** in Meta Business Manager → assign the Ad Account & Page → generate a **non-expiring System User Access Token (`EAA...`)** with minimum required scopes.
   - **Alternative (Development only):** Short-lived User Token (1–2h) exchanged for a Long-Lived User Token (~60 days) via `GET /oauth/access_token?grant_type=fb_exchange_token`.
4. **Base URL & Versioning:**
   - Always use **`https://graph.facebook.com/{META_ADS_API_VERSION}/`** (configurable via env, e.g. `v22.0` — verify latest stable version before implementation).
   - **Never** route Marketing API calls through `graph.instagram.com`.

### 4.2 Permissions Matrix (Least-Privilege Approach)

| Permission | Needed For | Required for Level 1 (Read)? | Required for Level 3 (Write)? | App Review / Business Verification |
| :--- | :--- | :---: | :---: | :--- |
| `ads_read` | Reading campaigns, ad sets, ads, creatives, and Insights metrics. | **Yes** | Yes | Required for Standard/Advanced access across external accounts; for your **own** Business Manager System User, verify Standard Access works immediately without full public App Review. |
| `ads_management` | Pausing/resuming ads, updating budgets/bids, creating experiments. | No (read works with `ads_read`) | **Yes** | Stricter review if serving external clients; keep disabled until Level 3 is approved. |
| `leads_retrieval` | Fetching submitted Instant Form lead details via `GET /{leadgen_id}`. | Only for Instant Forms | No | Requires Business Verification + Page Admin assignment / Lead Access Manager permission. |
| `pages_read_engagement` | Reading Page metadata & Instant Form definitions (`/{page_id}/leadgen_forms`). | Only for Instant Forms | No | Standard Page permission. |
| `pages_manage_metadata` | Subscribing the app to Page `leadgen` webhooks (`POST /{page_id}/subscribed_apps`). | Only for real-time lead webhooks | No | Required to receive real-time `leadgen` webhook events. |
| `pages_show_list` | Listing Pages accessible to the token when setting up account links. | Helpful | No | Standard helper permission. |

### 4.3 Rate Limits, Pagination & Error Handling
- **Headers to Parse on Every Response:**
  - `X-Business-Use-Case-Usage` (JSON containing `call_count`, `total_cputime`, `total_time`, `estimated_time_to_regain_access`)
  - `X-Ad-Account-Usage` (JSON containing `acc_id_util_pct`)
  - `X-App-Usage`
- **Adaptive Throttling Rules:**
  - Usage `< 70%`: Normal bounded concurrency (`asyncio.Semaphore(3)`).
  - Usage `70–85%`: Drop to sequential + `2–5s` jitter delay.
  - Usage `> 85%` or error codes `4, 17, 32, 613, 80004`: Pause sync cleanly, persist `rate_limit_reset_at` in DB, and resume on the next worker cycle.
- **Cursor Pagination:** Follow `paging.cursors.after` (or `paging.next`) with bounded `limit=100` until no cursor remains.
- **Async Insights Reports (for large historical backfills):** Use `POST /act_{id}/insights` (creates async report job `report_run_id`), poll until `async_status == "Job Completed"`, then fetch `/v22.0/{report_run_id}/insights`.
- **Multiple Ad Accounts:** All DB records include `ad_account_id` (foreign key to `meta_ad_accounts.id`), enabling seamless switching or aggregation across multiple accounts.

### 4.4 Secure Token Storage
- Store primary System User token in Railway environment variable (`META_ADS_ACCESS_TOKEN`).
- If admins connect tokens dynamically via UI, encrypt at rest using **Fernet symmetric encryption** (`META_ADS_TOKEN_ENCRYPTION_KEY`) before writing to `meta_ad_accounts.encrypted_access_token`.
- Never log raw tokens, never return tokens in API responses (return masked preview like `EAA...x9f2` only).

---

## 5. Campaign, Ad Set, and Ad-Level Analytics

### 5.1 Hierarchy & Endpoints

| Level | Endpoint | Key Metadata Fields |
| :--- | :--- | :--- |
| **Account** | `GET /v22.0/act_{ad_account_id}` | `id,account_id,name,currency,timezone_name,account_status,amount_spent` |
| **Campaign** | `GET /v22.0/act_{ad_account_id}/campaigns` | `id,name,objective,status,effective_status,daily_budget,lifetime_budget,budget_remaining,start_time,stop_time,created_time,updated_time` |
| **Ad Set** | `GET /v22.0/act_{ad_account_id}/adsets` | `id,campaign_id,name,status,effective_status,optimization_goal,billing_event,bid_strategy,daily_budget,lifetime_budget,attribution_spec,targeting,start_time,end_time` |
| **Ad** | `GET /v22.0/act_{ad_account_id}/ads` | `id,campaign_id,adset_id,name,status,effective_status,creative{id,name,object_story_spec,thumbnail_url,image_url,video_id,call_to_action_type},created_time,updated_time` |
| **Insights** | `GET /v22.0/act_{ad_account_id}/insights` | `level` = `campaign` \| `adset` \| `ad`, `time_increment=1` for daily series |

> **Important Unit Note:** Meta returns `daily_budget` and `lifetime_budget` in the **smallest currency unit** (e.g., paise for `INR` → divide by `100`). Meanwhile, Insights `spend` is returned as a decimal string in major currency units (e.g., `"1450.50"` INR). Always normalize explicitly in `MetaAdsClient`.

### 5.2 Core Insights Fields & Request Example

```http
GET https://graph.facebook.com/v22.0/act_1234567890/insights
  ?level=ad
  &time_increment=1
  &time_range={"since":"2026-12-01","until":"2026-12-19"}
  &action_attribution_windows=["7d_click","1d_view"]
  &fields=campaign_id,campaign_name,adset_id,adset_name,ad_id,ad_name,objective,date_start,date_stop,spend,impressions,reach,frequency,cpm,cpc,ctr,clicks,inline_link_clicks,actions,cost_per_action_type,video_play_actions,video_thruplay_watched_actions,video_p25_watched_actions,video_p50_watched_actions,video_p75_watched_actions,video_p95_watched_actions,video_p100_watched_actions,video_avg_time_watched_actions,video_play_curve_actions
  &limit=100
  &access_token=<SYSTEM_USER_TOKEN>
```

### 5.3 Extracting `actions` & `cost_per_action_type`
Meta returns conversions inside arrays of `{ "action_type": "...", "value": "..." }`:
- **Landing Page Views:** `action_type == "landing_page_view"`
- **Instant Form / Pixel Leads:** `action_type == "lead"` (also inspect `onsite_conversion.lead_grouped` and `offsite_conversion.fb_pixel_lead` without double-counting!)
- **WhatsApp / Messaging Conversations:** `action_type == "onsite_conversion.messaging_conversation_started_7d"`
- **3-Second Video Plays:** `action_type == "video_view"` inside `actions` (verified standard field; see Section 6).

### 5.4 Historical Data & Daily Trends
- **Initial Backfill:** Pull up to **90–180 days** (or account lifetime) using `time_increment=1` in 30-day chunks via Async Insights Report.
- **Attribution Lag Window:** Because Meta's `7d_click` attribution updates past days retroactively, always re-sync the **last 7 days** on every daily refresh pass (upsert by `(ad_account_id, entity_level, entity_id, date_start)`).

---

## 6. Advanced Video Ads Analytics

### 6.1 Available Meta Video Metrics & Compatibility

| Metric | Meta API Field | Status / Caveat (Verified Dec 2026) |
| :--- | :--- | :--- |
| **Video Plays (starts)** | `video_play_actions` | Supported directly. Counts play starts (including autoplay). |
| **3-Second Video Plays** | `actions` where `action_type == "video_view"` *(note: legacy `video_3_sec_watched_actions` may be absent/deprecated on newer versions)* | **Needs practical verification** against your live API version — extract `video_view` from `actions` as primary reliable source with fallback check. |
| **ThruPlays** | `video_thruplay_watched_actions` | Supported directly. Played to completion **or** ≥15 seconds (whichever comes first). Cannot be queried with certain sampled breakdowns like `dma`. |
| **25% / 50% / 75% / 95% / 100% Watched** | `video_p25_watched_actions`, `video_p50_watched_actions`, `video_p75_watched_actions`, `video_p95_watched_actions`, `video_p100_watched_actions` | Supported directly for video ads. Null/omitted for static image ads. |
| **Average Watch Time (sec)** | `video_avg_time_watched_actions` | Supported directly (returned in seconds inside action array). |
| **Video Play Curve** | `video_play_curve_actions` | Returns array of percentages (`0–100`): indices `0–14` = seconds `0..14`; `15–17` = `[15–20s), [20–25s), [25–30s)`; `18–20` = `[30–40s), [40–50s), [50–60s)`. Must be requested explicitly; **needs live validation** per ad format. |
| **Retention Graph** | `video_play_retention_graph_actions` | **May be deprecated / unavailable** depending on API version — use `video_play_curve_actions` as primary curve and verify availability during Phase 3 spike. |
| **Completion Rate (derived)** | Computed: `(video_p100 / video_plays) × 100` | Derived in backend (not a raw Meta field). Guard against division by zero. |

> **Sample Video Insights Fragment:**
> ```json
> {
>   "video_play_actions": [{ "action_type": "video_view", "value": "8420" }],
>   "video_thruplay_watched_actions": [{ "action_type": "video_view", "value": "1950" }],
>   "video_p25_watched_actions": [{ "action_type": "video_view", "value": "3100" }],
>   "video_p50_watched_actions": [{ "action_type": "video_view", "value": "1820" }],
>   "video_p75_watched_actions": [{ "action_type": "video_view", "value": "1140" }],
>   "video_p95_watched_actions": [{ "action_type": "video_view", "value": "680" }],
>   "video_p100_watched_actions": [{ "action_type": "video_view", "value": "590" }],
>   "video_avg_time_watched_actions": [{ "action_type": "video_view", "value": "9" }],
>   "video_play_curve_actions": [{ "action_type": "video_view", "value": [100, 62, 48, 39, 34, 30, 27, 25, 23, 21, 20, 19, 18, 17, 16, 13, 10, 8, 6, 4, 3] }]
> }
> ```

### 6.2 Hook Rate & Hold Rate Formulas

1. **Hook Rate (Thumb-Stop Ratio):**
   ```text
   Hook Rate (%) = (3-Second Video Plays / Impressions) × 100
   ```
   - *Denominator Choice:* Uses `impressions` (total opportunities to scroll past), matching standard paid-social benchmarks.
   - *Limitation:* Autoplay in feed inflates 3s views for silent visual hooks even when viewers have zero intent; always pair Hook Rate with CTR and Qualified Lead Rate.

2. **Hold Rate (Primary Definition — Always Label Explicitly in UI):**
   ```text
   Hold Rate (%) = (ThruPlays / 3-Second Video Plays) × 100
   ```
   - *Alternative Definition:* `ThruPlays / Impressions` ("ThruPlay Rate") or `Video 50% / 3-Second Views` (useful for long >60s educational videos where ThruPlay only measures 15s!).
   - *Best Practice:* Display the tooltip `"Hold Rate = ThruPlays ÷ 3s Video Plays"` right in the dashboard so there is zero ambiguity.

### 6.3 Retention Visualization & Diagnostics
- Render an **interactive SVG retention curve** (matching `/insights` chart style) plotting `video_play_curve_actions` alongside the 25% / 50% / 75% / 100% milestone drop-off table.
- **Aggregate vs Individual Tracking:** Meta only exposes **aggregated, anonymized cohort percentages** — it does **NOT** expose which specific viewer dropped off at second 4.
- **Actionable Diagnostics:**
  - Sharp drop `0s → 3s`: Weak opening visual/hook or mismatched audience.
  - Sharp drop `3s → 10s`: Intro too slow (too much logo/greeting before value).
  - Flat `10s → 50%` but low CTR: Good content, weak or late CTA.
  - High completion + low leads: Engaging but non-transactional angle or landing-page/form friction.

---

## 7. Lead Generation & Lead Quality Analytics

### 7.1 Lead Sources Are NOT Retrieved the Same Way

| Lead Source | Retrieval Method | Attribution Data Available | Important Constraint |
| :--- | :--- | :--- | :--- |
| **Meta Instant Forms (Lead Ads)** | Real-time `leadgen` webhook (`POST /api/webhooks/meta-leads`) + `GET /{leadgen_id}` with Page Access Token (fallback: `GET /{form_id}/leads` polling). | `ad_id`, `adset_id`, `campaign_id`, `form_id`, `is_organic`. | **Meta deletes API access to Instant Form leads after 90 days!** Must ingest & store in Neon PostgreSQL immediately. |
| **Website Leads (Landing Page)** | Captured on IOTA website form backend → forwarded to our `/api/webhooks/website-leads` (or CRM sync) with UTM params (`utm_source`, `utm_campaign`, `utm_content`, `fbclid`). | `fbclid`, UTMs, Meta Pixel `fbc`/`fbp` cookies. | **Cannot** be pulled as PII from Meta Marketing API; Meta Insights only gives aggregate counts. |
| **WhatsApp Click-to-Message Leads** | Captured via WhatsApp Business Cloud API webhook or manual counselor CRM entry (with `referral.source_id` containing `ad_id`). | `ad_id` inside WhatsApp `referral` object (if using WhatsApp Cloud API). | Personal/standard WhatsApp Business App does **not** expose automated webhooks; requires Cloud API or CRM tagging. |

### 7.2 Lead Lifecycle & Quality Funnel
Every lead stored in `meta_leads` progresses through a tracked lifecycle (every transition logged in `meta_lead_status_history`):

```text
new → contacted → interested → qualified → admission_converted
                                         ↘ lost
```

**Core Business Metrics (Computed from Neon PostgreSQL + Meta Spend):**
- **Total Leads** (deduplicated by `source_lead_id` or normalized phone/email within configurable window)
- **Contacted / Interested / Qualified / Admission Conversions**
- **CPL** (Cost per Lead) = `Spend ÷ Total Leads`
- **CPQL** (Cost per Qualified Lead) = `Spend ÷ Qualified Leads`
- **CPA** (Cost per Admission) = `Spend ÷ Admission Conversions`
- **Lead-to-Admission Conversion Rate (%)** = `(Admission Conversions ÷ Total Leads) × 100`

### 7.3 Duplicate Lead Handling
- Primary dedup key: `UNIQUE(source, external_lead_id)` (prevents webhook retries from creating duplicates).
- Secondary soft-match warning: normalize `phone` (E.164 `+91...`) & `email` (lowercase) to flag repeat inquiries within 30 days as `is_duplicate_inquiry=true` (keep record for history, exclude from unique student count).

### 7.4 Closing the Loop: Meta Conversions API (CAPI for CRM)
When a counselor marks a lead as `qualified` or `admission_converted` inside the dashboard (or via CRM sync):
- Send a server-side event to `POST https://graph.facebook.com/v22.0/{DATASET_OR_PIXEL_ID}/events`:
  - `event_name`: `"QualifiedLead"` or `"Purchase"` / `"AdmissionConverted"`
  - `event_time`: Unix timestamp
  - `action_source`: `"system_generated"`
  - `user_data`: `lead_id` (Meta Instant Form ID) + SHA-256 hashed `em` / `ph` (never plain text!)
  - `custom_data`: `{ "event_source": "crm", "lead_event_source": "IOTA_Academy_CRM", "value": <course_fee_optional>, "currency": "INR" }`
- This trains Meta's delivery algorithm to find **actual admissions**, not just form fillers.

---

## 8. AI-Powered Ad Performance Analyzer

Instead of rigid hardcoded rules (`if CPL > 100: pause()`), build a **hybrid two-stage analyzer**:
1. **Stage A — Deterministic Statistical Pre-Analyzer (Python + PostgreSQL):**
   - Computes objective-normalized baselines **from the account's own historical rolling 30/90-day data** (median & IQR) + configurable business targets (`target_cpl_inr`, `min_qualified_rate_pct`, `min_sample_spend_inr`, `min_sample_leads`).
   - Assigns a **Reliability Grade**:
     - `insufficient_data` (e.g., spend < `min_sample_spend_inr` or `< 3` days or `< 1,000` impressions) → **never** recommend killing an ad prematurely!
     - `moderate` / `high` confidence.
   - Detects **signals**:
     - **Creative Fatigue:** `frequency` rising sharply while `CTR` drops & `CPL` climbs over consecutive 3–5 day windows.
     - **Rising CPL:** Current 7d CPL > historical 30d median CPL beyond configurable drift band.
     - **Good Views, Poor Leads:** High Hook/Hold Rate, healthy video watches, low CTR or low lead conversion.
     - **Low Views, High Quality:** Modest reach/CPL slightly higher, **but** highest Qualified Lead & Admission Rate.
     - **Scale Candidate:** Consistently beating target CPL/CPQL with sufficient sample size and low frequency.
2. **Stage B — Gemini / Vertex AI Reasoning Layer (`gemini_service.py`):**
   - Receives the structured JSON facts (never raw tables blindly) + campaign objective + business targets + recent optimization history.
   - Produces structured Pydantic recommendations (`reason`, `confidence`, `evidence_metrics`, `caveats_correlation_vs_causation`, `suggested_action`, `expected_impact`).
   - **Correlation vs Causation Guardrail:** Prompt explicitly instructs Gemini to flag confounding changes (e.g., *"Audience and budget changed on the same day — cannot isolate creative effect"*).

---

## 9. Creative Intelligence & Video Analysis

### 9.1 What Meta API Actually Gives vs What Needs Original Assets
- **Directly Available via API:** `creative.name`, `object_story_spec` (primary text, headline, CTA type, link URL), `thumbnail_url`, `video_id`, and sometimes `source` URL via `GET /{video_id}?fields=source,length,picture`.
- **Limitation (Verified):** Depending on ad type, privacy/ownership, or copyright/dynamic creative rules, Meta **does NOT guarantee downloadable raw HD video bytes** for every ad.
- **Practical Strategy:**
  1. Attempt authorized `source` URL retrieval if accessible and owned by the Business Manager.
  2. Support optional **direct video upload / Cloudinary reference link** mapped to `ad_id` for deep creative breakdown.
  3. If only `thumbnail_url` + ad copy + Meta retention curve are available, run a **metadata + thumbnail + curve analysis** gracefully without failing.

### 9.2 AI Creative Analysis Pipeline
1. Fetch creative metadata + video length + retention curve (`video_play_curve_actions`).
2. *(Optional Phase 6, requires `ffmpeg` or uploaded clips)* Extract 5–8 strategic keyframes: `0.5s`, `2.0s` (hook), `5.0s`, `25%`, `50%`, `75%`, and CTA frame.
3. Pass frames + retention curve + ad copy + performance summary to **Gemini multimodal Vision (`gemini_service.py`)**.
4. Extract structured JSON:
   - `hook_type` (question / bold claim / problem / demo / testimonial / visual shock)
   - `opening_3s_score` & critique
   - `intro_pacing_note`
   - `value_prop_clarity`
   - `cta_placement_and_clarity`
   - `recommended_edits` (e.g., *"Cut 4-second logo intro"*, *"Show outcome in frame 1"*, *"Test 25–35s version"*).
5. Compare winning vs losing creative structures across the account's historical ads.

---

## 10. Creative Testing & New Ad Recommendations

The AI suggests structured experiments tailored to **IOTA Academy's audience** (students, freshers, job seekers, working professionals, Tier 1 & Tier 2 cities):
- **Ad Archetypes to Test:** Educational mini-lesson, problem-solution, course/placement showcase, student testimonial, career roadmap, comparison ("Self-study vs Structured"), instructor intro, short-form hook-first reel ad.
- **Structured Experiment Tracking:**
  - Isolate **one primary variable** per test (`hook`, `format`, `duration`, `CTA`, or `offer`).
  - Record hypothesis, start date, budget cap, primary success KPI (`CPQL` or `CPL` or `Hook Rate`), and minimum spend before declaring a winner.
  - Explicitly warn if two variables (e.g., audience AND creative) changed simultaneously so results aren't misattributed.

---

## 11. Intelligent Ad Optimization (3 Automation Levels)

| Level | Mode | Capabilities | Default State |
| :--- | :--- | :--- | :---: |
| **LEVEL 1** | **Monitoring Only** | Sync campaigns/ad sets/ads, display dashboards, video analytics, lead funnel, anomaly alerts. | **Enabled first** |
| **LEVEL 2** | **Recommendation Mode** | AI generates prioritized recommendations (`pause_ad`, `resume_ad`, `increase_budget`, `decrease_budget`, `test_new_creative`, `review_audience`, `investigate_lead_quality`). User clicks **Approve** or **Reject** (with note). | **Recommended primary mode** |
| **LEVEL 3** | **Controlled Automation** | Executes **explicitly approved** (or tightly rule-bounded) actions via `POST /{ad_id}` / `POST /{adset_id}` (`status=PAUSED`/`ACTIVE`, `daily_budget=...`). | **Disabled by default** |

### Why NOT Enable Fully Automatic Budget/Pause Initially?
1. **Delayed Attribution:** A lead from today may become a qualified student 5–10 days later; auto-pausing on 48h CPL kills high-quality ads prematurely.
2. **Meta Learning Phase Resets:** Aggressive budget changes (>20–30%) reset Meta's delivery algorithm and spike CPL.
3. **API/Sync Glitches:** A temporary reporting lag could look like "0 leads" and trigger a false pause.

### Level 3 Mandatory Safeguards
- Feature flag `META_ADS_AUTOMATION_LEVEL=2` (must explicitly set to `3` to enable writes).
- Hard **max budget increase % per change** (e.g., `20%`) and **max daily account spend cap**.
- Mandatory **cooling period** (e.g., 48h) before editing the same ad set/ad again.
- Full immutable audit log (`meta_optimization_actions`) capturing `before_state_json`, `after_state_json`, `approved_by`, `executed_at`, and `api_response` — enabling **1-click rollback** (`pause ↔ resume`, restore previous budget).

---

## 12. Dashboard & UI/UX Design (Next.js Integration)

Integrated directly inside the existing `/meta-ads` route (`frontend/app/meta-ads/page.tsx`) using the exact light-theme design system already established in `/insights`, `/dm-automation`, and `/comments`.

### Top Controls (Always Visible)
- **Account Selector** (shown when >1 Ad Account is connected)
- **Date Range Filter:** `Today` | `Yesterday` | `Last 7 Days` | `Last 30 Days` | `Custom Range`
- **Sync Status Pill** (`Last Sync: 12:30 PM`) + **Sync Now** button

### Tab Navigation (Clean & Minimal)
1. **Overview:**
   - 4–6 KPI cards (`Total Spend`, `Impressions / Reach`, `Total Leads`, `Avg CPL`, `Avg Hook Rate`, `Avg Hold Rate`)
   - Compact highlights strip: **Best Performing Ad** & **Ads Requiring Attention**
   - Spend vs Leads / CPL interactive SVG trend chart
2. **Campaigns → Ad Sets → Ads (Drill-Down Table):**
   - Click any Campaign → filters Ad Sets → click any Ad Set → shows Individual Ads.
   - Columns: Name, Status badge, Objective, Spend, Reach, CTR, CPC, Leads, CPL, Qualified Leads, CPQL.
3. **Video Analytics:**
   - Video Ads leaderboard sorted by Hook Rate, Hold Rate, or Completion Rate.
   - Expandable **Retention Curve SVG** (`video_play_curve_actions`) + `25% / 50% / 75% / 100%` drop-off bar + Avg Watch Time.
4. **Lead Quality:**
   - Visual funnel bar (`New → Contacted → Interested → Qualified → Admission Converted | Lost`).
   - Source breakdown (Instant Forms vs Website vs WhatsApp).
   - Quick lead table with inline status dropdown (updating triggers optional CAPI feedback & logs history).
5. **Creative Analysis:**
   - Thumbnail + copy + Hook/Hold/CPL side-by-side + AI critique & "New Creative Test Ideas" cards.
6. **AI Recommendations:**
   - Filterable cards (`High Impact`, `Needs Review`, `Approved`, `Rejected`).
   - Each card shows: Evidence metrics, confidence badge, caveat note, **Approve** / **Reject** buttons.
7. **History & Settings:**
   - **Optimization History** (immutable audit log + rollback button).
   - **Meta Account Settings** (connected Ad Account status, masked token status, Target CPL, Min Sample Spend, Automation Level `1 / 2 / 3`, CAPI toggle).

---

## 13. Database Architecture (Neon PostgreSQL)

All new tables are **strictly additive** (prefixed `meta_`). Zero modifications to the 17 existing tables. Compatible with SQLAlchemy async + `init_db()` (`Base.metadata.create_all`).

```mermaid
erDiagram
    meta_ad_accounts ||--o{ meta_campaigns : owns
    meta_campaigns ||--o{ meta_ad_sets : contains
    meta_ad_sets ||--o{ meta_ads : contains
    meta_ad_accounts ||--o{ meta_ad_insights_daily : tracks
    meta_ads ||--o{ meta_video_insights_daily : tracks
    meta_ads ||--o{ meta_leads : generates
    meta_leads ||--o{ meta_lead_status_history : logs
    meta_ads ||--o{ meta_creative_analyses : analyzed_by
    meta_ad_accounts ||--o{ meta_ai_recommendations : receives
    meta_ai_recommendations ||--o{ meta_optimization_actions : executes
    meta_ad_accounts ||--o{ meta_sync_runs : records
```

| Proposed Table | Purpose | Key Columns | Constraints & Indexes | Retention |
| :--- | :--- | :--- | :--- | :--- |
| `meta_ad_accounts` | Connected ad accounts, targets & encrypted optional token. | `id` (PK), `ad_account_id` (unique), `name`, `currency`, `timezone_name`, `automation_level`, `target_cpl`, `min_sample_spend`, `encrypted_access_token`, `is_active`, `sync_status`, `last_synced_at` | `UNIQUE(ad_account_id)` | Indefinite |
| `meta_campaigns` | Campaign metadata cache. | `id` (PK = Meta campaign ID), `account_id` (FK), `name`, `objective`, `status`, `effective_status`, `daily_budget`, `lifetime_budget`, `start_time`, `stop_time`, `updated_at` | `INDEX(account_id, effective_status)` | Indefinite |
| `meta_ad_sets` | Ad Set metadata & targeting summary. | `id` (PK = Meta adset ID), `account_id` (FK), `campaign_id` (FK), `name`, `status`, `effective_status`, `optimization_goal`, `bid_strategy`, `daily_budget`, `lifetime_budget`, `attribution_spec_json`, `targeting_summary_json` | `INDEX(campaign_id)`, `INDEX(account_id)` | Indefinite |
| `meta_ads` | Individual Ad & creative metadata. | `id` (PK = Meta ad ID), `account_id` (FK), `campaign_id` (FK), `adset_id` (FK), `name`, `status`, `effective_status`, `creative_id`, `video_id`, `creative_format`, `thumbnail_url`, `ad_copy_text`, `cta_type`, `source_asset_url` | `INDEX(adset_id)`, `INDEX(creative_format)` | Indefinite |
| `meta_ad_insights_daily` | Daily metrics for campaign, adset, and ad levels. | `id` (PK), `account_id` (FK), `entity_level` (`campaign\|adset\|ad`), `entity_id`, `date_start` (DATE), `spend`, `impressions`, `reach`, `frequency`, `cpm`, `cpc`, `ctr`, `clicks`, `link_clicks`, `landing_page_views`, `leads`, `messaging_conversations`, `actions_json`, `fetched_at` | `UNIQUE(account_id, entity_level, entity_id, date_start)`, `INDEX(date_start)` | 24 months+ |
| `meta_video_insights_daily` | Daily video metrics & play curve arrays. | `id` (PK), `account_id` (FK), `ad_id` (FK), `date_start` (DATE), `video_plays`, `video_3s_views`, `thruplays`, `p25`, `p50`, `p75`, `p95`, `p100`, `avg_watch_time_sec`, `hook_rate_pct`, `hold_rate_pct`, `completion_rate_pct`, `play_curve_json` | `UNIQUE(ad_id, date_start)` | 18 months+ |
| `meta_leads` | Unified leads across Instant Forms, Website & WhatsApp. | `id` (PK), `account_id` (FK), `ad_id` (FK nullable), `campaign_id`, `form_id`, `source` (`instant_form\|website\|whatsapp`), `external_lead_id`, `full_name`, `email`, `phone_normalized`, `city`, `current_status`, `is_duplicate_inquiry`, `raw_fields_json`, `capi_last_sent_status`, `lead_created_at` | `UNIQUE(source, external_lead_id)`, `INDEX(phone_normalized)`, `INDEX(current_status)` | Retain per privacy policy (e.g. 12–24m; PII anonymization option) |
| `meta_lead_status_history` | Immutable audit trail of lead funnel transitions. | `id` (PK), `lead_id` (FK), `from_status`, `to_status`, `changed_by`, `note`, `created_at` | `INDEX(lead_id, created_at)` | Indefinite (lightweight) |
| `meta_creative_analyses` | Gemini creative intelligence & hook critiques. | `id` (PK), `ad_id` (FK), `analysis_source` (`video_frames\|thumbnail_and_copy`), `hook_type`, `opening_3s_score`, `summary`, `recommendations_json`, `created_at` | `INDEX(ad_id, created_at)` | Indefinite |
| `meta_ai_recommendations` | AI-generated optimization suggestions awaiting approval. | `id` (PK), `account_id` (FK), `entity_level`, `entity_id`, `recommendation_type`, `priority`, `confidence`, `title`, `rationale`, `evidence_json`, `proposed_change_json`, `status` (`pending\|approved\|rejected\|executed\|expired`), `decided_by`, `decided_at` | `INDEX(account_id, status)` | 12 months |
| `meta_optimization_actions` | Immutable log of executed Level 3 writes & rollbacks. | `id` (PK), `recommendation_id` (FK nullable), `account_id` (FK), `entity_level`, `entity_id`, `action_type`, `before_state_json`, `after_state_json`, `status` (`executed\|failed\|rolled_back`), `api_response_json`, `executed_by`, `executed_at` | `INDEX(account_id, executed_at)` | Indefinite (compliance) |
| `meta_sync_runs` | History of background sync jobs & errors. | `id` (PK), `account_id` (FK), `sync_type` (`backfill\|incremental\|daily\|manual`), `status`, `records_upserted`, `api_usage_pct`, `error_message`, `started_at`, `completed_at` | `INDEX(account_id, started_at)` | 90 days |
| `meta_webhook_events` | Idempotency log for Meta Page `leadgen` webhooks. | `id` (PK), `event_key` (unique = `leadgen_id`), `object_type`, `payload_json`, `status`, `received_at` | `UNIQUE(event_key)` | 30 days cleanup (preserves `meta_leads`!) |

---

## 14. Background Jobs & Data Synchronization

Implement `backend/app/workers/meta_ads_sync_worker.py` following the exact `start()` / `shutdown()` / `trigger_now()` pattern used by `insights_sync_worker.py`.

| Job | Schedule (IST `Asia/Kolkata`) | Purpose |
| :--- | :--- | :--- |
| **Initial Historical Backfill** | One-time on account connect (or manual trigger) | Pulls 90 days (configurable) of Campaigns, Ad Sets, Ads, daily Insights, and Video curves using Async Insights Reports. |
| **Frequent Performance Sync** | Every **30–60 minutes** (configurable) | Syncs `today` + `yesterday` metrics for **ACTIVE** campaigns/ads only (low API cost). |
| **Daily Reconciliation Sync** | **02:00 AM IST** daily | Re-syncs the **last 7 days** to capture Meta's delayed `7d_click` attribution updates & syncs account metadata. |
| **Real-Time Lead Ingestion** | Instant webhook (`POST /api/webhooks/meta-leads`) + 15-min fallback poll | Captures Instant Form leads immediately (never loses data past Meta's 90-day API retention). |
| **AI Analysis Job** | Daily **08:00 AM IST** (or manual "Analyze Now") | Runs deterministic stats first; calls Gemini **only** when new data crossed meaningful thresholds (saves LLM cost!). |
| **Retention Cleanup** | Daily | Purges `meta_webhook_events` older than 30 days and `meta_sync_runs` older than 90 days (never deletes leads or historical metrics). |

**Reliability:**
- Exponential backoff with jitter on transient `5xx` / timeout errors.
- Upsert semantics guarantee idempotent re-runs with zero duplicates.
- All timestamps stored in **UTC** (`DateTime(timezone=True)`); daily report boundaries (`date_start`) respect the **Ad Account's configured timezone** (`Asia/Kolkata`).

---

## 15. Proposed File Structure (Do Not Create Yet)

```text
backend/app/
├── api/
│   ├── meta_ads.py                   # Protected admin endpoints (/api/dashboard/meta-ads/*)
│   └── webhooks.py                   # [EXTEND] Add GET/POST /api/webhooks/meta-leads
├── database/
│   ├── models.py                     # [EXTEND] Add meta_* ORM models (additive only)
│   └── meta_ads_repository.py        # Dedicated async CRUD & upsert queries
├── schemas/
│   └── meta_ads.py                   # Pydantic request/response & AI output schemas
├── prompts/
│   └── meta_ads.py                   # Gemini prompts for performance & creative analysis
├── services/
│   ├── meta_ads_client.py            # Async httpx client for graph.facebook.com + rate-limit tracking
│   ├── meta_ads_sync_service.py      # Backfill, incremental sync, & daily reconciliation
│   ├── meta_ads_video_service.py     # Hook Rate, Hold Rate, play-curve parsing & diagnostics
│   ├── meta_ads_lead_service.py      # Lead ingestion, dedup, lifecycle updates, & CAPI feedback
│   ├── meta_ads_analyzer_service.py  # Statistical pre-analyzer + Gemini reasoning layer
│   ├── meta_ads_creative_service.py  # Creative metadata & optional keyframe AI analysis
│   └── meta_ads_optimizer_service.py # Approval workflow, Level 3 guardrails, execution & rollback
├── workers/
│   └── meta_ads_sync_worker.py       # Background asyncio scheduler/sync worker
├── config.py                         # [EXTEND] Add META_ADS_* env settings
└── main.py                           # [EXTEND] Register meta_ads_router & worker

frontend/
├── types/meta-ads.ts                 # TypeScript interfaces for campaigns, video, leads, AI
├── lib/api/meta-ads.ts               # Typed API helper wrappers reusing apiRequest
├── components/meta-ads/
│   ├── overview-tab.tsx              # KPI cards, trend SVG chart, winners/attention strip
│   ├── campaigns-tab.tsx             # Campaign → Ad Set → Ad drill-down table
│   ├── video-analytics-tab.tsx       # Video leaderboard + interactive SVG retention curve
│   ├── leads-tab.tsx                 # Funnel bar, source breakdown, inline status updates
│   ├── creative-tab.tsx              # AI creative critique & experiment suggestions
│   ├── recommendations-tab.tsx       # Approve / Reject cards
│   └── settings-history-tab.tsx      # Audit log, rollback, account targets & automation level
└── app/meta-ads/page.tsx             # [EXTEND] Main tabbed dashboard shell
```

---

## 16. Security, Reliability & Cost Controls

| Area | Control / Best Practice |
| :--- | :--- |
| **Access Token Security** | Prefer Railway env var (`META_ADS_ACCESS_TOKEN`). Encrypt any DB-stored token with Fernet. Never log or return raw tokens. |
| **Auth & Permissions** | Protect every `/api/dashboard/meta-ads/*` route with existing `require_admin_auth`. Verify `X-Hub-Signature-256` on `/api/webhooks/meta-leads`. |
| **Lead PII Privacy** | Restrict PII display to authenticated admin dashboard; hash `email`/`phone` with SHA-256 before sending to Meta CAPI; avoid logging raw lead phone/email in plain text logs. |
| **Gemini API Cost Control** | Run deterministic SQL/Python stats first; **skip Gemini calls** when there is no new significant spend/change. Cache `meta_creative_analyses` per `ad_id` (analyze once, not daily). Use `thinking_budget=0` for routine summaries. |
| **Video Processing Cost** | Extract max 5–8 keyframes only for ads above a minimum spend threshold (not zero-spend drafts). Delete temporary frames after analysis or expire on Cloudinary. |
| **Neon DB & Railway** | Index `(account_id, entity_level, entity_id, date_start)`; clean up verbose `meta_webhook_events` after 30 days. Lightweight `httpx` async sync uses minimal RAM on Railway. |

---

## 17. Testing & Validation Strategy

Use `pytest` + `pytest-asyncio` + mocked `httpx` responses (following `backend/tests/test_auto_dm.py` and `test_comment_dm.py` — **never** hit live production ad mutation endpoints during automated tests).

- **Auth & API Client Tests:** Verify `graph.facebook.com` base URL (never `graph.instagram.com`), expired token handling, cursor pagination, currency minor-unit conversion (`INR` paise → rupees), and `X-Business-Use-Case-Usage` rate-limit backoff.
- **Analytics Accuracy Tests:** Campaign/AdSet/Ad upsert idempotency, 7d rolling reconciliation without duplicates, `actions` parsing without double-counting leads.
- **Video Metric Tests:** Hook Rate & Hold Rate formulas (including zero-impression/zero-3s division guards), `video_play_curve_actions` array parsing, static-image ads returning graceful `null` video fields.
- **Lead Funnel & Dedup Tests:** Webhook HMAC verification, duplicate `leadgen_id` ignored, repeat phone/email flagged, lifecycle transitions recorded in `meta_lead_status_history`, CAPI payload SHA-256 hashing verification.
- **AI Analyzer & Safety Tests:** Insufficient-data ads never get "Pause" recommendations; approval workflow rejects double-execution; Level 3 disabled when `META_ADS_AUTOMATION_LEVEL < 3`; max budget change % guardrail enforced; rollback restores `before_state_json`.
- **Regression Check:** Existing test suite (`test_autonomous_creator.py`, `test_auto_dm.py`, `test_comment_dm.py`, `test_insights_growth.py`) + frontend `npx tsc --noEmit` & `npm run build` must pass unchanged.

---

## 18. Implementation Roadmap (9 Phases)

| Phase | Objective | Key Backend / DB / Frontend Work | Permissions Needed | Dependencies | Completion Criteria |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **Phase 1** | **Prep & Meta Connection** | Add `META_ADS_*` config, `meta_ad_accounts` + `meta_sync_runs`, `MetaAdsClient`, Settings endpoint & account connection test. | `ads_read` | System User token & Ad Account ID | Can connect account, fetch metadata & store safely without errors. |
| **Phase 2** | **Campaign / Ad Set / Ad Analytics** | Add `meta_campaigns`, `meta_ad_sets`, `meta_ads`, `meta_ad_insights_daily`, `MetaAdsSyncService`, `MetaAdsSyncWorker`, drill-down APIs. | `ads_read` | Phase 1 | 90-day backfill & daily sync complete cleanly; metrics match Ads Manager within rounding tolerance. |
| **Phase 3** | **Video Analytics** | Add `meta_video_insights_daily`, `MetaAdsVideoService` (Hook/Hold/Completion + play curve). Verify exact 3s-view & curve fields on live account. | `ads_read` | Phase 2 | Hook Rate, Hold Rate & retention curve render accurately for video ads. |
| **Phase 4** | **Lead Gen & Quality Funnel** | Add `meta_leads`, `meta_lead_status_history`, `meta_webhook_events`, `POST /api/webhooks/meta-leads`, `MetaAdsLeadService`, optional CAPI sender. | `leads_retrieval`, `pages_read_engagement`, `pages_manage_metadata` | Phase 1 (can run parallel with Phase 3) | Instant Form leads ingest in real time, deduplicate, and track CPL/CPQL/CPA. |
| **Phase 5** | **AI Performance Analyzer** | Add `meta_ai_recommendations`, statistical baseline engine + Gemini prompt/service. | None (internal) | Phases 2–4 | Analyzer flags winners, fatigue & insufficient-data ads accurately with caveats. |
| **Phase 6** | **Creative Intelligence** | Add `meta_creative_analyses`, metadata/thumbnail + optional keyframe Gemini Vision analysis & experiment suggestions. | `ads_read` | Phase 3 | Winning vs losing hooks/structures summarized cleanly. |
| **Phase 7** | **Dashboard UI Integration** | Build all 7 `/meta-ads` tabs (`overview`, `campaigns`, `video`, `leads`, `creative`, `recommendations`, `settings`) with custom SVG charts. | None | Phases 2–6 APIs | Admin can drill down, inspect retention curves, update lead statuses & read AI insights. |
| **Phase 8** | **Approval-Based Optimization (Level 2)** | Approve / Reject API & UI workflow, action queue & optional Telegram alerts. | None (internal) | Phase 5 & Phase 7 | Every recommendation can be reviewed, approved/rejected, and audited. |
| **Phase 9** | **Controlled Automation (Level 3)** | Enable `MetaAdsOptimizerService` execution with spend caps, max % change, cooldowns, audit log & rollback. | `ads_management` | Phase 8 + live validation | Approved pause/resume/budget actions execute safely with rollback tested. |

---

## 19. Risks, Technical Limitations & Verification Checklist

| Capability / Item | Classification | Notes |
| :--- | :--- | :--- |
| Campaign / Ad Set / Ad CRUD & daily Insights | **Supported directly by API** | Requires `ads_read` on `graph.facebook.com`. |
| `video_play_actions`, `video_thruplay_watched_actions`, `p25–p100`, `avg_watch_time` | **Supported directly by API** | Not present on static image ads; `thruplay` incompatible with `dma` breakdown. |
| `video_3_sec_watched_actions` vs `actions[action_type=video_view]` | **Needs practical verification** | Validate against your live API version during Phase 3; use `actions[video_view]` as primary. |
| `video_play_curve_actions` / `video_play_retention_graph_actions` | **Needs practical verification** | Curve field returns 21-bucket array; retention graph may be unavailable/deprecated on newer versions. |
| Individual viewer-level video drop-off | **Not available through Meta API** | Meta only provides anonymized aggregate cohorts. |
| Instant Form lead retrieval (within 90 days) | **Requires additional permissions** | `leads_retrieval` + `pages_read_engagement` + `pages_manage_metadata` (Page webhook). |
| Instant Form leads older than 90 days | **Not available through Meta API** | Must capture & persist in Neon PostgreSQL immediately. |
| Website & WhatsApp lead PII | **Requires additional CRM / website integration** | Meta Marketing API does not expose website/WhatsApp PII directly. |
| Downstream conversion feedback (CAPI) | **Requires additional integration** | Uses Conversions API for CRM with SHA-256 hashed user data & `lead_id`. |
| Pause/resume ads & update budgets | **Requires additional permissions** | Requires `ads_management`; keep disabled until Level 2 is proven. |
| External multi-client SaaS usage | **Requires App Review & Business Verification** | Full Advanced Access review required if serving ad accounts outside IOTA's own Business Manager. |
| Downloadable HD video file for every ad | **Needs practical verification** | Not guaranteed for all dynamic/protected ad creatives; support manual upload fallback. |
| Hook/creative structure & experiment advice | **Requires AI processing** | Powered by existing Gemini / Vertex AI integration. |

---

## 20. Official References

*(Research conducted on December 19, 2026)*

1. **Meta Marketing API Overview:** https://developers.facebook.com/docs/marketing-api/
2. **Meta Ads Insights API & Fields Reference:** https://developers.facebook.com/docs/marketing-api/insights/
3. **Meta Lead Ads Retrieving Guide (Webhooks & Graph API):** https://developers.facebook.com/docs/marketing-api/guides/lead-ads/retrieving/
4. **Meta Conversions API for CRM (Conversion Leads):** https://developers.facebook.com/docs/marketing-api/conversions-api/conversion-leads-crm-integration/
5. **Meta System Users & Access Tokens:** https://developers.facebook.com/docs/business-management-apis/system-users/
6. **Meta API Rate Limiting & Usage Headers:** https://developers.facebook.com/docs/graph-api/overview/rate-limiting/

---

## 21. Final Recommendations

1. **Create a Business Manager System User Token (`EAA...`) first** — do not attempt to reuse the existing Instagram Login (`IGAA...`) token.
2. **Start with Phases 1–3 (`ads_read` only):** Within days you get full Campaign/Ad Set/Ad visibility, Hook Rate, Hold Rate, and Video Retention curves with zero risk to live spend.
3. **Connect Lead Ads (`leads_retrieval` + webhook) immediately after** so zero Instant Form leads are lost past Meta's 90-day cutoff.
4. **Track `CPQL` and `Cost per Admission`, not just `CPL`:** That single metric shift will deliver more ROI for IOTA Academy than any automated bidding tweak.
5. **Keep Level 3 automation OFF initially:** Operate in **Monitoring (Level 1)** + **Human-Approved Recommendations (Level 2)** for at least 30 days of real data before enabling controlled API write actions.
