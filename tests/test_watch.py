import sys
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers  # noqa: E402

from newsradar.watch import build_watch, is_hit, parse_time  # noqa: E402


def item(title, summary="", published="", **kw):
    d = {"title": title, "summary": summary, "published": published, "link": "https://x/y",
         "source": "S", "section": "geo", "region": "亚洲", "country": "X"}
    d.update(kw)
    return d


class TestWatch(unittest.TestCase):
    def test_parse_time(self):
        self.assertIsNotNone(parse_time("Mon, 07 Dec 2026 06:00:00 GMT"))
        self.assertIsNotNone(parse_time("2026-12-07T06:00:00Z"))
        self.assertIsNone(parse_time(""))
        self.assertIsNone(parse_time("not a date"))

    def test_keyword_and_exclude(self):
        cfg = helpers.make_config(".", watch={
            "enabled": True, "section": "china", "days": 2,
            "keywords": [r"\bChina\b", r"\bBeijing\b", r"中国"],
            "exclude": [r"\bChina Grove\b", r"chinatown"],
        })
        now = datetime.now(timezone.utc)
        fresh = format_datetime(now - timedelta(hours=3))
        old = format_datetime(now - timedelta(days=10))
        entries = [
            item("China and EU hold trade talks", published=fresh),
            item("Beijing announces new policy", published=fresh),
            item("Trip to Chinatown in San Francisco", published=fresh),
            item("China Grove town council", published=fresh),
            item("中国外交部回应", published=fresh),
            item("China old news item", published=old),
        ]
        out = build_watch(entries, cfg, now=now)
        titles = [e["title"] for e in out["entries"]]
        self.assertEqual(len(titles), 3)
        self.assertIn("China and EU hold trade talks", titles)
        self.assertIn("中国外交部回应", titles)
        self.assertNotIn("Trip to Chinatown in San Francisco", titles)
        self.assertNotIn("China old news item", titles)
        self.assertEqual(out["section"], "china")
        self.assertEqual(out["stats"]["hits"], 3)

    def test_empty_keywords(self):
        cfg = helpers.make_config(".", watch={"enabled": True, "keywords": []})
        out = build_watch([item("China news")], cfg)
        self.assertEqual(out["entries"], [])

    def test_is_hit(self):
        import re
        hit = re.compile(r"\bChina\b", re.I)
        neg = [re.compile(r"chinatown", re.I)]
        self.assertTrue(is_hit({"title": "China trade", "summary": ""}, hit, neg))
        self.assertFalse(is_hit({"title": "Chinatown fair", "summary": "China"}, hit, neg))


if __name__ == "__main__":
    unittest.main()
