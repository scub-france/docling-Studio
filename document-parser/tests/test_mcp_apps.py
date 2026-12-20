"""Tests for the MCP Apps extension — the citation viewer.

Three layers: the pure coordinate projection, the service that rasterises a
citation, and the tool contract as an MCP client sees it. The client tests run
twice — once as a host that negotiated `io.modelcontextprotocol/ui` and once as
one that did not — because the whole design rests on those two answers
differing in exactly one field.
"""

from __future__ import annotations

import base64
import io
import re
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from mcp import Client
from mcp.client.extension import advertise
from mcp.server.apps import APP_MIME_TYPE, EXTENSION_ID

from domain.authorization import AccessScope
from domain.navigation import BoundingBox
from mcp_adapter.apps import CITATION_APP_HTML, CITATION_APP_URI
from mcp_adapter.server import McpSurface, build_mcp_server
from mcp_adapter.sources_view import SOURCES_APP_HTML
from services.navigation_config import NavigationConfig
from services.navigation_errors import InvalidArgumentError, RefNotFoundError
from tests.navigation_fixtures import (
    PREAVIS_REF,
    FakeRasterizer,
    anchor_uri,
    make_document,
    make_document_tools,
)

APPS_CLIENT = advertise(EXTENSION_ID, {"mimeTypes": [APP_MIME_TYPE]})


def _png(width: int = 1275, height: int = 1650) -> bytes:
    """A blank page raster standing in for poppler's output."""
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, format="PNG")
    return buffer.getvalue()


@asynccontextmanager
async def _client(tools, *, apps: bool = True, negotiates: bool = False):
    # The citation card is off by default; this module is its test, so on.
    server = build_mcp_server(
        lambda: tools, surface=McpSurface(version="test", apps=apps, citation_card=True)
    )
    async with Client(server, extensions=[APPS_CLIENT] if negotiates else None) as client:
        yield client


def _service_with_file(tmp_path: Path, **kwargs):
    """Document tools whose document points at a real file on disk.

    The path only has to exist for the entity to be valid — the rasterizer is
    a fake, which is what the `PageRasterizer` port was extracted for.
    """
    pdf = tmp_path / "contrat.pdf"
    pdf.write_bytes(b"%PDF-1.4 not really a pdf")
    document = make_document()
    document.storage_path = str(pdf)
    return make_document_tools(documents=[document], **kwargs)


class TestPixelProjection:
    def test_topleft_scales_by_dpi(self):
        box = BoundingBox(page=1, left=72, top=100, right=172, bottom=200, page_height=792)
        assert box.to_pixel_box(dpi=144, padding=0) == (144, 200, 344, 400)

    def test_bottomleft_is_flipped_through_the_page_height(self):
        # y grows upwards: `top` is the larger number, and the crop needs the
        # distance from the top edge instead.
        box = BoundingBox(
            page=1,
            left=72,
            top=700,
            right=172,
            bottom=600,
            coord_origin="BOTTOMLEFT",
            page_height=792,
        )
        assert box.to_pixel_box(dpi=72, padding=0) == (72, 92, 172, 192)

    def test_padding_never_goes_negative(self):
        box = BoundingBox(page=1, left=2, top=2, right=50, bottom=50)
        left, top, _, _ = box.to_pixel_box(dpi=72, padding=20)
        assert (left, top) == (0, 0)

    def test_inverted_corners_are_normalised(self):
        # A box whose corners arrive the wrong way round must not produce a
        # negative-height crop — that raises deep inside the imaging library.
        box = BoundingBox(page=1, left=200, top=300, right=100, bottom=100)
        left, top, right, bottom = box.to_pixel_box(dpi=72, padding=0)
        assert left < right and top < bottom

    def test_bottomleft_without_a_page_height_has_no_box(self):
        # It could not be flipped: a mirrored box would mark the wrong place.
        box = BoundingBox(
            page=1, left=10, top=300, right=100, bottom=100, coord_origin="BOTTOMLEFT"
        )
        assert box.to_pixel_box(dpi=72, padding=0) is None


_SCOPE = AccessScope.system_default()


class TestRenderPage:
    async def test_returns_the_page_with_the_passage_boxed(self, tmp_path):
        tools = _service_with_file(tmp_path)
        image = await tools.images.render_page(anchor_uri(PREAVIS_REF), scope=_SCOPE)
        assert image.data_uri.startswith("data:image/webp;base64,")
        assert base64.b64decode(image.data_uri.split(",", 1)[1]) == image.png
        assert image.page == 1
        assert image.highlight is not None

    async def test_shrinks_until_it_fits_the_byte_budget(self, tmp_path):
        raster = FakeRasterizer()
        tools = _service_with_file(
            tmp_path,
            config=NavigationConfig(image_page_max_bytes=10, image_dpi=150, image_min_dpi=40),
            rasterizer=raster,
        )
        image = await tools.images.render_page(
            anchor_uri(PREAVIS_REF), scope=_SCOPE, max_width=1600
        )
        # Unsatisfiable budget: it descends to the floor and stops there
        # rather than looping, and reports the dpi it settled on.
        assert image.dpi == 40
        assert [dpi for _, dpi in raster.renders] == [150, 75, 40]

    async def test_unknown_ref(self, tmp_path):
        tools = _service_with_file(tmp_path)
        with pytest.raises(RefNotFoundError):
            await tools.images.render_page(anchor_uri("#/texts/999"), scope=_SCOPE)

    async def test_a_document_without_a_file_is_refused(self):
        tools = make_document_tools()  # storage_path is empty
        with pytest.raises(InvalidArgumentError, match="no stored file"):
            await tools.images.render_page(anchor_uri(PREAVIS_REF), scope=_SCOPE)


class TestAppsSurface:
    async def test_the_tool_points_at_the_template(self, tmp_path):
        async with _client(_service_with_file(tmp_path)) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
        assert tools["show_citation"].meta["ui"] == {
            "resourceUri": CITATION_APP_URI,
            "visibility": ["model"],
        }
        # The four text tools stay untouched by the extension.
        assert tools["read_element"].meta is None

    async def test_the_template_is_served_as_an_app_resource(self, tmp_path):
        async with _client(_service_with_file(tmp_path)) as client:
            read = await client.read_resource(CITATION_APP_URI)
        assert read.contents[0].mime_type == APP_MIME_TYPE
        assert read.contents[0].text == CITATION_APP_HTML

    async def test_the_server_advertises_the_extension(self, tmp_path):
        async with _client(_service_with_file(tmp_path)) as client:
            assert EXTENSION_ID in (client.server_capabilities.extensions or {})

    async def test_the_citation_card_is_off_by_default(self, tmp_path):
        """Offered to a model, it was called on its own before every sources
        card, which already shows each cited passage on its page."""
        tools = _service_with_file(tmp_path)
        server = build_mcp_server(lambda: tools, surface=McpSurface(version="test", apps=True))
        async with Client(server) as client:
            listed = {t.name for t in (await client.list_tools()).tools}
            resources = {str(r.uri) for r in (await client.list_resources()).resources}
        assert {"show_sources", "get_source_page"} <= listed
        assert not {"show_citation", "get_citation_image"} & listed
        assert CITATION_APP_URI not in resources

    async def test_disabled_apps_leave_the_text_surface_alone(self, tmp_path):
        async with _client(_service_with_file(tmp_path), apps=False) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            assert "show_citation" not in tools
            assert not (client.server_capabilities.extensions or {})


class TestGracefulDegradation:
    """SEP-2133: a UI-enabled tool must stay useful without the UI."""

    async def test_a_host_without_apps_gets_the_citation_and_no_image(self, tmp_path):
        raster = FakeRasterizer()
        async with _client(
            _service_with_file(tmp_path, rasterizer=raster), negotiates=False
        ) as client:
            result = await client.call_tool("show_citation", {"uri": anchor_uri(PREAVIS_REF)})
        view = result.structured_content
        assert view["quote"]
        # The card fetches its own page raster: the model's call renders nothing.
        assert raster.renders == []

    async def test_a_span_anchor_shows_the_whole_passage(self, tmp_path):
        # The card's reason to exist is the passage, not the block boundary it
        # happens to fall in. A span anchor is shown like any other.
        async with _client(_service_with_file(tmp_path), negotiates=False) as client:
            result = await client.call_tool(
                "show_citation", {"uri": anchor_uri("#/texts/2..#/texts/3")}
            )
        view = result.structured_content
        assert view["label"] == "span"
        assert "Chaque partie" in view["quote"] and "Préavis" in view["quote"]
        assert view["page"] == 1

    async def test_the_payload_carries_the_provenance_the_viewer_shows(self, tmp_path):
        # The anchor already encodes document and parse; unpacking them means
        # the viewer never has to parse a `dstudio://` uri to say where a
        # passage came from — and a text-only host reads the same provenance.
        async with _client(_service_with_file(tmp_path), negotiates=False) as client:
            result = await client.call_tool("show_citation", {"uri": anchor_uri(PREAVIS_REF)})
        view = result.structured_content
        assert view["document_id"] == "doc-1"
        assert view["version_id"] == "an-1"
        assert view["label"]
        assert view["quote_hash"].startswith("sha256:")

    async def test_the_quote_is_priced_with_the_estimator_the_rest_of_the_surface_uses(
        self, tmp_path
    ):
        # One estimator across the surface: a card's figure has to be
        # comparable with the `est_tokens` an outline entry advertises,
        # otherwise the two numbers quietly mean different things.
        from domain.navigation import estimate_tokens

        async with _client(_service_with_file(tmp_path), negotiates=False) as client:
            result = await client.call_tool("show_citation", {"uri": anchor_uri(PREAVIS_REF)})
        view = result.structured_content
        assert view["est_tokens"] == estimate_tokens(view["quote"])

    async def test_a_failed_image_fetch_is_an_error_the_view_can_show(self, tmp_path):
        class BrokenRasterizer(FakeRasterizer):
            def render_page(self, storage_path, *, page, dpi):
                raise OSError("poppler is not installed")

        tools = _service_with_file(tmp_path, rasterizer=BrokenRasterizer())
        async with _client(tools, negotiates=True) as client:
            result = await client.call_tool("get_citation_image", {"uri": anchor_uri(PREAVIS_REF)})
        # The view keeps its text card and shows why the picture is missing.
        assert result.is_error is True

    async def test_the_view_is_served_even_when_the_session_never_negotiated_apps(self, tmp_path):
        # Capability negotiation cannot gate this. It is connection-scoped, so
        # it reads the same for a model call and an app call; and over the
        # HTTP transport this server mounts (`stateless_http=True`) the SDK
        # builds a connection per request with `client_capabilities=None`, so
        # it reads no for everyone. The view got its own refusal back:
        #   "get_citation_image serves the citation viewer and answers with
        #    binary data. Call show_citation instead"
        # `visibility: ["app"]` is what keeps this away from the model.
        async with _client(_service_with_file(tmp_path), negotiates=False) as client:
            result = await client.call_tool("get_citation_image", {"uri": anchor_uri(PREAVIS_REF)})
        assert result.is_error is False
        assert result.structured_content["data_uri"].startswith("data:image/")

    async def test_the_payload_says_what_to_do_when_no_card_appears(self, tmp_path):
        # Two live runs on a host without MCP Apps ended the same way: a null
        # page_image, nothing saying why, and the model reaching for the
        # app-only raster. The link that already works is on the payload; this
        # is what points at it.
        async with _client(_service_with_file(tmp_path), negotiates=False) as client:
            result = await client.call_tool("show_citation", {"uri": anchor_uri(PREAVIS_REF)})
        view = result.structured_content
        assert view["deep_link"]
        assert "deep_link" in view["next_step"]
        assert "get_citation_image" in view["next_step"]

    async def test_without_a_studio_url_no_link_is_offered(self, tmp_path):
        tools = _service_with_file(tmp_path, config=NavigationConfig())
        async with _client(tools, negotiates=False) as client:
            result = await client.call_tool("show_citation", {"uri": anchor_uri(PREAVIS_REF)})
        view = result.structured_content
        assert view["deep_link"] is None
        assert "deep_link" not in view["next_step"]

    async def test_a_malformed_anchor_is_still_a_tool_error(self, tmp_path):
        async with _client(_service_with_file(tmp_path)) as client:
            result = await client.call_tool("show_citation", {"uri": "nope"})
        assert result.is_error is True
        assert "dstudio://doc/" in result.content[0].text


def _stylesheet() -> str:
    """Just the <style> block — assertions about CSS should not read the JS."""
    start = CITATION_APP_HTML.index("<style>")
    return CITATION_APP_HTML[start : CITATION_APP_HTML.index("</style>", start)]


class TestTemplate:
    def test_is_a_self_contained_html5_document(self):
        assert CITATION_APP_HTML.lstrip().startswith("<!doctype html>")
        assert "</html>" in CITATION_APP_HTML

    def test_the_view_fetches_its_own_page_raster(self):
        # The raster never travels through the model.
        assert 'name: "get_citation_image"' in CITATION_APP_HTML
        assert "page_image" not in CITATION_APP_HTML

    def test_loads_nothing_from_the_network(self):
        # The default MCP Apps CSP is `connect-src 'none'` with `img-src 'self'
        # data:`; anything remote would silently fail to load, so the template
        # must not reference it in the first place.
        for marker in ("http://", "https://", "<link", "<script src"):
            assert marker not in CITATION_APP_HTML, marker

    def test_escapes_document_text_before_it_becomes_markup(self):
        assert "&amp;" in CITATION_APP_HTML and "&lt;" in CITATION_APP_HTML
        # Every interpolation of document-derived text goes through esc().
        for field in ("where", "L.exactText", 'view.page ?? "—"', "h"):
            assert f"esc({field})" in CITATION_APP_HTML, field

    def test_it_states_one_claim_and_shows_no_ids(self):
        """The proof (#363): the document's own text, at the place cited — and
        no element id, parse version or hash for a room to squint at."""
        assert "Exact text from the document" in CITATION_APP_HTML
        assert "Texte exact du document" in CITATION_APP_HTML
        for gone in ("Quote hash", "Parse version", "Copier l'ancre", "shortHash"):
            assert gone not in CITATION_APP_HTML, gone

    def test_a_long_passage_folds_and_a_table_never_does(self):
        assert "LONG_CHARS" in CITATION_APP_HTML
        assert "!asTitle && !stats.rows && stats.chars > LONG_CHARS" in CITATION_APP_HTML
        assert "Read more" in CITATION_APP_HTML
        assert "Lire la suite" in CITATION_APP_HTML

    def test_the_element_kind_is_said_in_the_reader_s_language(self):
        assert 'text: "paragraph"' in CITATION_APP_HTML
        assert 'text: "paragraphe"' in CITATION_APP_HTML
        assert 'table: "tableau"' in CITATION_APP_HTML
        assert "L.kinds[label]" in CITATION_APP_HTML

    def test_it_is_light_only(self):
        assert "color-scheme: light;" in CITATION_APP_HTML
        assert "prefers-color-scheme" not in CITATION_APP_HTML

    def test_the_quote_is_escaped_before_markdown_becomes_markup(self):
        # The quote is the one field that does *not* reach `esc` at the
        # interpolation site: it is rendered as markdown. The invariant is
        # unchanged, it just moves one call earlier — `renderMarkdown` escapes
        # the whole string before composing a single tag out of it, so every
        # branch below it works on text that can no longer carry markup.
        assert "renderMarkdown(view.quote)" in CITATION_APP_HTML
        assert 'const text = esc(String(raw ?? ""))' in CITATION_APP_HTML

    def test_copying_survives_a_host_that_grants_no_clipboard(self):
        # `navigator.clipboard?.writeText(...).then(...)` throws when the
        # clipboard is absent, so the button did nothing at all — silently.
        # Three layers now: the async API, execCommand, then selecting the
        # text so the reader can copy it themselves.
        assert "execCommand" in CITATION_APP_HTML
        assert "Clipboard blocked" in CITATION_APP_HTML

    def test_open_in_studio_is_offered_only_for_a_link_a_host_can_resolve(self):
        assert "isAbsolute(view.deep_link)" in CITATION_APP_HTML
        # And only a web link: the host opens what it is handed, so a
        # `javascript:` or custom-scheme link never gets the button.
        assert r"const isAbsolute = (url) => /^https?:\/\//i" in CITATION_APP_HTML

    def test_it_only_listens_to_its_host_frame(self):
        # Any other frame on the host page can post to this window; without
        # the check, a sibling app could render a forged citation here or
        # answer this view's own tool calls.
        assert "event.source !== window.parent" in CITATION_APP_HTML

    def test_numbers_are_coerced_before_they_reach_markup(self):
        # `num()` output is interpolated unescaped; it must only ever be digits.
        assert "Number.isFinite(number)" in CITATION_APP_HTML
        assert "Number(img.width)" in CITATION_APP_HTML

    def test_completes_the_handshake_before_calling_a_tool_back(self):
        # The spec's lifecycle is `ui/initialize` -> the host's result ->
        # `ui/notifications/initialized`. Sending only the notification is
        # enough to be *handed* a tool result and not enough to be allowed to
        # call one back — which is exactly how the page thumbnail went missing.
        assert '"ui/initialize"' in CITATION_APP_HTML
        assert "ui/notifications/initialized" in CITATION_APP_HTML
        assert '"2026-01-26"' in CITATION_APP_HTML
        # The image fetch waits for it.
        assert "await handshake()" in CITATION_APP_HTML

    def test_the_notification_is_sent_even_when_the_handshake_is_ignored(self):
        # A host that predates `ui/initialize` still gates the tool result on
        # the notification. Withholding it would trade a missing thumbnail for
        # a blank card.
        assert ".catch(() => false)" in CITATION_APP_HTML

    def test_a_thumbnail_that_cannot_be_fetched_says_so(self):
        # A grey rectangle that never fills in is a bug the reader has to
        # guess at.
        assert "failLocator" in CITATION_APP_HTML
        assert "Page preview unavailable" in CITATION_APP_HTML
        assert "Aperçu de la page indisponible" in CITATION_APP_HTML

    def test_answers_the_host_s_teardown_request(self):
        assert "ui/resource-teardown" in CITATION_APP_HTML

    def test_follows_the_host_s_theme_and_later_changes_to_it(self):
        # A sandboxed iframe cannot read the host's theme class, so it is
        # asked for — and re-applied when the host says it changed.
        assert "ui/notifications/host-context-changed" in CITATION_APP_HTML
        assert 'setAttribute("data-theme"' in CITATION_APP_HTML

    def test_asks_the_host_to_size_the_frame_to_the_content(self):
        # The host owns the iframe's box, so a citation carrying a page image
        # and a long table only gets the room it needs if the app asks for it.
        assert "ui/notifications/size-changed" in CITATION_APP_HTML
        assert "ResizeObserver" in CITATION_APP_HTML

    def test_the_frame_is_never_sized_in_viewport_units(self):
        # `100vw` counts the scrollbar gutter, `clientWidth` does not. A card
        # told to be exactly as wide as its frame in `vw` ends up a scrollbar
        # wider than it — cropped down the side by the very code meant to make
        # it fit. The spec's own snippet says `100vw`; this does not. (The
        # prose above that function names the unit, so the assertion is on the
        # value the code assigns, not on the file.)
        assert '"100vw"' not in CITATION_APP_HTML
        assert '"100vh"' not in CITATION_APP_HTML
        assert 'root.width = "100%"' in CITATION_APP_HTML

    def test_no_row_of_the_card_can_size_the_card(self):
        # The bug this pins: `.body` was `display: grid` with no
        # `grid-template-columns`, so its single implicit column was `auto` —
        # `minmax(min-content, max-content)` — and an `auto` *minimum* has no
        # floor. Its base size is the largest min-content contribution among
        # the items, and it may exceed the grid's own content box. `.anchor` is
        # `white-space: nowrap`, so its min-content is the whole unbroken
        # `dstudio://` URI: 722px, measured. Every row of the body was laid out
        # at 722px inside a 700px card and clipped by `.card`'s
        # `overflow: hidden` — every line, at the same place, mid-word.
        body = re.search(r"\.body \{[^}]*\}", _stylesheet(), re.S)
        assert body is not None
        assert "grid-template-columns: minmax(0, 1fr)" in body.group(0)

    def test_scales_the_card_down_rather_than_letting_it_be_cut(self):
        # The frame's width is the host's and it does not negotiate. `.card`
        # is an `overflow: hidden` box, so anything its grid cannot fit is cut
        # off inside it, mid-word, with no scrollbar — and invisible to a check
        # on the document's width, because the document never overflowed.
        # `scrollWidth` still reports content clipped that way, so the shortfall
        # is measurable and the card is scaled by exactly it.
        assert "fitToFrame" in CITATION_APP_HTML
        assert "scrollWidth" in CITATION_APP_HTML
        assert "MIN_ZOOM" in CITATION_APP_HTML

    def test_the_fit_cannot_answer_its_own_resize_notification(self):
        # Re-fitting is driven by the ResizeObserver, and the fit resizes what
        # that observer watches. Without the cache this is a loop.
        assert "fittedFor" in CITATION_APP_HTML
        assert "fitToFrame(false)" in CITATION_APP_HTML
        assert "fitToFrame(true)" in CITATION_APP_HTML

    def test_says_what_it_measured_when_a_card_still_does_not_fit(self):
        # If a card comes back clipped anyway, these two numbers separate "the
        # content was too wide" from "the frame was".
        assert "fitNote" in CITATION_APP_HTML
        assert "frame ${available} · content ${needed}" in CITATION_APP_HTML

    def test_never_asks_for_more_width_than_the_host_offered(self):
        # A host that honours the reported width sets the frame from it.
        assert "ceiling" in CITATION_APP_HTML
        assert "Math.min(document.documentElement.clientWidth, ceiling)" in CITATION_APP_HTML

    def test_no_image_is_sized_against_the_viewport(self):
        # A `vh` size in the stylesheet plus a resize request is a feedback
        # loop: the frame grows, so the image grows, so the frame is asked to
        # grow again. The rail's thumbnail is sized by its column instead.
        #
        # The scripted `100vh` is exempt and deliberate: it is the spec's own
        # prescription for a host that declares a *fixed* height, where the
        # frame's box is the host's and cannot be grown by asking. The report
        # is measured on <main>, never on documentElement, so it stays out of
        # the loop either way.
        import re

        assert not re.search(r"\d+vh\b", _stylesheet())
        assert ".rail" in CITATION_APP_HTML

    def test_the_frame_is_sized_the_way_the_host_asked_for_it(self):
        # `containerDimensions` is how a host says "you get exactly 400px" or
        # "you may grow to 600". Applying neither is how the card ends up laid
        # out at a width the host then cuts off.
        assert "containerDimensions" in CITATION_APP_HTML
        assert "maxWidth" in CITATION_APP_HTML
        # And the card's own breakpoints follow the card, not the window: a
        # viewport media query inside a 400px iframe answers the wrong
        # question.
        assert "container-type: inline-size" in CITATION_APP_HTML
        assert "@container" in CITATION_APP_HTML

    def test_the_page_can_be_opened_full_size(self):
        # The rail answers "where on the page"; at 128 px it cannot answer
        # "what is around it", which is the other half of showing a reader
        # where a quote comes from.
        assert "openLens" in CITATION_APP_HTML
        assert "LENS_WIDTH" in CITATION_APP_HTML
        assert 'name: "get_citation_image"' in CITATION_APP_HTML

    def test_fullscreen_is_requested_never_assumed(self):
        # `ui/request-display-mode` is the host's to grant. A host that refuses
        # still gets the overlay, filling the inline frame — nothing in the
        # expanded view depends on the answer.
        assert "ui/request-display-mode" in CITATION_APP_HTML
        assert ".catch(() => {})" in CITATION_APP_HTML

    def test_the_expanded_page_can_be_dismissed_every_ordinary_way(self):
        assert "closeLens" in CITATION_APP_HTML
        assert '"Escape"' in CITATION_APP_HTML
        assert "aria-modal" in CITATION_APP_HTML

    def test_a_new_citation_does_not_inherit_the_last_one_s_page(self):
        # The rasters are cached per citation; kept across one, the previous
        # document's page would sit behind this one's marker.
        assert "thumbnail = null" in CITATION_APP_HTML
        assert "enlarged = null" in CITATION_APP_HTML

    def test_the_rail_says_where_the_page_sits_in_the_document(self):
        # A citation on page 12 of 13 is near the end, and that is worth a
        # glance — the pager and its track carry it.
        assert 'id="pager"' in CITATION_APP_HTML
        assert 'id="track"' in CITATION_APP_HTML
        assert "page_count" in CITATION_APP_HTML

    def test_a_long_passage_is_not_set_as_a_title(self):
        # A heading is the card's title; four hundred characters set at 25px
        # would be shouting.
        assert "TITLE_CHARS" in CITATION_APP_HTML
        assert "as-title" in CITATION_APP_HTML

    def test_renders_a_pipe_table_rather_than_a_wall_of_pipes(self):
        # A table element's text arrives as GFM markup; the viewer builds a
        # real table out of it, wrapped in the same scroll container the
        # Studio markdown viewer uses.
        assert '<div class="md-table">' in CITATION_APP_HTML
        assert "isDelimiter" in CITATION_APP_HTML

    def test_it_reads_as_one_unfolded_source_of_the_sources_card(self):
        """Design A: citation 1 — its pin, kind and page, the server's word,
        its section, its words under Ask's first pen, and the page as a
        window onto the passage with its number in the margin."""
        for marker in (
            "--pen: #ffe14d;",
            "--pen-ink: #7a5a00;",
            '<span class="pin" aria-hidden="true">1</span>',
            '<span class="pageno">${esc(where)} · page ${esc(view.page ?? "—")}</span>',
            '<span class="pen">${inline(paragraph.join(" "))}</span>',
            '<aside class="rail" id="rail" aria-hidden="true"></aside>',
            '<span class="tag" style="top: ${top.toFixed(1)}px">1</span>',
            "mix-blend-mode: multiply",
            "-webkit-mask-image",
            "@media (prefers-reduced-motion: reduce)",
        ):
            assert marker in CITATION_APP_HTML, marker
        # The pen is the stylesheet's, never the result's.
        assert "ELEMENT_COLORS" not in CITATION_APP_HTML
        assert 'style="background:${' not in CITATION_APP_HTML

    def test_the_window_is_fetched_at_the_width_it_is_drawn(self):
        assert "arguments: { uri: view.uri, max_width: WINDOW_WIDTH }" in CITATION_APP_HTML
        assert "placeWindow()" in CITATION_APP_HTML
        # Offsets, not client rects: `main` may carry the fit zoom.
        assert "sheet.offsetTop - rail.offsetTop" in CITATION_APP_HTML


@pytest.mark.parametrize("html", [CITATION_APP_HTML, SOURCES_APP_HTML], ids=["citation", "sources"])
class TestLocale:
    """Audit 03, item 3.1.3: the cards speak English unless the reader's
    browser asks for French."""

    def test_english_is_the_default(self, html):
        assert '<html lang="en">' in html
        assert 'lang="fr"' not in html
        assert "Waiting for" in html

    def test_a_french_browser_gets_the_french_table(self, html):
        assert "const MESSAGES = {" in html
        assert "    en: {" in html and "    fr: {" in html
        assert 'String(navigator.language || "").toLowerCase().startsWith("fr")' in html
        assert "const L = MESSAGES[LOCALE];" in html
        assert "document.documentElement.lang = LOCALE;" in html

    def test_both_tables_carry_the_same_keys(self, html):
        start = html.index("const MESSAGES = {")
        table = html[start : html.index("\n  };\n", start)]
        en = table[table.index("    en: {") : table.index("    fr: {")]
        fr = table[table.index("    fr: {") :]
        keys = re.compile(r"^ {6,8}(\w+):", re.MULTILINE)
        assert set(keys.findall(en)) == set(keys.findall(fr))


@pytest.mark.parametrize("html", [CITATION_APP_HTML, SOURCES_APP_HTML], ids=["citation", "sources"])
class TestHostContract:
    """What SEP-1865 asks of both views — a strict host enforces each."""

    def test_the_handshake_names_the_app(self, html):
        assert "appInfo: {" in html
        assert "clientInfo" not in html

    def test_every_display_mode_it_requests_is_declared(self, html):
        declared = re.search(r"availableDisplayModes: \[([^\]]*)\]", html).group(1)
        requested = set(re.findall(r'"ui/request-display-mode", \{ mode: "(\w+)" \}', html))
        # The sources card stays inline and asks for nothing; whatever a card
        # does ask for, it declared first.
        assert '"inline"' in declared
        assert all(f'"{mode}"' in declared for mode in requested)

    def test_a_failed_or_cancelled_call_does_not_leave_it_waiting(self, html):
        assert 'data?.method === "ui/notifications/tool-result" && data.params?.isError' in html
        assert "ui/notifications/tool-cancelled" in html


def test_a_requested_width_is_held_between_the_bounds():
    from mcp_adapter.page_image import MAX_IMAGE_WIDTH, MIN_IMAGE_WIDTH, clamp_image_width

    assert clamp_image_width(10) == MIN_IMAGE_WIDTH
    assert clamp_image_width(500) == 500
    assert clamp_image_width(10_000) == MAX_IMAGE_WIDTH
