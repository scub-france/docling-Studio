"""Lean analysis jobs, externalized artifacts and reproducible setups (#451)."""

from __future__ import annotations

import asyncio
import hashlib
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.analyses import router as analyses_router
from api.errors import install_error_handlers
from api.state import AppState
from domain.authorization import AccessScope
from domain.models import AnalysisJob, AnalysisOutput, AnalysisStatus, Document
from domain.value_objects import (
    AnalysisSetup,
    ArtifactKind,
    ConversionOptions,
    ConversionResult,
    EngineKind,
    PageDetail,
)
from infra.document_file_store import LocalDocumentFileStore
from persistence import database
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.analysis_setup_repo import SqliteAnalysisSetupRepository
from persistence.artifact_store import LocalFileArtifactStore
from persistence.document_repo import SqliteDocumentRepository
from services.analysis_service import (
    AnalysisConfig,
    AnalysisNotFoundError,
    AnalysisNotReproducibleError,
    AnalysisService,
    AnalysisSetupNotFoundError,
)

_PDF_BYTES = b"%PDF-1.4 a document that is only ever hashed\n"
_INLINE_COLUMNS = [column for column, _ in database.INLINE_PAYLOAD_COLUMNS]
_SCOPE = AccessScope.system_default()


@pytest.fixture
async def db(tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "lean.db"))
    monkeypatch.setattr(database, "ARTIFACT_DIR", None)
    await database.init_db()
    pdf = tmp_path / "uploads" / "a.pdf"
    pdf.parent.mkdir()
    pdf.write_bytes(_PDF_BYTES)
    await SqliteDocumentRepository().insert(
        Document(id="doc-1", filename="a.pdf", storage_path=str(pdf)),
        scope=_SCOPE,
    )
    return tmp_path


def _inline_values(tmp_path: Path, analysis_id: str) -> list:
    with sqlite3.connect(tmp_path / "lean.db") as conn:
        row = conn.execute(
            f"SELECT {', '.join(_INLINE_COLUMNS)} FROM analysis_jobs WHERE id = ?",
            (analysis_id,),
        ).fetchone()
    return list(row)


def _artifact_rows(tmp_path: Path, analysis_id: str) -> dict[str, tuple]:
    with sqlite3.connect(tmp_path / "lean.db") as conn:
        rows = conn.execute(
            "SELECT kind, storage_uri, sha256, size_bytes, canonical_format "
            "FROM analysis_artifacts WHERE analysis_id = ?",
            (analysis_id,),
        ).fetchall()
    return {row[0]: row[1:] for row in rows}


async def _completed(repo: SqliteAnalysisRepository, analysis_id: str = "a-1") -> AnalysisJob:
    job = AnalysisJob(id=analysis_id, document_id="doc-1")
    await repo.insert(job, scope=_SCOPE)
    job.mark_running()
    job.mark_completed(
        AnalysisOutput(
            markdown="# Title",
            html="<h1>Title</h1>",
            pages_json="[]",
            document_json='{"name": "a"}',
            chunks_json="[]",
            confidence_json='{"mean": 0.9}',
        )
    )
    await repo.complete_and_select(job, scope=_SCOPE)
    return job


class _CountingStore(LocalFileArtifactStore):
    """A real store that counts its reads."""

    def __init__(self) -> None:
        super().__init__()
        self.reads = 0

    def get(self, storage_uri: str) -> str | None:
        self.reads += 1
        return super().get(storage_uri)


# ---------------------------------------------------------------------------
# The artifact store
# ---------------------------------------------------------------------------


class TestLocalFileArtifactStore:
    def test_root_follows_the_database_directory(self, tmp_path, monkeypatch):
        monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "x.db"))
        monkeypatch.setattr(database, "ARTIFACT_DIR", None)
        assert LocalFileArtifactStore().root == tmp_path / "artifacts"
        monkeypatch.setattr(database, "ARTIFACT_DIR", str(tmp_path / "elsewhere"))
        assert LocalFileArtifactStore().root == tmp_path / "elsewhere"

    def test_put_get_and_delete(self, tmp_path):
        store = LocalFileArtifactStore(str(tmp_path))
        stored = store.put("a-1", ArtifactKind.MARKDOWN, "# é")

        assert stored.storage_uri == "default/a-1/markdown.md"
        assert stored.sha256 == hashlib.sha256("# é".encode()).hexdigest()
        assert stored.size_bytes == len("# é".encode())
        assert stored.canonical_format == "markdown"
        assert store.get(stored.storage_uri) == "# é"
        # Putting again replaces, leaving no temporary file behind.
        store.put("a-1", ArtifactKind.MARKDOWN, "# b")
        assert store.get(stored.storage_uri) == "# b"
        assert sorted(p.name for p in (tmp_path / "default" / "a-1").iterdir()) == ["markdown.md"]

        store.delete_analysis("a-1")
        assert not (tmp_path / "default" / "a-1").exists()
        assert store.get(stored.storage_uri) is None
        store.delete_analysis("a-1")  # never raises

    def test_org_namespacing_and_legacy_default_compatibility(self, tmp_path):
        store = LocalFileArtifactStore(str(tmp_path))
        acme = store.put("a-1", ArtifactKind.MARKDOWN, "# acme", org_id="org-acme")
        beta = store.put("a-1", ArtifactKind.MARKDOWN, "# beta", org_id="org-beta")
        unsafe = store.put("a-1", ArtifactKind.MARKDOWN, "# evil", org_id="../escape")

        assert acme.storage_uri == "org-acme/a-1/markdown.md"
        assert beta.storage_uri == "org-beta/a-1/markdown.md"
        assert unsafe.storage_uri.startswith("org_")
        assert store.get(acme.storage_uri) == "# acme"
        assert store.get(beta.storage_uri) == "# beta"
        assert store.get(unsafe.storage_uri) == "# evil"

        # Legacy flat `default` artifact stays readable with zero file moves.
        legacy_dir = tmp_path / "legacy-a"
        legacy_dir.mkdir()
        (legacy_dir / "markdown.md").write_text("# legacy", encoding="utf-8")
        assert store.get("legacy-a/markdown.md") == "# legacy"

        # Non-default delete never removes another org's or legacy flat artifacts.
        store.delete_analysis("a-1", org_id="org-beta")
        assert store.get(beta.storage_uri) is None
        assert store.get(acme.storage_uri) == "# acme"
        store.delete_analysis("legacy-a", org_id="org-beta")
        assert legacy_dir.is_dir()

        # Default delete cleans up legacy flat directory too.
        store.delete_analysis("legacy-a", org_id="default")
        assert not legacy_dir.exists()

    def test_refuses_paths_outside_its_root(self, tmp_path):
        store = LocalFileArtifactStore(str(tmp_path / "root"))
        (tmp_path / "secret.txt").write_text("no")
        assert store.get("../secret.txt") is None
        with pytest.raises(ValueError):
            store.put("../escape", ArtifactKind.HTML, "x")
        store.delete_analysis("..")
        assert (tmp_path / "secret.txt").exists()


# ---------------------------------------------------------------------------
# The repository
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("db")
class TestLeanAnalysisRows:
    async def test_payloads_go_to_artifacts_and_the_row_stays_lean(self, db):
        repo = SqliteAnalysisRepository()
        job = await _completed(repo)

        assert _inline_values(db, "a-1") == [None] * 6
        rows = _artifact_rows(db, "a-1")
        assert set(rows) == {kind.value for kind in ArtifactKind}
        uri, sha, size, fmt = rows["canonical_document"]
        assert (db / "artifacts" / uri).read_text() == '{"name": "a"}'
        assert sha == hashlib.sha256(b'{"name": "a"}').hexdigest()
        assert size == len('{"name": "a"}')
        assert fmt == "docling_json"
        assert job.result_hash == sha

    async def test_full_reads_hydrate_and_summaries_read_no_artifact(self, db):
        store = _CountingStore()
        repo = SqliteAnalysisRepository(artifact_store=store)
        await _completed(repo)
        store.reads = 0

        summaries = await repo.find_all_summaries(scope=_SCOPE)
        summaries += await repo.find_summaries_by_document("doc-1", scope=_SCOPE)
        summary = await repo.find_summary_by_id("a-1", scope=_SCOPE)
        assert await repo.find_latest_parsed_ids(["doc-1"], scope=_SCOPE) == {"doc-1": "a-1"}
        assert await repo.find_parsed_ids(["a-1"], scope=_SCOPE) == {"a-1"}
        assert await repo.find_parsed_document_id("a-1", scope=_SCOPE) == "doc-1"
        assert store.reads == 0
        assert all(s.has_document_json and s.document_json is None for s in summaries)
        assert summary.has_docling_document()

        full = await repo.find_by_id("a-1", scope=_SCOPE)
        assert full.content_markdown == "# Title"
        assert full.content_html == "<h1>Title</h1>"
        assert full.pages_json == "[]"
        assert full.document_json == '{"name": "a"}'
        assert full.chunks_json == "[]"
        assert full.confidence_json == '{"mean": 0.9}'
        assert full.has_document_json
        assert [j.document_json for j in await repo.find_all(scope=_SCOPE)] == ['{"name": "a"}']
        assert [j.content_markdown for j in await repo.find_by_document("doc-1", scope=_SCOPE)] == [
            "# Title"
        ]
        assert await repo.parse_json("a-1", scope=_SCOPE) == '{"name": "a"}'

    async def test_a_status_write_without_payloads_keeps_the_stored_ones(self, db):
        repo = SqliteAnalysisRepository()
        await _completed(repo)
        summary = await repo.find_summary_by_id("a-1", scope=_SCOPE)
        summary.error_message = "noted"

        await repo.update_status(summary, scope=_SCOPE)

        full = await repo.find_by_id("a-1", scope=_SCOPE)
        assert full.document_json == '{"name": "a"}'
        assert full.has_document_json

    async def test_update_chunks_replaces_the_chunks_artifact(self, db):
        repo = SqliteAnalysisRepository()
        await _completed(repo)

        assert await repo.update_chunks("a-1", '[{"text": "x"}]', scope=_SCOPE)
        assert not await repo.update_chunks("missing", "[]", scope=_SCOPE)

        assert (await repo.find_by_id("a-1", scope=_SCOPE)).chunks_json == '[{"text": "x"}]'
        assert _inline_values(db, "a-1")[_INLINE_COLUMNS.index("chunks_json")] is None

    async def test_delete_removes_the_artifact_files(self, db):
        repo = SqliteAnalysisRepository()
        await _completed(repo, "a-1")
        await _completed(repo, "a-2")
        assert (db / "artifacts" / "default" / "a-1").is_dir()

        assert await repo.delete("a-1", scope=_SCOPE)

        assert not (db / "artifacts" / "default" / "a-1").exists()
        assert _artifact_rows(db, "a-1") == {}
        assert (db / "artifacts" / "default" / "a-2").is_dir()
        assert await repo.delete_by_document("doc-1", scope=_SCOPE) == 1
        assert not (db / "artifacts" / "default" / "a-2").exists()

    async def test_a_job_deleted_while_running_leaves_no_files(self, db):
        repo = SqliteAnalysisRepository()
        job = AnalysisJob(id="gone", document_id="doc-1")
        await repo.insert(job, scope=_SCOPE)
        job.mark_running()
        await repo.delete("gone", scope=_SCOPE)
        job.mark_completed(AnalysisOutput(markdown="m", html="h", pages_json="[]"))

        await repo.update_status(job, scope=_SCOPE)

        assert not (db / "artifacts" / "gone").exists()


# ---------------------------------------------------------------------------
# Setups
# ---------------------------------------------------------------------------


def _setup(**options) -> AnalysisSetup:
    return AnalysisSetup(
        conversion_options=ConversionOptions(**options),
        batch_page_size=0,
        engine_kind=EngineKind.LOCAL,
        engine_version="docling 2.80.0",
    )


class TestAnalysisSetup:
    def test_the_hash_covers_every_field_and_nothing_else(self):
        assert _setup().setup_hash == _setup().setup_hash
        assert len(_setup().setup_hash) == 64
        assert _setup(do_ocr=False).setup_hash != _setup().setup_hash
        assert (
            AnalysisSetup(ConversionOptions(), 20, EngineKind.LOCAL, "docling 2.80.0").setup_hash
            != _setup().setup_hash
        )
        assert (
            AnalysisSetup(ConversionOptions(), 0, EngineKind.LOCAL, "docling 2.81.0").setup_hash
            != _setup().setup_hash
        )

    def test_stored_options_tolerate_unknown_and_missing_keys(self):
        options = AnalysisSetup.parse_conversion_options('{"do_ocr": false, "future": 1}')
        assert options == ConversionOptions(do_ocr=False)

    @pytest.mark.usefixtures("db")
    async def test_saved_once_and_read_back(self):
        setups = SqliteAnalysisSetupRepository()
        setup = _setup(table_mode="fast", images_scale=2.0)

        assert await setups.save(setup) == setup.setup_hash
        assert await setups.save(setup) == setup.setup_hash

        assert await setups.count() == 1
        assert await setups.find_by_hash(setup.setup_hash) == setup
        assert await setups.find_by_hash("0" * 64) is None


def _converter() -> MagicMock:
    converter = MagicMock(spec=["convert"])
    converter.convert = AsyncMock(
        return_value=ConversionResult(
            page_count=1,
            content_markdown="# A",
            content_html="<h1>A</h1>",
            pages=[PageDetail(page_number=1, width=612, height=792)],
            document_json='{"name": "a"}',
        )
    )
    return converter


def _service(tmp_path: Path) -> AnalysisService:
    return AnalysisService(
        converter=_converter(),
        analysis_repo=SqliteAnalysisRepository(),
        document_repo=SqliteDocumentRepository(),
        config=AnalysisConfig(engine_kind=EngineKind.LOCAL, engine_version="docling 2.80.0"),
        setup_repo=SqliteAnalysisSetupRepository(),
        file_store=LocalDocumentFileStore(str(tmp_path / "uploads")),
    )


async def _run(service: AnalysisService, **options) -> AnalysisJob:
    job = await service.create("doc-1", scope=_SCOPE, pipeline_options=options or None)
    await asyncio.gather(*list(service._running_tasks.values()))
    return await service.find_by_id(job.id, scope=_SCOPE)


class TestRecordedProvenance:
    async def test_identical_runs_share_one_setup_and_record_the_source(self, db):
        service = _service(db)

        first = await _run(service, table_mode="fast")
        second = await _run(service, table_mode="fast")
        other = await _run(service, table_mode="fast", do_ocr=False)

        assert first.status == second.status == AnalysisStatus.COMPLETED
        assert first.setup_hash == second.setup_hash != other.setup_hash
        assert await SqliteAnalysisSetupRepository().count() == 2
        expected = hashlib.sha256(_PDF_BYTES).hexdigest()
        assert first.source_sha256 == second.source_sha256 == expected
        assert first.result_hash == hashlib.sha256(b'{"name": "a"}').hexdigest()
        setup = await service.find_setup(first.setup_hash)
        assert setup.conversion_options == ConversionOptions(table_mode="fast")
        assert setup.engine_kind == EngineKind.LOCAL
        # The converter does not batch: no batching threshold is recorded.
        assert setup.batch_page_size == 0

    async def test_an_import_records_its_setup_and_source(self, db):
        importer = MagicMock()
        importer.deserialize.return_value = _converter().convert.return_value
        service = _service(db)
        service._docling_importer = importer

        job = await service.import_docling_document("doc-1", {"name": "a"}, scope=_SCOPE)

        setup = await service.find_setup(job.setup_hash)
        assert setup.engine_kind == EngineKind.JSON_IMPORT
        assert job.source_sha256 == hashlib.sha256(_PDF_BYTES).hexdigest()
        assert job.result_hash is not None
        with pytest.raises(AnalysisNotReproducibleError):
            await service.reproduce(job.id, scope=_SCOPE)

    async def test_reproduce_runs_again_with_the_stored_options(self, db):
        service = _service(db)
        first = await _run(service, table_mode="fast", images_scale=2.0)

        again = await service.reproduce(first.id, scope=_SCOPE)
        await asyncio.gather(*list(service._running_tasks.values()))

        assert again.id != first.id
        assert again.setup_hash == first.setup_hash
        options = service._converter.convert.await_args_list[-1].args[1]
        assert options == ConversionOptions(table_mode="fast", images_scale=2.0)

    async def test_reproduce_refuses_what_it_cannot_reproduce(self, db):
        service = _service(db)
        legacy = AnalysisJob(id="legacy", document_id="doc-1")
        await service._analysis_repo.insert(legacy, scope=_SCOPE)

        with pytest.raises(AnalysisNotFoundError):
            await service.reproduce("missing", scope=_SCOPE)
        with pytest.raises(AnalysisSetupNotFoundError):
            await service.reproduce("legacy", scope=_SCOPE)

    def test_analysis_setup_contains_no_tenant_pii_or_secrets(self):
        """Guardrail: globally deduplicated `analysis_setups` must never carry tenant PII/secrets."""
        import json
        from dataclasses import fields

        setup_field_names = {f.name for f in fields(AnalysisSetup)}
        assert setup_field_names == {
            "conversion_options",
            "batch_page_size",
            "engine_kind",
            "engine_version",
            "output_format",
            "schema_version",
        }
        option_field_names = {f.name for f in fields(ConversionOptions)}
        forbidden_substrings = (
            "org",
            "tenant",
            "user",
            "email",
            "subject",
            "token",
            "secret",
            "password",
            "key",
            "credential",
            "auth",
            "filename",
            "path",
            "url",
            "host",
            "header",
        )
        all_names = setup_field_names | option_field_names
        for name in all_names:
            lowered = name.lower()
            for bad in forbidden_substrings:
                assert bad not in lowered, (
                    f"Field {name!r} on AnalysisSetup/ConversionOptions may leak tenant PII/secrets"
                )

        canonical = json.loads(_setup().canonical_json())
        assert set(canonical) == {
            "schema_version",
            "conversion_options",
            "batch_page_size",
            "engine_kind",
            "engine_version",
            "output_format",
        }
        assert set(canonical["conversion_options"]) == option_field_names


# ---------------------------------------------------------------------------
# The API
# ---------------------------------------------------------------------------


@pytest.fixture
def client(db):
    service = _service(db)

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        yield
        tasks = list(service._running_tasks.values())
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(lifespan=_lifespan)
    install_error_handlers(app)
    app.include_router(analyses_router)
    app.state.container = AppState(analysis_service=service)
    with TestClient(app) as test_client:
        yield test_client


class TestReproduceEndpoint:
    def _create(self, client) -> dict:
        response = client.post(
            "/api/analyses",
            json={"documentId": "doc-1", "pipelineOptions": {"tableMode": "fast"}},
        )
        assert response.status_code == 200
        return response.json()

    def test_the_analysis_tells_its_provenance(self, client):
        created = self._create(client)
        assert created["setupHash"]

        body = client.get(f"/api/analyses/{created['id']}").json()

        assert body["setupHash"] == created["setupHash"]
        assert body["setup"]["setupHash"] == created["setupHash"]
        assert body["setup"]["conversionOptions"]["tableMode"] == "fast"
        assert body["setup"]["engineKind"] == "local"
        assert body["setup"]["engineVersion"] == "docling 2.80.0"
        assert body["setup"]["outputFormat"] == "docling_json"
        assert "hasDocumentJson" in body
        assert "sourceSha256" in body
        assert "resultHash" in body

    def test_reproduce_starts_a_new_analysis_with_the_same_setup(self, client):
        created = self._create(client)

        response = client.post(f"/api/analyses/{created['id']}/reproduce")

        assert response.status_code == 200
        body = response.json()
        assert body["id"] != created["id"]
        assert body["documentId"] == "doc-1"
        assert body["setupHash"] == created["setupHash"]
        assert body["setup"]["conversionOptions"]["tableMode"] == "fast"

    def test_reproduce_answers_404_without_analysis_or_setup(self, client, db):
        assert client.post("/api/analyses/missing/reproduce").status_code == 404
        with sqlite3.connect(db / "lean.db") as conn:
            conn.execute(
                "INSERT INTO analysis_jobs (id, document_id, status) "
                "VALUES ('legacy', 'doc-1', 'COMPLETED')"
            )
        assert client.post("/api/analyses/legacy/reproduce").status_code == 404

    def test_reproduce_answers_409_for_imported_analysis(self, client, db):
        importer = MagicMock()
        importer.deserialize.return_value = _converter().convert.return_value
        client.app.state.container.analysis_service._docling_importer = importer
        imported = client.post(
            "/api/analyses/import",
            json={"documentId": "doc-1", "document": {"name": "a"}},
        )
        assert imported.status_code == 200
        response = client.post(f"/api/analyses/{imported.json()['id']}/reproduce")
        assert response.status_code == 409
