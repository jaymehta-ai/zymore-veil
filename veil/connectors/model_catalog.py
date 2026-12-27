"""Dynamic Model & Effort catalog loader for Antigravity (agy), Codex, Claude Code, OpenCode, and REST APIs.

Never hardcodes stale model slugs. Queries live CLI binaries (`CREATE_NO_WINDOW`) or local caches
and exposes exact supported reasoning/effort levels per model with safe clamping.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from ..config import clamp_effort
from ..win32.subprocess_util import no_window_kwargs

_CATALOG_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_CACHE_TTL_SEC = 60.0

_EFFORT_ORDER = ("none", "low", "medium", "high", "xhigh", "max", "ultra")
_EFFORT_SUFFIX_RE = re.compile(r"-(none|low|medium|high|xhigh|max)$", flags=re.IGNORECASE)
_LABEL_EFFORT_RE = re.compile(r"\s*\((None|Low|Medium|High|XHigh|Max)\)\s*$", flags=re.IGNORECASE)


def _sort_efforts(levels: list[str] | set[str]) -> list[str]:
    clean = {str(x).strip().lower().replace("extra_high", "xhigh") for x in levels if str(x).strip()}
    ordered = [e for e in _EFFORT_ORDER if e in clean]
    for extra in sorted(clean):
        if extra not in ordered:
            ordered.append(extra)
    return ordered


def parse_agy_models_output(raw: str) -> list[dict[str, Any]]:
    """Parse `agy models` TSV output into grouped families with exact supported efforts & slug map."""
    families: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    for line in (raw or "").splitlines():
        s = line.strip()
        if not s or "\t" not in s:
            continue
        model_id, label = s.split("\t", 1)
        model_id, label = model_id.strip(), label.strip()
        if not model_id or "fetching" in model_id.lower():
            continue

        m_eff = _EFFORT_SUFFIX_RE.search(model_id)
        if m_eff:
            eff = m_eff.group(1).lower()
            fam_id = _EFFORT_SUFFIX_RE.sub("", model_id)
            fam_title = _LABEL_EFFORT_RE.sub("", label).strip() or fam_id
        else:
            eff = ""
            fam_id = model_id
            fam_title = label or model_id

        if fam_id not in families:
            order.append(fam_id)
            is_orch = "orchestrator" in fam_id.lower() or "orchestrator" in fam_title.lower()
            families[fam_id] = {
                "provider": "antigravity",
                "model": model_id,
                "family": fam_id,
                "title": fam_title,
                "sub": "agy CLI (planner/executor via /model)" if is_orch else "agy CLI",
                "available": True,
                "supported_efforts": [],
                "effort_slugs": {},
                "supports_effort": not is_orch,
            }
        entry = families[fam_id]
        if eff:
            entry["effort_slugs"][eff] = model_id
            if eff not in entry["supported_efforts"]:
                entry["supported_efforts"].append(eff)

    out: list[dict[str, Any]] = []
    for fid in order:
        entry = families[fid]
        effs = _sort_efforts(entry["supported_efforts"])
        entry["supported_efforts"] = effs
        entry["supports_effort"] = bool(effs) or entry["supports_effort"]
        # Pick default slug (prefer 'low' if present, else lowest supported)
        if effs:
            best_eff = clamp_effort("low", effs)
            entry["model"] = entry["effort_slugs"].get(best_eff, entry["model"])
        out.append(entry)
    return out


def fetch_agy_catalog(cli_path: str | None, *, force_refresh: bool = False, timeout: float = 8.0) -> list[dict[str, Any]]:
    now = time.monotonic()
    cached = _CATALOG_CACHE.get("antigravity")
    if not force_refresh and cached and (now - cached[0]) < _CACHE_TTL_SEC:
        return list(cached[1])
    if not cli_path:
        return []
    try:
        proc = subprocess.run(
            [cli_path, "models"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **no_window_kwargs(),
        )
        raw = (proc.stdout or "") + "\n" + (proc.stderr or "")
        items = parse_agy_models_output(raw)
        if items:
            _CATALOG_CACHE["antigravity"] = (now, items)
        return items
    except Exception:
        return list(cached[1]) if cached else []


def parse_codex_models_json(raw: Any) -> list[dict[str, Any]]:
    """Parse Codex `debug models --bundled` or `~/.codex/models_cache.json` payload."""
    data = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return []

    rows: list[Any] = []
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for key in ("models", "items", "data"):
            if isinstance(data.get(key), list):
                rows = data[key]
                break

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        slug = str(row.get("slug") or row.get("id") or row.get("model") or "").strip()
        if not slug or slug in seen:
            continue
        if row.get("stale") is True or row.get("deprecated") is True:
            continue
        vis = str(row.get("visibility") or "").strip().lower()
        if vis == "hide":
            continue
        seen.add(slug)

        raw_levels = row.get("supported_reasoning_levels") or row.get("reasoning_levels") or []
        levels: list[str] = []
        for lv in raw_levels:
            if isinstance(lv, dict):
                e = str(lv.get("effort") or lv.get("level") or "").strip().lower()
                if e:
                    levels.append(e)
            elif isinstance(lv, str) and lv.strip():
                levels.append(lv.strip().lower())
        levels = _sort_efforts(levels)
        title = str(row.get("display_name") or row.get("name") or slug).strip()
        out.append(
            {
                "provider": "codex",
                "model": slug,
                "family": slug,
                "title": title,
                "sub": f"Codex CLI ({', '.join(levels)})" if levels else "Codex CLI",
                "available": True,
                "supported_efforts": levels,
                "supports_effort": bool(levels),
            }
        )
    return out


def fetch_codex_catalog(
    codex_cmd: list[str] | None,
    *,
    home: Path | None = None,
    force_refresh: bool = False,
    timeout: float = 8.0,
) -> list[dict[str, Any]]:
    now = time.monotonic()
    cached = _CATALOG_CACHE.get("codex")
    if not force_refresh and cached and (now - cached[0]) < _CACHE_TTL_SEC:
        return list(cached[1])

    # 1. Prefer `~/.codex/models_cache.json` (live account/plan-scoped models from Codex CLI)
    cache_file = (home or Path.home()) / ".codex" / "models_cache.json"
    if cache_file.is_file():
        try:
            items = parse_codex_models_json(cache_file.read_text(encoding="utf-8"))
            if items:
                _CATALOG_CACHE["codex"] = (now, items)
                return items
        except OSError:
            pass

    # 2. Fallback to `codex debug models --bundled` only when authenticated but no account cache exists yet
    auth_file = (home or Path.home()) / ".codex" / "auth.json"
    if codex_cmd and auth_file.is_file():
        try:
            proc = subprocess.run(
                [*codex_cmd, "debug", "models", "--bundled"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                **no_window_kwargs(),
            )
            if proc.returncode == 0 and proc.stdout.strip():
                items = parse_codex_models_json(proc.stdout)
                if items:
                    _CATALOG_CACHE["codex"] = (now, items)
                    return items
        except Exception:
            pass

    if codex_cmd:
        return [
            {
                "provider": "codex",
                "model": "",
                "family": "codex-default",
                "title": "Codex CLI (default)",
                "sub": "Codex CLI",
                "available": True,
                "supported_efforts": ["low", "medium", "high", "xhigh"],
                "supports_effort": True,
            }
        ]
    return []


def resolve_agy_model_and_effort(
    model: str,
    effort: str,
    catalog: list[dict[str, Any]] | None = None,
) -> tuple[str, str]:
    """Resolve an Antigravity (model, effort) pair against the live catalog.

    If the chosen family uses baked-in effort slugs (e.g. `gemini-helium-low`), returns
    (baked_slug, '') so `--effort` is NOT passed redundantly. Otherwise returns (model, clamped_effort).
    """
    req_model = (model or "").strip()
    req_eff = (effort or "low").strip().lower().replace("extra_high", "xhigh")
    if req_eff == "none":
        req_eff = "low"

    if not req_model:
        return "", req_eff

    # Direct baked-effort slug: swap suffix if user picked a different effort in the same family
    m_suf = _EFFORT_SUFFIX_RE.search(req_model)
    fam_key = _EFFORT_SUFFIX_RE.sub("", req_model) if m_suf else req_model

    if catalog:
        for item in catalog:
            if item.get("provider") != "antigravity":
                continue
            slugs = item.get("effort_slugs") or {}
            if item.get("family") == fam_key or item.get("model") == req_model or req_model in slugs.values():
                supported = item.get("supported_efforts") or []
                if slugs and supported:
                    eff = clamp_effort(req_eff, supported)
                    return str(slugs.get(eff) or item["model"]), ""
                if not item.get("supports_effort", True):
                    return str(item["model"]), ""
                return str(item["model"]), clamp_effort(req_eff, supported)
        # Model is not in the authenticated CLI catalog — fall back to CLI default
        return "", clamp_effort(req_eff, ["low", "medium", "high"])

    if m_suf:
        return req_model, ""
    return req_model, req_eff


def resolve_codex_model_and_effort(
    model: str,
    effort: str,
    catalog: list[dict[str, Any]] | None = None,
) -> tuple[str, str]:
    """Resolve a Codex (model, effort) pair, clamping unsupported levels to the lowest supported level."""
    req_model = (model or "").strip()
    req_eff = (effort or "low").strip().lower().replace("extra_high", "xhigh")
    if catalog and req_model:
        for item in catalog:
            if item.get("provider") == "codex" and item.get("model") == req_model:
                supported = item.get("supported_efforts") or []
                if not supported:
                    return req_model, ""
                return req_model, clamp_effort(req_eff, supported)
        # Model is not in the authenticated Codex catalog — clamp to first available plan model
        first = next((item for item in catalog if item.get("provider") == "codex"), None)
        if first:
            supported = first.get("supported_efforts") or []
            return str(first.get("model") or ""), (clamp_effort(req_eff, supported) if supported else "")
    return req_model, clamp_effort(req_eff, ["low", "medium", "high", "xhigh"])


def invalidate_catalog_cache() -> None:
    _CATALOG_CACHE.clear()
    try:
        from . import opencode_cli

        opencode_cli._OPENCODE_MODELS_CACHE = (0.0, [])
    except Exception:
        pass
