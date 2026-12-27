"""Configuration loading, defaults and small path helpers."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

DEFAULT_SECTIONS = [
    {"key": "geo", "name": "今日地缘焦点", "nav": "地缘焦点", "emoji": "🌍",
     "color": "#ff6b35", "paper_color": "#9c2b1b", "numbered": True},
    {"key": "china", "name": "外媒看中国", "nav": "外媒看中国", "emoji": "🌐",
     "color": "#54a8ff", "paper_color": "#1c3f6e"},
    {"key": "comm", "name": "大宗商品动态", "nav": "大宗商品", "emoji": "🛢️",
     "color": "#f6bc4d", "paper_color": "#8a6414"},
    {"key": "tech", "name": "科技圈值得关注的事", "nav": "科技", "emoji": "🔬",
     "color": "#45d6b0", "paper_color": "#155e52"},
    {"key": "clim", "name": "气候环境动态", "nav": "气候", "emoji": "🌡️",
     "color": "#85cc74", "paper_color": "#4a6b28"},
    {"key": "health", "name": "疫情/健康动态", "nav": "健康", "emoji": "🦠",
     "color": "#a78bfa", "paper_color": "#6b3a63"},
    {"key": "other", "name": "其他值得注意的条目", "nav": "其他", "emoji": "📍",
     "color": "#a78bfa", "paper_color": "#6b4a2f"},
]

DEFAULTS = {
    "branding": {
        "title": "新闻雷达 · 每日简报",
        "subtitle": "NewsRadar Daily Brief",
        "doc_title": "新闻雷达资讯",
        "tagline": "本刊由 NewsRadar 自动生成，事实以原始来源为准",
    },
    "paths": {"data_dir": "data", "archive_dir": "archive"},
    "http": {
        "timeout": 15,
        "concurrency": 12,
        "verify_tls": True,
        "user_agent": "Mozilla/5.0 (compatible; NewsRadar/1.0)",
    },
    "proxy": {"url": "", "direct_domains": []},
    "sections": DEFAULT_SECTIONS,
    "feeds": [],
    "scoring": {
        "keywords": [],
        "default_authority": 0.5,
        "deep_dive_bonus": 10,
        "section_bonus": {},
        "long_title": {"min_chars": 80, "factor": 1.1},
        "age_decay": [
            {"older_than_days": 30, "factor": 0.15},
            {"older_than_days": 7, "factor": 0.40},
            {"older_than_days": 3, "factor": 0.75},
        ],
    },
    "diversity": {
        "top_n": 80,
        "max_per_source": 5,
        "region_floor": {"enabled": True, "section": "geo", "min_per_region": 3},
    },
    "dedup": {"simhash": False, "simhash_max_distance": 3},
    "deep_dive": {"enabled": True, "top_n": 10, "max_chars": 2000},
    "watch": {
        "enabled": False,
        "section": "china",
        "days": 2,
        "keywords": [],
        "exclude": [],
        "max_items": 60,
    },
    "history": {"enabled": True, "days": 30, "top": 2, "min_score": 0.14},
    "editor": {
        "mode": "agent",
        "api": {
            "base_url": "https://api.openai.com/v1",
            "api_key_env": "NEWSRADAR_API_KEY",
            "model": "gpt-4o-mini",
            "temperature": 0.3,
            "max_tokens": 4096,
            "timeout": 180,
            "max_retries": 1,
        },
    },
    "render": {
        "theme": "paper",
        "output_html": "{ymd}newsradar.html",
        "output_txt": "{ymd}newsradar.txt",
        "output_json": "{ymd}news.json",
        "max_prices": 6,
    },
    "publish": {"archive": True, "note_max_chars": 120},
    "deliver": {"command": ""},
}


def _deep_merge(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def find_config_path(explicit=None, cwd=None):
    """Locate config.json: explicit arg > $NEWSRADAR_CONFIG > ./config.json."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("NEWSRADAR_CONFIG")
    if env:
        return Path(env).expanduser().resolve()
    return (Path(cwd) if cwd else Path.cwd()) / "config.json"


def load_config(path=None, cwd=None):
    """Load a JSON config merged over DEFAULTS; attach _path and _root."""
    cfg_path = find_config_path(path, cwd=cwd)
    if not cfg_path.is_file():
        raise FileNotFoundError(
            f"config not found: {cfg_path} (run `python -m newsradar init` first)")
    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg = _deep_merge(DEFAULTS, raw)
    cfg["_path"] = str(cfg_path)
    cfg["_root"] = str(cfg_path.parent)
    # allow env override of the proxy url (handy in CI / containers)
    env_proxy = os.environ.get("NEWSRADAR_PROXY")
    if env_proxy:
        cfg["proxy"]["url"] = env_proxy
    return cfg


def root_dir(cfg) -> Path:
    return Path(cfg.get("_root") or ".")


def data_dir(cfg) -> Path:
    p = Path(cfg["paths"]["data_dir"])
    return p if p.is_absolute() else root_dir(cfg) / p


def archive_dir(cfg) -> Path:
    p = Path(cfg["paths"]["archive_dir"])
    return p if p.is_absolute() else root_dir(cfg) / p


def sections(cfg):
    """Ordered list of section dicts with defaults filled in."""
    out = []
    for s in cfg.get("sections") or DEFAULT_SECTIONS:
        item = dict(s)
        item.setdefault("name", item["key"])
        item.setdefault("nav", item["name"])
        item.setdefault("emoji", "")
        item.setdefault("color", "#888888")
        item.setdefault("paper_color", item["color"])
        item.setdefault("numbered", False)
        out.append(item)
    return out


def section_keys(cfg):
    return [s["key"] for s in sections(cfg)]


def section_map(cfg):
    return {s["key"]: s for s in sections(cfg)}


def enabled_feeds(cfg):
    return [f for f in cfg.get("feeds", []) if f.get("enabled", True) and f.get("url")]
