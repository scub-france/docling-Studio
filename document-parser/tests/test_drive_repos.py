"""Unit tests for multitenant SQLite Google Drive repositories (`drive_connections` & `drive_document_links`)."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from domain.google_drive import DriveConnection, DriveDocumentLink, build_gdrive_uri
from domain.models import AnalysisJob, AnalysisStatus, Document
from domain.ports import DriveConnectionRepository, DriveDocumentLinkRepository
from domain.value_objects import DocumentLifecycleState
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.database import get_connection, init_db
from persistence.document_repo import SqliteDocumentRepository
from persistence.drive_connection_repo import SqliteDriveConnectionRepository
from persistence.drive_document_link_repo import SqliteDriveDocumentLinkRepository

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(autouse=True)
async def setup_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Initialize an isolated temporary SQLite database for every test."""
    db_path = str(tmp_path / "test_drive_repos.db")
    monkeypatch.setattr("persistence.database.DB_PATH", db_path)
    await init_db()


@pytest.fixture
def connection_repo() -> SqliteDriveConnectionRepository:
    return SqliteDriveConnectionRepository()


@pytest.fixture
def link_repo() -> SqliteDriveDocumentLinkRepository:
    return SqliteDriveDocumentLinkRepository()


@pytest.fixture
def document_repo() -> SqliteDocumentRepository:
    return SqliteDocumentRepository()


@pytest.fixture
def analysis_repo() -> SqliteAnalysisRepository:
    return SqliteAnalysisRepository()


async def _seed_workspace_pair(
    document_repo: SqliteDocumentRepository,
    analysis_repo: SqliteAnalysisRepository,
    *,
    doc_id: str,
    job_id: str,
    org_id: str = "org-acme",
    user_id: str = "alice",
    drive_file_id: str = "file-1",
    filename: str = "report.pdf",
) -> None:
    await document_repo.insert(
        Document(
            id=doc_id,
            filename=filename,
            content_type="application/pdf",
            file_size=4096,
            storage_path=build_gdrive_uri(org_id, user_id, drive_file_id),
            lifecycle_state=DocumentLifecycleState.PARSED,
        )
    )
    await analysis_repo.insert(
        AnalysisJob(
            id=job_id,
            document_id=doc_id,
            status=AnalysisStatus.COMPLETED,
        )
    )


class TestProtocolCompliance:
    def test_repositories_satisfy_runtime_checkable_ports(
        self,
        connection_repo: SqliteDriveConnectionRepository,
        link_repo: SqliteDriveDocumentLinkRepository,
    ) -> None:
        assert isinstance(connection_repo, DriveConnectionRepository)
        assert isinstance(link_repo, DriveDocumentLinkRepository)


class TestSqliteDriveConnectionRepository:
    async def test_get_returns_none_when_absent(
        self, connection_repo: SqliteDriveConnectionRepository
    ) -> None:
        assert await connection_repo.get("org-acme", "alice") is None

    async def test_upsert_and_get_roundtrip_with_json_scopes_and_default_timestamps(
        self, connection_repo: SqliteDriveConnectionRepository
    ) -> None:
        conn = DriveConnection(
            org_id="org-acme",
            user_id="alice",
            account_email="alice@acme.example",
            account_name="Alice Liddell",
            scopes=(
                "https://www.googleapis.com/auth/drive.readonly",
                "openid",
                "email",
            ),
            sealed_access_token="sealed:access-1",
            sealed_refresh_token="sealed:refresh-1",
            token_expires_at="2026-12-02T06:00:00Z",
        )
        await connection_repo.upsert(conn)

        loaded = await connection_repo.get("org-acme", "alice")
        assert loaded is not None
        assert loaded.org_id == "org-acme"
        assert loaded.user_id == "alice"
        assert loaded.account_email == "alice@acme.example"
        assert loaded.account_name == "Alice Liddell"
        assert loaded.scopes == (
            "https://www.googleapis.com/auth/drive.readonly",
            "openid",
            "email",
        )
        assert loaded.sealed_access_token == "sealed:access-1"
        assert loaded.sealed_refresh_token == "sealed:refresh-1"
        assert loaded.token_expires_at == "2026-12-02T06:00:00Z"
        assert loaded.created_at != ""
        assert loaded.updated_at != ""

    async def test_nullable_fields_and_corrupt_scopes_json_fallback(
        self, connection_repo: SqliteDriveConnectionRepository
    ) -> None:
        minimal = DriveConnection(
            org_id="org-acme",
            user_id="service-bot",
            account_email=None,
            account_name=None,
            scopes=(),
            sealed_access_token="sealed:bot-token",
            sealed_refresh_token=None,
            token_expires_at=None,
        )
        await connection_repo.upsert(minimal)

        loaded = await connection_repo.get("org-acme", "service-bot")
        assert loaded is not None
        assert loaded.account_email is None
        assert loaded.account_name is None
        assert loaded.scopes == ()
        assert loaded.sealed_refresh_token is None
        assert loaded.token_expires_at is None

        # Simulate malformed JSON in scopes_json to verify resilient deserialization
        async with get_connection() as db:
            await db.execute(
                "UPDATE drive_connections SET scopes_json = '{not-a-json-array' "
                "WHERE org_id = ? AND user_id = ?",
                ("org-acme", "service-bot"),
            )
            await db.commit()

        recovered = await connection_repo.get("org-acme", "service-bot")
        assert recovered is not None
        assert recovered.scopes == ()

    async def test_strict_tenant_and_user_isolation(
        self, connection_repo: SqliteDriveConnectionRepository
    ) -> None:
        # Same user_id ("alice") in two different organizations + different user ("bob") in same org
        alice_acme = DriveConnection(
            org_id="org-acme",
            user_id="alice",
            account_email="alice@acme.example",
            account_name="Alice (Acme)",
            scopes=("drive.readonly",),
            sealed_access_token="sealed:acme-alice",
        )
        alice_beta = DriveConnection(
            org_id="org-beta",
            user_id="alice",
            account_email="alice@beta.example",
            account_name="Alice (Beta)",
            scopes=("drive.readonly", "profile"),
            sealed_access_token="sealed:beta-alice",
        )
        bob_acme = DriveConnection(
            org_id="org-acme",
            user_id="bob",
            account_email="bob@acme.example",
            account_name="Bob (Acme)",
            scopes=("drive.readonly",),
            sealed_access_token="sealed:acme-bob",
        )

        await connection_repo.upsert(alice_acme)
        await connection_repo.upsert(alice_beta)
        await connection_repo.upsert(bob_acme)

        got_alice_acme = await connection_repo.get("org-acme", "alice")
        got_alice_beta = await connection_repo.get("org-beta", "alice")
        got_bob_acme = await connection_repo.get("org-acme", "bob")
        got_bob_beta = await connection_repo.get("org-beta", "bob")

        assert got_alice_acme is not None
        assert got_alice_acme.sealed_access_token == "sealed:acme-alice"
        assert got_alice_beta is not None
        assert got_alice_beta.sealed_access_token == "sealed:beta-alice"
        assert got_bob_acme is not None
        assert got_bob_acme.sealed_access_token == "sealed:acme-bob"
        assert got_bob_beta is None

        # Deleting alice in org-acme leaves alice in org-beta and bob in org-acme untouched
        assert await connection_repo.delete("org-acme", "alice") is True
        assert await connection_repo.get("org-acme", "alice") is None
        assert await connection_repo.get("org-beta", "alice") is not None
        assert await connection_repo.get("org-acme", "bob") is not None

    async def test_upsert_idempotency_preserves_created_at_and_refreshes_updated_at(
        self, connection_repo: SqliteDriveConnectionRepository
    ) -> None:
        initial = DriveConnection(
            org_id="org-acme",
            user_id="alice",
            account_email="alice@acme.example",
            account_name="Alice",
            scopes=("drive.readonly",),
            sealed_access_token="sealed:at-v1",
            sealed_refresh_token="sealed:rt-v1",
            token_expires_at="2020-01-01T01:00:00Z",
            created_at="2020-01-01 00:00:00",
            updated_at="2020-01-01 00:00:00",
        )
        await connection_repo.upsert(initial)
        stored_v1 = await connection_repo.get("org-acme", "alice")
        assert stored_v1 is not None
        assert stored_v1.created_at == "2020-01-01 00:00:00"
        assert stored_v1.updated_at == "2020-01-01 00:00:00"

        # Update via dataclasses.replace (keeps old updated_at -> SQLite trigger bumps it)
        rotated = replace(
            stored_v1,
            scopes=("drive.readonly", "email"),
            sealed_access_token="sealed:at-v2",
            token_expires_at="2026-12-02T08:00:00Z",
        )
        await connection_repo.upsert(rotated)

        stored_v2 = await connection_repo.get("org-acme", "alice")
        assert stored_v2 is not None
        assert stored_v2.sealed_access_token == "sealed:at-v2"
        assert stored_v2.sealed_refresh_token == "sealed:rt-v1"
        assert stored_v2.scopes == ("drive.readonly", "email")
        assert stored_v2.created_at == "2020-01-01 00:00:00"
        assert stored_v2.updated_at != "2020-01-01 00:00:00"

        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT COUNT(*) AS cnt FROM drive_connections WHERE org_id = ? AND user_id = ?",
                ("org-acme", "alice"),
            )
            row = await cursor.fetchone()
            assert row is not None
            assert row["cnt"] == 1

    async def test_delete_returns_boolean_status(
        self, connection_repo: SqliteDriveConnectionRepository
    ) -> None:
        assert await connection_repo.delete("org-acme", "missing") is False

        await connection_repo.upsert(
            DriveConnection(
                org_id="org-acme",
                user_id="alice",
                account_email=None,
                account_name=None,
                scopes=(),
                sealed_access_token="sealed:tok",
            )
        )
        assert await connection_repo.delete("org-acme", "alice") is True
        assert await connection_repo.delete("org-acme", "alice") is False


class TestSqliteDriveDocumentLinkRepository:
    async def test_upsert_get_find_by_document_id_and_delete_by_document_id(
        self,
        link_repo: SqliteDriveDocumentLinkRepository,
        document_repo: SqliteDocumentRepository,
        analysis_repo: SqliteAnalysisRepository,
    ) -> None:
        await _seed_workspace_pair(
            document_repo,
            analysis_repo,
            doc_id="doc-1",
            job_id="job-1",
            org_id="org-acme",
            user_id="alice",
            drive_file_id="gdrive-pdf-1",
        )

        assert await link_repo.get("org-acme", "alice", "gdrive-pdf-1") is None
        assert await link_repo.find_by_document_id("doc-1") is None

        link = DriveDocumentLink(
            org_id="org-acme",
            user_id="alice",
            drive_file_id="gdrive-pdf-1",
            pdf_name="report.pdf",
            pdf_size_bytes=8192,
            sister_file_id="gdrive-sister-1",
            sister_md5="md5-111",
            document_id="doc-1",
            analysis_id="job-1",
        )
        await link_repo.upsert(link)

        by_key = await link_repo.get("org-acme", "alice", "gdrive-pdf-1")
        assert by_key is not None
        assert by_key.org_id == "org-acme"
        assert by_key.user_id == "alice"
        assert by_key.drive_file_id == "gdrive-pdf-1"
        assert by_key.pdf_name == "report.pdf"
        assert by_key.pdf_size_bytes == 8192
        assert by_key.sister_file_id == "gdrive-sister-1"
        assert by_key.sister_md5 == "md5-111"
        assert by_key.document_id == "doc-1"
        assert by_key.analysis_id == "job-1"
        assert by_key.created_at != ""
        assert by_key.updated_at != ""

        by_doc = await link_repo.find_by_document_id("doc-1")
        assert by_doc == by_key

        assert await link_repo.delete_by_document_id("doc-1") is True
        assert await link_repo.delete_by_document_id("doc-1") is False
        assert await link_repo.get("org-acme", "alice", "gdrive-pdf-1") is None
        assert await link_repo.find_by_document_id("doc-1") is None
        # Workspace document itself remains intact when only the link is deleted
        assert await document_repo.find_by_id("doc-1") is not None

    async def test_strict_tenant_and_user_isolation_and_list_for_files(
        self,
        link_repo: SqliteDriveDocumentLinkRepository,
        document_repo: SqliteDocumentRepository,
        analysis_repo: SqliteAnalysisRepository,
    ) -> None:
        # Empty input short-circuits immediately to {}
        assert await link_repo.list_for_files("org-acme", "alice", []) == {}
        assert await link_repo.list_for_files("org-acme", "alice", ()) == {}

        # Seed workspace pairs for:
        # 1) (org-acme, alice, shared-file-id) & (org-acme, alice, alice-only-id)
        # 2) (org-beta, alice, shared-file-id) — same user_id in different org
        # 3) (org-acme, bob, shared-file-id)   — different user_id in same org
        await _seed_workspace_pair(
            document_repo,
            analysis_repo,
            doc_id="doc-acme-alice-1",
            job_id="job-acme-alice-1",
            org_id="org-acme",
            user_id="alice",
            drive_file_id="shared-file-id",
        )
        await _seed_workspace_pair(
            document_repo,
            analysis_repo,
            doc_id="doc-acme-alice-2",
            job_id="job-acme-alice-2",
            org_id="org-acme",
            user_id="alice",
            drive_file_id="alice-only-id",
        )
        await _seed_workspace_pair(
            document_repo,
            analysis_repo,
            doc_id="doc-beta-alice-1",
            job_id="job-beta-alice-1",
            org_id="org-beta",
            user_id="alice",
            drive_file_id="shared-file-id",
        )
        await _seed_workspace_pair(
            document_repo,
            analysis_repo,
            doc_id="doc-acme-bob-1",
            job_id="job-acme-bob-1",
            org_id="org-acme",
            user_id="bob",
            drive_file_id="shared-file-id",
        )

        await link_repo.upsert(
            DriveDocumentLink(
                org_id="org-acme",
                user_id="alice",
                drive_file_id="shared-file-id",
                pdf_name="acme-alice.pdf",
                pdf_size_bytes=100,
                sister_file_id="sis-aa-1",
                sister_md5="md5-aa-1",
                document_id="doc-acme-alice-1",
                analysis_id="job-acme-alice-1",
            )
        )
        await link_repo.upsert(
            DriveDocumentLink(
                org_id="org-acme",
                user_id="alice",
                drive_file_id="alice-only-id",
                pdf_name="alice-second.pdf",
                pdf_size_bytes=None,
                sister_file_id="sis-aa-2",
                sister_md5=None,
                document_id="doc-acme-alice-2",
                analysis_id="job-acme-alice-2",
            )
        )
        await link_repo.upsert(
            DriveDocumentLink(
                org_id="org-beta",
                user_id="alice",
                drive_file_id="shared-file-id",
                pdf_name="beta-alice.pdf",
                pdf_size_bytes=200,
                sister_file_id="sis-ba-1",
                sister_md5="md5-ba-1",
                document_id="doc-beta-alice-1",
                analysis_id="job-beta-alice-1",
            )
        )
        await link_repo.upsert(
            DriveDocumentLink(
                org_id="org-acme",
                user_id="bob",
                drive_file_id="shared-file-id",
                pdf_name="acme-bob.pdf",
                pdf_size_bytes=300,
                sister_file_id="sis-ab-1",
                sister_md5="md5-ab-1",
                document_id="doc-acme-bob-1",
                analysis_id="job-acme-bob-1",
            )
        )

        acme_alice_map = await link_repo.list_for_files(
            "org-acme",
            "alice",
            ["shared-file-id", "alice-only-id", "unopened-file-id", "shared-file-id"],
        )
        assert set(acme_alice_map.keys()) == {"shared-file-id", "alice-only-id"}
        assert acme_alice_map["shared-file-id"].document_id == "doc-acme-alice-1"
        assert acme_alice_map["alice-only-id"].document_id == "doc-acme-alice-2"
        assert acme_alice_map["alice-only-id"].pdf_size_bytes is None
        assert acme_alice_map["alice-only-id"].sister_md5 is None

        beta_alice_map = await link_repo.list_for_files(
            "org-beta",
            "alice",
            ["shared-file-id", "alice-only-id"],
        )
        assert set(beta_alice_map.keys()) == {"shared-file-id"}
        assert beta_alice_map["shared-file-id"].document_id == "doc-beta-alice-1"

        acme_bob_map = await link_repo.list_for_files(
            "org-acme",
            "bob",
            ["shared-file-id", "alice-only-id"],
        )
        assert set(acme_bob_map.keys()) == {"shared-file-id"}
        assert acme_bob_map["shared-file-id"].document_id == "doc-acme-bob-1"

        assert await link_repo.list_for_files("org-beta", "bob", ["shared-file-id"]) == {}

    async def test_upsert_idempotency_updates_existing_link_in_place(
        self,
        link_repo: SqliteDriveDocumentLinkRepository,
        document_repo: SqliteDocumentRepository,
        analysis_repo: SqliteAnalysisRepository,
    ) -> None:
        await _seed_workspace_pair(
            document_repo,
            analysis_repo,
            doc_id="doc-v1",
            job_id="job-v1",
        )
        await _seed_workspace_pair(
            document_repo,
            analysis_repo,
            doc_id="doc-v2",
            job_id="job-v2",
        )

        v1 = DriveDocumentLink(
            org_id="org-acme",
            user_id="alice",
            drive_file_id="file-1",
            pdf_name="draft.pdf",
            pdf_size_bytes=1024,
            sister_file_id="sis-v1",
            sister_md5="md5-v1",
            document_id="doc-v1",
            analysis_id="job-v1",
            created_at="2020-01-01 00:00:00",
            updated_at="2020-01-01 00:00:00",
        )
        await link_repo.upsert(v1)
        stored_v1 = await link_repo.get("org-acme", "alice", "file-1")
        assert stored_v1 is not None

        v2 = replace(
            stored_v1,
            pdf_name="final.pdf",
            pdf_size_bytes=2048,
            sister_file_id="sis-v2",
            sister_md5="md5-v2",
            document_id="doc-v2",
            analysis_id="job-v2",
        )
        await link_repo.upsert(v2)

        stored_v2 = await link_repo.get("org-acme", "alice", "file-1")
        assert stored_v2 is not None
        assert stored_v2.pdf_name == "final.pdf"
        assert stored_v2.pdf_size_bytes == 2048
        assert stored_v2.sister_file_id == "sis-v2"
        assert stored_v2.sister_md5 == "md5-v2"
        assert stored_v2.document_id == "doc-v2"
        assert stored_v2.analysis_id == "job-v2"
        assert stored_v2.created_at == "2020-01-01 00:00:00"
        assert stored_v2.updated_at != "2020-01-01 00:00:00"
        assert await link_repo.find_by_document_id("doc-v1") is None
        assert await link_repo.find_by_document_id("doc-v2") == stored_v2

    async def test_on_delete_cascade_from_documents_and_analysis_jobs_and_fk_enforcement(
        self,
        link_repo: SqliteDriveDocumentLinkRepository,
        document_repo: SqliteDocumentRepository,
        analysis_repo: SqliteAnalysisRepository,
    ) -> None:
        # 1. Foreign key enforcement rejects orphan links
        with pytest.raises(sqlite3.IntegrityError):
            await link_repo.upsert(
                DriveDocumentLink(
                    org_id="org-acme",
                    user_id="alice",
                    drive_file_id="orphan-file",
                    pdf_name="orphan.pdf",
                    pdf_size_bytes=512,
                    sister_file_id="sis-orphan",
                    sister_md5=None,
                    document_id="missing-doc",
                    analysis_id="missing-job",
                )
            )

        # 2. Deleting parent `documents` row cascades to `drive_document_links`
        await _seed_workspace_pair(
            document_repo,
            analysis_repo,
            doc_id="doc-cascade",
            job_id="job-cascade",
            drive_file_id="file-doc-cascade",
        )
        await link_repo.upsert(
            DriveDocumentLink(
                org_id="org-acme",
                user_id="alice",
                drive_file_id="file-doc-cascade",
                pdf_name="doc-cascade.pdf",
                pdf_size_bytes=1024,
                sister_file_id="sis-1",
                sister_md5="md5-1",
                document_id="doc-cascade",
                analysis_id="job-cascade",
            )
        )
        assert await document_repo.delete("doc-cascade") is True
        assert await link_repo.get("org-acme", "alice", "file-doc-cascade") is None
        assert await link_repo.find_by_document_id("doc-cascade") is None

        # 3. Deleting parent `analysis_jobs` row (while keeping document) cascades too
        await _seed_workspace_pair(
            document_repo,
            analysis_repo,
            doc_id="doc-keep",
            job_id="job-cascade-only",
            drive_file_id="file-job-cascade",
        )
        await link_repo.upsert(
            DriveDocumentLink(
                org_id="org-acme",
                user_id="alice",
                drive_file_id="file-job-cascade",
                pdf_name="job-cascade.pdf",
                pdf_size_bytes=1024,
                sister_file_id="sis-2",
                sister_md5="md5-2",
                document_id="doc-keep",
                analysis_id="job-cascade-only",
            )
        )
        assert await analysis_repo.delete("job-cascade-only") is True
        assert await document_repo.find_by_id("doc-keep") is not None
        assert await link_repo.get("org-acme", "alice", "file-job-cascade") is None
        assert await link_repo.find_by_document_id("doc-keep") is None
