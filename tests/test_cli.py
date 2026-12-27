import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers  # noqa: E402

ROOT = helpers.ROOT


def run_cli(*args, cwd=None):
    r = subprocess.run([sys.executable, "-m", "newsradar", *args], cwd=str(cwd or ROOT),
                       capture_output=True, encoding="utf-8", errors="replace", timeout=120)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


class TestCli(unittest.TestCase):
    def test_version_and_init(self):
        rc, out = run_cli("--version")
        self.assertEqual(rc, 0, out)
        self.assertIn("newsradar", out)
        with TemporaryDirectory() as td:
            rc, out = run_cli("init", "--dir", td)
            self.assertEqual(rc, 0, out)
            cfg = Path(td) / "config.json"
            self.assertTrue(cfg.is_file())
            data = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertIn("sections", data)
            self.assertIn("feeds", data)
            # second init without --force refuses
            rc, out = run_cli("init", "--dir", td)
            self.assertNotEqual(rc, 0)

    def test_end_to_end_mechanical_run(self):
        with TemporaryDirectory() as td, helpers.serve_dir(helpers.FIXTURES) as base:
            feeds = [
                helpers.feed("RSS2", f"{base}/rss2.xml", section="geo", region="中东", country="测试"),
                helpers.feed("Atom", f"{base}/atom.xml", section="tech", region="亚洲", country="测试"),
                helpers.feed("RDF", f"{base}/rdf.xml", section="health", region="全球", country="测试"),
                helpers.feed("BAD", f"{base}/bad.xml", section="other"),
            ]
            cfg = helpers.base_config(feeds=feeds, history={"enabled": False})
            cfg["watch"]["keywords"] = [r"Iran"]   # watch hits the RSS2 fixture item
            cfg["watch"]["days"] = 36500
            cfg["deep_dive"]["enabled"] = False
            cfg_path = helpers.write_config(td, cfg)
            rc, out = run_cli("-c", str(cfg_path), "run", "--today", "2026-12-07", "--mechanical")
            self.assertEqual(rc, 0, out)
            data = Path(td) / "data"
            self.assertTrue((data / "20261207newsradar.html").is_file(), out)
            digest = json.loads((data / "20261207news.json").read_text(encoding="utf-8"))
            self.assertEqual(digest["mode"], "mechanical")
            keys = [s["key"] for s in digest["sections"]]
            self.assertIn("geo", keys)
            self.assertIn("tech", keys)
            self.assertIn("health", keys)
            health = json.loads((data / "health_20261207.json").read_text(encoding="utf-8"))
            self.assertEqual(health["sources_failed"], 1)
            watch = json.loads((data / "watch.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(watch["stats"]["hits"], 1)
            html = next(data.glob("*.html")).read_text(encoding="utf-8")
            self.assertIn("新闻雷达", html)
            self.assertTrue((Path(td) / "archive" / "2026-12-07" / "digest.json").is_file())

    def test_validate_and_render_cli(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td, sections=None)
            cfg_path = helpers.write_config(td, cfg)
            data = Path(td) / "data"
            data.mkdir()
            (data / "latest.json").write_text(json.dumps({"entries": [
                {"link": "https://example.com/news/iran-talks"},
                {"link": "https://example.org/blog/open-model"},
            ]}), encoding="utf-8")
            digest = Path(td) / "d.json"
            digest.write_text(json.dumps(helpers.sample_digest(), ensure_ascii=False), encoding="utf-8")
            rc, out = run_cli("-c", str(cfg_path), "validate", str(digest))
            self.assertEqual(rc, 0, out)
            rc, out = run_cli("-c", str(cfg_path), "render", str(digest), "--check")
            self.assertEqual(rc, 0, out)
            rc, out = run_cli("-c", str(cfg_path), "render", str(digest), "--theme", "dark")
            self.assertEqual(rc, 0, out)
            self.assertTrue(list(data.glob("*.html")))
            # bad digest -> exit 3
            bad = helpers.sample_digest()
            bad["sections"][0]["items"][0]["type"] = "wrong"
            bad_path = Path(td) / "bad.json"
            bad_path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
            rc, out = run_cli("-c", str(cfg_path), "validate", str(bad_path))
            self.assertEqual(rc, 3, out)
            rc, out = run_cli("-c", str(cfg_path), "publish", str(bad_path))
            self.assertEqual(rc, 3, out)

    def test_history_cli(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td, history={"enabled": True, "days": 30, "top": 2, "min_score": 0.05})
            cfg_path = helpers.write_config(td, cfg)
            data = Path(td) / "data"
            data.mkdir()
            it = {"title": "Sarov nuclear center blast kills five", "body": "Five dead.", "sources": []}
            (data / "20261205news.json").write_text(json.dumps(
                {"date": "2026-12-05", "sections": [{"key": "geo", "items": [it]}]}), encoding="utf-8")
            rc, out = run_cli("-c", str(cfg_path), "history", "--today", "2026-12-06",
                              "--query", "sarov nuclear blast")
            self.assertEqual(rc, 0, out)
            self.assertIn("2026-12-05", out)
            self.assertIn("Sarov nuclear center blast kills five", out)

    def test_editor_api_fallback_when_key_missing(self):
        # base_url points at a closed port -> API call fails -> mechanical fallback, never crash
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td, history={"enabled": False},
                                      editor={"mode": "api", "api": {"base_url": "http://127.0.0.1:9/v1",
                                                                     "timeout": 2, "max_retries": 0}})
            cfg_path = helpers.write_config(td, cfg)
            data = Path(td) / "data"
            data.mkdir()
            (data / "latest.json").write_text(json.dumps({
                "fetched_at": "2026-12-07 07:00", "total_entries": 5, "entries": [
                    {"title": "Iran nuclear talks resume", "link": "https://example.com/a",
                     "source": "S", "section": "geo", "region": "中东", "summary": "Talks resume.", "_score": 3.0},
                ]}), encoding="utf-8")
            (data / "health_20261207.json").write_text(json.dumps({"sources_failed": 0}), encoding="utf-8")
            rc, out = run_cli("-c", str(cfg_path), "editor", "--today", "2026-12-07")
            self.assertEqual(rc, 0, out)
            digest = json.loads((data / "20261207news.json").read_text(encoding="utf-8"))
            self.assertEqual(digest["mode"], "mechanical")
            self.assertIn("api failed", digest["fallback_reason"])
            self.assertEqual(digest["sections"][0]["items"][0]["title"], "Iran nuclear talks resume")


if __name__ == "__main__":
    unittest.main()
