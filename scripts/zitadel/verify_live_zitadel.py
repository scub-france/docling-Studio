"""Live end-to-end verification of Docling Studio with real Zitadel OIDC + OAuth 2.1 MCP.

Runs 7 unmocked checks against a running Compose stack (`docker-compose.yml` +
`docker-compose.zitadel.yml`):
  1. GET /api/auth/config (mode=oidc, issuerUrl, seeded clientId)
  2. Unauthenticated GET /api/documents -> 401 + WWW-Authenticate: Bearer
  3. Unauthenticated POST /mcp (initialize) -> 401 + RFC 9728 resource_metadata
  4. GET /.well-known/oauth-protected-resource/mcp -> 200 + Zitadel AS & scopes
  5. Real Authorization Code + PKCE (S256) login against Zitadel for Alice & Bob
  6. GET /api/auth/me, GET /api/documents, and `docling-studio` CLI with Alice's JWT
  7. POST /mcp (initialize): Bob [viewer] -> 403 insufficient_scope; Alice [mcp] -> 200 OK

Never prints raw JWTs, authorization codes, or Zitadel PATs.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.cookiejar
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

DEFAULT_STUDIO_URL = "http://localhost:3080"
DEFAULT_COMPOSE_PROJECT = "docling-zitadel-demo"
DEFAULT_PASSWORD = os.environ.get("ZITADEL_DEMO_PASSWORD", "DoclingStudio!2026")
MCP_INIT_BODY: dict[str, Any] = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "zitadel-live-verifier", "version": "1.0.0"},
    },
}

# ANSI styles (disabled automatically when NO_COLOR is set)
_USE_COLOR = not os.environ.get("NO_COLOR")
BOLD = "\033[1m" if _USE_COLOR else ""
DIM = "\033[2m" if _USE_COLOR else ""
CYAN = "\033[36m" if _USE_COLOR else ""
GREEN = "\033[32m" if _USE_COLOR else ""
YELLOW = "\033[33m" if _USE_COLOR else ""
RED = "\033[31m" if _USE_COLOR else ""
RESET = "\033[0m" if _USE_COLOR else ""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Capture 3xx responses instead of following redirects automatically."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _HtmlFormParser(HTMLParser):
    """Extract the first HTML form action and its input fields."""

    def __init__(self) -> None:
        super().__init__()
        self.forms: list[dict[str, Any]] = []
        self._current: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag.lower() == "form":
            self._current = {
                "action": attr_map.get("action", ""),
                "method": attr_map.get("method", "get").lower(),
                "inputs": {},
            }
            self.forms.append(self._current)
        elif tag.lower() == "input" and self._current is not None:
            name = attr_map.get("name", "")
            if name:
                self._current["inputs"][name] = attr_map.get("value", "")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "form":
            self._current = None


def _pause(pacing: bool, seconds: float = 0.8) -> None:
    if pacing:
        time.sleep(seconds)


def _banner(title: str) -> None:
    line = "─" * 78
    print(f"\n{CYAN}{line}{RESET}")
    print(f"{BOLD}{CYAN}  {title}{RESET}")
    print(f"{CYAN}{line}{RESET}", flush=True)


def _step(num: int, title: str) -> None:
    print(f"\n{BOLD}{YELLOW}[{num}/7] {title}{RESET}", flush=True)


def _ok(message: str) -> None:
    print(f"  {GREEN}PASS{RESET}  {message}", flush=True)


def _info(message: str) -> None:
    print(f"  {DIM}info{RESET}  {message}", flush=True)


def _fail(message: str) -> None:
    print(f"  {RED}FAIL{RESET}  {message}", file=sys.stderr, flush=True)


def http_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    form_body: dict[str, str] | None = None,
    opener: urllib.request.OpenerDirector | None = None,
    timeout: int = 15,
) -> tuple[int, dict[str, str], str]:
    req_headers = dict(headers or {})
    data: bytes | None = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    elif form_body is not None:
        data = urllib.parse.urlencode(form_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    fetch = opener.open if opener is not None else urllib.request.urlopen
    try:
        with fetch(req, timeout=timeout) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return (
                resp.status,
                resp_headers,
                resp.read().decode("utf-8", errors="replace"),
            )
    except urllib.error.HTTPError as exc:
        resp_headers = {k.lower(): v for k, v in exc.headers.items()}
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, resp_headers, body


def decode_jwt_payload(token: str) -> dict[str, Any]:
    """Decode JWT payload without printing or exposing the signature."""
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Expected a 3-part JWT access token from Zitadel")
    padded = parts[1] + "=" * (-len(parts[1]) % 4)
    raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    return json.loads(raw.decode("utf-8"))


def load_seed_summary(
    *,
    summary_file: str | None,
    compose_project: str,
) -> dict[str, Any]:
    if summary_file:
        return json.loads(Path(summary_file).read_text(encoding="utf-8"))

    env_client_id = os.environ.get("OIDC_CLIENT_ID", "").strip()
    env_project_id = os.environ.get("OIDC_AUDIENCE", "").strip()
    env_issuer = os.environ.get("OIDC_ISSUER_URL", "").strip()
    if env_client_id and env_project_id and env_issuer:
        return {
            "issuer_url": env_issuer,
            "project_id": env_project_id,
            "client_id": env_client_id,
        }

    for service in ("document-parser", "zitadel-seed"):
        cmd = [
            "docker",
            "compose",
            "-p",
            compose_project,
            "exec",
            "-T",
            service,
            "cat",
            "/bootstrap/seed-summary.json",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return json.loads(proc.stdout)

    raise RuntimeError(
        "Unable to load /bootstrap/seed-summary.json from Compose project "
        f"{compose_project!r}. Pass --summary-file or set OIDC_CLIENT_ID/OIDC_AUDIENCE/OIDC_ISSUER_URL."
    )


def pkce_login_zitadel(
    *,
    issuer_url: str,
    client_id: str,
    redirect_uri: str,
    scopes: list[str],
    username: str,
    password: str,
) -> dict[str, Any]:
    """Perform a real Authorization Code + PKCE (S256) login against Zitadel."""
    code_verifier = secrets.token_urlsafe(48)
    challenge_bytes = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = (
        base64.urlsafe_b64encode(challenge_bytes).rstrip(b"=").decode("ascii")
    )
    state = secrets.token_urlsafe(24)

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar),
        _NoRedirectHandler(),
    )

    auth_params = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(scopes),
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": state,
            "prompt": "login",
        }
    )
    current_url = f"{issuer_url.rstrip('/')}/oauth/v2/authorize?{auth_params}"
    auth_code: str | None = None
    pending_status: int | None = None
    pending_headers: dict[str, str] = {}
    pending_body: str = ""

    def _extract_code_from_redirect(next_url: str) -> str | None:
        if not next_url.startswith(redirect_uri):
            return None
        parsed = urllib.parse.urlsplit(next_url)
        qs = urllib.parse.parse_qs(parsed.query)
        if "error" in qs:
            raise RuntimeError(
                f"Zitadel OIDC error: {qs.get('error')} ({qs.get('error_description')})"
            )
        returned_state = (qs.get("state") or [""])[0]
        if returned_state != state:
            raise RuntimeError("OIDC state mismatch on callback")
        return (qs.get("code") or [""])[0]

    for _ in range(20):
        if pending_status is not None:
            status, headers, body = pending_status, pending_headers, pending_body
            pending_status = None
        else:
            status, headers, body = http_request("GET", current_url, opener=opener)

        if status in (301, 302, 303, 307, 308):
            location = headers.get("location", "")
            if not location:
                raise RuntimeError(
                    f"Redirect without Location header from {current_url}"
                )
            next_url = urllib.parse.urljoin(current_url, location)
            code = _extract_code_from_redirect(next_url)
            if code:
                auth_code = code
                break
            current_url = next_url
            continue

        if status != 200:
            raise RuntimeError(
                f"Unexpected HTTP {status} during Zitadel login at {current_url}"
            )

        parser = _HtmlFormParser()
        parser.feed(body)
        if not parser.forms:
            raise RuntimeError(f"No HTML login form found at {current_url}")

        submitted = False
        for form in parser.forms:
            inputs = dict(form["inputs"])
            action = urllib.parse.urljoin(current_url, form["action"] or current_url)
            if form["method"] == "get" and "/authorize/callback" in action:
                current_url = action
                submitted = True
                break
            if "password" in inputs:
                inputs["password"] = password
            elif "loginName" in inputs:
                inputs["loginName"] = username
            elif "/mfa/prompt" in action:
                inputs["skip"] = "true"
            else:
                continue

            post_status, post_headers, post_body = http_request(
                "POST", action, form_body=inputs, opener=opener
            )
            submitted = True
            current_url = action
            pending_status = post_status
            pending_headers = post_headers
            pending_body = post_body
            break

        if not submitted:
            raise RuntimeError(
                f"Unrecognized Zitadel login step at {current_url}; forms={parser.forms}"
            )

    if not auth_code:
        raise RuntimeError(f"Failed to obtain authorization code for {username}")

    token_status, _, token_body = http_request(
        "POST",
        f"{issuer_url.rstrip('/')}/oauth/v2/token",
        form_body={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": auth_code,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        },
    )
    if token_status != 200:
        raise RuntimeError(
            f"Zitadel token exchange failed (HTTP {token_status}): {token_body}"
        )
    return json.loads(token_body)


def _parse_mcp_response(body: str) -> dict[str, Any]:
    """Parse either JSON or SSE (`data: {...}`) MCP response payload."""
    stripped = body.strip()
    if stripped.startswith("{"):
        return json.loads(stripped)
    for line in stripped.splitlines():
        if line.startswith("data:"):
            candidate = line[len("data:") :].strip()
            if candidate.startswith("{"):
                return json.loads(candidate)
    raise ValueError(f"Could not parse MCP response payload: {stripped[:200]!r}")


def _extract_claim_summary(claims: dict[str, Any]) -> dict[str, Any]:
    roles_raw = claims.get("urn:zitadel:iam:org:project:roles")
    roles = sorted(roles_raw.keys()) if isinstance(roles_raw, dict) else []
    return {
        "iss": claims.get("iss"),
        "aud": claims.get("aud"),
        "sub": claims.get("sub"),
        "resourceowner_id": claims.get("urn:zitadel:iam:user:resourceowner:id"),
        "org_id": claims.get("urn:zitadel:iam:org:id"),
        "roles": roles,
    }


def run_cli_check(studio_url: str, alice_token: str) -> tuple[bool, str]:
    """Run `uvx --from ./cli docling-studio` against Studio without leaking raw tokens."""
    uvx_bin = shutil.which("uvx")
    if not uvx_bin:
        return False, "uvx not found on PATH"

    repo_root = Path(__file__).resolve().parents[2]
    cli_dir = repo_root / "cli"
    if not cli_dir.is_dir():
        return False, f"CLI directory not found at {cli_dir}"

    # Verify via `docling-studio login --studio-url ... --studio-token <redacted>`
    # (exercises /api/auth/config + /api/auth/me end-to-end without requiring Google Colab creds)
    cmd = [
        uvx_bin,
        "--from",
        str(cli_dir),
        "docling-studio",
        "login",
        "--studio-url",
        studio_url,
        "--studio-token",
        alice_token,
        "--no-browser",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    raw = (
        proc.stdout.strip()
        if proc.returncode == 0
        else (proc.stdout + "\n" + proc.stderr).strip()
    )
    output = raw.replace(alice_token, "<redacted>")
    return proc.returncode == 0, output


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify live Docling Studio + Zitadel OIDC and OAuth 2.1 MCP integration."
    )
    parser.add_argument(
        "--studio-url",
        default=DEFAULT_STUDIO_URL,
        help=f"Docling Studio base URL (default: {DEFAULT_STUDIO_URL})",
    )
    parser.add_argument(
        "--compose-project",
        default=DEFAULT_COMPOSE_PROJECT,
        help=f"Docker Compose project name (default: {DEFAULT_COMPOSE_PROJECT})",
    )
    parser.add_argument(
        "--summary-file",
        default=None,
        help="Optional local path to seed-summary.json instead of reading via docker compose exec",
    )
    parser.add_argument(
        "--demo-pacing",
        action="store_true",
        help="Add short pauses between checks for readable asciinema playback",
    )
    parser.add_argument(
        "--skip-cli",
        action="store_true",
        help="Skip invoking the local docling-studio CLI check",
    )
    args = parser.parse_args()

    studio_url = args.studio_url.rstrip("/")
    pacing = args.demo_pacing
    summary = load_seed_summary(
        summary_file=args.summary_file,
        compose_project=args.compose_project,
    )
    expected_issuer = str(summary["issuer_url"]).rstrip("/")
    expected_client_id = str(summary["client_id"])
    expected_project_id = str(summary["project_id"])
    redirect_uri = f"{studio_url}/auth/callback"

    _banner("Docling Studio x Zitadel — Live OIDC + OAuth 2.1 MCP Verification")
    _info(f"Studio URL : {studio_url}")
    _info(f"Zitadel IdP: {expected_issuer}")
    _info(f"Project ID : {expected_project_id}")
    _info(f"Client ID  : {expected_client_id}")
    _pause(pacing, 1.0)

    # 1. GET /api/auth/config
    _step(1, "GET /api/auth/config (public OIDC bootstrap discovery)")
    status, _, body = http_request("GET", f"{studio_url}/api/auth/config")
    if status != 200:
        _fail(f"Expected 200 from /api/auth/config, got {status}: {body}")
        return 1
    auth_config = json.loads(body)
    mode = auth_config.get("mode")
    issuer_url = str(auth_config.get("issuerUrl") or "").rstrip("/")
    client_id = str(auth_config.get("clientId") or "")
    advertised_scopes = list(auth_config.get("scopes") or [])
    if (
        mode != "oidc"
        or issuer_url != expected_issuer
        or client_id != expected_client_id
    ):
        _fail(
            f"Config mismatch: mode={mode!r}, issuerUrl={issuer_url!r}, clientId={client_id!r}"
        )
        return 1
    _ok(f"mode={mode!r}, issuerUrl={issuer_url!r}, clientId={client_id!r}")
    _info(f"advertised scopes: {advertised_scopes}")
    _pause(pacing)

    # 2. Unauthenticated GET /api/documents
    _step(2, "Unauthenticated GET /api/documents (API Bearer enforcement)")
    status, headers, _ = http_request("GET", f"{studio_url}/api/documents")
    www_auth = headers.get("www-authenticate", "")
    if status != 401 or not www_auth.lower().startswith("bearer"):
        _fail(
            f"Expected 401 + Bearer challenge, got HTTP {status}, WWW-Authenticate={www_auth!r}"
        )
        return 1
    _ok(f"HTTP 401 Unauthorized | WWW-Authenticate: {www_auth}")
    _pause(pacing)

    # 3. Unauthenticated POST /mcp
    _step(3, "Unauthenticated POST /mcp (RFC 9728 OAuth 2.1 Bearer challenge)")
    status, headers, _ = http_request(
        "POST",
        f"{studio_url}/mcp",
        headers={"Accept": "application/json, text/event-stream"},
        json_body=MCP_INIT_BODY,
    )
    mcp_www_auth = headers.get("www-authenticate", "")
    if (
        status != 401
        or "bearer" not in mcp_www_auth.lower()
        or "resource_metadata=" not in mcp_www_auth
        or "/.well-known/oauth-protected-resource" not in mcp_www_auth
    ):
        _fail(
            f"Expected 401 + RFC 9728 resource_metadata, got HTTP {status}: {mcp_www_auth!r}"
        )
        return 1
    _ok(f"HTTP 401 Unauthorized | WWW-Authenticate: {mcp_www_auth}")
    _pause(pacing)

    # 4. GET /.well-known/oauth-protected-resource/mcp
    _step(4, "GET /.well-known/oauth-protected-resource/mcp (RFC 9728 metadata)")
    status, _, body = http_request(
        "GET", f"{studio_url}/.well-known/oauth-protected-resource/mcp"
    )
    if status != 200:
        _fail(f"Expected 200 from protected resource metadata, got {status}: {body}")
        return 1
    prm = json.loads(body)
    auth_servers = [
        str(s).rstrip("/") for s in (prm.get("authorization_servers") or [])
    ]
    prm_scopes = list(prm.get("scopes_supported") or [])
    if expected_issuer not in auth_servers:
        _fail(f"Expected {expected_issuer!r} in authorization_servers={auth_servers!r}")
        return 1
    if not any(scope.startswith("urn:zitadel:") for scope in prm_scopes):
        _fail(f"Expected Zitadel scopes in scopes_supported={prm_scopes!r}")
        return 1
    _ok(f"resource={prm.get('resource')!r} | authorization_servers={auth_servers}")
    _info(f"scopes_supported: {prm_scopes}")
    _pause(pacing)

    # 5. Real PKCE (S256) login against live Zitadel for Alice and Bob
    _step(
        5, "Real Authorization Code + PKCE (S256) login against Zitadel (Alice & Bob)"
    )
    _info(f"Requesting /api/auth/config scopes: {advertised_scopes}")
    alice_tokens = pkce_login_zitadel(
        issuer_url=expected_issuer,
        client_id=expected_client_id,
        redirect_uri=redirect_uri,
        scopes=advertised_scopes,
        username="alice@docling.localhost",
        password=DEFAULT_PASSWORD,
    )
    alice_jwt = str(alice_tokens["access_token"])
    alice_claims = decode_jwt_payload(alice_jwt)
    alice_summary = _extract_claim_summary(alice_claims)
    _ok(
        "Alice JWT issued (sig redacted) | "
        f"sub={alice_summary['sub']} resourceowner={alice_summary['resourceowner_id']} "
        f"roles={alice_summary['roles']}"
    )
    _info(f"Alice iss={alice_summary['iss']!r} aud={alice_summary['aud']!r}")

    bob_tokens = pkce_login_zitadel(
        issuer_url=expected_issuer,
        client_id=expected_client_id,
        redirect_uri=redirect_uri,
        scopes=advertised_scopes,
        username="bob@docling.localhost",
        password=DEFAULT_PASSWORD,
    )
    bob_jwt = str(bob_tokens["access_token"])
    bob_claims = decode_jwt_payload(bob_jwt)
    bob_summary = _extract_claim_summary(bob_claims)
    _ok(
        "Bob   JWT issued (sig redacted) | "
        f"sub={bob_summary['sub']} resourceowner={bob_summary['resourceowner_id']} "
        f"roles={bob_summary['roles']}"
    )
    _pause(pacing)

    # 6. GET /api/auth/me, GET /api/documents, and CLI check with Alice's JWT
    _step(6, "Authenticated /api/auth/me, /api/documents, and CLI check (Alice)")
    alice_headers = {"Authorization": f"Bearer {alice_jwt}"}
    status, _, body = http_request(
        "GET", f"{studio_url}/api/auth/me", headers=alice_headers
    )
    if status != 200:
        _fail(f"GET /api/auth/me with Alice JWT returned HTTP {status}: {body}")
        return 1
    me = json.loads(body)
    me_roles = set(me.get("roles") or [])
    if not {"admin", "editor", "mcp"}.issubset(me_roles):
        _fail(
            f"Expected roles admin/editor/mcp in /api/auth/me, got {sorted(me_roles)}"
        )
        return 1
    _ok(
        f"GET /api/auth/me -> 200 OK | name={me.get('displayName')!r} "
        f"orgId={me.get('orgId')} roles={sorted(me_roles)}"
    )

    status, _, body = http_request(
        "GET", f"{studio_url}/api/documents", headers=alice_headers
    )
    if status != 200:
        _fail(f"GET /api/documents with Alice JWT returned HTTP {status}: {body}")
        return 1
    _ok("GET /api/documents -> 200 OK (Bearer JWT verified against Zitadel JWKS)")

    if not args.skip_cli:
        cli_ok, cli_out = run_cli_check(studio_url, alice_jwt)
        if not cli_ok:
            _fail(f"docling-studio CLI check failed: {cli_out}")
            return 1
        _ok(f"CLI docling-studio login --studio-token <redacted> -> exit 0 | {cli_out}")
    _pause(pacing)

    # 7. POST /mcp RBAC: Bob -> 403 insufficient_scope, Alice -> 200 OK
    _step(7, "POST /mcp OAuth 2.1 RBAC (Bob [viewer] -> 403 | Alice [mcp] -> 200)")
    mcp_headers_base = {"Accept": "application/json, text/event-stream"}

    bob_status, bob_headers, bob_body = http_request(
        "POST",
        f"{studio_url}/mcp",
        headers={**mcp_headers_base, "Authorization": f"Bearer {bob_jwt}"},
        json_body=MCP_INIT_BODY,
    )
    bob_www_auth = bob_headers.get("www-authenticate", "")
    if (
        bob_status != 403
        or "insufficient_scope" not in (bob_www_auth + bob_body).lower()
    ):
        _fail(
            f"Expected 403 insufficient_scope for Bob, got HTTP {bob_status} "
            f"(WWW-Authenticate={bob_www_auth!r}, body={bob_body[:160]!r})"
        )
        return 1
    _ok(f"Bob   POST /mcp -> HTTP 403 Forbidden | WWW-Authenticate: {bob_www_auth}")

    alice_status, _, alice_body = http_request(
        "POST",
        f"{studio_url}/mcp",
        headers={**mcp_headers_base, "Authorization": f"Bearer {alice_jwt}"},
        json_body=MCP_INIT_BODY,
    )
    if alice_status != 200:
        _fail(
            f"Expected 200 OK for Alice on POST /mcp, got HTTP {alice_status}: {alice_body}"
        )
        return 1
    mcp_json = _parse_mcp_response(alice_body)
    server_info = (mcp_json.get("result") or {}).get("serverInfo") or {}
    if not server_info:
        _fail(f"Expected MCP initialize result.serverInfo, got {mcp_json}")
        return 1
    _ok(
        f"Alice POST /mcp -> HTTP 200 OK | server={server_info.get('name')} "
        f"protocolVersion={(mcp_json.get('result') or {}).get('protocolVersion')}"
    )

    _banner("ALL 7 LIVE ZITADEL OIDC + MCP OAUTH 2.1 CHECKS PASSED")
    _pause(pacing, 1.5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
