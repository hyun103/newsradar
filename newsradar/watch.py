"""Keyword watch: surface entries matching a topic (e.g. a country) within a time window."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .config import data_dir
from .fetch import fetch_entries


def parse_time(s):
    if not s:
        return None
    s = str(s).strip()
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ",
                "%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            t = datetime.strptime(s.replace("GMT", "+0000"), fmt)
            return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
        except Exception:  # noqa: BLE001
            continue
    return None


def is_hit(item, hit_re, neg_res):
    blob = (item.get("title", "") + " " + item.get("summary", ""))
    if not hit_re.search(blob):
        return False
    return not any(n.search(blob) for n in neg_res)


def build_watch(entries, cfg, now=None):
    """Filter fetched entries by watch keywords/exclude and time window.

    Returns {"generated_at", "section", "stats", "entries": [...]}.
    """
    w = cfg.get("watch") or {}
    keywords = w.get("keywords") or []
    if not keywords:
        return {"generated_at": datetime.now().isoformat(timespec="seconds"),
                "section": w.get("section", "other"), "stats": {"raw": len(entries), "hits": 0},
                "entries": []}
    hit_re = re.compile("|".join(keywords), re.I)
    neg_res = [re.compile(p, re.I) for p in w.get("exclude") or []]
    now = now or datetime.now(timezone.utc)
    cut = now.timestamp() - float(w.get("days", 2)) * 86400

    fresh = 0
    hits = []
    seen = set()
    for e in entries:
        t = parse_time(e.get("published"))
        if t is not None and t.timestamp() < cut:
            continue
        fresh += 1
        if not is_hit(e, hit_re, neg_res):
            continue
        key = re.sub(r"\W+", "", e.get("title", "").lower())[:60]
        if key in seen:
            continue
        seen.add(key)
        row = dict(e)
        row["_t"] = t.isoformat() if t else None
        hits.append(row)

    hits.sort(key=lambda r: (r.get("section", ""), -(parse_time(r.get("published")).timestamp()
                                                      if parse_time(r.get("published")) else 0)))
    max_items = int(w.get("max_items", 60))
    hits = hits[:max_items]
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "section": w.get("section", "other"),
        "stats": {"raw": len(entries), "fresh": fresh, "hits": len(hits)},
        "entries": hits,
    }


def run_watch(cfg, entries=None, out_path=None):
    """Fetch (unless entries given), filter, and write data/watch.json."""
    if entries is None:
        entries, _failures = fetch_entries(cfg)
    result = build_watch(entries, cfg)
    path = out_path or (data_dir(cfg) / "watch.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    import json
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result, path
