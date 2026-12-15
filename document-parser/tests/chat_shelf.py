"""A library of several documents for the Chat tests (#488): the manual, a
warranty and a contract, each about its own subject, and as many meeting
notes as a test wants to fill the shelves with. Every one has its card."""

from __future__ import annotations

from docling_core.types.doc import BoundingBox, DocItemLabel, DoclingDocument, ProvenanceItem, Size

from domain.tags import Tag
from persistence.tag_repo import SqliteTagRepository
from tests.chat_library import add_document, build_cards, seed_library

WARRANTY = "doc-warranty"
WARRANTY_ANALYSIS = "analysis-warranty"
CONTRACT = "doc-contract"
CONTRACT_ANALYSIS = "analysis-contract"
# Only the warranty answers it.
FROST_QUESTION = "Is frost damage excluded?"
# Only the contract answers it.
NOTICE_QUESTION = "Which notice ends the contract?"
CONTRATS = Tag("contrats", "Contrats")

_WARRANTY = (
    "Warranty terms 2024",
    ("Exclusions", "Frost damage is excluded from the cover. A power surge is excluded too."),
    ("Claims", "A claim is sent within thirty days, with the invoice."),
)
_CONTRACT = (
    "Service contract",
    ("Renewal", "The contract is renewed every twelve months."),
    ("Termination", "Either party ends the contract with a notice of sixty days."),
)


def build_leaflet(title: str, *sections: tuple[str, str]) -> DoclingDocument:
    """A one-page document: a title, then a heading and a paragraph per section."""
    document = DoclingDocument(name=title)
    document.add_page(page_no=1, size=Size(width=600, height=800))
    top = 40

    def prov() -> ProvenanceItem:
        nonlocal top
        top += 40
        return ProvenanceItem(
            page_no=1, bbox=BoundingBox(l=50, t=top, r=550, b=top + 30), charspan=(0, 1)
        )

    document.add_title(text=title, prov=prov())
    for heading, body in sections:
        document.add_heading(text=heading, level=1, prov=prov())
        document.add_text(label=DocItemLabel.TEXT, text=body, prov=prov())
    return document


async def add_notes(count: int) -> list[str]:
    """`count` meeting notes that speak of nothing the tests ask about."""
    ids = [f"doc-notes-{number:03d}" for number in range(1, count + 1)]
    for number, doc_id in enumerate(ids, start=1):
        notes = build_leaflet(
            f"Meeting notes {number:03d}", ("Agenda", f"Budget review of week {number}.")
        )
        await add_document(doc_id, f"analysis-notes-{number:03d}", f"notes-{number:03d}.pdf", notes)
    return ids


async def fill_shelf(notes: int = 0) -> None:
    """Add the warranty, the contract and `notes` meeting notes to a seeded
    library, and build the card of every document."""
    await add_document(WARRANTY, WARRANTY_ANALYSIS, "warranty.pdf", build_leaflet(*_WARRANTY))
    await add_document(CONTRACT, CONTRACT_ANALYSIS, "contract.pdf", build_leaflet(*_CONTRACT))
    await add_notes(notes)
    await build_cards()


async def seed_shelf(notes: int = 0) -> None:
    """The manual, the scan nothing can be read in, the warranty, the
    contract and `notes` meeting notes, with their cards built."""
    await seed_library()
    await fill_shelf(notes)


async def tag(*document_ids: str, tag: Tag = CONTRATS) -> None:
    await SqliteTagRepository().add(list(document_ids), tag)
