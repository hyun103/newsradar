import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers  # noqa: E402

from newsradar.fetch import (  # noqa: E402
    clean_html, detect_lang, fetch_entries, needs_proxy, parse_feed_content,
)


class TestParse(unittest.TestCase):
    def test_rss2(self):
        entries = parse_feed_content((helpers.FIXTURES / "rss2.xml").read_bytes())
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["title"], "Iran nuclear talks resume in Vienna")
        self.assertIn("utm_source", entries[0]["link"])
        self.assertEqual(entries[0]["summary"], "Negotiators resume talks after a week-long pause.")
        self.assertTrue(entries[0]["published"].startswith("Mon, 07 Dec 2026"))

    def test_atom(self):
        entries = parse_feed_content((helpers.FIXTURES / "atom.xml").read_bytes())
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["link"], "https://example.org/blog/open-model")
        self.assertEqual(entries[0]["published"], "2026-12-07T04:00:00Z")

    def test_rdf(self):
        entries = parse_feed_content((helpers.FIXTURES / "rdf.xml").read_bytes())
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[1]["title"], "Climate model improves monsoon forecast skill")
        self.assertEqual(entries[1]["link"], "https://example.net/journals/climate-model")

    def test_bad_xml_raises(self):
        with self.assertRaises(ET.ParseError):
            parse_feed_content((helpers.FIXTURES / "bad.xml").read_bytes())

    def test_clean_html(self):
        self.assertEqual(clean_html("<p>a &amp; <b>b</b></p>"), "a & b")

    def test_detect_lang(self):
        self.assertEqual(detect_lang("BBC Chinese"), "zh")
        self.assertEqual(detect_lang("Japan Today"), "ja")
        self.assertEqual(detect_lang("Some Paper"), "en")


class TestFetch(unittest.TestCase):
    def test_needs_proxy(self):
        cfg = helpers.make_config(".", proxy={"url": "http://127.0.0.1:8888", "direct_domains": ["direct.example"]})
        self.assertTrue(needs_proxy("https://blocked.example/rss", cfg))
        self.assertFalse(needs_proxy("https://direct.example/rss", cfg))
        self.assertFalse(needs_proxy("http://127.0.0.1:8000/rss", cfg))
        cfg_off = helpers.make_config(".", proxy={"url": "", "direct_domains": []})
        self.assertFalse(needs_proxy("https://blocked.example/rss", cfg_off))

    def test_fetch_entries_and_failures(self):
        with helpers.serve_dir(helpers.FIXTURES) as base:
            feeds = [
                helpers.feed("RSS2", f"{base}/rss2.xml", section="geo"),
                helpers.feed("Atom", f"{base}/atom.xml", section="tech"),
                helpers.feed("RDF", f"{base}/rdf.xml", section="health"),
                helpers.feed("BAD", f"{base}/bad.xml", section="other"),
                helpers.feed("MISSING", f"{base}/missing.xml", section="other"),
            ]
            cfg = helpers.make_config(".", feeds=feeds, http={"timeout": 5, "concurrency": 4})
            entries, failures = fetch_entries(cfg)
        self.assertEqual(len(entries), 6)
        self.assertEqual(len(failures), 2)
        bad_sources = {f["source"] for f in failures}
        self.assertEqual(bad_sources, {"BAD", "MISSING"})
        geo = [e for e in entries if e["section"] == "geo"]
        self.assertEqual(len(geo), 2)
        self.assertEqual(geo[0]["source"], "RSS2")
        self.assertEqual(geo[0]["authority"], 1.0)
        self.assertEqual(geo[0]["region"], "欧洲")


if __name__ == "__main__":
    unittest.main()
