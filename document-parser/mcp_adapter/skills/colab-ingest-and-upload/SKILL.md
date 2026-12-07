---
name: colab-ingest-and-upload
description: Use when a user wants to install or run the docling-studio CLI to convert PDFs on Google Colab GPUs and upload both the source PDF and parsed .docling.json into Docling Studio so they become searchable via Docling Studio and its MCP server.
---

# Ingest Documents with Google Colab CLI and Upload to Docling Studio

Use the `docling-studio` CLI (`cli/`) to run Docling conversion on your own **Google Colab** runtime and push both the original PDF and validated `.docling.json` analysis directly into a Docling Studio instance (`POST /api/documents/upload` + `POST /api/analyses/import`), skipping server-side conversion compute while making the document immediately searchable via Docling Studio and its MCP server.

## 1. Prerequisites & Installation

1. **Google account with Colab access** (first `docling-studio configure colab`, `verify`, or `convert --provider colab` run automatically triggers browser Google OAuth2 via `google-colab-cli`, unless using Application Default Credentials with `--colab-auth adc`).
2. **A reachable Docling Studio instance** (`--studio-url`, e.g. `http://localhost:3000`) with `/api/health` healthy and JSON import enabled (`analysis.json_import` / `ANALYSIS_IMPORT_ENABLED=true`, enabled by default).
   - If the target Studio instance uses **OIDC authentication** (`AUTH_MODE=oidc` or `fake-oidc`), `docling-studio` automatically discovers `/api/auth/config`, opens the OIDC Authorization Code + PKCE (`S256`) login in your browser on first use, and caches tokens in `~/.config/docling-studio/tokens.json` (`0600`) with automatic refresh/re-auth. You can also run `docling-studio login` up front, pass `--studio-persona alice` in `fake-oidc` environments, or pass `--studio-token` (`DOCLING_STUDIO_STUDIO_TOKEN`).
3. **Install or run `docling-studio` CLI ephemerally with `uv` / `uvx`**:

```bash
# Option A: run directly without installing via uvx (from GitHub or local checkout):
uvx --from "git+https://github.com/scub-france/docling-Studio.git#subdirectory=cli" docling-studio --help
uvx --from ./cli docling-studio --help

# Option B: install persistently as a uv tool:
uv tool install ./cli
# or:
uv tool install "git+https://github.com/scub-france/docling-Studio.git#subdirectory=cli"
```

*(Any `docling-studio <subcommand>` below can be prefixed with `uvx --from "git+https://github.com/scub-france/docling-Studio.git#subdirectory=cli" ` if you prefer zero installation.)*

Optional: check your Colab compute-unit balance before starting a large batch:

```bash
uvx --from google-colab-cli==0.7.5 colab --auth=oauth2 usage
```

## 2. Configure & Verify Colab + Docling Studio

Run the guided wizard once to save defaults to `~/.config/docling-studio/settings.json`:

```bash
# Interactive setup:
docling-studio configure colab

# Or non-interactive setup:
docling-studio configure colab --no-input \
  --colab-gpu T4 \
  --colab-auth oauth2 \
  --workers 3 \
  --batch-pages 25 \
  --studio-url http://localhost:3000
```

Verify Colab authentication, runtime availability, and Studio `/api/health` reachability:

```bash
docling-studio login --studio-url http://localhost:3000
docling-studio verify colab --studio-url http://localhost:3000
docling-studio config show
# Optional: clear cached Studio OIDC tokens later:
docling-studio logout --studio-url http://localhost:3000
```

Precedence: CLI flags > `DOCLING_STUDIO_*` environment variables (for example `DOCLING_STUDIO_STUDIO_URL`, `DOCLING_STUDIO_STUDIO_TOKEN`, `DOCLING_STUDIO_STUDIO_PERSONA`, `DOCLING_STUDIO_COLAB__GPU=T4`, `DOCLING_STUDIO_COLAB__AUTH=oauth2`, `DOCLING_STUDIO_WORKERS=3`, `DOCLING_STUDIO_BATCH_PAGES=25`) > `.env` > `settings.json` (`DOCLING_STUDIO_CONFIG` overrides the JSON file path).

## 3. Convert with Google Colab and Auto-Upload to Studio

Convert a single PDF on a Colab GPU and automatically upload both the PDF and `.docling.json` into Docling Studio:

```bash
docling-studio convert /path/to/document.pdf \
  --provider colab \
  --colab-gpu T4 \
  --studio-url http://localhost:3000
```

For large PDFs (books, reports, multi-hundred-page specs), enable batched page ranges and parallel Colab runtimes:

```bash
docling-studio convert /path/to/large-document.pdf \
  --provider colab \
  --workers 4 \
  --batch-pages 25 \
  --colab-gpu T4 \
  --studio-url http://localhost:3000
```

Supported options:
- `--colab-gpu`: `T4`, `L4`, `G4`, `H100`, or `A100`.
- `--colab-auth`: `oauth2` (default) or `adc`.
- `--workers`: concurrent Colab worker sessions (scales hourly Colab compute-unit consumption accordingly).
- `--batch-pages`: page chunk size converted per step (`parts/`) before merging with `DoclingDocument.concatenate`.
- `--output-dir`: parent folder where the PDF and `<stem>.docling.json` are preserved locally (defaults to `~/Downloads/<document>-<run-id>/`).

What `convert` does end-to-end:
1. Allocates the requested Google Colab runtime, installs `docling`, and converts either the whole PDF or page batches.
2. Merges batches if needed and saves both the PDF and `<stem>.docling.json` locally.
3. Discovers `/api/auth/config`, authenticates automatically via OIDC PKCE (or cached token / `--studio-persona` / `--studio-token`) when Studio auth is enabled, and uploads the PDF via `POST /api/documents/upload`.
4. Imports the validated Docling JSON via `POST /api/analyses/import` (automatically retrying schema-version mismatches or expired `401` tokens) and cleans up the Colab runtime afterwards.

## 4. Zero-Compute Import of Already-Converted Files (`import`)

If you already have a PDF and its `<stem>.docling.json` (for example after a local save when Studio was temporarily offline), push them directly without starting a Colab runtime:

```bash
# Uses <pdf-stem>.docling.json next to the PDF if --json is omitted:
docling-studio import /path/to/document.pdf \
  --json /path/to/document.docling.json \
  --studio-url http://localhost:3000
```

## 5. Search & Inspect Uploaded Documents via MCP and Docling Studio

Once `convert` or `import` succeeds, the document is immediately stored with its imported analysis in Docling Studio. To search and cite it from this MCP server:

1. Call `find_documents(query="<title or topic>")` and confirm the imported document appears with a non-null `version_id` (required for structured navigation).
2. Call `get_outline(document_id=...)` to inspect headings and document structure.
3. Call `read_element(document_id=..., element_ref=...)` (resuming with `next_cursor` when truncated) to read sections, paragraphs, tables, or figures verbatim.
4. Call `verify_citation(document_id=..., quote=..., anchor_uri=...)` to ground exact spans before citing (or run the `chunkless_rag` prompt with `document` and `question`).

You can also inspect the imported document and parsed analysis directly in the Docling Studio web UI under `/docs`.

## Troubleshooting

- **HTTP 401 or stale OIDC session on upload/import**: Run `docling-studio logout --studio-url <URL>` and `docling-studio login --studio-url <URL>` (or pass `--no-browser` in a headless shell to print the PKCE login URL, `--studio-persona alice` against `fake-oidc`, or `--studio-token <JWT>`). Make sure the OIDC public client allows loopback `http://127.0.0.1:<port>/callback` redirects (set `--studio-callback-port <PORT>` if your IdP requires a fixed localhost port).
- **HTTP 403 (`Analysis JSON import is disabled`)**: Enable the `analysis.json_import` feature flag (or set `ANALYSIS_IMPORT_ENABLED=true` on the backend).
- **Studio unreachable during `convert`**: The local PDF and `<stem>.docling.json` remain under `--output-dir` (or `~/Downloads/<document>-<run-id>/`). Re-upload later with `docling-studio import`.
- **First Colab run is slow**: Fresh Colab runtimes install `docling` and fetch model weights on startup; GPU runtimes (`T4`, `L4`, `A100`) accelerate conversion significantly on multi-page PDFs.
- **Permission / compliance**: Colab runs under your own Google account; only send PDFs you are authorized to process in Google Colab.
