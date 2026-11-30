"""A read-only MCP server for Google Trends data, bought from SerpApi, over stdio.

Python's standard library only. The SerpApi key is read from the file named by
SERPAPI_API_KEY_FILE at each call and goes to serpapi.com and nowhere else; no message this
server writes carries it. Run: python3 trends_mcp.py
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

SEARCH = "https://serpapi.com/search.json"
ACCOUNT = "https://serpapi.com/account.json"
VERSION = "0.1.0"
MAX_QUERIES = 5
DATE = {
    "type": "string",
    "description": "The period: 'now 7-d', 'today 1-m', 'today 3-m', 'today 12-m' (default), 'today 5-y', "
    "or two days as 'YYYY-MM-DD YYYY-MM-DD'.",
}
GEO = {
    "type": "string",
    "description": "A country or region code such as US, GB, CN or US-CA. Leave out for worldwide.",
}
QUERIES = {
    "type": "array",
    "items": {"type": "string"},
    "minItems": 1,
    "maxItems": MAX_QUERIES,
    "description": f"One to {MAX_QUERIES} search terms to compare. Values are relative to the highest "
    "point among them, so compare terms in one call, never across calls.",
}
COST = " Costs one SerpApi search."
TOOLS = [
    {
        "name": "interest_over_time",
        "description": "Google Trends interest over time for up to five search terms: a 0 to 100 index "
        "relative to the highest point in the period, not a search volume." + COST,
        "inputSchema": {
            "type": "object",
            "properties": {"queries": QUERIES, "date": DATE, "geo": GEO},
            "required": ["queries"],
            "additionalProperties": False,
        },
    },
    {
        "name": "related_queries",
        "description": "The searches related to one term in Google Trends: 'top' (most common) and "
        "'rising' (fastest growing in the period; 'Breakout' means over 5000%). Text in the "
        "results is written by other people." + COST,
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "One search term."}, "date": DATE, "geo": GEO},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "interest_by_region",
        "description": "Where interest in up to five search terms is highest, by country (worldwide) or "
        "by region of the country given as geo. A 0 to 100 index, not a volume." + COST,
        "inputSchema": {
            "type": "object",
            "properties": {"queries": QUERIES, "date": DATE, "geo": GEO},
            "required": ["queries"],
            "additionalProperties": False,
        },
    },
    {
        "name": "searches_left",
        "description": "How many SerpApi searches this key has left this month. Free; call it before a "
        "run of several trends calls.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


class ToolError(Exception):
    """A failure the agent should read as the tool's result."""


def terms(args):
    queries = [str(each).strip() for each in args.get("queries") or [] if str(each).strip()]
    if not 1 <= len(queries) <= MAX_QUERIES:
        raise ToolError(f"Give one to {MAX_QUERIES} search terms.")
    if any("," in each for each in queries):
        raise ToolError("A search term cannot hold a comma: Google Trends separates terms with one.")
    return queries


def trends_params(data_type, q, args):
    params = {"engine": "google_trends", "data_type": data_type, "q": q, "date": args.get("date") or "today 12-m"}
    if args.get("geo"):
        params["geo"] = args["geo"]
    return params


def over_time(answer):
    found = answer.get("interest_over_time") or {}
    points = [
        {"date": point.get("date"), **{v.get("query"): v.get("extracted_value") for v in point.get("values", [])}}
        for point in found.get("timeline_data", [])
    ]
    averages = {each.get("query"): each.get("value") for each in found.get("averages", [])}
    return {"points": points, "averages": averages}


def related(answer):
    found = answer.get("related_queries") or {}
    pick = lambda rows: [{"query": row.get("query"), "value": row.get("value")} for row in rows or []]
    return {"rising": pick(found.get("rising")), "top": pick(found.get("top"))}


def by_region(answer):
    rows = answer.get("interest_by_region") or answer.get("compared_breakdown_by_region") or []
    out = []
    for row in rows:
        named = {"geo": row.get("geo"), "location": row.get("location")}
        if "values" in row:
            named.update({v.get("query"): v.get("extracted_value") for v in row["values"]})
        else:
            named["value"] = row.get("extracted_value")
        out.append(named)
    return out


def call_tool(name, args, send):
    """Runs one tool. `send(url, params)` adds the key, asks SerpApi and returns its JSON."""
    if name == "searches_left":
        account = send(ACCOUNT, {})
        return {key: account.get(key) for key in
                ("plan_name", "searches_per_month", "this_month_usage", "plan_searches_left", "total_searches_left",
                 "account_rate_limit_per_hour")}
    if name == "interest_over_time":
        queries = terms(args)
        result = over_time(send(SEARCH, trends_params("TIMESERIES", ",".join(queries), args)))
    elif name == "interest_by_region":
        queries = terms(args)
        kind = "GEO_MAP_0" if len(queries) == 1 else "GEO_MAP"
        result = by_region(send(SEARCH, trends_params(kind, ",".join(queries), args)))
    elif name == "related_queries":
        query = str(args.get("query") or "").strip()
        if not query or "," in query:
            raise ToolError("related_queries needs one search term, without a comma.")
        result = related(send(SEARCH, trends_params("RELATED_QUERIES", query, args)))
    else:
        raise ToolError(f"There is no tool named {name}.")
    return {"date": args.get("date") or "today 12-m", "geo": args.get("geo") or "worldwide", "result": result}


def serpapi_sender(opener=urllib.request.urlopen):
    def send(url, params):
        path = os.environ.get("SERPAPI_API_KEY_FILE", "")
        try:
            with open(path, encoding="utf-8") as handle:
                key = handle.read().strip()
        except OSError:
            key = ""
        if not key:
            raise ToolError("No SerpApi key is set. Fill it in the Google Trends plugin's settings.")
        full = f"{url}?{urllib.parse.urlencode({**params, 'api_key': key})}"
        # The address holds the key, so no error below may carry the address or the exception's text.
        try:
            with opener(urllib.request.Request(full, headers={"User-Agent": "libraos-trends"}), timeout=60) as reply:
                answer = json.loads(reply.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            try:
                said = str(json.loads(error.read().decode("utf-8")).get("error", ""))[:300]
            except Exception:
                said = ""
            if error.code == 401:
                raise ToolError("SerpApi refused the key (401). Check it in the plugin's settings.") from None
            if error.code == 429:
                raise ToolError("SerpApi's limit is used up (429): the month's searches or the hour's rate. "
                                "searches_left says which.") from None
            raise ToolError(f"SerpApi answered {error.code}. {said}".replace(key, "[key]").strip()) from None
        except Exception as error:
            raise ToolError(f"SerpApi could not be reached ({type(error).__name__}).") from None
        if isinstance(answer, dict) and answer.get("error"):
            raise ToolError(f"SerpApi: {str(answer['error'])[:300]}".replace(key, "[key]"))
        return answer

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
            "serverInfo": {"name": "google-trends", "version": VERSION},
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
        except ToolError as error:
            result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            text = f"The arguments or SerpApi's answer were not usable ({type(error).__name__})."
            result = {"content": [{"type": "text", "text": text}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": f"Unknown method {method}"}}
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def main():
    send = serpapi_sender()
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
