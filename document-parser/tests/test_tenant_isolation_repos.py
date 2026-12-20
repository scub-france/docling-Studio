"""Cross-tenant isolation tests for all 10 scoped SQLite repositories, disk stores, and PreviewCache.

Verifies that:
- Every scoped repository, `LocalFileArtifactStore`, `LocalDocumentFileStore`, and
  `PreviewCache` fails closed with `UnboundAccessScopeError` when no `AccessScope`
  is bound via `ContextVar`.
- Org B reads, lists, counts, updates, and deletes against Org A rows or files
  fail closed (`None` / `False` / `[]` / `{}` / `set()` / `0` / `IntegrityError`),
  leaving Org A rows and on-disk files completely untouched.
"""

from __future__ import annotations

import io
import sqlite3
from datetime import UTC, datetime

import pytest

from domain.access_context import (
    UnboundAccessScopeError,
    bind_access_scope,
    unbind_access_scope,
)
from domain.analysis_editing import EditCommand, EditedAnalysisCache, EditStream
from domain.ask import AskMessage
from domain.authorization import AccessScope
from domain.exceptions import AnalysisNotSelectableError
from domain.models import (
    AnalysisJob,
    AnalysisOutput,
    AnalysisStatus,
    Chunk,
    ChunkPush,
    ChunkReplacement,
    Document,
    DocumentChunkSource,
    DocumentStoreLink,
    DocumentVersion,
    DocumentVersionKind,
)
from domain.page_review import PageReview
from domain.value_objects import ArtifactKind, DocumentLifecycleState, DocumentStoreLinkState
from infra.document_file_store import LocalDocumentFileStore
from infra.preview_cache import PreviewCache
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.artifact_store import LocalFileArtifactStore
from persistence.ask_thread_repo import SqliteAskThreadRepository
from persistence.chunk_push_repo import SqliteChunkPushRepository
from persistence.chunk_repo import SqliteChunkRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.document_store_link_repo import SqliteDocumentStoreLinkRepository
from persistence.document_version_repo import SqliteDocumentVersionRepository
from persistence.page_review_repo import SqlitePageReviewRepository

ORG_A = AccessScope.system_default(org_id="org-a", user_id="user-a")
ORG_B = AccessScope.system_default(org_id="org-b", user_id="user-b")
ORG_DEFAULT = AccessScope.system_default(org_id="default", user_id="system")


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
    with bind_access_scope(ORG_A):
        doc = Document(
            id=doc_id,
            filename="secret-a.pdf",
            storage_path="/tmp/secret-a.pdf",
            page_count=4,
        )
        await docs.insert(doc)
        job = AnalysisJob(id=analysis_id, document_id=doc_id)
        await analyses.insert(job)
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
            await analyses.complete_and_select(job)
    return doc, job


class TestFailClosedWhenScopeUnbound:
    """Unbound `AccessScope` fails closed across all 10 repos, disk stores, and PreviewCache."""

    async def test_all_scoped_adapters_raise_when_scope_unbound(self, tmp_path):
        now = datetime.now(UTC)
        with unbind_access_scope():
            # 1. SqliteDocumentRepository
            doc_repo = SqliteDocumentRepository()
            with pytest.raises(UnboundAccessScopeError):
                await doc_repo.find_all()
            with pytest.raises(UnboundAccessScopeError):
                await doc_repo.find_by_ids([])

            # 2. SqliteAnalysisRepository
            analysis_repo = SqliteAnalysisRepository()
            with pytest.raises(UnboundAccessScopeError):
                await analysis_repo.find_all()
            with pytest.raises(UnboundAccessScopeError):
                await analysis_repo.find_parsed_ids([])

            # 3. SqliteDocumentAnalysisRepository
            state_repo = SqliteDocumentAnalysisRepository()
            with pytest.raises(UnboundAccessScopeError):
                await state_repo.find_state("doc-1")
            with pytest.raises(UnboundAccessScopeError):
                await state_repo.find_states([])

            # 4. SqliteAnalysisEditRepository
            edit_repo = SqliteAnalysisEditRepository()
            with pytest.raises(UnboundAccessScopeError):
                await edit_repo.find_stream("a-1")

            # 5. SqlitePageReviewRepository
            review_repo = SqlitePageReviewRepository()
            with pytest.raises(UnboundAccessScopeError):
                await review_repo.list_for_analysis("a-1")
            with pytest.raises(UnboundAccessScopeError):
                await review_repo.count_verified([])

            # 6. SqliteAskThreadRepository
            ask_repo = SqliteAskThreadRepository()
            with pytest.raises(UnboundAccessScopeError):
                await ask_repo.list_messages("a-1")
            with pytest.raises(UnboundAccessScopeError):
                await ask_repo.list_recent("a-1", 0)

            # 7. SqliteDocumentVersionRepository
            version_repo = SqliteDocumentVersionRepository()
            with pytest.raises(UnboundAccessScopeError):
                await version_repo.find_for_document("doc-1")

            # 8. SqliteDocumentStoreLinkRepository
            link_repo = SqliteDocumentStoreLinkRepository()
            with pytest.raises(UnboundAccessScopeError):
                await link_repo.count_by_store()
            with pytest.raises(UnboundAccessScopeError):
                await link_repo.find_for_store("default")

            # 9. SqliteChunkRepository
            chunk_repo = SqliteChunkRepository()
            with pytest.raises(UnboundAccessScopeError):
                await chunk_repo.find_for_document("doc-1")
            with pytest.raises(UnboundAccessScopeError):
                await chunk_repo.insert_many([])
            with pytest.raises(UnboundAccessScopeError):
                await chunk_repo.soft_delete_many([], at=now)

            # 10. SqliteChunkPushRepository
            push_repo = SqliteChunkPushRepository()
            with pytest.raises(UnboundAccessScopeError):
                await push_repo.find_for_document("doc-1")

            # LocalFileArtifactStore
            artifact_store = LocalFileArtifactStore(str(tmp_path / "artifacts"))
            with pytest.raises(UnboundAccessScopeError):
                artifact_store.put("a-1", ArtifactKind.MARKDOWN, "# hi")
            with pytest.raises(UnboundAccessScopeError):
                artifact_store.get("org-a/a-1/markdown.md")
            with pytest.raises(UnboundAccessScopeError):
                artifact_store.delete_analysis("a-1")

            # LocalDocumentFileStore
            file_store = LocalDocumentFileStore(str(tmp_path / "uploads"))
            with pytest.raises(UnboundAccessScopeError):
                file_store.save("doc.pdf", io.BytesIO(b"%PDF"))
            with pytest.raises(UnboundAccessScopeError):
                file_store.delete(str(tmp_path / "uploads" / "doc.pdf"))
            with pytest.raises(UnboundAccessScopeError):
                file_store.resolve(str(tmp_path / "uploads" / "doc.pdf"))
            with pytest.raises(UnboundAccessScopeError):
                file_store.compute_sha256(str(tmp_path / "uploads" / "doc.pdf"))

            # PreviewCache
            cache = PreviewCache()
            key = ("a.pdf", 1, 1, 1, 150, "png")
            with pytest.raises(UnboundAccessScopeError):
                cache.get(key)
            with pytest.raises(UnboundAccessScopeError):
                cache.put(key, b"png")


class TestDocumentRepositoryIsolation:
    async def test_cross_tenant_reads_updates_and_deletes_fail_closed(self):
        repo = SqliteDocumentRepository()
        with bind_access_scope(ORG_A):
            await repo.insert(
                Document(
                    id="doc-a",
                    filename="contract-a.pdf",
                    storage_path="/tmp/a.pdf",
                    page_count=5,
                    visibility="private",
                )
            )
            await repo.insert(
                Document(
                    id="sample-a",
                    filename="sample.pdf",
                    storage_path="/tmp/sample-a.pdf",
                    is_sample=True,
                )
            )
            owned = await repo.find_by_id("doc-a")
            assert owned is not None
            assert owned.org_id == "org-a"
            assert owned.created_by_user_id == "user-a"
            assert owned.visibility == "private"

        with bind_access_scope(ORG_B):
            assert await repo.find_by_id("doc-a") is None
            assert await repo.find_by_ids(["doc-a", "sample-a"]) == {}
            assert await repo.find_all() == []
            assert await repo.find_all(filename_like="contract") == []
            assert await repo.find_sample() is None

            await repo.update_page_count("doc-a", 999)
            await repo.update_lifecycle("doc-a", DocumentLifecycleState.FAILED, datetime.now(UTC))
            assert await repo.delete("doc-a") is False

        with bind_access_scope(ORG_A):
            still_intact = await repo.find_by_id("doc-a")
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
        with bind_access_scope(ORG_B):
            await repo.insert(forged)
            stored = await repo.find_by_id("doc-forged")
            assert stored is not None
            assert stored.org_id == "org-b"
            assert stored.created_by_user_id == "user-b"

        with bind_access_scope(ORG_A):
            assert await repo.find_by_id("doc-forged") is None


class TestAnalysisRepositoryIsolation:
    async def test_cross_tenant_reads_updates_and_deletes_fail_closed(self, isolated_db):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteAnalysisRepository()
        artifacts_dir = isolated_db / "artifacts" / "org-a" / "analysis-a"
        assert artifacts_dir.is_dir()

        with bind_access_scope(ORG_A):
            owned = await repo.find_summary_by_id("analysis-a")
            assert owned is not None
            assert owned.org_id == "org-a"
            assert owned.created_by_user_id == "user-a"

        with bind_access_scope(ORG_B):
            assert await repo.find_by_id("analysis-a") is None
            assert await repo.find_summary_by_id("analysis-a") is None
            assert await repo.find_all() == []
            assert await repo.find_all_summaries() == []
            assert await repo.find_by_document("doc-a") == []
            assert await repo.find_summaries_by_document("doc-a") == []
            assert await repo.find_latest_summaries(["doc-a"]) == {}
            assert await repo.find_latest_parsed_ids(["doc-a"]) == {}
            assert await repo.count_by_document(["doc-a"]) == {}
            assert await repo.find_parsed_document_id("analysis-a") is None
            assert await repo.find_parsed_ids(["analysis-a"]) == set()
            assert await repo.parse_json("analysis-a") is None

            with pytest.raises(sqlite3.IntegrityError):
                await repo.insert(AnalysisJob(id="cross-job", document_id="doc-a"))

            with pytest.raises(AnalysisNotSelectableError):
                await repo.select_as_current("doc-a", "analysis-a")

            await repo.update_progress("analysis-a", 1, 99)
            await repo.update_status(
                AnalysisJob(
                    id="analysis-a",
                    document_id="doc-a",
                    status=AnalysisStatus.FAILED,
                    error_message="tampered",
                    content_markdown="TAMPERED",
                )
            )
            with pytest.raises(sqlite3.IntegrityError):
                await repo.complete_and_select(
                    AnalysisJob(
                        id="analysis-a",
                        document_id="doc-a",
                        status=AnalysisStatus.COMPLETED,
                        content_markdown="TAMPERED",
                    )
                )
            assert await repo.update_chunks("analysis-a", '[{"text": "bad"}]') is False
            assert await repo.delete("analysis-a") is False
            assert await repo.delete_by_document("doc-a") == 0

        with bind_access_scope(ORG_A):
            intact = await repo.find_by_id("analysis-a")
            assert intact is not None
            assert intact.status == AnalysisStatus.COMPLETED
            assert intact.progress_current is None
            assert intact.content_markdown == "# Org A"
            assert intact.chunks_json == '[{"text": "chunk-a"}]'
            assert artifacts_dir.is_dir()


class TestDocumentAnalysisStateRepositoryIsolation:
    async def test_cross_tenant_state_reads_return_none_and_empty(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteDocumentAnalysisRepository()

        with bind_access_scope(ORG_A):
            state_a = await repo.find_state("doc-a")
            assert state_a is not None
            assert state_a.current_analysis_id == "analysis-a"
            assert set(await repo.find_states(["doc-a"])) == {"doc-a"}

        with bind_access_scope(ORG_B):
            assert await repo.find_state("doc-a") is None
            assert await repo.find_states(["doc-a"]) == {}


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

        with bind_access_scope(ORG_B):
            await repo.create_stream(stream)
        with bind_access_scope(ORG_A):
            assert await repo.find_stream("analysis-a") is None
            await repo.create_stream(stream)
            saved = await repo.save_commands_and_cache(
                stream=stream,
                commands=[cmd],
                expected_sequence=0,
                cache=cache,
            )
            assert len(saved) == 1

        with bind_access_scope(ORG_B):
            assert await repo.find_stream("analysis-a") is None
            assert await repo.list_commands("analysis-a") == []
            assert await repo.find_last_sequence("analysis-a") == 0
            assert await repo.find_cache("analysis-a") is None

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
                )
                == []
            )

        with bind_access_scope(ORG_A):
            assert await repo.find_last_sequence("analysis-a") == 1
            assert (await repo.find_cache("analysis-a")).content_markdown == "# Edited"


class TestPageReviewRepositoryIsolation:
    async def test_cross_tenant_page_review_reads_and_writes_fail_closed(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqlitePageReviewRepository()
        with bind_access_scope(ORG_A):
            await repo.save(
                PageReview(
                    analysis_id="analysis-a",
                    page_number=1,
                    content_hash="abc123",
                    verified_at=datetime.now(UTC),
                    modified_since=False,
                )
            )

        with bind_access_scope(ORG_B):
            assert await repo.list_for_analysis("analysis-a") == []
            assert await repo.count_verified(["analysis-a"]) == {}
            await repo.save(
                PageReview(
                    analysis_id="analysis-a",
                    page_number=2,
                    content_hash="tampered",
                    verified_at=datetime.now(UTC),
                )
            )
            await repo.set_modified_since("analysis-a", {1: True})
            await repo.delete("analysis-a", 1)

        with bind_access_scope(ORG_A):
            reviews_a = await repo.list_for_analysis("analysis-a")
            assert len(reviews_a) == 1
            assert reviews_a[0].page_number == 1
            assert reviews_a[0].modified_since is False
            assert await repo.count_verified(["analysis-a"]) == {"analysis-a": 1}


class TestAskThreadRepositoryIsolation:
    async def test_cross_tenant_ask_thread_reads_and_writes_fail_closed(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteAskThreadRepository()

        with bind_access_scope(ORG_B):
            assert await repo.open_thread("analysis-a") is None

        msg = AskMessage(
            id="msg-a-1",
            role="user",
            content="Confidential question",
            created_at=datetime.now(UTC),
        )
        with bind_access_scope(ORG_A):
            thread_id = await repo.open_thread("analysis-a")
            assert thread_id is not None
            assert await repo.append(thread_id, [msg]) is True

        with bind_access_scope(ORG_B):
            assert await repo.open_thread("analysis-a") is None
            assert await repo.list_recent("analysis-a", 10) == []
            assert await repo.list_messages("analysis-a") == []
            assert await repo.append(thread_id, [msg]) is False
            assert await repo.append(thread_id, []) is False
            await repo.clear("analysis-a")

        with bind_access_scope(ORG_A):
            messages_a = await repo.list_messages("analysis-a")
            assert [m.content for m in messages_a] == ["Confidential question"]
            assert len(await repo.list_recent("analysis-a", 10)) == 1


class TestDocumentVersionRepositoryIsolation:
    async def test_cross_tenant_version_reads_and_inserts_fail_closed(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteDocumentVersionRepository()
        with bind_access_scope(ORG_A):
            await repo.insert(
                DocumentVersion(
                    id="ver-a",
                    document_id="doc-a",
                    kind=DocumentVersionKind.ANALYSIS,
                    analysis_id="analysis-a",
                    chunks_snapshot="[]",
                    summary="Analysis run",
                )
            )

        with bind_access_scope(ORG_B):
            assert await repo.find_by_id("ver-a") is None
            assert await repo.find_for_document("doc-a") == []
            with pytest.raises(sqlite3.IntegrityError):
                await repo.insert(
                    DocumentVersion(
                        id="ver-b-forged",
                        document_id="doc-a",
                        kind=DocumentVersionKind.ANALYSIS,
                        summary="Forged",
                    )
                )

        with bind_access_scope(ORG_A):
            versions_a = await repo.find_for_document("doc-a")
            assert [v.id for v in versions_a] == ["ver-a"]


class TestDocumentStoreLinkRepositoryIsolation:
    async def test_cross_tenant_store_links_and_counts_fail_closed(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteDocumentStoreLinkRepository()
        link_a = DocumentStoreLink(
            id="link-a",
            document_id="doc-a",
            store_id="default",
            state=DocumentStoreLinkState.INGESTED,
            chunkset_hash="hash-a",
            last_push_at=datetime.now(UTC),
        )
        with bind_access_scope(ORG_A):
            await repo.upsert(link_a)
            assert await repo.count_by_store() == {"default": 1}
            assert [lnk.document_id for lnk in await repo.find_for_store("default")] == ["doc-a"]
            assert [lnk.store_id for lnk in await repo.find_for_document("doc-a")] == ["default"]
            assert (await repo.find_one("doc-a", "default")) is not None

        with bind_access_scope(ORG_B):
            assert await repo.count_by_store() == {}
            assert await repo.find_for_store("default") == []
            assert await repo.find_for_document("doc-a") == []
            assert await repo.find_one("doc-a", "default") is None
            assert await repo.delete("doc-a", "default") is False
            with pytest.raises(sqlite3.IntegrityError):
                await repo.upsert(
                    DocumentStoreLink(
                        id="link-b-forged",
                        document_id="doc-a",
                        store_id="default",
                        state=DocumentStoreLinkState.FAILED,
                    )
                )

        with bind_access_scope(ORG_A):
            intact = await repo.find_one("doc-a", "default")
            assert intact is not None
            assert intact.state == DocumentStoreLinkState.INGESTED


class TestChunkAndChunkPushRepositoryIsolation:
    async def test_cross_tenant_chunk_reads_and_mutations_fail_closed(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteChunkRepository()
        now = datetime.now(UTC)

        with bind_access_scope(ORG_A):
            await repo.insert(Chunk(id="chunk-a-1", document_id="doc-a", sequence=0, text="secret"))
            assert await repo.count_for_document("doc-a") == 1

        with bind_access_scope(ORG_B):
            assert await repo.find_by_id("chunk-a-1") is None
            assert await repo.find_for_document("doc-a") == []
            assert await repo.find_for_document("doc-a", include_deleted=True) == []
            assert await repo.count_for_document("doc-a") == 0
            assert await repo.soft_delete("chunk-a-1", at=now) is False
            assert await repo.soft_delete_many(["chunk-a-1"], at=now) == 0
            assert await repo.shift_sequences("doc-a", from_sequence=0, at=now) == 0
            await repo.update(
                Chunk(id="chunk-a-1", document_id="doc-a", sequence=9, text="tampered")
            )
            with pytest.raises(sqlite3.IntegrityError):
                await repo.insert(Chunk(id="chunk-b", document_id="doc-a", sequence=1, text="bad"))
            with pytest.raises(sqlite3.IntegrityError):
                await repo.insert_many(
                    [Chunk(id="chunk-b2", document_id="doc-a", sequence=2, text="bad")]
                )
            with pytest.raises(sqlite3.IntegrityError):
                await repo.replace_and_select(
                    ChunkReplacement(
                        document_id="doc-a",
                        chunks=[],
                        at=now,
                        chunk_source=DocumentChunkSource("doc-a", "analysis-a", "h"),
                        current_analysis_id="analysis-a",
                    )
                )

        with bind_access_scope(ORG_A):
            intact = await repo.find_by_id("chunk-a-1")
            assert intact is not None
            assert intact.text == "secret"
            assert intact.sequence == 0
            assert intact.deleted_at is None

    async def test_cross_tenant_chunk_push_reads_and_inserts_fail_closed(self):
        await _seed_org_a_doc_and_analysis()
        repo = SqliteChunkPushRepository()
        now = datetime.now(UTC)

        with bind_access_scope(ORG_A):
            await repo.insert(
                ChunkPush(
                    id="push-a-1",
                    document_id="doc-a",
                    store_id="default",
                    chunkset_hash="hash-a",
                    chunk_ids=["chunk-a-1"],
                    pushed_at=now,
                )
            )
            assert await repo.count_for_document("doc-a") == 1

        with bind_access_scope(ORG_B):
            assert await repo.find_by_id("push-a-1") is None
            assert await repo.find_latest("doc-a", "default") is None
            assert await repo.find_for_document("doc-a") == []
            assert await repo.count_for_document("doc-a") == 0
            with pytest.raises(sqlite3.IntegrityError):
                await repo.insert(
                    ChunkPush(
                        id="push-b-forged",
                        document_id="doc-a",
                        store_id="default",
                        chunkset_hash="hash-b",
                        chunk_ids=[],
                        pushed_at=now,
                    )
                )

        with bind_access_scope(ORG_A):
            assert (await repo.find_by_id("push-a-1")) is not None
            assert await repo.count_for_document("doc-a") == 1


class TestArtifactStoreIsolation:
    def test_cross_tenant_artifact_reads_and_deletes_fail_closed(self, tmp_path):
        store = LocalFileArtifactStore(str(tmp_path / "artifacts"))

        # Legacy flat artifact created before multi-tenancy
        legacy_dir = tmp_path / "artifacts" / "legacy-analysis"
        legacy_dir.mkdir(parents=True)
        (legacy_dir / "markdown.md").write_text("# Legacy", encoding="utf-8")

        with bind_access_scope(ORG_A):
            stored_a = store.put("analysis-a", ArtifactKind.MARKDOWN, "# Secret A")
            assert stored_a.storage_uri == "org-a/analysis-a/markdown.md"
            assert store.get(stored_a.storage_uri) == "# Secret A"
            # Non-default org cannot read legacy flat URIs
            assert store.get("legacy-analysis/markdown.md") is None

        with bind_access_scope(ORG_B):
            assert store.get(stored_a.storage_uri) is None
            assert store.get("legacy-analysis/markdown.md") is None
            store.delete_analysis("analysis-a")
            store.delete_analysis("legacy-analysis")

        with bind_access_scope(ORG_DEFAULT):
            # Default org still cannot read org-a's artifacts, only default + legacy flat
            assert store.get(stored_a.storage_uri) is None
            assert store.get("legacy-analysis/markdown.md") == "# Legacy"
            store.delete_analysis("analysis-a")

        # Org A's artifact and legacy artifact survived cross-tenant delete attempts
        with bind_access_scope(ORG_A):
            assert store.get(stored_a.storage_uri) == "# Secret A"
        assert (legacy_dir / "markdown.md").is_file()

        # Default org can delete its own legacy flat directory
        with bind_access_scope(ORG_DEFAULT):
            store.delete_analysis("legacy-analysis")
        assert not legacy_dir.exists()
