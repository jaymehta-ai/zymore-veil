"""Built-in Veil MCP stdio server (`Veil --mcp` / `python -m veil --mcp`).

Zero Qt, Whisper, CUDA, or GUI imports. Stdout is strictly JSON-RPC 2.0; diagnostics go to stderr.
Exposes 7 raw desktop/annotation/profile/phone tools and enforces Display Access == off in code.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from . import __version__
from .config import VeilConfig, default_config_dir

PROTOCOL_VERSION = "2024-11-05"
DISPLAY_TOOLS = frozenset(
    {"veil_screenshot", "veil_ui_controls", "veil_desktop_act", "veil_cdp_eval", "veil_annotate"}
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "veil_screenshot",
        "description": (
            "Capture the user's current Windows screen at native full resolution (Veil stealth-hidden). "
            "Returns monitor origin, physical dimensions, DPI scale, and backend so pixel coordinates align 1:1."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "monitor": {"type": "integer", "description": "1-based monitor index (default 1)."},
            },
        },
    },
    {
        "name": "veil_ui_controls",
        "description": (
            "Inspect the active Windows window, focused element, bounded UI Automation controls "
            "(with exact pixel rects & centers), and Chrome DevTools (CDP) DOM elements."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "max_controls": {"type": "integer", "description": "Maximum UIA controls to return (default 40, max 60)."},
            },
        },
    },
    {
        "name": "veil_desktop_act",
        "description": (
            "Execute a single action or short batch (`actions`/`steps`, max 6: open, open_in_browser, click, "
            "double_click, right_click, move, click_control, type, press, hotkey, scroll, wait_ms). "
            "Waits locally for UI settle and returns foreground window, focused element, changed_bbox, "
            "and a fresh native-resolution screenshot in the same response."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "description": "Single-action shorthand (optional if actions/steps provided)."},
                "x": {"type": "number"},
                "y": {"type": "number"},
                "target": {"type": "string"},
                "text": {"type": "string"},
                "shortcut": {"type": "string"},
                "delta": {"type": "integer"},
                "ms": {"type": "integer"},
                "coord_space": {"type": "string", "enum": ["pixel", "absolute", "norm"]},
                "return_frame": {"type": "boolean", "description": "Attach fresh post-settle frame (default true)."},
                "frame_mode": {"type": "string", "enum": ["full", "changed_crop", "none"]},
                "actions": {
                    "type": "array",
                    "maxItems": 6,
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string"},
                            "target": {"type": "string"},
                            "text": {"type": "string"},
                            "shortcut": {"type": "string"},
                            "x": {"type": "number"},
                            "y": {"type": "number"},
                            "coord_space": {"type": "string", "enum": ["pixel", "absolute", "norm"]},
                            "delta": {"type": "integer"},
                            "ms": {"type": "integer"},
                            "risky": {"type": "boolean"},
                            "reason": {"type": "string"},
                        },
                        "required": ["action"],
                    },
                },
                "steps": {
                    "type": "array",
                    "maxItems": 6,
                    "items": {"type": "object"},
                },
            },
        },
    },
    {
        "name": "veil_cdp_eval",
        "description": "Control Chrome/Edge directly via Chrome DevTools Protocol (dom, navigate, click, type, press).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["dom", "navigate", "click", "type", "press"]},
                "url": {"type": "string"},
                "target": {"type": "string"},
                "text": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "veil_annotate",
        "description": (
            "Draw or clear stealth click-through visual guidance overlays on screen "
            "(circle, rect, arrow, dot, label; invisible to screen shares). "
            "Pass target_text to snap directly onto visible on-screen text via Windows OCR + UIA (<=3px precision), "
            "or provide coordinates (coord_space defaults to 'norm' 0..1000 across target monitor; pass 'pixel' for physical pixels)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "operation": {"type": "string", "enum": ["draw", "clear"], "default": "draw"},
                "target_text": {
                    "type": "string",
                    "description": "Visible text/label on screen to locate via Windows OCR + UIA and highlight accurately.",
                },
                "coord_space": {"type": "string", "enum": ["norm", "pixel"], "default": "norm"},
                "ttl_ms": {"type": "integer", "description": "Auto-fade duration in ms (default 6000; 0 to persist)."},
                "monitor": {"type": "integer", "description": "1-based monitor index (default active monitor)."},
                "shapes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string", "enum": ["circle", "rect", "arrow", "dot", "pointer", "label"]},
                            "target_text": {"type": "string"},
                            "x": {"type": "number"},
                            "y": {"type": "number"},
                            "r": {"type": "number"},
                            "w": {"type": "number"},
                            "h": {"type": "number"},
                            "x1": {"type": "number"},
                            "y1": {"type": "number"},
                            "x2": {"type": "number"},
                            "y2": {"type": "number"},
                            "label": {"type": "string"},
                            "text": {"type": "string"},
                            "color": {"type": "string"},
                            "width": {"type": "integer"},
                        },
                        "required": ["type"],
                    },
                },
            },
            "required": [],
        },
    },
    {
        "name": "veil_get_profile",
        "description": "Retrieve the user's local Personal Context & Profile (%APPDATA%\\Veil\\profile.md).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "veil_call_user",
        "description": "Ring or send a push notification to the user's paired CallVeil phone app.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "Short reason shown on the incoming call or notification."},
                "mode": {"type": "string", "enum": ["ring", "notify"]},
            },
            "required": ["reason"],
        },
    },
]


def _normalize_desktop_steps(args: dict[str, Any]) -> list[dict[str, Any]]:
    raw_list = args.get("actions") if isinstance(args.get("actions"), list) else args.get("steps")
    if isinstance(raw_list, list) and raw_list:
        return [s for s in raw_list if isinstance(s, dict)][:6]
    if args.get("action"):
        return [dict(args)]
    return []


def _call_bridge(method: str, params: dict[str, Any], bridge_file: Path | None = None) -> dict[str, Any] | None:
    bf = bridge_file or (default_config_dir() / "mcp_bridge.json")
    if not bf.is_file():
        return None
    try:
        info = json.loads(bf.read_text(encoding="utf-8"))
        url = str(info.get("url") or "")
        token = str(info.get("token") or "")
        if not url or not token:
            return None
        if method == "desktop_act":
            n_steps = max(1, len(_normalize_desktop_steps(params)))
            req_timeout = 135.0 * n_steps
        else:
            req_timeout = 30.0
        req_params = dict(params)
        req_params["_deadline_ts"] = time.time() + req_timeout - 2.0
        internal_tok = os.environ.get("VEIL_MCP_INTERNAL_TOKEN", "")
        caller_id = os.environ.get("VEIL_MCP_CALLER_ID", "")
        if internal_tok:
            req_params["_internal_token"] = internal_tok
        if caller_id:
            req_params["_caller_id"] = caller_id
        with httpx.Client(timeout=req_timeout, trust_env=False) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {token}"},
                json={"method": method, "params": req_params},
            )
            data = resp.json()
            if not data.get("ok"):
                raise RuntimeError(data.get("error") or "Veil bridge error")
            return data.get("result") or {}
    except httpx.ConnectError:
        return None
    except httpx.TimeoutException as exc:
        raise RuntimeError(f"Veil bridge request timed out ({method}); not retrying standalone.") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Veil bridge communication error ({method}): {exc}") from exc


def _standalone_dispatch(name: str, args: dict[str, Any]) -> dict[str, Any]:
    cfg = VeilConfig.load()
    if name in DISPLAY_TOOLS and not cfg.display_access_enabled:
        return {"blocked": True, "reason": "Display access is turned off"}

    if name == "veil_get_profile":
        return {"profile": cfg.format_personal_context(), "agent_name": cfg.agent_name}

    if name == "veil_annotate":
        return {"ok": False, "gui_required": True, "reason": "Veil GUI must be running to draw stealth annotations."}

    if name == "veil_screenshot":
        from .win32.screen import ScreenCapture, format_display_spec

        cap = ScreenCapture()
        try:
            shot = cap.capture(monitor_index=int(args.get("monitor") or cfg.target_monitor or 1))
            return {
                "image_b64": shot.jpeg_base64,
                "monitor": shot.monitor_index,
                "width": shot.width,
                "height": shot.height,
                "origin": [shot.left, shot.top],
                "dpi_scale_pct": shot.dpi_scale_pct,
                "backend": shot.backend,
                "coord_space": "pixel",
                "display_spec": format_display_spec(shot),
            }
        finally:
            cap.close()

    if name == "veil_ui_controls":
        from .win32.cdp import CDPClient
        from .win32.uia import WindowsUIA

        uia = WindowsUIA()
        max_ctrl = max(1, min(60, int(args.get("max_controls") or 40)))
        title, ctrls = uia.list_controls(max_controls=max_ctrl, timeout_sec=0.45)
        focused = uia.focused_element_info()
        cdp = CDPClient(port=cfg.cdp_port).dom_summary(max_items=24) if cfg.enable_cdp else None
        return {
            "active_window": title,
            "focused_element": focused,
            "controls": [c.to_dict() for c in ctrls[:max_ctrl]],
            "cdp": cdp,
        }

    if name == "veil_cdp_eval":
        from .win32.cdp import CDPClient

        cdp = CDPClient(port=cfg.cdp_port)
        act = str(args.get("action") or "dom").lower()
        if act == "navigate":
            return {"message": cdp.navigate(str(args.get("url") or ""))}
        if act == "click":
            return {"message": cdp.click_label(str(args.get("target") or ""))}
        if act == "type":
            cdp.type_text(str(args.get("text") or ""), submit=False)
            return {"message": "Typed via Chrome CDP."}
        if act == "press":
            return {"message": cdp.press_key(str(args.get("target") or args.get("text") or "enter"))}
        return {"cdp": cdp.dom_summary(max_items=32)}

    if name == "veil_desktop_act":
        from .connectors.router import AgentRouter

        router = AgentRouter(cfg)
        steps = _normalize_desktop_steps(args)
        try:
            return router.execute_batch_actions(
                steps,
                coord_space=str(args.get("coord_space") or "pixel"),
                return_frame=bool(args.get("return_frame", True)),
                frame_mode=str(args.get("frame_mode") or "full"),
                confirm_fn=(lambda _desc: False) if cfg.permission_mode != "bypass" else None,
            )
        finally:
            router.close()

    if name == "veil_call_user":
        from .call_agent import CallVeilClient

        mode = str(args.get("mode") or "").strip().lower() or None
        return CallVeilClient(cfg).ring_phone(str(args.get("reason") or ""), mode=mode)

    raise RuntimeError(f"Unknown MCP tool: '{name}'")


def handle_tool_call(name: str, args: dict[str, Any], bridge_file: Path | None = None) -> dict[str, Any]:
    method = name.removeprefix("veil_")
    res = _call_bridge(method, args, bridge_file=bridge_file)
    if res is None:
        res = _standalone_dispatch(name, args)

    if name in {"veil_screenshot", "veil_desktop_act"} and res.get("image_b64") and not res.get("blocked"):
        content: list[dict[str, Any]] = [
            {"type": "image", "data": res["image_b64"], "mimeType": "image/jpeg"},
        ]
        meta = {k: v for k, v in res.items() if k != "image_b64"}
        if meta:
            content.append({"type": "text", "text": json.dumps(meta, ensure_ascii=False)})
        return {"content": content}
    return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}]}


def handle_rpc_request(req: dict[str, Any], bridge_file: Path | None = None) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = str(req.get("method") or "")
    params = req.get("params") or {}
    if method == "notifications/initialized" or req_id is None:
        return None
    try:
        if method == "initialize":
            result = {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "veil", "version": __version__},
            }
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            result = handle_tool_call(
                str(params.get("name") or ""),
                params.get("arguments") or {},
                bridge_file=bridge_file,
            )
        else:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
        return {"jsonrpc": "2.0", "id": req_id, "result": result}
    except Exception as exc:
        print(f"[veil-mcp] error in {method}: {exc}", file=sys.stderr, flush=True)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"isError": True, "content": [{"type": "text", "text": str(exc)}]},
        }


def run_mcp_stdio(stdin: Any = None, stdout: Any = None, bridge_file: Path | None = None) -> int:
    inp = stdin or sys.stdin
    out = stdout or sys.stdout
    if inp is None or out is None:
        return 0
    try:
        for line in inp:
            s = line.strip()
            if not s:
                continue
            try:
                req = json.loads(s)
            except json.JSONDecodeError:
                continue
            resp = handle_rpc_request(req, bridge_file=bridge_file)
            if resp is not None:
                try:
                    out.write(json.dumps(resp, ensure_ascii=False) + "\n")
                    out.flush()
                except (BrokenPipeError, OSError, ValueError):
                    return 0
    except (BrokenPipeError, OSError, ValueError):
        return 0
    return 0
