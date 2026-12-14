"""The sections a question can be about, and reading one (#462).

A candidate is something a reader would call "a section": a heading with the
text under it. The outline nests headings, so the candidates are its leaves,
plus two things a heading-only list would lose: the text before the first
heading (the preamble), and the text a heading holds before its first
subsection, which is read as a section of its own. A document without
headings is offered page by page.

Each candidate becomes one passage for the ranker: its breadcrumb and the
first characters of its text. That is the form the ranker was trained on;
change it and the ranker is fed text it has never seen.

Only words count. A picture without caption has none, and neither has an
element whose text layer cannot be read (`domain.ask_readability`): both are
left out of what is ranked and shown, and a section with nothing else is not
a candidate.

Pure: everything is read from the `DocumentIndex` it is given.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.ask import AskRead, AskScope
from domain.ask_readability import is_unreadable
from domain.element_reader import list_section_refs, pick_within_budget, read_element_text
from domain.navigation import is_heading, read_cost
from domain.outline_builder import build_outline
from domain.parse_index import get_label, get_title, truncate_title
from domain.spans import build_span_ref, get_span_start, is_span

if TYPE_CHECKING:
    from domain.navigation import OutlineNode, ResolvedElement
    from domain.parse_index import DocumentIndex

# Characters of a section's text given to the ranker, after its breadcrumb.
PASSAGE_CHARS = 400
# Characters of a section's text shown under its title.
SNIPPET_CHARS = 240
# Between the titles of a breadcrumb: a single angle quote, as the ranker
# was trained with.
BREADCRUMB_SEPARATOR = " \u203a "
# The rule under the header row of a Markdown table: `| --- | :---: |`.
_TABLE_RULE = re.compile(r"\|(?:\s*:?-{3,}:?\s*\|)+")
# Deep enough for any outline: the candidates are its leaves, so no level
# may be cut.
_ALL_LEVELS = 32


@dataclass(frozen=True)
class AskSection:
    """One candidate: what it is called, what it covers, what the ranker reads."""

    ref: str
    title: str
    breadcrumb: str
    kind: str  # "section" | "preamble" | "page"
    refs: tuple[str, ...]
    page_start: int
    page_end: int
    est_tokens: int
    passage: str
    snippet: str


@dataclass(frozen=True)
class AskOutline:
    """Every candidate of a document, in reading order, and the document's size."""

    sections: tuple[AskSection, ...]
    total_tokens: int
    # Sections left out because nothing of their text can be read.
    unreadable_sections: int = 0
    # The document has more headings than were taken: sections are missing.
    node_limited: bool = False


@dataclass(frozen=True)
class SectionReading:
    """A section as read: the elements returned, within the budget."""

    section: AskSection
    read: AskRead
    elements: tuple[ResolvedElement, ...]


@dataclass
class _Collected:
    """What walking the outline gathers."""

    sections: list[AskSection]
    unreadable: int = 0


@dataclass(frozen=True)
class _Draft:
    """A candidate as the outline names it, before its text is read: the
    elements it holds, its body from `body_from` on (past its heading)."""

    ref: str
    title: str
    breadcrumb: str
    kind: str
    refs: list[str]
    body_from: int


def list_sections(index: DocumentIndex, *, max_nodes: int = 200) -> AskOutline:
    """The candidates of a document, in reading order."""
    outline = build_outline(index, depth=_ALL_LEVELS, max_nodes=max_nodes)
    collected = _Collected(sections=[])
    for node in outline.nodes:
        _collect(index, node, (), collected)
    return AskOutline(
        sections=tuple(collected.sections),
        total_tokens=outline.total_est_tokens,
        unreadable_sections=collected.unreadable,
        node_limited=outline.node_limited,
    )


def _collect(
    index: DocumentIndex, node: OutlineNode, trail: tuple[str, ...], out: _Collected
) -> None:
    if node.kind != "section":
        refs = list_section_refs(index, node.ref)
        title = _name_preamble(index, refs) if node.kind == "preamble" else node.title
        breadcrumb = f"Page {node.page}" if node.kind == "page" else title
        _append(index, out, _Draft(node.ref, title, breadcrumb, node.kind, refs, body_from=0))
        return
    # The document title wraps every section without being a level a reader
    # names: it is no crumb of the sections under it.
    crumbs = (*trail, node.title) if node.level > 0 else trail
    breadcrumb = BREADCRUMB_SEPARATOR.join(crumbs) or node.title
    if not node.children:
        refs = list_section_refs(index, node.ref)
        _append(index, out, _Draft(node.ref, node.title, breadcrumb, "section", refs, body_from=1))
        return
    # What the heading holds before its first subsection: read alone, as a
    # span, so the subsections are not read twice.
    start = index.position[node.ref]
    own = index.order[start : index.position[node.children[0].ref]]
    if len(own) > 1:
        ref = build_span_ref(own[0], own[-1])
        _append(index, out, _Draft(ref, node.title, breadcrumb, "section", own, body_from=1))
    for child in node.children:
        _collect(index, child, crumbs, out)


# What stands for a picture that has no caption: a mark of its place when a
# section is read, and no words to rank a section on, to show as its opening
# or to quote.
NO_WORDS = "[figure]"


def has_words(text: str) -> bool:
    """Whether an element's text holds words of the document: not the bare
    placeholder of a picture or a chart without caption."""
    stripped = text.strip()
    return bool(stripped) and stripped != NO_WORDS


def read_words(index: DocumentIndex, ref: str) -> str:
    """The words of an element: nothing for a picture without caption, and
    nothing for a text layer that cannot be read."""
    text = read_element_text(index, ref)
    return text if has_words(text) and not is_unreadable(text) else ""


def _name_preamble(index: DocumentIndex, refs: list[str]) -> str:
    """What comes before the first heading, named by its first words. A
    picture or a table opening the document is no name: "[figure]" says
    nothing to a reader choosing where to look."""
    for ref in refs:
        text = read_words(index, ref).strip()
        if text and not text.startswith("["):
            return truncate_title(text)
    return truncate_title(read_element_text(index, refs[0])) if refs else ""


def _append(index: DocumentIndex, out: _Collected, draft: _Draft) -> None:
    """Add the candidate, unless it holds no text to read under its heading."""
    refs, body_from, breadcrumb = draft.refs, draft.body_from, draft.breadcrumb
    texts = {r: read_element_text(index, r) for r in refs}
    unreadable = {r for r, text in texts.items() if is_unreadable(text)}
    body = flatten(
        " ".join(texts[r] for r in refs[body_from:] if r not in unreadable and has_words(texts[r]))
    )
    if not body:
        # Nothing under the heading is one thing; text that cannot be read
        # is another, and the reader is told how many sections it cost.
        out.unreadable += any(r in unreadable for r in refs[body_from:])
        return
    pages = sorted({page for r in refs for page in index.pages_of.get(r, ())})
    first_page = index.page_numbers[0] if index.page_numbers else 1
    out.sections.append(
        AskSection(
            ref=draft.ref,
            title=draft.title,
            breadcrumb=breadcrumb,
            kind=draft.kind,
            refs=tuple(refs),
            page_start=pages[0] if pages else first_page,
            page_end=pages[-1] if pages else first_page,
            # What reading it costs: the elements a read leaves out are free.
            est_tokens=sum(read_cost(texts[r]) for r in refs if r not in unreadable),
            passage=build_passage(breadcrumb if draft.kind == "section" else "", body),
            snippet=clip(body, SNIPPET_CHARS),
        )
    )


def flatten(text: str) -> str:
    """Text on one line, a table as its cells: the bars and rules a table is
    rendered with are layout, noise to a ranker and to a reader's glance."""
    text = _TABLE_RULE.sub(" ", text).replace("\\|", " ").replace("|", " ")
    return " ".join(text.split())


def build_passage(breadcrumb: str, body: str) -> str:
    """What the ranker reads of a section: its breadcrumb, a colon, and the
    first characters of its text."""
    text = " ".join(body.split())[:PASSAGE_CHARS].rstrip()
    return f"{breadcrumb}: {text}" if breadcrumb else text


def clip(text: str, limit: int) -> str:
    """`text` cut to `limit` characters, the cut marked."""
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def find_scope(
    index: DocumentIndex, sections: tuple[AskSection, ...], ref: str
) -> tuple[AskScope, list[int]] | None:
    """The section `ref` sits in, and the candidates inside it; None when the
    document has no such place.

    Any ref works: a heading names its section, subsections included; an
    element names the innermost section around it; a candidate's own span or
    page names that candidate alone.
    """
    for position, section in enumerate(sections):
        if section.ref == ref and (is_span(ref) or section.kind != "section"):
            return AskScope(ref=section.ref, title=section.title), [position]
    at = index.position.get(get_span_start(ref))
    if at is None:
        return None
    by_page = bool(sections) and sections[0].kind == "page"
    heading = None if by_page else _find_innermost_heading(index, at)
    if heading is None:
        # Before the first heading, or a document read page by page: the
        # candidate holding the element.
        start = get_span_start(ref)
        inside = [i for i, section in enumerate(sections) if start in section.refs]
        if not inside:
            return None
        return AskScope(ref=sections[inside[0]].ref, title=sections[inside[0]].title), inside[:1]
    low, high = index.position[heading], index.section_end.get(heading, len(index.order))
    inside = [
        i for i, section in enumerate(sections) if low <= index.position[section.refs[0]] < high
    ]
    title = get_title(index.by_ref[heading], index.inline_meta)
    return AskScope(ref=heading, title=title), inside


def _find_innermost_heading(index: DocumentIndex, at: int) -> str | None:
    """The last heading at or before position `at` whose section reaches it."""
    for position in range(at, -1, -1):
        ref = index.order[position]
        if not is_heading(get_label(index.by_ref[ref])):
            continue
        if at < index.section_end.get(ref, position + 1):
            return ref
    return None


def find_sections(sections: tuple[AskSection, ...], refs: list[str]) -> list[int]:
    """The candidates the refs name, in the order given, each once.

    A ref names the candidate it is the ref of, or the first one holding it;
    a ref the document does not have names nothing.
    """
    found: list[int] = []
    for ref in refs:
        start = get_span_start(ref)
        position = next(
            (i for i, section in enumerate(sections) if section.ref == ref),
            next((i for i, section in enumerate(sections) if start in section.refs), None),
        )
        if position is not None and position not in found:
            found.append(position)
    return found


def read_section(index: DocumentIndex, section: AskSection, budget: int) -> SectionReading | None:
    """Read a section in reading order until `budget` tokens are spent.

    Elements whose text layer cannot be read are skipped: they would spend
    the budget on text nobody, reader or model, can use. None when nothing of
    the section can be read.
    """
    refs = [ref for ref in section.refs if not is_unreadable(read_element_text(index, ref))]
    elements, spent, _truncated, _cursor = pick_within_budget(index, refs, budget)
    if not elements:
        return None
    pages = sorted({element.page for element in elements if element.page is not None})
    read = AskRead(
        ref=section.ref,
        title=section.title,
        page_start=pages[0] if pages else section.page_start,
        page_end=pages[-1] if pages else section.page_end,
        tokens=spent,
        element_refs=tuple(element.ref for element in elements),
    )
    return SectionReading(section=section, read=read, elements=tuple(elements))
