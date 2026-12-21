"""Org-level groups (step 4a): CRUD + RBAC, and group grantees on document shares
and workspace memberships, with inherited access where the highest role wins.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient

import persistence.access_sql as access_sql
import persistence.database as db_module
from domain.authorization import AccessScope
from persistence.access_sql import document_read_access_sql
from persistence.iso_datetime import to_utc_iso
from tests.test_workspaces_and_shares import (
    EVE_PERSONA,
    FRANK_PERSONA,
    _build_app,
    _minimal_pdf,
    _mint_headers,
    _persona_headers,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "collab.db"))
    monkeypatch.setattr(db_module, "ARTIFACT_DIR", None)
    yield


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict]:
    app, provider = _build_app(tmp_path, monkeypatch)
    with TestClient(app, base_url="http://localhost") as client:
        headers = {
            "alice": _persona_headers(client, "alice"),  # org-alpha admin + editor
            "bob": _persona_headers(client, "bob"),  # org-alpha viewer
            "charlie": _persona_headers(client, "charlie"),  # org-beta admin
            "eve": _mint_headers(provider, EVE_PERSONA),  # org-alpha editor
            "frank": _mint_headers(provider, FRANK_PERSONA),  # org-alpha editor
        }
        # Every user hits an authenticated endpoint so the org directory records them.
        for h in headers.values():
            assert client.get("/api/auth/me", headers=h).status_code == 200
        yield {"client": client, **headers}


def _create_group(client: TestClient, headers: dict[str, str], name: str) -> str:
    resp = client.post("/api/org/groups", headers=headers, json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _add_member(client: TestClient, headers: dict[str, str], group_id: str, user_id: str) -> None:
    resp = client.post(
        f"/api/org/groups/{group_id}/members", headers=headers, json={"userId": user_id}
    )
    assert resp.status_code == 201, resp.text


def _upload(client: TestClient, headers: dict[str, str], query: str = "") -> str:
    resp = client.post(
        f"/api/documents/upload{query}",
        headers=headers,
        files={"file": ("doc.pdf", _minimal_pdf(), "application/pdf")},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def _doc_flags(client: TestClient, headers: dict[str, str], doc_id: str) -> dict | None:
    docs = client.get("/api/documents", headers=headers).json()
    return next((d for d in docs if d["id"] == doc_id), None)


class TestGroupCrudAndRbac:
    def test_admin_manages_groups_members_list_and_others_are_denied(self, env) -> None:
        client, alice, bob, eve = env["client"], env["alice"], env["bob"], env["eve"]

        group_id = _create_group(client, alice, "Legal")
        dup = client.post("/api/org/groups", headers=alice, json={"name": "  legal "})
        assert dup.status_code == 409
        assert client.post("/api/org/groups", headers=alice, json={"name": ""}).status_code == 422

        # Org members (viewer and editor) can list groups but not manage them.
        for headers in (bob, eve):
            listed = client.get("/api/org/groups", headers=headers)
            assert listed.status_code == 200
            assert [g["name"] for g in listed.json()] == ["Legal"]
            assert client.get(f"/api/org/groups/{group_id}", headers=headers).status_code == 200
            assert (
                client.post("/api/org/groups", headers=headers, json={"name": "X"}).status_code
                == 403
            )
            assert (
                client.patch(
                    f"/api/org/groups/{group_id}", headers=headers, json={"name": "Y"}
                ).status_code
                == 403
            )
            assert client.delete(f"/api/org/groups/{group_id}", headers=headers).status_code == 403
            assert (
                client.post(
                    f"/api/org/groups/{group_id}/members",
                    headers=headers,
                    json={"userId": "usr_bob"},
                ).status_code
                == 403
            )
            assert (
                client.delete(
                    f"/api/org/groups/{group_id}/members/usr_eve", headers=headers
                ).status_code
                == 403
            )

        renamed = client.patch(
            f"/api/org/groups/{group_id}", headers=alice, json={"name": "Legal Team"}
        )
        assert renamed.status_code == 200
        assert renamed.json()["name"] == "Legal Team"
        other = _create_group(client, alice, "Ops")
        assert (
            client.patch(
                f"/api/org/groups/{other}", headers=alice, json={"name": "LEGAL TEAM"}
            ).status_code
            == 409
        )

        _add_member(client, alice, group_id, "usr_eve")
        _add_member(client, alice, group_id, "usr_eve")  # idempotent
        _add_member(client, alice, group_id, "usr_bob")
        unknown = client.post(
            f"/api/org/groups/{group_id}/members", headers=alice, json={"userId": "usr_ghost"}
        )
        assert unknown.status_code == 400
        # A user from another org cannot be added.
        cross = client.post(
            f"/api/org/groups/{group_id}/members", headers=alice, json={"userId": "usr_charlie"}
        )
        assert cross.status_code == 400

        members = client.get(f"/api/org/groups/{group_id}/members", headers=bob).json()
        assert {m["userId"] for m in members} == {"usr_eve", "usr_bob"}
        assert {m["displayName"] for m in members} >= {"Eve Editor"}
        assert client.get(f"/api/org/groups/{group_id}", headers=bob).json()["memberCount"] == 2

        assert (
            client.delete(f"/api/org/groups/{group_id}/members/usr_bob", headers=alice).status_code
            == 204
        )
        assert (
            client.delete(f"/api/org/groups/{group_id}/members/usr_bob", headers=alice).status_code
            == 404
        )
        assert client.delete(f"/api/org/groups/{group_id}", headers=alice).status_code == 204
        assert client.get(f"/api/org/groups/{group_id}", headers=alice).status_code == 404
        assert client.delete(f"/api/org/groups/{group_id}", headers=alice).status_code == 404

    def test_groups_are_isolated_per_org(self, env) -> None:
        client, alice, charlie = env["client"], env["alice"], env["charlie"]
        group_id = _create_group(client, alice, "Alpha Team")

        assert client.get("/api/org/groups", headers=charlie).json() == []
        assert client.get(f"/api/org/groups/{group_id}", headers=charlie).status_code == 404
        assert client.get(f"/api/org/groups/{group_id}/members", headers=charlie).status_code == 404
        assert client.delete(f"/api/org/groups/{group_id}", headers=charlie).status_code == 404
        # Same name in another org is fine.
        _create_group(client, charlie, "Alpha Team")

        # A beta document cannot be shared with an alpha group.
        beta_doc = _upload(client, charlie)
        resp = client.post(
            f"/api/documents/{beta_doc}/shares",
            headers=charlie,
            json={"groupId": group_id, "role": "viewer"},
        )
        assert resp.status_code == 404


class TestGroupDocumentShares:
    def test_group_share_grants_inherited_access_and_highest_role_wins(self, env) -> None:
        client, alice, frank, eve = env["client"], env["alice"], env["frank"], env["eve"]
        doc_id = _upload(client, alice, "?visibility=private")
        group_id = _create_group(client, alice, "Reviewers")
        _add_member(client, alice, group_id, "usr_frank")

        assert _doc_flags(client, frank, doc_id) is None
        assert client.get(f"/api/documents/{doc_id}", headers=frank).status_code == 404

        # Group viewer share: frank (member) reads, eve (non-member) does not.
        share = client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"groupId": group_id, "role": "viewer"},
        )
        assert share.status_code == 201, share.text
        body = share.json()
        assert body["granteeType"] == "group"
        assert body["groupId"] == group_id
        assert body["groupName"] == "Reviewers"
        assert body["userId"] is None
        group_share_id = body["id"]

        flags = _doc_flags(client, frank, doc_id)
        assert flags is not None
        assert flags["canEdit"] is False
        assert client.get(f"/api/documents/{doc_id}", headers=frank).status_code == 200
        assert client.post(f"/api/documents/{doc_id}/rechunk", headers=frank).status_code == 403
        assert _doc_flags(client, eve, doc_id) is None

        # A direct viewer share plus a group editor share: the editor role wins.
        direct = client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"userId": "usr_frank", "role": "viewer"},
        )
        assert direct.status_code == 201
        assert direct.json()["granteeType"] == "user"
        upgraded = client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"groupId": group_id, "role": "editor"},
        )
        assert upgraded.status_code == 201
        assert upgraded.json()["id"] == group_share_id  # upsert, not a second grant
        assert _doc_flags(client, frank, doc_id)["canEdit"] is True
        assert client.post(f"/api/documents/{doc_id}/rechunk", headers=frank).status_code != 403

        listed = client.get(f"/api/documents/{doc_id}/shares", headers=alice).json()
        assert sorted(s["granteeType"] for s in listed) == ["group", "user"]

        # Leaving the group drops back to the direct viewer share.
        client.delete(f"/api/org/groups/{group_id}/members/usr_frank", headers=alice)
        flags = _doc_flags(client, frank, doc_id)
        assert flags is not None
        assert flags["canEdit"] is False

        # Revoking the direct share removes access completely.
        client.delete(f"/api/documents/{doc_id}/shares/{direct.json()['id']}", headers=alice)
        assert _doc_flags(client, frank, doc_id) is None

        # Revoke the group share by id.
        assert (
            client.delete(
                f"/api/documents/{doc_id}/shares/{group_share_id}", headers=alice
            ).status_code
            == 204
        )
        assert client.get(f"/api/documents/{doc_id}/shares", headers=alice).json() == []

    def test_deleting_group_revokes_its_shares(self, env) -> None:
        client, alice, frank = env["client"], env["alice"], env["frank"]
        doc_id = _upload(client, alice, "?visibility=private")
        group_id = _create_group(client, alice, "Temp")
        _add_member(client, alice, group_id, "usr_frank")
        client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"groupId": group_id, "role": "editor"},
        )
        assert _doc_flags(client, frank, doc_id) is not None

        assert client.delete(f"/api/org/groups/{group_id}", headers=alice).status_code == 204
        assert _doc_flags(client, frank, doc_id) is None
        assert client.get(f"/api/documents/{doc_id}/shares", headers=alice).json() == []

    def test_share_validation_for_group_grantee(self, env) -> None:
        client, alice = env["client"], env["alice"]
        doc_id = _upload(client, alice)
        group_id = _create_group(client, alice, "Both")
        both = client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"groupId": group_id, "userId": "usr_frank", "role": "viewer"},
        )
        assert both.status_code == 400
        missing = client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"groupId": "no-such-group", "role": "viewer"},
        )
        assert missing.status_code == 404
        neither = client.post(
            f"/api/documents/{doc_id}/shares", headers=alice, json={"role": "viewer"}
        )
        assert neither.status_code == 400

    def test_existing_user_and_email_shares_keep_working(self, env) -> None:
        client, alice, frank, eve = env["client"], env["alice"], env["frank"], env["eve"]
        doc_id = _upload(client, alice, "?visibility=private")
        by_id = client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"userId": "usr_frank", "role": "editor"},
        )
        by_email = client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"email": "EVE@alpha.example", "role": "viewer"},
        )
        assert by_id.status_code == 201
        assert by_email.status_code == 201
        assert by_id.json()["granteeType"] == "user"
        assert by_id.json()["groupId"] is None
        assert _doc_flags(client, frank, doc_id)["canEdit"] is True
        assert _doc_flags(client, eve, doc_id)["canEdit"] is False


class TestGroupWorkspaceMembers:
    def test_group_membership_opens_restricted_workspace_with_highest_role(self, env) -> None:
        client, alice, frank, eve = env["client"], env["alice"], env["frank"], env["eve"]
        ws = client.post(
            "/api/workspaces", headers=alice, json={"name": "Board", "visibility": "restricted"}
        )
        assert ws.status_code == 201
        ws_id = ws.json()["id"]
        doc_id = _upload(client, alice, f"?workspaceId={ws_id}")
        group_id = _create_group(client, alice, "Directors")
        _add_member(client, alice, group_id, "usr_frank")

        assert client.get(f"/api/workspaces/{ws_id}", headers=frank).status_code == 404
        assert _doc_flags(client, frank, doc_id) is None

        added = client.post(
            f"/api/workspaces/{ws_id}/members",
            headers=alice,
            json={"groupId": group_id, "role": "viewer"},
        )
        assert added.status_code == 201, added.text
        assert added.json()["granteeType"] == "group"
        assert added.json()["groupName"] == "Directors"

        view = client.get(f"/api/workspaces/{ws_id}", headers=frank).json()
        assert view["memberRole"] == "viewer"
        assert view["canWrite"] is False
        assert view["canManage"] is False
        flags = _doc_flags(client, frank, doc_id)
        assert flags is not None
        assert flags["canEdit"] is False
        assert client.get(f"/api/workspaces/{ws_id}", headers=eve).status_code == 404

        # Direct editor membership + group admin membership: admin wins.
        client.post(
            f"/api/workspaces/{ws_id}/members",
            headers=alice,
            json={"userId": "usr_frank", "role": "editor"},
        )
        client.post(
            f"/api/workspaces/{ws_id}/members",
            headers=alice,
            json={"groupId": group_id, "role": "admin"},
        )
        view = client.get(f"/api/workspaces/{ws_id}", headers=frank).json()
        assert view["memberRole"] == "admin"
        assert view["canManage"] is True
        listed = client.get("/api/workspaces", headers=frank).json()
        assert [w["memberRole"] for w in listed if w["id"] == ws_id] == ["admin"]
        flags = _doc_flags(client, frank, doc_id)
        assert flags["canEdit"] is True
        assert flags["canDelete"] is True

        members = client.get(f"/api/workspaces/{ws_id}/members", headers=alice).json()
        group_row = next(m for m in members if m["granteeType"] == "group")
        assert group_row["role"] == "admin"
        assert len(members) == 2

        # Removing the group membership drops frank back to his direct editor role.
        assert (
            client.delete(
                f"/api/workspaces/{ws_id}/members/{group_row['id']}", headers=alice
            ).status_code
            == 204
        )
        view = client.get(f"/api/workspaces/{ws_id}", headers=frank).json()
        assert view["memberRole"] == "editor"
        assert view["canManage"] is False


class TestGroupShareExpiry:
    def test_group_share_expiry_uses_the_same_active_share_filter(self) -> None:
        scope = AccessScope(
            org_id="org-alpha",
            user_id="usr_frank",
            subject_key="usr_frank",
            roles=frozenset({"editor"}),
            auth_mode="fake-oidc",
        )
        now = datetime(2026, 12, 21, 12, tzinfo=UTC)
        sql, params = document_read_access_sql("d", scope, now=now)
        assert "dgs.expires_at IS NULL OR dgs.expires_at > ?" in sql
        assert "ds.expires_at IS NULL OR ds.expires_at > ?" in sql
        assert list(params).count(to_utc_iso(now)) == 2

    def test_expired_group_share_grants_nothing_and_direct_share_takes_over(
        self, env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, alice, frank = env["client"], env["alice"], env["frank"]
        app = client.app
        doc_id = _upload(client, alice, "?visibility=private")
        group_id = _create_group(client, alice, "Contractors")
        _add_member(client, alice, group_id, "usr_frank")

        past = client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={
                "groupId": group_id,
                "role": "editor",
                "expiresAt": (datetime.now(UTC) - timedelta(hours=1)).isoformat(),
            },
        )
        assert past.status_code == 422

        expires = datetime.now(UTC) + timedelta(days=1)
        created = client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"groupId": group_id, "role": "editor", "expiresAt": expires.isoformat()},
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["granteeType"] == "group"
        assert body["expired"] is False
        assert datetime.fromisoformat(body["expiresAt"]) == expires
        share_id = body["id"]

        # A role change without `expiresAt` keeps the expiry (same as user shares).
        kept = client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"groupId": group_id, "role": "editor"},
        ).json()
        assert kept["id"] == share_id
        assert datetime.fromisoformat(kept["expiresAt"]) == expires

        # A direct viewer share that never expires.
        client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"userId": "usr_frank", "role": "viewer"},
        )
        assert _doc_flags(client, frank, doc_id)["canEdit"] is True  # group editor wins
        assert client.post(f"/api/documents/{doc_id}/rechunk", headers=frank).status_code != 403

        # Past the expiry the group grant stops: only the direct viewer share is left.
        after = expires + timedelta(seconds=1)
        monkeypatch.setattr(access_sql, "share_clock", lambda: after)
        app.state.container.document_share_service._clock = lambda: after
        assert _doc_flags(client, frank, doc_id)["canEdit"] is False
        assert client.post(f"/api/documents/{doc_id}/rechunk", headers=frank).status_code == 403
        listed = client.get(f"/api/documents/{doc_id}/shares", headers=alice).json()
        group_row = next(s for s in listed if s["granteeType"] == "group")
        assert group_row["expired"] is True

        # Without the direct share, the expired group grant gives no access at all.
        direct = next(s for s in listed if s["granteeType"] == "user")
        client.delete(f"/api/documents/{doc_id}/shares/{direct['id']}", headers=alice)
        assert _doc_flags(client, frank, doc_id) is None
        assert client.get(f"/api/documents/{doc_id}", headers=frank).status_code == 404

        # Boundary: at exactly `expires_at` the grant has stopped; just before, it is active.
        monkeypatch.setattr(access_sql, "share_clock", lambda: expires)
        assert client.get(f"/api/documents/{doc_id}", headers=frank).status_code == 404
        monkeypatch.setattr(access_sql, "share_clock", lambda: expires - timedelta(seconds=1))
        assert client.get(f"/api/documents/{doc_id}", headers=frank).status_code == 200

        # `expiresAt: null` clears the expiry: the grant is permanent again.
        monkeypatch.setattr(access_sql, "share_clock", lambda: after)
        app.state.container.document_share_service._clock = lambda: after
        cleared = client.post(
            f"/api/documents/{doc_id}/shares",
            headers=alice,
            json={"groupId": group_id, "role": "viewer", "expiresAt": None},
        ).json()
        assert cleared["expiresAt"] is None
        assert cleared["expired"] is False
        assert client.get(f"/api/documents/{doc_id}", headers=frank).status_code == 200
