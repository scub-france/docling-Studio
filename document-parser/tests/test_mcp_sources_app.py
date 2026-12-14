"""The sources card — `show_sources` and its MCP App (#363).

Three things are worth pinning here and nowhere else. The card and the text a
host without a UI reads must be one account of one answer. The text must be a
tree a model can relay, not a JSON dump. And the template is a security
surface: it renders strings a model wrote after reading a document, so every
interpolation has to go through `esc`.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager

import pytest
from mcp import Client

from mcp_adapter.apps import SOURCES_APP_URI
from mcp_adapter.server import McpSurface, build_mcp_server
from mcp_adapter.sources_view import SOURCES_APP_HTML
from services.navigation_config import NavigationConfig
from tests.navigation_fixtures import (
    JOB_ID,
    PREAVIS_REF,
    anchor_uri,
    make_document,
    make_document_tools,
)

PREAVIS_URI = anchor_uri(PREAVIS_REF)
PREAVIS_SECTION_URI = anchor_uri("#/texts/3")


@asynccontextmanager
async def _client(tools, *, apps: bool = True):
    server = build_mcp_server(lambda: tools, surface=McpSurface(version="test", apps=apps))
    async with Client(server) as client:
        yield client


def _payload(result):
    assert result.is_error is False, result.content[0].text
    return result.structured_content


async def _show(client, **overrides):
    arguments = {
        "question": "Quel est le préavis ?",
        "read": [
            {
                "uri": anchor_uri("#/texts/6"),
                "why": "la fin du contrat",
                "found": "rien sur le préavis",
            },
            {"uri": PREAVIS_SECTION_URI, "why": "le préavis y est", "found": "trois mois"},
        ],
        "cited": [PREAVIS_URI],
    }
    arguments.update(overrides)
    return await client.call_tool("show_sources", arguments)


class TestSurface:
    async def test_the_tool_points_at_the_template(self):
        async with _client(make_document_tools()) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
        assert tools["show_sources"].meta["ui"] == {
            "resourceUri": SOURCES_APP_URI,
            "visibility": ["model"],
        }
        assert tools["show_sources"].annotations.read_only_hint

    async def test_the_tool_asks_for_the_card_s_numbers_in_the_answer(self):
        """The card numbers its quotes in `cited` order; so does the answer."""
        async with _client(make_document_tools()) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
        assert "mark each fact [1], [2]… in `cited` order" in tools["show_sources"].description

    async def test_the_template_is_served_as_an_app_resource(self):
        async with _client(make_document_tools()) as client:
            read = await client.read_resource(SOURCES_APP_URI)
        assert read.contents[0].text == SOURCES_APP_HTML

    async def test_the_page_fetch_is_the_cards_own_and_app_only(self):
        """Bound to this card's resource, not the citation card's: a host is
        free to scope an app's calls to the tools its template declares."""
        async with _client(make_document_tools()) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
        fetch = tools["get_source_page"]
        assert fetch.meta["ui"] == {"resourceUri": SOURCES_APP_URI, "visibility": ["app"]}
        assert fetch.annotations.read_only_hint

    @pytest.mark.parametrize(("page", "expected"), [(None, 1), (2, 2)])
    async def test_the_page_fetch_answers_with_a_raster(self, tmp_path, page, expected):
        pdf = tmp_path / "contrat.pdf"
        pdf.write_bytes(b"%PDF-1.4 not really a pdf")
        document = make_document()
        document.storage_path = str(pdf)
        arguments = {"uri": PREAVIS_URI} | ({"page": page} if page else {})
        async with _client(make_document_tools(documents=[document])) as client:
            image = _payload(await client.call_tool("get_source_page", arguments))
        assert image["data_uri"].startswith("data:image/")
        assert image["page"] == expected

    async def test_without_apps_neither_card_is_published(self):
        async with _client(make_document_tools(), apps=False) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
        assert tools == {"find_documents", "get_outline", "read_element", "verify_citation"}


class TestCard:
    async def test_it_carries_the_reading_order_the_map_and_the_ratio(self):
        async with _client(make_document_tools()) as client:
            card = _payload(await _show(client))
        assert [hop["why"] for hop in card["hops"]] == ["la fin du contrat", "le préavis y est"]
        assert card["hops"][1]["cited"] == [PREAVIS_URI]
        statuses = {node["ref"]: node["status"] for node in card["map"]}
        assert statuses["#/texts/3"] == "cited"
        assert statuses["#/texts/6"] == "read"
        assert card["summary"].startswith("2 of 5 rounds · read 2 of ")
        assert [hop["found"] for hop in card["hops"]] == ["rien sur le préavis", "trois mois"]
        assert (card["totals"]["rounds"], card["totals"]["max_rounds"]) == (2, 5)
        assert card["totals"]["over_cap"] is False
        assert card["totals"]["tokens_read"] < card["totals"]["tokens_total"]

    async def test_the_text_a_ui_less_host_reads_is_a_tree_not_json(self):
        async with _client(make_document_tools()) as client:
            result = await _show(client)
        text = result.content[0].text
        with pytest.raises(json.JSONDecodeError):
            json.loads(text)
        assert text.startswith("Sources — Quel est le préavis ?")
        assert result.structured_content["summary"] in text
        assert "cited #/texts/4" in text
        assert "1/5. " in text and "2/5. " in text
        assert "found: trois mois" in text
        assert "open in Studio: http://localhost:3000/analyses/" in text

    async def test_a_cited_hop_links_to_the_passage(self):
        async with _client(make_document_tools()) as client:
            card = _payload(await _show(client))
        assert card["hops"][1]["deep_link"].startswith(
            f"http://localhost:3000/analyses/{JOB_ID}?ref=%23%2Ftexts%2F4"
        )

    async def test_it_carries_the_whole_document_as_segments(self):
        async with _client(make_document_tools()) as client:
            card = _payload(await _show(client))
        segments = card["segments"]
        assert sum(seg["tokens"] for seg in segments) == card["totals"]["tokens_total"]
        status = {seg["ref"]: seg["status"] for seg in segments}
        assert status["#/texts/3"] == "cited" and status["#/texts/6"] == "read"
        assert status["#/texts/0"] == "unread"

    async def test_rounds_past_the_cap_are_said_not_hidden(self):
        """The server cannot stop a client's loop; it can make a breach visible."""
        config = NavigationConfig(studio_base_url="http://localhost:3000", max_rounds=1)
        async with _client(make_document_tools(config=config)) as client:
            card = _payload(await _show(client))
        assert card["totals"]["over_cap"] is True
        assert card["summary"].startswith("2 rounds, over the 1-round cap · ")

    async def test_a_quote_travels_with_its_anchor_and_is_checked_again(self):
        quote = "trois mois à compter de la notification"
        async with _client(make_document_tools()) as client:
            result = await _show(client, cited=[{"uri": PREAVIS_URI, "quote": quote}])
        card = _payload(result)
        [passage] = card["passages"]
        assert (passage["quote"], passage["status"]) == (quote, "verified")
        assert passage["hop_id"] == card["hops"][1]["hop_id"]
        assert passage["deep_link"].startswith(f"http://localhost:3000/analyses/{JOB_ID}?ref=")
        assert f"cited #/texts/4 — \u201c{quote}\u201d (verified)" in result.content[0].text

    async def test_quotes_sharing_an_anchor_each_keep_their_own_words(self):
        """Rows of one table: one anchor, several quotes. The card carries each,
        and the text tree lists each once, with its own words."""
        quotes = ["Le préavis est de trois mois", "trois mois à compter de la notification"]
        async with _client(make_document_tools()) as client:
            result = await _show(client, cited=[{"uri": PREAVIS_URI, "quote": q} for q in quotes])
        card = _payload(result)
        assert [(p["quote"], p["status"]) for p in card["passages"]] == [
            (q, "verified") for q in quotes
        ]
        assert card["hops"][1]["cited"] == [PREAVIS_URI]
        text = result.content[0].text
        for quote in quotes:
            assert text.count(f"\u201c{quote}\u201d") == 1, quote

    async def test_a_bare_anchor_is_still_taken_as_cited_unchecked(self):
        async with _client(make_document_tools()) as client:
            card = _payload(await _show(client, cited=[PREAVIS_URI]))
        [passage] = card["passages"]
        assert (passage["quote"], passage["status"]) == ("", None)

    async def test_every_round_and_passage_says_where_it_sits(self):
        async with _client(make_document_tools()) as client:
            card = _payload(await _show(client))
        assert card["page_count"] == 2
        [region, *_] = card["hops"][1]["regions"]
        assert region["page"] == 1
        left, top, right, bottom = region["box"]
        assert 0 <= left < right <= 1 and 0 <= top < bottom <= 1
        assert card["passages"][0]["regions"][0]["page"] == 1

    async def test_it_names_the_document_and_the_section_each_quote_is_in(self):
        async with _client(make_document_tools()) as client:
            card = _payload(await _show(client))
        assert card["title"] == "Contrat de prestation"
        assert card["filename"] == "contrat.pdf"
        assert card["passages"][0]["section"] == "12.2 Préavis"

    async def test_a_quote_carries_the_lines_it_covers(self):
        """Found in the PDF's text layer; rounded like every other box."""
        from dataclasses import replace

        from domain.quote_marks import Glyph
        from tests.navigation_fixtures import make_document

        class Reader:
            def read_glyphs(self, storage_path, *, page):
                text = "Le préavis est de trois mois à compter de la notification."
                return [
                    Glyph(c, (0.12 + n * 0.01, 0.38, 0.13 + n * 0.01, 0.395))
                    for n, c in enumerate(text)
                ]

        tools = make_document_tools(
            documents=[replace(make_document(), storage_path="/uploads/contrat.pdf")],
            page_text=Reader(),
        )
        quote = "trois mois à compter de la notification"
        async with _client(tools) as client:
            card = _payload(await _show(client, cited=[{"uri": PREAVIS_URI, "quote": quote}]))
        [mark] = card["passages"][0]["marks"]
        assert mark == {"page": 1, "box": [0.3, 0.38, 0.69, 0.395]}

    async def test_without_a_text_layer_a_quote_has_no_lines(self):
        async with _client(make_document_tools()) as client:
            card = _payload(await _show(client))
        assert card["passages"][0]["marks"] == []

    async def test_unknown_anchors_are_shown_not_dropped(self):
        async with _client(make_document_tools()) as client:
            result = await _show(client, cited=[PREAVIS_URI, "not-an-anchor"])
        assert result.structured_content["unknown"] == ["not-an-anchor"]
        assert "Unknown anchors (not shown): not-an-anchor" in result.content[0].text

    async def test_no_usable_anchor_is_a_tool_error(self):
        async with _client(make_document_tools()) as client:
            result = await _show(client, read=[{"uri": "garbage", "why": ""}], cited=[])
        assert result.is_error is True
        assert "No usable anchor" in result.content[0].text


class TestTemplate:
    def test_is_a_self_contained_html5_document(self):
        assert SOURCES_APP_HTML.lstrip().startswith("<!doctype html>")
        assert "</html>" in SOURCES_APP_HTML

    def test_loads_nothing_from_the_network(self):
        # No font either: Inter and IBM Plex Mono when the system has them.
        for marker in ("http://", "https://", "<link", "<script src", "@import", "@font-face"):
            assert marker not in SOURCES_APP_HTML, marker

    def test_it_only_listens_to_its_host_frame(self):
        # A sibling app could otherwise post a forged record into this view.
        assert "event.source !== window.parent" in SOURCES_APP_HTML

    def test_it_recognises_its_own_payload(self):
        assert "structured?.hops && structured.totals" in SOURCES_APP_HTML

    def test_counts_and_boxes_render_as_numbers_only(self):
        # Interpolated unescaped, so every count goes through `num()`,
        # `decimal()` or `int()`, and every box edge through `pct()`, each of
        # which coerces before it formats.
        assert SOURCES_APP_HTML.count("Number.isFinite(number)") >= 4
        for marker in (
            "num(totals.tokens_read)",
            "decimal(totals.percent, 1)",
            "num(hop.ordinal)",
            "num(maxRounds)",
            "num(item.n)",
            "num(tag.n)",
            "flex-grow: ${int(tokens)}",
            "pct(l - padX)",
            "top: ${px(offset + top)}px",
        ):
            assert marker in SOURCES_APP_HTML, marker

    def test_every_field_it_renders_is_escaped_first(self):
        """The card renders strings a model wrote after reading a document.
        The server defuses the content delimiter; this is the other half."""
        assert "&amp;" in SOURCES_APP_HTML and "&lt;" in SOURCES_APP_HTML
        for field in (
            "view.question",
            "view.filename",
            "view.version_id",
            "name",
            "where",
            "section",
            "s.title",
            "s.status",
            "hop.title",
            "hop.why",
            "hop.found",
            "passage.quote",
            "item.h.found",
            "verdict(passage)",
            "shortVerdict(passage)",
            "link",
            "image.data_uri",
            "message",
            "note",
        ):
            assert f"esc({field}" in SOURCES_APP_HTML, field

    def test_it_is_light_only(self):
        assert "color-scheme: light;" in SOURCES_APP_HTML
        assert "prefers-color-scheme" not in SOURCES_APP_HTML

    def test_one_card_no_tabs(self):
        """Design A (Ask's panel): header, coverage, the numbered sources, a
        footer. Nothing hides behind a tab; the rounds fold under the
        coverage instead."""
        assert 'role="tablist"' not in SOURCES_APP_HTML
        assert "data-tab" not in SOURCES_APP_HTML
        for marker in (
            "head(view) + coverage(view) + sourcesList(view) + foot(view)",
            'class="kicker">Docling Studio · ${esc(L.sources)}',
            '<p class="ask">${esc(view.question)}</p>',
            '.replace(/\\.pdf$/i, "")',
        ):
            assert marker in SOURCES_APP_HTML, marker

    def test_the_coverage_is_the_documents_sections_as_bars(self):
        """One bar per section, as wide and as tall as its text, the ones
        read in Studio's orange; then the count, the share, the rounds."""
        for marker in (
            "--accent: #f97316",
            ".bar.lit { background: var(--accent); }",
            's.status === "read" || s.status === "cited"',
            "Math.sqrt(tokens / widest)",
            'data-status="${esc(s.status)}"',
            "L.readCount(num(read), noun, read)",
            "L.ofDocument(decimal(totals.percent, 1))",
            "L.roundsCount(num(rounds), rounds)",
            "readCount: (n, noun, count) => `${n} ${plural(count, noun)} read`",
            "% of the document",
            "% du document",
        ):
            assert marker in SOURCES_APP_HTML, marker

    def test_the_rounds_fold_under_how_it_searched(self):
        """Collapsed by default; open, every round in order with its page,
        cost, the agent's why and found, and its quotes by number — so
        nothing the old Details tab said is lost."""
        for marker in (
            'aria-expanded="${state.how}"',
            "state.how = false;",
            "state.how = !state.how;",
            '${state.how ? howItSearched(view, noun) : ""}',
            "<b>${esc(L.why)}</b>",
            "<b>${esc(L.found)}</b>",
            'howItSearched: "How it searched"',
            'howItSearched: "Comment il a cherché"',
            "roundFlag(hop)",
        ):
            assert marker in SOURCES_APP_HTML, marker

    def test_the_rounds_show_against_the_cap(self):
        assert "totals.over_cap === true" in SOURCES_APP_HTML
        assert "Number(hop.ordinal) > maxRounds" in SOURCES_APP_HTML
        for label in (
            "cap exceeded",
            "plafond dépassé",
            "Unused rounds",
            "Tours non utilisés",
            'why: "Why"',
            'why: "Pourquoi"',
        ):
            assert label in SOURCES_APP_HTML, label

    def test_it_says_on_the_card_that_a_why_is_the_agents_word(self):
        assert "are the agent\u2019s words" in SOURCES_APP_HTML
        assert "come from the server" in SOURCES_APP_HTML
        assert "sont les mots de l\u2019agent" in SOURCES_APP_HTML
        assert "viennent du serveur" in SOURCES_APP_HTML

    def test_the_quotes_are_numbered_in_cited_order_each_in_its_pen(self):
        """Ask's four pens (pens.ts), taken in turn: citation n has pen n, on
        its card, behind its words, on its page and on its margin tag. The
        order is `passages`', which is the order the answer's [n] follow."""
        for pen in (
            '{ color: "#ffe14d", ink: "#7a5a00" }',
            '{ color: "#ff9ec4", ink: "#8a1a4b" }',
            '{ color: "#a8ec8f", ink: "#22601a" }',
            '{ color: "#9ad8ff", ink: "#0f4f77" }',
        ):
            assert pen in SOURCES_APP_HTML, pen
        for marker in (
            "return PENS[index % PENS.length];",
            '({ kind: "passage", n: index + 1, p, page: pageOf(p) })',
            '<span class="pin">${num(item.n)}</span>',
            '<span class="pen">${esc(passage.quote)}</span>',
            "var(--serif)",
        ):
            assert marker in SOURCES_APP_HTML, marker
        # Not sorted by page any more: the numbers would no longer match.
        assert "passages.sort(" not in SOURCES_APP_HTML

    def test_one_card_is_open_at_a_time_the_first_by_default(self):
        for marker in (
            "state.open = state.items.findIndex((item) => item.page !== null);",
            "state.open = state.open === index ? -1 : index;",
            "const open = state.open === index && item.page !== null;",
            'aria-expanded="${open}"',
            'data-card="${index}"',
        ):
            assert marker in SOURCES_APP_HTML, marker

    def test_every_quote_is_highlighted_line_by_line_in_its_own_pen(self):
        """The lines the server found, multiplied over the ink, each quote in
        the pen of its number — not one orange for all; the passage's block
        when no line was found."""
        assert "--hl:" not in SOURCES_APP_HTML
        for marker in (
            "onPage(entry.p.marks, page)",
            "const pen = penVars(entry.n);",
            "mix-blend-mode: multiply",
            "block(r, look, pen)",
        ):
            assert marker in SOURCES_APP_HTML, marker

    def test_each_quote_s_number_sits_in_the_margin_at_its_first_line(self):
        """A tag per quote on the page, in its pen, in a rail left of the
        page — nothing over the text but the highlights; tags that would
        touch are stacked."""
        for marker in (
            '<div class="rail" data-rail aria-hidden="true"></div>',
            "marginTags(item, g, height, offset)",
            "const first = found.reduce((a, b) => (b[1] < a[1] ? b : a));",
            "Math.max(tag.top, floor)",
        ):
            assert marker in SOURCES_APP_HTML, marker
        # The page number used to sit on the page; the card head says it now.
        assert 'class="folio"' not in SOURCES_APP_HTML

    def test_the_page_is_a_window_onto_the_quote(self):
        """Drawn at the width that sets the column across the window, capped,
        the quote centred, the edges faded; fetched at that width."""
        for marker in (
            "ZOOM_CAP = 1.5",
            "mask-image",
            "data-leaf",
            "Math.min(1600",
            "state.want",
            "(both[1] - both[0]) * tall <= height - 68",
        ):
            assert marker in SOURCES_APP_HTML, marker

    def test_it_moves_as_ask_does_and_holds_still_when_asked(self):
        for marker in (
            "@keyframes grow",
            "@keyframes ink",
            "@keyframes rise",
            "@media (prefers-reduced-motion: reduce)",
            # The entrance plays once per result, not on every click.
            'root.className = state.intro ? "card intro" : "card";',
            "state.intro = false;",
        ):
            assert marker in SOURCES_APP_HTML, marker

    def test_a_host_that_relays_no_tool_call_still_shows_the_quote(self):
        """The quote is on the card whatever the host; the page panel says
        why there is no page."""
        assert "noServerTools" in SOURCES_APP_HTML
        assert "textOnly(item" in SOURCES_APP_HTML
        # The card's words do not depend on a page having been fetched.
        card = SOURCES_APP_HTML[SOURCES_APP_HTML.index("function sourceCard(") :]
        card = card[: card.index("function isBare(")]
        assert "pages.get(" not in card and "esc(passage.quote)" in card

    def test_a_citation_says_verified_only_on_the_servers_word(self):
        assert 'new Set(["verified", "stale_version"])' in SOURCES_APP_HTML
        assert '${look === "ok" ? ICON.check : ""}' in SOURCES_APP_HTML
        for label in (
            "word for word · verified by the server",
            "not found at this place",
            'verified: "Verified"',
            'missing: "Not found in the text"',
            'unchecked: "Not verified"',
            "mot pour mot · vérifiée par le serveur",
            "introuvable à cet endroit",
            'verified: "Vérifiée"',
            'missing: "Introuvable dans le texte"',
            'unchecked: "Non vérifiée"',
        ):
            assert label in SOURCES_APP_HTML, label

    def test_the_footer_claims_no_more_than_the_server_checked(self):
        """The full claim only when every quote was verified;
        otherwise it says which ones were."""
        assert 'passages.every((p) => tone(p) === "ok")' in SOURCES_APP_HTML
        assert "Every quoted word was found in the document by Docling Studio" in SOURCES_APP_HTML
        assert "Chaque mot cité a été retrouvé dans le document" in SOURCES_APP_HTML
        assert "Only the citations marked Verified" in SOURCES_APP_HTML
        assert "L.unknownAnchors(num(unknown.length))" in SOURCES_APP_HTML

    def test_a_studio_link_goes_through_the_host_and_only_if_absolute(self):
        assert '"ui/open-link"' in SOURCES_APP_HTML
        assert "isLink(link)" in SOURCES_APP_HTML

    def test_the_only_tool_it_calls_is_its_own_page_fetch(self):
        assert '"ui/initialize"' in SOURCES_APP_HTML
        assert '"ui/notifications/initialized"' in SOURCES_APP_HTML
        assert 'name: "get_source_page"' in SOURCES_APP_HTML
        assert SOURCES_APP_HTML.count('"tools/call"') == 1
