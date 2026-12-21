"""End-to-end tests for "Request access" (`/api/access-requests/*`).

Covers the leak rules (cross-org and unknown ids answer the same 404 as the
document routes; an in-org blocked caller gets `access = "none"`), one pending
request per (document, requester), the per-user rate limit, who may decide,
and that approval grants an ordinary document share while denial grants nothing.
"""

from __future__ import annotations

import io
import logging
from datetime import timedelta
from typing import TYPE_CHECKING

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient

import bootstrap.factories as factories_module
import main as main_module
import persistence.access_sql as access_sql
import persistence.database as db_module
from domain.access_context import bind_access_scope
from domain.access_requests import AccessRequest, DuplicatePendingRequestError
from domain.authorization import AccessScope
from domain.models import get_utc_now
from infra.auth import DEV_PERSONA_GRANT_TYPE, DevPersona, FakeOidcProvider
from infra.settings import Settings
from persistence.access_request_repo import SqliteAccessRequestRepository

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastapi import FastAPI

EVE = DevPersona(
    id="eve",
    user_id="usr_eve",
    email="eve@alpha.example",
    display_name="Eve Editor",
    org_id="org-alpha",
    org_name="Alpha Corp",
    roles=("editor",),
)
FRANK = DevPersona(
    id="frank",
    user_id="usr_frank",
    email="frank@alpha.example",
    display_name="Frank Editor",
    org_id="org-alpha",
    org_name="Alpha Corp",
    roles=("editor",),
)


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "requests.db"))
    monkeypatch.setattr(db_module, "ARTIFACT_DIR", None)
    yield


def _minimal_pdf() -> bytes:
    pdf = pdfium.PdfDocument.new()
    pdf.new_page(612, 792).close()
    buf = io.BytesIO()
    pdf.save(buf)
    pdf.close()
    return buf.getvalue()


def _build_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[FastAPI, FakeOidcProvider]:
    cfg = Settings(
        conversion_engine="remote",
        mcp_enabled=False,
        api_allowed_hosts=["localhost"],
        auth_mode="fake-oidc",
        rate_limit_rpm=0,
        db_path=str(tmp_path / "requests.db"),
        upload_dir=str(tmp_path / "uploads"),
    )
    monkeypatch.setattr(factories_module, "settings", cfg)
    provider = FakeOidcProvider(
        default_audience=cfg.oidc_audience or cfg.oidc_client_id,
        org_id_claim="org_id",
        roles_claim="roles",
    )
    monkeypatch.setattr(main_module, "build_fake_oidc_provider", lambda _s=None: provider)
    return main_module.create_app(cfg), provider


def _persona(client: TestClient, persona: str) -> dict[str, str]:
    resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _mint(provider: FakeOidcProvider, persona: DevPersona) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {provider.sign_claims(provider.build_persona_claims(persona))}"
    }


def _upload(client: TestClient, headers: dict[str, str], name: str, visibility: str) -> str:
    resp = client.post(
        f"/api/documents/upload?visibility={visibility}",
        headers=headers,
        files={"file": (name, _minimal_pdf(), "application/pdf")},
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


class _World:
    def __init__(self, client: TestClient, provider: FakeOidcProvider) -> None:
        self.client = client
        self.alice = _persona(client, "alice")  # org-alpha admin
        self.bob = _persona(client, "bob")  # org-alpha viewer
        self.charlie = _persona(client, "charlie")  # org-beta admin
        self.eve = _mint(provider, EVE)  # org-alpha editor, document owner
        self.frank = _mint(provider, FRANK)  # org-alpha editor, not the owner
        for h in (self.alice, self.bob, self.charlie, self.eve, self.frank):
            assert client.get("/api/auth/me", headers=h).status_code == 200
        self.secret = _upload(client, self.eve, "secret-plan.pdf", "private")


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_World]:
    app, provider = _build_app(tmp_path, monkeypatch)
    with TestClient(app, base_url="http://localhost") as client:
        w = _World(client, provider)
        w.app = app  # type: ignore[attr-defined]
        yield w


class TestLeakRules:
    def test_cross_org_and_unknown_ids_get_the_same_404_as_document_routes(
        self, world: _World
    ) -> None:
        c = world.client
        doc_404 = c.get(f"/api/documents/{world.secret}", headers=world.charlie)
        assert doc_404.status_code == 404

        for doc_id in (world.secret, "does-not-exist"):
            status = c.get(f"/api/access-requests/documents/{doc_id}/status", headers=world.charlie)
            assert status.status_code == 404
            assert status.json() == doc_404.json()
            create = c.post(
                "/api/access-requests", headers=world.charlie, json={"documentId": doc_id}
            )
            assert create.status_code == 404
            assert create.json() == doc_404.json()

        unknown_in_org = c.get(
            "/api/access-requests/documents/does-not-exist/status", headers=world.bob
        )
        assert unknown_in_org.status_code == 404
        assert unknown_in_org.json() == doc_404.json()

    def test_same_org_blocked_viewer_gets_no_access_while_document_route_keeps_404(
        self, world: _World
    ) -> None:
        c = world.client
        assert c.get(f"/api/documents/{world.secret}", headers=world.bob).status_code == 404

        status = c.get(f"/api/access-requests/documents/{world.secret}/status", headers=world.bob)
        assert status.status_code == 200, status.text
        assert status.json() == {
            "documentId": world.secret,
            "access": "none",
            "canRequest": True,
            "request": None,
        }

    def test_readable_document_reports_granted_and_refuses_a_request(self, world: _World) -> None:
        c = world.client
        public = _upload(c, world.eve, "handbook.pdf", "org")
        status = c.get(f"/api/access-requests/documents/{public}/status", headers=world.bob)
        assert status.json()["access"] == "granted"
        assert status.json()["canRequest"] is False
        resp = c.post("/api/access-requests", headers=world.bob, json={"documentId": public})
        assert resp.status_code == 409

    def test_trashed_document_is_not_requestable(self, world: _World) -> None:
        c = world.client
        assert c.delete(f"/api/documents/{world.secret}", headers=world.eve).status_code == 204
        status = c.get(f"/api/access-requests/documents/{world.secret}/status", headers=world.bob)
        assert status.status_code == 404

    def test_requester_does_not_learn_the_title_before_approval(self, world: _World) -> None:
        c = world.client
        created = c.post(
            "/api/access-requests", headers=world.bob, json={"documentId": world.secret}
        ).json()
        assert created["documentFilename"] is None
        mine = c.get("/api/access-requests/mine", headers=world.bob).json()
        assert [r["documentFilename"] for r in mine] == [None]


class TestRequesterFlow:
    def test_create_then_duplicate_pending_is_rejected(self, world: _World) -> None:
        c = world.client
        resp = c.post(
            "/api/access-requests",
            headers=world.bob,
            json={"documentId": world.secret, "message": "  Need it for the audit  "},
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["status"] == "pending"
        assert body["message"] == "Need it for the audit"
        assert body["requesterUserId"] == "usr_bob"

        dup = c.post("/api/access-requests", headers=world.bob, json={"documentId": world.secret})
        assert dup.status_code == 409

        status = c.get(
            f"/api/access-requests/documents/{world.secret}/status", headers=world.bob
        ).json()
        assert status["canRequest"] is False
        assert status["request"]["status"] == "pending"

        mine = c.get("/api/access-requests/mine", headers=world.bob).json()
        assert [r["id"] for r in mine] == [body["id"]]

    def test_message_is_optional_and_bounded(self, world: _World) -> None:
        c = world.client
        too_long = c.post(
            "/api/access-requests",
            headers=world.bob,
            json={"documentId": world.secret, "message": "x" * 1001},
        )
        assert too_long.status_code == 422
        ok = c.post("/api/access-requests", headers=world.bob, json={"documentId": world.secret})
        assert ok.status_code == 201
        assert ok.json()["message"] is None

    def test_rate_limit_per_user(self, world: _World) -> None:
        c = world.client
        world.app.state.container.access_request_service._rate_limit = 2  # type: ignore[attr-defined]
        docs = [_upload(c, world.eve, f"private-{i}.pdf", "private") for i in range(3)]
        codes = [
            c.post("/api/access-requests", headers=world.bob, json={"documentId": d}).status_code
            for d in docs
        ]
        assert codes == [201, 201, 429]
        # Another user is not affected by Bob's budget.
        frank = c.post("/api/access-requests", headers=world.frank, json={"documentId": docs[2]})
        assert frank.status_code == 201


class TestDecisions:
    def _request(self, world: _World, doc_id: str | None = None) -> str:
        resp = world.client.post(
            "/api/access-requests",
            headers=world.bob,
            json={"documentId": doc_id or world.secret, "message": "please"},
        )
        assert resp.status_code == 201, resp.text
        return resp.json()["id"]

    def test_inbox_shows_requests_to_owner_and_org_admin_only(self, world: _World) -> None:
        c = world.client
        req_id = self._request(world)

        eve_inbox = c.get("/api/access-requests/inbox", headers=world.eve).json()
        assert [r["id"] for r in eve_inbox] == [req_id]
        assert eve_inbox[0]["documentFilename"] == "secret-plan.pdf"
        assert eve_inbox[0]["requesterDisplayName"] == "Bob Viewer"
        assert eve_inbox[0]["requesterEmail"] == "bob@alpha.example"
        assert eve_inbox[0]["message"] == "please"

        alice_inbox = c.get("/api/access-requests/inbox", headers=world.alice).json()
        assert [r["id"] for r in alice_inbox] == [req_id]

        for outsider in (world.frank, world.bob, world.charlie):
            assert c.get("/api/access-requests/inbox", headers=outsider).json() == []

    def test_only_owner_or_org_admin_can_decide(self, world: _World) -> None:
        c = world.client
        req_id = self._request(world)
        for outsider in (world.frank, world.bob, world.charlie):
            approve = c.post(
                f"/api/access-requests/{req_id}/approve",
                headers=outsider,
                json={"role": "editor"},
            )
            assert approve.status_code == 404
            deny = c.post(f"/api/access-requests/{req_id}/deny", headers=outsider)
            assert deny.status_code == 404
        assert c.get(f"/api/documents/{world.secret}", headers=world.bob).status_code == 404
        assert c.get(f"/api/documents/{world.secret}/shares", headers=world.eve).json() == []

    def test_owner_approval_creates_a_normal_share(
        self, world: _World, caplog: pytest.LogCaptureFixture
    ) -> None:
        c = world.client
        req_id = self._request(world)
        with caplog.at_level(logging.INFO, logger="docling_studio.audit"):
            resp = c.post(
                f"/api/access-requests/{req_id}/approve",
                headers=world.eve,
                json={"role": "viewer"},
            )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "approved"
        assert resp.json()["grantedRole"] == "viewer"
        assert resp.json()["decidedAt"]
        assert any(
            getattr(r, "audit_event", None) == "access_request.approved"
            and r.actor_user_id == "usr_eve"  # type: ignore[attr-defined]
            for r in caplog.records
        )

        shares = c.get(f"/api/documents/{world.secret}/shares", headers=world.eve).json()
        assert [(s["userId"], s["role"], s["grantedByUserId"]) for s in shares] == [
            ("usr_bob", "viewer", "usr_eve")
        ]
        doc = c.get(f"/api/documents/{world.secret}", headers=world.bob)
        assert doc.status_code == 200
        # Viewer share: read, not write.
        patch = c.patch(
            f"/api/documents/{world.secret}", headers=world.bob, json={"filename": "x.pdf"}
        )
        assert patch.status_code in (403, 404)

        status = c.get(
            f"/api/access-requests/documents/{world.secret}/status", headers=world.bob
        ).json()
        assert status["access"] == "granted"
        mine = c.get("/api/access-requests/mine", headers=world.bob).json()
        assert mine[0]["status"] == "approved"
        assert mine[0]["documentFilename"] == "secret-plan.pdf"
        assert c.get("/api/access-requests/inbox", headers=world.eve).json() == []

        again = c.post(
            f"/api/access-requests/{req_id}/approve", headers=world.eve, json={"role": "editor"}
        )
        assert again.status_code == 409

    def test_org_admin_can_approve_with_editor_role(self, world: _World) -> None:
        c = world.client
        req_id = self._request(world)
        resp = c.post(
            f"/api/access-requests/{req_id}/approve", headers=world.alice, json={"role": "editor"}
        )
        assert resp.status_code == 200, resp.text
        shares = c.get(f"/api/documents/{world.secret}/shares", headers=world.eve).json()
        assert [(s["userId"], s["role"]) for s in shares] == [("usr_bob", "editor")]
        listed = c.get("/api/documents", headers=world.bob).json()
        assert [d["id"] for d in listed] == [world.secret]
        assert listed[0]["canEdit"] is True

    def test_invalid_role_is_rejected(self, world: _World) -> None:
        req_id = self._request(world)
        resp = world.client.post(
            f"/api/access-requests/{req_id}/approve", headers=world.eve, json={"role": "admin"}
        )
        assert resp.status_code == 422

    def test_deny_grants_nothing_and_allows_a_new_request(
        self, world: _World, caplog: pytest.LogCaptureFixture
    ) -> None:
        c = world.client
        req_id = self._request(world)
        with caplog.at_level(logging.INFO, logger="docling_studio.audit"):
            resp = c.post(f"/api/access-requests/{req_id}/deny", headers=world.eve)
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "denied"
        assert any(
            getattr(r, "audit_event", None) == "access_request.denied" for r in caplog.records
        )

        assert c.get(f"/api/documents/{world.secret}/shares", headers=world.eve).json() == []
        assert c.get(f"/api/documents/{world.secret}", headers=world.bob).status_code == 404
        status = c.get(
            f"/api/access-requests/documents/{world.secret}/status", headers=world.bob
        ).json()
        assert status["access"] == "none"
        assert status["canRequest"] is True
        assert status["request"]["status"] == "denied"

        assert c.post(f"/api/access-requests/{req_id}/deny", headers=world.eve).status_code == 409
        assert (
            c.post(
                "/api/access-requests", headers=world.bob, json={"documentId": world.secret}
            ).status_code
            == 201
        )


class TestApprovalExpiry:
    def _request(self, world: _World) -> str:
        resp = world.client.post(
            "/api/access-requests", headers=world.bob, json={"documentId": world.secret}
        )
        assert resp.status_code == 201, resp.text
        return resp.json()["id"]

    def test_approval_with_expiry_grants_a_share_that_expires(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        c = world.client
        req_id = self._request(world)
        expires = (get_utc_now() + timedelta(days=7)).replace(microsecond=0)
        resp = c.post(
            f"/api/access-requests/{req_id}/approve",
            headers=world.eve,
            json={"role": "viewer", "expiresAt": expires.isoformat()},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["grantedExpiresAt"] == expires.isoformat()

        shares = c.get(f"/api/documents/{world.secret}/shares", headers=world.eve).json()
        assert [(s["userId"], s["expiresAt"], s["expired"]) for s in shares] == [
            ("usr_bob", expires.isoformat(), False)
        ]
        assert c.get(f"/api/documents/{world.secret}", headers=world.bob).status_code == 200
        mine = c.get("/api/access-requests/mine", headers=world.bob).json()
        assert mine[0]["grantedExpiresAt"] == expires.isoformat()

        # Once the grant expires the access policy drops it, and Bob may ask again.
        monkeypatch.setattr(access_sql, "share_clock", lambda: expires + timedelta(seconds=1))
        assert c.get(f"/api/documents/{world.secret}", headers=world.bob).status_code == 404
        status = c.get(
            f"/api/access-requests/documents/{world.secret}/status", headers=world.bob
        ).json()
        assert status["access"] == "none"
        assert status["canRequest"] is True
        again = c.post("/api/access-requests", headers=world.bob, json={"documentId": world.secret})
        assert again.status_code == 201

        # Re-approval without expiry replaces the expired grant with a permanent one.
        resp = c.post(
            f"/api/access-requests/{again.json()['id']}/approve",
            headers=world.eve,
            json={"role": "editor"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["grantedExpiresAt"] is None
        shares = c.get(f"/api/documents/{world.secret}/shares", headers=world.eve).json()
        assert [(s["role"], s["expiresAt"]) for s in shares] == [("editor", None)]
        assert c.get(f"/api/documents/{world.secret}", headers=world.bob).status_code == 200

    def test_expiry_in_the_past_is_rejected_and_the_request_stays_pending(
        self, world: _World
    ) -> None:
        c = world.client
        req_id = self._request(world)
        past = (get_utc_now() - timedelta(hours=1)).isoformat()
        resp = c.post(
            f"/api/access-requests/{req_id}/approve",
            headers=world.eve,
            json={"role": "viewer", "expiresAt": past},
        )
        assert resp.status_code == 422
        assert c.get(f"/api/documents/{world.secret}/shares", headers=world.eve).json() == []
        inbox = c.get("/api/access-requests/inbox", headers=world.eve).json()
        assert [r["id"] for r in inbox] == [req_id]


class TestRepositoryInvariant:
    async def test_database_enforces_one_pending_request_per_document_and_requester(
        self,
    ) -> None:
        from domain.models import Document
        from persistence.document_repo import SqliteDocumentRepository

        await db_module.init_db()
        scope = AccessScope.system_default(org_id="org-alpha", user_id="usr_eve")
        repo = SqliteAccessRequestRepository()
        with bind_access_scope(scope):
            doc = Document(filename="a.pdf", org_id="org-alpha", created_by_user_id="usr_eve")
            await SqliteDocumentRepository().insert(doc)
            await repo.create(AccessRequest(document_id=doc.id, requester_user_id="usr_bob"))
            with pytest.raises(DuplicatePendingRequestError):
                await repo.create(AccessRequest(document_id=doc.id, requester_user_id="usr_bob"))
            # Another requester, same document: allowed.
            await repo.create(AccessRequest(document_id=doc.id, requester_user_id="usr_frank"))
