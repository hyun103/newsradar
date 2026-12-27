"""Scoring, deduplication and candidate selection (deterministic, no LLM)."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {
    "fbclid", "gclid", "igshid", "mc_cid", "mc_eid", "_ga", "yclid",
    "msclkid", "spm", "cmpid", "ocid",
}


def age_days(pub):
    """Entry age in days from RFC 822 (RSS pubDate) or ISO 8601. None if unknown."""
    if not pub:
        return None
    dt = None
    try:
        dt = parsedate_to_datetime(pub)
    except Exception:  # noqa: BLE001
        try:
            dt = datetime.fromisoformat(str(pub).replace("Z", "+00:00"))
        except Exception:  # noqa: BLE001
            return None
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return (datetime.now() - dt).total_seconds() / 86400.0


def canon_url(link):
    """Lower-case scheme/host, drop fragment and tracking params, sort query."""
    link = (link or "").strip()
    if not link:
        return ""
    try:
        p = urlsplit(link)
    except Exception:  # noqa: BLE001
        return link
    if not p.scheme or not p.netloc:
        return link
    query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS]
    query.sort()
    path = p.path.rstrip("/") or "/"
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), path, urlencode(query), ""))


def _char_ngrams(text, n=3):
    s = re.sub(r"\s+", " ", (text or "").lower()).strip()
    if len(s) < n:
        return [s] if s else []
    return [s[i:i + n] for i in range(len(s) - n + 1)]


def simhash(text):
    v = [0] * 64
    for g in set(_char_ngrams(text)):
        h = int.from_bytes(hashlib.md5(g.encode("utf-8")).digest()[:8], "big")
        for i in range(64):
            v[i] += 1 if (h >> i) & 1 else -1
    fp = 0
    for i in range(64):
        if v[i] > 0:
            fp |= 1 << i
    return fp


def hamming(a, b):
    return bin(a ^ b).count("1")


def score_entries(entries, cfg):
    """Score every entry in place (title keyword hits x authority + bonuses x decay)."""
    sc = cfg.get("scoring") or {}
    keywords = [str(k).lower() for k in sc.get("keywords") or []]
    default_auth = float(sc.get("default_authority", 0.5))
    deep_bonus = float(sc.get("deep_dive_bonus", 10))
    section_bonus = sc.get("section_bonus") or {}
    long_title = sc.get("long_title") or {}
    decay_rules = sc.get("age_decay") or []

    for e in entries:
        title = e.get("title", "")
        score = sum(1 for kw in keywords if kw in title.lower())
        authority = e.get("authority")
        score *= float(authority) if authority is not None else default_auth
        if e.get("_deep_dive"):
            score += deep_bonus
        score += float(section_bonus.get(e.get("section"), 0) or 0)
        if len(title) > int(long_title.get("min_chars", 80)):
            score *= float(long_title.get("factor", 1.1))
        ad = age_days(e.get("published"))
        if ad is not None:
            for rule in decay_rules:
                if ad > float(rule.get("older_than_days", 0)):
                    score *= float(rule.get("factor", 1.0))
                    break
        e["_age_days"] = None if ad is None else round(ad, 1)
        e["_score"] = round(score, 1)
    return entries


def dedup_url(entries):
    """Keep the highest-scoring entry per canonical URL. Returns (kept, removed_count)."""
    seen = set()
    kept = []
    removed = 0
    for e in sorted(entries, key=lambda x: -x.get("_score", 0)):
        cu = canon_url(e.get("link"))
        if cu and cu in seen:
            removed += 1
            continue
        if cu:
            seen.add(cu)
        kept.append(e)
    return kept, removed


def dedup_title(entries):
    """Drop entries whose normalised title prefix (60 chars) was already seen."""
    seen = set()
    kept = []
    for e in entries:
        key = re.sub(r"[^\w\s]", "", e.get("title", "").lower())[:60]
        if key in seen:
            continue
        seen.add(key)
        kept.append(e)
    return kept, len(entries) - len(kept)


def dedup_simhash(entries, max_distance=3):
    """Near-duplicate removal by 64-bit SimHash over title + summary."""
    kept, fps, removed = [], [], []
    for e in entries:
        fp = simhash(e.get("title", "") + " " + (e.get("summary") or "")[:200])
        dup = None
        for idx, kfp in enumerate(fps):
            if hamming(fp, kfp) <= max_distance:
                dup = kept[idx]
                break
        if dup is None:
            kept.append(e)
            fps.append(fp)
        else:
            removed.append({
                "title": e.get("title", "")[:80], "source": e.get("source", ""),
                "dup_of": dup.get("title", "")[:80], "dup_source": dup.get("source", ""),
            })
    return kept, removed


def select_top(deduped, cfg):
    """Fill the candidate pool: region floor first, then score order under a per-source cap."""
    div = cfg.get("diversity") or {}
    top_n = int(div.get("top_n", 80))
    max_per_source = int(div.get("max_per_source", 5))
    floor = div.get("region_floor") or {}

    selected = []
    selected_ids = set()
    src_count = {}

    def pick(e):
        if id(e) in selected_ids:
            return
        if src_count.get(e.get("source", ""), 0) >= max_per_source:
            return
        selected.append(e)
        selected_ids.add(id(e))
        src = e.get("source", "")
        src_count[src] = src_count.get(src, 0) + 1

    if floor.get("enabled", True):
        floor_section = floor.get("section", "geo")
        min_per_region = int(floor.get("min_per_region", 3))
        region_picks = {}
        for e in deduped:
            if e.get("section") != floor_section:
                continue
            r = e.get("region") or "other"
            if len(region_picks.get(r, [])) < min_per_region:
                region_picks.setdefault(r, []).append(e)
        for entries in region_picks.values():
            for e in entries:
                pick(e)

    for e in deduped:
        if len(selected) >= top_n:
            break
        pick(e)
    return selected[:top_n]


def rank_entries(entries, cfg):
    """Score -> URL/title/SimHash dedup -> diversity selection.

    Returns {"entries": [...], "stats": {...}, "simhash_removed_detail": [...]}.
    """
    score_entries(entries, cfg)
    url_deduped, url_removed = dedup_url(entries)
    title_deduped, title_removed = dedup_title(url_deduped)
    dedup_cfg = cfg.get("dedup") or {}
    simhash_detail = []
    after_simhash = title_deduped
    if dedup_cfg.get("simhash") and len(title_deduped) > 1:
        after_simhash, simhash_detail = dedup_simhash(
            title_deduped, int(dedup_cfg.get("simhash_max_distance", 3)))
    top = select_top(after_simhash, cfg)
    stats = {
        "entries_raw": len(entries),
        "after_url_dedup": len(url_deduped),
        "url_dup_removed": url_removed,
        "after_title_dedup": len(title_deduped),
        "title_dup_removed": title_removed,
        "after_simhash": len(after_simhash),
        "simhash_removed": len(simhash_detail),
        "top": len(top),
    }
    return {"entries": top, "stats": stats, "simhash_removed_detail": simhash_detail[:20]}
