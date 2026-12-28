"""Remote MCP config builder & writer for Claude Code, Cursor, and Windsurf."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from .catalog import MCP_ENDPOINT_URL

SUPPORTED_MCP_CLIENTS = ("claude", "cursor", "windsurf", "generic")


def get_mcp_config(
    client: str = "cursor",
    api_key: str = "",
    endpoint: str = MCP_ENDPOINT_URL,
) -> Dict[str, Any]:
    normalized = str(client or "cursor").strip().lower()
    if normalized not in SUPPORTED_MCP_CLIENTS:
        raise ValueError(
            f'Unsupported --client "{client}". Supported clients: {", ".join(SUPPORTED_MCP_CLIENTS)}.'
        )

    token = str(api_key or "").strip() or "YOUR_CLIPRELAY_API_KEY"
    headers = {"Authorization": f"Bearer {token}"}

    if normalized == "windsurf":
        default_path = str(Path.home() / ".codeium" / "windsurf" / "mcp_config.json")
        server_entry = {"serverUrl": endpoint, "headers": headers}
        return {
            "client": normalized,
            "endpoint": endpoint,
            "defaultPath": default_path,
            "serverName": "cliprelay-ai",
            "serverEntry": server_entry,
            "config": {"mcpServers": {"cliprelay-ai": server_entry}},
            "cliCommand": None,
        }

    if normalized == "claude":
        default_path = str(Path.cwd() / ".mcp.json")
        server_entry = {"type": "http", "url": endpoint, "headers": headers}
        return {
            "client": normalized,
            "endpoint": endpoint,
            "defaultPath": default_path,
            "serverName": "cliprelay-ai",
            "serverEntry": server_entry,
            "config": {"mcpServers": {"cliprelay-ai": server_entry}},
            "cliCommand": (
                f'claude mcp add --transport http cliprelay-ai {endpoint} '
                f'--header "Authorization: Bearer {token}"'
            ),
        }

    default_path = (
        str(Path.cwd() / ".cursor" / "mcp.json")
        if normalized == "cursor"
        else str(Path.cwd() / "mcp-config.json")
    )
    server_entry = {"url": endpoint, "headers": headers}
    return {
        "client": normalized,
        "endpoint": endpoint,
        "defaultPath": default_path,
        "serverName": "cliprelay-ai",
        "serverEntry": server_entry,
        "config": {"mcpServers": {"cliprelay-ai": server_entry}},
        "cliCommand": None,
    }


def write_mcp_config(
    client: str = "cursor",
    target_path: Optional[str] = None,
    api_key: str = "",
    endpoint: str = MCP_ENDPOINT_URL,
) -> Dict[str, Any]:
    spec = get_mcp_config(client=client, api_key=api_key, endpoint=endpoint)
    dest = Path(target_path or spec["defaultPath"]).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)

    existing: Dict[str, Any] = {}
    if dest.exists():
        raw = dest.read_text(encoding="utf-8").strip()
        if raw:
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError(f'Existing file "{dest}" must contain a JSON object.')
            existing = parsed

    existing_servers = existing.get("mcpServers")
    if not isinstance(existing_servers, dict):
        existing_servers = {}
    merged_servers = {**existing_servers, spec["serverName"]: spec["serverEntry"]}
    merged = {**existing, "mcpServers": merged_servers}

    dest.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    return {**spec, "writtenPath": str(dest), "merged": merged}
