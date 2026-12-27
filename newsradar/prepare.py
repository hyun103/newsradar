"""prepare: fetch -> rank -> deep-dive -> watch -> history, writing the editor inputs."""
from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path

from .config import data_dir, section_map, sections
from .fetch import fetch_article, fetch_entries
from .history import run_history
from .rank import rank_entries
from .watch import run_watch


def _atomic_write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _write_json(path: Path, obj):
    _atomic_write(path, json.dumps(obj, ensure_ascii=False, indent=2))


def build_brief_text(latest, cfg):
    smap = section_map(cfg)
    lines = [
        "=" * 64,
        f"  NewsRadar 候选池  {latest.get('fetched_at', '')}",
        "=" * 64,
        f"raw={latest.get('total_entries', 0)} top={latest.get('top_entries', 0)}",
    ]
    for sec in sections(cfg):
        rows = [e for e in latest.get("entries", []) if e.get("section") == sec["key"]]
        if not rows:
            continue
        lines.append("")
        lines.append("-" * 60)
        lines.append(f"{sec['emoji']} {sec['name']} ({len(rows)})")
        lines.append("-" * 60)
        for i, e in enumerate(rows, 1):
            lines.append(f"{i}. {e.get('title_cn') or e.get('title', '')}")
            if e.get("summary"):
                lines.append(f"   {e['summary'][:160]}")
            lines.append(f"   -- {e.get('source', '')} | {e.get('region', '')} | score={e.get('_score', '')}")
    return "\n".join(lines)


def prepare(cfg, log=print, today=None):
    """Run the deterministic half of the pipeline and write editor inputs.

    Writes data/latest.json, data/brief.txt, data/health_<ymd>.json,
    data/watch.json (if watch.enabled) and data/history_hits.json (if history.enabled).
    """
    d = data_dir(cfg)
    d.mkdir(parents=True, exist_ok=True)
    log("PHASE 1: fetching feeds")
    entries, failures = fetch_entries(cfg, log=log)
    log(f"PHASE 2: scoring {len(entries)} entries")
    ranked = rank_entries(entries, cfg)
    top = ranked["entries"]
    stats = ranked["stats"]

    dd = cfg.get("deep_dive") or {}
    if dd.get("enabled", True) and top:
        n = int(dd.get("top_n", 10))
        log(f"PHASE 3: deep-dive top {n}")
        for e in top[:n]:
            e["_deep"] = fetch_article(e.get("link", ""), cfg)
    for e in top:
        e.setdefault("title_cn", e.get("title", ""))

    now = datetime.now()
    latest = {
        "fetched_at": now.strftime("%Y-%m-%d %H:%M"),
        "total_entries": len(entries),
        "top_entries": len(top),
        "by_section": {s["key"]: sum(1 for e in top if e.get("section") == s["key"])
                       for s in sections(cfg)},
        "entries": top,
    }
    _write_json(d / "latest.json", latest)
    _atomic_write(d / "brief.txt", build_brief_text(latest, cfg))

    day = today or date.today()
    health = {
        "date": day.isoformat(),
        "fetched_at": latest["fetched_at"],
        "sources_total": len([f for f in cfg.get("feeds", []) if f.get("enabled", True)]),
        "sources_failed": len(failures),
        "failures": failures,
        "stats": stats,
        "simhash_removed_detail": ranked.get("simhash_removed_detail", []),
    }
    _write_json(d / f"health_{day:%Y%m%d}.json", health)

    watch_result = None
    if (cfg.get("watch") or {}).get("enabled"):
        watch_result, _ = run_watch(cfg, entries=entries)
        log(f"watch: hits={watch_result['stats'].get('hits', 0)}")

    history_result = None
    if (cfg.get("history") or {}).get("enabled", True):
        history_result, _ = run_history(cfg, today=today or date.today())
        log(f"history: corpus_digests={history_result['corpus_digests']} "
            f"queries_with_hits={history_result['queries_with_hits']}")

    log(f"done: raw={stats['entries_raw']} -> top={stats['top']} failures={len(failures)}")
    return {
        "latest": latest,
        "health": health,
        "watch": watch_result,
        "history": history_result,
        "latest_path": str(d / "latest.json"),
    }
