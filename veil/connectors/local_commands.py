"""Narrow zero-latency local command matcher for explicit slash commands and unmistakable short UI triggers."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .base import AgentAction

KNOWN_SITES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "chatgpt": "https://chatgpt.com",
    "whatsapp": "https://web.whatsapp.com",
    "meet": "https://meet.google.com",
}

BROWSER_NAMES = ("chrome", "google chrome", "edge", "microsoft edge", "firefox", "brave", "opera")
DESKTOP_FIRST_APPS = {"whatsapp", "spotify", "discord", "telegram", "slack", "teams"}


@dataclass
class LocalCommandResult:
    handled: bool
    reply: str = ""
    actions: list[AgentAction] | None = None
    ui_command: str = ""


def resolve_web_url(target: str) -> str | None:
    low = target.strip().lower()
    if low in KNOWN_SITES:
        return KNOWN_SITES[low]
    if low.startswith(("http://", "https://")):
        return target.strip()
    if re.fullmatch(r"[a-z0-9.-]+\.(?:com|org|net|io|ai|dev|co|in|edu|gov)(?:/.*)?", low):
        return f"https://{target.strip()}"
    return None


def match_local_command(
    text: str,
    active_window: str = "",
    last_browser: str = "",
) -> LocalCommandResult:
    """Match ONLY explicit /slash commands or unmistakable 1-2 word Veil UI triggers.

    Never hijacks natural spoken sentences (those go straight to the active CLI).
    """
    raw = (text or "").strip()
    if not raw:
        return LocalCommandResult(handled=False)

    low = re.sub(r"[.!?,]+$", "", raw.lower().strip())

    # 1. Explicit /slash commands
    if low in {"/hide", "hide", "hide bar"}:
        return LocalCommandResult(handled=True, reply="Hidden to tray.", ui_command="hide")
    if low in {"/stealth on", "stealth on"}:
        return LocalCommandResult(handled=True, reply="Meeting stealth enabled.", ui_command="stealth_on")
    if low in {"/stealth off", "stealth off"}:
        return LocalCommandResult(handled=True, reply="Meeting stealth disabled.", ui_command="stealth_off")
    if low in {"/display on", "/display hybrid"}:
        return LocalCommandResult(handled=True, reply="Display access enabled (Hybrid).", ui_command="display_on")
    if low in {"/display off"}:
        return LocalCommandResult(handled=True, reply="Display access turned OFF.", ui_command="display_off")
    if low in {"/meet on"}:
        return LocalCommandResult(handled=True, reply="Meet Mode enabled.", ui_command="meeting_on")
    if low in {"/meet off"}:
        return LocalCommandResult(handled=True, reply="Meet Mode disabled.", ui_command="meeting_off")
    if low in {"/mute", "mute"}:
        return LocalCommandResult(handled=True, reply="", ui_command="mute")
    if low in {"/cancel", "cancel", "abort"}:
        return LocalCommandResult(handled=True, reply="Stopped.", ui_command="cancel")
    if low in {"/new", "/reset"}:
        return LocalCommandResult(handled=True, reply="Started a new conversation.", ui_command="new_task")
    if low in {"/numbers", "show numbers"}:
        return LocalCommandResult(handled=True, reply="Numbered controls shown.", ui_command="show_numbers")
    if low in {"/settings", "open settings"}:
        return LocalCommandResult(handled=True, reply="Opening settings.", ui_command="settings")
    if low in {"/voice", "/call"}:
        return LocalCommandResult(handled=True, reply="", ui_command="start_voice")

    # 2. Explicit numbered overlay click ("click 3" / "/click 3")
    m_num = re.fullmatch(r"/?(?:click|tap)\s+(?:number\s+)?(\d+)", low)
    if m_num:
        return LocalCommandResult(
            handled=True,
            reply=f"Clicking control {m_num.group(1)}.",
            actions=[AgentAction(action="click_number", target=m_num.group(1))],
        )

    # 3. Unambiguous 0ms UI shortcuts & single-target launches (never hijack multi-step phrases)
    if low in {"scroll down", "page down"}:
        return LocalCommandResult(handled=True, reply="Scrolled down.", actions=[AgentAction(action="scroll", delta=-4)])
    if low in {"scroll up", "page up"}:
        return LocalCommandResult(handled=True, reply="Scrolled up.", actions=[AgentAction(action="scroll", delta=4)])
    if low in {"new tab", "open new tab"}:
        return LocalCommandResult(handled=True, reply="Opened a new tab.", actions=[AgentAction(action="press", shortcut="ctrl+t")])
    if low in {"close tab", "close this tab"}:
        return LocalCommandResult(handled=True, reply="Closed the tab.", actions=[AgentAction(action="press", shortcut="ctrl+w")])

    m_open = re.fullmatch(r"(?:open|launch)\s+([a-z0-9 .:-]+)", low)
    if m_open:
        target = m_open.group(1).strip()
        fast_apps = {"chrome", "google chrome", "edge", "microsoft edge", "notepad", "calculator", "whatsapp", "spotify", "discord", "file explorer", "explorer"}
        if target in KNOWN_SITES:
            return LocalCommandResult(
                handled=True,
                reply=f"Opening {target}.",
                actions=[AgentAction(action="open_in_browser", target=KNOWN_SITES[target])],
            )
        if target in fast_apps:
            return LocalCommandResult(
                handled=True,
                reply=f"Opening {target}.",
                actions=[AgentAction(action="open", target=target)],
            )

    return LocalCommandResult(handled=False)
