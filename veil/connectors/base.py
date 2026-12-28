"""Minimal action schemas, session context header, and REST-only JSON parser."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentAction:
    action: str  # click | double_click | right_click | move | type | press | scroll | open | open_in_browser | click_control | click_number | wait | call_user
    x: float | None = None
    y: float | None = None
    coord_space: str = "pixel"  # pixel | absolute | norm
    text: str = ""
    shortcut: str = ""
    target: str = ""
    delta: int = 0
    risky: bool = False
    reason: str = ""


@dataclass
class AgentTurn:
    reply: str = ""
    actions: list[AgentAction] = field(default_factory=list)
    done: bool = True


@dataclass(frozen=True)
class ProviderStatus:
    id: str
    name: str
    available: bool
    detail: str


def build_session_context_header(
    *,
    profile_text: str = "",
    display_mode: str = "hybrid",
    agent_name: str = "Veil",
    user_name: str = "",
) -> str:
    """Minimal context header sent ONCE per CLI session (user name + personal context + zero meta-narration)."""
    who = (agent_name or "Veil").strip()
    mode_label = (
        "OFF (display tools blocked)"
        if display_mode == "off"
        else (
            "HYBRID — screen & browser control is ENABLED via Veil MCP tools: "
            "veil_screenshot, veil_ui_controls, veil_desktop_act, veil_cdp_eval, veil_annotate "
            "(in Codex, call them via functions.exec as tools.mcp__veil__veil_screenshot, "
            "tools.mcp__veil__veil_ui_controls, tools.mcp__veil__veil_desktop_act, etc.; "
            "do NOT use cua_repl for screen/browser access)."
        )
    )
    lines = [
        f"[Veil Context] Assistant: {who}. Display Access: {mode_label}.",
        "Speak and respond directly with zero meta-narration: never say 'Okay, I am greeting you now', 'To do X, I will...', or announce internal tool checks/steps before acting. Perform the task and reply naturally when done.",
        "Complete every requested step end-to-end and verify the actual post-action state (foreground window / focused element) before finishing.",
    ]
    if user_name.strip():
        lines.append(f"Address the user as: {user_name.strip()}.")
    if profile_text.strip():
        lines.append(profile_text.strip())
    return "\n".join(lines)


def build_startup_greeting_prompt(user_name: str = "") -> str:
    """Direct spoken greeting prompt for live voice startup (zero meta-narration)."""
    addr = (user_name or "").strip()
    phrase = f"Hi {addr}, how are you?" if addr else "Hi, how are you?"
    return (
        f"[Veil Context] Say ONLY this greeting directly out loud right now, nothing before or after it: \"{phrase}\" "
        "Do NOT narrate, announce, or preface it (never say 'Okay, I'm greeting you now' or 'To do X, I'll...')."
    )


def build_meet_context_event(active: bool, display_mode: str = "hybrid") -> str:
    """Single concise context event sent on Meet Mode toggle ON/OFF."""
    if not active:
        return "[Veil Context] Mode: NORMAL"
    disp = "Display Access is OFF (text-only interview help)." if display_mode == "off" else "Display Access is HYBRID."
    return (
        "[Veil Context] Mode: LIVE_MEET (mock interview active). "
        "[INTERVIEWER / MEETING] lines are meeting audio; [USER] lines are direct requests to you. "
        f"Answer concisely for the stealth HUD. {disp}"
    )


# Minimal JSON schema prompt used ONLY for stateless direct REST providers (gemini, openai, openrouter, ollama).
REST_SYSTEM_PROMPT = (
    "You are Veil, a Windows desktop assistant with a calm, concise JARVIS-like tone. "
    "Return a JSON object: "
    '{"reply": "concise response", "done": true|false, "actions": ['
    '{"action": "open|open_in_browser|click|double_click|right_click|move|click_control|type|press|scroll|wait|call_user", '
    '"x": pixel_x, "y": pixel_y, "coord_space": "pixel", "text": "", "shortcut": "", "target": "", "delta": 0, "risky": false, "reason": ""}'
    "]}. Set risky=true before sending messages/emails, deleting files, submitting forms, or paying."
)


def build_system_prompt(compact: bool = False, agent_name: str = "Veil", speech_mode: str = "all") -> str:
    """Minimal prompt strictly for stateless REST providers."""
    who = (agent_name or "Veil").strip()
    return f"Your name is {who}. {REST_SYSTEM_PROMPT}"


def build_meet_prompt(agent_name: str = "Veil") -> str:
    """Minimal Meet Mode prompt for stateless REST providers."""
    who = (agent_name or "Veil").strip()
    return (
        f"Your name is {who} (Meet Copilot for mock interviews). "
        "Give a fast, concise answer formatted with **Answer:** and **Key Tip:**."
    )


SYSTEM_PROMPT = build_system_prompt()


def format_controls_context(
    window_title: str,
    controls: list[Any],
    max_items: int = 40,
    display_spec: str = "",
) -> str:
    """Format active window + UIA controls with explicit physical pixel coordinates."""
    lines: list[str] = []
    if display_spec:
        lines.append(display_spec)
    lines.append(f"Active window: {window_title or '(unknown)'}")
    if controls:
        lines.append("Visible UIA controls (physical pixel centers):")
        for c in controls[:max_items]:
            cx, cy = getattr(c, "center", (0, 0))
            lines.append(f"- [{c.index}] {c.role}: {c.name!r} at px({cx},{cy})")
    return "\n".join(lines)


def _extract_json_dict(cleaned: str) -> dict[str, Any] | None:
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    for block in re.findall(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned):
        try:
            obj = json.loads(block.strip())
            if isinstance(obj, dict) and ("actions" in obj or "reply" in obj):
                return obj
        except json.JSONDecodeError:
            continue

    decoder = json.JSONDecoder()
    pos = 0
    while True:
        idx = cleaned.find("{", pos)
        if idx < 0:
            break
        try:
            obj, end = decoder.raw_decode(cleaned, idx)
            if isinstance(obj, dict) and ("actions" in obj or "reply" in obj):
                return obj
            pos = end
        except json.JSONDecodeError:
            pos = idx + 1
    return None


def parse_agent_turn(raw_text: str) -> AgentTurn:
    """Extract structured AgentTurn JSON for REST providers, with safe plain-text fallback."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return AgentTurn(reply="", actions=[], done=True)

    data = _extract_json_dict(cleaned)
    if data is None:
        return AgentTurn(reply=cleaned, actions=[], done=True)

    actions: list[AgentAction] = []
    for item in data.get("actions") or []:
        if not isinstance(item, dict):
            continue
        act = str(item.get("action") or "").strip().lower()
        if not act:
            continue
        actions.append(
            AgentAction(
                action=act,
                x=_opt_float(item.get("x")),
                y=_opt_float(item.get("y")),
                coord_space=str(item.get("coord_space") or "pixel"),
                text=str(item.get("text") or ""),
                shortcut=str(item.get("shortcut") or ""),
                target=str(item.get("target") or ""),
                delta=_opt_int(item.get("delta"), 0),
                risky=_opt_bool(item.get("risky"), False),
                reason=str(item.get("reason") or ""),
            )
        )

    reply = str(data.get("reply") or "").strip()
    done = _opt_bool(data.get("done"), default=(len(actions) == 0))
    return AgentTurn(reply=reply, actions=actions, done=done)


def _opt_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _opt_int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return default


def _opt_bool(val: Any, default: bool = False) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        low = val.strip().lower()
        if low in {"true", "1", "yes"}:
            return True
        if low in {"false", "0", "no", ""}:
            return False
    return bool(val)
