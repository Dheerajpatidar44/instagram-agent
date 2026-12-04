"""Verified AI, IT, Technology, and Data news fetcher with strict anti-fake-news guardrails."""

import asyncio
import calendar
import html
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import feedparser
import httpx

from app.config import Settings, get_settings
from app.database.models import NewsDigestRecord
from app.database.repository import GenerationRepository
from app.prompts.news_selector import build_news_selector_prompt
from app.schemas.news import (
    NewsCategory,
    NewsRankingBundle,
    RankedNewsItemOutput,
    RawNewsCandidate,
)
from app.services.gemini_service import GeminiService
from app.utils.errors import AppError, ErrorCategory
from app.utils.file_utils import generate_prefixed_id
from app.utils.logging import get_logger

logger = get_logger(__name__)

IST_TZ = timezone(timedelta(hours=5, minutes=30))

_TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "ref",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
}

_BLOCKED_DOMAINS = {
    "medium.com",
    "reddit.com",
    "twitter.com",
    "x.com",
    "tiktok.com",
    "pinterest.com",
    "quora.com",
    "youtube.com",
    "youtu.be",
    "facebook.com",
    "instagram.com",
}

_TECH_KEYWORDS = (
    "ai",
    "artificial intelligence",
    "llm",
    "model",
    "gemini",
    "openai",
    "anthropic",
    "claude",
    "gpt",
    "machine learning",
    "neural",
    "nvidia",
    "gpu",
    "chip",
    "semiconductor",
    "cloud",
    "kubernetes",
    "aws",
    "azure",
    "google cloud",
    "cybersecurity",
    "security",
    "vulnerability",
    "data",
    "analytics",
    "database",
    "postgres",
    "snowflake",
    "databricks",
    "spark",
    "warehouse",
    "lakehouse",
    "sql",
    "python",
    "rust",
    "software",
    "agent",
    "api",
    "open source",
    "open-source",
    "it ",
    "enterprise",
)

_STOPWORDS = {
    "the",
    "a",
    "an",
    "in",
    "on",
    "at",
    "to",
    "for",
    "of",
    "and",
    "or",
    "with",
    "by",
    "is",
    "are",
    "new",
    "how",
    "why",
    "that",
    "this",
    "from",
    "as",
}


@dataclass(frozen=True)
class FeedSource:
    """Trusted, vetted feed configuration."""

    name: str
    url: str
    domain: str
    default_category: NewsCategory
    credibility_weight: int = 10


DEFAULT_TRUSTED_FEEDS: tuple[FeedSource, ...] = (
    FeedSource(
        name="OpenAI News",
        url="https://openai.com/news/rss.xml",
        domain="openai.com",
        default_category="ai",
        credibility_weight=15,
    ),
    FeedSource(
        name="Google AI Blog",
        url="https://blog.google/technology/ai/rss/",
        domain="blog.google",
        default_category="ai",
        credibility_weight=15,
    ),
    FeedSource(
        name="Hugging Face Blog",
        url="https://huggingface.co/blog/feed.xml",
        domain="huggingface.co",
        default_category="ai",
        credibility_weight=14,
    ),
    FeedSource(
        name="MIT Technology Review",
        url="https://www.technologyreview.com/topic/artificial-intelligence/feed",
        domain="technologyreview.com",
        default_category="ai",
        credibility_weight=13,
    ),
    FeedSource(
        name="TechCrunch AI",
        url="https://techcrunch.com/category/artificial-intelligence/feed/",
        domain="techcrunch.com",
        default_category="ai",
        credibility_weight=12,
    ),
    FeedSource(
        name="Ars Technica",
        url="https://feeds.arstechnica.com/arstechnica/technology-lab",
        domain="arstechnica.com",
        default_category="it",
        credibility_weight=13,
    ),
    FeedSource(
        name="The Verge Tech",
        url="https://www.theverge.com/rss/index.xml",
        domain="theverge.com",
        default_category="tech",
        credibility_weight=11,
    ),
    FeedSource(
        name="BleepingComputer",
        url="https://www.bleepingcomputer.com/feed/",
        domain="bleepingcomputer.com",
        default_category="it",
        credibility_weight=12,
    ),
    FeedSource(
        name="InfoWorld",
        url="https://www.infoworld.com/feed/",
        domain="infoworld.com",
        default_category="it",
        credibility_weight=12,
    ),
    FeedSource(
        name="Databricks Blog",
        url="https://www.databricks.com/feed",
        domain="databricks.com",
        default_category="data",
        credibility_weight=14,
    ),
    FeedSource(
        name="Google Cloud Blog",
        url="https://cloudblog.withgoogle.com/rss/",
        domain="cloudblog.withgoogle.com",
        default_category="data",
        credibility_weight=13,
    ),
)


class NewsResearchService:
    """Fetches, verifies, deduplicates, and ranks genuine AI/IT/Tech/Data news."""

    def __init__(
        self,
        gemini: GeminiService | None = None,
        settings: Settings | None = None,
        feeds: tuple[FeedSource, ...] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.gemini = gemini or GeminiService(self.settings)
        self.feeds = feeds if feeds is not None else DEFAULT_TRUSTED_FEEDS

    @staticmethod
    def canonicalize_url(raw_url: str) -> str:
        """Normalize URL by stripping tracking parameters, fragments, and trailing slashes."""
        parsed = urlparse((raw_url or "").strip())
        if not parsed.scheme or not parsed.netloc:
            return ""
        clean_query = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in _TRACKING_QUERY_PARAMS
        ]
        path = parsed.path.rstrip("/") or "/"
        return urlunparse(
            (
                parsed.scheme.lower(),
                parsed.netloc.lower(),
                path,
                "",
                urlencode(clean_query),
                "",
            )
        )

    @staticmethod
    def extract_domain(url: str) -> str:
        netloc = urlparse(url).netloc.lower()
        return netloc[4:] if netloc.startswith("www.") else netloc

    @classmethod
    def is_domain_blocked(cls, url: str) -> bool:
        domain = cls.extract_domain(url)
        if not domain:
            return True
        return any(
            domain == blocked or domain.endswith(f".{blocked}")
            for blocked in _BLOCKED_DOMAINS
        )

    @staticmethod
    def clean_html_text(raw_text: str) -> str:
        text = re.sub(r"<[^>]+>", " ", raw_text or "")
        text = html.unescape(text)
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def infer_category(
        title: str, summary: str, default_category: NewsCategory
    ) -> NewsCategory:
        combined = f" {title} {summary} ".lower()
        if any(
            kw in combined
            for kw in (
                "data warehouse",
                "lakehouse",
                "databricks",
                "snowflake",
                "analytics",
                "postgres",
                "database",
                "sql",
                "spark",
                "bigquery",
                "dataset",
            )
        ):
            return "data"
        if any(
            kw in combined
            for kw in (
                "cybersecurity",
                "vulnerability",
                "ransomware",
                "kubernetes",
                "devops",
                "cloud outage",
                "breach",
                "zero-day",
                "enterprise it",
                "linux",
                "cloudflare",
                "post-quantum",
                "encryption",
                "infrastructure",
            )
        ):
            return "it"
        if any(
            kw in combined
            for kw in (
                "llm",
                "openai",
                "anthropic",
                "claude",
                "gemini",
                "gpt",
                "hugging face",
                "ai model",
                "open-weight",
                "open weight",
                "reasoning model",
                "neural",
                "machine learning",
                "artificial intelligence",
                "ai agent",
            )
        ):
            return "ai"
        return default_category

    @staticmethod
    def is_tech_relevant(title: str, summary: str) -> bool:
        combined = f" {title} {summary} ".lower()
        return any(kw in combined for kw in _TECH_KEYWORDS)

    @staticmethod
    def _parse_entry_timestamp(entry: dict) -> datetime | None:
        parsed_struct = entry.get("published_parsed") or entry.get("updated_parsed")
        if parsed_struct:
            try:
                ts = calendar.timegm(parsed_struct)
                return datetime.fromtimestamp(ts, tz=timezone.utc)
            except (TypeError, ValueError, OverflowError):
                pass
        raw_str = entry.get("published") or entry.get("updated") or ""
        if raw_str:
            try:
                dt = datetime.fromisoformat(raw_str.replace("Z", "+00:00"))
                return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        return None

    @staticmethod
    def _title_tokens(title: str) -> set[str]:
        words = re.findall(r"[a-z0-9]{2,}", title.lower())
        return {w for w in words if w not in _STOPWORDS}

    @classmethod
    def _titles_similar(cls, title_a: str, title_b: str) -> bool:
        tok_a = cls._title_tokens(title_a)
        tok_b = cls._title_tokens(title_b)
        if not tok_a or not tok_b:
            return False
        overlap = len(tok_a & tok_b) / len(tok_a | tok_b)
        return overlap >= 0.72

    def parse_feed_content(
        self,
        *,
        feed_source: FeedSource,
        raw_xml: str,
        now_utc: datetime,
        freshness_hours: int,
        excluded_canonical_urls: set[str],
    ) -> list[RawNewsCandidate]:
        """Parse RSS/Atom XML deterministically and enforce strict freshness + blocklist rules."""
        parsed = feedparser.parse(raw_xml)
        cutoff = now_utc - timedelta(hours=freshness_hours)
        max_future = now_utc + timedelta(hours=1)
        candidates: list[RawNewsCandidate] = []

        for entry in getattr(parsed, "entries", []):
            link = (entry.get("link") or "").strip()
            title = self.clean_html_text(entry.get("title") or "")
            if not link or not title or not link.startswith(("http://", "https://")):
                continue
            if self.is_domain_blocked(link):
                continue

            published_at = self._parse_entry_timestamp(entry)
            if published_at is None or published_at < cutoff or published_at > max_future:
                continue

            canonical = self.canonicalize_url(link)
            if not canonical or canonical in excluded_canonical_urls:
                continue

            raw_summary = entry.get("summary") or entry.get("description") or ""
            summary = self.clean_html_text(raw_summary)[:600]
            if not self.is_tech_relevant(title, summary):
                continue

            category = self.infer_category(title, summary, feed_source.default_category)
            candidates.append(
                RawNewsCandidate(
                    candidate_id=generate_prefixed_id("cand"),
                    title=title,
                    source_name=feed_source.name,
                    source_domain=self.extract_domain(link) or feed_source.domain,
                    source_url=link,
                    canonical_url=canonical,
                    published_at=published_at,
                    summary=summary,
                    category=category,
                    score_hint=feed_source.credibility_weight,
                )
            )
        return candidates

    async def _fetch_single_feed(
        self,
        client: httpx.AsyncClient,
        feed_source: FeedSource,
        now_utc: datetime,
        freshness_hours: int,
        excluded_canonical_urls: set[str],
    ) -> list[RawNewsCandidate]:
        try:
            resp = await client.get(feed_source.url, follow_redirects=True)
            if resp.status_code != 200 or not resp.text.strip():
                logger.warning(
                    "Feed %s returned HTTP %s", feed_source.name, resp.status_code
                )
                return []
            return self.parse_feed_content(
                feed_source=feed_source,
                raw_xml=resp.text,
                now_utc=now_utc,
                freshness_hours=freshness_hours,
                excluded_canonical_urls=excluded_canonical_urls,
            )
        except Exception as exc:
            logger.warning("Failed fetching feed %s: %s", feed_source.name, exc)
            return []

    async def _fetch_hacker_news_candidates(
        self,
        client: httpx.AsyncClient,
        now_utc: datetime,
        freshness_hours: int,
        excluded_canonical_urls: set[str],
        min_score: int = 120,
        max_items: int = 25,
    ) -> list[RawNewsCandidate]:
        """Fetch top vetted Hacker News tech stories with external non-blocked URLs."""
        try:
            top_resp = await client.get(
                "https://hacker-news.firebaseio.com/v0/topstories.json"
            )
            if top_resp.status_code != 200:
                return []
            story_ids = (top_resp.json() or [])[:max_items]
        except Exception as exc:
            logger.warning("Failed fetching HN topstories: %s", exc)
            return []

        cutoff = now_utc - timedelta(hours=freshness_hours)

        async def _load_item(item_id: int) -> RawNewsCandidate | None:
            try:
                r = await client.get(
                    f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json"
                )
                if r.status_code != 200:
                    return None
                data = r.json() or {}
                if data.get("type") != "story" or data.get("dead") or data.get("deleted"):
                    return None
                score = int(data.get("score") or 0)
                url = (data.get("url") or "").strip()
                title = self.clean_html_text(data.get("title") or "")
                ts = data.get("time")
                if score < min_score or not url or not title or not ts:
                    return None
                if not url.startswith(("http://", "https://")) or self.is_domain_blocked(url):
                    return None
                published_at = datetime.fromtimestamp(int(ts), tz=timezone.utc)
                if published_at < cutoff:
                    return None
                canonical = self.canonicalize_url(url)
                if not canonical or canonical in excluded_canonical_urls:
                    return None
                if not self.is_tech_relevant(title, ""):
                    return None
                domain = self.extract_domain(url)
                cat = self.infer_category(title, "", "tech")
                return RawNewsCandidate(
                    candidate_id=generate_prefixed_id("cand"),
                    title=title,
                    source_name=f"Hacker News ({domain})",
                    source_domain=domain,
                    source_url=url,
                    canonical_url=canonical,
                    published_at=published_at,
                    summary=f"Trending tech discussion on Hacker News with {score} points from {domain}.",
                    category=cat,
                    score_hint=min(16, 10 + score // 100),
                )
            except Exception:
                return None

        results = await asyncio.gather(*(_load_item(sid) for sid in story_ids))
        return [item for item in results if item is not None]

    def deduplicate_and_sort_candidates(
        self, candidates: Iterable[RawNewsCandidate]
    ) -> list[RawNewsCandidate]:
        """Remove duplicate canonical URLs & overlapping event headlines; sort best first."""
        sorted_raw = sorted(
            candidates,
            key=lambda c: (c.score_hint, c.published_at.timestamp()),
            reverse=True,
        )
        seen_urls: set[str] = set()
        unique: list[RawNewsCandidate] = []
        for cand in sorted_raw:
            if cand.canonical_url in seen_urls:
                continue
            if any(self._titles_similar(cand.title, prev.title) for prev in unique):
                continue
            seen_urls.add(cand.canonical_url)
            unique.append(cand)
        return unique

    async def fetch_verified_candidates(
        self,
        *,
        excluded_canonical_urls: set[str] | None = None,
        freshness_hours: int | None = None,
        include_hacker_news: bool = True,
    ) -> list[RawNewsCandidate]:
        """Fetch verified fresh AI/IT/Tech/Data news concurrently across trusted sources."""
        hours = freshness_hours or self.settings.news_freshness_hours
        excluded = excluded_canonical_urls or set()
        now_utc = datetime.now(timezone.utc)

        headers = {"User-Agent": "InstaAutomationNewsBot/1.0 (+verified-rss-reader)"}
        timeout = httpx.Timeout(self.settings.news_fetch_timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
            tasks = [
                self._fetch_single_feed(client, feed, now_utc, hours, excluded)
                for feed in self.feeds
            ]
            if include_hacker_news:
                tasks.append(
                    self._fetch_hacker_news_candidates(client, now_utc, hours, excluded)
                )
            feed_batches = await asyncio.gather(*tasks)

        combined = [item for batch in feed_batches for item in batch]
        return self.deduplicate_and_sort_candidates(combined)

    async def rank_and_extract_facts(
        self,
        candidates: list[RawNewsCandidate],
        *,
        top_n: int = 5,
        focus_hint: str | None = None,
    ) -> list[tuple[RawNewsCandidate, RankedNewsItemOutput]]:
        """Rank fetched candidates using Gemini and enforce strict URL-match verification."""
        if not candidates:
            return []

        pool = candidates[:25]
        by_id = {c.candidate_id: c for c in pool}
        by_url = {c.source_url: c for c in pool}

        prompt = build_news_selector_prompt(
            candidates=pool,
            top_n=min(top_n, len(pool)),
            focus_hint=focus_hint,
        )

        verified_pairs: list[tuple[RawNewsCandidate, RankedNewsItemOutput]] = []
        used_ids: set[str] = set()

        try:
            ranking = await self.gemini.generate_structured(
                prompt=prompt,
                response_schema=NewsRankingBundle,
                model=self.settings.text_model,
                temperature=0.1,
                thinking_budget=0,
            )
            for item in ranking.selected_items:
                cand = by_id.get(item.candidate_id)
                if not cand:
                    cand = by_url.get(item.source_url)
                if not cand or cand.candidate_id in used_ids:
                    logger.warning(
                        "Rejected unverified LLM news pick (candidate_id=%s, url=%s)",
                        item.candidate_id,
                        item.source_url,
                    )
                    continue
                # Enforce exact retrieved URL & non-empty verified facts
                locked_facts = [f.strip() for f in item.verified_facts if f.strip()][:5]
                if not locked_facts:
                    locked_facts = [
                        cand.title,
                        cand.summary[:240] if cand.summary else f"Reported by {cand.source_name}.",
                    ]
                sanitized_item = RankedNewsItemOutput(
                    candidate_id=cand.candidate_id,
                    source_url=cand.source_url,
                    category=cand.category,
                    verified_facts=locked_facts,
                    why_relevant=(item.why_relevant or "").strip()
                    or f"Reported by {cand.source_name}.",
                )
                verified_pairs.append((cand, sanitized_item))
                used_ids.add(cand.candidate_id)
                if len(verified_pairs) >= top_n:
                    break
        except Exception as exc:
            logger.warning(
                "LLM news ranking failed, falling back to deterministic verified ranking: %s",
                exc,
            )

        # Deterministic backfill ONLY from already-fetched verified candidates
        if len(verified_pairs) < min(top_n, len(pool)):
            for cand in pool:
                if cand.candidate_id in used_ids:
                    continue
                fallback_facts = [cand.title]
                if cand.summary:
                    fallback_facts.append(cand.summary[:260])
                verified_pairs.append(
                    (
                        cand,
                        RankedNewsItemOutput(
                            candidate_id=cand.candidate_id,
                            source_url=cand.source_url,
                            category=cand.category,
                            verified_facts=fallback_facts,
                            why_relevant=f"Recent {cand.category.upper()} update from {cand.source_name}.",
                        ),
                    )
                )
                used_ids.add(cand.candidate_id)
                if len(verified_pairs) >= top_n:
                    break

        return verified_pairs

    async def create_daily_digest(
        self,
        repo: GenerationRepository,
        *,
        trigger_source: str = "api",
        telegram_chat_id: str | None = None,
        focus_hint: str | None = None,
    ) -> NewsDigestRecord:
        """Fetch verified news, deduplicate against DB, rank, and persist a digest.

        Fails closed if no genuine fresh articles are found.
        """
        used_urls = await repo.get_recent_used_canonical_urls(
            days=self.settings.news_dedup_days
        )
        candidates = await self.fetch_verified_candidates(
            excluded_canonical_urls=used_urls
        )

        # If strict dedup exhausted everything, allow re-checking with excluded=set()
        # ONLY for unseen within-digest dedup? No — stay fail-closed or widen window carefully.
        if not candidates:
            raise AppError(
                "No verified fresh AI/IT/Tech/Data news articles passed checks.",
                user_message=(
                    f"No verified fresh AI, IT, Tech, or Data news found within the last "
                    f"{self.settings.news_freshness_hours} hours from trusted sources."
                ),
                category=ErrorCategory.NETWORK_ERROR,
                status_code=503,
            )

        selected = await self.rank_and_extract_facts(
            candidates,
            top_n=self.settings.news_digest_count,
            focus_hint=focus_hint,
        )
        if not selected:
            raise AppError(
                "News ranking produced zero verified items.",
                user_message="Could not select verified news items from trusted sources.",
                category=ErrorCategory.INVALID_RESPONSE,
                status_code=503,
            )

        digest_id = generate_prefixed_id("dig")
        today_ist = datetime.now(IST_TZ).strftime("%Y-%m-%d")

        item_rows = []
        for idx, (cand, ranked) in enumerate(selected, start=1):
            item_rows.append(
                {
                    "id": generate_prefixed_id("news"),
                    "rank": idx,
                    "category": ranked.category,
                    "title": cand.title,
                    "source_name": cand.source_name,
                    "source_domain": cand.source_domain,
                    "source_url": cand.source_url,
                    "canonical_url": cand.canonical_url,
                    "published_at": cand.published_at,
                    "summary": cand.summary,
                    "verified_facts": ranked.verified_facts,
                    "why_relevant": ranked.why_relevant,
                }
            )

        return await repo.create_news_digest(
            digest_id=digest_id,
            digest_date=today_ist,
            trigger_source=trigger_source,
            telegram_chat_id=telegram_chat_id,
            items=item_rows,
        )
