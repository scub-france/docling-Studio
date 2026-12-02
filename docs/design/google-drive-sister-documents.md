# Design: Google Drive Integration, Sister `.docling.json` Pairing & Zero-Copy Range Streaming

- **Feature Flag:** `integrations.google_drive` (`legacy_env_var="GOOGLE_DRIVE_ENABLED"`, `required_capability="google_drive"`, precondition `rag.pipeline == true`)
- **Status:** Implemented
- **Impacted layers:**
  - **Domain:** `domain/google_drive.py` · `domain/feature_flags.py` · `domain/ports.py`
  - **Persistence:** `persistence/database.py` · `persistence/drive_connection_repo.py` · `persistence/drive_document_link_repo.py`
  - **Infrastructure:** `infra/google_drive/` · `infra/secrets.py`
  - **Services & API:** `services/google_drive_service.py` · `api/google_drive.py` · `api/documents.py`
- **Audit dimensions touched:** Hexagonal Architecture · Security (Multi-Tenant Isolation & Token Sealing) · Performance (Zero-Copy Range Streaming) · Clean Code · Tests · Documentation

---

## 1. Overview & Goals

Docling Studio supports browsing a user's Google Drive folders, discovering PDFs that already have pre-computed `.docling.json` sister files alongside them, and opening those documents directly into the analysis/inspection workspace **without** re-running OCR/conversion or copying multi-megabyte PDFs onto local server storage:

1. **Multi-tenant, per-user OAuth 2.0 connections** (`DriveMode = Literal["disabled", "fake", "google"]`) isolated by `(Principal.org_id, Principal.user_id)`, with access and refresh tokens sealed at rest behind `domain.ports.SecretBox`.
2. **Sister `.docling.json` pairing** inside folder listings so pipelines that pre-convert PDFs in Drive (producing `report.docling.json` or `report.pdf.docling.json`) surface ready-to-open documents immediately, while hiding raw `.docling.json` artifacts from the PDF list.
3. **Zero-copy PDF streaming via RFC 9110 `Range` requests**, recording virtual `gdrive://<org_id>/<user_id>/<file_id>` storage URIs on `Document.storage_path` and proxying exact byte slices (`206 Partial Content`) from Google Drive on demand.
4. **Declarative OpenFeature gating** through `FLAG_CATALOG["integrations.google_drive"]`, gated on both `rag.pipeline == True` and runtime capability `"google_drive"` (`DRIVE_MODE != "disabled"` and credentials/secret box wired).

---

## 2. Hexagonal Architecture & Domain Model

```mermaid
flowchart LR
    API["FastAPI Routes (api/)"] --> SVC["GoogleDriveService (services/)"]
    SVC --> DOM["Pure Domain (domain/google_drive.py)"]
    SVC --> P_DRV["GoogleDriveClient Port"]
    SVC --> P_BOX["SecretBox Port"]
    SVC --> P_CONN["DriveConnectionRepository Port"]
    SVC --> P_LINK["DriveDocumentLinkRepository Port"]

    INFRA_DRV["Google / Fake Drive Adapter (infra/)"] -.->|"implements"| P_DRV
    INFRA_BOX["Fernet SecretBox (infra/)"] -.->|"implements"| P_BOX
    SQL_CONN["SQLite drive_connections (persistence/)"] -.->|"implements"| P_CONN
    SQL_LINK["SQLite drive_document_links (persistence/)"] -.->|"implements"| P_LINK
```

### 2.1 Pure Domain Primitives (`document-parser/domain/google_drive.py`)

`domain/google_drive.py` imports exclusively from the Python standard library (enforced by `tests/test_architecture.py`):

| Symbol | Kind | Responsibility |
|---|---|---|
| `DriveMode` | `Literal["disabled", "fake", "google"]` | Operator deployment mode for the Drive integration. |
| `GDRIVE_URI_PREFIX` | `"gdrive://"` | Scheme prefix stored in `Document.storage_path` for zero-copy Drive PDFs. |
| `build_gdrive_uri` / `parse_gdrive_uri` / `is_gdrive_uri` | Functions | Construct, validate, and decompose `gdrive://<org_id>/<user_id>/<file_id>`. |
| `sister_docling_candidates` / `is_docling_sister_filename` | Functions | Deterministic sister `.docling.json` naming and filtering rules. |
| `ByteRange` / `parse_http_range_header` | Value Object & Function | RFC 9110 single-range parser (`bytes=start-end`, `bytes=start-`, `bytes=-suffix`) returning clamped `(start, end)` or raising `InvalidByteRangeError` (416). |
| `DriveOAuthTokens` | `@dataclass(frozen=True)` | Plaintext token bundle returned transiently from OAuth exchange/refresh. |
| `DriveConnection` | `@dataclass(frozen=True)` | Per-`(org_id, user_id)` persisted connection carrying `sealed_access_token` and `sealed_refresh_token`. |
| `DriveRawEntry` | `@dataclass(frozen=True)` | Raw Drive entry (`id`, `name`, `mime_type`, `parent_id`, `size_bytes`, `modified_time`, `md5_checksum`). |
| `DriveSisterFile` / `DriveFolderItem` / `DrivePdfItem` / `DriveFolderListing` | `@dataclass(frozen=True)` | Folder tree listing projections with paired sister metadata and workspace open state (`opened_document_id`, `opened_analysis_id`). |
| `DriveByteSlice` | `@dataclass(frozen=True)` | Streamed PDF slice (`data`, `start`, `end`, `total_size`, `mime_type`, `filename`). |
| `DriveDocumentLink` | `@dataclass(frozen=True)` | Persistent association between `(org_id, user_id, drive_file_id)`, `sister_file_id` (`sister_md5`), and local `(document_id, analysis_id)`. |

### 2.2 Domain Exceptions & HTTP Mapping

| Exception | Base | `http_status` | Trigger Condition |
|---|---|---|---|
| `DriveError` | `Exception` | `400` | Generic Drive domain error. |
| `DriveOAuthError` | `DriveError` | `400` | Invalid/expired OAuth `state`, rejected authorization code, or revoked refresh token. |
| `DriveNotConnectedError` | `DriveError` | `401` | User has no stored `DriveConnection` (or token cannot be refreshed). |
| `DriveFileNotFoundError` | `DriveError` | `404` | Target Drive file or folder ID is missing or outside caller's Drive visibility. |
| `DriveSisterNotFoundError` | `DriveError` | `409` | Attempted zero-copy open on a Drive PDF lacking a paired `.docling.json` sister file. |
| `InvalidByteRangeError` | `DriveError` | `416` | Malformed, multi-range, zero-suffix, or out-of-bounds `Range` header (`start >= total_size`). |

### 2.3 Hexagonal Ports (`document-parser/domain/ports.py`)

All `Protocol` interfaces reside in `domain/ports.py`:

- **`SecretBox`**: `seal(plaintext: str) -> str` and `open(sealed: str) -> str` so services and persistence seal OAuth tokens without importing `cryptography` directly.
- **`GoogleDriveClient`**: OAuth URL building (`build_authorization_url`), PKCE/code exchange (`exchange_code`), token refresh (`refresh_access_token`), folder listing (`list_folder_entries`), single-entry metadata (`get_entry_metadata`), sister JSON loading (`read_json_object`), and byte-slice fetching (`read_byte_range`).
- **`DriveConnectionRepository`**: `get(org_id, user_id)`, `upsert(connection)`, `delete(org_id, user_id)`.
- **`DriveDocumentLinkRepository`**: `get(org_id, user_id, drive_file_id)`, `list_for_files(org_id, user_id, drive_file_ids)`, `find_by_document_id(document_id)`, `upsert(link)`, `delete_by_document_id(document_id)`.

---

## 3. Sister `.docling.json` Pairing & Zero-Copy Open Flow

### 3.1 Pairing Rules Within a Folder

When listing a folder (`folder_id`, defaulting to `"root"`):

1. Raw entries from `GoogleDriveClient.list_folder_entries` are partitioned into:
   - Child folders (`mime_type == "application/vnd.google-apps.folder"`).
   - Sister JSON candidates (`is_docling_sister_filename(entry.name) == True`, indexed by lowercase filename inside that folder).
   - PDF documents (`mime_type == "application/pdf"` or `.pdf` filename, excluding `.docling.json` files).
2. For each PDF `name` (e.g. `report.pdf`), `sister_docling_candidates(name)` yields ordered lookup candidates:
   1. `<stem>.docling.json` (e.g. `report.docling.json`) — primary convention.
   2. `<name>.docling.json` (e.g. `report.pdf.docling.json`) — secondary convention preserved by object-storage pipelines that append `.docling.json` to the full object key.
3. Matching is performed within the **same Drive folder** (case-insensitive lookup against the folder's sister index, preferring candidate 1 over candidate 2).
4. Existing `DriveDocumentLink` rows for the listed `drive_file_id`s are batch-fetched via `DriveDocumentLinkRepository.list_for_files` to populate `opened_document_id` and `opened_analysis_id` in O(1) queries.

### 3.2 Opening a Paired PDF Into the Workspace

1. Caller requests open on `drive_file_id`.
2. Service resolves PDF metadata and locates the paired sister `.docling.json` in `parent_id`. If absent, raises `DriveSisterNotFoundError` (`409 Conflict`).
3. If a `DriveDocumentLink` already exists for `(org_id, user_id, drive_file_id)` whose `sister_md5` matches the current sister file's `md5_checksum` (and linked `Document` / `AnalysisJob` still exist), the existing `(document_id, analysis_id)` is returned immediately without re-downloading the sister JSON.
4. Otherwise:
   - Fetch the sister JSON via `GoogleDriveClient.read_json_object(access_token, sister.id)`.
   - Deserialize into a `ConversionResult` via `DoclingDocumentImporter.deserialize(doc_dict)`.
   - Persist `Document` with `storage_path = build_gdrive_uri(org_id, user_id, drive_file_id)` (`gdrive://<org_id>/<user_id>/<file_id>`) and `lifecycle_state = DocumentLifecycleState.PARSED` — **zero PDF bytes are downloaded or written to disk**.
   - Persist a `COMPLETED` `AnalysisJob` via `AnalysisRepository.complete_and_select` and upsert `DriveDocumentLink`.

---

## 4. Zero-Copy RFC 9110 Byte-Range Streaming

```mermaid
sequenceDiagram
    participant Browser as PDF Viewer (pdf.js)
    participant API as FastAPI Document Stream
    participant Svc as GoogleDriveService
    participant Drive as GoogleDriveClient

    Browser->>API: GET /api/documents/{id}/file (Range: bytes=0-65535)
    API->>Svc: stream_pdf(principal, doc, range_header="bytes=0-65535")
    Svc->>Svc: parse_gdrive_uri(doc.storage_path)
    Svc->>Svc: parse_http_range_header("bytes=0-65535", total_size)
    Svc->>Drive: read_byte_range(access_token, file_id, start=0, end=65535)
    Drive-->>Svc: DriveByteSlice(data, start=0, end=65535, total_size)
    Svc-->>API: DriveByteSlice
    API-->>Browser: 206 Partial Content (Content-Range: bytes 0-65535/total_size)
```

### Range Semantics (`parse_http_range_header`)

- **No `Range` header (`None` or blank):** returns `None`; upstream fetches `[0, total_size - 1]` and responds `200 OK` with `Accept-Ranges: bytes` and `Content-Length: <total_size>`.
- **Explicit range (`bytes=start-end`):** validates `0 <= start <= end` and `start < total_size`, clamping `end` to `min(end, total_size - 1)`; responds `206 Partial Content` with `Content-Range: bytes <start>-<end>/<total_size>`.
- **Open-ended range (`bytes=start-`):** resolves to `(start, total_size - 1)`.
- **Suffix range (`bytes=-suffix_len`):** requires `suffix_len > 0`; resolves to `(max(0, total_size - suffix_len), total_size - 1)`.
- **Invalid / unsatisfiable (`InvalidByteRangeError` -> `416 Range Not Satisfiable`):** raised on non-`bytes` units, multi-range headers (`bytes=0-10, 20-30`), `end < start`, `suffix_len == 0`, `total_size <= 0`, or `start >= total_size`. HTTP layer includes `Content-Range: bytes */<total_size>`.

---

## 5. SQLite Persistence & Security Invariants

Defined in `document-parser/persistence/database.py`:

- **`drive_connections`**:
  - `PRIMARY KEY (org_id, user_id)` — strict tenant + user isolation; one user's OAuth grant is never shared across users or organizations.
  - `sealed_access_token TEXT NOT NULL` and `sealed_refresh_token TEXT` — encrypted via `SecretBox` before reaching SQLite; plaintext tokens never touch disk or logs.
  - `scopes_json TEXT NOT NULL DEFAULT '[]'`, `account_email`, `account_name`, `token_expires_at`, `created_at`, `updated_at` (auto-touched via `drive_connections_touch_updated_at` trigger).
- **`drive_document_links`**:
  - `PRIMARY KEY (org_id, user_id, drive_file_id)` with `idx_drive_document_links_document_id` index.
  - `document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE` and `analysis_id TEXT NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE` so deleting a workspace document or analysis automatically cleans up its Drive link row, while never mutating or deleting files in the user's Google Drive.

---

## 6. Backend API Surface Summary

All endpoints require an authenticated `Principal` and `integrations.google_drive` enabled for the caller's `FlagEvaluationContext`:

| Method & Path | Description | Success Status | Error Statuses |
|---|---|---|---|
| `GET /api/drive/connection` | Connection state (`connected`, `mode`, `accountEmail`, `accountName`, `scopes`, `updatedAt`). | `200 OK` | `401`, `403`, `404` (when flag disabled) |
| `POST /api/drive/oauth/authorize-url` | Mint sealed anti-CSRF OAuth `state` and return Google/Fake authorization URL. | `200 OK` | `400`, `401`, `404` |
| `POST /api/drive/oauth/exchange` | Validate optional `state`, exchange authorization `code`, seal tokens, upsert `DriveConnection`. | `200 OK` | `400` (`DriveOAuthError`), `401`, `404` |
| `POST /api/drive/connect-fake` | One-call local/E2E connection helper available only when `GOOGLE_DRIVE_MODE=fake`. | `200 OK` | `401`, `404` |
| `DELETE /api/drive/connection` | Remove caller's `(org_id, user_id)` `DriveConnection` row. | `204 No Content` | `401`, `404` |
| `GET /api/drive/nodes` | List child folders and PDFs in `folderId` with `hasDoclingSister`, `sisterFile`, and `openedDocumentId`. | `200 OK` | `401` (`DriveNotConnectedError`), `404` (`DriveFileNotFoundError`) |
| `POST /api/drive/files/{file_id}/open-analysis` | Import paired `.docling.json` sister and link zero-copy `gdrive://` `Document` + `AnalysisJob`. | `200 OK` | `401`, `404`, `409` (`DriveSisterNotFoundError`) |
| `GET /api/drive/files/{file_id}/content` | Proxy a Drive PDF byte slice with RFC 9110 `Range` support (`Accept-Ranges: bytes`). | `200 OK` / `206 Partial Content` | `401`, `404`, `416` (`InvalidByteRangeError`) |
| `GET /api/documents/{doc_id}/export?format=pdf` | Serve local PDF or stream caller-owned `gdrive://` byte slice (`206 Partial Content` for PDF.js). | `200 OK` / `206 Partial Content` | `401`, `404`, `416` (`InvalidByteRangeError`) |
