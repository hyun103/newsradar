import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers  # noqa: E402

from newsradar.rank import (  # noqa: E402
    canon_url, dedup_simhash, dedup_title, dedup_url, hamming, rank_entries,
    score_entries, select_top, simhash,
)


def entry(title, source="S", link="", section="geo", region="欧洲", authority=1.0, **kw):
    d = {"title": title, "source": source, "link": link, "section": section,
         "region": region, "authority": authority, "summary": "", "published": ""}
    d.update(kw)
    return d


class TestRank(unittest.TestCase):
    def test_canon_url(self):
        a = canon_url("https://Example.com/Path/?utm_source=x&b=2&a=1#frag")
        self.assertEqual(a, "https://example.com/Path?a=1&b=2")
        self.assertEqual(canon_url(""), "")
        self.assertEqual(canon_url("not a url"), "not a url")

    def test_scoring(self):
        cfg = helpers.make_config(".", scoring={
            "keywords": ["iran", "oil"], "default_authority": 0.5,
            "section_bonus": {"health": 3}, "age_decay": [],
        })
        es = [
            entry("Iran oil talks", authority=1.0),
            entry("Iran oil talks", authority=0.5),
            entry("Outbreak report", section="health", authority=1.0),
            entry("Nothing here", authority=2.0),
        ]
        score_entries(es, cfg)
        self.assertEqual(es[0]["_score"], 2.0)
        self.assertEqual(es[1]["_score"], 1.0)
        self.assertEqual(es[2]["_score"], 3.0)
        self.assertEqual(es[3]["_score"], 0.0)

    def test_age_decay(self):
        cfg = helpers.make_config(".", scoring={
            "keywords": ["x"], "default_authority": 1.0, "age_decay": [
                {"older_than_days": 30, "factor": 0.15},
                {"older_than_days": 7, "factor": 0.40},
                {"older_than_days": 3, "factor": 0.75},
            ]})
        from email.utils import format_datetime
        from datetime import datetime, timedelta, timezone
        old = format_datetime(datetime.now(timezone.utc) - timedelta(days=40))
        recent = format_datetime(datetime.now(timezone.utc) - timedelta(hours=2))
        es = [entry("x old", published=old), entry("x new", published=recent)]
        score_entries(es, cfg)
        self.assertAlmostEqual(es[0]["_score"], 0.15, delta=0.06)   # 1 * 1 kw * 0.15 (rounded to 1 decimal)
        self.assertEqual(es[1]["_score"], 1.0)

    def test_dedup_url_and_title(self):
        es = [
            entry("Same story", link="https://a.com/x?utm_source=1", _score=5),
            entry("Same story", link="https://a.com/x", _score=3),
            entry("Another story!", link="https://b.com/y", _score=2),
        ]
        kept, removed = dedup_url(es)
        self.assertEqual(removed, 1)
        self.assertEqual(len(kept), 2)
        kept2, removed2 = dedup_title(kept + [entry("another story", link="https://c.com/z", _score=1)])
        self.assertEqual(removed2, 1)
        self.assertEqual(len(kept2), 2)

    def test_simhash(self):
        a = simhash("Russian forces strike Kyiv power grid overnight")
        b = simhash("Russian forces strike Kyiv power grid overnight")
        c = simhash("Stock market closes higher on tech earnings")
        self.assertEqual(hamming(a, b), 0)
        self.assertGreater(hamming(a, c), 10)
        kept, detail = dedup_simhash([
            entry("Russian forces strike Kyiv power grid overnight", _score=3),
            entry("Russian forces strike Kyiv power grid overnight", _score=2),
        ], max_distance=3)
        self.assertEqual(len(kept), 1)
        self.assertEqual(len(detail), 1)

    def test_select_top_caps_and_floor(self):
        cfg = helpers.make_config(".", diversity={
            "top_n": 6, "max_per_source": 2,
            "region_floor": {"enabled": True, "section": "geo", "min_per_region": 1},
        })
        es = (
            [entry(f"AF {i}", source="Big", region="非洲", _score=100 - i) for i in range(3)]
            + [entry(f"EU {i}", source="Big", region="欧洲", _score=90 - i) for i in range(3)]
            + [entry(f"EN {i}", source="Other", region="亚洲", _score=10 - i) for i in range(2)]
        )
        top = select_top(es, cfg)
        self.assertLessEqual(len(top), 6)
        sources = [e["source"] for e in top]
        self.assertLessEqual(sources.count("Big"), 2)
        # Africa floor keeps at least one African item despite cap pressure
        self.assertTrue(any(e["region"] == "非洲" for e in top))

    def test_rank_entries_pipeline(self):
        cfg = helpers.make_config(".", feeds=[], scoring={"keywords": ["iran"], "default_authority": 1.0, "age_decay": []},
                                  deep_dive={"enabled": False}, diversity={"top_n": 10, "max_per_source": 5,
                                  "region_floor": {"enabled": False}})
        es = [
            entry("Iran A", link="https://x.com/1?utm_source=a"),
            entry("Iran A dup", link="https://x.com/1"),
            entry("Iran B", link="https://x.com/2"),
        ]
        out = rank_entries(es, cfg)
        self.assertEqual(out["stats"]["entries_raw"], 3)
        self.assertEqual(out["stats"]["url_dup_removed"], 1)
        self.assertEqual(out["stats"]["top"], 2)


if __name__ == "__main__":
    unittest.main()
