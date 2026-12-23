"""Unit tests for default low effort, dynamic Model/Effort catalogs (AGY + mock Codex), and hidden ConPTY voice."""

from __future__ import annotations

from unittest.mock import patch

from veil.config import VeilConfig, clamp_effort, format_cli_command_preview
from veil.connectors.codex import CodexConnector
from veil.connectors.model_catalog import (
    parse_agy_models_output,
    parse_codex_models_json,
    resolve_agy_model_and_effort,
    resolve_codex_model_and_effort,
)
from veil.connectors.pty_voice import strip_ansi


def test_default_effort_is_low_everywhere():
    cfg = VeilConfig()
    assert cfg.thinking_effort == "low"
    assert cfg.local_voice_enabled is False
    assert clamp_effort("none", ["low", "medium", "high"]) == "low"
    assert clamp_effort("low", ["medium", "high"]) == "medium"
    assert "--effort low" in format_cli_command_preview("antigravity", "", "low", "auto")


def test_parse_agy_models_groups_families_and_maps_efforts():
    raw = "\n".join(
        [
            "gemini-helium-low\tGemini Helium (Low)",
            "gemini-helium-medium\tGemini Helium (Medium)",
            "gemini-helium-high\tGemini Helium (High)",
            "gemini-helium-xhigh\tGemini Helium (XHigh)",
            "gemini-pro-orchestrator-neon\tOrchestrator (Neon)",
        ]
    )
    items = parse_agy_models_output(raw)
    assert len(items) == 2
    helium = items[0]
    assert helium["title"] == "Gemini Helium"
    assert helium["supported_efforts"] == ["low", "medium", "high", "xhigh"]
    assert helium["model"] == "gemini-helium-low"  # defaults to lowest supported ('low')

    # Resolving family + effort swaps to baked slug without redundant --effort
    slug, eff = resolve_agy_model_and_effort("gemini-helium-low", "high", catalog=items)
    assert slug == "gemini-helium-high"
    assert eff == ""

    # Orchestrator includes /model note
    orch = items[1]
    assert "planner/executor" in orch["sub"]


def test_mock_codex_dynamic_catalog_and_unsupported_effort_clamping():
    # Mock-tested (Codex CLI is not installed locally on this machine)
    raw_json = {
        "models": [
            {
                "slug": "gpt-6.1-sol",
                "display_name": "GPT-6.1 Sol",
                "supported_reasoning_levels": [{"effort": "low"}, {"effort": "medium"}, {"effort": "high"}, {"effort": "xhigh"}],
            },
            {
                "slug": "gpt-6.2-astra",
                "display_name": "GPT-6.2 Astra",
                "supported_reasoning_levels": ["medium", "high", "max", "ultra"],
            },
            {
                "slug": "gpt-old-stale",
                "display_name": "Stale Model",
                "stale": True,
                "supported_reasoning_levels": ["low"],
            },
        ]
    }
    catalog = parse_codex_models_json(raw_json)
    assert [m["model"] for m in catalog] == ["gpt-6.1-sol", "gpt-6.2-astra"]

    # Rejects/clamps unsupported 'none' on gpt-6.1-sol -> 'low'
    slug, eff = resolve_codex_model_and_effort("gpt-6.1-sol", "none", catalog=catalog)
    assert slug == "gpt-6.1-sol"
    assert eff == "low"

    # Clamps unsupported 'low' on gpt-6.2-astra -> lowest supported ('medium')
    slug2, eff2 = resolve_codex_model_and_effort("gpt-6.2-astra", "low", catalog=catalog)
    assert slug2 == "gpt-6.2-astra"
    assert eff2 == "medium"

    # CodexConnector emits exact `-m <slug> -c model_reasoning_effort=<level>`
    codex = CodexConnector(model="gpt-6.1-sol", effort="none", permission_mode="auto")
    with patch("veil.connectors.codex.find_codex_command", return_value=["codex.exe"]):
        cmd = codex._build_cmd("hello", catalog=catalog)
        assert "-m" in cmd and "gpt-6.1-sol" in cmd
        assert "-c" in cmd and "model_reasoning_effort=low" in cmd
        assert "model_reasoning_effort=none" not in cmd


def test_strip_ansi_cleans_conpty_escape_sequences():
    raw = "\x1b[32mVoice live connected\x1b[0m\r\n\x1b]0;Antigravity\x07Listening..."
    clean = strip_ansi(raw)
    assert "\x1b" not in clean
    assert "Voice live connected" in clean
    assert "Listening..." in clean
