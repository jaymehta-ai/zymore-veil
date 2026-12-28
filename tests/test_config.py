"""Tests for VeilConfig defaults, legacy migration, profile.md, and per-CLI permission mapping."""

from __future__ import annotations

import json
import sys

from veil.config import (
    VeilConfig,
    format_cli_permission_preview,
    load_profile_md,
    normalize_display_mode,
    normalize_permission_mode,
    resolve_cli_permission_flags,
    save_profile_md,
)


def test_defaults_local_voice_off_and_hybrid_auto():
    cfg = VeilConfig()
    assert cfg.local_voice_enabled is True
    assert cfg.voice_backend == "veil_local"
    assert cfg.tts_enabled is True
    assert cfg.tts_natural_breathing is True
    assert cfg.execution_mode == "hybrid"
    assert cfg.display_access_enabled is True
    assert cfg.permission_mode == "auto"


def test_legacy_config_migration_ignores_removed_keys(tmp_path):
    cfg_path = tmp_path / "config.json"
    legacy = {
        "config_version": 8,
        "execution_mode": "offline",
        "permission_mode": "turbo",
        "screenshot_quality": "sharp",
        "continuous_screen_stream": True,
        "telemetry_enabled": True,
        "install_id": "old-id",
        "unknown_surreal_key": "ignored",
    }
    cfg_path.write_text(json.dumps(legacy), encoding="utf-8")
    loaded = VeilConfig.load(cfg_path)
    assert loaded.execution_mode == "off"
    assert loaded.display_access_enabled is False
    assert loaded.permission_mode == "bypass"
    assert loaded.local_voice_enabled is True
    assert loaded.voice_backend == "veil_local"
    assert loaded.tts_enabled is True


def test_profile_md_roundtrip(tmp_path):
    save_profile_md("Name: Jay\nRole: Builder", config_dir=tmp_path)
    assert "Name: Jay" in load_profile_md(config_dir=tmp_path)
    cfg = VeilConfig(user_nickname="Jay")
    ctx = cfg.format_personal_context(config_dir=tmp_path)
    assert "Preferred Name: Jay" in ctx
    assert "Role: Builder" in ctx


def test_per_cli_permission_flag_mapping():
    assert resolve_cli_permission_flags("antigravity", "auto") == ["--mode", "auto"]
    assert resolve_cli_permission_flags("antigravity", "review") == ["--mode", "plan"]
    assert resolve_cli_permission_flags("antigravity", "bypass") == ["--mode", "accept-edits", "--dangerously-skip-permissions"]

    assert resolve_cli_permission_flags("codex", "auto") == ["--sandbox", "workspace-write", "--ask-for-approval", "on-request"]
    assert resolve_cli_permission_flags("codex", "review") == ["--sandbox", "read-only", "--ask-for-approval", "on-request"]
    assert resolve_cli_permission_flags("codex", "bypass") == ["--yolo"]
    assert "--full-auto" not in resolve_cli_permission_flags("codex", "auto")

    assert resolve_cli_permission_flags("claude_cli", "auto") == ["--permission-mode", "auto"]
    assert resolve_cli_permission_flags("claude_cli", "review") == ["--permission-mode", "default"]
    assert resolve_cli_permission_flags("claude_cli", "bypass") == ["--permission-mode", "bypassPermissions"]

    assert resolve_cli_permission_flags("opencode_cli", "auto") == ["--auto"]
    assert resolve_cli_permission_flags("opencode_cli", "review") == []
    assert "opencode.json" in format_cli_permission_preview("opencode_cli", "review")


def test_normalize_helpers():
    assert normalize_display_mode("streaming") == "hybrid"
    assert normalize_display_mode("offline") == "off"
    assert normalize_permission_mode("request_review") == "review"
    assert normalize_permission_mode("turbo") == "bypass"


def test_zero_local_voice_imports_on_config_and_app_module():
    # Importing core modules must never eagerly import faster_whisper or kokoro_onnx
    import veil.ui.app  # noqa: F401

    for forbidden in ("faster_whisper", "kokoro_onnx", "surrealdb"):
        assert forbidden not in sys.modules
