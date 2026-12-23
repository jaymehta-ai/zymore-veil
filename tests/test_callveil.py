"""Unit tests for CallVeil pairing, VAPID Web Push, PWA controls, and bidirectional sync."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from veil.call_agent import (
    CallVeilClient,
    build_pair_url,
    ensure_callveil_credentials,
    ensure_vapid_keys,
    get_pairing_info,
    vapid_keys_path,
)
from veil.config import VeilConfig
from veil.ui.app import VeilApplication
from veil.ui.settings_html import SETTINGS_HTML


def _b64url_decode(val: str) -> bytes:
    pad = "=" * ((4 - len(val) % 4) % 4)
    return base64.urlsafe_b64decode(val + pad)


def test_vapid_key_generation_and_persistence(tmp_path: Path):
    keys1 = ensure_vapid_keys(config_dir=tmp_path)
    assert vapid_keys_path(tmp_path).is_file()
    pub_bytes = _b64url_decode(keys1["public_key"])
    assert len(pub_bytes) == 65
    assert pub_bytes[0] == 0x04  # uncompressed EC P-256 point
    assert "BEGIN" in keys1["private_pem"]
    assert keys1["subject"].startswith("mailto:")

    # Reloading returns the exact same persisted keypair
    keys2 = ensure_vapid_keys(config_dir=tmp_path)
    assert keys2 == keys1


def test_pairing_id_key_and_link_helpers(tmp_path: Path):
    cfg = VeilConfig(
        callveil_url="https://callveil.zymore.tech/",
        callveil_device_id="",
        callveil_secret="",
    )
    cfg.save = MagicMock()  # avoid writing to real APPDATA

    dev, sec = ensure_callveil_credentials(cfg)
    assert dev.startswith("veil-")
    assert len(sec) >= 16

    info = get_pairing_info(cfg)
    assert info["device_id"] == dev
    assert info["secret"] == sec
    assert info["server_url"] == "https://callveil.zymore.tech"
    assert info["pair_url"] == build_pair_url(cfg)
    assert f"device={dev}" in info["pair_url"]
    assert "secret=" in info["pair_url"]

    # Settings HTML exposes Pairing ID, Pair Key, and Copy buttons for all three
    assert 'id="cvDeviceId"' in SETTINGS_HTML
    assert 'id="btnCopyPairId"' in SETTINGS_HTML
    assert 'id="cvPairKey"' in SETTINGS_HTML
    assert 'id="btnCopyPairKey"' in SETTINGS_HTML
    assert 'id="btnCopyPairLink"' in SETTINGS_HTML


def test_ring_phone_dispatches_high_priority_web_push_first(tmp_path: Path):
    cfg = VeilConfig(
        agent_name="Veil",
        callveil_url="https://callveil.zymore.tech",
        callveil_device_id="veil-0123456789abcdef01234567",
        callveil_secret="super-secret-call-key-123456",
    )
    client = CallVeilClient(cfg, config_dir=tmp_path)

    fake_sub = {
        "endpoint": "https://fcm.googleapis.com/fcm/send/fake-endpoint-123",
        "keys": {
            "p256dh": "BCkY0euJ1_2Q7aOq5SB2fakekey1234567890",
            "auth": "fakeauthsecret123456",
        },
    }

    call_order: list[str] = []

    def fake_webpush(**kwargs):
        call_order.append("webpush")
        assert kwargs["subscription_info"] == fake_sub
        assert kwargs["ttl"] == 60
        assert kwargs["headers"]["Urgency"] == "high"
        payload = json.loads(kwargs["data"])
        assert payload["type"] == "incoming_call"
        assert payload["caller"] == "Veil"
        assert payload["reason"] == "Build finished"
        assert payload["call_id"]
        assert "ring=1" in payload["url"]
        return MagicMock(status_code=201)

    fake_http_client = MagicMock()
    fake_http_client.__enter__.return_value = fake_http_client
    fake_http_client.__exit__.return_value = False

    def fake_get(url, params=None):
        assert url.endswith("/api/subscriptions")
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"ok": True, "subscriptions": [fake_sub]}
        return resp

    def fake_post(url, json=None):
        call_order.append("ws_push")
        assert url.endswith("/api/push")
        # Simulate PWA completely closed/swiped away (0 active WS phones)
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"ok": True, "notified": 0}
        return resp

    fake_http_client.get.side_effect = fake_get
    fake_http_client.post.side_effect = fake_post

    with patch("pywebpush.webpush", side_effect=fake_webpush), patch(
        "veil.call_agent.httpx.Client", return_value=fake_http_client
    ):
        res = client.ring_phone("Build finished", mode="ring")

    assert res["ok"] is True
    assert res["web_push_sent"] == 1
    assert res["ws_notified"] == 0
    assert res["notified"] == 1
    assert call_order == ["webpush", "ws_push"]


def test_bidirectional_control_sync_without_agent_mode():
    cfg = VeilConfig(
        provider="antigravity",
        model="gemini-2.5-pro",
        execution_mode="hybrid",
        permission_mode="auto",
        confirm_risky_actions=True,
    )
    cfg.save = MagicMock()

    emitted: list[tuple[object, tuple]] = []
    app_stub = SimpleNamespace(
        config=cfg,
        _busy=False,
        router=SimpleNamespace(
            update_config=MagicMock(),
            cancel_active=MagicMock(),
        ),
        bridge=SimpleNamespace(callveil_control_action="signal_ctrl"),
        _safe_emit=lambda sig, *args: emitted.append((sig, args)),
    )
    app_stub._callveil_pc_state = lambda: VeilApplication._callveil_pc_state(app_stub)

    # 1. Mode selector -> off (and legacy agent_mode ignored)
    st = VeilApplication._on_callveil_control(
        app_stub, {"exec_mode": "off", "share_screen": False, "agent_mode": True}
    )
    assert cfg.execution_mode == "off"
    assert st["exec_mode"] == "off"
    assert st["share_screen"] is False
    assert "agent_mode" not in st
    app_stub.router.cancel_active.assert_called_once()

    # 2. Provider + Permission selector -> codex + bypass
    st2 = VeilApplication._on_callveil_control(
        app_stub, {"provider": "codex", "permission_mode": "bypass", "exec_mode": "hybrid"}
    )
    assert cfg.provider == "codex"
    assert cfg.permission_mode == "bypass"
    assert cfg.confirm_risky_actions is False
    assert st2["provider"] == "codex"
    assert st2["permission_mode"] == "bypass"
    assert st2["exec_mode"] == "hybrid"

    # 3. New Context & Stop Agent actions emit main-thread control actions
    VeilApplication._on_callveil_control(app_stub, {"action": "reset_session"})
    VeilApplication._on_callveil_control(app_stub, {"action": "cancel_task"})
    actions = [args[0] for _, args in emitted]
    assert "reset_session" in actions
    assert "cancel_task" in actions
    assert "sync_ui" in actions


def test_callveil_pwa_assets_have_push_and_clean_controls():
    pwa_root = Path(r"D:\proj\Antigravity\callveil")
    if not pwa_root.exists():
        pytest.skip("CallVeil PWA repo not present on this machine")

    index_html = (pwa_root / "public" / "index.html").read_text(encoding="utf-8")
    sw_js = (pwa_root / "public" / "sw.js").read_text(encoding="utf-8")
    worker_js = (pwa_root / "src" / "worker.js").read_text(encoding="utf-8")

    # Legacy Agent Mode & streaming mode removed
    assert "btnPcAgent" not in index_html
    assert "agent_mode" not in index_html
    assert '"streaming"' not in index_html

    # 6 active harness controls present
    for token in (
        "btnPcScreen",
        "btnRefreshContext",
        "btnStopAgent",
        "selPcProvider",
        "antigravity",
        "codex",
        "claude_cli",
        "opencode_cli",
        "selPcPerm",
        "bypass",
        "review",
        "btnSendText",
        "/api/vapid-key",
        "/api/subscribe",
        "pushManager.subscribe",
    ):
        assert token in index_html

    # Service worker high-priority call notification & actions
    for token in (
        "veil-incoming-call",
        "silent: false",
        "renotify: true",
        "requireInteraction: true",
        'action: "answer"',
        'action: "decline"',
        "/api/call-decline",
    ):
        assert token in sw_js

    # Cloudflare Worker endpoints
    for route in (
        "/api/vapid-key",
        "/api/push-config",
        "/api/subscribe",
        "/api/subscriptions",
        "/api/call-decline",
    ):
        assert route in worker_js
