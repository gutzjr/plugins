"""Tests for the Search Console server of the Google Analytics plugin: its tools and how it is started.

Run: python3 -m unittest discover -s plugins/google-analytics/tests
No test reaches Google: the tools are given a sender that records the request.
"""

import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(__file__).resolve().parent.parent


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


server = load(PLUGIN / "search_console_mcp.py")


class Recorder:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, method, url, body):
        self.calls.append((method, url, body))
        return self.answer


def call(name, arguments, send):
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    return server.handle(message, send)["result"]


class Tools(unittest.TestCase):
    def test_search_analytics_builds_the_query_and_names_each_key(self):
        send = Recorder({"rows": [{"keys": ["libraos", "https://a/"], "clicks": 3, "impressions": 40,
                                   "ctr": 0.07512, "position": 4.26}]})
        result = call("search_analytics", {
            "site_url": "sc-domain:example.com", "start_date": "2026-10-31", "end_date": "2026-11-27",
            "dimensions": ["query", "page"], "row_limit": 99999,
            "filters": [{"dimension": "page", "expression": "/download"}],
        }, send)
        method, url, body = send.calls[0]
        self.assertEqual(method, "POST")
        # The property is one path segment: a domain property's colon and a URL's slashes are escaped.
        self.assertTrue(url.endswith("/sites/sc-domain%3Aexample.com/searchAnalytics/query"), url)
        self.assertEqual(body["rowLimit"], server.MAX_ROWS)
        self.assertEqual(body["dimensionFilterGroups"][0]["filters"],
                         [{"dimension": "page", "operator": "contains", "expression": "/download"}])
        row = json.loads(result["content"][0]["text"])["rows"][0]
        self.assertEqual(row, {"query": "libraos", "page": "https://a/", "clicks": 3, "impressions": 40,
                               "ctr": 0.0751, "position": 4.3})

    def test_a_missing_argument_is_a_tool_error_and_asks_google_nothing(self):
        send = Recorder({})
        result = call("search_analytics", {"site_url": "https://a/"}, send)
        self.assertTrue(result["isError"])
        self.assertIn("start_date", result["content"][0]["text"])
        self.assertEqual(send.calls, [])

    def test_an_unknown_tool_is_a_tool_error(self):
        self.assertTrue(call("delete_site", {"site_url": "https://a/"}, Recorder({}))["isError"])

    def test_no_key_fails_the_call_without_stopping_the_server(self):
        saved = os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
        try:
            result = call("list_sites", {}, server.google_sender())
        except ImportError:
            self.skipTest("google-auth is not installed here")
        finally:
            if saved is not None:
                os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = saved
        self.assertTrue(result["isError"])
        self.assertIn("plugin's settings", result["content"][0]["text"])

    def test_it_asks_only_for_the_read_only_scope_and_only_reads(self):
        self.assertEqual(server.SCOPE, "https://www.googleapis.com/auth/webmasters.readonly")
        source = (PLUGIN / "search_console_mcp.py").read_text()
        self.assertEqual(source.count("googleapis.com/auth/"), 1)
        for word in ('"PUT"', '"DELETE"', '"PATCH"'):
            self.assertNotIn(word, source)
        send = Recorder({})
        for tool in server.TOOLS:
            call(tool["name"], {"site_url": "https://a/", "url": "https://a/x",
                                "start_date": "2026-11-01", "end_date": "2026-11-02"}, send)
        # POST is used only by the two calls Google defines as reads with a body.
        posts = [url for method, url, _ in send.calls if method == "POST"]
        self.assertEqual(len(send.calls), len(server.TOOLS))
        self.assertTrue(all(url.endswith(("searchAnalytics/query", "index:inspect")) for url in posts), posts)

    def test_the_handshake(self):
        hello = server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                               "params": {"protocolVersion": "2025-03-26"}}, None)["result"]
        self.assertEqual(hello["protocolVersion"], "2025-03-26")
        self.assertIsNone(server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}, None))
        names = [tool["name"] for tool in server.handle({"id": 2, "method": "tools/list"}, None)["result"]["tools"]]
        self.assertEqual(names, ["list_sites", "search_analytics", "list_sitemaps", "inspect_url"])


class Manifest(unittest.TestCase):
    def test_it_is_started_from_this_folder_with_the_same_key_file(self):
        servers = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"]
        mine = servers["search-console"]
        self.assertEqual(mine["args"], ["run", "${CLAUDE_PLUGIN_ROOT}/search_console_mcp.py"])
        self.assertEqual(mine["env"], {"GOOGLE_APPLICATION_CREDENTIALS": "${user_config.ga_credentials}"})
        manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
        self.assertIn(f'"version": "{manifest["version"]}"', (PLUGIN / "search_console_mcp.py").read_text())


if __name__ == "__main__":
    unittest.main()
