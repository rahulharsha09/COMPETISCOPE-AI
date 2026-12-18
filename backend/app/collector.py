import feedparser
import httpx
from bs4 import BeautifulSoup
from urllib.parse import urlparse
from datetime import datetime, timezone
from .config import RSS_FEEDS

def collect_rss():
    items = []
    for feed_url in RSS_FEEDS:
        parsed = feedparser.parse(feed_url)
        for entry in parsed.entries[:20]:
            link = getattr(entry, "link", "")
            if not link:
                continue
            title = getattr(entry, "title", "Untitled")
            summary_html = getattr(entry, "summary", "")
            summary = BeautifulSoup(summary_html, "html.parser").get_text(" ", strip=True)[:1200]
            published = getattr(entry, "published", "")
            items.append({
                "title": title,
                "summary": summary or title,
                "source_url": link,
                "source_name": urlparse(feed_url).netloc,
                "published_at": published,
            })
    return items

def fetch_public_page(url: str):
    # Only fetch user-supplied public URLs. Respect site terms, robots rules and rate limits.
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("A valid public http/https URL is required.")
    headers = {"User-Agent": "COMPETISCOPE-AI/0.1 (research prototype)"}
    with httpx.Client(timeout=15, follow_redirects=True, headers=headers) as client:
        response = client.get(url)
        response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ", strip=True).split())
    return {"title": soup.title.get_text(strip=True) if soup.title else parsed.netloc,
            "text": text[:5000], "url": str(response.url)}
