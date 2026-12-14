"""Chat (#488): a perimeter resolved in the library, and the menu it is
chosen from. On a real database."""

from __future__ import annotations

import sqlite3

import pytest

from domain.chat import PerimeterEmptyError
from domain.models import Document
from domain.perimeter import Perimeter, PerimeterSnapshot
from domain.tags import Tag
from persistence import database
from persistence.document_card_repo import SqliteDocumentCardRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.tag_repo import SqliteTagRepository
from services.perimeter_service import MENU_LIMIT, PerimeterService
from tests.chat_library import (
    BLANK,
    MANUAL,
    MANUAL_ANALYSIS,
    build_cards,
    build_current_analysis,
    seed_library,
)
from tests.chat_shelf import CONTRACT, CONTRATS, WARRANTY, add_notes, seed_shelf, tag

LIBRARY = Perimeter("library")
IN_CONTRATS = Perimeter("tag", tag_key=CONTRATS.key)


@pytest.fixture
def database_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "perimeter.db"))


@pytest.fixture
def card_requests() -> list[str]:
    return []


@pytest.fixture
def perimeters(database_file, card_requests) -> PerimeterService:
    return PerimeterService(
        documents=SqliteDocumentRepository(),
        current_analysis=build_current_analysis(),
        tags=SqliteTagRepository(),
        cards=SqliteDocumentCardRepository(),
        prepare_cards=lambda missing: card_requests.append("asked") or len(missing),
    )


async def _refusal(perimeters: PerimeterService, perimeter: Perimeter) -> str:
    with pytest.raises(PerimeterEmptyError) as refusal:
        await perimeters.resolve(perimeter)
    return refusal.value.reason


async def _add_unanalysed(doc_id: str = "doc-new") -> None:
    await SqliteDocumentRepository().insert(
        Document(id=doc_id, filename="new.pdf", storage_path="/tmp/new.pdf")
    )


async def test_the_library_is_every_document_that_can_be_read_by_title(perimeters, card_requests):
    await seed_shelf()

    scope = await perimeters.resolve(LIBRARY)

    assert scope.snapshot == PerimeterSnapshot(kind="library", label="", size=3, preparing=0)
    # The scan has a card too, with no section: nothing to choose it by.
    assert [(d.document_id, d.title, d.filename) for d in scope.documents] == [
        (MANUAL, "Heat pump manual", "manual.pdf"),
        (CONTRACT, "Service contract", "contract.pdf"),
        (WARRANTY, "Warranty terms 2024", "warranty.pdf"),
    ]
    manual = scope.documents[0]
    assert (manual.analysis_id, manual.page_count) == (MANUAL_ANALYSIS, 2)
    assert manual.card.passage.startswith("Heat pump manual (manual.pdf): ")
    assert card_requests == []


async def test_a_tag_is_the_readable_documents_that_carry_it_under_its_label(perimeters):
    await seed_shelf()
    await tag(CONTRACT, WARRANTY, BLANK)

    scope = await perimeters.resolve(IN_CONTRATS)

    assert scope.snapshot == PerimeterSnapshot(kind="tag", label="Contrats", size=2, preparing=0)
    assert [d.document_id for d in scope.documents] == [CONTRACT, WARRANTY]


async def test_a_document_without_its_card_is_counted_as_preparing_and_its_card_is_asked_for(
    perimeters, card_requests
):
    await seed_shelf()
    await add_notes(2)

    scope = await perimeters.resolve(LIBRARY)

    assert (scope.snapshot.size, scope.snapshot.preparing) == (3, 2)
    assert all(not d.document_id.startswith("doc-notes") for d in scope.documents)
    assert card_requests == ["asked"]


async def test_a_card_built_by_an_older_rule_is_not_chosen_from_until_it_is_built_again(
    perimeters, card_requests
):
    await seed_shelf()
    with sqlite3.connect(database.DB_PATH) as db:
        db.execute(
            "UPDATE document_cards SET builder_version = 0 WHERE document_id = ?", (WARRANTY,)
        )

    scope = await perimeters.resolve(LIBRARY)

    assert (scope.snapshot.size, scope.snapshot.preparing) == (2, 1)
    assert WARRANTY not in [d.document_id for d in scope.documents]
    assert card_requests == ["asked"]


async def test_an_empty_library_has_no_document(perimeters):
    await database.init_db()

    assert await _refusal(perimeters, LIBRARY) == "no_document"


async def test_a_library_nothing_was_analysed_in_has_none_analysed(perimeters):
    await database.init_db()
    await _add_unanalysed()

    assert await _refusal(perimeters, LIBRARY) == "none_analysed"


async def test_a_library_whose_cards_are_not_built_is_preparing(perimeters, card_requests):
    await seed_library()

    assert await _refusal(perimeters, LIBRARY) == "preparing"
    assert card_requests == ["asked"]


async def test_a_perimeter_where_nothing_can_be_read_has_none_analysed(perimeters, card_requests):
    """The scan has its card, and the card says there is nothing to read."""
    await seed_shelf()
    await tag(BLANK)

    assert await _refusal(perimeters, IN_CONTRATS) == "none_analysed"
    assert card_requests == []


async def test_a_tag_no_document_carries_is_gone(perimeters):
    await seed_shelf()
    await tag(WARRANTY)
    await SqliteTagRepository().remove([WARRANTY], CONTRATS.key)

    assert await _refusal(perimeters, IN_CONTRATS) == "tag_gone"


async def test_one_document_is_named_by_its_card_and_read_without_one(perimeters, card_requests):
    await seed_library()
    in_manual = Perimeter("document", document_id=MANUAL)

    before = await perimeters.resolve(in_manual)
    await build_cards()
    after = await perimeters.resolve(in_manual)

    assert (before.documents[0].title, before.documents[0].card) == ("manual.pdf", None)
    assert after.documents[0].title == "Heat pump manual"
    # The perimeter itself is called by the file, as the conversation is.
    assert before.snapshot == after.snapshot == PerimeterSnapshot("document", "manual.pdf", 1)
    assert card_requests == []


async def test_the_menu_offers_the_library_its_tags_and_its_readable_documents(perimeters):
    await seed_shelf()
    await add_notes(1)
    await tag(CONTRACT, WARRANTY, BLANK)
    await tag(MANUAL, tag=Tag("notices", "Notices"))

    menu = await perimeters.search("")

    assert menu.library == PerimeterSnapshot(kind="library", label="", size=3, preparing=1)
    # A tag counts the documents carrying it that can be read: not the scan.
    assert [(choice.tag.key, choice.tag.label, choice.size) for choice in menu.tags] == [
        ("contrats", "Contrats", 2),
        ("notices", "Notices", 1),
    ]
    assert [d.document_id for d in menu.documents] == [MANUAL, CONTRACT, WARRANTY]


@pytest.mark.parametrize(
    ("typed", "tags", "documents"),
    [
        ("CONTRÂ", ["contrats"], [CONTRACT]),
        ("  warranty.PDF ", [], [WARRANTY]),
        ("heat  pump", [], [MANUAL]),
        ("not", ["notices"], []),
        ("zzz", [], []),
    ],
    ids=["a tag and a title", "a file name", "a title", "a tag", "nothing"],
)
async def test_the_menu_matches_what_is_typed_whatever_its_case_accents_and_spaces(
    perimeters, typed: str, tags: list[str], documents: list[str]
):
    await seed_shelf()
    await tag(CONTRACT)
    await tag(MANUAL, tag=Tag("notices", "Notices"))

    menu = await perimeters.search(typed)

    assert [choice.tag.key for choice in menu.tags] == tags
    assert [d.document_id for d in menu.documents] == documents
    assert menu.library.size == 3


async def test_the_menu_offers_eight_tags_and_eight_documents_at_most(perimeters):
    await seed_shelf(notes=10)
    for number in range(10):
        await tag(MANUAL, tag=Tag(f"notes-{number}", f"Notes {number}"))

    menu = await perimeters.search("notes")

    assert MENU_LIMIT == 8
    assert menu.library.size == 13
    assert [choice.tag.label for choice in menu.tags] == [f"Notes {n}" for n in range(8)]
    assert [d.title for d in menu.documents] == [f"Meeting notes {n:03d}" for n in range(1, 9)]
