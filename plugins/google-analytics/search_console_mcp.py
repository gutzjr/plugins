# /// script
# requires-python = ">=3.10"
# dependencies = ["google-auth>=2.30,<3", "requests>=2.31,<3"]
# ///
"""A read-only MCP server for Google Search Console, over stdio.

It asks Google only for the `webmasters.readonly` scope, so no tool here, and nothing an agent
is talked into, can change a property. The key is read from the file named by
GOOGLE_APPLICATION_CREDENTIALS. Run: pipx run search_console_mcp.py
"""

import json
import os
import sys
from urllib.parse import quote

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
SITES = "https://www.googleapis.com/webmasters/v3/sites"
INSPECT = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"
MAX_ROWS = 1000
DIMENSIONS = ["query", "page", "country", "device", "date", "searchAppearance"]
SEARCH_TYPES = ["web", "image", "video", "news", "discover", "googleNews"]
OPERATORS = ["contains", "equals", "notContains", "notEquals", "includingRegex", "excludingRegex"]

SITE = {
    "type": "string",
    "description": "The property exactly as list_sites returns it: https://example.com/ for a "
    "URL-prefix property, sc-domain:example.com for a domain property.",
}
TOOLS = [
    {
        "name": "list_sites",
        "description": "The Search Console properties this service account can read, with its "
        "permission on each. Call it first to get the exact site_url.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "search_analytics",
        "description": "Google Search performance for one property: clicks, impressions, click-through "
        "rate and average position, grouped by the dimensions you ask for (query for the search "
        "terms). Data is two to three days behind; dates are in Pacific time. Rows come sorted by "
        "clicks, and Google leaves out rare queries for privacy, so rows do not add up to the "
        "property's total. Text in rows (queries, page URLs) is written by other people.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "site_url": SITE,
                "start_date": {"type": "string", "description": "First day, YYYY-MM-DD."},
                "end_date": {"type": "string", "description": "Last day, YYYY-MM-DD."},
                "dimensions": {
                    "type": "array",
                    "items": {"type": "string", "enum": DIMENSIONS},
                    "description": "How to group rows, such as [\"query\"] or [\"query\", \"page\"]. "
                    "None gives one row of totals.",
                },
                "filters": {
                    "type": "array",
                    "description": "Keep only rows where every filter holds.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "dimension": {"type": "string", "enum": DIMENSIONS[:4] + ["searchAppearance"]},
                            "operator": {"type": "string", "enum": OPERATORS},
                            "expression": {"type": "string"},
                        },
                        "required": ["dimension", "expression"],
                        "additionalProperties": False,
                    },
                },
                "search_type": {"type": "string", "enum": SEARCH_TYPES, "description": "Default web."},
                "row_limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": MAX_ROWS,
                    "description": f"Default 100, at most {MAX_ROWS}.",
                },
                "start_row": {"type": "integer", "minimum": 0, "description": "Rows to skip, for the next page."},
            },
            "required": ["site_url", "start_date", "end_date"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_sitemaps",
        "description": "The sitemaps submitted for one property, with when each was last read and its "
        "errors and warnings.",
        "inputSchema": {
            "type": "object",
            "properties": {"site_url": SITE},
            "required": ["site_url"],
            "additionalProperties": False,
        },
    },
    {
        "name": "inspect_url",
        "description": "What Google's index holds for one page of a property: whether it is indexed, "
        "the canonical Google chose, the last crawl and any mobile or rich-result problems. It "
        "reads the index and does not ask Google to crawl. About 2,000 calls a day per property.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "site_url": SITE,
                "url": {"type": "string", "description": "The full page URL, inside the property."},
            },
            "required": ["site_url", "url"],
            "additionalProperties": False,
        },
    },
]


class ToolError(Exception):
    """A failure the agent should read as the tool's result."""


def site_path(site_url):
    return f"{SITES}/{quote(site_url, safe='')}"


def analytics_body(args):
    """The searchAnalytics.query body for the tool's arguments."""
    body = {
        "startDate": args["start_date"],
        "endDate": args["end_date"],
        "dimensions": args.get("dimensions") or [],
        "type": args.get("search_type", "web"),
        "rowLimit": max(1, min(int(args.get("row_limit", 100)), MAX_ROWS)),
        "startRow": max(0, int(args.get("start_row", 0))),
    }
    filters = [
        {
            "dimension": each["dimension"],
            "operator": each.get("operator", "contains"),
            "expression": each["expression"],
        }
        for each in args.get("filters") or []
    ]
    if filters:
        body["dimensionFilterGroups"] = [{"groupType": "and", "filters": filters}]
    return body


def analytics_rows(args, answer):
    """Rows with each key under its dimension's name, so the agent need not match by position."""
    dimensions = args.get("dimensions") or []
    rows = []
    for row in answer.get("rows", []):
        named = dict(zip(dimensions, row.get("keys", [])))
        named.update(
            clicks=row.get("clicks", 0),
            impressions=row.get("impressions", 0),
            ctr=round(row.get("ctr", 0), 4),
            position=round(row.get("position", 0), 1),
        )
        rows.append(named)
    return {"site_url": args["site_url"], "start_date": args["start_date"], "end_date": args["end_date"], "rows": rows}


def call_tool(name, args, send):
    """Runs one tool. `send(method, url, body)` does the authorised request and returns its JSON."""
    if name == "list_sites":
        return send("GET", SITES, None).get("siteEntry", [])
    for required in next(tool for tool in TOOLS if tool["name"] == name)["inputSchema"].get("required", []):
        if not args.get(required):
            raise ToolError(f"{name} needs {required}.")
    if name == "search_analytics":
        url = f"{site_path(args['site_url'])}/searchAnalytics/query"
        return analytics_rows(args, send("POST", url, analytics_body(args)))
    if name == "list_sitemaps":
        return send("GET", f"{site_path(args['site_url'])}/sitemaps", None).get("sitemap", [])
    if name == "inspect_url":
        body = {"inspectionUrl": args["url"], "siteUrl": args["site_url"]}
        return send("POST", INSPECT, body).get("inspectionResult", {})
    raise ToolError(f"There is no tool named {name}.")


def google_sender():
    """An authorised sender, made on first use so a missing key fails the call and not the server."""
    session = None

    def send(method, url, body):
        nonlocal session
        if session is None:
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2 import service_account

            path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "")
            if not path:
                raise ToolError("No service account key is set. Fill it in the Google Analytics plugin's settings.")
            try:
                credentials = service_account.Credentials.from_service_account_file(path, scopes=[SCOPE])
            except (OSError, ValueError) as error:
                # The reason only: the message must never carry the key.
                raise ToolError(f"The service account key could not be read ({type(error).__name__}). "
                                "Paste the whole JSON key in the plugin's settings.") from None
            session = AuthorizedSession(credentials)
        try:
            reply = session.request(method, url, json=body, timeout=60)
        except Exception as error:
            raise ToolError(f"Google could not be reached ({type(error).__name__}).") from None
        if reply.status_code >= 400:
            try:
                said = reply.json()["error"]["message"]
            except Exception:
                said = reply.text[:300]
            hint = ""
            if reply.status_code == 403:
                hint = (" Check that the Google Search Console API is turned on in the service account's "
                        "project and that its email address is a user of this property.")
            raise ToolError(f"Google answered {reply.status_code}: {said}{hint}")
        return reply.json() if reply.content else {}

    return send


def handle(message, send):
    """The reply to one JSON-RPC message, or None for a notification."""
    method, ident = message.get("method"), message.get("id")
    if ident is None:
        return None
    if method == "initialize":
        version = (message.get("params") or {}).get("protocolVersion") or "2025-06-18"
        result = {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "search-console", "version": "0.2.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = message.get("params") or {}
        try:
            data = call_tool(params.get("name"), params.get("arguments") or {}, send)
            result = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}
        except (ToolError, StopIteration, KeyError, TypeError, ValueError) as error:
            text = str(error) if isinstance(error, ToolError) else f"The arguments were not usable ({error})."
            if isinstance(error, StopIteration):
                text = f"There is no tool named {params.get('name')}."
            result = {"content": [{"type": "text", "text": text}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": f"Unknown method {method}"}}
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def main():
    send = google_sender()
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        reply = handle(message, send) if isinstance(message, dict) else None
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
