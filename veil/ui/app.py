"""Lean VeilApplication controller: System Tray, Ctrl+Space hotkey, 11-tool MCP Bridge, CallVeil, Workspace & Meet Overlay."""

from __future__ import annotations

import ctypes
import shlex
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ..call_agent import CallVeilClient, ensure_callveil_credentials
from ..config import VeilConfig
from ..harness.cli_runners import detect_providers, list_all_models
from ..harness.engine import HarnessResult, VeilHarness
from ..harness.mcp_hub import (
    MCP_CATALOG,
    ensure_veil_mcp_synced,
    install_catalog_mcp,
    install_mcp_all,
    list_all_mcps,
    remove_mcp_all,
)
from ..mcp_bridge import MCPBridgeServer
from ..win32.dpi import ensure_dpi_aware
from ..win32.screen import ScreenCapture, format_display_spec
from .dialogs import ApprovalDialog
from .meet_window import MeetWindow
from .workspace import WorkspaceWindow

_WM_HOTKEY = 0x0312
_HOTKEY_ID = 0x5645


class _WinHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, on_trigger) -> None:
        super().__init__()
        self._cb = on_trigger

    def nativeEventFilter(self, event_type, message):  # noqa: N802
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                from ctypes import wintypes

                msg = wintypes.MSG.from_address(int(message))
                if msg.message == _WM_HOTKEY and msg.wParam == _HOTKEY_ID:
                    self._cb()
                    return True, 0
            except Exception:
                pass
        return False, 0


class _AppBridge(QObject):
    stream_chunk = Signal(str)
    status_text = Signal(str)
    turn_done = Signal(str, object, str)  # prompt, HarnessResult | None, error
    meet_chunk = Signal(str)
    meet_done = Signal(str, str)
    models_ready = Signal(object)
    statuses_ready = Signal(object, object)
    approval_req = Signal(str, object, object)  # desc, Event, result_box


class VeilApplication:
    """Main Veil v2 CLI Harness desktop app (zero heavy local voice/GPU bloat)."""

    def __init__(self, argv: list[str] | None = None, warmup: bool = True) -> None:
        ensure_dpi_aware()
        self.qt_app = QApplication.instance() or QApplication(argv or sys.argv)
        self.qt_app.setQuitOnLastWindowClosed(False)
        self.qt_app.setApplicationName("Veil")

        self.config = VeilConfig.load()
        ensure_callveil_credentials(self.config)
        self.bridge = _AppBridge()
        self._busy = False
        self._shutting_down = False
        self._mcp_bridge: MCPBridgeServer | None = None

        self.harness = VeilHarness(
            self.config,
            on_stream=lambda ch: self.bridge.stream_chunk.emit(ch),
            on_status=lambda s: self.bridge.status_text.emit(s),
        )
        self.callveil = CallVeilClient(
            self.config,
            on_voice_text=self._on_callveil_text,
            on_call_state=lambda _a, info: self.bridge.status_text.emit(info),
        )
        self.harness.callveil = self.callveil

        self.workspace = WorkspaceWindow(self.config)
        self.meet_win = MeetWindow(
            stealth_enabled=self.config.stealth_capture,
            monitor_index=self.config.target_monitor,
            agent_name=self.config.agent_name,
        )

        icon_path = Path(__file__).resolve().parent.parent / "assets" / "veil.ico"
        self._icon = QIcon(str(icon_path)) if icon_path.is_file() else QIcon()
        if not self._icon.isNull():
            self.qt_app.setWindowIcon(self._icon)
            self.workspace.setWindowIcon(self._icon)

        self._connect_signals()
        self._setup_tray()
        self._hotkey_filter = _WinHotkeyFilter(self._toggle_workspace)
        self.qt_app.installNativeEventFilter(self._hotkey_filter)
        self._register_hotkey()
        self.qt_app.aboutToQuit.connect(self.cleanup)

        if warmup:
            self._start_mcp_bridge()
            self.callveil.start()
            self.workspace.show()
            threading.Thread(target=self._refresh_async, daemon=True).start()

    def _connect_signals(self) -> None:
        w = self.workspace
        w.ready_loaded.connect(self._hydrate_workspace)
        w.send_prompt.connect(self._on_send_prompt)
        w.cancel_requested.connect(self.harness.cancel)
        w.new_session_requested.connect(self._on_new_session)
        w.thread_selected.connect(self._on_select_thread)
        w.provider_changed.connect(self._on_provider_changed)
        w.model_changed.connect(self._on_model_changed)
        w.exec_mode_changed.connect(self._on_exec_mode_changed)
        w.theme_changed.connect(self._on_theme_changed)
        w.voice_launch_requested.connect(self._on_launch_voice)
        w.meet_toggled.connect(self._toggle_meet)
        w.stealth_toggled.connect(self._toggle_stealth)
        w.workspace_changed.connect(self._on_workspace_changed)
        w.sync_mcp_requested.connect(self._on_sync_mcp)
        w.install_catalog_mcp.connect(self._on_install_catalog_mcp)
        w.install_custom_mcp.connect(self._on_install_custom_mcp)
        w.remove_mcp.connect(self._on_remove_mcp)
        w.context_saved.connect(self._on_save_context)
        w.settings_saved.connect(self._on_save_settings)
        w.test_call_requested.connect(self._on_test_call)
        self.meet_win.ask_question.connect(self._on_meet_ask)

        self.bridge.stream_chunk.connect(self.workspace.append_stream)
        self.bridge.status_text.connect(lambda s: self.workspace.set_busy(self._busy, s))
        self.bridge.turn_done.connect(self._on_turn_done)
        self.bridge.meet_chunk.connect(self.meet_win.append_gist)
        self.bridge.meet_done.connect(self._on_meet_done)
        self.bridge.models_ready.connect(lambda m: self.workspace.set_models(m, self.config.model))
        self.bridge.statuses_ready.connect(lambda st, disp: self.workspace.set_statuses_and_displays(st, disp, self.config.target_monitor))
        self.bridge.approval_req.connect(self._show_approval)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self._icon, self.qt_app)
        self.tray.setToolTip("Veil — CLI Harness & MCP Hub")
        menu = QMenu()
        act_open = QAction("Open Veil Workspace (Ctrl+Space)", menu)
        act_open.triggered.connect(self._toggle_workspace)
        act_meet = QAction("Toggle Meet Gist Overlay", menu)
        act_meet.triggered.connect(self._toggle_meet)
        act_quit = QAction("Quit Veil", menu)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_open)
        menu.addAction(act_meet)
        menu.addSeparator()
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self._toggle_workspace() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()

    def _register_hotkey(self) -> None:
        user32 = getattr(getattr(ctypes, "windll", None), "user32", None)
        if user32 is not None:
            try:
                user32.RegisterHotKey(None, _HOTKEY_ID, 0x0002, 0x20)  # Ctrl+Space
            except Exception:
                pass

    def _toggle_workspace(self) -> None:
        if self.workspace.isVisible():
            self.workspace.hide()
        else:
            self.workspace.show()
            self.workspace.raise_()
            self.workspace.activateWindow()

    def _toggle_meet(self) -> None:
        if self.meet_win.isVisible():
            self.meet_win.hide()
        else:
            self.meet_win.set_stealth(self.config.stealth_capture)
            self.meet_win.show()
            self.meet_win.raise_()

    def _toggle_stealth(self) -> None:
        self.config.stealth_capture = not self.config.stealth_capture
        self.config.save()
        self.workspace.set_stealth(self.config.stealth_capture)
        self.meet_win.set_stealth(self.config.stealth_capture)
        self.workspace.push_state(self.config)

    def _start_mcp_bridge(self) -> None:
        try:
            self._mcp_bridge = MCPBridgeServer(self._handle_mcp_rpc)
            self._mcp_bridge.start()
            ensure_veil_mcp_synced()
        except Exception:
            pass

    def _hydrate_workspace(self) -> None:
        self.workspace.push_state(self.config)
        self.workspace.set_mcps(list_all_mcps(), MCP_CATALOG)
        self.workspace.set_threads(self.harness.memory.list_threads(), self.harness.active_thread_id)
        threading.Thread(target=self._refresh_async, daemon=True).start()

    def _refresh_async(self) -> None:
        statuses = [asdict(s) for s in detect_providers(self.config)]
        displays = [asdict(d) for d in ScreenCapture.list_displays()]
        self.bridge.statuses_ready.emit(statuses, displays)
        self.bridge.models_ready.emit(list_all_models())

    def _on_send_prompt(self, text: str) -> None:
        if self._busy:
            return
        self._busy = True
        self.workspace.set_busy(True, "Running…")

        def _worker() -> None:
            try:
                res = self.harness.run(text, source="Text")
                self.bridge.turn_done.emit(text, res, "")
            except Exception as exc:
                self.bridge.turn_done.emit(text, None, str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_turn_done(self, prompt: str, res: HarnessResult | None, err: str) -> None:
        self._busy = False
        self.workspace.set_busy(False, "Ready")
        if err:
            self.workspace.finish_turn(prompt, f"Error: {err}", "Error", [], 0.0)
        elif res is not None:
            self.workspace.finish_turn(prompt, res.reply, res.provider, res.actions, res.elapsed_ms)
        self.workspace.set_threads(self.harness.memory.list_threads(), self.harness.active_thread_id)

    def _on_meet_ask(self, question: str) -> None:
        self.meet_win.set_status("Executing natively…")

        def _worker() -> None:
            try:
                gist = self.harness.run_meet_task(question)
                self.bridge.meet_done.emit(question, gist)
            except Exception as exc:
                self.bridge.meet_done.emit(question, f"Error: {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    def _on_meet_done(self, question: str, gist: str) -> None:
        self.meet_win.set_status("Ready")
        self.meet_win.show_gist(question, gist)

    def _on_callveil_text(self, text: str) -> tuple[str, bytes]:
        res = self.harness.run(text, source="CallVeil")
        return res.reply or "Done.", b""

    def _on_new_session(self) -> None:
        self.harness.reset_session()
        self.workspace.set_threads(self.harness.memory.list_threads(), "")

    def _on_select_thread(self, tid: str) -> None:
        msgs = self.harness.switch_thread(tid)
        self.workspace.set_thread_messages(msgs)
        self.workspace.set_threads(self.harness.memory.list_threads(), tid)

    def _on_provider_changed(self, prov: str) -> None:
        self.config.provider = prov
        self.config.save()
        self.harness.update_config(self.config)

    def _on_model_changed(self, model: str) -> None:
        self.config.model = model
        self.config.save()
        self.harness.update_config(self.config)

    def _on_exec_mode_changed(self, mode: str) -> None:
        self.config.execution_mode = mode
        self.config.save()

    def _on_theme_changed(self, style: str) -> None:
        self.config.ui_style = style
        self.config.save()

    def _on_launch_voice(self, preset: str) -> None:
        msg = self.harness.launch_voice(preset)
        self.workspace.set_busy(False, msg)

    def _on_workspace_changed(self, path: str) -> None:
        self.config.workspace_dir = path
        self.config.save()
        self.harness.update_config(self.config)
        self.workspace.push_state(self.config)

    def _on_sync_mcp(self) -> None:
        ensure_veil_mcp_synced()
        self.workspace.set_mcps(list_all_mcps(), MCP_CATALOG)
        self.workspace.set_busy(False, "Synced Veil MCP to all CLIs")

    def _on_install_catalog_mcp(self, cid: str) -> None:
        install_catalog_mcp(cid)
        self.workspace.set_mcps(list_all_mcps(), MCP_CATALOG)
        self.workspace.set_busy(False, f"Synced {cid} MCP to all CLIs")

    def _on_install_custom_mcp(self, name: str, cmd: str, args_str: str) -> None:
        args = shlex.split(args_str, posix=False) if args_str.strip() else []
        install_mcp_all(name, cmd, args)
        self.workspace.set_mcps(list_all_mcps(), MCP_CATALOG)
        self.workspace.set_busy(False, f"Synced {name} MCP to all CLIs")

    def _on_remove_mcp(self, name: str) -> None:
        remove_mcp_all(name)
        self.workspace.set_mcps(list_all_mcps(), MCP_CATALOG)
        self.workspace.set_busy(False, f"Removed {name} from CLIs")

    def _on_save_context(self, data: dict[str, Any]) -> None:
        for k in ("agent_name", "profile_first_name", "profile_last_name", "user_nickname", "profile_email", "profile_phone", "personal_context"):
            if k in data:
                setattr(self.config, k, str(data[k] or ""))
        self.config.save()
        self.workspace.push_state(self.config)

    def _on_save_settings(self, data: dict[str, Any]) -> None:
        for k in ("model", "api_key", "codex_command_override", "permission_mode", "callveil_url"):
            if k in data:
                setattr(self.config, k, str(data[k] or ""))
        if "target_monitor" in data:
            self.config.target_monitor = max(1, int(data["target_monitor"] or 1))
        self.config.save()
        self.harness.update_config(self.config)
        self.workspace.push_state(self.config)
        self.workspace.set_busy(False, "Settings saved")

    def _on_test_call(self) -> None:
        res = self.callveil.ring_phone("Test ring from Veil CLI Harness", mode="ring")
        self.workspace.set_busy(False, str(res.get("message") or ("Ringing phone…" if res.get("ok") else "Phone not connected")))

    def _ask_approval(self, description: str, timeout: float = 90.0) -> bool:
        if self._shutting_down:
            return False
        evt = threading.Event()
        box = [False]
        self.bridge.approval_req.emit(description, evt, box)
        evt.wait(timeout=timeout)
        return box[0]

    def _show_approval(self, description: str, evt: threading.Event, box: list[bool]) -> None:
        dlg = ApprovalDialog(description, stealth=self.config.stealth_capture)
        box[0] = dlg.exec() == ApprovalDialog.DialogCode.Accepted
        evt.set()

    # ── All 11 Core Veil MCP Tools RPC Handler ──────────────────────────────
    def _handle_mcp_rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        exec_mode = str(getattr(self.config, "execution_mode", "hybrid") or "hybrid").strip().lower()
        if exec_mode == "offline" and method in {"screenshot", "ui_controls", "desktop_act", "cdp_eval"}:
            raise RuntimeError("Display MCP tools are disabled in Offline mode.")

        if method == "get_profile":
            return {"profile": self.config.format_personal_context(), "agent_name": self.config.agent_name}

        if method == "screenshot":
            mon = max(1, int(self.config.target_monitor or 1))
            max_e, q = self.config.screenshot_profile()
            shot = self.harness.screen.capture(monitor_index=mon, max_edge=max_e, jpeg_quality=q)
            return {"image_b64": shot.jpeg_base64, "display_spec": format_display_spec(shot, quality=self.config.screenshot_quality)}

        if method == "ui_controls":
            title, ctrls = self.harness.uia.list_controls(max_controls=28, timeout_sec=0.35)
            cdp = self.harness.cdp.dom_summary(max_items=28) if self.harness.cdp.is_available() else None
            return {"active_window": title, "controls": [f"[{c.index}] {c.role}: {c.name}" for c in ctrls[:28]], "cdp": cdp}

        if method == "desktop_act":
            if not self.harness._action_lock.acquire(timeout=5.0):
                raise RuntimeError("Veil is busy executing another desktop action.")
            try:
                results: list[str] = []
                mon = max(1, int(self.config.target_monitor or 1))
                shot = self.harness.screen.capture(monitor_index=mon, max_edge=1280, jpeg_quality=75)
                for raw in (params.get("steps") or []):
                    act = str(raw.get("action") or "").strip().lower()
                    risky = bool(raw.get("risky", False))
                    if risky and self.config.permission_mode != "turbo":
                        desc = str(raw.get("reason") or f"{act} {raw.get('target') or raw.get('text') or ''}").strip()
                        if not self._ask_approval(desc):
                            return {"cancelled": True, "executed": results}
                    out = self._run_win32_step(act, raw, shot)
                    results.append(out)
                    self.harness._mcp_actions_this_turn.append(f"mcp:{act}({raw.get('target') or raw.get('shortcut') or ''})")
                return {"executed": results}
            finally:
                self.harness._action_lock.release()

        if method == "cdp_eval":
            act = str(params.get("action") or "dom").lower()
            self.harness._mcp_actions_this_turn.append(f"mcp:cdp_{act}")
            if act == "navigate":
                return {"message": self.harness.cdp.navigate(str(params.get("url") or ""))}
            if act == "click":
                return {"message": self.harness.cdp.click_label(str(params.get("target") or ""))}
            if act == "type":
                self.harness.cdp.type_text(str(params.get("text") or ""), submit=False)
                return {"message": "Typed via Chrome CDP."}
            if act == "press":
                return {"message": self.harness.cdp.press_key(str(params.get("target") or params.get("text") or "enter"))}
            return {"cdp": self.harness.cdp.dom_summary(max_items=32)}

        if method == "notify":
            msg = str(params.get("message") or "").strip()
            if msg:
                self.bridge.status_text.emit(msg)
            return {"notified": bool(msg)}

        if method == "ask_user":
            q = str(params.get("question") or "").strip()
            return {"approved": self._ask_approval(q) if q else False, "question": q}

        if method == "call_user":
            mode = str(params.get("mode") or "ring").strip().lower()
            self.harness._mcp_actions_this_turn.append(f"mcp:call_user({mode})")
            if mode == "end":
                return self.callveil.end_call(str(params.get("reason") or "Ended via MCP"))
            return self.callveil.ring_phone(str(params.get("reason") or "Veil needs your attention."), mode=mode)

        if method == "memory_search":
            hits = self.harness.memory.search_memory(str(params.get("query") or ""), limit=int(params.get("limit") or 6))
            return {"results": hits}

        if method == "memory_remember":
            content = str(params.get("content") or "").strip()
            key = str(params.get("key") or params.get("kind") or "fact").strip()
            if content:
                self.harness.memory.upsert_fact(key, content)
            return {"stored": bool(content), "key": key}

        if method == "memory_forget":
            count = self.harness.memory.forget_fact(str(params.get("query") or params.get("id") or ""))
            return {"deleted": count > 0, "count": count}

        raise ValueError(f"Unknown MCP method: {method}")

    def _run_win32_step(self, act: str, raw: dict[str, Any], shot) -> str:
        inp = self.harness.input
        if act == "open":
            return inp.open_target(str(raw.get("target") or ""))
        if act in {"click", "double_click", "right_click", "move"} and raw.get("x") is not None and raw.get("y") is not None:
            px, py = shot.norm_to_screen(float(raw["x"]), float(raw["y"]))
            if act == "click":
                inp.click(px, py)
            elif act == "double_click":
                inp.double_click(px, py)
            elif act == "right_click":
                inp.right_click(px, py)
            else:
                inp.move_cursor(px, py)
            return f"{act}({px},{py})"
        if act == "click_control":
            _, ctrls = self.harness.uia.list_controls(max_controls=40, timeout_sec=0.35)
            want = str(raw.get("target") or "").strip().lower()
            hit = next((c for c in ctrls if want in (c.name or "").lower()), None)
            if hit:
                inp.click(hit.center_x, hit.center_y)
                return f"Clicked {hit.name}"
            raise RuntimeError(f"Control '{want}' not found.")
        if act == "type":
            inp.type_text(str(raw.get("text") or ""))
            return "Typed text"
        if act == "press":
            inp.press_shortcut(str(raw.get("shortcut") or raw.get("target") or "enter"))
            return f"Pressed {raw.get('shortcut') or raw.get('target')}"
        if act == "scroll":
            inp.scroll(int(raw.get("delta") or 3))
            return f"Scrolled {raw.get('delta') or 3}"
        if act == "wait":
            time.sleep(max(0.1, min(5.0, float(raw.get("delta") or 1))))
            return "Waited"
        return f"Executed {act}"

    def cleanup(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        try:
            self.harness.close()
        except Exception:
            pass
        try:
            self.callveil.stop()
        except Exception:
            pass
        if self._mcp_bridge is not None:
            try:
                self._mcp_bridge.stop()
            except Exception:
                pass

    def quit_app(self) -> None:
        self.cleanup()
        self.workspace.close()
        self.meet_win.close()
        self.tray.hide()
        self.qt_app.quit()

    def run(self) -> int:
        return self.qt_app.exec()
