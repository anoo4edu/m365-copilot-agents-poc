"""Smoke test against a running MCP server over Streamable HTTP (plain JSON-RPC, like Copilot Studio does).

Usage:
  python scripts/smoke_test.py http://localhost:8000/mcp  [api-key]
  python scripts/smoke_test.py https://<your-app>.azurecontainerapps.io/mcp  <api-key>
"""

import json
import sys

import httpx


def main(url: str, api_key: str | None) -> None:
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    if api_key:
        headers["x-api-key"] = api_key
    with httpx.Client(timeout=30, headers=headers) as http:
        health = http.get(url.rsplit("/mcp", 1)[0] + "/healthz")
        print("healthz:", health.status_code, health.json())

        def rpc(i: int, method: str, params: dict) -> dict:
            r = http.post(url, json={"jsonrpc": "2.0", "id": i, "method": method, "params": params})
            r.raise_for_status()
            body = r.json()
            if "error" in body:
                raise SystemExit(f"{method} failed: {body['error']}")
            return body["result"]

        init = rpc(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                     "clientInfo": {"name": "smoke-test", "version": "1.0"}})
        print("server:", init["serverInfo"], "protocol:", init["protocolVersion"])
        headers["MCP-Protocol-Version"] = init["protocolVersion"]
        http.headers.update(headers)

        tools = rpc(2, "tools/list", {})["tools"]
        print(f"tools ({len(tools)}):", ", ".join(t["name"] for t in tools))

        res = rpc(3, "tools/call", {"name": "assess_application_risk", "arguments": {"application": "WMS"}})
        data = res.get("structuredContent") or json.loads(res["content"][0]["text"])
        print("risk WMS:", data["risk"]["level"], data["risk"]["score"], "| sources:", data["sources"])
        for f in data["risk"]["findings"]:
            print("  -", f)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000/mcp",
         sys.argv[2] if len(sys.argv) > 2 else None)
