"""Expiring document shares: `document_shares.expires_at`.

1. Unit: `DocumentShare.is_expired`, `to_utc_iso`, and the `active_share_sql`
   predicate run against a real SQLite table (active, expired, no expiry, boundary).
2. Unit: `DocumentShareService.upsert_share` expiry validation with an injected clock.
3. End to end: an expired share grants nothing on the documents list, document
   detail, or analyses, and the share API validates and returns `expiresAt` /
   `expired`.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta, timezone
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import persistence.access_sql as access_sql
import persistence.database as db_module
from domain.access_context import bind_access_scope
from domain.authorization import AccessScope
from domain.models import Document, DocumentShare
from persistence.access_sql import active_share_sql, document_read_access_sql
from persistence.iso_datetime import to_utc_iso
from services.document_share_service import DocumentShareExpiryError, DocumentShareService
from tests.test_workspaces_and_shares import (
    _build_app,
    _minimal_pdf,
    _persona_headers,
    _sample_docling_payload,
    _stub_converter,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

NOW = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)


def _system_scope():
    return bind_access_scope(AccessScope(org_id="default", user_id="system", subject_key="system"))


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "expiry.db"))
    monkeypatch.setattr(db_module, "ARTIFACT_DIR", None)
    yield


# ---------------------------------------------------------------------------
# 1. Policy units
# ---------------------------------------------------------------------------


class TestShareExpiryPolicy:
    def test_is_expired_active_expired_none_and_boundary(self) -> None:
        assert DocumentShare(expires_at=None).is_expired(NOW) is False
        assert DocumentShare(expires_at=NOW + timedelta(seconds=1)).is_expired(NOW) is False
        assert DocumentShare(expires_at=NOW - timedelta(seconds=1)).is_expired(NOW) is True
        # Boundary: the grant stops at `expires_at` itself.
        assert DocumentShare(expires_at=NOW).is_expired(NOW) is True

    def test_to_utc_iso_is_fixed_width_utc(self) -> None:
        assert to_utc_iso(NOW) == "2026-06-01T12:00:00.000000+00:00"
        paris = timezone(timedelta(hours=2))
        assert to_utc_iso(datetime(2026, 6, 1, 14, 0, tzinfo=paris)) == to_utc_iso(NOW)
        assert to_utc_iso(datetime(2026, 6, 1, 12, 0)) == to_utc_iso(NOW)  # naive = UTC

    @staticmethod
    def _active_ids(rows: list[tuple[str, str | None]], now: datetime) -> set[str]:
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE document_shares (id TEXT, expires_at TEXT)")
        db.executemany("INSERT INTO document_shares VALUES (?, ?)", rows)
        sql, params = active_share_sql("ds", now)
        cur = db.execute(f"SELECT ds.id FROM document_shares ds WHERE {sql}", params)
        return {r[0] for r in cur.fetchall()}

    def test_sql_predicate_active_expired_none_and_boundary(self) -> None:
        rows = [
            ("never", None),
            ("active", to_utc_iso(NOW + timedelta(microseconds=1))),
            ("expired", to_utc_iso(NOW - timedelta(days=1))),
            ("boundary", to_utc_iso(NOW)),
        ]
        assert self._active_ids(rows, NOW) == {"never", "active"}
        assert self._active_ids(rows, NOW - timedelta(days=2)) == {
            "never",
            "active",
            "expired",
            "boundary",
        }

    def test_sql_predicate_uses_injectable_clock(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(access_sql, "share_clock", lambda: NOW)
        assert active_share_sql("ds")[1] == (to_utc_iso(NOW),)
        later = NOW + timedelta(hours=1)
        assert active_share_sql("ds", later)[1] == (to_utc_iso(later),)

    def test_document_read_access_sql_filters_expired_shares(self) -> None:
        scope = AccessScope(
            org_id="org-alpha",
            user_id="usr_bob",
            subject_key="usr_bob",
            roles=frozenset({"viewer"}),
            auth_mode="fake-oidc",
        )
        sql, params = document_read_access_sql("d", scope, now=NOW)
        assert "ds.expires_at IS NULL OR ds.expires_at > ?" in sql
        assert to_utc_iso(NOW) in params


# ---------------------------------------------------------------------------
# 2. Service validation
# ---------------------------------------------------------------------------


class TestShareExpiryServiceValidation:
    @staticmethod
    def _service() -> tuple[DocumentShareService, AsyncMock]:
        doc_repo = AsyncMock()
        doc_repo.find_by_id.return_value = Document(
            id="doc-1", filename="a.pdf", org_id="default", created_by_user_id="system"
        )
        share_repo = AsyncMock()
        share_repo.upsert.side_effect = lambda share, **_: share
        return DocumentShareService(doc_repo, share_repo, clock=lambda: NOW), share_repo

    @pytest.mark.parametrize("delta", [timedelta(0), timedelta(seconds=-1), timedelta(days=-3)])
    async def test_rejects_now_or_past(self, delta: timedelta) -> None:
        service, share_repo = self._service()
        with _system_scope(), pytest.raises(DocumentShareExpiryError) as exc:
            await service.upsert_share(
                "doc-1", user_id="usr_bob", role="viewer", expires_at=NOW + delta
            )
        assert exc.value.http_status == 422
        share_repo.upsert.assert_not_called()

    async def test_accepts_future_and_none(self) -> None:
        service, _ = self._service()
        future = NOW + timedelta(seconds=1)
        with _system_scope():
            share = await service.upsert_share(
                "doc-1", user_id="usr_bob", role="viewer", expires_at=future
            )
            assert share.expires_at == future
            share = await service.upsert_share("doc-1", user_id="usr_bob", role="viewer")
            assert share.expires_at is None

    async def test_keep_expiry_skips_validation_and_preserves(self) -> None:
        service, share_repo = self._service()
        with _system_scope():
            await service.upsert_share(
                "doc-1",
                user_id="usr_bob",
                role="editor",
                expires_at=NOW - timedelta(days=1),
                set_expiry=False,
            )
        assert share_repo.upsert.call_args.kwargs == {"set_expiry": False}
        assert share_repo.upsert.call_args.args[0].expires_at is None

    async def test_naive_expiry_is_read_as_utc(self) -> None:
        service, _ = self._service()
        with _system_scope():
            share = await service.upsert_share(
                "doc-1", user_id="usr_bob", role="viewer", expires_at=datetime(2026, 6, 2, 12, 0)
            )
        assert share.expires_at == datetime(2026, 6, 2, 12, 0, tzinfo=UTC)


# ---------------------------------------------------------------------------
# 3. End to end
# ---------------------------------------------------------------------------


class TestShareExpiryEndToEnd:
    def test_api_validation_and_response_fields(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch)
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            doc_id = client.post(
                "/api/documents/upload?visibility=private",
                headers=alice,
                files={"file": ("plan.pdf", _minimal_pdf(), "application/pdf")},
            ).json()["id"]
            url = f"/api/documents/{doc_id}/shares"

            past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
            resp = client.post(
                url, headers=alice, json={"userId": "usr_bob", "role": "viewer", "expiresAt": past}
            )
            assert resp.status_code == 422, resp.text

            resp = client.post(
                url,
                headers=alice,
                json={"userId": "usr_bob", "role": "viewer", "expiresAt": "not-a-date"},
            )
            assert resp.status_code == 422, resp.text
            assert client.get(url, headers=alice).json() == []

            # No expiry: backwards compatible, never expires.
            resp = client.post(url, headers=alice, json={"userId": "usr_bob", "role": "viewer"})
            assert resp.status_code == 201, resp.text
            assert resp.json()["expiresAt"] is None
            assert resp.json()["expired"] is False

            future = datetime.now(UTC) + timedelta(days=7)
            resp = client.post(
                url,
                headers=alice,
                json={"userId": "usr_bob", "role": "viewer", "expiresAt": future.isoformat()},
            )
            assert resp.status_code == 201, resp.text
            body = resp.json()
            assert datetime.fromisoformat(body["expiresAt"]) == future
            assert body["expired"] is False

            # Updating the role without `expiresAt` keeps the expiry.
            resp = client.post(url, headers=alice, json={"userId": "usr_bob", "role": "editor"})
            assert resp.status_code == 201, resp.text
            assert resp.json()["role"] == "editor"
            assert datetime.fromisoformat(resp.json()["expiresAt"]) == future

            # An explicit `null` removes it.
            resp = client.post(
                url,
                headers=alice,
                json={"userId": "usr_bob", "role": "editor", "expiresAt": None},
            )
            assert resp.json()["expiresAt"] is None
            assert len(client.get(url, headers=alice).json()) == 1

    def test_expired_share_grants_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch)
        with TestClient(app, base_url="http://localhost") as client:
            _stub_converter(app)
            alice = _persona_headers(client, "alice")
            bob = _persona_headers(client, "bob")
            doc_id = client.post(
                "/api/documents/upload?visibility=private",
                headers=alice,
                files={"file": ("plan.pdf", _minimal_pdf(), "application/pdf")},
            ).json()["id"]
            analysis_id = client.post(
                "/api/analyses/import",
                headers=alice,
                json={"documentId": doc_id, "document": _sample_docling_payload()},
            ).json()["id"]

            expires = datetime.now(UTC) + timedelta(days=1)
            resp = client.post(
                f"/api/documents/{doc_id}/shares",
                headers=alice,
                json={"userId": "usr_bob", "role": "editor", "expiresAt": expires.isoformat()},
            )
            assert resp.status_code == 201, resp.text

            # Active: Bob reads the document, its analyses, and may edit.
            listed = {d["id"]: d for d in client.get("/api/documents", headers=bob).json()}
            assert listed[doc_id]["canEdit"] is True
            assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 200
            assert client.get(f"/api/analyses/{analysis_id}", headers=bob).status_code == 200

            # Jump the clock past the expiry: the same grant now gives nothing.
            after = expires + timedelta(seconds=1)
            monkeypatch.setattr(access_sql, "share_clock", lambda: after)
            app.state.container.document_share_service._clock = lambda: after

            assert doc_id not in {d["id"] for d in client.get("/api/documents", headers=bob).json()}
            assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 404
            assert client.get(f"/api/analyses/{analysis_id}", headers=bob).status_code == 404
            assert all(
                a.get("documentId") != doc_id
                for a in client.get("/api/analyses", headers=bob).json()
            )

            # The owner still sees the grant, flagged as expired.
            shares = client.get(f"/api/documents/{doc_id}/shares", headers=alice).json()
            assert shares[0]["expired"] is True

            # Boundary: at exactly `expires_at` the grant has stopped.
            monkeypatch.setattr(access_sql, "share_clock", lambda: expires)
            assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 404
            before = expires - timedelta(seconds=1)
            monkeypatch.setattr(access_sql, "share_clock", lambda: before)
            assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 200


# ---------------------------------------------------------------------------
# 4. Migration
# ---------------------------------------------------------------------------


async def test_init_db_adds_nullable_expires_at_to_existing_shares(tmp_path: Path) -> None:
    """A pre-expiry `document_shares` table gains `expires_at`; old rows stay NULL (never expire)."""
    path = tmp_path / "expiry.db"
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
    columns = {row[1]: row for row in db.execute("PRAGMA table_info(document_shares)")}
    assert "expires_at" in columns
    assert columns["expires_at"][3] == 0  # nullable
    assert db.execute("SELECT expires_at FROM document_shares").fetchall() == [(None,)]
    db.close()
