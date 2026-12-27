import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers  # noqa: E402

from newsradar.publish import publish_digest, publish_file  # noqa: E402


class TestPublish(unittest.TestCase):
    def test_publish_good_writes_html_txt_and_archive(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td)
            allowed = {"https://example.com/news/iran-talks", "https://example.org/blog/open-model"}
            result = publish_digest(helpers.sample_digest(), cfg, allowed_urls=allowed)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["code"], 0)
            html_path = Path(result["html_path"])
            txt_path = Path(result["txt_path"])
            self.assertTrue(html_path.is_file())
            self.assertTrue(txt_path.is_file())
            self.assertEqual(html_path.name, "20261207newsradar.html")
            self.assertEqual(txt_path.name, "20261207newsradar.txt")
            self.assertTrue((Path(td) / "archive" / "2026-12-07" / "digest.json").is_file())
            self.assertTrue((Path(td) / "archive" / "2026-12-07" / "20261207newsradar.html").is_file())

    def test_publish_bad_does_not_render(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td)
            d = helpers.sample_digest()
            d["sections"][1]["items"][0]["sources"][0]["url"] = "https://fabricated.example/x"
            result = publish_digest(d, cfg, allowed_urls={"https://example.com/news/iran-talks"})
            self.assertFalse(result["ok"])
            self.assertEqual(result["code"], 3)
            self.assertTrue(result["errors"])
            self.assertFalse(list(Path(td).rglob("*.html")))

    def test_publish_file_missing_or_bad_json_code_2(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td)
            r = publish_file(Path(td) / "nope.json", cfg)
            self.assertEqual(r["code"], 2)
            bad = Path(td) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            r = publish_file(bad, cfg)
            self.assertEqual(r["code"], 2)

    def test_publish_file_with_traceable_urls(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td)
            data = Path(td) / "data"
            data.mkdir()
            (data / "latest.json").write_text(json.dumps({"entries": [
                {"link": "https://example.com/news/iran-talks?utm_source=rss"},
                {"link": "https://example.org/blog/open-model"},
            ]}), encoding="utf-8")
            digest = Path(td) / "20261207news.json"
            digest.write_text(json.dumps(helpers.sample_digest(
                geo_url="https://example.com/news/iran-talks?utm_source=rss")), encoding="utf-8")
            r = publish_file(digest, cfg)
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["code"], 0)

    def test_deliver_hook(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td)
            out_file = Path(td) / "delivered.txt"
            cfg["deliver"]["command"] = f'python -c "import sys,os;open(r\'{out_file}\',\'w\').write(os.environ[\'NEWSRADAR_HTML\'])"'
            allowed = {"https://example.com/news/iran-talks", "https://example.org/blog/open-model"}
            r = publish_digest(helpers.sample_digest(), cfg, allowed_urls=allowed)
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["deliver"]["returncode"], 0)
            self.assertTrue(out_file.is_file())
            self.assertIn("20261207newsradar.html", out_file.read_text(encoding="utf-8"))

    def test_no_archive_flag(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td)
            allowed = {"https://example.com/news/iran-talks", "https://example.org/blog/open-model"}
            r = publish_digest(helpers.sample_digest(), cfg, allowed_urls=allowed, archive=False)
            self.assertTrue(r["ok"], r)
            self.assertFalse((Path(td) / "archive").exists())


if __name__ == "__main__":
    unittest.main()
