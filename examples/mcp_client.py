#!/usr/bin/env python3
"""Talk to the Kosmobids MCP server over Streamable HTTP, with no dependencies.

Verified against https://api.kosmobids.com/mcp on 2026-12-02:
  * POST + JSON-RPC 2.0; the server is stateless and JSON-only (GET returns 405).
  * initialize / tools/list / ping / notifications/* answer WITHOUT credentials,
    which is how directory analysers inspect the server.
  * tools/list advertises 30 tools.
  * any tools/call without a key returns HTTP 401 with a flat {"error","message"} —
    not a JSON-RPC error object — so read the status code as well as the body.

Usage:
    python mcp_client.py --list-tools
    python mcp_client.py --schema run_search
    KOSMOBIDS_API_KEY=... python mcp_client.py --search "photovoltaic maintenance" --limit 5
    KOSMOBIDS_API_KEY=... python mcp_client.py --call get_api_status
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

MCP_URL = os.environ.get("KOSMOBIDS_MCP_URL", "https://api.kosmobids.com/mcp")
PROTOCOL_VERSION = "2025-06-18"
USER_AGENT = "kosmobids-example/1.0 (+https://kosmobids.com)"


class McpError(RuntimeError):
    def __init__(self, status: int, message: str, body=None):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.message = message
        self.body = body


class McpClient:
    def __init__(self, key: str | None = None, url: str = MCP_URL, timeout: float = 30.0):
        self.key = key
        self.url = url
        self.timeout = timeout
        self._next_id = 0

    def _rpc(self, method: str, params: dict | None = None, notify: bool = False) -> dict:
        payload: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        if not notify:
            self._next_id += 1
            payload["id"] = self._next_id

        headers = {
            "Content-Type": "application/json",
            # Streamable HTTP clients should offer both; this server answers JSON.
            "Accept": "application/json, text/event-stream",
            "User-Agent": USER_AGENT,
        }
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"

        req = urllib.request.Request(
            self.url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(body)
            except json.JSONDecodeError:
                parsed = {"raw": body}
            # 401/405/429 arrive as flat JSON, not as a JSON-RPC error object.
            raise McpError(
                exc.code,
                parsed.get("message") or parsed.get("error") or body[:200],
                parsed,
            ) from exc
        except urllib.error.URLError as exc:
            raise McpError(0, f"network error: {exc.reason}") from exc

        if not body.strip():
            return {}  # notifications answer 202 with an empty body
        return self._decode(body)

    @staticmethod
    def _decode(body: str) -> dict:
        """Accept a plain JSON body or an SSE stream ('data: {...}' lines)."""
        stripped = body.lstrip()
        if stripped.startswith("{") or stripped.startswith("["):
            return json.loads(body)
        last = None
        for line in body.splitlines():
            if line.startswith("data:"):
                chunk = line[5:].strip()
                if chunk and chunk != "[DONE]":
                    last = json.loads(chunk)
        if last is None:
            raise McpError(0, f"unparseable response: {body[:200]}")
        return last

    def initialize(self) -> dict:
        result = self._rpc(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "kosmobids-example", "version": "1.0"},
            },
        )
        # The handshake notification carries no id and expects no answer.
        self._rpc("notifications/initialized", {}, notify=True)
        return result

    def list_tools(self) -> list[dict]:
        return (self._rpc("tools/list", {}).get("result") or {}).get("tools") or []

    def call_tool(self, name: str, arguments: dict | None = None):
        response = self._rpc("tools/call", {"name": name, "arguments": arguments or {}})
        result = response.get("result") or {}
        if result.get("isError"):
            raise McpError(0, _text_of(result))
        # Prefer structuredContent; fall back to the JSON text block.
        if "structuredContent" in result:
            return result["structuredContent"]
        text = _text_of(result)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text


def _text_of(result: dict) -> str:
    parts = [
        block.get("text", "")
        for block in (result.get("content") or [])
        if isinstance(block, dict) and block.get("type") == "text"
    ]
    return "\n".join(parts).strip()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Minimal Kosmobids MCP client.")
    p.add_argument("--list-tools", action="store_true", help="Print the tool catalogue.")
    p.add_argument("--schema", metavar="TOOL", help="Print one tool's input schema.")
    p.add_argument("--call", metavar="TOOL", help="Call a tool with --args (JSON).")
    p.add_argument("--args", default="{}", help="JSON arguments for --call. Default {}.")
    p.add_argument("--search", metavar="PHRASE",
                   help="Shortcut: run_search with one semantic phrase.")
    p.add_argument("--countries", default="", help="With --search: ISO-2 codes, e.g. DE,PL.")
    p.add_argument("--limit", type=int, default=5, help="With --search: page size.")
    args = p.parse_args(argv)

    key = os.environ.get("KOSMOBIDS_API_KEY", "").strip() or None
    client = McpClient(key)

    try:
        info = client.initialize().get("result") or {}
        server = info.get("serverInfo") or {}
        print(f"connected: {server.get('name')} {server.get('version')} "
              f"(protocol {info.get('protocolVersion')})", file=sys.stderr)

        if args.list_tools:
            tools = client.list_tools()
            print(f"{len(tools)} tools\n")
            for tool in tools:
                print(f"{tool['name']:<32} {tool.get('description', '').split('.')[0][:90]}")
            return 0

        if args.schema:
            for tool in client.list_tools():
                if tool["name"] == args.schema:
                    print(json.dumps(tool.get("inputSchema", {}), indent=2))
                    return 0
            print(f"no such tool: {args.schema}", file=sys.stderr)
            return 2

        if args.search:
            arguments: dict = {
                "criteria": {"includeKeywords": [args.search]},
                "options": {
                    "searchPhrase": [{"phrase": args.search, "id": "p1"}],
                    "sort": "deadline",
                    "sortDir": "asc",
                },
            }
            if args.countries:
                arguments["criteria"]["contractingCountry"] = [
                    c.strip().upper() for c in args.countries.split(",") if c.strip()
                ]
            payload = client.call_tool("run_search", arguments)
            results = (payload or {}).get("results") or []
            for hit in results[: args.limit]:
                print(f"{hit.get('score'):.3f}  {hit.get('id')}")
            print(f"\n{len(results)} result(s)", file=sys.stderr)
            return 0

        if args.call:
            print(json.dumps(client.call_tool(args.call, json.loads(args.args)), indent=2,
                             ensure_ascii=False))
            return 0

        p.print_help()
        return 1

    except McpError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if exc.status == 401:
            print("hint: this tool call needs a key — export KOSMOBIDS_API_KEY=...", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
