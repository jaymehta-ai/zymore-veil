from veil.config import VeilConfig
from veil.connectors.antigravity import AntigravityConnector
from veil.connectors.base import (
    AgentAction,
    AgentTurn,
    build_meet_prompt,
    build_system_prompt,
    load_agent_markdown,
    parse_agent_turn,
)
from veil.connectors.codex import CodexConnector, parse_tool_steps
from veil.connectors.local_commands import match_local_command
from veil.connectors.router import AgentRouter
from veil.history import ActivityStore, redact_pii
from veil.win32.screen import ScreenShot


def test_local_commands_fast_path():
    assert match_local_command("hide").ui_command == "hide"
    assert match_local_command("stealth on").ui_command == "stealth_on"
    assert match_local_command("stealth off").ui_command == "stealth_off"
    assert match_local_command("mute").ui_command == "mute"
    assert match_local_command("show numbers").ui_command == "show_numbers"

    scroll = match_local_command("scroll down")
    assert scroll.handled is True
    assert scroll.actions and scroll.actions[0].action == "scroll"

    open_app = match_local_command("open downloads")
    assert open_app.handled is True
    assert open_app.actions and open_app.actions[0].target == "downloads"

    open_yt = match_local_command("open YouTube", active_window="Google Chrome", last_browser="chrome")
    assert open_yt.handled is True
    assert open_yt.actions and open_yt.actions[0].action == "open_in_browser"
    assert open_yt.actions[0].target == "https://www.youtube.com"

    assert "Veil Harness" in load_agent_markdown()

    num = match_local_command("click 3")
    assert num.handled is True
    assert num.actions and num.actions[0].action == "click_number" and num.actions[0].target == "3"

    # Multi-step intent should go to AI planner rather than local fast-path
    complex_cmd = match_local_command("open chrome and search for weather")
    assert complex_cmd.handled is False


def test_parse_agent_turn_variants():
    fenced = 'Sure:\n```json\n{"reply": "Clicking Save.", "done": true, "actions": [{"action": "click_control", "target": "Save"}]}\n```'
    t1 = parse_agent_turn(fenced)
    assert t1.reply == "Clicking Save."
    assert t1.done is True
    assert len(t1.actions) == 1
    assert t1.actions[0].action == "click_control"

    plain = "The battery is at 80%."
    t2 = parse_agent_turn(plain)
    assert t2.reply == plain
    assert t2.actions == []


def test_provider_statuses_run_cleanly():
    codex_st = CodexConnector().status()
    agy_st = AntigravityConnector().status()
    assert codex_st.id == "codex"
    assert agy_st.id == "antigravity"
    # On machines with VS Code ChatGPT extension / Opensky / Codex CLI installed, Codex is auto-detected.
    if codex_st.available:
        assert "Detected at" in codex_st.detail


def test_parse_codex_tool_steps():
    steps = parse_tool_steps(
        '{"steps": [{"action": "open", "target": "Notepad"}, {"action": "type", "text": "hello"}]}'
    )
    assert len(steps) == 2
    assert steps[0].action == "open" and steps[0].target == "Notepad"
    assert steps[1].action == "type" and steps[1].text == "hello"


def test_router_risky_action_confirmation_blocks_when_denied(monkeypatch):
    class FakeProvider:
        id = "fake"
        name = "Fake"

        def plan_step(self, prompt, screenshot, controls_text, history):
            return AgentTurn(
                reply="Sending email.",
                done=True,
                actions=[AgentAction(action="click", x=500, y=500, risky=True, reason="Send email")],
            )

    class FakeScreen:
        def capture(self):
            return ScreenShot(1920, 1080, 0, 0, b"png", b"jpg")

    class FakeUIA:
        def foreground_info(self):
            return 1, "Mail"

        def list_controls(self, **kwargs):
            return "Mail", []

    class FakeInput:
        called = False

        def click(self, *args, **kwargs):
            self.called = True

    fake_input = FakeInput()
    router = AgentRouter(
        VeilConfig(confirm_risky_actions=True),
        win_input=fake_input,
        uia=FakeUIA(),
        screen=FakeScreen(),
        confirm_callback=lambda reason: False,
    )
    monkeypatch.setattr(router, "select_provider", lambda: FakeProvider())

    res = router.run_command("send the email now")
    assert res.reply == "Action cancelled."
    assert fake_input.called is False


def test_router_chrome_then_youtube_opens_inside_chrome():
    calls = []

    class FakeInput:
        def launch(self, target):
            calls.append(("launch", target))
            return f"Opened {target}."

        def press_shortcut(self, chord):
            calls.append(("press", chord))

        def type_text(self, text):
            calls.append(("type", text))

    class FakeUIA:
        def foreground_info(self):
            return 1, "Desktop"

    router = AgentRouter(VeilConfig(), win_input=FakeInput(), uia=FakeUIA())
    r1 = router.run_command("open Chrome")
    assert "chrome" in r1.reply.lower()
    assert router._last_browser == "chrome"

    r2 = router.run_command("open YouTube")
    assert "youtube" in r2.reply.lower()
    assert ("launch", "https://www.youtube.com") not in calls
    assert ("press", "ctrl+l") in calls
    assert ("type", "https://www.youtube.com") in calls
    assert ("press", "enter") in calls
    assert len(router.history) >= 4


def test_router_chrome_then_vscode_stays_independent():
    calls = []

    class FakeInput:
        def launch(self, target):
            calls.append(("launch", target))
            return f"Opened {target}."

        def press_shortcut(self, chord):
            calls.append(("press", chord))

        def type_text(self, text):
            calls.append(("type", text))

    class FakeUIA:
        def foreground_info(self):
            return 1, "Google Chrome"

    router = AgentRouter(VeilConfig(), win_input=FakeInput(), uia=FakeUIA())
    router.run_command("open Chrome")
    r2 = router.run_command("open VS Code")
    assert "vs code" in r2.reply.lower() or "visual studio" in r2.reply.lower()
    assert ("launch", "VS Code") in calls
    assert ("press", "ctrl+l") not in calls


def test_router_includes_meeting_audio_in_context():
    router = AgentRouter(VeilConfig(low_token_mode=True))
    for i in range(15):
        router.history.append({"role": "user", "content": f"msg {i}"})
        router.add_meeting_transcript(f"meeting line {i}")
    ctx = router._context_history()
    # At least 10 recent history messages (5+ turns) + 1 meeting summary system entry
    assert 10 <= len(ctx) <= 12
    assert len(build_system_prompt(compact=True)) < len(build_system_prompt(compact=False))


def test_permission_modes_turbo_auto_request_review(monkeypatch):
    class FakeProvider:
        id = "fake"
        name = "Fake"

        def plan_step(self, prompt, screenshot, controls_text, history):
            return AgentTurn(
                reply="Clicked.",
                done=True,
                actions=[AgentAction(action="click", x=500, y=500, risky=False)],
            )

    class FakeScreen:
        def capture(self):
            return ScreenShot(1920, 1080, 0, 0, b"", b"jpg")

    class FakeUIA:
        def foreground_info(self):
            return 1, "App"

        def list_controls(self, **kwargs):
            return "App", []

    class FakeInput:
        clicks = 0

        def click(self, *args, **kwargs):
            self.clicks += 1

    # 1. request_review confirms even non-risky clicks
    inp1 = FakeInput()
    r_review = AgentRouter(
        VeilConfig(permission_mode="request_review"),
        win_input=inp1,
        uia=FakeUIA(),
        screen=FakeScreen(),
        confirm_callback=lambda _: False,
    )
    monkeypatch.setattr(r_review, "select_provider", lambda: FakeProvider())
    assert r_review.run_command("click middle").reply == "Action cancelled."
    assert inp1.clicks == 0

    # 2. turbo skips confirmation even on risky actions
    class RiskyProvider(FakeProvider):
        def plan_step(self, prompt, screenshot, controls_text, history):
            return AgentTurn(
                reply="Sent.",
                done=True,
                actions=[AgentAction(action="click", x=500, y=500, risky=True, reason="Send")],
            )

    inp2 = FakeInput()
    r_turbo = AgentRouter(
        VeilConfig(permission_mode="turbo"),
        win_input=inp2,
        uia=FakeUIA(),
        screen=FakeScreen(),
        confirm_callback=lambda _: False,
    )
    monkeypatch.setattr(r_turbo, "select_provider", lambda: RiskyProvider())
    assert r_turbo.run_command("send it").reply == "Sent."
    assert inp2.clicks == 1


def test_compact_prompt_keeps_safety_and_provider_fallback(tmp_path, monkeypatch):
    compact = build_system_prompt(compact=True, agent_name="Jarvis")
    assert "Jarvis" in compact
    assert "Veil" in compact

    assert "[REDACTED_KEY]" in redact_pii("key sk-1234567890abcdef12345")
    store = ActivityStore(path=tmp_path / "act.json")
    e1 = store.add("Text", "Test", "email user@example.com", "ok", redact=True, save_screenshot=False)
    e2 = store.add("Text", "Test", "keep this entry", "ok", redact=True, save_screenshot=False)
    assert "[REDACTED_EMAIL]" in e1.prompt
    assert store.delete_entry(e1.id) is True
    assert len(store.list_entries()) == 1 and store.list_entries()[0].id == e2.id
    assert store.delete_entry("missing-id") is False

    class BrokenProvider:
        id = "broken"
        name = "Broken"

        def plan_step(self, *args, **kwargs):
            raise RuntimeError("Transient 503")

    class HealthyProvider:
        id = "healthy"
        name = "Healthy"

        def plan_step(self, *args, **kwargs):
            return AgentTurn(reply="Fallback succeeded.", done=True, actions=[])

    class FakeScreen:
        def capture(self, **kwargs):
            return ScreenShot(1920, 1080, 0, 0, b"", b"jpg")

    class FakeUIA:
        def foreground_info(self):
            return 1, "App"

        def resolve_target_window(self, **kwargs):
            return 1, "App"

        def list_controls(self, **kwargs):
            return "App", []

    router = AgentRouter(VeilConfig(provider="auto"), uia=FakeUIA(), screen=FakeScreen())
    monkeypatch.setattr(router, "_candidate_providers", lambda: [BrokenProvider(), HealthyProvider()])
    res = router.run_command("check status")
    assert res.reply == "Fallback succeeded."


def test_meet_agent_new_task_and_self_verification(monkeypatch):
    meet_prompt = build_meet_prompt("Friday")
    assert "Friday" in meet_prompt
    assert "**Answer:**" in meet_prompt
    assert load_agent_markdown("MEET_AGENT.md") == ""

    class FakeScreen:
        def capture(self, **kwargs):
            return ScreenShot(1920, 1080, 0, 0, b"", b"jpg")

    class FakeUIA:
        def foreground_info(self):
            return 1, "Google Chrome"

        def resolve_target_window(self, **kwargs):
            return 1, "Google Chrome"

        def list_controls(self, **kwargs):
            return "Google Chrome", []

    class FakeInput:
        launched = []

        def launch(self, target):
            self.launched.append(target)
            return f"Opened {target}."

        def press_shortcut(self, chord):
            pass

        def type_text(self, text):
            pass

        def focus_window(self, hwnd):
            return True

    # 1. Provider claiming Done with empty actions on an action request is forced to self-verify and act
    calls = {"n": 0}

    class SelfVerifyProvider:
        id = "sv"
        name = "SV"

        def plan_step(self, prompt, screenshot, controls_text, history):
            calls["n"] += 1
            if calls["n"] == 1:
                return AgentTurn(reply="Opened Notepad.", done=True, actions=[])
            assert "SELF-VERIFICATION" in controls_text
            return AgentTurn(
                reply="Opened Notepad.",
                done=True,
                actions=[AgentAction(action="open", target="Notepad")],
            )

        def answer_meet(self, transcript, recent_notes=None):
            return f"**Answer:** Fast answer for: {transcript}"

    inp = FakeInput()
    router = AgentRouter(VeilConfig(), win_input=inp, uia=FakeUIA(), screen=FakeScreen())
    monkeypatch.setattr(router, "_candidate_providers", lambda: [SelfVerifyProvider()])

    res = router.run_command("open Notepad and write hello")
    assert calls["n"] == 2
    assert "Notepad" in inp.launched
    assert "Notepad" in res.reply

    # 2. Meet Q&A uses fast text-only answer_meet()
    meet_ans = router.answer_meet_question("What is polymorphism?")
    assert "Fast answer for: What is polymorphism?" in meet_ans

    # 3. Session memory tracks >= 5 turns and "new task" clears it cleanly
    router.run_command("open Chrome")
    assert router._last_browser == "chrome"
    assert len(router.history) >= 2
    reset_res = router.run_command("new task")
    assert "cleared" in reset_res.reply.lower()
    assert router.history == []
    assert router._last_browser == ""

    # 4. Inline "new task <cmd>" clears old history then executes fresh command
    router.history.append({"role": "user", "content": "old task"})
    r_inline = router.run_command("new task open Notepad")
    assert "notepad" in r_inline.reply.lower()
    assert all(m["content"] != "old task" for m in router.history)


def test_browser_commands_never_type_into_terminal_and_dictation_toggles():
    class TerminalFocusedUIA:
        def foreground_info(self):
            return 99, "Windows PowerShell"

        def resolve_target_window(self, **kwargs):
            return 99, "Windows PowerShell"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return "Windows PowerShell", []

    class TrackedInput:
        def __init__(self):
            self.shortcuts = []
            self.typed = []
            self.browser_urls = []
            self.launched = []

        def press_shortcut(self, chord):
            self.shortcuts.append(chord)

        def type_text(self, text):
            self.typed.append(text)

        def open_url_in_browser(self, browser, url):
            self.browser_urls.append((browser, url))
            return f"Opened {url} in {browser}."

        def launch(self, target):
            self.launched.append(target)
            return f"Opened {target}."

        def focus_window(self, hwnd):
            return True

    inp = TrackedInput()
    router = AgentRouter(VeilConfig(), win_input=inp, uia=TerminalFocusedUIA(), screen=None)
    router.run_command("open Chrome")
    res = router.run_command("open youtube in chrome")
    assert inp.browser_urls == [("chrome", "https://www.youtube.com")]
    # Terminal must never receive blind ctrl+l + URL typing!
    assert "ctrl+l" not in inp.shortcuts
    assert not any("youtube" in t for t in inp.typed)
    assert "youtube" in res.reply.lower()

    d_on = router.run_command("start dictation")
    assert d_on.ui_command == "dictation_on"
    d_off = router.run_command("stop dictation")
    assert d_off.ui_command == "dictation_off"

    # Polite phrases also resolve locally without touching any LLM/terminal
    polite = router.run_command("can you open Chrome please")
    assert "chrome" in polite.reply.lower()
    assert ("launch" in str(inp.launched[-1]).lower() or "chrome" in str(inp.launched[-1]).lower())

    # Open a new tab resolves locally and sends ctrl+t to browser window (not terminal)
    class BrowserOpenUIA:
        def foreground_info(self):
            return 99, "Windows PowerShell"

        def resolve_target_window(self, **kwargs):
            return 99, "Windows PowerShell"

        def list_open_windows(self):
            return [type("W", (), {"hwnd": 777, "title": "New Tab - Google Chrome"})()]

        def list_controls(self, **kwargs):
            return "Windows PowerShell", []

    tab_router = AgentRouter(VeilConfig(), win_input=inp, uia=BrowserOpenUIA(), screen=None)
    tab_res = tab_router.run_command("open a new tab")
    assert "tab" in tab_res.reply.lower()
    assert "ctrl+t" in inp.shortcuts


def test_universal_plugins_and_internal_browser_permission_gate(tmp_path):
    import sys

    from veil.connectors.base import AgentTurn
    from veil.plugins import PluginStore

    pstore = PluginStore(path=tmp_path / "plugins.json")
    pstore.upsert_plugin(
        name="Greet",
        description="Prints a greeting via Python CLI",
        command=f'"{sys.executable}" -c "import sys; print(\'PLUGIN_OK:\' + \' \'.join(sys.argv[1:]))"',
        plugin_id="greet",
    )
    pstore.upsert_plugin(
        name="Concise Critic",
        description="Prompt skill working across all CLIs",
        instructions="Always respond with 2 crisp bullet points.",
        plugin_id="critic",
    )

    class FakeBrowser:
        def __init__(self, allowed: bool, visible: bool = True):
            self.is_control_allowed = allowed
            self._visible = visible
            self.urls: list[str] = []

        def isVisible(self) -> bool:
            return self._visible

        def navigate(self, url: str) -> str:
            if not self.is_control_allowed:
                raise PermissionError("Veil Browser control is turned off.")
            self.urls.append(url)
            return f"Opened {url} inside Veil Browser."

        def get_state(self):
            return {"url": self.urls[-1] if self.urls else "https://www.google.com", "title": "Google", "items": []}

    class DummyProvider:
        id = "fake_cli"
        name = "Fake CLI"

        def __init__(self):
            self.seen_prompts: list[str] = []
            self.seen_histories: list[list[dict[str, str]]] = []

        def status(self):
            return None

        def plan_step(self, prompt, screenshot, controls_text, history):
            self.seen_prompts.append(prompt)
            self.seen_histories.append(history)
            return AgentTurn(reply="Plugin applied across CLI.", actions=[], done=True)

    class StubUIA:
        def foreground_info(self):
            return 1, "Veil Workspace"

        def resolve_target_window(self, **kwargs):
            return 1, "Veil Workspace"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return "Veil Workspace", []

    class DummyScreen:
        def capture(self, **kwargs):
            from veil.win32.screen import ScreenShot

            return ScreenShot(1280, 720, 0, 0, b"", b"")

    fake_browser = FakeBrowser(allowed=False, visible=True)
    cfg = VeilConfig(allow_internal_browser=False, show_browser_pane=True)
    router = AgentRouter(
        cfg,
        uia=StubUIA(),
        screen=DummyScreen(),
        plugin_store=pstore,
        internal_browser=fake_browser,
    )
    prov = DummyProvider()
    router._candidate_providers = lambda: [prov]

    # 1. CLI slash plugin executes cleanly
    cli_res = router.run_command("/greet Veil")
    assert "PLUGIN_OK:Veil" in cli_res.reply

    # 2. Prompt slash plugin injects instructions to ANY attached provider/CLI
    prompt_res = router.run_command("/critic check my screen")
    assert "Plugin applied" in prompt_res.reply
    assert "Always respond with 2 crisp bullet points." in prov.seen_prompts[-1]
    assert any("Active User Plugins" in m["content"] for m in prov.seen_histories[-1])

    # 3. Built-in browser refuses automation when Veil Control toggle is OFF
    blocked = router.run_command("open youtube in veil browser")
    assert "currently off" in blocked.reply.lower()
    assert fake_browser.urls == []

    # 4. Enabling Veil Control allows built-in browser navigation directly
    cfg.allow_internal_browser = True
    fake_browser.is_control_allowed = True
    allowed_res = router.run_command("open youtube")
    assert allowed_res.reply == "Opened https://www.youtube.com inside Veil Browser."
    assert fake_browser.urls == ["https://www.youtube.com"]


def test_macros_running_brain_steps_and_tier_escalation(tmp_path):
    from veil.connectors.base import AgentAction, AgentTurn
    from veil.macros import MacroStore

    class StubUIA:
        def foreground_info(self):
            return 1, "Notepad"

        def resolve_target_window(self, **kwargs):
            return 1, "Notepad"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return "Notepad", []

    class DummyScreen:
        def capture(self, **kwargs):
            from veil.win32.screen import ScreenShot

            return ScreenShot(1920, 1080, 0, 0, b"", b"", image_width=1280, image_height=720)

    class DummyInput:
        def __init__(self):
            self.typed = []

        def type_text(self, text):
            self.typed.append(text)

    class Tier1EmptyProvider:
        id = "tier1"
        name = "Tier1 Fast"

        def status(self):
            return None

        def plan_step(self, prompt, screenshot, controls_text, history):
            # Returns empty actions on an action request so router escalates to Tier 2
            return AgentTurn(reply="Not sure", actions=[], done=True)

    class Tier2SmartProvider:
        id = "tier2"
        name = "Tier2 Brain"

        def __init__(self):
            self.seen_ctrl_texts = []
            self.seen_histories = []

        def status(self):
            return None

        def plan_step(self, prompt, screenshot, controls_text, history):
            self.seen_ctrl_texts.append(controls_text)
            self.seen_histories.append(history)
            return AgentTurn(
                reply="Typed hello cleanly.",
                actions=[AgentAction(action="type", text="Hello macro world")],
                done=True,
            )

    events = []
    mstore = MacroStore(path=tmp_path / "macros.json")
    inp = DummyInput()
    router = AgentRouter(
        VeilConfig(hardware_override_pause=False),
        win_input=inp,
        uia=StubUIA(),
        screen=DummyScreen(),
        macro_store=mstore,
        step_callback=lambda evt: events.append(evt),
    )
    t1 = Tier1EmptyProvider()
    t2 = Tier2SmartProvider()
    router._candidate_providers = lambda: [t1, t2]

    res = router.run_command("please click the greeting box and write hello inside notepad")
    assert "Typed hello cleanly" in res.reply
    assert inp.typed == ["Hello macro world"]
    assert "[Display Spec]" in t2.seen_ctrl_texts[0]
    assert any(e["status"] == "running" for e in events)
    assert any(e["status"] == "done" for e in events)

    # Save last workflow as a deterministic zero-LLM macro & replay it
    saved = router.run_command("save macro as quick greeting")
    assert "Saved zero-LLM macro" in saved.reply
    inp.typed.clear()
    replayed = router.run_command("/macro quick-greeting")
    assert "Ran macro 'quick greeting'" in replayed.reply
    assert inp.typed == ["Hello macro world"]

    # Carried task steps remain in Task Brain State for follow-ups until "new task"
    ctx_hist = router._context_history()
    assert any("[Task Brain State" in m["content"] for m in ctx_hist)
    router.reset_session()
    assert not any("[Task Brain State" in m["content"] for m in router._context_history())


def test_open_my_notion_claude_cli_and_agent_mode_fallback():
    from veil.connectors.base import AgentAction, AgentTurn
    from veil.connectors.claude_cli import ClaudeCLIConnector
    from veil.connectors.local_commands import match_local_command

    # 1. Possessive "my" stripped cleanly so "open my Notion" hits notion.so directly
    m_notion = match_local_command("open my Notion")
    assert m_notion.handled is True
    assert m_notion.actions and m_notion.actions[0].action == "open_in_browser"
    assert m_notion.actions[0].target == "https://www.notion.so"

    m_app = match_local_command("open my Spotify app")
    assert m_app.handled is True
    assert m_app.actions and m_app.actions[0].target.lower() == "spotify"

    # 2. ClaudeCLIConnector status & effort mapping work cleanly
    cl = ClaudeCLIConnector(model="claude-sonnet-4-5", effort="extra_high")
    assert cl.status().id == "claude_cli"
    assert cl._effort_flag() == "max"

    # 3. Missing local app falls through to AI brain instead of crashing, and Agent Mode injects continuous directive
    class FailingOpenInput:
        def launch(self, target):
            raise FileNotFoundError(f"{target} not found")

    class StubUIA:
        def foreground_info(self):
            return 1, "Desktop"

        def resolve_target_window(self, **kwargs):
            return 1, "Desktop"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return "Desktop", []

    class DummyScreen:
        def capture(self, **kwargs):
            from veil.win32.screen import ScreenShot

            return ScreenShot(1920, 1080, 0, 0, b"", b"")

    seen_hist = []

    class BrainProvider:
        id = "brain"
        name = "Brain"

        def status(self):
            return None

        def plan_step(self, prompt, screenshot, controls_text, history):
            seen_hist.append(history)
            return AgentTurn(
                reply="Used AI fallback to handle missing app.",
                actions=[AgentAction(action="wait")],
                done=True,
            )

    cfg = VeilConfig(agent_mode=True, thinking_effort="high")
    router = AgentRouter(cfg, win_input=FailingOpenInput(), uia=StubUIA(), screen=DummyScreen())
    router._candidate_providers = lambda: [BrainProvider()]
    res = router.run_command("open my nonexistentapp")
    assert "AI fallback" in res.reply
    assert any("[Autonomous Agent Mode: ON]" in m["content"] for m in seen_hist[0])
    assert any(s.id == "claude_cli" for s in router.all_provider_statuses())


def test_agy_cli_discovers_real_models_and_omits_conflicting_effort(monkeypatch):
    from veil.connectors.antigravity import AntigravityConnector, list_agy_models
    from veil.connectors.router import AgentRouter

    # Simulate exact real `agy models` output format
    class FakeProc:
        returncode = 0
        stdout = (
            "gemini-helium-high\tGemini Helium (High)\n"
            "gemini-helium-low\tGemini Helium (Low)\n"
            "gemini-4-hydrogen-medium\tGemini Hydrogen (Medium)\n"
        )
        stderr = ""

    captured_cmds = []

    def fake_run(args, **kwargs):
        captured_cmds.append(list(args))
        return FakeProc()

    monkeypatch.setattr("veil.connectors.antigravity.find_agy_cli", lambda: "agy.exe")
    monkeypatch.setattr("veil.connectors.antigravity.subprocess.run", fake_run)
    models = list_agy_models(force_refresh=True)
    assert len(models) == 3
    assert models[0]["model"] == "gemini-helium-high"
    assert models[0]["supports_effort"] is False

    # Passing a baked-effort model must NOT also pass --effort (prevents agy rejection!)
    captured_cmds.clear()
    conn = AntigravityConnector(mode="agy_cli", model="gemini-helium-high", effort="high")
    conn._run_agy_cli("test prompt", None)
    assert "--model" in conn.last_flags and "gemini-helium-high" in conn.last_flags
    assert "--effort" not in conn.last_flags

    # Legacy alias "flash" or "pro" won't crash when discovered models exist
    captured_cmds.clear()
    conn_legacy = AntigravityConnector(mode="agy_cli", model="hydrogen", effort="medium")
    conn_legacy._run_agy_cli("test prompt", None)
    assert "gemini-4-hydrogen-medium" in conn_legacy.last_flags
    assert "--effort" not in conn_legacy.last_flags

    disc = AgentRouter(VeilConfig()).discover_available_models(force_refresh=True)
    assert any(m["provider"] == "antigravity" and m["model"] == "gemini-helium-high" for m in disc)
    assert any(m["provider"] == "claude_cli" for m in disc)
    assert any(m["provider"] == "codex" for m in disc)


def test_pin_reference_gallery_persists_in_context_and_clears(tmp_path, monkeypatch):
    from veil.connectors.local_commands import match_local_command
    from veil.win32.screen import ScreenShot

    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert match_local_command("pin reference").ui_command == "pin_reference"
    assert match_local_command("save this as a reference").ui_command == "pin_reference"
    assert match_local_command("clear references").ui_command == "clear_references"

    class StubUIA:
        def foreground_info(self):
            return 1, "Stripe Pricing - Chrome"

        def resolve_target_window(self, **kwargs):
            return 1, "Stripe Pricing - Chrome"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return "Stripe Pricing - Chrome", []

    class StubScreen:
        def capture(self, **kwargs):
            return ScreenShot(1920, 1080, 0, 0, b"", b"FAKEJPEGDATA", image_width=1280, image_height=720)

    router = AgentRouter(VeilConfig(), uia=StubUIA(), screen=StubScreen())
    entry = router.pin_reference(label="Pricing layout inspo")
    assert entry["label"] == "Pricing layout inspo"
    assert (tmp_path / "Veil" / "references").exists()
    ctx = router._context_history()
    assert any("[Pinned Design References" in m["content"] and "Pricing layout inspo" in m["content"] for m in ctx)

    router.clear_references()
    assert router.pinned_references == []
    assert router.pin_ref_mode is False
    assert not any("[Pinned Design References" in m["content"] for m in router._context_history())

    # Mid-sentence voice trigger auto-captures reference & activates PIN_REF_AGENT.md with no button click
    from veil.connectors.base import AgentTurn

    seen_ctx = []

    class RefAwareProvider:
        id = "ref_ai"
        name = "Ref AI"

        def status(self):
            return None

        def plan_step(self, prompt, screenshot, controls_text, history):
            seen_ctx.append(history)
            return AgentTurn(reply="Built from reference and verified tests.", actions=[], done=True)

    router._candidate_providers = lambda: [RefAwareProvider()]
    router.run_command("build the landing page header and take this as a reference")
    assert router.pin_ref_mode is True
    assert len(router.pinned_references) == 1
    assert any("Pin-Reference" in m["content"] for m in seen_ctx[0])
    assert any("[Pinned Design References" in m["content"] for m in seen_ctx[0])


def test_opencode_cli_connector_and_model_discovery(monkeypatch):
    import subprocess

    from veil.connectors import opencode_cli

    monkeypatch.setattr(opencode_cli, "find_opencode_cli", lambda: "C:\\bin\\opencode.exe")
    monkeypatch.setattr(opencode_cli, "_OPENCODE_MODELS_CACHE", (0.0, []))

    def fake_run(cmd, **kwargs):
        if cmd[1:] == ["models"]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout="anthropic/claude-sonnet-4\nopenai/gpt-5\n",
                stderr="",
            )
        if cmd[1] == "run":
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout='{"reply":"Done with OpenCode.","actions":[],"done":true}',
                stderr="",
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    models = opencode_cli.list_opencode_models(force_refresh=True)
    assert len(models) == 2
    assert models[0]["provider"] == "opencode_cli"
    assert models[0]["model"] == "anthropic/claude-sonnet-4"

    conn = opencode_cli.OpenCodeCLIConnector(model="openai/gpt-5", permission_mode="auto")
    st = conn.status()
    assert st.available is True
    assert "opencode" in st.detail.lower()

    from veil.win32.screen import ScreenShot

    turn = conn.plan_step("check screen", ScreenShot(1280, 720, 0, 0, b"", b""), "Window: Test", [])
    assert turn.reply == "Done with OpenCode."
    assert turn.done is True
    assert turn.actions == []


def test_non_visual_chat_skips_screenshot_capture():
    from veil.connectors.base import AgentTurn
    from veil.win32.screen import ScreenShot

    captures = 0

    class CountingScreen:
        def capture(self, **kwargs):
            nonlocal captures
            captures += 1
            return ScreenShot(1920, 1080, 0, 0, b"", b"FAKEJPEG", image_width=1280, image_height=720)

    class StubUIA:
        def foreground_info(self):
            return 1, "Desktop"

        def resolve_target_window(self, **kwargs):
            return 1, "Desktop"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return "Desktop", []

    class FastChatProvider:
        id = "fast_chat"
        name = "Fast Chat"
        seen_shots: list[ScreenShot] = []

        def status(self):
            return None

        def plan_step(self, prompt, screenshot, controls_text, history):
            self.seen_shots.append(screenshot)
            return AgentTurn(reply="Doing great!", actions=[], done=True)

    router = AgentRouter(VeilConfig(), uia=StubUIA(), screen=CountingScreen())
    prov = FastChatProvider()
    router._candidate_providers = lambda: [prov]

    res = router.run_command("How are you?")
    assert res.reply == "Doing great!"
    assert captures == 0
    assert prov.seen_shots[0].jpeg_bytes == b""

    res2 = router.run_command("What is on my screen right now?")
    assert res2.reply == "Doing great!"
    assert captures == 1
    assert prov.seen_shots[1].jpeg_bytes == b"FAKEJPEG"


def test_whatsapp_desktop_first_has_sdk_safe_and_input_re(monkeypatch):
    import importlib.util

    from veil.connectors import antigravity
    from veil.connectors.local_commands import match_local_command
    from veil.win32.input import Win32Input

    # 1. Missing `google` parent package must return False, never crash
    def raise_no_google(name):
        raise ModuleNotFoundError("No module named 'google'")

    monkeypatch.setattr(importlib.util, "find_spec", raise_no_google)
    assert antigravity.has_antigravity_sdk() is False

    # 2. "open whatsapp" and "open whatsapp app inside my laptop" launch desktop app first
    r1 = match_local_command("open whatsapp")
    assert r1.handled and r1.actions and r1.actions[0].action == "open"
    assert r1.actions[0].target.lower() == "whatsapp"

    r2 = match_local_command("open whatsapp app inside my laptop")
    assert r2.handled and r2.actions and r2.actions[0].action == "open"
    assert r2.actions[0].target.lower() == "whatsapp"

    # Explicit browser request still opens WhatsApp Web in browser
    r3 = match_local_command("open whatsapp in chrome")
    assert r3.handled and r3.actions and r3.actions[0].action == "open_in_browser"
    assert r3.actions[0].target == "https://web.whatsapp.com"

    # When browser is ALREADY open/active, plain "open whatsapp" opens in browser
    r4 = match_local_command("open whatsapp", active_window="New Tab - Google Chrome")
    assert r4.handled and r4.actions and r4.actions[0].action == "open_in_browser"
    assert r4.actions[0].target == "https://web.whatsapp.com"

    # Explicit "app inside my laptop" ALWAYS opens native desktop app even while Chrome is active
    r5 = match_local_command("open whatsapp app inside my laptop", active_window="New Tab - Google Chrome")
    assert r5.handled and r5.actions and r5.actions[0].action == "open"
    assert r5.actions[0].target.lower() == "whatsapp"

    # 3. veil.win32.input imports `re` so regex stripping never raises NameError('re')
    import veil.win32.input as win_input

    assert hasattr(win_input, "re")


def test_multistep_workflow_prevents_premature_done():
    from veil.connectors.base import AgentAction, AgentTurn
    from veil.win32.screen import ScreenShot

    class StubUIA:
        def foreground_info(self):
            return 1, "Instagram"

        def resolve_target_window(self, **kwargs):
            return 1, "Instagram"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return "Instagram", []

    class StubScreen:
        def capture(self, **kwargs):
            return ScreenShot(1920, 1080, 0, 0, b"", b"FAKEJPEG", image_width=1280, image_height=720)

    seen_ctx: list[str] = []

    class LazyThenCompleteProvider:
        id = "lazy_cli"
        name = "Lazy CLI"
        calls = 0

        def status(self):
            return None

        def plan_step(self, prompt, screenshot, controls_text, history):
            self.calls += 1
            seen_ctx.append(controls_text)
            if self.calls == 1:
                # Prematurely says done=True after just opening Instagram!
                return AgentTurn(
                    reply="Opened Instagram and sent message.",
                    actions=[AgentAction(action="open", target="instagram")],
                    done=True,
                )
            return AgentTurn(
                reply="Opened inbox, found Yash, and sent the message.",
                actions=[AgentAction(action="type", text="hi how are you")],
                done=True,
            )

    router = AgentRouter(VeilConfig(), uia=StubUIA(), screen=StubScreen())
    router._execute_action = lambda act, **kw: "ok"
    prov = LazyThenCompleteProvider()
    router._candidate_providers = lambda: [prov]

    res = router.run_command(
        "open instagram in insta open my inbox search for yash and send him a message hi how are you"
    )
    assert prov.calls == 2
    assert "ACTIVE MULTI-STEP GOAL" in seen_ctx[0]
    assert "does NOT complete the full multi-step goal" in seen_ctx[1]
    assert "yash" in res.reply.lower() or "sent" in res.reply.lower()


def test_codex_post_open_batch_barrier_and_maximize_veil(monkeypatch):
    from veil.connectors.base import AgentAction, AgentTurn
    from veil.connectors.codex import CodexConnector
    from veil.connectors.local_commands import match_local_command
    from veil.voice.stt import build_whisper_prompt
    from veil.win32.screen import ScreenShot

    # 1. Maximize / minimize Veil hits 0ms local fast-path
    m_max = match_local_command("Okay, maximize veil")
    assert m_max.handled and m_max.ui_command == "maximize_veil"
    m_self = match_local_command("maximize yourself")
    assert m_self.handled and m_self.ui_command == "maximize_veil"
    m_min = match_local_command("minimize veil")
    assert m_min.handled and m_min.ui_command == "minimize_veil"

    # 2. Whisper prompt keeps agent name without bloated app list
    assert build_whisper_prompt("Veil") == "Veil."

    # 3. Codex batching stops right after open(WhatsApp) & returns fresh post-launch screenshot
    captures = {"n": 0}
    executed: list[str] = []

    class StubUIA:
        def foreground_info(self):
            return 1, "WhatsApp" if captures["n"] >= 2 else "Desktop"

        def resolve_target_window(self, **kwargs):
            return 1, "WhatsApp" if captures["n"] >= 2 else "Desktop"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return ("WhatsApp" if captures["n"] >= 2 else "Desktop"), []

    class StubScreen:
        def capture(self, **kwargs):
            captures["n"] += 1
            return ScreenShot(1920, 1080, 0, 0, b"", f"SHOT{captures['n']}".encode(), image_width=1280, image_height=720)

    class FakeCodex(CodexConnector):
        def status(self):
            return None

        def plan_step(self, prompt, screenshot, controls_text, history, tool_executor=None, effort="medium"):
            # Blindly sends open + click + type in ONE batch
            ok, msg, next_shot, next_ctx = tool_executor(
                [
                    AgentAction(action="open", target="WhatsApp"),
                    AgentAction(action="click", x=100, y=100),
                    AgentAction(action="type", text="yash"),
                ]
            )
            assert ok is True
            assert "Stopped batch right after open(WhatsApp)" in msg
            assert next_shot is not None and next_shot.jpeg_bytes != screenshot.jpeg_bytes and next_shot.jpeg_bytes.startswith(b"SHOT")
            assert "WhatsApp" in next_ctx
            # Subsequent call with fresh coordinates executes cleanly
            ok2, _, _, _ = tool_executor([AgentAction(action="type", text="hi this is veil")])
            assert ok2 is True
            return AgentTurn(reply="Sent hi this is veil to Yash.", actions=[], done=True)

    router = AgentRouter(VeilConfig(agent_mode=True, hardware_override_pause=False), uia=StubUIA(), screen=StubScreen())
    router._execute_action = lambda act, **kw: (executed.append(f"{act.action}:{act.target or act.text}"), "ok")[1]
    monkeypatch.setattr(router, "_candidate_providers", lambda: [FakeCodex()])

    res = router.run_command("open whatsapp search for yash and send him hi this is veil")
    assert "Yash" in res.reply
    assert executed == ["open:WhatsApp", "type:hi this is veil"]


def test_jarvis_25fps_codex_multiturn_and_persistent_agy(monkeypatch):
    from veil.config import VeilConfig
    from veil.connectors.antigravity import _PersistentAgySession
    from veil.connectors.base import AgentAction, AgentTurn
    from veil.connectors.codex import CodexConnector
    from veil.win32.screen import FrameStreamBuffer, ScreenShot

    # 1. Config & FrameStreamBuffer default to 2.5 FPS and 60-minute autonomous budget
    cfg = VeilConfig(agent_mode=True, hardware_override_pause=False)
    assert cfg.screen_stream_fps == 2.5
    assert cfg.max_agent_minutes == 60

    class DummyScreen:
        def capture(self, **kwargs):
            return ScreenShot(1920, 1080, 0, 0, b"", b"STREAM", image_width=1280, image_height=720)

    buf = FrameStreamBuffer(DummyScreen())
    assert abs(buf._interval - (1.0 / 2.5)) < 1e-6

    # 2. Codex keeps looping in agent_mode when turn.done=False until turn.done=True
    turns = {"n": 0}
    step_limits: list[int] = []

    class StubUIA:
        def foreground_info(self):
            return 1, "Photoshop"

        def resolve_target_window(self, **kwargs):
            return 1, "Photoshop"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return "Photoshop", []

    class MultiTurnCodex(CodexConnector):
        def status(self):
            return None

        def plan_step(self, prompt, screenshot, controls_text, history, tool_executor=None, effort="medium"):
            turns["n"] += 1
            if turns["n"] == 1:
                tool_executor([AgentAction(action="click", x=200, y=300)])
                return AgentTurn(reply="Drawn base shape, continuing.", actions=[], done=False)
            tool_executor([AgentAction(action="press", target="ctrl+s")])
            return AgentTurn(reply="Logo design completed.", actions=[], done=True)

    router = AgentRouter(cfg, uia=StubUIA(), screen=DummyScreen())
    router.step_callback = lambda ev: step_limits.append(int(ev.get("total", 0)))
    router._execute_action = lambda act, **kw: "ok"
    monkeypatch.setattr(router, "_candidate_providers", lambda: [MultiTurnCodex()])

    res = router.run_command("open photoshop and create a minimalist logo")
    try:
        assert turns["n"] == 2
        assert "Logo design completed." in res.reply
        assert max(step_limits) >= 25
    finally:
        if getattr(router, "_frame_stream", None) is not None:
            router._frame_stream.stop()

    # 3. Persistent agy stream-json session parses assistant + result NDJSON events
    import io
    import json as _json

    class FakeStdin:
        def __init__(self):
            self.written: list[str] = []

        def write(self, data: str):
            self.written.append(data)

        def flush(self):
            pass

        def close(self):
            pass

    out_lines = [
        _json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": '{"reply":"Working","actions":[],"done":false}'}]}}),
        _json.dumps({"type": "result", "result": '{"reply":"All done","actions":[],"done":true}'}),
    ]

    class FakePopen:
        def __init__(self, *args, **kwargs):
            self.stdin = FakeStdin()
            self.stdout = io.StringIO("\n".join(out_lines) + "\n")
            self.stderr = io.StringIO("")
            self._rc = None

        def poll(self):
            return self._rc

        def terminate(self):
            self._rc = 0

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr("veil.connectors.antigravity.subprocess.Popen", FakePopen)
    sess = _PersistentAgySession("agy.exe", ["--mode", "auto"])
    raw, _first_ms = sess.send_turn("test prompt", timeout=5.0)
    sess.close()
    assert "All done" in raw


def test_tts_tight_gaps_vad_silence_and_cdp_spa_controls(monkeypatch):
    import numpy as np
    from veil.config import VeilConfig
    from veil.voice.tts import _trim_pcm_silence, synthesize_soft_breath
    from veil.win32.cdp import CDPClient

    # 1. End-of-speech pause tuned to 750ms for snappy voice turnaround
    assert 600 <= VeilConfig().vad_silence_ms <= 900

    # 2. Tight breath (<70ms total) and dead-air trimming for natural human pacing
    breath = synthesize_soft_breath(24000)
    assert len(breath) < int(24000 * 0.08)
    padded = np.concatenate([np.zeros(4800, dtype=np.float32), np.full(1200, 0.2, dtype=np.float32), np.zeros(4800, dtype=np.float32)])
    trimmed = _trim_pcm_silence(padded, 24000, keep_ms=10)
    assert len(trimmed) < 2000

    # 3. CDP prefers https:// tab over chrome:// and uses Input.insertText + press_key
    cdp = CDPClient(port=9222)
    sent: list[tuple[str, dict]] = []

    class FakeResp:
        status_code = 200

        @staticmethod
        def json():
            return [
                {"type": "page", "url": "chrome://newtab/", "title": "New Tab", "webSocketDebuggerUrl": "ws://1"},
                {"type": "page", "url": "https://www.instagram.com/direct/inbox/", "title": "Inbox", "webSocketDebuggerUrl": "ws://2"},
            ]

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def get(self, url):
            return FakeResp()

    monkeypatch.setattr("veil.win32.cdp.httpx.Client", FakeClient)
    monkeypatch.setattr(cdp, "_detect_active_tab_title", lambda: "")
    ws = cdp.active_page_ws()
    assert ws is not None and ws[0] == "ws://2"

    monkeypatch.setattr(cdp, "eval_js", lambda expr, timeout=3.0: "editable")
    monkeypatch.setattr(cdp, "send_cdp", lambda method, params=None, timeout=3.0: sent.append((method, params or {})) or {})
    cdp.type_text("hi yash", submit=True)
    assert sent[0] == ("Input.insertText", {"text": "hi yash"})
    assert any(m == "Input.dispatchKeyEvent" and p.get("key") == "Enter" for m, p in sent)


def test_perf_instrumentation_codex_multistep_and_antigravity_lifecycle(monkeypatch, tmp_path):
    from veil.config import VeilConfig
    from veil.connectors.antigravity import AntigravityConnector
    from veil.connectors.base import AgentAction, AgentTurn
    from veil.connectors.codex import CodexConnector
    from veil.win32.screen import FrameStreamBuffer, ScreenShot

    # 1. gemini-helium-low reaches agy CLI flags verbatim
    monkeypatch.setattr(
        "veil.connectors.antigravity.list_agy_models",
        lambda force_refresh=False: [{"model": "gemini-helium-low", "title": "Helium Low"}],
    )
    agy = AntigravityConnector(model="gemini-helium-low", effort="low", permission_mode="auto")
    assert agy._build_agy_flags() == ["--model", "gemini-helium-low", "--mode", "accept-edits", "--dangerously-skip-permissions"]

    # 2. Normal multi_step request (agent_mode=False) continues Codex when done=False & emits zero-PII perf
    turns = {"n": 0}
    progress_msgs: list[str] = []

    class StubUIA:
        def foreground_info(self):
            return 1, "Chrome"

        def resolve_target_window(self, **kwargs):
            return 1, "Chrome"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return "Chrome", []

    class DummyScreen:
        def capture(self, **kwargs):
            return ScreenShot(1920, 1080, 0, 0, b"", b"SHOT", image_width=1280, image_height=720)

    class NormalMultiStepCodex(CodexConnector):
        last_backend = "codex_app_server"
        last_model = "gpt-5.4"
        last_flags = ["--effort", "medium"]
        last_first_event_ms = 42.0

        def status(self):
            return None

        def plan_step(self, prompt, screenshot, controls_text, history, tool_executor=None, effort="medium"):
            turns["n"] += 1
            if turns["n"] == 1:
                tool_executor([AgentAction(action="open", target="Chrome")])
                return AgentTurn(reply="Opened Chrome, continuing.", actions=[], done=False)
            tool_executor([AgentAction(action="type", text="hello")])
            return AgentTurn(reply="Sent hello.", actions=[], done=True)

    cfg = VeilConfig(agent_mode=False, hardware_override_pause=False)
    router = AgentRouter(cfg, uia=StubUIA(), screen=DummyScreen(), status_callback=progress_msgs.append)
    router._execute_action = lambda act, **kw: "ok"
    monkeypatch.setattr(router, "_candidate_providers", lambda: [NormalMultiStepCodex()])
    res = router.run_command("open chrome and type hello")
    assert turns["n"] == 2
    assert res.perf["turns"] == 2
    assert res.perf["actions"] == 2
    assert res.perf["backend"] == "codex_app_server"
    assert res.perf["first_event_ms"] == 42.0
    assert "capture_ms" in res.perf and "uia_ms" in res.perf and "total_ms" in res.perf

    # 3. No-progress guard stops stagnant loops cleanly after 2 repeated empty/identical turns
    class StagnantCodex(CodexConnector):
        def status(self):
            return None

        def plan_step(self, prompt, screenshot, controls_text, history, tool_executor=None, effort="medium"):
            tool_executor([AgentAction(action="click", x=10, y=10)])
            return AgentTurn(reply="Trying again", actions=[], done=False)

    stagnant_router = AgentRouter(VeilConfig(agent_mode=True, hardware_override_pause=False), uia=StubUIA(), screen=DummyScreen())
    stagnant_router._execute_action = lambda act, **kw: "ok"
    monkeypatch.setattr(stagnant_router, "_candidate_providers", lambda: [StagnantCodex()])
    stag_res = stagnant_router.run_command("open chrome and click button")
    assert stag_res.perf["turns"] == 3  # turn 1 sets sig, turn 2 & 3 repeat -> stops at stagnant_turns == 2
    stagnant_router.close()

    # 4. Router.close() closes owned AntigravityConnector and stops FrameStreamBuffer
    closed = {"agy": False, "buf": False}

    class FakeAgy:
        def reset_session(self):
            pass

        def close(self):
            closed["agy"] = True

    class FakeBuf:
        def stop(self):
            closed["buf"] = True

    router._antigravity = FakeAgy()
    router._frame_stream = FakeBuf()
    router.close()
    assert closed == {"agy": True, "buf": True}


def test_personal_context_autofill_and_speech_modes(monkeypatch):
    from veil.config import VeilConfig
    from veil.connectors.base import AgentTurn, build_system_prompt
    from veil.voice.tts import split_speech_clauses

    # 1. Personal profile formats cleanly for attached CLIs
    cfg = VeilConfig(
        profile_first_name="Jay",
        profile_last_name="Mehta",
        profile_email="jay@zymore.tech",
        profile_phone="+91-9999999999",
        personal_context="Founder at Zymore",
        speech_mode="questions_only",
    )
    ctx_block = cfg.format_personal_context()
    assert "Jay Mehta" in ctx_block
    assert "jay@zymore.tech" in ctx_block
    assert "Founder at Zymore" in ctx_block

    # 2. Speech mode adds a concise Quiet Mode modifier when questions_only is active
    quiet_prompt = build_system_prompt(compact=False, agent_name="Veil", speech_mode="questions_only")
    assert "Quiet Mode:" in quiet_prompt
    full_prompt = build_system_prompt(compact=False, agent_name="Veil", speech_mode="all")
    assert "Quiet Mode:" not in full_prompt

    # 3. Router passes personal context into model turn
    seen_ctx: list[str] = []

    class StubUIA:
        def foreground_info(self):
            return 1, "Chrome"

        def resolve_target_window(self, **kwargs):
            return 1, "Chrome"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return "Chrome", []

    class FakeProv:
        id = "mock"
        name = "Mock"

        def status(self):
            return None

        def plan_step(self, prompt, shot, controls_text, history):
            seen_ctx.append(controls_text)
            return AgentTurn(reply="Done.", actions=[], done=True)

    router = AgentRouter(cfg, uia=StubUIA())
    monkeypatch.setattr(router, "_candidate_providers", lambda: [FakeProv()])
    router.run_command("What is my email address?")
    assert seen_ctx and "jay@zymore.tech" in seen_ctx[0]

    # 4. Short/medium replies stay in a single TTS call (zero inter-clause gap)
    assert len(split_speech_clauses("Opened Chrome. Ready for your next command.")) == 1


def test_codex_multi_profile_docker_override_and_quota_failover(monkeypatch, tmp_path):
    from veil.config import VeilConfig
    from veil.connectors.codex import find_codex_command
    from veil.connectors.router import AgentRouter, ExecutionResult

    # 1. Custom Docker command override parses cleanly (and strips -t / -it TTY flags for stdio)
    cmd = find_codex_command("docker exec -i codex-2 codex")
    assert cmd == ["docker", "exec", "-i", "codex-2", "codex"]
    cmd_tty = find_codex_command("docker exec -it codex-2 codex")
    assert cmd_tty == ["docker", "exec", "-i", "codex-2", "codex"]

    # 2. Config resolves per-profile CODEX_HOME & command override
    cfg = VeilConfig(
        provider="codex",
        codex_active_profile="Account 1",
        codex_profiles=[
            {"name": "Account 1", "codex_home": str(tmp_path / "acct1"), "command": ""},
            {"name": "Account 2", "codex_home": str(tmp_path / "acct2"), "command": "docker exec -i codex-2 codex"},
        ],
        codex_auto_failover=True,
    )
    name, home, ovr = cfg.resolve_codex_target()
    assert name == "Account 1" and home == str(tmp_path / "acct1") and ovr == ""

    # 3. Quota error rotates to Account 2 and retries automatically
    router = AgentRouter(cfg)
    try:
        calls = []

        class FakeCodex:
            id = "codex"
            name = "ChatGPT (Codex CLI)"

        monkeypatch.setattr(router, "_candidate_providers", lambda: [FakeCodex()])
        monkeypatch.setattr(router, "_get_codex", lambda: FakeCodex())

        def fake_run(provider, cmd_text, source, ctx_history, max_ctrl, steps):
            calls.append(cfg.codex_active_profile)
            if len(calls) == 1:
                raise RuntimeError("Rate limit / usage limit reached for this account")
            return ExecutionResult(reply="Succeeded on Account 2.")

        monkeypatch.setattr(router, "_run_with_provider", fake_run)
        res = router.run_command("explain why tests pass")
        assert calls == ["Account 1", "Account 2"]
        assert cfg.codex_active_profile == "Account 2"
        assert "Account 2" in res.reply
    finally:
        router.close()


def test_parse_agent_turn_plan_bool_delta_and_prose_braces():
    from veil.connectors.base import parse_agent_turn

    raw = (
        'Thinking about {some_var} first.\n'
        '{"plan": ["1. Run macro", "2. Verify"], "reply": "On it.", "done": "false", '
        '"actions": [{"action": "scroll", "delta": "3.0", "risky": "false"}]}'
    )
    turn = parse_agent_turn(raw)
    assert turn.plan == ["1. Run macro", "2. Verify"]
    assert turn.done is False
    assert len(turn.actions) == 1
    assert turn.actions[0].delta == 3
    assert turn.actions[0].risky is False


def test_plugin_store_rejects_mcp_server_command_in_run_plugin(tmp_path):
    import pytest
    from veil.plugins import PluginStore

    store = PluginStore(path=tmp_path / "plugins.json")
    store.upsert_plugin(
        name="Playwright",
        description="MCP",
        instructions="Use Playwright MCP",
        command="npx -y @playwright/mcp@latest --headless",
        enabled=True,
    )
    ctx = store.build_prompt_context()
    assert "[Active Plugins]" in ctx
    assert "Callable CLI tool" not in ctx
    with pytest.raises(RuntimeError, match="MCP server"):
        store.run_plugin("playwright")


def test_dynamic_mcp_master_prompt_and_direct_terminal_chat(tmp_path):
    import json
    from veil.config import VeilConfig
    from veil.connectors.router import AgentRouter
    from veil.mcp_installer import invalidate_discovery_cache, list_attached_mcp_details

    # 1. Auto-description of connected MCPs (Blender, DaVinci, custom)
    agy_cfg = tmp_path / ".gemini" / "antigravity" / "mcp_config.json"
    agy_cfg.parent.mkdir(parents=True, exist_ok=True)
    agy_cfg.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "veil": {"command": "python", "args": ["-m", "veil", "--mcp"]},
                    "blender": {"command": "uvx", "args": ["blender-mcp"]},
                    "davinci": {"command": "node", "args": ["davinci-resolve-mcp.js"]},
                    "custom-crm": {"command": "npx", "args": ["@acme/crm-mcp"]},
                }
            }
        ),
        encoding="utf-8",
    )
    invalidate_discovery_cache()
    details = {d["name"]: d["description"] for d in list_attached_mcp_details(home=tmp_path)}
    assert "veil" not in details
    assert "3D modeling" in details["blender"]
    assert "DaVinci Resolve" in details["davinci"]
    assert "@acme/crm-mcp" in details["custom-crm"]

    # 2. Dynamic master prompt header includes user identity, agent name, CLI channel & all tools
    cfg = VeilConfig(
        agent_name="Friday",
        profile_first_name="Jay",
        profile_last_name="Mehta",
        user_nickname="sir",
    )
    streamed: list[str] = []
    router = AgentRouter(cfg, stream_callback=streamed.append)
    hdr = router._build_harness_header(exec_mode="hybrid", mcp_active=True, source="Text")
    assert "Hi, this is Jay Mehta (you may address him as sir). Your name is Friday." in hdr
    assert "CLI Chat Terminal" in hdr
    assert "Connected MCPs & RAG Tools (" in hdr
    assert "Calling / Phone" in hdr
    assert "Messaging & Prompts" in hdr
    assert "Desktop & Browser Control" in hdr
    assert "RAG Memory & Profile" in hdr

    # 3. Direct terminal execution (`!cmd`) runs immediately in chat without LLM
    res = router.run_command("!Write-Output hello_veil_cli", source="Text")
    assert "hello_veil_cli" in res.reply
    assert any("hello_veil_cli" in s for s in streamed)


