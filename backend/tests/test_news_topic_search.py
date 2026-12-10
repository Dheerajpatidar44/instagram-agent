"""Tests for dynamic `/news <topic>` Google News RSS search and topic-aware selection."""

from datetime import datetime, timezone

from app.prompts.news_selector import build_news_selector_prompt
from app.schemas.news import RawNewsCandidate
from app.services.news_research_service import FeedSource, NewsResearchService


def test_build_focus_feeds_constructs_india_and_global_google_news_urls():
    feeds = NewsResearchService.build_focus_feeds("education policy")
    assert len(feeds) == 2
    assert all(f.domain == "news.google.com" for f in feeds)
    assert all(f.require_tech_filter is False for f in feeds)
    assert "education+policy" in feeds[0].url
    assert "hl=en-IN" in feeds[0].url
    assert "hl=en-US" in feeds[1].url


def test_parse_feed_content_respects_require_tech_filter_and_blocklist():
    service = NewsResearchService()
    now_utc = datetime.now(timezone.utc)
    pub_rfc = now_utc.strftime("%a, %d %b %Y %H:%M:%S +0000")

    rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>Test Feed</title>
        <item>
          <title>New National Education Scholarship Program Announced</title>
          <link>https://indianexpress.com/article/education/new-scholarship-2026/</link>
          <pubDate>{pub_rfc}</pubDate>
          <description>Government launches new university scholarship for students.</description>
        </item>
        <item>
          <title>Blocked Reddit Education Thread</title>
          <link>https://www.reddit.com/r/education/comments/123/</link>
          <pubDate>{pub_rfc}</pubDate>
          <description>Discussion thread on reddit.</description>
        </item>
      </channel>
    </rss>"""

    focus_feed = FeedSource(
        name="Google News (education)",
        url="https://news.google.com/rss/search?q=education",
        domain="news.google.com",
        default_category="tech",
        require_tech_filter=False,
    )
    focus_items = service.parse_feed_content(
        feed_source=focus_feed,
        raw_xml=rss_xml,
        now_utc=now_utc,
        freshness_hours=24,
        excluded_canonical_urls=set(),
    )
    assert len(focus_items) == 1
    assert "Scholarship" in focus_items[0].title

    default_tech_feed = FeedSource(
        name="Default Tech Feed",
        url="https://example.com/rss",
        domain="example.com",
        default_category="tech",
        require_tech_filter=True,
    )
    tech_items = service.parse_feed_content(
        feed_source=default_tech_feed,
        raw_xml=rss_xml,
        now_utc=now_utc,
        freshness_hours=24,
        excluded_canonical_urls=set(),
    )
    assert tech_items == []


def test_news_selector_prompt_adapts_for_focus_hint():
    now_utc = datetime.now(timezone.utc)
    cand = RawNewsCandidate(
        candidate_id="cand_1",
        title="CBSE Announces New Exam Pattern",
        source_name="Indian Express",
        source_domain="indianexpress.com",
        source_url="https://indianexpress.com/article/education/cbse-2026/",
        canonical_url="https://indianexpress.com/article/education/cbse-2026/",
        published_at=now_utc,
        summary="New exam pattern for 2026.",
        category="tech",
    )
    prompt = build_news_selector_prompt(
        candidates=[cand],
        top_n=5,
        focus_hint="education",
    )
    assert "specifically focused on: 'education'" in prompt
    assert "Prioritize direct 'education' matches" in prompt
