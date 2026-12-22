"""Veil CLI Harness & MCP Server entrypoint."""

from __future__ import annotations

import sys


def main() -> int:
    if "--mcp" in sys.argv:
        from .mcp_server import run_mcp_stdio_server

        run_mcp_stdio_server()
        return 0
    from .ui.app import VeilApplication

    return VeilApplication(sys.argv).run()


if __name__ == "__main__":
    raise SystemExit(main())
