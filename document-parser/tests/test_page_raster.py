"""Tests for the `PdfPageRasterizer` adapter — page rendering by path (#398)."""

from __future__ import annotations

import io
from unittest.mock import MagicMock, patch

import pypdfium2 as pdfium
import pytest
from pdf2image.exceptions import PDFInfoNotInstalledError
from PIL import Image

from infra.page_raster import PdfPageRasterizer
from infra.pdfium_lock import pdfium_lock
from tests.test_document_service import pdf_with_pages

_CONVERT = "infra.page_raster.convert_from_path"


def _image(payload: bytes = b"PNG") -> MagicMock:
    image = MagicMock()
    image.save = MagicMock(side_effect=lambda buf, format: buf.write(payload))
    return image


class TestRenderPage:
    def test_opens_the_pdf_by_path_and_renders_one_page(self, tmp_path):
        pdf = tmp_path / "doc.pdf"
        pdf.write_bytes(b"%PDF-fake")

        with patch(_CONVERT, return_value=[_image(b"PNG-DATA")]) as convert:
            png = PdfPageRasterizer().render_page(str(pdf), page=2, dpi=110)

        assert png == b"PNG-DATA"
        convert.assert_called_once_with(str(pdf), first_page=2, last_page=2, dpi=110)

    def test_raises_value_error_when_the_page_is_missing(self, tmp_path):
        pdf = tmp_path / "doc.pdf"
        pdf.write_bytes(b"%PDF-fake")

        with (
            patch(_CONVERT, return_value=[]),
            pytest.raises(ValueError, match="Page 9 not found"),
        ):
            PdfPageRasterizer().render_page(str(pdf), page=9, dpi=72)

    def test_raises_file_not_found_without_calling_poppler(self, tmp_path):
        with (
            patch(_CONVERT) as convert,
            pytest.raises(FileNotFoundError),
        ):
            PdfPageRasterizer().render_page(str(tmp_path / "gone.pdf"), page=1, dpi=72)

        convert.assert_not_called()


class TestPdfiumFallback:
    def test_falls_back_to_pdfium_when_poppler_is_not_installed(self, tmp_path):
        pdf = tmp_path / "doc.pdf"
        pdf.write_bytes(pdf_with_pages((612, 792), (842, 595)))

        with patch(_CONVERT, side_effect=PDFInfoNotInstalledError("poppler missing")):
            png = PdfPageRasterizer().render_page(str(pdf), page=2, dpi=72)

        assert png.startswith(b"\x89PNG\r\n\x1a\n")
        with Image.open(io.BytesIO(png)) as image:
            assert image.format == "PNG"
            assert abs(image.width - 842) <= 1
            assert abs(image.height - 595) <= 1

    def test_supports_webp_and_dpi_scaling_on_fallback(self, tmp_path):
        pdf = tmp_path / "doc.pdf"
        pdf.write_bytes(pdf_with_pages((612, 792)))

        with patch(_CONVERT, side_effect=PDFInfoNotInstalledError("poppler missing")):
            webp = PdfPageRasterizer().render_page(str(pdf), page=1, dpi=144, fmt="WEBP")

        assert webp[:4] == b"RIFF"
        assert webp[8:12] == b"WEBP"
        with Image.open(io.BytesIO(webp)) as image:
            assert image.format == "WEBP"
            assert abs(image.width - 612 * 2) <= 2
            assert abs(image.height - 792 * 2) <= 2

    @pytest.mark.parametrize("page", [0, 2])
    def test_raises_value_error_for_out_of_range_page_on_fallback(self, tmp_path, page):
        pdf = tmp_path / "doc.pdf"
        pdf.write_bytes(pdf_with_pages((612, 792)))

        with (
            patch(_CONVERT, side_effect=PDFInfoNotInstalledError("poppler missing")),
            pytest.raises(ValueError, match=f"Page {page} not found"),
        ):
            PdfPageRasterizer().render_page(str(pdf), page=page, dpi=72)

    def test_holds_the_shared_lock_on_fallback(self, tmp_path):
        pdf = tmp_path / "doc.pdf"
        pdf.write_bytes(pdf_with_pages((612, 792)))
        held: list[bool] = []
        real_document = pdfium.PdfDocument

        def opened(path):
            held.append(pdfium_lock.locked())
            return real_document(path)

        with (
            patch(_CONVERT, side_effect=PDFInfoNotInstalledError("poppler missing")),
            patch("infra.page_raster.pdfium.PdfDocument", side_effect=opened),
        ):
            PdfPageRasterizer().render_page(str(pdf), page=1, dpi=72)

        assert held == [True]
