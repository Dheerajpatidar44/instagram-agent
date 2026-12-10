"""Verified AI, IT, Technology, and Data news fetcher with strict anti-fake-news guardrails."""

import asyncio
import calendar
import html
import io
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Literal
from urllib.parse import parse_qsl, quote_plus, urlencode, urljoin, urlparse, urlunparse

import feedparser
import httpx
from PIL import Image

from app.config import Settings, get_settings
from app.database.models import NewsDigestRecord
from app.database.repository import GenerationRepository
from app.prompts.news_selector import build_news_selector_prompt
from app.schemas.news import (
    NewsCategory,
    NewsRankingBundle,
    NewsSourceSnapshot,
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
    "artificial intelligence",
    "machine learning",
    "deep learning",
    "large language model",
    "neural network",
    "generative ai",
    "ai agent",
    "gemini",
    "openai",
    "anthropic",
    "claude",
    "chatgpt",
    "nvidia",
    "semiconductor",
    "cloud",
    "kubernetes",
    "google cloud",
    "cybersecurity",
    "vulnerability",
    "ransomware",
    "data analytics",
    "data engineering",
    "big data",
    "database",
    "postgres",
    "snowflake",
    "databricks",
    "apache spark",
    "data warehouse",
    "lakehouse",
    "python",
    "software",
    "devops",
    "open source",
    "open-source",
    "enterprise it",
    "information technology",
    "microsoft",
    "google",
    "amazon web services",
    "github",
    "meta ai",
    "mistral",
    "hugging face",
    "deepmind",
    "quantum",
)

_TECH_WORD_PATTERNS = re.compile(
    r"\b(?:ai|llm|llms|gpt|gpt-5|gpt-4|api|apis|sql|gpu|gpus|cpu|cpus|aws|saas|pqc|agi)\b",
    flags=re.IGNORECASE,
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
    kind: Literal["rss", "wp_json"] = "rss"
    require_tech_filter: bool = True


DEFAULT_TRUSTED_FEEDS: tuple[FeedSource, ...] = (
    FeedSource(
        name="Google News Tech",
        url="https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGRqTVhZU0FtVnVHZ0pWVXlnQVAB?hl=en-US&gl=US&ceid=US:en",
        domain="news.google.com",
        default_category="tech",
        credibility_weight=14,
    ),
    FeedSource(
        name="TechCrunch",
        url="https://techcrunch.com/wp-json/wp/v2/posts?per_page=8",
        domain="techcrunch.com",
        default_category="tech",
        credibility_weight=14,
        kind="wp_json",
    ),
    FeedSource(
        name="Artificial Intelligence News",
        url="https://www.artificialintelligence-news.com/wp-json/wp/v2/posts?per_page=8&_embed=1",
        domain="artificialintelligence-news.com",
        default_category="ai",
        credibility_weight=14,
        kind="wp_json",
    ),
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
        return bool(_TECH_WORD_PATTERNS.search(combined)) or any(
            kw in combined for kw in _TECH_KEYWORDS
        )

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
            relevance_body = "" if feed_source.domain == "news.google.com" else summary
            if feed_source.require_tech_filter and not self.is_tech_relevant(
                title, relevance_body
            ):
                continue

            source_label = feed_source.name
            entry_source = entry.get("source")
            if isinstance(entry_source, dict) and entry_source.get("title"):
                pub_label = self.clean_html_text(str(entry_source.get("title")))
                if pub_label and feed_source.domain == "news.google.com":
                    source_label = f"{pub_label} (via Google News)"

            media_url: str | None = None
            for field_name in ("media_content", "media_thumbnail", "enclosures"):
                media_items = entry.get(field_name)
                if isinstance(media_items, list) and media_items:
                    cand_img = (media_items[0].get("url") or media_items[0].get("href") or "").strip()
                    if cand_img.startswith(("http://", "https://")):
                        media_url = cand_img
                        break

            category = self.infer_category(title, summary, feed_source.default_category)
            candidates.append(
                RawNewsCandidate(
                    candidate_id=generate_prefixed_id("cand"),
                    title=title,
                    source_name=source_label,
                    source_domain=self.extract_domain(link) or feed_source.domain,
                    source_url=link,
                    canonical_url=canonical,
                    published_at=published_at,
                    summary=summary,
                    category=category,
                    score_hint=feed_source.credibility_weight,
                    image_url=media_url,
                )
            )
        return candidates

    def parse_wp_json_content(
        self,
        *,
        feed_source: FeedSource,
        raw_json: str,
        now_utc: datetime,
        freshness_hours: int,
        excluded_canonical_urls: set[str],
    ) -> list[RawNewsCandidate]:
        """Parse official WordPress REST API posts JSON with embedded featured media."""
        try:
            posts = json.loads(raw_json)
        except Exception:
            return []
        if not isinstance(posts, list):
            return []

        cutoff = now_utc - timedelta(hours=freshness_hours)
        max_future = now_utc + timedelta(hours=1)
        candidates: list[RawNewsCandidate] = []

        for post in posts:
            if not isinstance(post, dict):
                continue
            link = (post.get("link") or "").strip()
            raw_title = ((post.get("title") or {}).get("rendered") or "").strip()
            title = self.clean_html_text(raw_title)
            if not link or not title or not link.startswith(("http://", "https://")):
                continue
            if self.is_domain_blocked(link):
                continue

            raw_dt = (post.get("date_gmt") or post.get("date") or "").strip()
            if not raw_dt:
                continue
            try:
                iso = raw_dt.replace("Z", "+00:00")
                if "+" not in iso and "-" not in iso[10:]:
                    iso = f"{iso}+00:00"
                published_at = datetime.fromisoformat(iso).astimezone(timezone.utc)
            except ValueError:
                continue

            if published_at < cutoff or published_at > max_future:
                continue

            canonical = self.canonicalize_url(link)
            if not canonical or canonical in excluded_canonical_urls:
                continue

            raw_excerpt = ((post.get("excerpt") or {}).get("rendered") or "").strip()
            summary = self.clean_html_text(raw_excerpt)[:600]
            if not self.is_tech_relevant(title, summary):
                continue

            media_url: str | None = None
            jetpack_img = (post.get("jetpack_featured_media_url") or "").strip()
            if jetpack_img.startswith(("http://", "https://")):
                media_url = jetpack_img
            else:
                embedded = post.get("_embedded") or {}
                featured = embedded.get("wp:featuredmedia") or []
                if isinstance(featured, list) and featured and isinstance(featured[0], dict):
                    src = (featured[0].get("source_url") or "").strip()
                    if src.startswith(("http://", "https://")):
                        media_url = src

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
                    image_url=media_url,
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
            if feed_source.kind == "wp_json":
                return self.parse_wp_json_content(
                    feed_source=feed_source,
                    raw_json=resp.text,
                    now_utc=now_utc,
                    freshness_hours=freshness_hours,
                    excluded_canonical_urls=excluded_canonical_urls,
                )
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
        self,
        candidates: Iterable[RawNewsCandidate],
        *,
        excluded_titles: Iterable[str] = (),
        max_per_domain: int | None = None,
    ) -> list[RawNewsCandidate]:
        """Deduplicate by URL & headline similarity and interleave across sources for freshness."""
        sorted_raw = sorted(
            candidates,
            key=lambda c: (c.published_at.timestamp(), c.score_hint),
            reverse=True,
        )
        prior_titles = list(excluded_titles)
        seen_urls: set[str] = set()
        unique: list[RawNewsCandidate] = []
        domain_counts: dict[str, int] = {}

        for cand in sorted_raw:
            if cand.canonical_url in seen_urls:
                continue
            if any(self._titles_similar(cand.title, t) for t in prior_titles):
                continue
            if any(self._titles_similar(cand.title, prev.title) for prev in unique):
                continue
            if max_per_domain is not None:
                d_key = cand.source_domain or cand.source_name
                if domain_counts.get(d_key, 0) >= max_per_domain:
                    continue
                domain_counts[d_key] = domain_counts.get(d_key, 0) + 1
            seen_urls.add(cand.canonical_url)
            unique.append(cand)

        # Round-robin interleave by source domain so top candidates span different sites
        buckets: dict[str, list[RawNewsCandidate]] = {}
        for cand in unique:
            buckets.setdefault(cand.source_domain or cand.source_name, []).append(cand)
        interleaved: list[RawNewsCandidate] = []
        while buckets:
            for dom in list(buckets.keys()):
                items = buckets[dom]
                if items:
                    interleaved.append(items.pop(0))
                if not items:
                    buckets.pop(dom)
        return interleaved

    @staticmethod
    def build_focus_feeds(focus_hint: str) -> tuple[FeedSource, ...]:
        """Build dynamic Google News RSS search feeds for a user-requested topic."""
        topic = " ".join((focus_hint or "").strip().split())
        if not topic:
            return ()
        encoded = quote_plus(f"{topic} when:2d")
        return (
            FeedSource(
                name=f"Google News ({topic} - India)",
                url=f"https://news.google.com/rss/search?q={encoded}&hl=en-IN&gl=IN&ceid=IN:en",
                domain="news.google.com",
                default_category="tech",
                credibility_weight=12,
                require_tech_filter=False,
            ),
            FeedSource(
                name=f"Google News ({topic} - Global)",
                url=f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en",
                domain="news.google.com",
                default_category="tech",
                credibility_weight=11,
                require_tech_filter=False,
            ),
        )

    async def fetch_verified_candidates(
        self,
        *,
        excluded_canonical_urls: set[str] | None = None,
        excluded_titles: Iterable[str] = (),
        freshness_hours: int | None = None,
        include_hacker_news: bool = True,
        focus_hint: str | None = None,
    ) -> list[RawNewsCandidate]:
        """Fetch verified fresh news concurrently across trusted sources (or topic search when focus_hint is given)."""
        hours = freshness_hours or self.settings.news_freshness_hours
        excluded = excluded_canonical_urls or set()
        now_utc = datetime.now(timezone.utc)

        headers = {"User-Agent": "InstaAutomationNewsBot/1.0 (+verified-rss-reader)"}
        timeout = httpx.Timeout(self.settings.news_fetch_timeout_seconds)
        focus_feeds = (
            self.build_focus_feeds(focus_hint)
            if (focus_hint and focus_hint.strip())
            else ()
        )

        async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
            if focus_feeds:
                focus_batches = await asyncio.gather(
                    *[
                        self._fetch_single_feed(client, feed, now_utc, hours, excluded)
                        for feed in focus_feeds
                    ]
                )
                focus_combined = [item for batch in focus_batches for item in batch]
                focus_deduped = self.deduplicate_and_sort_candidates(
                    focus_combined,
                    excluded_titles=excluded_titles,
                    max_per_domain=self.settings.news_max_per_domain_in_digest,
                )
                if len(focus_deduped) >= self.settings.news_digest_count:
                    return focus_deduped

                base_tasks = [
                    self._fetch_single_feed(client, feed, now_utc, hours, excluded)
                    for feed in self.feeds
                ]
                if include_hacker_news:
                    base_tasks.append(
                        self._fetch_hacker_news_candidates(
                            client, now_utc, hours, excluded
                        )
                    )
                base_batches = await asyncio.gather(*base_tasks)
                combined = focus_combined + [
                    item for batch in base_batches for item in batch
                ]
                return self.deduplicate_and_sort_candidates(
                    combined,
                    excluded_titles=excluded_titles,
                    max_per_domain=self.settings.news_max_per_domain_in_digest,
                )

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
        return self.deduplicate_and_sort_candidates(
            combined,
            excluded_titles=excluded_titles,
            max_per_domain=self.settings.news_max_per_domain_in_digest,
        )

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
        digest_date: str | None = None,
    ) -> NewsDigestRecord:
        """Fetch verified news, deduplicate against DB, rank, and persist a digest.

        Fails closed if no genuine fresh articles are found.
        """
        used_urls = await repo.get_recent_used_canonical_urls(
            days=self.settings.news_dedup_days
        )
        shown_urls, shown_titles = await repo.get_recently_shown_news(
            hours=self.settings.news_shown_cooldown_hours
        )
        combined_excluded = used_urls | shown_urls
        candidates = await self.fetch_verified_candidates(
            excluded_canonical_urls=combined_excluded,
            excluded_titles=shown_titles,
            focus_hint=focus_hint,
        )

        # If strict 36h shown-cooldown exhausted the fresh pool, retry excluding ONLY 7-day picked/published URLs
        if not candidates and shown_urls:
            logger.info("Shown-cooldown exhausted fresh pool; retrying with selected/published exclusion only.")
            candidates = await self.fetch_verified_candidates(
                excluded_canonical_urls=used_urls,
                focus_hint=focus_hint,
            )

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
        today_ist = digest_date or datetime.now(IST_TZ).strftime("%Y-%m-%d")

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
                    "image_url": cand.image_url,
                }
            )

        return await repo.create_news_digest(
            digest_id=digest_id,
            digest_date=today_ist,
            trigger_source=trigger_source,
            telegram_chat_id=telegram_chat_id,
            items=item_rows,
        )

    @staticmethod
    def _extract_meta_image_from_html(html_text: str, base_url: str) -> str | None:
        patterns = (
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
            r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']twitter:image["\']',
        )
        for pat in patterns:
            m = re.search(pat, html_text, flags=re.IGNORECASE)
            if m:
                raw_url = html.unescape(m.group(1).strip())
                resolved = urljoin(base_url, raw_url)
                if resolved.startswith(("http://", "https://")) and not any(
                    bad in resolved.lower()
                    for bad in ("favicon", "logo-icon", "sprite", "1x1", "placeholder", "lh3.googleusercontent.com/J6_coFbogxhRI9iM")
                ):
                    return resolved
        return None

    @classmethod
    def _extract_lead_paragraphs_from_html(cls, html_text: str) -> str:
        raw_ps = re.findall(r"<p\b[^>]*>(.*?)</p>", html_text, flags=re.IGNORECASE | re.DOTALL)
        cleaned: list[str] = []
        for raw_p in raw_ps:
            text = cls.clean_html_text(raw_p)
            if len(text) < 45:
                continue
            low = text.lower()
            if any(
                skip in low
                for skip in (
                    "cookie",
                    "subscribe",
                    "sign up",
                    "javascript",
                    "all rights reserved",
                    "privacy policy",
                )
            ):
                continue
            cleaned.append(text)
            if len(" ".join(cleaned)) >= 900 or len(cleaned) >= 4:
                break
        return "\n".join(cleaned)

    @staticmethod
    def _validate_official_image_bytes(raw_bytes: bytes) -> bytes | None:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                img.load()
                if img.width < 520 or img.height < 250:
                    return None
                if img.format not in ("JPEG", "PNG", "WEBP"):
                    return None
                rgb = img.convert("RGB")
                extrema = rgb.getextrema()
                if all((hi - lo) < 8 for lo, hi in extrema):
                    return None
                out = io.BytesIO()
                rgb.save(out, format="PNG")
                return out.getvalue()
        except Exception:
            return None

    @staticmethod
    async def resolve_google_news_url(url: str) -> str:
        """Resolve JS-based news.google.com/rss/articles redirects cleanly via headless browser."""
        from app.image_processing.playwright_helper import resolve_redirect_url

        return await resolve_redirect_url(url, source_host="news.google.com")

    async def enrich_selected_article(
        self,
        snapshot: NewsSourceSnapshot,
        *,
        fetch_image: bool = True,
    ) -> tuple[NewsSourceSnapshot, bytes | None]:
        """Fetch verified article page metadata (og:image + lead facts) when selected."""
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        }
        timeout = httpx.Timeout(self.settings.news_fetch_timeout_seconds)
        target_url = await self.resolve_google_news_url(snapshot.source_url)
        if self.is_domain_blocked(target_url):
            target_url = snapshot.source_url

        official_url = snapshot.official_image_url
        excerpt = snapshot.article_excerpt or ""
        img_bytes: bytes | None = None

        try:
            async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
                if not official_url or not excerpt:
                    try:
                        resp = await client.get(target_url, follow_redirects=True)
                        if resp.status_code == 200 and "text/html" in (
                            resp.headers.get("content-type") or ""
                        ):
                            final_url = str(resp.url)
                            page_html = resp.text[:350_000]
                            if not official_url:
                                official_url = self._extract_meta_image_from_html(
                                    page_html, final_url
                                )
                            if not excerpt:
                                excerpt = self._extract_lead_paragraphs_from_html(page_html)
                    except Exception as exc:
                        logger.debug("Article HTML enrichment skipped for %s: %s", target_url, exc)

                if fetch_image and official_url:
                    try:
                        img_resp = await client.get(official_url, follow_redirects=True)
                        if img_resp.status_code == 200 and len(img_resp.content) <= 10 * 1024 * 1024:
                            img_bytes = self._validate_official_image_bytes(img_resp.content)
                            if img_bytes is None:
                                official_url = None
                    except Exception as exc:
                        logger.debug("Failed downloading official image %s: %s", official_url, exc)
                        official_url = None
        except Exception as exc:
            logger.debug("Enrichment client error: %s", exc)

        updated = snapshot.model_copy(
            update={
                "source_url": target_url,
                "official_image_url": official_url,
                "article_excerpt": excerpt,
            }
        )
        return updated, img_bytes
