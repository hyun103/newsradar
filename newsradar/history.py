"""History search: recall related items from previously published digests.

Inspired by Horizon's `history_search`: before writing today's issue, look up how
the story was covered before and let the editor add a one-line background note.
Deterministic: no LLM, no network.
"""
from __future__ import annotations

import json
import math
import os
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path

from .config import archive_dir, data_dir

CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
LATIN_RE = re.compile(r"[a-z0-9][a-z0-9._'-]*")
DATE8_RE = re.compile(r"(?<!\d)(\d{8})(?!\d)")


def _norm(text):
    return unicodedata.normalize("NFKC", text or "").lower()


def tokenize(text):
    """Chinese character bigrams + latin/digit tokens (length >= 2, digits skipped)."""
    s = _norm(text)
    toks = []
    for seg in CJK_RE.findall(s):
        if len(seg) == 1:
            toks.append(seg)
        else:
            toks.extend(seg[i:i + 2] for i in range(len(seg) - 1))
    for w in LATIN_RE.findall(s):
        if len(w) >= 2 and not w.isdigit():
            toks.append(w)
    return toks


def _parse_date(payload, path):
    raw = str(payload.get("date", "") or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    for part in (path.parent.name, path.name):
        m = DATE8_RE.search(part)
        if m:
            try:
                return date(int(m.group(1)[:4]), int(m.group(1)[4:6]), int(m.group(1)[6:]))
            except ValueError:
                continue
    return None


def _first_url(item):
    for src in item.get("sources") or []:
        if isinstance(src, dict):
            u = str(src.get("url", "") or "").strip()
            if u.startswith(("http://", "https://")):
                return u
    return ""


def _snippet(text, limit=120):
    s = re.sub(r"\*\*", "", str(text or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[:limit].rstrip() + "…"


def iter_digest_files(cfg):
    """Yield previously published digest JSON files (data and archive)."""
    seen = set()
    patterns = []
    for base, pats in ((data_dir(cfg), ("*news.json", "*/news.json")),
                       (archive_dir(cfg), ("*/digest.json",))):
        for pat in pats:
            patterns.append((base, pat))
    for base, pat in patterns:
        if not base.is_dir():
            continue
        for p in sorted(base.glob(pat)):
            if not p.is_file():
                continue
            rp = p.resolve()
            if rp in seen:
                continue
            seen.add(rp)
            yield p


def load_corpus(cfg, days, today):
    """Load items from digests older than `today` and within `days`. Returns (docs, digest_count)."""
    docs = []
    digest_dates = set()
    for path in iter_digest_files(cfg):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(payload, dict):
            continue
        d = _parse_date(payload, path)
        if d is None:
            continue
        age = (today - d).days
        if age <= 0 or age > days:
            continue
        digest_dates.add(d.isoformat())
        for sec in payload.get("sections") or []:
            if not isinstance(sec, dict):
                continue
            for it in sec.get("items") or []:
                if not isinstance(it, dict):
                    continue
                title = str(it.get("title", "") or "").strip()
                body = str(it.get("body", "") or "")
                highlight = str(it.get("highlight", "") or "")
                if not title and not body:
                    continue
                docs.append({
                    "date": d.isoformat(),
                    "section": str(sec.get("key", "") or ""),
                    "title": title,
                    "snippet": _snippet(body),
                    "url": _first_url(it),
                    "text": title + " " + title + " " + body + " " + highlight,
                    "_tokens": tokenize(title + " " + title + " " + body + " " + highlight),
                })
    return docs, len(digest_dates)


def build_index(docs):
    """TF-IDF vectors (L2 normalised) over the corpus."""
    n = len(docs)
    df = {}
    for doc in docs:
        for t in set(doc["_tokens"]):
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log((1 + n) / (1 + c)) + 1.0 for t, c in df.items()}
    for doc in docs:
        tf = {}
        for t in doc["_tokens"]:
            tf[t] = tf.get(t, 0) + 1
        vec = {t: (1 + math.log(c)) * idf[t] for t, c in tf.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        doc["_vec"] = {t: v / norm for t, v in vec.items()}
    return idf


def search(query, docs, idf, top=2, min_score=0.14):
    toks = tokenize(query)
    if not toks or not docs:
        return []
    tf = {}
    for t in toks:
        tf[t] = tf.get(t, 0) + 1
    qvec = {t: (1 + math.log(c)) * idf[t] for t, c in tf.items() if t in idf}
    qnorm = math.sqrt(sum(v * v for v in qvec.values())) or 1.0
    scored = []
    for doc in docs:
        dot = sum(v * doc["_vec"].get(t, 0.0) for t, v in qvec.items())
        score = dot / qnorm
        if score >= min_score:
            scored.append((score, doc))
    scored.sort(key=lambda x: (-x[0], x[1]["date"]))
    return [{
        "date": doc["date"],
        "title": doc["title"],
        "snippet": doc["snippet"],
        "url": doc["url"],
        "score": round(score, 4),
    } for score, doc in scored[:top]]


def load_queries(cfg, latest_path=None, watch_path=None, explicit=None):
    """Build [{query, text}] from explicit queries, latest.json and watch.json."""
    if explicit:
        return [{"query": q.strip(), "text": q.strip()} for q in explicit if q.strip()]
    out = []
    latest_path = Path(latest_path) if latest_path else data_dir(cfg) / "latest.json"
    if latest_path.is_file():
        try:
            payload = json.loads(latest_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            payload = {}
        for e in (payload.get("entries") or [])[:120]:
            if not isinstance(e, dict):
                continue
            title = str(e.get("title_cn") or e.get("title") or "").strip()
            summary = str(e.get("summary") or "")[:200]
            if title:
                out.append({"query": title, "text": title + " " + summary})
    watch_path = Path(watch_path) if watch_path else data_dir(cfg) / "watch.json"
    if watch_path.is_file():
        try:
            watch = json.loads(watch_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            watch = []
        if isinstance(watch, dict):
            watch = watch.get("entries") or watch.get("items") or []
        for e in watch or []:
            if not isinstance(e, dict):
                continue
            title = str(e.get("title") or "").strip()
            summary = str(e.get("summary") or "")[:200]
            if title:
                out.append({"query": title, "text": title + " " + summary})
    return out


def _atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def run_history(cfg, today=None, out_path=None, queries=None):
    """Search past digests for every candidate; write data/history_hits.json."""
    h = cfg.get("history") or {}
    days = int(h.get("days", 30))
    top = int(h.get("top", 2))
    min_score = float(h.get("min_score", 0.14))
    today_d = today or date.today()
    docs, digest_count = load_corpus(cfg, days, today_d)
    queries = load_queries(cfg, explicit=queries) if queries else load_queries(cfg)
    out_path = Path(out_path) if out_path else data_dir(cfg) / "history_hits.json"

    hits_out = []
    if digest_count:
        idf = build_index(docs)
        for q in queries:
            matches = search(q["text"], docs, idf, top=top, min_score=min_score)
            if matches:
                hits_out.append({"query": q["query"], "matches": matches})

    result = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "days": days,
        "today": today_d.isoformat(),
        "corpus_digests": digest_count,
        "corpus_items": len(docs),
        "queries_total": len(queries),
        "queries_with_hits": len(hits_out),
        "queries": hits_out,
    }
    _atomic_write(out_path, json.dumps(result, ensure_ascii=False, indent=1))
    return result, out_path
