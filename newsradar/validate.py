"""Digest validation: schema, enums, URL traceability, no-fabrication rules.

Exit code convention (used by CLI):
  0 = ok
  2 = file missing / not parseable JSON / structurally unusable
  3 = validation errors
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .config import data_dir, section_keys
from .rank import canon_url

TYPE_VALUES = {"事实", "评论", "传闻"}
CONF_VALUES = {"高", "中", "低"}
DIR_VALUES = {"up", "down", "flat"}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CHANGE_RE = re.compile(r"^[+-]?\d+(\.\d+)?%$")


def _urls_from_latest(path):
    out = set()
    if path.is_file():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            payload = {}
        for e in payload.get("entries") or []:
            link = str(e.get("link", "") or "").strip()
            if link.startswith(("http://", "https://")):
                out.add(link)
    return out


def _urls_from_watch(path):
    out = set()
    if path.is_file():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            payload = []
        rows = payload.get("entries") if isinstance(payload, dict) else payload
        for e in rows or []:
            link = str(e.get("link", "") or "").strip()
            if link.startswith(("http://", "https://")):
                out.add(link)
    return out


def _urls_from_history(path):
    out = set()
    if path.is_file():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            payload = {}
        for q in payload.get("queries") or []:
            for m in q.get("matches") or []:
                u = str(m.get("url", "") or "").strip()
                if u.startswith(("http://", "https://")):
                    out.add(u)
    return out


def traceable_urls(cfg, latest_path=None, watch_path=None, history_path=None):
    """All URLs an editor is allowed to cite (candidates, watch hits, history hits)."""
    d = data_dir(cfg)
    urls = set()
    urls |= _urls_from_latest(Path(latest_path) if latest_path else d / "latest.json")
    urls |= _urls_from_watch(Path(watch_path) if watch_path else d / "watch.json")
    urls |= _urls_from_history(Path(history_path) if history_path else d / "history_hits.json")
    expanded = set(urls)
    for u in urls:
        cu = canon_url(u)
        if cu:
            expanded.add(cu)
    return expanded


def _is_http(url):
    return str(url or "").strip().lower().startswith(("http://", "https://"))


def validate_digest(payload, cfg, allowed_urls=None, note_max_chars=None, require_traceable=True):
    """Return (errors, warnings) as lists of human-readable strings."""
    errors, warnings = [], []
    keys = section_keys(cfg)
    if note_max_chars is None:
        note_max_chars = int((cfg.get("publish") or {}).get("note_max_chars", 120))
    if not isinstance(payload, dict):
        return ["顶层必须是 JSON 对象"], []

    date = str(payload.get("date", "") or "")
    if not date:
        warnings.append("缺少 date，将按文件名/今天渲染")
    elif not DATE_RE.match(date):
        errors.append(f"date 格式应为 YYYY-MM-DD：{date!r}")

    secs = payload.get("sections")
    if not isinstance(secs, list) or not secs:
        return ["sections 不能为空"], warnings

    seen_urls = {}
    total_items = 0
    for si, sec in enumerate(secs):
        if not isinstance(sec, dict):
            errors.append(f"sections[{si}] 不是对象")
            continue
        key = str(sec.get("key", "") or "").strip()
        if key not in keys:
            errors.append(f"sections[{si}] 未知板块 key {key!r}，只允许 {keys}")
        items = sec.get("items")
        if items is None:
            items = []
        if not isinstance(items, list):
            errors.append(f"[{key}] items 必须是数组")
            continue

        for ii, it in enumerate(items):
            where = f"[{key}][{ii}]"
            if not isinstance(it, dict):
                errors.append(f"{where} 条目不是对象")
                continue
            title = str(it.get("title", "") or "").strip()
            body = str(it.get("body", "") or "").strip()
            total_items += 1
            if not title:
                errors.append(f"{where} 缺 title")
                continue
            where = f"[{key}]「{title[:20]}」"
            if not body:
                errors.append(f"{where} 缺 body")
            if "**" in title:
                errors.append(f"{where} title 中不能出现 ** 粗体标记")
            if "看点" in body:
                errors.append(f"{where} body 中不要写「看点」，看点只放 highlight 字段")
            if it.get("type") not in TYPE_VALUES:
                errors.append(f"{where} type 必须是 {sorted(TYPE_VALUES)}，实际 {it.get('type')!r}")
            if it.get("confidence") not in CONF_VALUES:
                errors.append(f"{where} confidence 必须是 {sorted(CONF_VALUES)}，实际 {it.get('confidence')!r}")

            note = str(it.get("note", "") or "").strip()
            if note:
                if not note.startswith("※"):
                    warnings.append(f"{where} note 建议以「※」开头")
                if len(note) > note_max_chars:
                    warnings.append(f"{where} note 长度 {len(note)} 超过 {note_max_chars} 字")

            sources = it.get("sources")
            if sources is None:
                warnings.append(f"{where} 缺 sources")
                sources = []
            if not isinstance(sources, list):
                errors.append(f"{where} sources 必须是数组")
                continue
            for src in sources:
                if not isinstance(src, dict) or not str(src.get("name", "") or "").strip():
                    errors.append(f"{where} sources 条目必须有 name")
                    continue
                url = str(src.get("url", "") or "").strip()
                if not url:
                    continue
                if not _is_http(url):
                    errors.append(f"{where} source url 不是 http(s)：{url!r}")
                    continue
                cu = canon_url(url) or url
                prev_title = seen_urls.get(cu)
                if prev_title is not None and prev_title != title:
                    errors.append(f"{where} URL 已被另一条「{prev_title[:20]}」使用：{url}")
                else:
                    seen_urls[cu] = title
                if require_traceable and allowed_urls is not None:
                    if url not in allowed_urls and cu not in allowed_urls:
                        errors.append(f"{where} URL 无法溯源（不在候选/观察/历史命中里）：{url}")

        prices = sec.get("prices")
        if prices is not None:
            if not isinstance(prices, list):
                errors.append(f"[{key}] prices 必须是数组")
            else:
                for pi, p in enumerate(prices):
                    pw = f"[{key}].prices[{pi}]"
                    if not isinstance(p, dict):
                        errors.append(f"{pw} 不是对象")
                        continue
                    if not str(p.get("name", "") or "").strip() or not str(p.get("value", "") or "").strip():
                        errors.append(f"{pw} 缺 name/value")
                        continue
                    ch = str(p.get("change", "") or "").strip()
                    if p.get("dir") is not None and p.get("dir") not in DIR_VALUES:
                        errors.append(f"{pw} dir 必须是 up/down/flat，实际 {p.get('dir')!r}")
                    if ch and not CHANGE_RE.match(ch):
                        warnings.append(f"{pw} change 格式像 '+1.23%' 或 '-0.50%'：{ch!r}")
                    if not str(p.get("note", "") or "").strip():
                        warnings.append(f"{pw} 缺 note（应写取数时点）")

    if total_items == 0 and not any(isinstance(s, dict) and s.get("prices") for s in secs):
        errors.append("没有任何有效条目或价格卡")
    return errors, warnings


def load_digest(path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到 {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as ex:  # noqa: BLE001
        raise ValueError(f"JSON 解析失败: {ex}") from ex


def validate_file(path, cfg, allowed_urls=None, require_traceable=True):
    """Convenience wrapper: returns (payload, errors, warnings). Raises on parse errors."""
    payload = load_digest(path)
    if allowed_urls is None and require_traceable:
        allowed_urls = traceable_urls(cfg)
    errors, warnings = validate_digest(payload, cfg, allowed_urls=allowed_urls,
                                       require_traceable=require_traceable)
    return payload, errors, warnings
