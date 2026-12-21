from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from veil.config import VeilConfig
from veil.telemetry import TELEMETRY_HEARTBEAT_URL, ensure_install_id, send_heartbeat


def test_ensure_install_id_persists(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = VeilConfig()
    first = ensure_install_id(cfg, path=cfg_path)
    assert len(first) >= 8
    assert cfg_path.exists()
    reloaded = VeilConfig.load(cfg_path)
    assert reloaded.install_id == first
    assert ensure_install_id(reloaded, path=cfg_path) == first


def test_send_heartbeat_respects_opt_out(tmp_path: Path) -> None:
    cfg = VeilConfig(install_id="test-install-1234", telemetry_enabled=False)
    with patch("veil.telemetry.httpx.post") as mock_post:
        sent = send_heartbeat(cfg, event="startup", async_send=False)
    assert sent is False
    mock_post.assert_not_called()


def test_send_heartbeat_posts_payload() -> None:
    cfg = VeilConfig(install_id="test-install-1234", telemetry_enabled=True)
    with patch("veil.telemetry.httpx.post") as mock_post:
        mock_post.return_value.status_code = 200
        sent = send_heartbeat(cfg, event="startup", async_send=False)
    assert sent is True
    mock_post.assert_called_once()
    args, kwargs = mock_post.call_args
    assert args[0] == TELEMETRY_HEARTBEAT_URL
    assert kwargs["json"]["install_id"] == "test-install-1234"
    assert kwargs["json"]["event"] == "startup"
    assert kwargs["json"]["version"]
