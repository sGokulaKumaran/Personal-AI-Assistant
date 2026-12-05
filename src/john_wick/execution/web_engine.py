"""Hardened Web Browsing & Deep Search Engine (strictly https:// enforced)."""

from __future__ import annotations

import logging
import webbrowser
from typing import Any
from urllib.parse import quote_plus, urlparse

import httpx

log = logging.getLogger("john_wick.web")

_SITE_SEARCH_TEMPLATES = {
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "google": "https://www.google.com/search?q={q}",
    "github": "https://github.com/search?q={q}",
    "reddit": "https://www.reddit.com/search/?q={q}",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search={q}",
    "stackoverflow": "https://stackoverflow.com/search?q={q}",
    "amazon": "https://www.amazon.com/s?k={q}",
}

_SITE_HOME_URLS = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "reddit": "https://www.reddit.com",
    "wikipedia": "https://en.wikipedia.org",
    "stackoverflow": "https://stackoverflow.com",
    "gmail": "https://mail.google.com",
}


class WebEngine:
    """Safely constructs https:// URLs and fetches live web intelligence."""

    @staticmethod
    def build_safe_url(
        *,
        query: str = "",
        site_hint: str | None = None,
        direct_https_url: str | None = None,
    ) -> str:
        if direct_https_url:
            return direct_https_url.strip()

        clean_q = (query or "").strip()
        hint = (site_hint or "").strip().lower()
        if hint in _SITE_SEARCH_TEMPLATES and clean_q:
            return _SITE_SEARCH_TEMPLATES[hint].format(q=quote_plus(clean_q))
        if hint in _SITE_HOME_URLS and not clean_q:
            return _SITE_HOME_URLS[hint]
        if clean_q:
            return _SITE_SEARCH_TEMPLATES["google"].format(q=quote_plus(clean_q))
        return "https://www.google.com"

    @staticmethod
    def open_in_browser(verified_https_url: str) -> tuple[bool, str]:
        parsed = urlparse(verified_https_url)
        if parsed.scheme.lower() != "https" or not parsed.netloc:
            return False, "Blocked non-HTTPS URL."
        ok = webbrowser.open(verified_https_url, new=2)
        return bool(ok), f"Opened {verified_https_url}" if ok else "Failed to open browser."

    @staticmethod
    def deep_search(query: str, *, tavily_key: str | None = None, max_results: int = 5) -> list[dict[str, str]]:
        clean_q = (query or "").strip()
        if not clean_q:
            return []

        if tavily_key:
            try:
                with httpx.Client(timeout=12.0) as client:
                    resp = client.post(
                        "https://api.tavily.com/search",
                        json={
                            "api_key": tavily_key,
                            "query": clean_q,
                            "max_results": max_results,
                            "search_depth": "basic",
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    items: list[dict[str, str]] = []
                    for r in data.get("results", []):
                        url = str(r.get("url", ""))
                        parsed = urlparse(url)
                        if parsed.scheme.lower() != "https" or not parsed.netloc:
                            continue
                        items.append(
                            {
                                "title": str(r.get("title", parsed.netloc))[:120],
                                "domain": parsed.netloc,
                                "url": url,
                                "snippet": str(r.get("content", ""))[:260],
                            }
                        )
                    if items:
                        return items
            except Exception as exc:
                log.warning("Tavily search failed, falling back to DuckDuckGo: %s", exc)

        # Zero-key DuckDuckGo fallback
        try:
            from ddgs import DDGS

            results: list[dict[str, str]] = []
            with DDGS() as ddgs:
                for row in ddgs.text(clean_q, max_results=max_results):
                    url = str(row.get("href", ""))
                    parsed = urlparse(url)
                    if parsed.scheme.lower() != "https" or not parsed.netloc:
                        continue
                    results.append(
                        {
                            "title": str(row.get("title", parsed.netloc))[:120],
                            "domain": parsed.netloc,
                            "url": url,
                            "snippet": str(row.get("body", ""))[:260],
                        }
                    )
            return results
        except Exception as exc:
            log.warning("DuckDuckGo search failed: %s", exc)
            return []
