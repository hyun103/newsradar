import http.server
import json
import sys
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers  # noqa: E402

from newsradar.editor import parse_llm_json, run_editor  # noqa: E402


class _MockLLM(http.server.BaseHTTPRequestHandler):
    """OpenAI-compatible /v1/chat/completions returning a canned digest."""
    digest = None
    calls = 0

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        self.rfile.read(length)
        type(self).calls += 1
        content = json.dumps(type(self).digest, ensure_ascii=False)
        body = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class TestEditor(unittest.TestCase):
    def test_parse_llm_json(self):
        self.assertEqual(parse_llm_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(parse_llm_json('here you go: {"a": 2} thanks'), {"a": 2})

    def test_api_editor_success(self):
        digest = {
            "date": "2026-12-07", "weekday": "周一",
            "stats": {"raw": 1, "picked": 1, "failed": 0, "quality": "A"},
            "sections": [{"key": "geo", "title": "今日地缘焦点", "items": [{
                "title": "伊朗核谈重启", "body": "谈判在**维也纳**重启。", "type": "事实", "confidence": "高",
                "highlight": "双方都有时间压力。",
                "sources": [{"name": "Example", "url": "https://example.com/a"}],
            }]}],
        }
        _MockLLM.digest = digest
        _MockLLM.calls = 0
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MockLLM)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with TemporaryDirectory() as td:
                cfg = helpers.make_config(td, editor={"mode": "api", "api": {
                    "base_url": f"http://127.0.0.1:{srv.server_address[1]}/v1",
                    "api_key_env": "NEWSRADAR_TEST_KEY", "model": "mock", "timeout": 5, "max_retries": 1}})
                data = Path(td) / "data"
                data.mkdir()
                (data / "latest.json").write_text(json.dumps({
                    "fetched_at": "2026-12-07 07:00", "total_entries": 3, "entries": [
                        {"title": "Iran talks resume in Vienna", "link": "https://example.com/a",
                         "source": "Example", "section": "geo", "region": "中东", "summary": "Talks."}]}),
                    encoding="utf-8")
                (data / "health_20261207.json").write_text('{"sources_failed": 0}', encoding="utf-8")
                path = run_editor(cfg, today=None, log=lambda *a: None)
                out = json.loads(Path(path).read_text(encoding="utf-8"))
                self.assertEqual(out["mode"], "api")
                self.assertEqual(out["sections"][0]["items"][0]["title"], "伊朗核谈重启")
                self.assertEqual(_MockLLM.calls, 1)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
