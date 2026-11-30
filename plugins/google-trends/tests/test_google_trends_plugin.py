"""Tests for the Google Trends plugin: its server's tools, its key handling and its manifest.

Run: python3 -m unittest discover -s plugins/google-trends/tests
No test reaches SerpApi: the tools are given a sender, and the sender a fake opener.
"""

import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("trends_mcp", PLUGIN / "trends_mcp.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)
KEY = "k3y-that-must-not-leak"


class Recorder:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, url, params):
        self.calls.append((url, params))
        return self.answer


def call(name, arguments, send):
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    return server.handle(message, send)["result"]


def with_key(run):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "key"
        path.write_text(KEY + "\n")
        saved = os.environ.get("SERPAPI_API_KEY_FILE")
        os.environ["SERPAPI_API_KEY_FILE"] = str(path)
        try:
            return run()
        finally:
            if saved is None:
                del os.environ["SERPAPI_API_KEY_FILE"]
            else:
                os.environ["SERPAPI_API_KEY_FILE"] = saved


class Tools(unittest.TestCase):
    def test_interest_over_time_compares_terms_in_one_call(self):
        send = Recorder({"interest_over_time": {
            "timeline_data": [{"date": "Nov 1 – 7, 2026", "values": [
                {"query": "claude code", "value": "100", "extracted_value": 100},
                {"query": "codex", "value": "<1", "extracted_value": 0}]}],
            "averages": [{"query": "claude code", "value": 80}, {"query": "codex", "value": 1}]}})
        result = call("interest_over_time", {"queries": ["claude code", " codex "], "geo": "US"}, send)
        url, params = send.calls[0]
        self.assertEqual(url, server.SEARCH)
        self.assertEqual(params, {"engine": "google_trends", "data_type": "TIMESERIES",
                                  "q": "claude code,codex", "date": "today 12-m", "geo": "US"})
        data = json.loads(result["content"][0]["text"])
        self.assertEqual(data["result"]["points"], [{"date": "Nov 1 – 7, 2026", "claude code": 100, "codex": 0}])
        self.assertEqual(data["result"]["averages"], {"claude code": 80, "codex": 1})

    def test_related_queries_gives_rising_and_top(self):
        send = Recorder({"related_queries": {"rising": [{"query": "a", "value": "Breakout", "link": "x"}],
                                              "top": [{"query": "b", "value": "100"}]}})
        data = json.loads(call("related_queries", {"query": "libraos"}, send)["content"][0]["text"])
        self.assertEqual(data["result"], {"rising": [{"query": "a", "value": "Breakout"}],
                                          "top": [{"query": "b", "value": "100"}]})
        self.assertEqual(send.calls[0][1]["data_type"], "RELATED_QUERIES")

    def test_region_uses_the_single_term_map_for_one_term(self):
        send = Recorder({"interest_by_region": [{"geo": "US", "location": "United States", "extracted_value": 7}]})
        call("interest_by_region", {"queries": ["a"]}, send)
        call("interest_by_region", {"queries": ["a", "b"]}, send)
        self.assertEqual([params["data_type"] for _, params in send.calls], ["GEO_MAP_0", "GEO_MAP"])

    def test_bad_terms_cost_no_search(self):
        send = Recorder({})
        for arguments in ({"queries": []}, {"queries": list("abcdef")}, {"queries": ["a,b"]}):
            self.assertTrue(call("interest_over_time", arguments, send)["isError"], arguments)
        self.assertTrue(call("related_queries", {"query": "a,b"}, send)["isError"])
        self.assertTrue(call("delete_everything", {}, send)["isError"])
        self.assertEqual(send.calls, [])

    def test_searches_left_asks_the_account_and_not_a_search(self):
        send = Recorder({"total_searches_left": 240, "plan_name": "Free Plan", "api_key": KEY, "account_email": "x"})
        text = call("searches_left", {}, send)["content"][0]["text"]
        self.assertEqual(send.calls, [(server.ACCOUNT, {})])
        self.assertEqual(json.loads(text)["total_searches_left"], 240)
        # The account answer holds the key and an email address: neither is passed on.
        self.assertNotIn(KEY, text)
        self.assertNotIn("account_email", text)


class KeyHandling(unittest.TestCase):
    def test_no_key_is_a_tool_error_and_asks_nothing(self):
        saved = os.environ.pop("SERPAPI_API_KEY_FILE", None)
        opened = []
        try:
            result = call("searches_left", {}, server.serpapi_sender(lambda *a, **k: opened.append(a)))
        finally:
            if saved is not None:
                os.environ["SERPAPI_API_KEY_FILE"] = saved
        self.assertTrue(result["isError"])
        self.assertIn("plugin's settings", result["content"][0]["text"])
        self.assertEqual(opened, [])

    def test_the_key_goes_only_to_serpapi_and_never_into_an_error(self):
        seen = []

        def fail(code, body):
            def opener(request, timeout):
                seen.append(request.full_url)
                raise urllib.error.HTTPError(request.full_url, code, "no", {}, io.BytesIO(body))
            return opener

        def crash(request, timeout):
            raise OSError(f"could not open {request.full_url}")

        cases = [fail(401, b'{"error":"Invalid API key."}'), fail(429, b"{}"),
                 fail(400, json.dumps({"error": f"bad request for api_key={KEY}"}).encode()), crash]
        for opener in cases:
            result = with_key(lambda: call("interest_over_time", {"queries": ["a"]}, server.serpapi_sender(opener)))
            self.assertTrue(result["isError"])
            self.assertNotIn(KEY, json.dumps(result))
        self.assertTrue(seen and all(url.startswith("https://serpapi.com/") and KEY in url for url in seen), seen)

    def test_an_error_in_a_200_answer_is_a_tool_error(self):
        class Reply(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        opener = lambda request, timeout: Reply(b'{"error":"Google Trends hasn\'t returned any results for this query."}')
        result = with_key(lambda: call("related_queries", {"query": "zzzz"}, server.serpapi_sender(opener)))
        self.assertTrue(result["isError"])
        self.assertIn("any results", result["content"][0]["text"])


class Manifest(unittest.TestCase):
    def test_the_key_reaches_the_server_only_as_a_file(self):
        manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
        mine = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"]["google-trends"]
        sidecar = json.loads((PLUGIN / "agentd-plugin.json").read_text())
        self.assertEqual(mine["args"], ["${CLAUDE_PLUGIN_ROOT}/trends_mcp.py"])
        self.assertEqual(mine["env"], {"SERPAPI_API_KEY_FILE": "${user_config.serpapi_key}"})
        self.assertEqual(sidecar["secretFiles"], list(manifest["userConfig"]))
        self.assertEqual(manifest["version"], server.VERSION)
        readme = (PLUGIN / "README.md").read_text()
        self.assertIn("`serpapi_key`", readme)
        self.assertIn("Your search terms go to SerpApi", readme)

    def test_the_handshake_lists_four_tools(self):
        hello = server.handle({"id": 0, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}, None)
        self.assertEqual(hello["result"]["protocolVersion"], "2025-03-26")
        self.assertIsNone(server.handle({"method": "notifications/initialized"}, None))
        names = [tool["name"] for tool in server.handle({"id": 1, "method": "tools/list"}, None)["result"]["tools"]]
        self.assertEqual(names, ["interest_over_time", "related_queries", "interest_by_region", "searches_left"])


if __name__ == "__main__":
    unittest.main()
