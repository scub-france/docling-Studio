"""The library a run reads: a Studio database the bench owns.

Either a **copy** of the owner's Studio database (FinanceBench and the
distractors, analysed by the application itself), taken with SQLite's backup
so a running Studio is never disturbed and the original is never written;
or a new database the bench fills with documents it builds (Qasper rows,
the dry-run fixture). In both cases the product's own repositories, card
builder and perimeter service run over it, as `tests/chat_library.py` wires
them for the product's tests.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING

from infra.docling_analysis_engine import DoclingAnalysisEngine
from infra.docling_pages import extract_pages_detail
from infra.docling_tree import DoclingTreeReader

from chatbench import PARSER_DIR  # noqa: F401
from domain.models import AnalysisJob, AnalysisStatus, Document
from domain.perimeter import Perimeter
from domain.tags import normalise_tag
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.database import get_connection
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository, write_selection
from persistence.document_card_repo import SqliteDocumentCardRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.tag_repo import SqliteTagRepository
from services.analysis_edit_service import AnalysisEditService
from services.ask_document import AskDocumentLoader
from services.current_analysis import CurrentAnalysisResolver
from services.document_card_service import DocumentCardService
from services.perimeter_service import PerimeterService

if TYPE_CHECKING:
    from docling_core.types.doc import DoclingDocument

# The tag the bench puts on FinanceBench's filings in its copy.
FINANCEBENCH_TAG = "bench financebench"


def copy_database(source: Path, target: Path) -> None:
    """A consistent copy of a Studio database, through SQLite's backup."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    with (
        sqlite3.connect(f"file:{source}?mode=ro", uri=True) as given,
        sqlite3.connect(target) as copy,
    ):
        given.backup(copy)


async def open_database(path: Path, *, fresh: bool = False) -> None:
    """Point the product at `path` and bring its schema up to date; `fresh`
    starts from an empty file (a library the bench builds)."""
    if fresh:
        for suffix in ("", "-wal", "-shm"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
    database.configure_database(str(path), "bge-m3")
    await database.init_db()


def current_analysis() -> CurrentAnalysisResolver:
    return CurrentAnalysisResolver(
        state_repo=SqliteDocumentAnalysisRepository(), analysis_repo=SqliteAnalysisRepository()
    )


def edits() -> AnalysisEditService:
    return AnalysisEditService(
        analysis_repo=SqliteAnalysisRepository(),
        document_repo=SqliteDocumentRepository(),
        analysis_state_repo=SqliteDocumentAnalysisRepository(),
        current_analysis=current_analysis(),
        edit_repo=SqliteAnalysisEditRepository(),
        engine=DoclingAnalysisEngine(),
    )


def loader() -> AskDocumentLoader:
    return AskDocumentLoader(
        analysis_repo=SqliteAnalysisRepository(),
        document_repo=SqliteDocumentRepository(),
        results=edits(),
        tree_reader=DoclingTreeReader(),
    )


def card_service() -> DocumentCardService:
    return DocumentCardService(
        card_repo=SqliteDocumentCardRepository(),
        analysis_repo=SqliteAnalysisRepository(),
        document_repo=SqliteDocumentRepository(),
        current_analysis=current_analysis(),
        results=edits(),
        tree_reader=DoclingTreeReader(),
    )


def perimeters() -> PerimeterService:
    return PerimeterService(
        documents=SqliteDocumentRepository(),
        current_analysis=current_analysis(),
        tags=SqliteTagRepository(),
        cards=SqliteDocumentCardRepository(),
        prepare_cards=lambda: None,
    )


async def add_document(
    doc_id: str, filename: str, document: DoclingDocument, page_count: int
) -> str:
    """One document with one completed analysis of `document`, its current
    one. Returns the analysis id."""
    analysis_id = f"analysis-{doc_id}"
    await SqliteDocumentRepository().insert(
        Document(
            id=doc_id, filename=filename, storage_path=f"/bench/{filename}", page_count=page_count
        )
    )
    pages, _ = extract_pages_detail(document)
    job = AnalysisJob(
        id=analysis_id,
        document_id=doc_id,
        status=AnalysisStatus.COMPLETED,
        content_markdown=filename,
        content_html=f"<p>{filename}</p>",
        pages_json=json.dumps([asdict(page) for page in pages]),
        document_json=document.model_dump_json(),
    )
    analyses = SqliteAnalysisRepository()
    await analyses.insert(job)
    await analyses.update_status(job)
    async with get_connection() as db:
        await write_selection(db, doc_id, analysis_id)
        await db.commit()
    return analysis_id


async def build_cards() -> int:
    """The card of every analysed document that has none, as the
    application builds them in the background."""
    return await card_service().backfill()


async def tag_documents(document_ids: list[str], label: str) -> str:
    """Put a tag on documents of the copy; returns the tag's key."""
    tag = normalise_tag(label)
    await SqliteTagRepository().add(document_ids, tag)
    return tag.key


async def list_documents() -> list[Document]:
    """Every document of the library."""
    async with get_connection() as db:
        cursor = await db.execute("SELECT id FROM documents ORDER BY id")
        ids = [row[0] for row in await cursor.fetchall()]
    found = await SqliteDocumentRepository().find_by_ids(ids)
    return [found[i] for i in ids if i in found]


def library_perimeter() -> Perimeter:
    return Perimeter("library")


def tag_perimeter(key: str) -> Perimeter:
    return Perimeter("tag", tag_key=key)


def document_perimeter(document_id: str) -> Perimeter:
    return Perimeter("document", document_id=document_id)
