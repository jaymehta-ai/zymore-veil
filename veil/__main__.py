"""CLI / python -m veil entry point."""

from __future__ import annotations

import sys

def main() -> int:
    if "--mcp" in sys.argv[1:]:
        from veil.mcp_server import run_mcp_stdio

        return run_mcp_stdio()

    from veil.win32.dpi import ensure_dpi_aware
    from veil.ui.app import VeilApplication

    ensure_dpi_aware()
    app = VeilApplication(sys.argv)
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
