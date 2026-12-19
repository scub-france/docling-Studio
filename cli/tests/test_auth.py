"""Tests for Docling Studio OIDC discovery, PKCE login, token cache, and 401 recovery."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

CLI_SRC = Path(__file__).resolve().parents[1] / "src"
if str(CLI_SRC) not in sys.path:
    sys.path.insert(0, str(CLI_SRC))

from docling_studio_cli import (  # noqa: E402
    CliSettings,
    clear_cached_tokens,
    cli,
    import_into_studio,
    load_settings,
    resolve_studio_token,
)
from docling_studio_cli.auth import (  # noqa: E402
    DEV_PERSONA_GRANT_TYPE,
    load_cached_token,
    normalize_same_origin_endpoint,
    resolve_issuer_url,
    save_cached_token,
)
from docling_studio_cli.models import CachedStudioToken  # noqa: E402


def _make_fake_studio_and_oidc_server():
    """Spin up a single HTTP server acting as both Docling Studio + an OIDC provider."""
    state: dict[str, object] = {
        "mode": "oidc",
        "accepted_tokens": {"pkce-access-token-1", "refreshed-token-2", "persona-alice-token"},
        "revoked_once": False,
        "auth_codes": {},
        "uploads": [],
        "imports": [],
        "refresh_calls": 0,
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            return

        def _base_url(self) -> str:
            return f"http://127.0.0.1:{self.server.server_port}"

        def _send_json(self, code: int, payload: dict) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            parsed = urlsplit(self.path)
            if parsed.path == "/api/health":
                self._send_json(200, {"status": "ok", "version": "0.8.0"})
                return
            if parsed.path == "/api/auth/config":
                self._send_json(
                    200,
                    {
                        "mode": state["mode"],
                        "issuerUrl": "/api/fake-oidc",
                        "clientId": "docling-studio",
                        "scopes": ["openid", "profile", "email"],
                        "personas": [
                            {
                                "id": "alice",
                                "email": "alice@alpha.example",
                                "displayName": "Alice Admin",
                                "orgId": "org-alpha",
                                "orgName": "Alpha Corp",
                                "roles": ["admin", "editor"],
                            }
                        ],
                    },
                )
                return
            if parsed.path == "/api/fake-oidc/.well-known/openid-configuration":
                issuer = f"{self._base_url()}/api/fake-oidc"
                self._send_json(
                    200,
                    {
                        "issuer": issuer,
                        "authorization_endpoint": f"{issuer}/authorize",
                        "token_endpoint": f"{issuer}/token",
                    },
                )
                return
            if parsed.path == "/api/auth/me":
                auth_header = self.headers.get("Authorization", "")
                token = auth_header.removeprefix("Bearer ").strip()
                if token not in state["accepted_tokens"]:
                    self._send_json(401, {"detail": "Unauthorized"})
                    return
                self._send_json(
                    200,
                    {
                        "userId": "usr_alice",
                        "orgId": "org-alpha",
                        "roles": ["admin", "editor"],
                        "email": "alice@alpha.example",
                        "displayName": "Alice Admin",
                    },
                )
                return
            if parsed.path == "/api/fake-oidc/authorize":
                query = parse_qs(parsed.query)
                code = f"auth-code-{len(state['auth_codes']) + 1}"
                state["auth_codes"][code] = {
                    "code_challenge": query["code_challenge"][0],
                    "redirect_uri": query["redirect_uri"][0],
                    "client_id": query["client_id"][0],
                }
                redirect_target = f"{query['redirect_uri'][0]}?" + urlencode(
                    {"code": code, "state": query["state"][0]}
                )
                self.send_response(302)
                self.send_header("Location", redirect_target)
                self.end_headers()
                return
            self._send_json(404, {"detail": "Not found"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length)
            parsed = urlsplit(self.path)

            if parsed.path == "/api/fake-oidc/token":
                form = {k: v[0] for k, v in parse_qs(raw_body.decode("utf-8")).items()}
                grant = form.get("grant_type")
                if grant == "authorization_code":
                    rec = state["auth_codes"].pop(form["code"])
                    digest = hashlib.sha256(form["code_verifier"].encode("ascii")).digest()
                    expected_challenge = (
                        base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
                    )
                    assert rec["code_challenge"] == expected_challenge
                    assert rec["redirect_uri"] == form["redirect_uri"]
                    self._send_json(
                        200,
                        {
                            "access_token": "pkce-access-token-1",
                            "refresh_token": "refresh-token-1",
                            "token_type": "Bearer",
                            "expires_in": 3600,
                        },
                    )
                    return
                if grant == DEV_PERSONA_GRANT_TYPE:
                    assert form.get("persona_id") == "alice"
                    self._send_json(
                        200,
                        {
                            "access_token": "persona-alice-token",
                            "token_type": "Bearer",
                            "expires_in": 3600,
                        },
                    )
                    return
                if grant == "refresh_token":
                    state["refresh_calls"] += 1
                    assert form.get("refresh_token") == "refresh-token-1"
                    self._send_json(
                        200,
                        {
                            "access_token": "refreshed-token-2",
                            "refresh_token": "refresh-token-2",
                            "token_type": "Bearer",
                            "expires_in": 3600,
                        },
                    )
                    return
                self._send_json(400, {"error": "unsupported_grant_type"})
                return

            auth_header = self.headers.get("Authorization", "")
            token = auth_header.removeprefix("Bearer ").strip()
            if parsed.path == "/api/documents/upload":
                if token not in state["accepted_tokens"]:
                    self._send_json(401, {"detail": "Unauthorized"})
                    return
                state["uploads"].append(token)
                self._send_json(200, {"id": "doc-123", "filename": "sample.pdf", "pageCount": 1})
                return
            if parsed.path == "/api/analyses/import":
                if token not in state["accepted_tokens"]:
                    self._send_json(401, {"detail": "Unauthorized"})
                    return
                state["imports"].append(token)
                self._send_json(
                    200,
                    {"id": "ana-456", "documentId": "doc-123", "status": "COMPLETED"},
                )
                return

            self._send_json(404, {"detail": "Not found"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}", state


class StudioOidcAuthTests(unittest.TestCase):
    def test_resolve_issuer_url_handles_relative_and_absolute(self):
        self.assertEqual(
            resolve_issuer_url("https://studio.example.com/", "/api/fake-oidc"),
            "https://studio.example.com/api/fake-oidc",
        )
        self.assertEqual(
            resolve_issuer_url("http://localhost:3000", "https://auth.example.com/realms/main/"),
            "https://auth.example.com/realms/main",
        )
        self.assertEqual(
            normalize_same_origin_endpoint(
                "http://document-parser:8000/api/fake-oidc/authorize",
                studio_url="http://localhost:3000",
                raw_issuer_url="/api/fake-oidc",
            ),
            "http://localhost:3000/api/fake-oidc/authorize",
        )
        self.assertEqual(
            normalize_same_origin_endpoint(
                "https://auth.example.com/realms/main/protocol/openid-connect/auth",
                studio_url="http://localhost:3000",
                raw_issuer_url="https://auth.example.com/realms/main",
            ),
            "https://auth.example.com/realms/main/protocol/openid-connect/auth",
        )

    def test_pkce_flow_caches_token_and_uploads_to_oidc_studio(self):
        server, base_url, state = _make_fake_studio_and_oidc_server()
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp = Path(tmp_dir)
                tokens_file = tmp / "tokens.json"
                pdf_file = tmp / "sample.pdf"
                pdf_file.write_bytes(b"%PDF-1.4 sample")

                def _fake_open_browser(url: str) -> bool:
                    # Simulate the user completing login in the browser via the authorize redirect.
                    threading.Thread(target=lambda: urlopen(url).read(), daemon=True).start()
                    return True

                with patch(
                    "docling_studio_cli.auth.webbrowser.open", side_effect=_fake_open_browser
                ):
                    result = import_into_studio(
                        base_url,
                        pdf_file,
                        {"name": "sample", "version": "1.9.0", "pages": {}},
                        tokens_path=tokens_file,
                    )

                self.assertEqual(result.document_id, "doc-123")
                self.assertEqual(result.analysis_id, "ana-456")
                self.assertEqual(state["uploads"], ["pkce-access-token-1"])
                self.assertEqual(state["imports"], ["pkce-access-token-1"])

                cached = load_cached_token(
                    base_url,
                    client_id="docling-studio",
                    tokens_path=tokens_file,
                )
                self.assertIsNotNone(cached)
                self.assertEqual(cached.access_token, "pkce-access-token-1")
                self.assertEqual(stat.S_IMODE(tokens_file.stat().st_mode), 0o600)

                # Second import reuses the cached token without opening the browser again.
                with patch(
                    "docling_studio_cli.auth.webbrowser.open",
                    side_effect=AssertionError("browser should not reopen when token is cached"),
                ):
                    result2 = import_into_studio(
                        base_url,
                        pdf_file,
                        {"name": "sample", "version": "1.9.0", "pages": {}},
                        tokens_path=tokens_file,
                    )
                self.assertEqual(result2.analysis_id, "ana-456")
        finally:
            server.shutdown()
            server.server_close()

    def test_expired_cached_token_uses_refresh_token_without_browser(self):
        server, base_url, state = _make_fake_studio_and_oidc_server()
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                tokens_file = Path(tmp_dir) / "tokens.json"
                save_cached_token(
                    CachedStudioToken(
                        studio_url=base_url,
                        client_id="docling-studio",
                        issuer_url=f"{base_url}/api/fake-oidc",
                        access_token="stale-access-token",
                        refresh_token="refresh-token-1",
                        expires_at=time.time() - 10,
                    ),
                    tokens_path=tokens_file,
                )
                with patch(
                    "docling_studio_cli.auth.webbrowser.open",
                    side_effect=AssertionError("refresh_token should avoid browser PKCE"),
                ):
                    token = resolve_studio_token(base_url, tokens_path=tokens_file)
                self.assertEqual(token, "refreshed-token-2")
                self.assertEqual(state["refresh_calls"], 1)
        finally:
            server.shutdown()
            server.server_close()

    def test_http_401_invalidates_stale_cached_token_and_reauthenticates_once(self):
        server, base_url, state = _make_fake_studio_and_oidc_server()
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp = Path(tmp_dir)
                tokens_file = tmp / "tokens.json"
                pdf_file = tmp / "sample.pdf"
                pdf_file.write_bytes(b"%PDF-1.4 sample")

                save_cached_token(
                    CachedStudioToken(
                        studio_url=base_url,
                        client_id="docling-studio",
                        issuer_url=f"{base_url}/api/fake-oidc",
                        access_token="revoked-server-restarted-token",
                        expires_at=time.time() + 3600,
                    ),
                    tokens_path=tokens_file,
                )

                def _fake_open_browser(url: str) -> bool:
                    threading.Thread(target=lambda: urlopen(url).read(), daemon=True).start()
                    return True

                with patch(
                    "docling_studio_cli.auth.webbrowser.open", side_effect=_fake_open_browser
                ):
                    result = import_into_studio(
                        base_url,
                        pdf_file,
                        {"name": "sample", "version": "1.9.0", "pages": {}},
                        tokens_path=tokens_file,
                    )

                self.assertEqual(result.document_id, "doc-123")
                self.assertEqual(state["uploads"], ["pkce-access-token-1"])
        finally:
            server.shutdown()
            server.server_close()

    def test_login_logout_verify_and_token_masking_with_fake_oidc_persona(self):
        server, base_url, state = _make_fake_studio_and_oidc_server()
        state["mode"] = "fake-oidc"
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                cfg_file = Path(tmp_dir) / "settings.json"
                tokens_file = Path(tmp_dir) / "tokens.json"
                CliSettings(
                    studio_url=base_url,
                    studio_persona="alice",
                    studio_token="super-secret-jwt",
                ).save(cfg_file)
                saved_json = json.loads(cfg_file.read_text(encoding="utf-8"))
                self.assertNotIn("studio_token", saved_json)

                with patch.dict(os.environ, {"DOCLING_STUDIO_STUDIO_TOKEN": "super-secret-jwt"}):
                    loaded = load_settings(config_path=cfg_file)
                    self.assertEqual(loaded.studio_token, "super-secret-jwt")

                rc_login = cli.main(
                    [
                        "--config",
                        str(cfg_file),
                        "login",
                        "--studio-url",
                        base_url,
                        "--studio-persona",
                        "alice",
                    ]
                )
                self.assertEqual(rc_login, 0)
                cached = load_cached_token(
                    base_url,
                    client_id="docling-studio",
                    persona="alice",
                    tokens_path=tokens_file,
                )
                self.assertIsNotNone(cached)
                self.assertEqual(cached.access_token, "persona-alice-token")

                rc_logout = cli.main(
                    ["--config", str(cfg_file), "logout", "--studio-url", base_url]
                )
                self.assertEqual(rc_logout, 0)
                self.assertEqual(
                    clear_cached_tokens(studio_url=base_url, tokens_path=tokens_file), 0
                )
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
