"""PDF page rasterisation — the `PageRasterizer` port's adapter.

Everything poppler and PIL know how to do, and nothing about why. The dpi
ladder, the byte budget and the bounding-box arithmetic that drive this live
in the services and domain layers; here a page is rendered at the dpi and in
the format it is asked for, and a PNG is cropped to the box it is given.

Reads the file itself so no caller above `infra/` has to touch the
filesystem — the service passes a `storage_path` from the `Document` entity
and gets bytes back.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import TYPE_CHECKING

import pypdfium2 as pdfium
from pdf2image import convert_from_path
from pdf2image.exceptions import PDFInfoNotInstalledError

from domain.navigation import RasterCrop
from infra.pdfium_lock import pdfium_lock

if TYPE_CHECKING:
    from PIL import Image


def _render_with_pdfium(storage_path: str, *, page: int, dpi: int) -> list[Image.Image]:
    """Fallback single-page rasterizer via pypdfium2 when Poppler CLI is absent."""
    with pdfium_lock:
        doc = pdfium.PdfDocument(storage_path)
        try:
            if page < 1 or page > len(doc):
                raise ValueError(f"Page {page} not found in {storage_path}")
            pdf_page = doc[page - 1]
            try:
                bitmap = pdf_page.render(scale=dpi / 72.0)
                return [bitmap.to_pil()]
            finally:
                pdf_page.close()
        finally:
            doc.close()


class PdfPageRasterizer:
    """Stateless adapter for the `PageRasterizer` port."""

    def render_page(self, storage_path: str, *, page: int, dpi: int, fmt: str = "PNG") -> bytes:
        # Poppler opens the file by path and renders only the requested
        # page: the PDF is never read whole into memory (#398).
        if not Path(storage_path).is_file():
            raise FileNotFoundError(storage_path)
        try:
            images = convert_from_path(storage_path, first_page=page, last_page=page, dpi=dpi)
        except PDFInfoNotInstalledError:
            images = _render_with_pdfium(storage_path, page=page, dpi=dpi)
        if not images:
            raise ValueError(f"Page {page} not found in {storage_path}")
        buffer = io.BytesIO()
        if fmt.upper() == "WEBP":
            # Lossless: a full page preview must match its PNG pixel for
            # pixel, at about half the bytes.
            images[0].save(buffer, format="WEBP", lossless=True)
        else:
            images[0].save(buffer, format="PNG")
        return buffer.getvalue()

    def crop(
        self,
        png: bytes,
        box: tuple[int, int, int, int],
        *,
        fmt: str = "PNG",
    ) -> RasterCrop:
        from PIL import Image

        image = Image.open(io.BytesIO(png))
        left, top, right, bottom = box
        # Clamp to the raster: a box computed from page points can fall off
        # the rendered image by a pixel or two, and a zero-or-negative crop
        # raises deep inside PIL rather than returning something useful.
        clamped = (
            max(0, min(left, image.width - 1)),
            max(0, min(top, image.height - 1)),
            min(max(right, min(left, image.width - 1) + 1), image.width),
            min(max(bottom, min(top, image.height - 1) + 1), image.height),
        )
        cropped = image.crop(clamped)
        buffer = io.BytesIO()
        if fmt.upper() == "WEBP":
            # Half the bytes of PNG on rendered text, and a third of them on a
            # scaled-down page — PNG is lossless per pixel, which is exactly
            # the wrong trade for an image nobody will pixel-peep.
            cropped.convert("RGB").save(buffer, format="WEBP", quality=78, method=6)
        else:
            cropped.save(buffer, format="PNG", optimize=True)
        return RasterCrop(png=buffer.getvalue(), width=cropped.width, height=cropped.height)
