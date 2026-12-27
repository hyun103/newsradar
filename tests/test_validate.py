import copy
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers  # noqa: E402

from newsradar.validate import traceable_urls, validate_digest  # noqa: E402


class TestValidate(unittest.TestCase):
    def setUp(self):
        self.cfg = helpers.make_config(".")
        self.allowed = {"https://example.com/news/iran-talks", "https://example.org/blog/open-model",
                        "https://example.com/news/iran-talks?utm_source=rss"}

    def test_good_digest_passes(self):
        errors, warnings = validate_digest(helpers.sample_digest(), self.cfg, allowed_urls=self.allowed)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_unknown_section(self):
        d = helpers.sample_digest()
        d["sections"][0]["key"] = "nope"
        errors, _ = validate_digest(d, self.cfg, allowed_urls=self.allowed)
        self.assertTrue(any("未知板块 key" in e for e in errors))

    def test_missing_type_and_confidence(self):
        d = helpers.sample_digest()
        d["sections"][1]["items"][0]["type"] = "other"
        del d["sections"][1]["items"][0]["confidence"]
        errors, _ = validate_digest(d, self.cfg, allowed_urls=self.allowed)
        self.assertTrue(any("type" in e for e in errors))
        self.assertTrue(any("confidence" in e for e in errors))

    def test_title_bold_and_body_kanidian(self):
        d = helpers.sample_digest()
        d["sections"][0]["items"][0]["title"] = "伊朗**核谈**重启"
        d["sections"][0]["items"][0]["body"] = "谈判重启。看点：双方都有压力。"
        errors, _ = validate_digest(d, self.cfg, allowed_urls=self.allowed)
        self.assertTrue(any("title 中不能出现" in e for e in errors))
        self.assertTrue(any("body 中不要写" in e for e in errors))

    def test_unverified_url(self):
        d = helpers.sample_digest()
        d["sections"][1]["items"][0]["sources"][0]["url"] = "https://made-up.example/x"
        errors, _ = validate_digest(d, self.cfg, allowed_urls=self.allowed)
        self.assertTrue(any("无法溯源" in e for e in errors))

    def test_same_url_two_titles(self):
        d = helpers.sample_digest()
        d["sections"][1]["items"][0]["sources"][0]["url"] = d["sections"][0]["items"][0]["sources"][0]["url"]
        errors, _ = validate_digest(d, self.cfg, allowed_urls=self.allowed)
        self.assertTrue(any("URL 已被另一条" in e for e in errors))

    def test_url_without_scheme(self):
        d = helpers.sample_digest()
        d["sections"][1]["items"][0]["sources"][0]["url"] = "javascript:alert(1)"
        errors, _ = validate_digest(d, self.cfg, allowed_urls=self.allowed)
        self.assertTrue(any("不是 http(s)" in e for e in errors))

    def test_prices(self):
        d = helpers.sample_digest()
        d["sections"][0]["prices"] = [
            {"name": "Brent", "value": "91.63", "unit": "美元/桶", "change": "-1.41%", "dir": "down",
             "note": "12月4日收盘"},
            {"name": "Missing value"},
            {"name": "WTI", "value": "83.15", "change": "abc", "dir": "sideways"},
        ]
        errors, warnings = validate_digest(d, self.cfg, allowed_urls=self.allowed)
        self.assertTrue(any("缺 name/value" in e for e in errors))
        self.assertTrue(any("dir 必须是" in e for e in errors))
        self.assertTrue(any("change 格式" in w for w in warnings))
        self.assertTrue(any("缺 note" in w for w in warnings))

    def test_empty_sections(self):
        errors, _ = validate_digest({"date": "2026-12-07", "sections": []}, self.cfg, allowed_urls=self.allowed)
        self.assertTrue(any("sections 不能为空" in e for e in errors))

    def test_not_object(self):
        errors, _ = validate_digest(["x"], self.cfg, allowed_urls=self.allowed)
        self.assertTrue(errors)

    def test_traceable_urls(self):
        with TemporaryDirectory() as td:
            cfg = helpers.make_config(td)
            data = Path(td) / "data"
            data.mkdir()
            (data / "latest.json").write_text('{"entries":[{"link":"https://a.com/1?utm_source=x"}]}', encoding="utf-8")
            (data / "watch.json").write_text('{"entries":[{"link":"https://b.com/2"}]}', encoding="utf-8")
            (data / "history_hits.json").write_text(
                '{"queries":[{"matches":[{"url":"https://c.com/3"}]}]}', encoding="utf-8")
            urls = traceable_urls(cfg)
            self.assertIn("https://a.com/1?utm_source=x", urls)
            self.assertIn("https://a.com/1", urls)   # canonical form too
            self.assertIn("https://b.com/2", urls)
            self.assertIn("https://c.com/3", urls)


if __name__ == "__main__":
    unittest.main()
