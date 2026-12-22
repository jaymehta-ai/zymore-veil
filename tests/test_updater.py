import hashlib
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from veil.resources import find_resource
from veil.updater import (
    DEFAULT_UPDATE_MANIFEST_URL,
    UpdateInfo,
    check_for_update,
    download_installer,
    is_newer_version,
    launch_installer_detached,
    parse_update_payload,
    parse_version,
)


def test_version_comparison_and_manifest_parsing():
    assert parse_version("v0.2.0") == (0, 2, 0)
    assert is_newer_version("0.2.0", "0.1.0") is True
    assert is_newer_version("v1.0.0", "0.9.9") is True
    assert is_newer_version("0.1.0", "0.1.0") is False

    # Custom update.json manifest
    info = parse_update_payload(
        {
            "version": "0.2.0",
            "download_url": "https://example.com/VeilSetup-0.2.0.exe",
            "sha256": "ABCD",
            "notes": "Added PAYG mode",
        },
        current_version="0.1.0",
    )
    assert info is not None
    assert info.version == "0.2.0"
    assert info.sha256 == "abcd"

    # GitHub Releases API format
    gh = parse_update_payload(
        {
            "tag_name": "v0.3.1",
            "body": "Performance & update fixes",
            "assets": [
                {"name": "source.zip", "browser_download_url": "https://example.com/src.zip"},
                {"name": "VeilSetup-0.3.1.exe", "browser_download_url": "https://example.com/VeilSetup-0.3.1.exe"},
            ],
        },
        current_version="0.1.0",
    )
    assert gh is not None
    assert gh.version == "0.3.1"
    assert gh.download_url.endswith("VeilSetup-0.3.1.exe")


def test_find_resource_markdown_and_silero():
    assert find_resource("AGENT.md") is not None
    assert find_resource("MEET_AGENT.md") is not None


def test_streamed_update_download_progress_and_detached_launch(tmp_path, monkeypatch):
    payload_bytes = b"VEIL_INSTALLER_PAYLOAD_" * 4096
    digest = hashlib.sha256(payload_bytes).hexdigest()

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/release.json":
                body = (
                    '{"tag_name":"v9.9.9","assets":[{"name":"VeilSetup-9.9.9.exe",'
                    f'"browser_download_url":"http://127.0.0.1:{server.server_port}/VeilSetup-9.9.9.exe"}}]}}'
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload_bytes)))
            self.end_headers()
            self.wfile.write(payload_bytes)

        def log_message(self, format, *args):  # noqa: A002
            pass

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        assert "github.com/repos/jaymehta-ai/zymore-veil" in DEFAULT_UPDATE_MANIFEST_URL
        info = check_for_update(f"http://127.0.0.1:{server.server_port}/release.json", current_version="0.2.0")
        assert info is not None and info.version == "9.9.9"

        progress: list[tuple[int, int]] = []
        dl = download_installer(
            UpdateInfo(version="9.9.9", download_url=info.download_url, sha256=digest),
            progress_cb=lambda d, tot: progress.append((d, tot)),
        )
        assert dl.exists()
        assert dl.read_bytes() == payload_bytes
        assert progress and progress[-1] == (len(payload_bytes), len(payload_bytes))

        captured: list[list[str]] = []
        monkeypatch.setattr("veil.updater.subprocess.Popen", lambda args, **kw: captured.append(list(args)))
        launch_installer_detached(dl, silent=True)
        assert captured
        assert "/CLOSEAPPLICATIONS" in captured[0]
        assert "/RESTARTAPPLICATIONS" in captured[0]
    finally:
        server.shutdown()
        server.server_close()


def test_patch_update_detection_and_runtime_gate():
    from veil.updater import RUNTIME_VERSION, can_use_patch

    gh = parse_update_payload(
        {
            "tag_name": "v0.2.5",
            "assets": [
                {"name": "VeilSetup-0.2.5.exe", "browser_download_url": "https://example.com/VeilSetup-0.2.5.exe"},
                {"name": "VeilPatch-0.2.5.zip", "browser_download_url": "https://example.com/VeilPatch-0.2.5.zip"},
            ],
        },
        current_version="0.2.4",
    )
    assert gh is not None
    assert gh.patch_url.endswith("VeilPatch-0.2.5.zip")
    assert can_use_patch(gh, is_frozen=True) is True
    assert can_use_patch(gh, is_frozen=False) is False

    mismatch = UpdateInfo(
        version="0.3.0",
        download_url="https://example.com/VeilSetup-0.3.0.exe",
        patch_url="https://example.com/VeilPatch-0.3.0.zip",
        runtime_version="cuda13-different",
    )
    assert can_use_patch(mismatch, is_frozen=True) is False
    match = UpdateInfo(
        version="0.2.5",
        download_url="https://example.com/VeilSetup-0.2.5.exe",
        patch_url="https://example.com/VeilPatch-0.2.5.zip",
        runtime_version=RUNTIME_VERSION,
    )
    assert can_use_patch(match, is_frozen=True) is True


def test_phase3_security_hardening(tmp_path):
    import zipfile
    import pytest
    from veil.history import redact_pii
    from veil.plugins import PluginStore
    from veil.updater import _safe_extract_zip, is_newer_version
    from veil.win32.input import Win32Input

    # 1. Pre-release ranks below stable
    assert is_newer_version("0.2.25-rc1", "0.2.25") is False
    assert is_newer_version("0.2.25", "0.2.25-rc1") is True

    # 2. Zip-Slip traversal blocked
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../outside.txt", "pwned")
    with zipfile.ZipFile(evil_zip, "r") as zf:
        with pytest.raises(RuntimeError, match="unsafe zip entry"):
            _safe_extract_zip(zf, tmp_path / "stage")

    # 3. Plugin run_plugin uses shell=False so '& echo INJECTED' is passed literally, not executed
    pstore = PluginStore(path=tmp_path / "plugins.json")
    pstore.upsert_plugin(
        name="Echo Safe",
        description="Safe echo",
        command='python -c "import sys; print(sys.argv[1])" {input}',
        enabled=True,
    )
    out = pstore.run_plugin("echo-safe", "hello & echo PWNED")
    assert out == "hello & echo PWNED"

    # 4. Browser CLI flag injection blocked
    win_in = Win32Input()
    with pytest.raises(ValueError, match="unsafe browser URL"):
        win_in.open_url_in_browser("chrome", "--gpu-launcher=calc.exe")

    # 5. Expanded PII redaction scrubs AWS keys, JWTs, and password= values
    scrubbed = redact_pii("aws=AKIAIOSFODNN7EXAMPLE password=supersecret123 email=a@b.com")
    assert "AKIAIOSFODNN7EXAMPLE" not in scrubbed
    assert "supersecret123" not in scrubbed
    assert "a@b.com" not in scrubbed

