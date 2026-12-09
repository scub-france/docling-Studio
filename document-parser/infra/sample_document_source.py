"""The sample document shipped beside the code — the `SampleDocumentSource` adapter.

One directory holds the PDF, the Docling document its analysis produced
(gzipped JSON), a thumbnail of the first page and a manifest describing them.
`scripts/build-sample-document.py` rebuilds it.
"""

from __future__ import annotations

import gzip
import json
from functools import cached_property
from pathlib import Path
from typing import BinaryIO

from domain.value_objects import SampleDescription

SAMPLE_DIRECTORY = Path(__file__).resolve().parent.parent / "samples" / "tetra"

_MANIFEST = "manifest.json"
_PDF = "document.pdf"
_ANALYSIS = "analysis.json.gz"
_THUMBNAIL = "thumbnail.webp"


class BundledSampleDocument:
    """Adapter for the `SampleDocumentSource` port, rooted at one directory."""

    def __init__(self, directory: Path = SAMPLE_DIRECTORY) -> None:
        self._directory = directory

    @cached_property
    def _description(self) -> SampleDescription:
        manifest = json.loads((self._directory / _MANIFEST).read_text(encoding="utf-8"))
        return SampleDescription(
            filename=manifest["filename"],
            title=manifest["title"],
            page_count=manifest["pageCount"],
            table_count=manifest["tableCount"],
            picture_count=manifest["pictureCount"],
        )

    def describe(self) -> SampleDescription:
        return self._description

    def open_pdf(self) -> BinaryIO:
        return (self._directory / _PDF).open("rb")

    def load_docling_document(self) -> dict:
        with gzip.open(self._directory / _ANALYSIS, "rt", encoding="utf-8") as stream:
            return json.load(stream)

    def read_thumbnail(self) -> bytes:
        return (self._directory / _THUMBNAIL).read_bytes()
