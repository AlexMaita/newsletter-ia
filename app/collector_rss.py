import os
import re
from datetime import datetime, timedelta
import feedparser

def _clean(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text).strip()
    return text

def collect_rss_items() -> list[dict]:
    """
    Coleta itens de RSS e filtra por TOPICS.
    Retorna lista de dicts: {title, url, summary, source, published}
    """
    feeds = os.getenv("RSS_FEEDS", "").strip()
    if not feeds:
        # defaults bons pra IA/tech (você pode trocar quando quiser)
        feeds = "\n".join([
            "http://export.arxiv.org/rss/cs.AI",
            "https://hnrss.org/frontpage",
            "https://openai.com/blog/rss/",
        ])

    topics = [t.strip().lower() for t in os.getenv("TOPICS", "ia,llm").split(",") if t.strip()]
    lookback_days = int(os.getenv("LOOKBACK_DAYS", "7"))
    cutoff = datetime.utcnow() - timedelta(days=lookback_days)

    items: list[dict] = []

    for feed_url in [f.strip() for f in feeds.splitlines() if f.strip()]:
        parsed = feedparser.parse(feed_url)
        source_name = parsed.feed.get("title", feed_url)

        for e in parsed.entries[:80]:
            title = _clean(getattr(e, "title", ""))
            link = getattr(e, "link", "")
            summary = _clean(getattr(e, "summary", "") or getattr(e, "description", ""))

            # published
            published_dt = None
            if getattr(e, "published_parsed", None):
                published_dt = datetime(*e.published_parsed[:6])
            elif getattr(e, "updated_parsed", None):
                published_dt = datetime(*e.updated_parsed[:6])

            if published_dt and published_dt < cutoff:
                continue

            hay = (title + " " + summary).lower()
            if topics and not any(t in hay for t in topics):
                continue

            if not link:
                continue

            items.append({
                "title": title[:200],
                "url": link,
                "summary": summary[:600],
                "source": source_name[:120],
                "published": published_dt.isoformat() if published_dt else None,
            })

    # dedupe por URL
    seen = set()
    deduped = []
    for it in items:
        if it["url"] in seen:
            continue
        seen.add(it["url"])
        deduped.append(it)

    return deduped
