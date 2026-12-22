"""Zero-latency local command matcher with smart web/browser context linking."""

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
    "reddit": "https://www.reddit.com",
    "linkedin": "https://www.linkedin.com",
    "instagram": "https://www.instagram.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "netflix": "https://www.netflix.com",
    "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com",
    "drive": "https://drive.google.com",
    "google drive": "https://drive.google.com",
    "docs": "https://docs.google.com",
    "google docs": "https://docs.google.com",
    "notion": "https://www.notion.so",
    "whatsapp": "https://web.whatsapp.com",
    "meet": "https://meet.google.com",
    "google meet": "https://meet.google.com",
}

BROWSER_NAMES = ("chrome", "google chrome", "edge", "microsoft edge", "firefox", "brave", "opera")
DESKTOP_FIRST_APPS = {"whatsapp", "spotify", "discord", "telegram", "slack", "teams"}


@dataclass
class LocalCommandResult:
    handled: bool
    reply: str = ""
    actions: list[AgentAction] | None = None
    ui_command: str = ""  # hide | show_numbers | stealth_on | stealth_off | mute | meeting_on | meeting_off | settings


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
    raw = text.strip()
    low = re.sub(r"[.!?,]+$", "", raw.lower().strip())
    # Strip polite filler so "can you open Chrome please" hits the 0ms local fast-path instead of calling the LLM
    low = re.sub(
        r"^(?:(?:okay|ok|alright|so|please|can you|could you|would you|will you|hey|just)[\s,]+)+",
        "",
        low,
    ).strip()
    low = re.sub(r"\s+(?:please|for me|right now|now)$", "", low).strip()
    raw = re.sub(
        r"^(?:(?:okay|ok|alright|so|please|can you|could you|would you|will you|hey|just)[\s,]+)+",
        "",
        raw,
        flags=re.IGNORECASE,
    ).strip()
    raw = re.sub(r"\s+(?:please|for me|right now|now)([.!?]*)$", r"\1", raw, flags=re.IGNORECASE).strip()

    # Veil UI, Stealth, & Meeting Audio commands
    if low in {"hide", "hide bar", "go to background", "background mode", "minimize"}:
        return LocalCommandResult(handled=True, reply="Moving to the background.", ui_command="hide")
    if low in {
        "maximize veil",
        "maximize yourself",
        "maximize dashboard",
        "maximize workspace",
        "open veil",
        "open veil workspace",
        "show veil workspace",
        "show dashboard",
    }:
        return LocalCommandResult(handled=True, reply="Maximized Veil Workspace.", ui_command="maximize_veil")
    if low in {"minimize veil", "minimize yourself", "minimize dashboard", "minimize workspace"}:
        return LocalCommandResult(handled=True, reply="Minimized Veil Workspace.", ui_command="minimize_veil")
    if low in {"stealth on", "hide from meeting", "hide from stream", "enable stealth"}:
        return LocalCommandResult(handled=True, reply="Meeting stealth enabled.", ui_command="stealth_on")
    if low in {"stealth off", "disable stealth", "show in stream"}:
        return LocalCommandResult(handled=True, reply="Meeting stealth disabled.", ui_command="stealth_off")
    if low in {"listen to meeting", "meeting audio on", "hear meeting", "hear output"}:
        return LocalCommandResult(handled=True, reply="Now listening to meeting audio.", ui_command="meeting_on")
    if low in {"stop meeting audio", "meeting audio off", "stop hearing meeting"}:
        return LocalCommandResult(handled=True, reply="Stopped listening to meeting audio.", ui_command="meeting_off")
    if low in {"mute", "stop speaking", "be quiet", "quiet", "shut up", "silence"}:
        return LocalCommandResult(handled=True, reply="", ui_command="mute")
    if low in {"cancel", "stop task", "abort", "never mind"}:
        return LocalCommandResult(handled=True, reply="Stopped.", ui_command="cancel")
    if low in {
        "new task",
        "start new task",
        "start a new task",
        "reset task",
        "reset memory",
        "clear memory",
        "forget previous",
        "forget previous task",
    }:
        return LocalCommandResult(handled=True, reply="Started a new task session. Memory cleared.", ui_command="new_task")
    if low in {"show numbers", "number controls", "numbers"}:
        return LocalCommandResult(handled=True, reply="Numbered controls shown.", ui_command="show_numbers")
    if low in {
        "pin reference",
        "pin this reference",
        "take reference",
        "take a reference",
        "save reference",
        "save this reference",
        "save this as a reference",
        "take reference screenshot",
        "take this reference screenshot",
        "take a screenshot of this",
        "take screenshot of this",
        "look at this and take this as a reference",
        "take this as a reference",
        "reference mode on",
        "enable reference mode",
        "capture reference",
        "add reference",
    }:
        return LocalCommandResult(handled=True, reply="Reference Mode ON — pinned screenshot.", ui_command="pin_reference")
    if low in {"clear references", "clear reference", "forget references", "remove references", "reference mode off", "disable reference mode"}:
        return LocalCommandResult(handled=True, reply="Cleared pinned references.", ui_command="clear_references")
    if low in {
        "cut the call",
        "cut call",
        "end call",
        "end the call",
        "hang up",
        "hang up the call",
        "disconnect call",
        "drop the call",
    }:
        return LocalCommandResult(handled=True, reply="Ending the call.", ui_command="end_call")
    if low in {"settings", "open settings"}:
        return LocalCommandResult(handled=True, reply="Opening settings.", ui_command="settings")
    if low in {
        "start dictation",
        "dictation on",
        "enable dictation",
        "dictate",
        "dictation mode",
        "start dictating",
    }:
        return LocalCommandResult(
            handled=True,
            reply="Live dictation on. Speak naturally and words type as you talk.",
            ui_command="dictation_on",
        )
    if low in {
        "stop dictation",
        "dictation off",
        "disable dictation",
        "stop dictating",
        "exit dictation",
    }:
        return LocalCommandResult(handled=True, reply="Live dictation off.", ui_command="dictation_off")
    if low in {
        "conversation mode on",
        "continuous listening",
        "continuous listening on",
        "start conversation",
        "conversation on",
        "enable conversation mode",
        "stay awake",
    }:
        return LocalCommandResult(
            handled=True,
            reply="Continuous conversation mode on with a five-minute idle countdown.",
            ui_command="conversation_on",
        )
    if low in {
        "conversation mode off",
        "continuous listening off",
        "conversation off",
    }:
        return LocalCommandResult(
            handled=True,
            reply="Conversation mode disabled.",
            ui_command="conversation_off",
        )
    if low in {
        "stop conversation",
        "end conversation",
        "go to sleep",
        "standby",
        "stop listening",
    }:
        return LocalCommandResult(
            handled=True,
            reply="",
            ui_command="standby",
        )

    # Click numbered control from overlay
    m_num = re.fullmatch(r"(?:click|press|select|tap)\s+(?:number\s+)?(\d+)", low)
    if m_num:
        return LocalCommandResult(
            handled=True,
            reply=f"Clicking control {m_num.group(1)}.",
            actions=[AgentAction(action="click_number", target=m_num.group(1))],
        )

    if low in {
        "open a new tab",
        "open new tab",
        "new tab",
        "open tab",
        "open a tab",
        "create a new tab",
    }:
        return LocalCommandResult(
            handled=True,
            reply="Opened a new tab.",
            actions=[AgentAction(action="new_tab")],
        )
    if low in {"close tab", "close this tab", "close the tab", "close current tab"}:
        return LocalCommandResult(
            handled=True,
            reply="Closed the tab.",
            actions=[AgentAction(action="browser_shortcut", shortcut="ctrl+w")],
        )
    if low in {"next tab", "switch tab"}:
        return LocalCommandResult(
            handled=True,
            reply="Switched to next tab.",
            actions=[AgentAction(action="browser_shortcut", shortcut="ctrl+tab")],
        )
    if low in {"previous tab", "prev tab"}:
        return LocalCommandResult(
            handled=True,
            reply="Switched to previous tab.",
            actions=[AgentAction(action="browser_shortcut", shortcut="ctrl+shift+tab")],
        )
    if low in {"reopen closed tab", "reopen tab"}:
        return LocalCommandResult(
            handled=True,
            reply="Reopened closed tab.",
            actions=[AgentAction(action="browser_shortcut", shortcut="ctrl+shift+t")],
        )

    # Scrolling
    if low in {"scroll down", "page down", "down"}:
        return LocalCommandResult(
            handled=True,
            reply="Scrolled down.",
            actions=[AgentAction(action="scroll", delta=4)],
        )
    if low in {"scroll up", "page up", "up"}:
        return LocalCommandResult(
            handled=True,
            reply="Scrolled up.",
            actions=[AgentAction(action="scroll", delta=-4)],
        )

    # Opening websites inside an explicit browser ("open youtube in chrome")
    m_open_in = re.fullmatch(
        r"(?:open|launch|go to)\s+(.+?)\s+in\s+(chrome|google chrome|edge|microsoft edge|firefox|brave)",
        raw,
        flags=re.IGNORECASE,
    )
    if m_open_in:
        site = m_open_in.group(1).strip()
        web_url = resolve_web_url(site)
        if web_url is not None:
            return LocalCommandResult(
                handled=True,
                reply=f"Opening {site} in {m_open_in.group(2).strip()}.",
                actions=[AgentAction(action="open_in_browser", target=web_url)],
            )

    # Opening websites, apps, or folders (with browser context awareness!)
    m_open = re.fullmatch(r"(?:open|launch|start|go to)\s+(.+)", raw, flags=re.IGNORECASE)
    if m_open:
        explicit_local_app = bool(
            re.search(
                r"\b(?:app|application|program|software)\b|\b(?:in|inside|on)\s+(?:my\s+)?(?:laptop|pc|computer|desktop|windows)\b",
                raw,
                flags=re.IGNORECASE,
            )
        )
        in_browser = bool(last_browser) or any(b in active_window.lower() for b in BROWSER_NAMES)
        target = m_open.group(1).strip().rstrip(".!?")
        target = re.sub(r"^(?:the|a|an|my|our|this|that)\s+", "", target, flags=re.IGNORECASE).strip()
        target = re.sub(
            r"\s+(?:app|application|program|software|window)(?:\s+(?:in|inside|on)\s+(?:my\s+)?(?:laptop|pc|computer|desktop|windows))?$",
            "",
            target,
            flags=re.IGNORECASE,
        ).strip()
        target = re.sub(
            r"\s+(?:in|inside|on)\s+(?:my\s+)?(?:laptop|pc|computer|desktop|windows)$",
            "",
            target,
            flags=re.IGNORECASE,
        ).strip()
        if not re.search(r"\b(and|then|for)\b", target, flags=re.IGNORECASE):
            web_url = resolve_web_url(target)
            if target.lower() in DESKTOP_FIRST_APPS:
                if in_browser and not explicit_local_app and web_url is not None:
                    return LocalCommandResult(
                        handled=True,
                        reply=f"Opening {target} in browser.",
                        actions=[AgentAction(action="open_in_browser", target=web_url)],
                    )
                return LocalCommandResult(
                    handled=True,
                    reply=f"Opening {target}.",
                    actions=[AgentAction(action="open", target=target)],
                )
            if web_url is not None:
                return LocalCommandResult(
                    handled=True,
                    reply=f"Opening {target}.",
                    actions=[AgentAction(action="open_in_browser", target=web_url)],
                )
            # If user is currently in a browser or just opened a browser, let non-desktop targets
            # resolve cleanly via AI planner (or search/navigate) rather than failing as a missing app.
            if low.startswith("go to ") and in_browser:
                return LocalCommandResult(handled=False)
            return LocalCommandResult(
                handled=True,
                reply=f"Opening {target}.",
                actions=[AgentAction(action="open", target=target)],
            )

    # Direct shortcut press — only fire when every token is a valid keyboard key (prevents "hit me up" / "press the button").
    m_press = re.fullmatch(r"(?:press|hit)\s+([a-z0-9+\-\s]+)", low)
    if m_press:
        from ..win32.input import VK_MAP

        raw_chord = m_press.group(1).strip()
        tokens = [t for t in re.split(r"[\s+]+", raw_chord) if t]
        if tokens and all(t in VK_MAP for t in tokens):
            chord = "+".join(tokens)
            return LocalCommandResult(
                handled=True,
                reply=f"Pressed {chord}.",
                actions=[AgentAction(action="press", shortcut=chord)],
            )

    # Direct UIA control click ("click Save", "click Search button")
    m_click = re.fullmatch(r"(?:click|tap)\s+(?:the\s+)?(.+?)(?:\s+button)?", raw, flags=re.IGNORECASE)
    if m_click:
        target = m_click.group(1).strip().rstrip(".!?")
        if target and target.lower() not in {"it", "that", "this", "there"} and not re.search(
            r"\b(and|then|first|second|third|top|bottom|left|right|after|result|icon|link)\b",
            target,
            flags=re.IGNORECASE,
        ):
            return LocalCommandResult(
                handled=True,
                reply=f"Clicking {target}.",
                actions=[AgentAction(action="click_control", target=target)],
            )

    # Direct typing ("type hello world") — never hijack multi-step prompts like "type hi in notepad and save".
    m_type = re.fullmatch(r"type\s+(.+)", raw, flags=re.IGNORECASE)
    if m_type:
        body = m_type.group(1).strip()
        looks_compound = bool(
            re.search(
                r"\b(?:in|into|on)\s+(?:notepad|chrome|edge|whatsapp|slack|discord|word|search|the\s+\w+)\b"
                r"|\band\s+(?:then|press|hit|click|send|save|submit|open|close)\b",
                body,
                flags=re.IGNORECASE,
            )
        )
        if body and not looks_compound:
            return LocalCommandResult(
                handled=True,
                reply="Typed.",
                actions=[AgentAction(action="type", text=body)],
            )

    return LocalCommandResult(handled=False)
