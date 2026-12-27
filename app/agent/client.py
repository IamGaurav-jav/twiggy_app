import json
from typing import Any
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


def _clean_schema_for_gemini(schema: dict[str, Any] | None) -> dict[str, Any]:
    """Convert MCP JSON Schema into Gemini-compatible function declaration parameter schema."""
    if not isinstance(schema, dict):
        return {"type": "OBJECT", "properties": {}}

    def _convert(node: Any) -> Any:
        if not isinstance(node, dict):
            return node

        # Handle Pydantic Optional fields: {"anyOf": [{"type": "string"}, {"type": "null"}]}
        if "anyOf" in node and isinstance(node["anyOf"], list):
            non_null = [x for x in node["anyOf"] if isinstance(x, dict) and x.get("type") != "null"]
            if non_null:
                chosen = dict(non_null[0])
                if "description" in node and "description" not in chosen:
                    chosen["description"] = node["description"]
                return _convert(chosen)

        out: dict[str, Any] = {}
        t = node.get("type")
        if isinstance(t, str):
            out["type"] = t.upper()
        if "description" in node:
            out["description"] = str(node["description"])
        if "enum" in node and isinstance(node["enum"], list):
            out["enum"] = [str(e) for e in node["enum"] if e is not None]
        if "properties" in node and isinstance(node["properties"], dict):
            out["properties"] = {k: _convert(v) for k, v in node["properties"].items()}
        if "required" in node and isinstance(node["required"], list):
            out["required"] = [str(r) for r in node["required"]]
        if "items" in node:
            out["items"] = _convert(node["items"])
        return out

    converted = _convert(schema)
    if "type" not in converted:
        converted["type"] = "OBJECT"
    if converted["type"] == "OBJECT" and "properties" not in converted:
        converted["properties"] = {}
    return converted


def _parse_mcp_result(result: Any) -> dict[str, Any]:
    """Normalize FastMCP CallToolResult into a plain Python dict."""
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        # FastMCP wraps primitive/dict returns in {"result": ...} sometimes
        if len(structured) == 1 and "result" in structured and isinstance(structured["result"], dict):
            return structured["result"]
        return structured

    content = getattr(result, "content", None) or []
    texts: list[str] = []
    for block in content:
        text = getattr(block, "text", None)
        if text:
            texts.append(text)
    if texts:
        joined = "\n".join(texts).strip()
        try:
            parsed = json.loads(joined)
            if isinstance(parsed, dict):
                return parsed
            return {"result": parsed}
        except Exception:
            return {"text": joined}
    return {"ok": True}


class TwiggyMCPClient:
    """Real HTTP Streamable MCP client used by Genie to call the same /mcp tools."""

    def __init__(self, mcp_url: str, bearer_token: str) -> None:
        self.mcp_url = mcp_url
        self.bearer_token = bearer_token

    async def __aenter__(self) -> "TwiggyMCPClient":
        is_loopback = "127.0.0.1" in self.mcp_url or "localhost" in self.mcp_url
        self._http_client = httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {self.bearer_token}"},
            timeout=30.0,
            trust_env=not is_loopback,
        )
        await self._http_client.__aenter__()
        self._transport_cm = streamable_http_client(
            self.mcp_url,
            http_client=self._http_client,
        )
        read, write = await self._transport_cm.__aenter__()
        self._session_cm = ClientSession(read, write)
        self.session: ClientSession = await self._session_cm.__aenter__()
        await self.session.initialize()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        try:
            if hasattr(self, "_session_cm"):
                await self._session_cm.__aexit__(exc_type, exc, tb)
        finally:
            try:
                if hasattr(self, "_transport_cm"):
                    await self._transport_cm.__aexit__(exc_type, exc, tb)
            finally:
                if hasattr(self, "_http_client"):
                    await self._http_client.__aexit__(exc_type, exc, tb)

    async def list_gemini_declarations(self) -> list[dict[str, Any]]:
        tools_resp = await self.session.list_tools()
        declarations: list[dict[str, Any]] = []
        for tool in tools_resp.tools:
            declarations.append(
                {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": _clean_schema_for_gemini(getattr(tool, "inputSchema", None)),
                }
            )
        return declarations

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = await self.session.call_tool(name, arguments or {})
        parsed = _parse_mcp_result(result)
        if getattr(result, "isError", False) and "ok" not in parsed:
            parsed["ok"] = False
        return parsed
