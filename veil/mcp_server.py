"""Built-in Veil MCP stdio server (`Veil.exe --mcp` / `python -m veil --mcp`) with live GUI bridge & standalone fallback."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from .config import VeilConfig, default_config_dir

PROTOCOL_VERSION = "2024-11-05"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "veil_screenshot",
        "description": "Capture the user's current Windows screen (stealth-hidden Veil) and optionally pin it as a design reference.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "monitor": {"type": "integer", "description": "1-based monitor index (default 1)."},
                "save_reference": {"type": "boolean", "description": "Pin this screenshot into Veil's design reference gallery."},
                "label": {"type": "string", "description": "Optional label when saving as reference."},
            },
        },
    },
    {
        "name": "veil_ui_controls",
        "description": "Inspect the active Windows window, UI Automation controls, and Chrome DevTools (CDP) live DOM elements.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "veil_desktop_act",
        "description": "Execute desktop/browser actions on the user's PC (open, open_in_browser, click, click_control, type, press, scroll, wait).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "steps": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string"},
                            "target": {"type": "string"},
                            "text": {"type": "string"},
                            "shortcut": {"type": "string"},
                            "x": {"type": "number"},
                            "y": {"type": "number"},
                            "delta": {"type": "integer"},
                            "risky": {"type": "boolean"},
                            "reason": {"type": "string"},
                        },
                        "required": ["action"],
                    },
                }
            },
            "required": ["steps"],
        },
    },
    {
        "name": "veil_cdp_eval",
        "description": "Control Chrome/Edge directly via Chrome DevTools Protocol (navigate, click, type, press, or dom).",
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
        "name": "veil_notify",
        "description": "Show a notification on Veil's floating bar and speak it aloud via Veil TTS (requires Veil GUI running for TTS/toast).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {"type": "string"},
                "speak": {"type": "boolean", "description": "Speak aloud if Veil is not muted (default true)."},
            },
            "required": ["message"],
        },
    },
    {
        "name": "veil_ask_user",
        "description": "Ask the user for yes/no approval via Veil's approval dialog (requires Veil GUI running) and return {approved: bool}.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
            },
            "required": ["question"],
        },
    },
    {
        "name": "veil_get_profile",
        "description": "Retrieve the user's Personal Context & Autofill Profile (name, email, phone, notes) stored in Veil.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "veil_memory_search",
        "description": "Search Veil's local SurrealDB agentic RAG memory for facts, preferences, and past episodes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "veil_memory_remember",
        "description": "Store or update a durable fact or preference in Veil's local SurrealDB agentic memory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fact": {"type": "string"},
                "key": {"type": "string"},
                "category": {"type": "string"},
            },
            "required": ["fact"],
        },
    },
    {
        "name": "veil_memory_forget",
        "description": "Delete matching facts from Veil's local SurrealDB agentic memory.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "veil_call_user",
        "description": "Ring or send a push notification to the user's paired CallVeil phone app (callveil.zymore.tech).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "Short reason shown on the incoming call or notification."},
                "mode": {"type": "string", "enum": ["ring", "notify"], "description": "Use 'ring' for a live call or 'notify' for a silent phone notification."},
            },
            "required": ["reason"],
        },
    },
]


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
            n_steps = max(1, len(params.get("steps") or []))
            req_timeout = 135.0 * n_steps
        elif method == "ask_user":
            req_timeout = 135.0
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
        # Bypass system HTTP_PROXY/HTTPS_PROXY env vars for localhost (127.0.0.1) bridge calls.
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
        # Bridge process is not running; allow standalone fallback.
        return None
    except httpx.TimeoutException as exc:
        raise RuntimeError(f"Veil bridge request timed out ({method}); not retrying standalone.") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Veil bridge communication error ({method}): {exc}") from exc


def _standalone_dispatch(name: str, args: dict[str, Any]) -> dict[str, Any]:
    cfg = VeilConfig.load()
    if name == "veil_get_profile":
        return {"profile": cfg.format_personal_context(), "agent_name": cfg.agent_name}
    if name == "veil_screenshot":
        from .win32.screen import ScreenCapture, format_display_spec

        cap = ScreenCapture()
        shot = cap.capture(monitor_index=int(args.get("monitor") or cfg.target_monitor or 1))
        return {
            "image_b64": shot.jpeg_base64,
            "display_spec": format_display_spec(shot, quality=cfg.screenshot_quality),
        }
    if name == "veil_ui_controls":
        from .win32.cdp import CDPClient
        from .win32.uia import WindowsUIA

        uia = WindowsUIA()
        title, ctrls = uia.list_controls(max_items=24, timeout_sec=0.35)
        cdp = CDPClient(port=cfg.cdp_port).dom_summary(max_items=24)
        return {
            "active_window": title,
            "controls": [f"[{c.index}] {c.role}: {c.name}" for c in ctrls[:24]],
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
        from .connectors.base import AgentAction
        from .connectors.router import AgentRouter

        router = AgentRouter(cfg)
        active_win = router._active_title()
        results: list[str] = []
        try:
            for raw in args.get("steps") or []:
                act = AgentAction(
                    action=str(raw.get("action") or ""),
                    x=raw.get("x"),
                    y=raw.get("y"),
                    text=str(raw.get("text") or ""),
                    shortcut=str(raw.get("shortcut") or ""),
                    target=str(raw.get("target") or ""),
                    delta=int(raw.get("delta") or 0),
                    risky=bool(raw.get("risky", False)),
                    reason=str(raw.get("reason") or ""),
                )
                if act.risky and cfg.permission_mode != "turbo":
                    return {"cancelled": True, "gui_required": True, "executed": results}
                msg = router._execute_action(act, shot=None, active_window=active_win)
                results.append(msg or act.action)
            return {"executed": results}
        finally:
            router.close()
    if name == "veil_ask_user":
        return {"gui_required": True, "approved": False, "question": str(args.get("question") or "")}
    if name == "veil_call_user":
        from .call_agent import CallVeilClient

        mode = str(args.get("mode") or "").strip().lower() or None
        return CallVeilClient(cfg).ring_phone(str(args.get("reason") or ""), mode=mode)
    if name == "veil_notify":
        return {"gui_required": True, "notified": False, "message": f"(Veil GUI closed) {args.get('message', '')}"}
    if name in {"veil_memory_search", "veil_memory_remember", "veil_memory_forget"}:
        from .memory import AgentMemoryStore

        mem = AgentMemoryStore()
        try:
            if name == "veil_memory_search":
                return {"hits": mem.search_memory(str(args.get("query") or ""), limit=int(args.get("limit") or 5))}
            if name == "veil_memory_forget":
                return {"removed": mem.forget_fact(str(args.get("query") or ""))}
            fact = str(args.get("fact") or "").strip()
            key = str(args.get("key") or f"cli_{fact[:32]}")
            mem.upsert_fact(key, fact, category=str(args.get("category") or "cli_fact"))
            return {"stored": True, "key": key}
        finally:
            mem.close()
    raise RuntimeError(f"Tool '{name}' requires Veil GUI running or valid standalone arguments.")


def handle_tool_call(name: str, args: dict[str, Any], bridge_file: Path | None = None) -> dict[str, Any]:
    method = name.removeprefix("veil_")
    res = _call_bridge(method, args, bridge_file=bridge_file)
    if res is None:
        res = _standalone_dispatch(name, args)

    if name == "veil_screenshot" and res.get("image_b64"):
        content: list[dict[str, Any]] = [
            {"type": "image", "data": res["image_b64"], "mimeType": "image/jpeg"},
        ]
        meta = {k: v for k, v in res.items() if k != "image_b64"}
        if meta:
            content.append({"type": "text", "text": json.dumps(meta)})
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
                "serverInfo": {"name": "veil", "version": "0.2.5"},
            }
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            result = handle_tool_call(str(params.get("name") or ""), params.get("arguments") or {}, bridge_file=bridge_file)
        else:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
        return {"jsonrpc": "2.0", "id": req_id, "result": result}
    except Exception as exc:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"isError": True, "content": [{"type": "text", "text": str(exc)}]},
        }


def run_mcp_stdio(stdin: Any = None, stdout: Any = None, bridge_file: Path | None = None) -> int:
    inp = stdin or sys.stdin
    out = stdout or sys.stdout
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
            out.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out.flush()
    return 0
