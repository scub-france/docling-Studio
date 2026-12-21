"""View-only document share links (`share_links`).

1. Unit: token generation and hashing, `ShareLink` expiry/revocation, the
   service's one-time reveal, expiry validation and failed-redemption limit.
2. End to end: create/list/revoke permissions, redemption grants viewer access
   through `document_shares`, the same 404 for unknown/expired/revoked tokens,
   idempotent redemption, and revocation/expiry ending the access it gave.
3. Migration: `document_shares.share_link_id` and `share_links` on an old database.
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import persistence.access_sql as access_sql
import persistence.database as db_module
from domain.access_context import bind_access_scope
from domain.authorization import AccessScope, AuthorizationError
from domain.models import Document, ShareLink
from services.share_link_service import (
    MAX_FAILED_REDEMPTIONS,
    TOKEN_PREFIX,
    ShareLinkNotFoundError,
    ShareLinkRateLimitError,
    ShareLinkService,
    ShareLinkValidationError,
    generate_token,
    hash_token,
)
from tests.test_workspaces_and_shares import _build_app, _minimal_pdf, _persona_headers

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

NOW = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)
REDEEM = "/api/share-links/redeem"


def _user_scope(user_id: str = "usr_bob", **kw):
    return bind_access_scope(
        AccessScope(
            org_id="org-alpha",
            user_id=user_id,
            subject_key=user_id,
            auth_mode="fake-oidc",
            **kw,
        )
    )


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "links.db"))
    monkeypatch.setattr(db_module, "ARTIFACT_DIR", None)
    yield


# ---------------------------------------------------------------------------
# 1. Units
# ---------------------------------------------------------------------------


class TestTokens:
    def test_token_is_random_prefixed_and_at_least_128_bits(self) -> None:
        tokens = {generate_token() for _ in range(50)}
        assert len(tokens) == 50
        for token in tokens:
            assert token.startswith(TOKEN_PREFIX)
            # token_urlsafe(32): 43 base64url chars = 256 bits of entropy.
            assert len(token) - len(TOKEN_PREFIX) >= 22

    def test_hash_is_sha256_hex(self) -> None:
        assert hash_token("dsl_abc") == hashlib.sha256(b"dsl_abc").hexdigest()
        assert hash_token("dsl_abc") != hash_token("dsl_abd")

    def test_link_expiry_and_revocation(self) -> None:
        assert ShareLink().is_active(NOW)
        assert ShareLink(expires_at=NOW + timedelta(seconds=1)).is_active(NOW)
        assert not ShareLink(expires_at=NOW).is_active(NOW)  # stops at expires_at
        assert ShareLink(expires_at=NOW).is_expired(NOW)
        revoked = ShareLink(revoked_at=NOW)
        assert revoked.is_revoked and not revoked.is_active(NOW)


class TestServiceUnits:
    @staticmethod
    def _service(owner: str = "usr_alice") -> tuple[ShareLinkService, AsyncMock]:
        doc_repo = AsyncMock()
        doc_repo.find_by_id.return_value = Document(
            id="doc-1", filename="a.pdf", org_id="org-alpha", created_by_user_id=owner
        )
        link_repo = AsyncMock()
        link_repo.create.side_effect = lambda link: link
        link_repo.find_redeemable.return_value = None
        return ShareLinkService(doc_repo, link_repo, clock=lambda: NOW), link_repo

    async def test_create_reveals_token_once_and_stores_only_its_hash(self) -> None:
        service, link_repo = self._service()
        with _user_scope("usr_alice"):
            created = await service.create_link("doc-1")
        stored: ShareLink = link_repo.create.call_args.args[0]
        assert created.token.startswith(TOKEN_PREFIX)
        assert stored.token_hash == hash_token(created.token)
        assert created.token not in repr(stored)
        assert stored.role == "viewer"
        assert stored.created_by_user_id == "usr_alice"

    @pytest.mark.parametrize("delta", [timedelta(0), timedelta(days=-1)])
    async def test_create_rejects_past_expiry(self, delta: timedelta) -> None:
        service, link_repo = self._service()
        with _user_scope("usr_alice"), pytest.raises(ShareLinkValidationError) as exc:
            await service.create_link("doc-1", expires_at=NOW + delta)
        assert exc.value.http_status == 422
        link_repo.create.assert_not_called()

    async def test_non_owner_cannot_manage(self) -> None:
        service, link_repo = self._service(owner="usr_alice")
        with _user_scope("usr_bob"):
            with pytest.raises(AuthorizationError):
                await service.create_link("doc-1")
            with pytest.raises(AuthorizationError):
                await service.list_links("doc-1")
            with pytest.raises(AuthorizationError):
                await service.revoke_link("doc-1", "lnk")
        link_repo.create.assert_not_called()
        link_repo.revoke.assert_not_called()

    async def test_redeem_rejects_api_keys_and_disabled_auth(self) -> None:
        service, link_repo = self._service()
        with _user_scope("usr_bob", api_key_id="key-1"), pytest.raises(AuthorizationError):
            await service.redeem("dsl_x")
        disabled = AccessScope(org_id="default", user_id="system", subject_key="system")
        with bind_access_scope(disabled), pytest.raises(AuthorizationError):
            await service.redeem("dsl_x")
        link_repo.find_redeemable.assert_not_called()

    async def test_redeem_looks_up_by_hash_and_limits_failures(self) -> None:
        service, link_repo = self._service()
        with _user_scope("usr_bob"):
            for _ in range(MAX_FAILED_REDEMPTIONS):
                with pytest.raises(ShareLinkNotFoundError):
                    await service.redeem("dsl_guess")
            with pytest.raises(ShareLinkRateLimitError) as exc:
                await service.redeem("dsl_guess")
        assert exc.value.http_status == 429
        assert link_repo.find_redeemable.call_args.args == (hash_token("dsl_guess"), NOW)
        assert link_repo.find_redeemable.await_count == MAX_FAILED_REDEMPTIONS
        # Another user is not affected, and the window slides.
        with _user_scope("usr_carol"), pytest.raises(ShareLinkNotFoundError):
            await service.redeem("dsl_guess")
        service._clock = lambda: NOW + timedelta(hours=1)
        with _user_scope("usr_bob"), pytest.raises(ShareLinkNotFoundError):
            await service.redeem("dsl_guess")


# ---------------------------------------------------------------------------
# 2. End to end
# ---------------------------------------------------------------------------


def _upload(client: TestClient, headers: dict[str, str], visibility: str = "private") -> str:
    resp = client.post(
        f"/api/documents/upload?visibility={visibility}",
        headers=headers,
        files={"file": ("plan.pdf", _minimal_pdf(), "application/pdf")},
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


class TestShareLinksEndToEnd:
    def test_create_list_reveal_once_and_permissions(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch)
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            bob = _persona_headers(client, "bob")
            charlie = _persona_headers(client, "charlie")
            doc_id = _upload(client, alice, visibility="org")
            url = f"/api/documents/{doc_id}/share-links"

            resp = client.post(url, headers=alice, json={})
            assert resp.status_code == 201, resp.text
            created = resp.json()
            assert created["token"].startswith(TOKEN_PREFIX)
            assert created["role"] == "viewer"
            assert created["active"] is True and created["expiresAt"] is None

            listed = client.get(url, headers=alice).json()
            assert [link["id"] for link in listed] == [created["id"]]
            assert listed[0]["token"] is None  # never revealed again

            # Only the hash is stored.
            db = sqlite3.connect(tmp_path / "collab.db")
            (stored,) = db.execute("SELECT token_hash FROM share_links").fetchone()
            db.close()
            assert stored == hash_token(created["token"])
            assert created["token"] not in stored

            past = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
            assert client.post(url, headers=alice, json={"expiresAt": past}).status_code == 422

            # Bob can read the org document but cannot manage its links.
            assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 200
            assert client.post(url, headers=bob, json={}).status_code == 403
            assert client.get(url, headers=bob).status_code == 403
            revoke = f"{url}/{created['id']}"
            assert client.delete(revoke, headers=bob).status_code == 403
            # Another org does not even see the document.
            assert client.get(url, headers=charlie).status_code == 404

            assert client.delete(f"{url}/nope", headers=alice).status_code == 404
            assert client.delete(revoke, headers=alice).status_code == 204
            listed = client.get(url, headers=alice).json()
            assert listed[0]["revoked"] is True and listed[0]["active"] is False

    def test_redeem_grants_viewer_idempotently_and_revoke_ends_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch)
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            bob = _persona_headers(client, "bob")
            doc_id = _upload(client, alice)
            url = f"/api/documents/{doc_id}/share-links"
            assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 404

            link = client.post(url, headers=alice, json={}).json()
            token = link["token"]

            # Anonymous callers are refused before the handler runs.
            assert client.post(REDEEM, json={"token": token}).status_code == 401

            for _ in range(2):  # idempotent
                resp = client.post(REDEEM, headers=bob, json={"token": token})
                assert resp.status_code == 200, resp.text
                assert resp.json() == {"documentId": doc_id}

            shares = client.get(f"/api/documents/{doc_id}/shares", headers=alice).json()
            assert len(shares) == 1
            assert shares[0]["userId"] == "usr_bob"
            assert shares[0]["role"] == "viewer"
            assert shares[0]["grantedByUserId"] == "usr_alice"

            doc = client.get(f"/api/documents/{doc_id}", headers=bob)
            assert doc.status_code == 200
            assert doc.json().get("canEdit") in (False, None)
            assert client.patch(
                f"/api/documents/{doc_id}", headers=bob, json={"visibility": "org"}
            ).status_code in (403, 404)

            # The owner redeeming their own link changes nothing.
            assert client.post(REDEEM, headers=alice, json={"token": token}).status_code == 200
            assert len(client.get(f"/api/documents/{doc_id}/shares", headers=alice).json()) == 1

            # Revoking the link ends the access it gave, and the token is dead.
            assert client.delete(f"{url}/{link['id']}", headers=alice).status_code == 204
            assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 404
            assert client.get(f"/api/documents/{doc_id}/shares", headers=alice).json() == []
            resp = client.post(REDEEM, headers=bob, json={"token": token})
            assert resp.status_code == 404

    def test_same_404_for_unknown_expired_revoked_and_foreign_tokens(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch)
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            bob = _persona_headers(client, "bob")
            charlie = _persona_headers(client, "charlie")
            doc_id = _upload(client, alice)
            url = f"/api/documents/{doc_id}/share-links"
            service = app.state.container.share_link_service

            expires = datetime.now(UTC) + timedelta(days=1)
            expiring = client.post(url, headers=alice, json={"expiresAt": expires.isoformat()})
            assert expiring.status_code == 201
            revoked = client.post(url, headers=alice, json={}).json()
            client.delete(f"{url}/{revoked['id']}", headers=alice)
            live = client.post(url, headers=alice, json={}).json()

            after = expires + timedelta(seconds=1)
            service._clock = lambda: after

            bodies = []
            for headers, token in (
                (bob, "dsl_unknown"),
                (bob, expiring.json()["token"]),
                (bob, revoked["token"]),
                (charlie, live["token"]),  # another org
            ):
                resp = client.post(REDEEM, headers=headers, json={"token": token})
                assert resp.status_code == 404, resp.text
                bodies.append(resp.json())
            assert all(body == bodies[0] for body in bodies)

            listed = {link["id"]: link for link in client.get(url, headers=alice).json()}
            assert listed[expiring.json()["id"]]["expired"] is True

    def test_link_expiry_carries_over_to_the_grant(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch)
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            bob = _persona_headers(client, "bob")
            doc_id = _upload(client, alice)
            expires = datetime.now(UTC) + timedelta(days=1)
            token = client.post(
                f"/api/documents/{doc_id}/share-links",
                headers=alice,
                json={"expiresAt": expires.isoformat()},
            ).json()["token"]
            assert client.post(REDEEM, headers=bob, json={"token": token}).status_code == 200
            assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 200

            # #534's injectable clock: past the link's expiry the grant gives nothing.
            monkeypatch.setattr(access_sql, "share_clock", lambda: expires + timedelta(seconds=1))
            assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 404

    def test_redeem_keeps_a_direct_editor_grant(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch)
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            bob = _persona_headers(client, "bob")
            doc_id = _upload(client, alice)
            shares = f"/api/documents/{doc_id}/shares"
            client.post(shares, headers=alice, json={"userId": "usr_bob", "role": "editor"})
            link = client.post(
                f"/api/documents/{doc_id}/share-links", headers=alice, json={}
            ).json()

            assert (
                client.post(REDEEM, headers=bob, json={"token": link["token"]}).status_code == 200
            )
            (grant,) = client.get(shares, headers=alice).json()
            assert grant["role"] == "editor"

            # Revoking the link leaves the direct grant alone.
            client.delete(f"/api/documents/{doc_id}/share-links/{link['id']}", headers=alice)
            assert len(client.get(shares, headers=alice).json()) == 1

    def test_owner_editing_a_link_grant_makes_it_direct(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch)
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            bob = _persona_headers(client, "bob")
            doc_id = _upload(client, alice)
            shares = f"/api/documents/{doc_id}/shares"
            link = client.post(
                f"/api/documents/{doc_id}/share-links", headers=alice, json={}
            ).json()
            assert (
                client.post(REDEEM, headers=bob, json={"token": link["token"]}).status_code == 200
            )

            # The owner promotes Bob through the share API: the grant is no longer the link's.
            client.post(shares, headers=alice, json={"userId": "usr_bob", "role": "editor"})
            client.delete(f"/api/documents/{doc_id}/share-links/{link['id']}", headers=alice)
            (grant,) = client.get(shares, headers=alice).json()
            assert grant["role"] == "editor"
            assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 200


# ---------------------------------------------------------------------------
# 3. Migration
# ---------------------------------------------------------------------------


async def test_init_db_adds_share_links_to_an_existing_database(tmp_path: Path) -> None:
    path = tmp_path / "links.db"
    legacy = sqlite3.connect(path)
    legacy.executescript(
        """
        CREATE TABLE document_shares (
            id                 TEXT PRIMARY KEY,
            document_id        TEXT NOT NULL,
            org_id             TEXT NOT NULL,
            grantee_user_id    TEXT,
            grantee_email      TEXT,
            role               TEXT NOT NULL CHECK (role IN ('viewer', 'editor')),
            granted_by_user_id TEXT NOT NULL,
            created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CHECK (grantee_user_id IS NOT NULL OR grantee_email IS NOT NULL)
        );
        INSERT INTO document_shares (id, document_id, org_id, grantee_user_id, role,
                                     granted_by_user_id)
        VALUES ('sh-legacy', 'doc-1', 'org-alpha', 'usr_bob', 'viewer', 'usr_alice');
        """
    )
    legacy.commit()
    legacy.close()

    await db_module.init_db()
    await db_module.init_db()  # idempotent

    db = sqlite3.connect(path)
    share_cols = {row[1] for row in db.execute("PRAGMA table_info(document_shares)")}
    assert {"expires_at", "share_link_id"} <= share_cols
    link_cols = {row[1] for row in db.execute("PRAGMA table_info(share_links)")}
    assert link_cols == {
        "id",
        "document_id",
        "org_id",
        "token_hash",
        "created_by_user_id",
        "role",
        "expires_at",
        "revoked_at",
        "created_at",
    }
    assert db.execute("SELECT share_link_id FROM document_shares").fetchall() == [(None,)]
    db.close()
