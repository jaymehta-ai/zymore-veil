"""Tests for updater version comparison, Zip-Slip protection, and resource lookup."""

from __future__ import annotations

import zipfile

import pytest

from veil import __version__
from veil.resources import find_resource
from veil.updater import UpdateInfo, _safe_extract_zip, can_use_patch, is_newer_version


def test_version_is_synced_to_0_3_0():
    assert __version__ == "0.3.0"
    assert is_newer_version("0.3.1", "0.3.0") is True
    assert is_newer_version("0.3.0", "0.3.0") is False
    assert is_newer_version("0.2.27", "0.3.0") is False
    assert is_newer_version("0.3.0-rc1", "0.3.0") is False


def test_zip_slip_blocked(tmp_path):
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../outside.txt", "pwned")
    with zipfile.ZipFile(evil_zip, "r") as zf:
        with pytest.raises(RuntimeError, match="unsafe zip entry"):
            _safe_extract_zip(zf, tmp_path / "stage")


def test_can_use_patch_requires_patch_url():
    info_no = UpdateInfo(version="0.3.1", download_url="https://example.com/setup.exe", patch_url="")
    assert can_use_patch(info_no) is False


def test_find_resource_finds_license_and_not_deleted_agent_md():
    assert find_resource("LICENSE") is not None
    assert find_resource("AGENT.md") is None


def test_security_hardening_unsafe_launch_and_url_injection():
    from veil.win32.input import Win32Input

    inp = Win32Input()
    with pytest.raises(ValueError):
        inp.launch("evil.bat")
    with pytest.raises(ValueError):
        inp.launch("javascript:alert(1)")
    with pytest.raises(ValueError):
        inp.open_url_in_browser("chrome", "--gpu-launcher=calc.exe")
    with pytest.raises(ValueError):
        inp.open_url_in_browser("chrome", "file:///C:/Windows/win.ini")
