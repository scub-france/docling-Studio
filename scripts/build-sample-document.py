#!/usr/bin/env python3
"""Rebuild the sample document shipped in `document-parser/samples/tetra` (#458).

Sends a PDF to a running Docling Studio, waits for its analysis, and writes the
four files the application ships: the PDF, the Docling document of its analysis
(gzipped JSON), a thumbnail of the first page and the manifest describing them.

Run it when the analysis format changes, or to ship another paper:

    document-parser/.venv/bin/python scripts/build-sample-document.py \\
        --pdf ~/Downloads/paper.pdf \\
        --filename tetra-leech-lattice-2.7-bits.pdf \\
        --title "Tetra: Serving Leech-Lattice Quantized LLMs at 2.7 Bits per Parameter"

Needs `httpx` (in the backend environment), and poppler's `pdftoppm` and
`cwebp` on the PATH for the thumbnail. The document it creates on the server
is deleted at the end.
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

TARGET = Path(__file__).resolve().parent.parent / "document-parser" / "samples" / "tetra"
POLL_SECONDS = 3
TIMEOUT_SECONDS = 1800


def analyse(client: httpx.Client, pdf: Path, filename: str) -> tuple[str, dict]:
    """Upload `pdf`, run its analysis, and return the document id with the
    Docling document the analysis produced."""
    with pdf.open("rb") as stream:
        uploaded = client.post(
            "/api/documents/upload", files={"file": (filename, stream, "application/pdf")}
        )
    uploaded.raise_for_status()
    document_id = uploaded.json()["id"]

    started = client.post("/api/analyses", json={"documentId": document_id})
    started.raise_for_status()
    analysis_id = started.json()["id"]

    deadline = time.monotonic() + TIMEOUT_SECONDS
    while True:
        analysis = client.get(f"/api/analyses/{analysis_id}").json()
        if analysis["status"] == "COMPLETED":
            break
        if analysis["status"] == "FAILED":
            sys.exit(f"The analysis failed: {analysis.get('errorMessage')}")
        if time.monotonic() > deadline:
            sys.exit("The analysis did not finish in time")
        time.sleep(POLL_SECONDS)

    exported = client.get(
        f"/api/documents/{document_id}/export",
        params={"format": "json", "analysisId": analysis_id},
    )
    exported.raise_for_status()
    return document_id, exported.json()


def write_analysis(document: dict, filename: str) -> None:
    # The server names the document after the file it stored, a random id.
    document["name"] = Path(filename).stem
    if document.get("origin"):
        document["origin"]["filename"] = filename
    raw = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode()
    with (
        (TARGET / "analysis.json.gz").open("wb") as out,
        # A fixed mtime and no name: the same analysis gives the same bytes.
        gzip.GzipFile(fileobj=out, mode="wb", mtime=0, filename="") as archive,
    ):
        archive.write(raw)


def write_thumbnail(pdf: Path) -> None:
    with tempfile.TemporaryDirectory() as work:
        prefix = Path(work) / "page"
        subprocess.run(
            ["pdftoppm", "-f", "1", "-l", "1", "-r", "60", "-singlefile", "-png", pdf, prefix],
            check=True,
        )
        subprocess.run(
            ["cwebp", "-quiet", "-q", "80", f"{prefix}.png", "-o", TARGET / "thumbnail.webp"],
            check=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, required=True, help="The PDF to ship")
    parser.add_argument("--filename", required=True, help="The name the document gets")
    parser.add_argument("--title", required=True, help="The title shown on the sample card")
    parser.add_argument("--base-url", default="http://localhost:8000", help="A running backend")
    args = parser.parse_args()

    for tool in ("pdftoppm", "cwebp"):
        if shutil.which(tool) is None:
            sys.exit(f"{tool} is not on the PATH")

    TARGET.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=args.base_url, timeout=120) as client:
        document_id, document = analyse(client, args.pdf, args.filename)
        client.delete(f"/api/documents/{document_id}")

    if any(page.get("image") for page in document["pages"].values()):
        sys.exit("The analysis embeds page images: run it without them")

    write_analysis(document, args.filename)
    shutil.copyfile(args.pdf, TARGET / "document.pdf")
    write_thumbnail(args.pdf)
    manifest = {
        "filename": args.filename,
        "title": args.title,
        "pageCount": len(document["pages"]),
        "tableCount": len(document["tables"]),
        "pictureCount": len(document["pictures"]),
    }
    (TARGET / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Sample written to {TARGET}: {manifest}")


if __name__ == "__main__":
    main()
