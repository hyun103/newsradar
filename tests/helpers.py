"""Shared helpers for the stdlib unittest suite."""
import contextlib
import functools
import http.server
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from newsradar.config import _deep_merge  # noqa: E402


def base_config(feeds=None, **overrides):
    """Preset world-news config as a plain dict (no file needed)."""
    base = json.loads((ROOT / "presets" / "world-news.json").read_text(encoding="utf-8"))
    base["feeds"] = feeds if feeds is not None else []
    base["editor"]["mode"] = "agent"
    return _deep_merge(base, overrides)


def make_config(tmp, feeds=None, **overrides):
    """Config dict rooted at `tmp` (so data/archive land in the temp dir)."""
    cfg = base_config(feeds=feeds, **overrides)
    cfg["_root"] = str(tmp)
    cfg["_path"] = str(Path(tmp) / "config.json")
    return cfg


def write_config(tmp, cfg):
    path = Path(tmp) / "config.json"
    clean = {k: v for k, v in cfg.items() if not k.startswith("_")}
    path.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def feed(name, url, section="geo", region="欧洲", country="测试", authority=1.0, **kw):
    d = {"name": name, "url": url, "section": section, "region": region,
         "country": country, "authority": authority, "enabled": True}
    d.update(kw)
    return d


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # silence test output
        pass


@contextlib.contextmanager
def serve_dir(directory):
    handler = functools.partial(_QuietHandler, directory=str(directory))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally:
        srv.shutdown()
        srv.server_close()


def sample_digest(date="2026-12-07", geo_url="https://example.com/news/iran-talks",
                  tech_url="https://example.org/blog/open-model"):
    return {
        "date": date,
        "weekday": "周一",
        "stats": {"raw": 120, "picked": 2, "failed": 0, "quality": "A"},
        "regions": ["欧洲"],
        "generated_at": "2026-12-07 07:00",
        "sections": [
            {
                "key": "geo", "title": "今日地缘焦点",
                "items": [{
                    "title": "伊朗核谈在维也纳重启",
                    "body": "谈判在**暂停一周**后重启，双方代表团均已到场。",
                    "type": "事实", "confidence": "高",
                    "highlight": "双方都想在年底前拿出框架。",
                    "note": "※ 背景：11月28日曾报道双方接近达成程序性安排。",
                    "sources": [{"name": "Example News", "url": geo_url}],
                }],
            },
            {
                "key": "tech", "title": "科技圈值得关注的事",
                "items": [{
                    "title": "开源模型发布新许可证",
                    "body": "实验室公开模型权重与评测基准。",
                    "type": "事实", "confidence": "中",
                    "sources": [{"name": "Example Org", "url": tech_url}],
                }],
            },
        ],
    }
