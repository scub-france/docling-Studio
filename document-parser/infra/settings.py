"""Centralized application settings — loaded from environment variables."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any

from domain.app_config import MAX_ITERATIONS_MAX as _MAX_ITERATIONS_MAX
from domain.app_config import MAX_ITERATIONS_MIN as _MAX_ITERATIONS_MIN
from domain.mcp_config import MAX_ROUNDS_MAX as _MCP_ROUNDS_MAX
from domain.mcp_config import MAX_ROUNDS_MIN as _MCP_ROUNDS_MIN
from domain.mcp_config import validate_resource_url

_DEFAULT_GOOGLE_DRIVE_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/drive.readonly",
    "openid",
    "email",
    "profile",
)


@dataclass(frozen=True)
class Settings:
    app_version: str = "dev"
    conversion_engine: str = "local"  # "local" or "remote"
    deployment_mode: str = "self-hosted"  # "self-hosted" or "huggingface"
    docling_serve_url: str = "http://localhost:5001"
    docling_serve_api_key: str | None = None
    conversion_timeout: int = 900
    document_timeout: float = 120.0  # Docling-level per-document timeout (seconds)
    lock_timeout: int = 300  # converter lock acquisition timeout (seconds)
    max_concurrent_analyses: int = 3
    default_table_mode: str = "accurate"  # "accurate" or "fast"
    max_page_count: int = 0  # 0 = unlimited (upload validation)
    max_file_size: int = 0  # 0 = unlimited (Docling-level, bytes)
    max_file_size_mb: int = 50  # upload limit in MB (0 = unlimited)
    rate_limit_rpm: int = 100  # requests per minute per IP (0 = disabled)
    batch_page_size: int = 0  # 0 = disabled, > 0 = pages per batch
    opensearch_url: str = ""  # empty = disabled
    embedding_url: str = ""  # empty = disabled (e.g. http://localhost:8001)
    neo4j_uri: str = ""  # empty = disabled (e.g. bolt://neo4j:7687)
    neo4j_user: str = "neo4j"
    # DEV DEFAULT — the dev compose stack uses "changeme" so `docker compose
    # up` works out of the box. The backend logs a loud warning at boot if
    # Neo4j is wired (NEO4J_URI set) AND the password is still the default,
    # so prod operators notice if they inherited it by accident. Real
    # deployments must override NEO4J_PASSWORD.
    neo4j_password: str = "changeme"
    # 0.6.1 (#279) — Fernet key sealing per-store connection passwords
    # in SQLite. Empty by default; the backend refuses to boot if any
    # store row has a non-NULL `connection_password_sealed` and this
    # key is missing. Generate with:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    store_secret_key: str = ""
    # Live reasoning via docling-agent — off by default (heavy deps, needs an
    # Ollama host reachable from the backend). Toggle REASONING_ENABLED=true +
    # point OLLAMA_HOST at a running instance (default http://localhost:11434).
    reasoning_enabled: bool = False
    # DEPRECATED (04-4.2): the reasoning runner only talks to Ollama. Still
    # read so existing configurations behave as before: any other value
    # leaves Ask off, with a warning at start-up (`build_reasoning_runner`),
    # and the admin panel shows it read-only.
    llm_provider_type: str = "ollama"
    ollama_host: str = "http://localhost:11434"
    reasoning_model_id: str = "gpt-oss:20b"  # matches docling-agent's example_05
    # RAG loop iteration cap threaded into DoclingRAGAgent (#317). Like the
    # other reasoning vars this is a bootstrap default — the admin panel can
    # override it at runtime via the `app_settings` store.
    reasoning_max_iterations: int = 5
    # Whether the UI shows Ask: "hidden" (default) or "visible". Hidden, the
    # Parse view has no Ask tab and Settings has no Reasoning section, even
    # when a value saved there turned reasoning on. It hides, it does not
    # turn off: the reasoning routes still follow REASONING_ENABLED and the
    # saved settings.
    ask_mode: str = "hidden"
    embedding_dimension: int = 384  # Granite Embedding 30M / all-MiniLM-L6-v2
    upload_dir: str = "./uploads"
    db_path: str = "./data/docling_studio.db"
    max_paste_image_size_mb: int = 10  # clipboard-paste image limit in MB (0 = unlimited)
    paste_allowed_image_types: list[str] = field(
        default_factory=lambda: ["image/png", "image/jpeg", "image/webp"]
    )
    cors_origins: list[str] = field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:5173"]
    )
    # 0.6.1 — Surface flags (#257). Two master flags select which UI surface
    # is exposed: STUDIO_MODE_ENABLED (legacy OCR-debug) and
    # RAG_PIPELINE_ENABLED (new doc-centric ingestion + visualization).
    # At least one must be enabled. Sub-flags below gate individual modes
    # inside the RAG pipeline surface.
    studio_mode_enabled: bool = False
    rag_pipeline_enabled: bool = True
    # 0.6.0 — Doc workspace mode flags (#210, renamed in #257).
    # Sub-flags effective only when rag_pipeline_enabled is true.
    inspect_mode_enabled: bool = True
    linked_mode_enabled: bool = True
    # MCP document server — on by default, except on the Hugging Face Space.
    # It publishes a read-only tool surface over the parsed documents and
    # carries NO authentication of its own. `mcp_allowed_hosts` below only
    # guards against DNS rebinding from a browser: any client that reaches
    # the port can send an allowed Host header, so network exposure is the
    # deployment's job. `MCP_ENABLED=false` mounts nothing at all; with it
    # on, Settings can still turn the server off and on at runtime.
    mcp_enabled: bool = True
    # Host/Origin allow-list for the streamable-HTTP transport (DNS-rebinding
    # protection). "*" disables the check — only correct behind a proxy that
    # already validates the Host header.
    mcp_allowed_hosts: list[str] = field(
        default_factory=lambda: ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    )
    # Host allow-list for `/api/*` (DNS-rebinding protection, see
    # `infra/host_guard.py`). Empty, the default, checks nothing: a check on
    # by default would cut deployments reached by a LAN name or a proxy.
    # Bare host names, without a port; loopback is always allowed.
    api_allowed_hosts: list[str] = field(default_factory=list)
    # Hard server-side ceiling on a single read. A client argument may lower
    # it, never raise it. Like the round cap and the deep-link base below, a
    # bootstrap default: the admin panel overrides it at runtime (#364).
    mcp_max_read_tokens: int = 4000
    # The Chunkless RAG round cap the prompt states and the sources card counts
    # against. Nothing enforces it server-side: the client model drives the loop.
    mcp_max_rounds: int = 5
    # MCP Apps (SEP-1865) — the citation and sources cards rendered inline by
    # hosts that negotiate `io.modelcontextprotocol/ui`. On by default because it
    # degrades to text on hosts that do not: a client that never advertises
    # the extension never fetches the template, and the tool answers as text.
    mcp_apps_enabled: bool = True
    # The citation card (`show_citation`), off by default: offered to a model,
    # it was called on its own before every sources card, which already shows
    # each cited passage boxed on its page. Only with MCP Apps on.
    mcp_citation_card: bool = False
    # Absolute base for citation deep links (e.g. http://localhost:3000).
    # Empty: citations carry no deep link — a bare path is no link for a
    # reader outside Studio.
    mcp_studio_base_url: str = ""
    # OAuth 2.1 protection for `/mcp` (MCP authorization spec, RFC 9728).
    # "none" keeps the surface unauthenticated; "oidc" makes `/mcp` an OAuth
    # protected resource that only accepts Bearer JWTs from the issuer below.
    # Independent of `auth_mode`: the web UI may stay gated at the edge.
    mcp_auth_mode: str = "none"  # "none" or "oidc"
    # Canonical URL of the protected resource, as clients reach it
    # (e.g. https://studio.example.com/mcp). Required in oidc mode.
    mcp_resource_url: str = ""
    # Authorization server issuer; empty falls back to `oidc_issuer_url`.
    mcp_oidc_issuer_url: str = ""
    # Expected `aud` (Zitadel: the project ID). Empty: audience not checked.
    mcp_oidc_audience: str = ""
    # Role the token must carry (read through the ClaimMapper). Empty: none.
    mcp_required_role: str = ""
    # Independent rollout switch for analysis editing; existing installs
    # retain the current enabled-by-default behavior.
    analysis_editor_enabled: bool = True
    # Feature switches promoted into the OpenFeature catalog (bootstrap defaults).
    chunking_enabled: bool = True
    ingestion_enabled: bool = True
    graph_view_enabled: bool = True
    analysis_import_enabled: bool = True
    paste_image_enabled: bool = True
    admin_config_write_enabled: bool = True
    disclaimer_banner_enabled: bool = False
    docs_ui_strategy: str = "unified"
    # Multi-tenant OIDC authentication and OpenFeature targeting rules.
    auth_mode: str = "disabled"  # "disabled", "fake-oidc", or "oidc"
    oidc_issuer_url: str = ""
    oidc_client_id: str = "docling-studio"
    oidc_audience: str = ""
    oidc_claim_preset: str = "standard"  # "standard" or "zitadel"
    oidc_org_id_claim: str = ""
    oidc_roles_claim: str = ""
    feature_flags_rules_path: str = ""
    # Google Drive integration — OAuth2, sister .docling.json pairing, Range streaming.
    google_drive_mode: str = "disabled"  # "disabled", "fake", or "google"
    google_drive_enabled: bool = False
    google_drive_client_id: str = ""
    google_drive_client_secret: str = ""
    google_drive_scopes: list[str] = field(
        default_factory=lambda: list(_DEFAULT_GOOGLE_DRIVE_SCOPES)
    )

    def __post_init__(self) -> None:
        errors = [
            *self._check_timeouts_and_concurrency(),
            *self._check_size_and_rate_limits(),
            *self._check_embedding_and_mcp(),
            *self._check_modes(),
            *self._check_auth(),
            *self._check_google_drive(),
            *self._check_mcp_auth(),
            *self._check_timeout_cascade(),
        ]
        if errors:
            raise ValueError("Invalid settings:\n  " + "\n  ".join(errors))

    def _check_timeouts_and_concurrency(self) -> list[str]:
        errors: list[str] = []
        if self.document_timeout <= 0:
            errors.append(f"document_timeout must be > 0 (got {self.document_timeout})")
        if self.conversion_timeout <= 0:
            errors.append(f"conversion_timeout must be > 0 (got {self.conversion_timeout})")
        if self.lock_timeout <= 0:
            errors.append(f"lock_timeout must be > 0 (got {self.lock_timeout})")
        if self.max_concurrent_analyses < 1:
            errors.append(
                f"max_concurrent_analyses must be >= 1 (got {self.max_concurrent_analyses})"
            )
        return errors

    def _check_size_and_rate_limits(self) -> list[str]:
        errors: list[str] = []
        if self.max_page_count < 0:
            errors.append(f"max_page_count must be >= 0 (got {self.max_page_count})")
        if self.max_file_size < 0:
            errors.append(f"max_file_size must be >= 0 (got {self.max_file_size})")
        if self.max_file_size_mb < 0:
            errors.append(f"max_file_size_mb must be >= 0 (got {self.max_file_size_mb})")
        if self.max_paste_image_size_mb < 0:
            errors.append(
                f"max_paste_image_size_mb must be >= 0 (got {self.max_paste_image_size_mb})"
            )
        if not self.paste_allowed_image_types:
            errors.append("paste_allowed_image_types must not be empty")
        if self.rate_limit_rpm < 0:
            errors.append(f"rate_limit_rpm must be >= 0 (got {self.rate_limit_rpm})")
        if self.batch_page_size < 0:
            errors.append(f"batch_page_size must be >= 0 (got {self.batch_page_size})")
        return errors

    def _check_embedding_and_mcp(self) -> list[str]:
        errors: list[str] = []
        if self.embedding_dimension < 1:
            errors.append(f"embedding_dimension must be >= 1 (got {self.embedding_dimension})")
        if self.mcp_max_read_tokens < 1:
            errors.append(f"mcp_max_read_tokens must be >= 1 (got {self.mcp_max_read_tokens})")
        if not (_MCP_ROUNDS_MIN <= self.mcp_max_rounds <= _MCP_ROUNDS_MAX):
            errors.append(
                f"mcp_max_rounds must be between {_MCP_ROUNDS_MIN} and {_MCP_ROUNDS_MAX} "
                f"(got {self.mcp_max_rounds})"
            )
        if self.mcp_enabled and not self.mcp_allowed_hosts:
            errors.append("mcp_allowed_hosts must not be empty when MCP_ENABLED is true")
        return errors

    def _check_modes(self) -> list[str]:
        errors: list[str] = []
        if not (self.studio_mode_enabled or self.rag_pipeline_enabled):
            errors.append("at least one of STUDIO_MODE_ENABLED / RAG_PIPELINE_ENABLED must be true")
        if not (_MAX_ITERATIONS_MIN <= self.reasoning_max_iterations <= _MAX_ITERATIONS_MAX):
            errors.append(
                f"reasoning_max_iterations must be between {_MAX_ITERATIONS_MIN} and "
                f"{_MAX_ITERATIONS_MAX} (got {self.reasoning_max_iterations})"
            )
        if self.default_table_mode not in ("accurate", "fast"):
            errors.append(
                f"default_table_mode must be 'accurate' or 'fast' (got '{self.default_table_mode}')"
            )
        if self.ask_mode not in ("hidden", "visible"):
            errors.append(f"ask_mode must be 'hidden' or 'visible' (got '{self.ask_mode}')")
        if self.docs_ui_strategy not in ("unified", "separated"):
            errors.append(
                f"docs_ui_strategy must be 'unified' or 'separated' (got '{self.docs_ui_strategy}')"
            )
        return errors

    def _check_auth(self) -> list[str]:
        errors: list[str] = []
        if self.auth_mode not in ("disabled", "fake-oidc", "oidc"):
            errors.append(
                f"auth_mode must be 'disabled', 'fake-oidc', or 'oidc' (got '{self.auth_mode}')"
            )
        if self.auth_mode == "oidc" and not self.oidc_issuer_url.strip():
            errors.append("oidc_issuer_url must not be empty when auth_mode is 'oidc'")
        if self.oidc_claim_preset not in ("standard", "zitadel"):
            errors.append(
                f"oidc_claim_preset must be 'standard' or 'zitadel' (got '{self.oidc_claim_preset}')"
            )
        return errors

    def _check_google_drive(self) -> list[str]:
        errors: list[str] = []
        if self.google_drive_mode not in ("disabled", "fake", "google"):
            errors.append(
                "google_drive_mode must be 'disabled', 'fake', or 'google' "
                f"(got '{self.google_drive_mode}')"
            )
        if self.google_drive_mode == "google":
            if not self.google_drive_client_id.strip():
                errors.append(
                    "google_drive_client_id must not be empty when google_drive_mode is 'google'"
                )
            if not self.google_drive_client_secret.strip():
                errors.append(
                    "google_drive_client_secret must not be empty when google_drive_mode is 'google'"
                )
        return errors

    @property
    def mcp_effective_issuer_url(self) -> str:
        """The MCP authorization server: its own setting, else the app's issuer."""
        return (self.mcp_oidc_issuer_url or self.oidc_issuer_url).strip()

    def _check_mcp_auth(self) -> list[str]:
        if self.mcp_auth_mode not in ("none", "oidc"):
            return [f"mcp_auth_mode must be 'none' or 'oidc' (got '{self.mcp_auth_mode}')"]
        if self.mcp_auth_mode != "oidc":
            return []
        errors: list[str] = []
        if not self.mcp_resource_url.strip():
            errors.append("MCP_RESOURCE_URL must be set when MCP_AUTH_MODE is 'oidc'")
        else:
            url_error = validate_resource_url(self.mcp_resource_url)
            if url_error is not None:
                errors.append(url_error)
        issuer = self.mcp_effective_issuer_url
        if not issuer:
            errors.append(
                "MCP_OIDC_ISSUER_URL (or OIDC_ISSUER_URL) must be set when MCP_AUTH_MODE is 'oidc'"
            )
        elif not issuer.startswith(("https://", "http://")):
            errors.append(f"MCP_OIDC_ISSUER_URL must be an http(s) URL (got '{issuer}')")
        return errors

    def _check_timeout_cascade(self) -> list[str]:
        # Timeout cascade: document_timeout < lock_timeout < conversion_timeout
        errors: list[str] = []
        if self.document_timeout > 0 and self.lock_timeout > 0 and self.conversion_timeout > 0:
            if self.document_timeout >= self.lock_timeout:
                errors.append(
                    f"document_timeout ({self.document_timeout}s) must be "
                    f"< lock_timeout ({self.lock_timeout}s)"
                )
            if self.lock_timeout >= self.conversion_timeout:
                errors.append(
                    f"lock_timeout ({self.lock_timeout}s) must be "
                    f"< conversion_timeout ({self.conversion_timeout}s)"
                )
        return errors

    @classmethod
    def from_env(cls) -> Settings:
        """Build a Settings instance from environment variables."""
        return cls(
            app_version=os.environ.get("APP_VERSION", "dev"),
            deployment_mode=os.environ.get("DEPLOYMENT_MODE", "self-hosted"),
            **_read_conversion_env(),
            **_read_api_env(),
            **_read_storage_env(),
            **_read_reasoning_env(),
            **_read_surface_flags_env(),
            **_read_mcp_env(),
            **_read_auth_and_flags_env(),
            **_read_google_drive_env(),
        )


def _read_flag(name: str, default: str) -> bool:
    return (os.environ.get(name) or default).strip().lower() in ("1", "true", "yes", "on")


def _read_list(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def _read_conversion_env() -> dict[str, Any]:
    return {
        "conversion_engine": os.environ.get("CONVERSION_ENGINE", "local"),
        "docling_serve_url": os.environ.get("DOCLING_SERVE_URL", "http://localhost:5001"),
        "docling_serve_api_key": os.environ.get("DOCLING_SERVE_API_KEY"),
        "conversion_timeout": int(os.environ.get("CONVERSION_TIMEOUT", "900")),
        "document_timeout": float(os.environ.get("DOCUMENT_TIMEOUT", "120.0")),
        "lock_timeout": int(os.environ.get("LOCK_TIMEOUT", "300")),
        "max_concurrent_analyses": int(os.environ.get("MAX_CONCURRENT_ANALYSES", "3")),
        "default_table_mode": os.environ.get("DEFAULT_TABLE_MODE", "accurate"),
        "max_file_size": int(os.environ.get("MAX_FILE_SIZE", "0")),
        # 0 = batching disabled (matches dataclass default). Batching
        # preserves memory on very large docs and reports progress after
        # each batch; the local converter merges the batch documents back
        # into one (#344). Enable explicitly for memory-bound deploys.
        "batch_page_size": int(os.environ.get("BATCH_PAGE_SIZE", "0")),
    }


def _read_api_env() -> dict[str, Any]:
    cors_raw = os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173")
    paste_types_raw = os.environ.get("PASTE_ALLOWED_IMAGE_TYPES", "image/png,image/jpeg,image/webp")
    return {
        "max_page_count": int(os.environ.get("MAX_PAGE_COUNT", "0")),
        "max_file_size_mb": int(os.environ.get("MAX_FILE_SIZE_MB", "50")),
        "rate_limit_rpm": int(os.environ.get("RATE_LIMIT_RPM", "100")),
        "max_paste_image_size_mb": int(os.environ.get("MAX_PASTE_IMAGE_SIZE_MB", "10")),
        "paste_allowed_image_types": _read_list(paste_types_raw),
        "cors_origins": [o.strip() for o in cors_raw.split(",")],
        # Empty or unset: no check. Compose passes `${API_ALLOWED_HOSTS:-}`.
        "api_allowed_hosts": _read_list(os.environ.get("API_ALLOWED_HOSTS", "")),
    }


def _read_storage_env() -> dict[str, Any]:
    return {
        "opensearch_url": os.environ.get("OPENSEARCH_URL", ""),
        "embedding_url": os.environ.get("EMBEDDING_URL", ""),
        "embedding_dimension": int(os.environ.get("EMBEDDING_DIMENSION", "384")),
        "neo4j_uri": os.environ.get("NEO4J_URI", ""),
        "neo4j_user": os.environ.get("NEO4J_USER", "neo4j"),
        "neo4j_password": os.environ.get("NEO4J_PASSWORD", "changeme"),
        "store_secret_key": os.environ.get("STORE_SECRET_KEY", ""),
        "upload_dir": os.environ.get("UPLOAD_DIR", "./uploads"),
        "db_path": os.environ.get("DB_PATH", "./data/docling_studio.db"),
    }


def _read_reasoning_env() -> dict[str, Any]:
    return {
        "reasoning_enabled": _read_flag("REASONING_ENABLED", "false"),
        "llm_provider_type": os.environ.get("LLM_PROVIDER_TYPE", "ollama"),
        "ollama_host": os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
        "reasoning_model_id": os.environ.get("REASONING_MODEL_ID", "gpt-oss:20b"),
        "reasoning_max_iterations": int(os.environ.get("REASONING_MAX_ITERATIONS", "5")),
        # Empty counts as unset: compose passes `${ASK_MODE:-hidden}` through.
        "ask_mode": (os.environ.get("ASK_MODE") or "hidden").strip().lower(),
    }


def _read_surface_flags_env() -> dict[str, Any]:
    return {
        # 0.6.1 — Surface flags (#257).
        "studio_mode_enabled": _read_flag("STUDIO_MODE_ENABLED", "false"),
        "rag_pipeline_enabled": _read_flag("RAG_PIPELINE_ENABLED", "true"),
        # 0.6.0 — RAG-pipeline sub-flags (#210, renamed in #257).
        "inspect_mode_enabled": _read_flag("INSPECT_MODE_ENABLED", "true"),
        "linked_mode_enabled": _read_flag("LINKED_MODE_ENABLED", "true"),
        "analysis_editor_enabled": _read_flag("ANALYSIS_EDITOR_ENABLED", "true"),
        # Promoted feature switches (OpenFeature bootstrap defaults).
        "chunking_enabled": _read_flag("CHUNKING_ENABLED", "true"),
        "ingestion_enabled": _read_flag("INGESTION_ENABLED", "true"),
        "graph_view_enabled": _read_flag("GRAPH_VIEW_ENABLED", "true"),
        "analysis_import_enabled": _read_flag("ANALYSIS_IMPORT_ENABLED", "true"),
        "paste_image_enabled": _read_flag("PASTE_IMAGE_ENABLED", "true"),
        "admin_config_write_enabled": _read_flag("ADMIN_CONFIG_WRITE_ENABLED", "true"),
        "disclaimer_banner_enabled": _read_flag("DISCLAIMER_BANNER_ENABLED", "false"),
        "docs_ui_strategy": (os.environ.get("DOCS_UI_STRATEGY") or "unified").strip().lower(),
    }


def _read_mcp_env() -> dict[str, Any]:
    # MCP document server (read-only agent surface).
    # On unless set off; the Hugging Face Space keeps it off by default.
    on_space = os.environ.get("DEPLOYMENT_MODE") == "huggingface"
    return {
        "mcp_enabled": _read_flag("MCP_ENABLED", "false" if on_space else "true"),
        # Empty counts as unset: compose passes `${MCP_ALLOWED_HOSTS:-}` through.
        "mcp_allowed_hosts": _read_list(
            os.environ.get("MCP_ALLOWED_HOSTS") or "127.0.0.1:*,localhost:*,[::1]:*"
        ),
        "mcp_apps_enabled": _read_flag("MCP_APPS_ENABLED", "true"),
        "mcp_citation_card": _read_flag("MCP_CITATION_CARD", "false"),
        "mcp_max_read_tokens": int(os.environ.get("MCP_MAX_READ_TOKENS", "4000")),
        "mcp_max_rounds": int(os.environ.get("MCP_MAX_ROUNDS", "5")),
        "mcp_studio_base_url": os.environ.get("MCP_STUDIO_BASE_URL", ""),
        "mcp_auth_mode": (os.environ.get("MCP_AUTH_MODE") or "none").strip().lower(),
        "mcp_resource_url": os.environ.get("MCP_RESOURCE_URL", "").strip(),
        "mcp_oidc_issuer_url": os.environ.get("MCP_OIDC_ISSUER_URL", "").strip(),
        "mcp_oidc_audience": os.environ.get("MCP_OIDC_AUDIENCE", "").strip(),
        "mcp_required_role": os.environ.get("MCP_REQUIRED_ROLE", "").strip(),
    }


def _read_auth_and_flags_env() -> dict[str, Any]:
    return {
        "auth_mode": (os.environ.get("AUTH_MODE") or "disabled").strip().lower(),
        "oidc_issuer_url": os.environ.get("OIDC_ISSUER_URL", "").strip(),
        "oidc_client_id": (os.environ.get("OIDC_CLIENT_ID") or "docling-studio").strip(),
        "oidc_audience": os.environ.get("OIDC_AUDIENCE", "").strip(),
        "oidc_claim_preset": (os.environ.get("OIDC_CLAIM_PRESET") or "standard").strip().lower(),
        "oidc_org_id_claim": os.environ.get("OIDC_ORG_ID_CLAIM", "").strip(),
        "oidc_roles_claim": os.environ.get("OIDC_ROLES_CLAIM", "").strip(),
        "feature_flags_rules_path": os.environ.get("FEATURE_FLAGS_RULES_PATH", "").strip(),
    }


def _read_google_drive_env() -> dict[str, Any]:
    raw_scopes = (os.environ.get("GOOGLE_DRIVE_SCOPES") or "").strip()
    scopes = (
        [item for item in re.split(r"[,\s]+", raw_scopes) if item]
        if raw_scopes
        else list(_DEFAULT_GOOGLE_DRIVE_SCOPES)
    )
    return {
        "google_drive_mode": (os.environ.get("GOOGLE_DRIVE_MODE") or "disabled").strip().lower(),
        "google_drive_enabled": _read_flag("GOOGLE_DRIVE_ENABLED", "false"),
        "google_drive_client_id": os.environ.get("GOOGLE_DRIVE_CLIENT_ID", "").strip(),
        "google_drive_client_secret": os.environ.get("GOOGLE_DRIVE_CLIENT_SECRET", "").strip(),
        "google_drive_scopes": scopes,
    }


# Module-level singleton — import this from other modules.
settings = Settings.from_env()
