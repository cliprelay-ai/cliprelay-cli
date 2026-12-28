"""ClipRelay AI zero-dependency Python CLI and synchronous SDK."""

from .catalog import (
    DEFAULT_BASE_URL,
    MCP_ENDPOINT_URL,
    OFFLINE_MODEL_SNAPSHOT,
    PUBLIC_PRICING_PATH,
    find_model,
    list_catalog_models,
    load_catalog,
    merge_live_pricing_catalog,
    normalize_resolution_token,
)
from .client import ClipRelayClient, ClipRelayError
from .mcp import SUPPORTED_MCP_CLIENTS, get_mcp_config, write_mcp_config
from .quote import estimate_quote, format_usd

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "DEFAULT_BASE_URL",
    "MCP_ENDPOINT_URL",
    "PUBLIC_PRICING_PATH",
    "OFFLINE_MODEL_SNAPSHOT",
    "SUPPORTED_MCP_CLIENTS",
    "ClipRelayClient",
    "ClipRelayError",
    "find_model",
    "list_catalog_models",
    "load_catalog",
    "merge_live_pricing_catalog",
    "normalize_resolution_token",
    "estimate_quote",
    "format_usd",
    "get_mcp_config",
    "write_mcp_config",
]
