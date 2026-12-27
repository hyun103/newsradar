"""Feed fetching: RSS 2.0 / Atom / RDF parsing, proxy routing, per-source failure records."""
from __future__ import annotations

import html
import re
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree as ET

import requests
import urllib3

from .config import enabled_feeds


def clean_html(text, limit=300):
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    return " ".join(text.split())[:limit]


def detect_lang(name):
    if "Chinese" in name or "中文" in name:
        return "zh"
    if "韩联社" in name or "YNA" in name:
        return "ko"
    if "Japan Today" in name:
        return "ja"
    if "Anadolu" in name:
        return "tr"
    if "RT" in name:
        return "ru"
    if "Arab News" in name:
        return "ar"
    return "en"


def needs_proxy(url, cfg):
    """Route through cfg['proxy']['url'] unless the host is local or in direct_domains."""
    proxy_url = ((cfg.get("proxy") or {}).get("url") or "").strip()
    if not proxy_url:
        return False
    if "127.0.0.1" in url or "localhost" in url:
        return False
    for domain in (cfg.get("proxy") or {}).get("direct_domains") or []:
        if domain and domain in url:
            return False
    return True


def _proxies_for(url, cfg):
    if not needs_proxy(url, cfg):
        return None
    p = cfg["proxy"]["url"]
    return {"http": p, "https": p}


def _http_get(url, cfg):
    http_cfg = cfg.get("http") or {}
    verify = http_cfg.get("verify_tls", True)
    if not verify:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    return requests.get(
        url,
        timeout=http_cfg.get("timeout", 15),
        proxies=_proxies_for(url, cfg),
        headers={"User-Agent": http_cfg.get("user_agent", "Mozilla/5.0")},
        verify=verify,
    )


def parse_feed_content(content):
    """Parse RSS 2.0 / Atom / RDF bytes into [{title, link, summary, published}]."""
    return _parse_root(ET.fromstring(content))


def _parse_root(root):
    entries = []
    for item in root.findall(".//item"):
        title = (item.findtext("title", "") or "").strip()
        if not title:
            continue
        entries.append({
            "title": title,
            "link": (item.findtext("link", "") or "").strip(),
            "summary": clean_html(item.findtext("description", "")[:300]),
            "published": (item.findtext("pubDate", "") or "").strip(),
        })
    if not entries:
        ns = "{http://www.w3.org/2005/Atom}"
        for entry in root.findall(f".//{ns}entry"):
            title = (entry.findtext(f"{ns}title", "") or "").strip()
            if not title:
                continue
            link_el = entry.find(f"{ns}link")
            href = ""
            if link_el is not None:
                href = link_el.get("href", "") or (link_el.text or "")
                href = href.strip()
            entries.append({
                "title": title,
                "link": href,
                "summary": clean_html(entry.findtext(f"{ns}summary", "")[:300]),
                "published": (entry.findtext(f"{ns}updated", "") or "").strip(),
            })
    if not entries:
        rss10 = "{http://purl.org/rss/1.0/}"
        dc = "{http://purl.org/dc/elements/1.1/}"
        rdf = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
        for item in root.findall(f".//{rss10}item"):
            title = (item.findtext(f"{rss10}title", "") or item.findtext(f"{dc}title", "")).strip()
            if not title:
                continue
            link = item.findtext(f"{rss10}link", "") or item.get(f"{rdf}about", "")
            desc = item.findtext(f"{rss10}description", "") or item.findtext(f"{dc}description", "")
            entries.append({
                "title": title,
                "link": (link or "").strip(),
                "summary": clean_html(desc[:300]),
                "published": (item.findtext(f"{dc}date", "") or "").strip(),
            })
    return entries


def parse_feed(url, source, cfg, failures=None):
    """Fetch and parse one feed. Failures are appended to `failures`, never raised."""
    try:
        r = _http_get(url, cfg)
        r.raise_for_status()
        root = ET.fromstring(r.content)  # parse inside try: bad XML only records a failure
    except Exception as ex:  # noqa: BLE001 - any network/parse error is a source failure
        if failures is not None:
            failures.append({
                "url": url,
                "source": source,
                "error": f"{type(ex).__name__}: {ex}",
            })
        return []
    return _parse_root(root)


def fetch_entries(cfg, feeds=None, log=None):
    """Fetch all enabled feeds concurrently. Returns (entries, failures)."""
    feeds = [f for f in (feeds if feeds is not None else enabled_feeds(cfg))
             if f.get("enabled", True)]
    failures = []
    workers = max(1, int((cfg.get("http") or {}).get("concurrency", 12)))

    def grab(feed):
        return feed, parse_feed(feed["url"], feed.get("name", feed["url"]), cfg, failures)

    all_entries = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for feed, items in ex.map(grab, feeds):
            lang = feed.get("lang") or detect_lang(feed.get("name", ""))
            for e in items:
                e.update({
                    "section": feed.get("section", "other"),
                    "source": feed.get("name", ""),
                    "country": feed.get("country", ""),
                    "region": feed.get("region", ""),
                    "lang": lang,
                    "authority": feed.get("authority"),
                    "_deep_dive": bool(feed.get("deep_dive", False)),
                })
            all_entries.extend(items)
            if log:
                failed = any(x["url"] == feed["url"] for x in failures)
                log(f"  {len(items):>3} | {feed.get('name', ''):22s} | "
                    f"{feed.get('country', '')}{' ✗' if failed else ''}")
    return all_entries, failures


def fetch_article(link, cfg):
    """Download an article page and return ~2000 chars of plain text (best effort)."""
    if not link:
        return ""
    try:
        r = _http_get(link, cfg)
        r.raise_for_status()
        page = r.text
        page = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", page)
        text = re.sub(r"<[^>]+>", " ", page)
        max_chars = int((cfg.get("deep_dive") or {}).get("max_chars", 2000))
        return re.sub(r"\s+", " ", text)[:max_chars].strip()
    except Exception as ex:  # noqa: BLE001
        return f"[fetch failed: {ex}]"
