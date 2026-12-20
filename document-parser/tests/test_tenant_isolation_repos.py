"""Cross-tenant isolation tests for all 7 scoped SQLite repositories (Issue 449).

Verifies that:
- Every tenant-scoped method requires a non-optional `scope: AccessScope` argument.
- Org B reads/lists/updates/deletes against Org A rows fail closed, returning
  `None` / `False` / `[]` / `{}` / `set()` / `0` without raising 403 and
  without mutating Org A rows or artifact files on disk.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import pytest

from domain.analysis_editing import EditCommand, EditedAnalysisCache, EditStream
from domain.ask import AskMessage
from domain.authorization import AccessScope
from domain.exceptions import AnalysisNotSelectableError
from domain.models import (
    AnalysisJob,
    AnalysisOutput,
    AnalysisStatus,
    Document,
    DocumentVersion,
    DocumentVersionKind,
)
from domain.page_review import PageReview
from domain.value_objects import DocumentLifecycleState
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.ask_thread_repo import SqliteAskThreadRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.document_version_repo import SqliteDocumentVersionRepository
from persistence.page_review_repo import SqlitePageReviewRepository

ORG_A = AccessScope.system_default(org_id="org-a", user_id="user-a")
ORG_B = AccessScope.system_default(org_id="org-b", user_id="user-b")


@pytest.fixture(autouse=True)
async def isolated_db(monkeypatch, tmp_path):
    db_path = str(tmp_path / "tenant-isolation.db")
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "ARTIFACT_DIR", None)
    await database.init_db()
    return tmp_path


async def _seed_org_a_doc_and_analysis(
    *,
    doc_id: str = "doc-a",
    analysis_id: str = "analysis-a",
    complete: bool = True,
) -> tuple[Document, AnalysisJob]:
    docs = SqliteDocumentRepository()
    analyses = SqliteAnalysisRepository()
    doc = Document(
        id=doc_id,
        filename="secret-a.pdf",
        storage_path="/tmp/secret-a.pdf",
        page_count=4,
    )
    await docs.insert(doc, scope=ORG_A)
    job = AnalysisJob(id=analysis_id, document_id=doc_id)
    await analyses.insert(job, scope=ORG_A)
    if complete:
        job.mark_running()
        job.mark_completed(
            AnalysisOutput(
                markdown="# Org A",
                html="<h1>Org A</h1>",
                pages_json='[{"page_number": 1}]',
                document_json='{"name": "org-a"}',
                chunks_json='[{"text": "chunk-a"}]',
            )
        )
        await analyses.complete_and_select(job, scope=ORG_A)
    return doc, job


class TestMandatoryScopeEnforcement:
    """Omitting `scope` fails immediately with TypeError across all 7 repositories."""

    async def test_scope_is_required_on_all_seven_repositories(self):
        with pytest.raises(TypeError, match="scope"):
            await SqliteDocumentRepository().find_all()  # type: ignore[call-arg]
        with pytest.raises(TypeError, match="scope"):
            await SqliteAnalysisRepository().find_all()  # type: ignore[call-arg]
        with pytest.raises(TypeError, match="scope"):
            await SqliteDocumentAnalysisRepository().find_state("doc-1")  # type: ignore[call-arg]
        with pytest.raises(TypeError, match="scope"):
            await SqliteAnalysisEditRepository().find_stream("a-1")  # type: ignore[call-arg]
        with pytest.raises(TypeError, match="scope"):
            await SqlitePageReviewRepository().list_for_analysis("a-1")  # type: ignore[call-arg]
        with pytest.raises(TypeError, match="scope"):
            await SqliteAskThreadRepository().list_messages("a-1")  # type: ignore[call-arg]
        with pytest.raises(TypeError, match="scope"):
            await SqliteDocumentVersionRepository().find_for_document("doc-1")  # type: ignore[call-arg]


class TestDocumentRepositoryIsolation:
    async def test_cross_tenant_reads_updates_and_deletes_fail_closed(self):
        repo = SqliteDocumentRepository()
        await repo.insert(
            Document(
                id="doc-a",
                filename="contract-a.pdf",
                storage_path="/tmp/a.pdf",
                page_count=5,
                visibility="private",
            ),
            scope=ORG_A,
        )
        await repo.insert(
            Document(
                id="sample-a",
                filename="sample.pdf",
                storage_path="/tmp/sample-a.pdf",
                is_sample=True,
            ),
            scope=ORG_A,
        )

        # Org A sees its own ownership metadata.
        owned = await repo.find_by_id("doc-a", scope=ORG_A)
        assert owned is not None
        assert owned.org_id == "org-a"
        assert owned.created_by_user_id == "user-a"
        assert owned.visibility == "private"

        # Org B reads/lists return None / [] / {}.
        assert await repo.find_by_id("doc-a", scope=ORG_B) is None
        assert await repo.find_by_ids(["doc-a", "sample-a"], scope=ORG_B) == {}
        assert await repo.find_all(scope=ORG_B) == []
        assert await repo.find_all(scope=ORG_B, filename_like="contract") == []
        assert await repo.find_sample(scope=ORG_B) is None

        # Org B updates and deletes do not touch Org A rows.
        await repo.update_page_count("doc-a", 999, scope=ORG_B)
        await repo.update_lifecycle(
            "doc-a", DocumentLifecycleState.FAILED, datetime.now(UTC), scope=ORG_B
        )
        assert await repo.delete("doc-a", scope=ORG_B) is False

        still_intact = await repo.find_by_id("doc-a", scope=ORG_A)
        assert still_intact is not None
        assert still_intact.page_count == 5
        assert still_intact.lifecycle_state == DocumentLifecycleState.UPLOADED

    async def test_insert_stamps_scope_org_id_even_if_model_claims_another_org(self):
        repo = SqliteDocumentRepository()
        forged = Document(
            id="doc-forged",
            filename="forged.pdf",
            storage_path="/tmp/forged.pdf",
            org_id="org-a",
        )
        await repo.insert(forged, scope=ORG_B)

        assert await repo.find_by_id("doc-forged", scope=ORG_A) is None
        stored = await repo.find_by_id("doc-forged", scope=ORG_B)
        assert stored is not None
        assert stored.org_id == "org-b"
        assert stored.created_by_user_id == "user-b"


class TestAnalysisRepositoryIsolation:
    async def test_cross_tenant_reads_updates_and_deletes_fail_closed(self, isolated_db):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteAnalysisRepository()
        artifacts_dir = isolated_db / "artifacts" / "org-a" / "analysis-a"
        assert artifacts_dir.exists()

        # Org A sees its own job and denormalized tenant fields.
        owned = await repo.find_summary_by_id("analysis-a", scope=ORG_A)
        assert owned is not None
        assert owned.org_id == "org-a"
        assert owned.created_by_user_id == "user-a"

        # Org B reads/lists return None / [] / {} / set().
        assert await repo.find_by_id("analysis-a", scope=ORG_B) is None
        assert await repo.find_summary_by_id("analysis-a", scope=ORG_B) is None
        assert await repo.find_all(scope=ORG_B) == []
        assert await repo.find_all_summaries(scope=ORG_B) == []
        assert await repo.find_by_document("doc-a", scope=ORG_B) == []
        assert await repo.find_summaries_by_document("doc-a", scope=ORG_B) == []
        assert await repo.find_latest_summaries(["doc-a"], scope=ORG_B) == {}
        assert await repo.find_latest_parsed_ids(["doc-a"], scope=ORG_B) == {}
        assert await repo.count_by_document(["doc-a"], scope=ORG_B) == {}
        assert await repo.find_parsed_document_id("analysis-a", scope=ORG_B) is None
        assert await repo.find_parsed_ids(["analysis-a"], scope=ORG_B) == set()
        assert await repo.parse_json("analysis-a", scope=ORG_B) is None

        # Org B cannot attach a new analysis to Org A's document.
        with pytest.raises(sqlite3.IntegrityError):
            await repo.insert(AnalysisJob(id="cross-job", document_id="doc-a"), scope=ORG_B)

        # Org B cannot select Org A's analysis.
        with pytest.raises(AnalysisNotSelectableError):
            await repo.select_as_current("doc-a", "analysis-a", scope=ORG_B)

        # Org B mutations leave Org A's row and artifacts on disk intact.
        await repo.update_progress("analysis-a", 1, 99, scope=ORG_B)
        forged_update = AnalysisJob(
            id="analysis-a",
            document_id="doc-a",
            status=AnalysisStatus.FAILED,
            error_message="tampered",
            content_markdown="TAMPERED",
        )
        await repo.update_status(forged_update, scope=ORG_B)
        with pytest.raises(sqlite3.IntegrityError):
            await repo.complete_and_select(
                AnalysisJob(
                    id="analysis-a",
                    document_id="doc-a",
                    status=AnalysisStatus.COMPLETED,
                    content_markdown="TAMPERED",
                ),
                scope=ORG_B,
            )
        assert await repo.update_chunks("analysis-a", '[{"text": "bad"}]', scope=ORG_B) is False
        assert await repo.delete("analysis-a", scope=ORG_B) is False
        assert await repo.delete_by_document("doc-a", scope=ORG_B) == 0

        # Org A's row and artifacts remain completely untouched.
        intact = await repo.find_by_id("analysis-a", scope=ORG_A)
        assert intact is not None
        assert intact.status == AnalysisStatus.COMPLETED
        assert intact.progress_current is None
        assert intact.content_markdown == "# Org A"
        assert intact.chunks_json == '[{"text": "chunk-a"}]'
        assert artifacts_dir.exists()


class TestDocumentAnalysisStateRepositoryIsolation:
    async def test_cross_tenant_state_reads_return_none_and_empty(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteDocumentAnalysisRepository()

        state_a = await repo.find_state("doc-a", scope=ORG_A)
        assert state_a is not None
        assert state_a.current_analysis_id == "analysis-a"
        assert set(await repo.find_states(["doc-a"], scope=ORG_A)) == {"doc-a"}

        assert await repo.find_state("doc-a", scope=ORG_B) is None
        assert await repo.find_states(["doc-a"], scope=ORG_B) == {}


class TestAnalysisEditRepositoryIsolation:
    async def test_cross_tenant_edit_stream_reads_and_writes_fail_closed(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteAnalysisEditRepository()
        now = datetime.now(UTC)
        stream = EditStream(
            analysis_id="analysis-a",
            base_document_hash="hash-a",
            engine_version="analysis-editor-2",
            created_at=now,
        )
        cmd = EditCommand(command_type="replaceText", payload={"id": "e1", "text": "Edited"})
        cache = EditedAnalysisCache(
            analysis_id="analysis-a",
            applied_through_sequence=1,
            document_json='{"name": "edited"}',
            content_markdown="# Edited",
            content_html="<h1>Edited</h1>",
            pages_json="[]",
            editor_model_json="{}",
            command_stream_hash="stream-hash",
            result_hash="result-hash",
            updated_at=now,
        )

        # Org B cannot pre-create a stream on Org A's analysis.
        await repo.create_stream(stream, scope=ORG_B)
        assert await repo.find_stream("analysis-a", scope=ORG_A) is None

        # Org A creates stream and saves a command + cache.
        await repo.create_stream(stream, scope=ORG_A)
        saved = await repo.save_commands_and_cache(
            stream=stream,
            commands=[cmd],
            expected_sequence=0,
            cache=cache,
            scope=ORG_A,
        )
        assert len(saved) == 1

        # Org B reads return None / [] / 0.
        assert await repo.find_stream("analysis-a", scope=ORG_B) is None
        assert await repo.list_commands("analysis-a", scope=ORG_B) == []
        assert await repo.find_last_sequence("analysis-a", scope=ORG_B) == 0
        assert await repo.find_cache("analysis-a", scope=ORG_B) is None

        # Org B cannot append commands or overwrite Org A's cache.
        tampered_cache = EditedAnalysisCache(
            analysis_id="analysis-a",
            applied_through_sequence=2,
            document_json='{"name": "tampered"}',
            content_markdown="TAMPERED",
            content_html="TAMPERED",
            pages_json="[]",
            editor_model_json="{}",
            command_stream_hash="bad",
            result_hash="bad",
            updated_at=now,
        )
        assert (
            await repo.save_commands_and_cache(
                stream=stream,
                commands=[cmd],
                expected_sequence=1,
                cache=tampered_cache,
                scope=ORG_B,
            )
            == []
        )

        # Org A's stream, commands, and cache remain intact.
        assert await repo.find_last_sequence("analysis-a", scope=ORG_A) == 1
        assert (await repo.find_cache("analysis-a", scope=ORG_A)).content_markdown == "# Edited"


class TestPageReviewRepositoryIsolation:
    async def test_cross_tenant_page_review_reads_and_writes_fail_closed(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqlitePageReviewRepository()
        review = PageReview(
            analysis_id="analysis-a",
            page_number=1,
            content_hash="abc123",
            verified_at=datetime.now(UTC),
            modified_since=False,
        )
        await repo.save(review, scope=ORG_A)

        # Org B reads return [] / {}.
        assert await repo.list_for_analysis("analysis-a", scope=ORG_B) == []
        assert await repo.count_verified(["analysis-a"], scope=ORG_B) == {}

        # Org B writes/updates/deletes do not touch Org A's reviews.
        await repo.save(
            PageReview(
                analysis_id="analysis-a",
                page_number=2,
                content_hash="tampered",
                verified_at=datetime.now(UTC),
            ),
            scope=ORG_B,
        )
        await repo.set_modified_since("analysis-a", {1: True}, scope=ORG_B)
        await repo.delete("analysis-a", 1, scope=ORG_B)

        reviews_a = await repo.list_for_analysis("analysis-a", scope=ORG_A)
        assert len(reviews_a) == 1
        assert reviews_a[0].page_number == 1
        assert reviews_a[0].modified_since is False
        assert await repo.count_verified(["analysis-a"], scope=ORG_A) == {"analysis-a": 1}


class TestAskThreadRepositoryIsolation:
    async def test_cross_tenant_ask_thread_reads_and_writes_fail_closed(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteAskThreadRepository()

        # Org B cannot hijack the unique thread slot before Org A opens it.
        assert await repo.open_thread("analysis-a", scope=ORG_B) is None

        # Org A opens its thread and appends a turn.
        thread_id = await repo.open_thread("analysis-a", scope=ORG_A)
        assert thread_id is not None
        msg = AskMessage(
            id="msg-a-1",
            role="user",
            content="Confidential question",
            created_at=datetime.now(UTC),
        )
        assert await repo.append(thread_id, [msg], scope=ORG_A) is True

        # Org B reads/opens/appends/clears fail closed.
        assert await repo.open_thread("analysis-a", scope=ORG_B) is None
        assert await repo.list_recent("analysis-a", 10, scope=ORG_B) == []
        assert await repo.list_messages("analysis-a", scope=ORG_B) == []
        assert await repo.append(thread_id, [msg], scope=ORG_B) is False
        assert await repo.append(thread_id, [], scope=ORG_B) is False
        await repo.clear("analysis-a", scope=ORG_B)

        # Org A's thread and messages remain intact.
        messages_a = await repo.list_messages("analysis-a", scope=ORG_A)
        assert [m.content for m in messages_a] == ["Confidential question"]
        assert len(await repo.list_recent("analysis-a", 10, scope=ORG_A)) == 1


class TestDocumentVersionRepositoryIsolation:
    async def test_cross_tenant_version_reads_and_inserts_fail_closed(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteDocumentVersionRepository()
        version = DocumentVersion(
            id="ver-a",
            document_id="doc-a",
            kind=DocumentVersionKind.ANALYSIS,
            analysis_id="analysis-a",
            chunks_snapshot="[]",
            summary="Analysis run",
        )
        await repo.insert(version, scope=ORG_A)

        # Org B reads return None / [].
        assert await repo.find_by_id("ver-a", scope=ORG_B) is None
        assert await repo.find_for_document("doc-a", scope=ORG_B) == []

        # Org B cannot insert a version pointing to Org A's document.
        with pytest.raises(sqlite3.IntegrityError):
            await repo.insert(
                DocumentVersion(
                    id="ver-b-forged",
                    document_id="doc-a",
                    kind=DocumentVersionKind.ANALYSIS,
                    summary="Forged",
                ),
                scope=ORG_B,
            )

        # Org A still sees only its own version.
        versions_a = await repo.find_for_document("doc-a", scope=ORG_A)
        assert [v.id for v in versions_a] == ["ver-a"]
