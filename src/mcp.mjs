/**
 * Remote MCP configuration builder & writer for Claude Code, Cursor, and Windsurf.
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { MCP_ENDPOINT_URL } from "./catalog.mjs";

export const SUPPORTED_MCP_CLIENTS = Object.freeze(["claude", "cursor", "windsurf", "generic"]);

export function getMcpConfig(client = "cursor", { apiKey, endpoint = MCP_ENDPOINT_URL } = {}) {
  const normalized = String(client || "cursor").trim().toLowerCase();
  if (!SUPPORTED_MCP_CLIENTS.includes(normalized)) {
    throw new Error(
      `Unsupported --client "${client}". Supported clients: ${SUPPORTED_MCP_CLIENTS.join(", ")}.`,
    );
  }

  const token = String(apiKey || "").trim() || "YOUR_CLIPRELAY_API_KEY";
  const headers = { Authorization: `Bearer ${token}` };

  if (normalized === "windsurf") {
    const defaultPath = path.join(os.homedir(), ".codeium", "windsurf", "mcp_config.json");
    return {
      client: normalized,
      endpoint,
      defaultPath,
      serverName: "cliprelay-ai",
      serverEntry: {
        serverUrl: endpoint,
        headers,
      },
      config: {
        mcpServers: {
          "cliprelay-ai": {
            serverUrl: endpoint,
            headers,
          },
        },
      },
      cliCommand: null,
    };
  }

  if (normalized === "claude") {
    const defaultPath = path.join(process.cwd(), ".mcp.json");
    const serverEntry = {
      type: "http",
      url: endpoint,
      headers,
    };
    return {
      client: normalized,
      endpoint,
      defaultPath,
      serverName: "cliprelay-ai",
      serverEntry,
      config: {
        mcpServers: {
          "cliprelay-ai": serverEntry,
        },
      },
      cliCommand: `claude mcp add --transport http cliprelay-ai ${endpoint} --header "Authorization: Bearer ${token}"`,
    };
  }

  const defaultPath =
    normalized === "cursor"
      ? path.join(process.cwd(), ".cursor", "mcp.json")
      : path.join(process.cwd(), "mcp-config.json");

  const serverEntry = {
    url: endpoint,
    headers,
  };

  return {
    client: normalized,
    endpoint,
    defaultPath,
    serverName: "cliprelay-ai",
    serverEntry,
    config: {
      mcpServers: {
        "cliprelay-ai": serverEntry,
      },
    },
    cliCommand: null,
  };
}

export function writeMcpConfig(client = "cursor", { targetPath, apiKey, endpoint = MCP_ENDPOINT_URL } = {}) {
  const spec = getMcpConfig(client, { apiKey, endpoint });
  const dest = path.resolve(targetPath || spec.defaultPath);
  fs.mkdirSync(path.dirname(dest), { recursive: true });

  let existing = {};
  if (fs.existsSync(dest)) {
    const raw = fs.readFileSync(dest, "utf8").trim();
    if (raw) {
      try {
        existing = JSON.parse(raw);
      } catch (err) {
        throw new Error(`Existing file "${dest}" is not valid JSON: ${err.message}`);
      }
      if (!existing || typeof existing !== "object" || Array.isArray(existing)) {
        throw new Error(`Existing file "${dest}" must contain a JSON object.`);
      }
    }
  }

  const merged = {
    ...existing,
    mcpServers: {
      ...(existing.mcpServers && typeof existing.mcpServers === "object" ? existing.mcpServers : {}),
      [spec.serverName]: spec.serverEntry,
    },
  };

  fs.writeFileSync(dest, `${JSON.stringify(merged, null, 2)}\n`, "utf8");
  return { ...spec, writtenPath: dest, merged };
}
