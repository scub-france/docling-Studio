"""Tests for headless CLI M2M authentication (`client_credentials` & scoped API keys)."""

from __future__ import annotations

import base64
import io
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, unquote, urlsplit

CLI_SRC = Path(__file__).resolve().parents[1] / "src"
if str(CLI_SRC) not in sys.path:
    sys.path.insert(0, str(CLI_SRC))

from docling_studio_cli import (  # noqa: E402
    CliSettings,
    authenticate_with_client_credentials,
    check_studio_auth,
    cli,
    import_into_studio,
    load_settings,
    resolve_studio_token,
)
from docling_studio_cli.auth import (  # noqa: E402
    CLIENT_CREDENTIALS_GRANT_TYPE,
    load_cached_token,
    save_cached_token,
)
from docling_studio_cli.models import CachedStudioToken  # noqa: E402


def _make_m2m_studio_and_idp_server(*, auth_methods: list[str] | None = None):
    """Spin up an HTTP server acting as both Docling Studio and an OAuth2 M2M IdP."""
    supported_methods = auth_methods or ["client_secret_basic", "client_secret_post"]
    state: dict[str, object] = {
        "mode": "oidc",
        "valid_clients": {"ci-bot": "s3cr3t+with/chars"},
        "valid_api_keys": {"dsk_ci_scoped_key_123456"},
        "issued_tokens": set(),
        "token_requests": [],
        "uploads": [],
        "imports": [],
        "token_counter": 0,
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

        def _bearer_token(self) -> str:
            auth_header = self.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                return auth_header.removeprefix("Bearer ").strip()
            return ""

        def _is_authorized(self, token: str) -> bool:
            return token in state["issued_tokens"] or token in state["valid_api_keys"]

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
                        "issuerUrl": f"{self._base_url()}/idp",
                        "clientId": "docling-studio",
                        "scopes": ["openid", "profile", "email"],
                        "personas": [],
                    },
                )
                return
            if parsed.path == "/idp/.well-known/openid-configuration":
                issuer = f"{self._base_url()}/idp"
                self._send_json(
                    200,
                    {
                        "issuer": issuer,
                        "authorization_endpoint": f"{issuer}/authorize",
                        "token_endpoint": f"{issuer}/token",
                        "token_endpoint_auth_methods_supported": supported_methods,
                        "grant_types_supported": ["authorization_code", "client_credentials"],
                    },
                )
                return
            if parsed.path == "/api/auth/me":
                token = self._bearer_token()
                if not self._is_authorized(token):
                    self._send_json(401, {"detail": "Unauthorized"})
                    return
                if token in state["valid_api_keys"]:
                    self._send_json(
                        200,
                        {
                            "userId": "apikey:key_ci_1",
                            "orgId": "org-alpha",
                            "roles": [],
                            "displayName": "CI Scoped Key",
                            "issuer": "api-key",
                        },
                    )
                    return
                self._send_json(
                    200,
                    {
                        "userId": "svc_ci_bot",
                        "orgId": "org-alpha",
                        "roles": ["editor"],
                        "displayName": "CI Bot",
                        "issuer": f"{self._base_url()}/idp",
                    },
                )
                return
            self._send_json(404, {"detail": "Not found"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length)
            parsed = urlsplit(self.path)

            if parsed.path == "/idp/token":
                form = {k: v[0] for k, v in parse_qs(raw_body.decode("utf-8")).items()}
                auth_header = self.headers.get("Authorization", "")
                auth_method = "client_secret_post"
                client_id = form.get("client_id", "")
                client_secret = form.get("client_secret", "")
                if auth_header.startswith("Basic "):
                    auth_method = "client_secret_basic"
                    decoded = base64.b64decode(auth_header.removeprefix("Basic ").strip()).decode(
                        "utf-8"
                    )
                    raw_id, _, raw_secret = decoded.partition(":")
                    client_id = unquote(raw_id)
                    client_secret = unquote(raw_secret)

                state["token_requests"].append(
                    {
                        "grant_type": form.get("grant_type"),
                        "auth_method": auth_method,
                        "client_id": client_id,
                        "scope": form.get("scope"),
                        "audience": form.get("audience"),
                    }
                )
                if form.get("grant_type") != CLIENT_CREDENTIALS_GRANT_TYPE:
                    self._send_json(400, {"error": "unsupported_grant_type"})
                    return
                if auth_method not in supported_methods:
                    self._send_json(401, {"error": "invalid_client"})
                    return
                if state["valid_clients"].get(client_id) != client_secret:
                    self._send_json(401, {"error": "invalid_client"})
                    return

                state["token_counter"] += 1
                token = f"m2m-jwt-token-{state['token_counter']}"
                state["issued_tokens"].add(token)
                self._send_json(
                    200,
                    {
                        "access_token": token,
                        "token_type": "Bearer",
                        "expires_in": 3600,
                    },
                )
                return

            token = self._bearer_token()
            if parsed.path == "/api/documents/upload":
                if not self._is_authorized(token):
                    self._send_json(401, {"detail": "Unauthorized"})
                    return
                state["uploads"].append(token)
                self._send_json(200, {"id": "doc-m2m-1", "filename": "ci.pdf", "pageCount": 2})
                return
            if parsed.path == "/api/analyses/import":
                if not self._is_authorized(token):
                    self._send_json(401, {"detail": "Unauthorized"})
                    return
                state["imports"].append(token)
                self._send_json(
                    200,
                    {"id": "ana-m2m-1", "documentId": "doc-m2m-1", "status": "COMPLETED"},
                )
                return

            self._send_json(404, {"detail": "Not found"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}", state


class HeadlessM2mAuthTests(unittest.TestCase):
    def test_client_credentials_basic_and_post_grants_and_validation(self) -> None:
        server, base_url, state = _make_m2m_studio_and_idp_server()
        try:
            entry_basic = authenticate_with_client_credentials(
                studio_url=base_url,
                token_endpoint=f"{base_url}/idp/token",
                issuer_url=f"{base_url}/idp",
                client_id="ci-bot",
                client_secret="s3cr3t+with/chars",
                scopes=["store:write", "document:read"],
                audience="docling-studio-api",
                auth_method="client_secret_basic",
            )
            self.assertEqual(entry_basic.access_token, "m2m-jwt-token-1")
            self.assertEqual(entry_basic.grant_type, CLIENT_CREDENTIALS_GRANT_TYPE)
            self.assertEqual(
                state["token_requests"][-1],
                {
                    "grant_type": "client_credentials",
                    "auth_method": "client_secret_basic",
                    "client_id": "ci-bot",
                    "scope": "store:write document:read",
                    "audience": "docling-studio-api",
                },
            )

            entry_post = authenticate_with_client_credentials(
                studio_url=base_url,
                token_endpoint=f"{base_url}/idp/token",
                issuer_url=f"{base_url}/idp",
                client_id="ci-bot",
                client_secret="s3cr3t+with/chars",
                auth_method="client_secret_post",
            )
            self.assertEqual(entry_post.access_token, "m2m-jwt-token-2")
            self.assertEqual(state["token_requests"][-1]["auth_method"], "client_secret_post")

            with self.assertRaises(ValueError):
                authenticate_with_client_credentials(
                    studio_url=base_url,
                    token_endpoint=f"{base_url}/idp/token",
                    issuer_url=f"{base_url}/idp",
                    client_id="",
                    client_secret="secret",
                )
            with self.assertRaises(ValueError):
                authenticate_with_client_credentials(
                    studio_url=base_url,
                    token_endpoint=f"{base_url}/idp/token",
                    issuer_url=f"{base_url}/idp",
                    client_id="ci-bot",
                    client_secret="  ",
                )
            with self.assertRaises(ValueError):
                authenticate_with_client_credentials(
                    studio_url=base_url,
                    token_endpoint=f"{base_url}/idp/token",
                    issuer_url=f"{base_url}/idp",
                    client_id="ci-bot",
                    client_secret="secret",
                    auth_method="private_key_jwt",
                )
        finally:
            server.shutdown()
            server.server_close()

    def test_resolve_studio_token_client_credentials_caches_isolates_and_refreshes_headlessly(
        self,
    ) -> None:
        server, base_url, state = _make_m2m_studio_and_idp_server(
            auth_methods=["client_secret_post"]
        )
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                tokens_file = Path(tmp_dir) / "tokens.json"
                # Seed an unrelated interactive PKCE token to verify cache isolation.
                save_cached_token(
                    CachedStudioToken(
                        studio_url=base_url,
                        client_id="ci-bot",
                        issuer_url=f"{base_url}/idp",
                        access_token="interactive-pkce-token",
                        expires_at=time.time() + 3600,
                    ),
                    tokens_path=tokens_file,
                )

                with patch(
                    "docling_studio_cli.auth.webbrowser.open",
                    side_effect=AssertionError("client_credentials must never open a browser"),
                ):
                    token1 = resolve_studio_token(
                        base_url,
                        client_id_override="ci-bot",
                        client_secret="s3cr3t+with/chars",
                        scopes=["store:write"],
                        interactive_auth=False,
                        tokens_path=tokens_file,
                    )
                    self.assertEqual(token1, "m2m-jwt-token-1")
                    # Discovery only advertised client_secret_post, so CLI auto-negotiated it.
                    self.assertEqual(
                        state["token_requests"][0]["auth_method"], "client_secret_post"
                    )
                    self.assertEqual(state["token_requests"][0]["scope"], "store:write")

                    # Secret must NEVER be stored in tokens.json; file permissions must be 0o600.
                    raw_tokens = tokens_file.read_text(encoding="utf-8")
                    self.assertNotIn("s3cr3t+with/chars", raw_tokens)
                    self.assertEqual(stat.S_IMODE(tokens_file.stat().st_mode), 0o600)

                    # Second call reuses the cached M2M token without hitting /idp/token again.
                    token2 = resolve_studio_token(
                        base_url,
                        client_id_override="ci-bot",
                        client_secret="s3cr3t+with/chars",
                        interactive_auth=False,
                        tokens_path=tokens_file,
                    )
                    self.assertEqual(token2, "m2m-jwt-token-1")
                    self.assertEqual(len(state["token_requests"]), 1)

                    # Interactive PKCE token cache entry stayed untouched.
                    pkce_cached = load_cached_token(
                        base_url, client_id="ci-bot", tokens_path=tokens_file
                    )
                    self.assertIsNotNone(pkce_cached)
                    self.assertEqual(pkce_cached.access_token, "interactive-pkce-token")

                    # Expire the M2M cache entry -> automatically re-mints headlessly.
                    save_cached_token(
                        CachedStudioToken(
                            studio_url=base_url,
                            client_id="ci-bot",
                            issuer_url=f"{base_url}/idp",
                            grant_type=CLIENT_CREDENTIALS_GRANT_TYPE,
                            access_token="expired-m2m-token",
                            expires_at=time.time() - 10,
                        ),
                        tokens_path=tokens_file,
                    )
                    token3 = resolve_studio_token(
                        base_url,
                        client_id_override="ci-bot",
                        client_secret="s3cr3t+with/chars",
                        interactive_auth=False,
                        tokens_path=tokens_file,
                    )
                    self.assertEqual(token3, "m2m-jwt-token-2")
                    self.assertEqual(len(state["token_requests"]), 2)
        finally:
            server.shutdown()
            server.server_close()

    def test_scoped_api_key_and_client_credentials_non_interactive_import_and_auth_check(
        self,
    ) -> None:
        server, base_url, state = _make_m2m_studio_and_idp_server()
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp = Path(tmp_dir)
                tokens_file = tmp / "tokens.json"
                pdf_file = tmp / "ci.pdf"
                pdf_file.write_bytes(b"%PDF-1.4 ci test")

                with patch(
                    "docling_studio_cli.auth.webbrowser.open",
                    side_effect=AssertionError("headless M2M auth must never open a browser"),
                ):
                    # 1. Explicit scoped API key skips OIDC discovery completely.
                    res_key = import_into_studio(
                        base_url,
                        pdf_file,
                        {"name": "ci", "version": "1.9.0", "pages": {}},
                        studio_api_key="dsk_ci_scoped_key_123456",
                        interactive_auth=False,
                        tokens_path=tokens_file,
                    )
                    self.assertEqual(res_key.document_id, "doc-m2m-1")
                    self.assertEqual(state["uploads"], ["dsk_ci_scoped_key_123456"])
                    self.assertEqual(state["imports"], ["dsk_ci_scoped_key_123456"])
                    self.assertEqual(state["token_requests"], [])

                    # 2. Invalid API key fails immediately with 401 (no browser / retry).
                    with self.assertRaises(HTTPError) as err_ctx:
                        import_into_studio(
                            base_url,
                            pdf_file,
                            {"name": "ci", "version": "1.9.0", "pages": {}},
                            studio_api_key="dsk_revoked_or_invalid",
                            interactive_auth=False,
                            tokens_path=tokens_file,
                        )
                    self.assertEqual(err_ctx.exception.code, 401)

                    # 3. OAuth2 client_credentials import works non-interactively and recovers on 401.
                    save_cached_token(
                        CachedStudioToken(
                            studio_url=base_url,
                            client_id="ci-bot",
                            issuer_url=f"{base_url}/idp",
                            grant_type=CLIENT_CREDENTIALS_GRANT_TYPE,
                            access_token="stale-revoked-m2m-token",
                            expires_at=time.time() + 3600,
                        ),
                        tokens_path=tokens_file,
                    )
                    res_m2m = import_into_studio(
                        base_url,
                        pdf_file,
                        {"name": "ci", "version": "1.9.0", "pages": {}},
                        studio_client_id="ci-bot",
                        studio_client_secret="s3cr3t+with/chars",
                        interactive_auth=False,
                        tokens_path=tokens_file,
                    )
                    self.assertEqual(res_m2m.analysis_id, "ana-m2m-1")
                    self.assertEqual(state["uploads"][-1], "m2m-jwt-token-1")

                    # 4. check_studio_auth succeeds with both scoped API key and client_credentials.
                    key_check, key_principal = check_studio_auth(
                        base_url,
                        api_key="dsk_ci_scoped_key_123456",
                        interactive_auth=False,
                        tokens_path=tokens_file,
                    )
                    self.assertTrue(key_check.ok)
                    self.assertIsNotNone(key_principal)
                    self.assertEqual(key_principal.user_id, "apikey:key_ci_1")

                    m2m_check, m2m_principal = check_studio_auth(
                        base_url,
                        client_id_override="ci-bot",
                        client_secret="s3cr3t+with/chars",
                        interactive_auth=False,
                        tokens_path=tokens_file,
                    )
                    self.assertTrue(m2m_check.ok)
                    self.assertIsNotNone(m2m_principal)
                    self.assertEqual(m2m_principal.user_id, "svc_ci_bot")
        finally:
            server.shutdown()
            server.server_close()

    def test_settings_env_aliases_secret_masking_and_cli_login(self) -> None:
        server, base_url, _state = _make_m2m_studio_and_idp_server()
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                cfg_file = Path(tmp_dir) / "settings.json"
                CliSettings(
                    studio_url=base_url,
                    studio_token="raw-bearer-secret",
                    studio_api_key="dsk_ci_scoped_key_123456",
                    studio_client_id="ci-bot",
                    studio_client_secret="s3cr3t+with/chars",
                    studio_scopes=["document:write", "store:write"],
                ).save(cfg_file)

                # Secrets must NEVER be written to settings.json
                saved = json.loads(cfg_file.read_text(encoding="utf-8"))
                self.assertNotIn("studio_token", saved)
                self.assertNotIn("studio_api_key", saved)
                self.assertNotIn("studio_client_secret", saved)
                self.assertEqual(saved["studio_client_id"], "ci-bot")
                self.assertEqual(saved["studio_scopes"], ["document:write", "store:write"])

                env_vars = {
                    "DOCLING_STUDIO_API_KEY": "dsk_ci_scoped_key_123456",
                    "DOCLING_STUDIO_CLIENT_ID": "ci-bot",
                    "DOCLING_STUDIO_CLIENT_SECRET": "s3cr3t+with/chars",
                    "DOCLING_STUDIO_SCOPES": "document:write, store:write",
                }
                with patch.dict(os.environ, env_vars, clear=False):
                    loaded = load_settings(config_path=cfg_file)
                    self.assertEqual(loaded.studio_api_key, "dsk_ci_scoped_key_123456")
                    self.assertEqual(loaded.studio_client_id, "ci-bot")
                    self.assertEqual(loaded.studio_client_secret, "s3cr3t+with/chars")
                    self.assertEqual(loaded.studio_scopes, ["document:write", "store:write"])

                    # `config show` masks all secrets
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        rc_show = cli.main(["--config", str(cfg_file), "config", "show"])
                    self.assertEqual(rc_show, 0)
                    shown = json.loads(buf.getvalue())
                    self.assertEqual(shown["studio_api_key"], "***")
                    self.assertEqual(shown["studio_client_secret"], "***")
                    self.assertNotIn("dsk_ci_scoped_key_123456", buf.getvalue())
                    self.assertNotIn("s3cr3t+with/chars", buf.getvalue())

                # CLI headless login via client_credentials
                buf_login = io.StringIO()
                with (
                    patch(
                        "docling_studio_cli.auth.webbrowser.open",
                        side_effect=AssertionError("browser must not open"),
                    ),
                    redirect_stdout(buf_login),
                ):
                    rc_cc = cli.main(
                        [
                            "--config",
                            str(cfg_file),
                            "login",
                            "--studio-url",
                            base_url,
                            "--studio-client-id",
                            "ci-bot",
                            "--studio-client-secret",
                            "s3cr3t+with/chars",
                        ]
                    )
                self.assertEqual(rc_cc, 0)
                self.assertIn("svc_ci_bot", buf_login.getvalue())

                # CLI headless login via scoped API key
                buf_key = io.StringIO()
                with (
                    patch(
                        "docling_studio_cli.auth.webbrowser.open",
                        side_effect=AssertionError("browser must not open"),
                    ),
                    redirect_stdout(buf_key),
                ):
                    rc_key = cli.main(
                        [
                            "--config",
                            str(cfg_file),
                            "login",
                            "--studio-url",
                            base_url,
                            "--studio-api-key",
                            "dsk_ci_scoped_key_123456",
                        ]
                    )
                self.assertEqual(rc_key, 0)
                self.assertIn("apikey:key_ci_1", buf_key.getvalue())
                self.assertNotIn("Cached Studio credentials", buf_key.getvalue())
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
