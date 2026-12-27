import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers  # noqa: E402

from newsradar.render import normalize_payload, render_html, render_txt  # noqa: E402


class TestRender(unittest.TestCase):
    def setUp(self):
        self.cfg = helpers.make_config(".")

    def test_single_file_html(self):
        payload, warnings = normalize_payload(helpers.sample_digest(), self.cfg)
        self.assertEqual(warnings, [])
        html_text = render_html(payload, self.cfg, "paper")
        self.assertTrue(html_text.startswith("<!doctype html>"))
        self.assertIn("伊朗核谈在维也纳重启", html_text)
        self.assertIn("今日地缘焦点", html_text)
        self.assertIn("背景：11月28日", html_text)
        self.assertIn("看点", html_text)
        # fully self-contained: no external scripts/styles/images; only article links
        self.assertEqual(re.findall(r'src\s*=\s*["\']https?://', html_text), [])
        self.assertNotIn("<link rel=\"stylesheet\"", html_text)
        self.assertNotIn("<script src=", html_text)
        self.assertIn("--bg:#efe6d3", html_text)  # paper theme variables

    def test_dark_theme(self):
        payload, _ = normalize_payload(helpers.sample_digest(), self.cfg)
        html_text = render_html(payload, self.cfg, "dark")
        self.assertIn("--bg:#0c0f14", html_text)
        self.assertIn("🌍", html_text)

    def test_sections_driven_by_config(self):
        cfg = helpers.make_config(".", sections=[
            {"key": "tech", "name": "Tech Only", "nav": "Tech", "emoji": "💡", "color": "#123456", "paper_color": "#654321"},
            {"key": "other", "name": "Other", "nav": "Other", "emoji": "📍", "color": "#111", "paper_color": "#222"},
        ])
        d = helpers.sample_digest()
        for sec in d["sections"]:
            sec.pop("title", None)   # let config section names show through
        payload, warnings = normalize_payload(d, cfg)
        self.assertTrue(any("未知板块 key geo" in w for w in warnings))
        keys = [s["key"] for s in payload["sections"]]
        self.assertEqual(keys[0], "tech")
        self.assertIn("other", keys)
        html_text = render_html(payload, cfg, "paper")
        self.assertIn("Tech Only", html_text)
        self.assertNotIn("今日地缘焦点", html_text)

    def test_price_cards_and_dirs(self):
        d = helpers.sample_digest()
        d["sections"][0]["prices"] = [
            {"name": "Brent", "value": "91.63", "unit": "美元/桶", "change": "-1.41%", "note": "12月4日收盘"},
            {"name": "Gold", "value": "3797", "unit": "美元/盎司", "change": "+1.69%", "dir": "up", "note": "收盘"},
        ]
        payload, _ = normalize_payload(d, self.cfg)
        prices = payload["sections"][0]["prices"]
        self.assertEqual(prices[0]["dir"], "down")
        html_text = render_html(payload, self.cfg, "paper")
        self.assertIn("Brent", html_text)
        self.assertIn("pc down", html_text)

    def test_txt(self):
        payload, _ = normalize_payload(helpers.sample_digest(), self.cfg)
        txt = render_txt(payload, self.cfg)
        self.assertIn("伊朗核谈在维也纳重启", txt)
        self.assertIn("**看点**", txt)
        self.assertIn("※ 背景：", txt)

    def test_missing_type_gets_warning_and_default(self):
        d = helpers.sample_digest()
        del d["sections"][0]["items"][0]["type"]
        payload, warnings = normalize_payload(d, self.cfg)
        self.assertTrue(any("type" in w for w in warnings))
        self.assertEqual(payload["sections"][0]["items"][0]["type"], "事实")

    def test_empty_sections_raises(self):
        with self.assertRaises(ValueError):
            normalize_payload({"date": "2026-12-07", "sections": []}, self.cfg)


if __name__ == "__main__":
    unittest.main()
