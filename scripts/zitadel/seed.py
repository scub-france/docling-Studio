"""Idempotent Zitadel local demo seeder for Docling Studio.

Polls Zitadel readiness and `/bootstrap/pat.txt`, then provisions:
  - Project `Docling Studio` (role assertion + role check enabled)
  - Project roles: `admin`, `editor`, `viewer`, `mcp`
  - Public PKCE OIDC app `docling-studio` (JWT access tokens with role/userinfo assertions)
  - Demo users:
      - `alice@docling.localhost` (`admin`, `editor`, `mcp`)
      - `bob@docling.localhost` (`viewer`)
  - Shared bootstrap artifacts in `/bootstrap/`:
      - `zitadel.env` (sourced by `document-parser` at startup)
      - `seed-summary.json` (non-secret metadata for live verification)

Never logs or writes the Zitadel PAT.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ZITADEL_PORT = os.environ.get("ZITADEL_PORT", "8085").strip() or "8085"
ZITADEL_URL = (
    os.environ.get("ZITADEL_URL", "").strip() or f"http://zitadel.localhost:{ZITADEL_PORT}"
).rstrip("/")
STUDIO_PORT = os.environ.get("STUDIO_PORT", "3000").strip() or "3000"
BOOTSTRAP_DIR = Path(os.environ.get("BOOTSTRAP_DIR", "/bootstrap"))
PAT_PATH = BOOTSTRAP_DIR / "pat.txt"
ENV_PATH = BOOTSTRAP_DIR / "zitadel.env"
SUMMARY_PATH = BOOTSTRAP_DIR / "seed-summary.json"

PROJECT_NAME = "Docling Studio"
APP_NAME = "docling-studio"
DEMO_PASSWORD = os.environ.get("ZITADEL_DEMO_PASSWORD", "DoclingStudio!2026")
ROLES: tuple[tuple[str, str], ...] = (
    ("admin", "Admin"),
    ("editor", "Editor"),
    ("viewer", "Viewer"),
    ("mcp", "MCP Client"),
)
DEMO_USERS: tuple[dict[str, Any], ...] = (
    {
        "alias": "alice",
        "username": "alice@docling.localhost",
        "given_name": "Alice",
        "family_name": "Admin",
        "display_name": "Alice Admin",
        "roles": ["admin", "editor", "mcp"],
    },
    {
        "alias": "bob",
        "username": "bob@docling.localhost",
        "given_name": "Bob",
        "family_name": "Viewer",
        "display_name": "Bob Viewer",
        "roles": ["viewer"],
    },
)


def _log(message: str) -> None:
    print(f"[zitadel-seed] {message}", flush=True)


def wait_for_ready_and_pat(timeout_seconds: int = 120) -> str:
    """Wait until Zitadel `/debug/ready` returns 200 and `/bootstrap/pat.txt` is non-empty."""
    deadline = time.monotonic() + timeout_seconds
    ready_url = f"{ZITADEL_URL}/debug/ready"
    last_error = "not checked yet"

    while time.monotonic() < deadline:
        ready_ok = False
        try:
            req = urllib.request.Request(ready_url, method="GET")
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    ready_ok = True
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            last_error = f"ready probe failed: {exc}"

        if ready_ok and PAT_PATH.is_file():
            pat = PAT_PATH.read_text(encoding="utf-8").strip()
            if pat:
                try:
                    probe = ZitadelApiClient(ZITADEL_URL, pat)
                    probe.request("GET", "/management/v1/orgs/me")
                    _log("Zitadel management API is ready and bootstrap PAT is valid.")
                    return pat
                except (
                    RuntimeError,
                    urllib.error.URLError,
                    OSError,
                    TimeoutError,
                ) as exc:
                    last_error = f"management API not ready yet: {exc}"
            else:
                last_error = f"{PAT_PATH} is still empty"
        elif ready_ok:
            last_error = f"waiting for {PAT_PATH}"

        time.sleep(2)

    raise TimeoutError(
        f"Timed out after {timeout_seconds}s waiting for Zitadel readiness/PAT ({last_error})"
    )


class ZitadelApiClient:
    """Minimal stdlib REST client for Zitadel Management and v2 APIs."""

    def __init__(self, base_url: str, pat: str) -> None:
        self.base_url = base_url.rstrip("/")
        self._pat = pat

    def request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        allow_statuses: tuple[int, ...] = (),
        ignore_not_changed: bool = False,
    ) -> tuple[int, dict[str, Any]]:
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._pat}",
            "Accept": "application/json",
        }
        data: bytes | None = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8").strip()
                payload = json.loads(raw) if raw else {}
                return resp.status, payload
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace").strip()
            payload = {}
            if raw:
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    payload = {"raw": raw}
            if exc.code in allow_statuses:
                return exc.code, payload
            if (
                ignore_not_changed
                and exc.code == 400
                and (
                    "notchanged" in raw.lower()
                    or "no changes" in raw.lower()
                    or "not been changed" in raw.lower()
                )
            ):
                return exc.code, payload
            raise RuntimeError(
                f"Zitadel {method} {path} failed with HTTP {exc.code}: {raw}"
            ) from exc


def get_default_org(client: ZitadelApiClient) -> tuple[str, str]:
    _, payload = client.request("GET", "/management/v1/orgs/me")
    org = payload.get("org", {})
    org_id = str(org.get("id", "")).strip()
    org_name = str(org.get("name", "")).strip()
    if not org_id:
        raise RuntimeError(
            f"Could not determine Zitadel org ID from response: {payload}"
        )
    return org_id, org_name


def ensure_project(client: ZitadelApiClient) -> str:
    _, search = client.request(
        "POST",
        "/management/v1/projects/_search",
        {
            "queries": [
                {
                    "nameQuery": {
                        "name": PROJECT_NAME,
                        "method": "TEXT_QUERY_METHOD_EQUALS",
                    }
                }
            ]
        },
    )
    existing = search.get("result") or []
    if existing:
        project_id = str(existing[0]["id"])
        client.request(
            "PUT",
            f"/management/v1/projects/{project_id}",
            {
                "name": PROJECT_NAME,
                "projectRoleAssertion": True,
                "projectRoleCheck": True,
            },
            ignore_not_changed=True,
        )
        _log(f"Reusing project {PROJECT_NAME!r} (id={project_id}).")
        return project_id

    _, created = client.request(
        "POST",
        "/management/v1/projects",
        {
            "name": PROJECT_NAME,
            "projectRoleAssertion": True,
            "projectRoleCheck": True,
        },
    )
    project_id = str(created["id"])
    _log(f"Created project {PROJECT_NAME!r} (id={project_id}).")
    return project_id


def ensure_project_roles(client: ZitadelApiClient, project_id: str) -> None:
    for role_key, display_name in ROLES:
        status, _ = client.request(
            "POST",
            f"/management/v1/projects/{project_id}/roles",
            {
                "roleKey": role_key,
                "displayName": display_name,
                "group": "docling",
            },
            allow_statuses=(409,),
        )
        action = "exists" if status == 409 else "created"
        _log(f"Project role {role_key!r}: {action}.")


def _build_redirect_uris() -> tuple[list[str], list[str]]:
    ports = sorted({"3000", "3080", "5173", STUDIO_PORT})
    redirect_uris = [f"http://localhost:{port}/auth/callback" for port in ports]
    redirect_uris.append("http://127.0.0.1/callback")
    post_logout_uris = [f"http://localhost:{port}" for port in ports]
    post_logout_uris.extend(f"http://localhost:{port}/" for port in ports)
    return redirect_uris, post_logout_uris


def ensure_oidc_app(client: ZitadelApiClient, project_id: str) -> tuple[str, str]:
    redirect_uris, post_logout_uris = _build_redirect_uris()
    _, search = client.request(
        "POST",
        f"/management/v1/projects/{project_id}/apps/_search",
        {
            "queries": [
                {
                    "nameQuery": {
                        "name": APP_NAME,
                        "method": "TEXT_QUERY_METHOD_EQUALS",
                    }
                }
            ]
        },
    )
    existing = search.get("result") or []
    if existing:
        app = existing[0]
        app_id = str(app["id"])
        client_id = str(app["oidcConfig"]["clientId"])
        client.request(
            "PUT",
            f"/management/v1/projects/{project_id}/apps/{app_id}/oidc_config",
            {
                "redirectUris": redirect_uris,
                "responseTypes": ["OIDC_RESPONSE_TYPE_CODE"],
                "grantTypes": [
                    "OIDC_GRANT_TYPE_AUTHORIZATION_CODE",
                    "OIDC_GRANT_TYPE_REFRESH_TOKEN",
                ],
                "appType": "OIDC_APP_TYPE_NATIVE",
                "authMethodType": "OIDC_AUTH_METHOD_TYPE_NONE",
                "postLogoutRedirectUris": post_logout_uris,
                "devMode": True,
                "accessTokenType": "OIDC_TOKEN_TYPE_JWT",
                "accessTokenRoleAssertion": True,
                "idTokenRoleAssertion": True,
                "idTokenUserinfoAssertion": True,
            },
            ignore_not_changed=True,
        )
        _log(f"Reusing OIDC app {APP_NAME!r} (client_id={client_id}).")
        return app_id, client_id

    _, created = client.request(
        "POST",
        f"/management/v1/projects/{project_id}/apps/oidc",
        {
            "name": APP_NAME,
            "redirectUris": redirect_uris,
            "responseTypes": ["OIDC_RESPONSE_TYPE_CODE"],
            "grantTypes": [
                "OIDC_GRANT_TYPE_AUTHORIZATION_CODE",
                "OIDC_GRANT_TYPE_REFRESH_TOKEN",
            ],
            "appType": "OIDC_APP_TYPE_NATIVE",
            "authMethodType": "OIDC_AUTH_METHOD_TYPE_NONE",
            "postLogoutRedirectUris": post_logout_uris,
            "version": "OIDC_VERSION_1_0",
            "devMode": True,
            "accessTokenType": "OIDC_TOKEN_TYPE_JWT",
            "accessTokenRoleAssertion": True,
            "idTokenRoleAssertion": True,
            "idTokenUserinfoAssertion": True,
        },
    )
    app_id = str(created["appId"])
    client_id = str(created["clientId"])
    _log(f"Created OIDC app {APP_NAME!r} (client_id={client_id}).")
    return app_id, client_id


def ensure_user_and_grant(
    client: ZitadelApiClient,
    project_id: str,
    spec: dict[str, Any],
) -> str:
    username = str(spec["username"])
    _, search = client.request(
        "POST",
        "/v2/users",
        {
            "queries": [
                {
                    "userNameQuery": {
                        "userName": username,
                        "method": "TEXT_QUERY_METHOD_EQUALS",
                    }
                }
            ]
        },
    )
    existing = search.get("result") or []
    if existing:
        user_id = str(existing[0]["userId"])
        _log(f"Reusing user {username!r} (user_id={user_id}).")
    else:
        _, created = client.request(
            "POST",
            "/v2/users/human",
            {
                "username": username,
                "profile": {
                    "givenName": spec["given_name"],
                    "familyName": spec["family_name"],
                    "displayName": spec["display_name"],
                    "nickName": spec["alias"],
                },
                "email": {
                    "email": username,
                    "isVerified": True,
                },
                "password": {
                    "password": DEMO_PASSWORD,
                    "changeRequired": False,
                },
            },
        )
        user_id = str(created["userId"])
        _log(f"Created user {username!r} (user_id={user_id}).")

    _, grant_search = client.request(
        "POST",
        "/management/v1/users/grants/_search",
        {
            "queries": [
                {"userIdQuery": {"userId": user_id}},
                {"projectIdQuery": {"projectId": project_id}},
            ]
        },
    )
    grants = grant_search.get("result") or []
    if grants:
        grant_id = str(grants[0]["id"])
        client.request(
            "PUT",
            f"/management/v1/users/{user_id}/grants/{grant_id}",
            {"roleKeys": spec["roles"]},
            ignore_not_changed=True,
        )
        _log(f"Updated grant for {username!r}: roles={spec['roles']}.")
    else:
        client.request(
            "POST",
            f"/management/v1/users/{user_id}/grants",
            {
                "projectId": project_id,
                "roleKeys": spec["roles"],
            },
        )
        _log(f"Created grant for {username!r}: roles={spec['roles']}.")

    return user_id


def write_bootstrap_files(
    *,
    org_id: str,
    org_name: str,
    project_id: str,
    app_id: str,
    client_id: str,
    user_ids: dict[str, str],
) -> None:
    oidc_scopes = (
        "openid profile email "
        "urn:zitadel:iam:org:projects:roles "
        "urn:zitadel:iam:user:resourceowner "
        f"urn:zitadel:iam:org:project:id:{project_id}:aud"
    )
    env_lines = [
        "# Generated by scripts/zitadel/seed.py — non-secret OIDC client/audience config.",
        f"export OIDC_CLIENT_ID={shlex.quote(client_id)}",
        f"export OIDC_AUDIENCE={shlex.quote(project_id)}",
        f"export OIDC_SCOPES={shlex.quote(oidc_scopes)}",
        f"export MCP_OIDC_AUDIENCE={shlex.quote(project_id)}",
        "",
    ]
    ENV_PATH.write_text("\n".join(env_lines), encoding="utf-8")
    ENV_PATH.chmod(0o644)

    summary = {
        "issuer_url": ZITADEL_URL,
        "org_id": org_id,
        "org_name": org_name,
        "project_id": project_id,
        "project_name": PROJECT_NAME,
        "app_id": app_id,
        "app_name": APP_NAME,
        "client_id": client_id,
        "users": {
            spec["alias"]: {
                "user_id": user_ids[spec["alias"]],
                "username": spec["username"],
                "display_name": spec["display_name"],
                "roles": spec["roles"],
            }
            for spec in DEMO_USERS
        },
    }
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    SUMMARY_PATH.chmod(0o644)
    _log(f"Wrote {ENV_PATH} and {SUMMARY_PATH}.")


COMPLEMENT_TOKEN_ACTION_NAME = "complementToken"
COMPLEMENT_TOKEN_SCRIPT = """function complementToken(ctx, api) {
  var user = ctx.v1.getUser();
  if (user && user.human) {
    if (user.human.displayName) {
      api.v1.claims.setClaim("name", user.human.displayName);
    }
    if (user.human.email) {
      api.v1.claims.setClaim("email", user.human.email);
    }
  }
}"""


def ensure_login_policy(client: ZitadelApiClient) -> None:
    """Disable passkey/MFA setup prompts so local demo sign-in goes straight to Docling Studio."""
    policy_body = {
        "allowUsernamePassword": True,
        "allowRegister": False,
        "allowExternalIdp": False,
        "forceMfa": False,
        "passwordlessType": "PASSWORDLESS_TYPE_NOT_ALLOWED",
        "hidePasswordReset": True,
        "ignoreUnknownUsernames": False,
        "allowDomainDiscovery": True,
        "disableLoginWithEmail": False,
        "disableLoginWithPhone": True,
        "forceMfaLocalOnly": False,
        "passwordCheckLifetime": "864000s",
        "externalLoginCheckLifetime": "864000s",
        "mfaInitSkipLifetime": "2592000s",
        "secondFactorCheckLifetime": "64800s",
        "multiFactorCheckLifetime": "43200s",
    }
    status, _ = client.request(
        "POST",
        "/management/v1/policies/login",
        policy_body,
        allow_statuses=(409,),
    )
    if status == 409:
        client.request(
            "PUT",
            "/management/v1/policies/login",
            policy_body,
            ignore_not_changed=True,
        )
        _log("Updated custom org login policy (passwordless/MFA prompt disabled).")
    else:
        _log("Created custom org login policy (passwordless/MFA prompt disabled).")


def ensure_access_token_claims_action(client: ZitadelApiClient) -> None:
    """Ensure JWT access tokens carry `name` and `email` via PreAccessTokenCreation trigger."""
    _, search = client.request(
        "POST",
        "/management/v1/actions/_search",
        {
            "queries": [
                {
                    "actionNameQuery": {
                        "name": COMPLEMENT_TOKEN_ACTION_NAME,
                        "method": "TEXT_QUERY_METHOD_EQUALS",
                    }
                }
            ]
        },
    )
    existing = search.get("result") or []
    action_body = {
        "name": COMPLEMENT_TOKEN_ACTION_NAME,
        "script": COMPLEMENT_TOKEN_SCRIPT,
        "timeout": "10s",
        "allowedToFail": True,
    }
    if existing:
        action_id = str(existing[0]["id"])
        client.request(
            "PUT",
            f"/management/v1/actions/{action_id}",
            action_body,
            ignore_not_changed=True,
        )
        _log(
            f"Updated Zitadel action {COMPLEMENT_TOKEN_ACTION_NAME!r} (id={action_id})."
        )
    else:
        _, created = client.request("POST", "/management/v1/actions", action_body)
        action_id = str(created["id"])
        _log(
            f"Created Zitadel action {COMPLEMENT_TOKEN_ACTION_NAME!r} (id={action_id})."
        )

    # Flow 2 = Complement Token, Trigger 5 = Pre Access Token Creation
    client.request(
        "POST",
        "/management/v1/flows/2/trigger/5",
        {"actionIds": [action_id]},
        ignore_not_changed=True,
    )
    _log("Bound complementToken action to PreAccessTokenCreation (flow=2, trigger=5).")


def main() -> int:
    pat = wait_for_ready_and_pat()
    client = ZitadelApiClient(ZITADEL_URL, pat)

    org_id, org_name = get_default_org(client)
    _log(f"Connected to Zitadel org {org_name!r} (org_id={org_id}).")

    ensure_login_policy(client)
    ensure_access_token_claims_action(client)

    project_id = ensure_project(client)
    ensure_project_roles(client, project_id)
    app_id, client_id = ensure_oidc_app(client, project_id)

    user_ids: dict[str, str] = {}
    for spec in DEMO_USERS:
        user_ids[spec["alias"]] = ensure_user_and_grant(client, project_id, spec)

    write_bootstrap_files(
        org_id=org_id,
        org_name=org_name,
        project_id=project_id,
        app_id=app_id,
        client_id=client_id,
        user_ids=user_ids,
    )
    _log("Seeding complete.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[zitadel-seed] ERROR: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1) from exc
