import json
import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers  # noqa: E402

from newsradar.history import run_history, search, tokenize  # noqa: E402


def digest(date_str, items, section="geo"):
    return {"date": date_str, "sections": [{"key": section, "items": items}]}


class TestHistory(unittest.TestCase):
    def test_tokenize(self):
        toks = tokenize("俄军夜袭 Kyiv 2026")
        self.assertIn("俄军", toks)
        self.assertIn("军夜", toks)
        self.assertIn("kyiv", toks)
        self.assertNotIn("2026", toks)

    def test_recall_excludes_today_and_window(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td, history={"enabled": True, "days": 30, "top": 2, "min_score": 0.05})
            data = Path(td) / "data"
            data.mkdir()
            old_item = {"title": "Sarov nuclear center blast kills five", "body": "The Sarov nuclear center exploded, five dead.",
                        "highlight": "", "sources": [{"name": "Wire", "url": "https://example.com/sarov"}]}
            today_item = {"title": "Sarov nuclear center blast update", "body": "Today update on Sarov.", "sources": []}
            (data / "20261205news.json").write_text(json.dumps(digest("2026-12-05", [old_item])), encoding="utf-8")
            (data / "20261001news.json").write_text(json.dumps(digest("2026-10-01", [old_item])), encoding="utf-8")
            (data / "20261206news.json").write_text(json.dumps(digest("2026-12-06", [today_item])), encoding="utf-8")
            result, path = run_history(cfg, today=date(2026, 12, 6), queries=["sarov nuclear blast"])
            self.assertTrue(path.is_file())
            self.assertEqual(result["corpus_digests"], 1)
            matches = result["queries"][0]["matches"]
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]["date"], "2026-12-05")
            self.assertEqual(matches[0]["url"], "https://example.com/sarov")
            for k in ("date", "title", "snippet", "url", "score"):
                self.assertIn(k, matches[0])

    def test_unrelated_query_no_hits(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td, history={"enabled": True, "days": 30, "top": 2, "min_score": 0.2})
            data = Path(td) / "data"
            data.mkdir()
            it = {"title": "Sarov nuclear center blast kills five", "body": "Five dead in explosion.", "sources": []}
            (data / "20261205news.json").write_text(json.dumps(digest("2026-12-05", [it])), encoding="utf-8")
            result, _ = run_history(cfg, today=date(2026, 12, 6), queries=["football world cup final"])
            self.assertEqual(result["queries_with_hits"], 0)
            self.assertEqual(result["queries"], [])

    def test_default_queries_from_latest_and_watch(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td, history={"enabled": True, "days": 30, "top": 2, "min_score": 0.05})
            data = Path(td) / "data"
            data.mkdir()
            it = {"title": "Sarov nuclear center blast kills five", "body": "Five dead.", "sources": []}
            (data / "20261205news.json").write_text(json.dumps(digest("2026-12-05", [it])), encoding="utf-8")
            (data / "latest.json").write_text(json.dumps({"entries": [
                {"title": "Sarov nuclear center explosion", "summary": "blast"}]}), encoding="utf-8")
            (data / "watch.json").write_text(json.dumps({"entries": [
                {"title": "Sarov nuclear center blast", "summary": ""}]}), encoding="utf-8")
            result, _ = run_history(cfg, today=date(2026, 12, 6))
            self.assertEqual(result["queries_total"], 2)
            self.assertEqual(result["queries_with_hits"], 2)
            self.assertEqual(result["queries"][0]["query"], "Sarov nuclear center explosion")

    def test_no_corpus_warns_but_ok(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td)
            result, _ = run_history(cfg, today=date(2026, 12, 6), queries=["anything"])
            self.assertEqual(result["corpus_digests"], 0)
            self.assertEqual(result["queries"], [])


if __name__ == "__main__":
    unittest.main()
