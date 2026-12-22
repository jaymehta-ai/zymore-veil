"""Veil Lean CLI Harness core: Universal MCP Hub, Native CLI Runners, and Harness Engine."""

from .cli_runners import CLIStatus, detect_providers, list_all_models
from .engine import HarnessResult, VeilHarness
from .mcp_hub import MCP_CATALOG, install_mcp_all, list_all_mcps, remove_mcp_all

__all__ = [
    "CLIStatus",
    "HarnessResult",
    "MCP_CATALOG",
    "VeilHarness",
    "detect_providers",
    "install_mcp_all",
    "list_all_mcps",
    "list_all_models",
    "remove_mcp_all",
]
