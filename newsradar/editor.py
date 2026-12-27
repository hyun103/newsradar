"""Editor stage: turn candidates into a digest dict.

Two modes:
  agent  - the pipeline only prepares inputs (data/latest.json, watch.json,
           history_hits.json); any AI agent follows prompts/editor.md and writes
           data/<ymd>news.json, then `newsradar publish` gates it.
  api    - call an OpenAI-compatible /chat/completions endpoint; one repair retry
           with the validation error list; if it still fails, fall back to a
           mechanical digest built from the candidates (never skip a day).
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from pathlib import Path

import requests

from .config import data_dir, section_map, sections
from .rank import canon_url
from .validate import traceable_urls, validate_digest

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

SYSTEM_PROMPT = (
    "你是一名严谨的中文新闻编辑。只输出一个 JSON 对象，不要输出任何解释或代码块标记。"
    "只使用给定候选里的链接与信息，不编造 URL、数字、日期或旧闻。"
)


def _today(today=None):
    if today is None:
        return date.today()
    return today if isinstance(today, date) else date.fromisoformat(str(today))


def digest_path(cfg, ymd):
    pattern = str((cfg.get("render") or {}).get("output_json") or "{ymd}news.json")
    return data_dir(cfg) / pattern.format(ymd=ymd)


def write_digest(cfg, digest, path=None):
    d = _today(digest.get("date"))
    path = Path(path) if path else digest_path(cfg, d.strftime("%Y%m%d"))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(digest, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return path


def _load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def mechanical_digest(cfg, latest, health=None, today=None, reason="mechanical"):
    """Build a plain digest straight from the candidate pool (no LLM)."""
    day = _today(today)
    smap = section_map(cfg)
    per_section = int((cfg.get("editor") or {}).get("mechanical_per_section", 3))
    cap = int((cfg.get("editor") or {}).get("mechanical_max_items", 12))
    entries = latest.get("entries") or []
    sec_out = []
    picked = 0
    for sec in sections(cfg):
        rows = [e for e in entries if e.get("section") == sec["key"]]
        items = []
        for e in rows:
            if picked >= cap:
                break
            link = str(e.get("link", "") or "").strip()
            src = {"name": e.get("source", "") or "来源"}
            if link.startswith(("http://", "https://")):
                src["url"] = link
            body = str(e.get("summary", "") or "").strip() or str(e.get("title", "")).strip()
            items.append({
                "title": str(e.get("title_cn") or e.get("title") or "").strip(),
                "body": body,
                "type": "事实",
                "confidence": "中",
                "sources": [src],
            })
            picked += 1
        if items:
            sec_out.append({"key": sec["key"], "title": smap[sec["key"]]["name"], "items": items})
    regions = list(dict.fromkeys(str(e.get("region")) for e in entries if e.get("region")))
    return {
        "date": day.isoformat(),
        "weekday": WEEKDAYS[day.weekday()],
        "stats": {
            "raw": latest.get("total_entries", 0),
            "picked": picked,
            "failed": (health or {}).get("sources_failed", 0),
            "quality": "B",
        },
        "regions": regions,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "mode": "mechanical",
        "fallback_reason": reason,
        "sections": sec_out,
    }


def _fmt_history(history):
    lines = []
    for q in (history or {}).get("queries") or []:
        lines.append(f"- 候选《{q.get('query', '')}》")
        for m in q.get("matches") or []:
            lines.append(f"    · [{m.get('date')}] {m.get('title')} (score {m.get('score')})")
            if m.get("snippet"):
                lines.append(f"      {m['snippet'][:120]}")
            if m.get("url"):
                lines.append(f"      {m['url']}")
    return "\n".join(lines) or "（无命中）"


def build_api_prompt(cfg, latest, watch=None, history=None, today=None):
    day = _today(today)
    smap = section_map(cfg)
    lines = [
        f"日期：{day.isoformat()} {WEEKDAYS[day.weekday()]}",
        "",
        "## 板块（顺序固定；没内容的板块整块省略，不凑数）",
    ]
    for s in sections(cfg):
        lines.append(f"- {s['key']}：{s['name']}")
    lines += ["", "## 候选新闻（只能从这些标题/链接里选题；sources[].url 只能复制这里或下方观察/历史里的链接）"]
    for sec in sections(cfg):
        rows = [e for e in latest.get("entries", []) if e.get("section") == sec["key"]]
        if not rows:
            continue
        lines.append("")
        lines.append(f"### {sec['key']} {sec['name']} ({len(rows)} 条)")
        for i, e in enumerate(rows, 1):
            lines.append(f"{i}. {e.get('title_cn') or e.get('title', '')}")
            lines.append(f"   来源：{e.get('source', '')} | 地区：{e.get('region', '')} | 链接：{e.get('link', '')}")
            summary = str(e.get("summary", "") or "")[:180]
            if summary:
                lines.append(f"   摘要：{summary}")
            deep = str(e.get("_deep", "") or "")
            if deep and not deep.startswith("[fetch failed") and len(deep) > 40:
                lines.append(f"   正文节选：{deep[:400]}")
    watch_entries = (watch or {}).get("entries") or []
    if watch_entries:
        lines += ["", f"## 观察名单命中（{watch.get('section', '')} 板块优先用这些）"]
        for e in watch_entries:
            lines.append(f"- [{e.get('source', '')} | {e.get('published', '')[:16]}] {e.get('title', '')}")
            if e.get("link"):
                lines.append(f"    {e['link']}")
            if e.get("summary"):
                lines.append(f"    {str(e['summary'])[:160]}")
    if history and history.get("queries"):
        lines += ["", "## 历史命中（只有这里列出的才能写 note: ※ 背景：…；没命中就不写 note）",
                  _fmt_history(history)]

    lines += [
        "",
        "## 写稿规则",
        "- 每条必须同时有 type（事实/评论/传闻）与 confidence（高/中/低）；判不准就降一级。",
        "- title 不写 ** 粗体；粗体只放 body，body 里不要出现「看点」二字。",
        "- body 写当天新事实（100-300 字），关键数字用 **粗体**；highlight 写一句评论性判断（可省略）。",
        "- note 可省略；有历史命中时写 `※ 背景：<一句话，注明旧年月日与旧报道要点>`，只引用历史命中里的内容。",
        "- sources[].url 只能来自候选/观察/历史命中里的链接；同一 URL 不得用于两条不同标题；查不到就只写 {\"name\": \"来源名\"}。",
        "- prices 只放真实数字（name/value/unit/change/dir/note），没有可靠数字就不写 prices。",
        "- stats：raw=候选原始条数，picked=本期条数，failed=失败源数，quality 取 A/B。",
        "",
        "## 输出 JSON 结构",
        "{",
        '  "date": "YYYY-MM-DD", "weekday": "周X",',
        '  "stats": {"raw": 0, "picked": 0, "failed": 0, "quality": "A"},',
        '  "regions": ["欧洲"],',
        '  "sections": [',
        '    {"key": "geo", "title": "板块标题", "items": [',
        '      {"title": "标题", "body": "正文", "type": "事实", "confidence": "高",',
        '       "highlight": "看点", "note": "※ 背景：…", "sources": [{"name": "来源", "url": "https://..."}]}',
        "    ]}",
        "  ]",
        "}",
        "只输出这个 JSON 对象。",
    ]
    return "\n".join(lines)


def parse_llm_json(text):
    """Extract the first JSON object from an LLM response."""
    s = str(text or "").strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    try:
        return json.loads(s)
    except Exception:  # noqa: BLE001
        start = s.find("{")
        end = s.rfind("}")
        if start >= 0 and end > start:
            return json.loads(s[start:end + 1])
        raise


def call_openai(cfg, prompt):
    api = (cfg.get("editor") or {}).get("api") or {}
    key_env = api.get("api_key_env", "NEWSRADAR_API_KEY")
    api_key = os.environ.get(key_env, "")
    base = str(api.get("base_url", "")).rstrip("/")
    url = base if base.endswith("/chat/completions") else base + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body = {
        "model": api.get("model", ""),
        "temperature": api.get("temperature", 0.3),
        "max_tokens": api.get("max_tokens", 4096),
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": prompt}],
    }
    r = requests.post(url, headers=headers, json=body, timeout=api.get("timeout", 180))
    r.raise_for_status()
    data = r.json()
    content = data["choices"][0]["message"]["content"]
    return content


def _stamp(cfg, digest, latest, health, mode, reason=""):
    day = _today(digest.get("date"))
    digest.setdefault("date", day.isoformat())
    digest.setdefault("weekday", WEEKDAYS[_today(digest["date"]).weekday()])
    stats = digest.get("stats") if isinstance(digest.get("stats"), dict) else {}
    stats.setdefault("raw", latest.get("total_entries", 0))
    stats.setdefault("picked", sum(len(s.get("items") or []) for s in digest.get("sections", [])
                                   if isinstance(s, dict)))
    stats.setdefault("failed", (health or {}).get("sources_failed", 0))
    stats.setdefault("quality", "A")
    digest["stats"] = stats
    if not digest.get("regions"):
        digest["regions"] = list(dict.fromkeys(
            str(e.get("region")) for e in latest.get("entries", []) if e.get("region")))
    digest.setdefault("generated_at", datetime.now().strftime("%Y-%m-%d %H:%M"))
    digest["mode"] = mode
    if reason:
        digest["fallback_reason"] = reason
    return digest


def run_editor(cfg, log=print, today=None, mechanical=None):
    """Produce data/<ymd>news.json.

    In agent mode without `mechanical=True` this only reports the inputs and
    returns None (the agent writes the file and calls publish).
    """
    d = data_dir(cfg)
    latest = _load_json(d / "latest.json", {})
    watch = _load_json(d / "watch.json", {})
    history = _load_json(d / "history_hits.json", {})
    day = _today(today)
    health_path = d / f"health_{day:%Y%m%d}.json"
    health = _load_json(health_path, {})

    mode = (cfg.get("editor") or {}).get("mode", "agent")
    if mechanical is None:
        mechanical = mode != "api"
    if mechanical:
        digest = _stamp(cfg, mechanical_digest(cfg, latest, health, day), latest, health,
                        "mechanical", "editor.mode=agent (manual/agent mode)")
        path = write_digest(cfg, digest, digest_path(cfg, day.strftime("%Y%m%d")))
        log(f"mechanical digest -> {path}")
        return path

    api = cfg["editor"].get("api") or {}
    retries = int(api.get("max_retries", 1))
    prompt = build_api_prompt(cfg, latest, watch, history, day)
    allowed = traceable_urls(cfg)
    last_errors = []
    for attempt in range(retries + 1):
        try:
            raw = call_openai(cfg, prompt)
            digest = parse_llm_json(raw)
        except Exception as ex:  # noqa: BLE001
            last_errors = [f"API/JSON 错误: {type(ex).__name__}: {ex}"]
            log(f"editor attempt {attempt + 1} failed: {last_errors[0]}")
            continue
        errors, _warnings = validate_digest(digest, cfg, allowed_urls=allowed)
        if not errors:
            digest = _stamp(cfg, digest, latest, health, "api")
            path = write_digest(cfg, digest, digest_path(cfg, day.strftime("%Y%m%d")))
            log(f"api digest -> {path}")
            return path
        last_errors = errors
        log(f"editor attempt {attempt + 1} invalid: {len(errors)} error(s)")
        prompt += "\n\n上一次输出未通过校验，请逐条修正后重新输出完整 JSON：\n- " + "\n- ".join(errors[:20])

    reason = "api failed: " + "; ".join(last_errors[:3])
    digest = _stamp(cfg, mechanical_digest(cfg, latest, health, day), latest, health,
                    "mechanical", reason)
    path = write_digest(cfg, digest, digest_path(cfg, day.strftime("%Y%m%d")))
    log(f"mechanical fallback -> {path} ({reason})")
    return path
