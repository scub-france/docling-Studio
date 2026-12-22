"""Centralized application settings — loaded from environment variables."""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import MISSING, dataclass, field, fields
from typing import Any

from domain.app_config import API_KEY_VARIABLES as _API_KEY_VARIABLES
from domain.app_config import ASK_PROVIDERS as _ASK_PROVIDERS
from domain.app_config import DEFAULT_ANTHROPIC_MODEL as _DEFAULT_ANTHROPIC_MODEL
from domain.app_config import DEFAULT_OPENAI_MODEL as _DEFAULT_OPENAI_MODEL
from domain.app_config import DEFAULT_TETRA_HOST as _DEFAULT_TETRA_HOST
from domain.app_config import DEFAULT_TETRA_MODEL as _DEFAULT_TETRA_MODEL
from domain.ask import ANSWER_TEMPERATURE as _ANSWER_TEMPERATURE
from domain.mcp_config import MAX_ROUNDS_MAX as _MCP_ROUNDS_MAX
from domain.mcp_config import MAX_ROUNDS_MIN as _MCP_ROUNDS_MIN
from domain.mcp_config import validate_resource_url

# A configured organization id: the characters an org id may hold verbatim as a
# storage path segment (see `domain.access_context.safe_org_segment`).
_ORG_ID_RE = re.compile(r"\A[A-Za-z0-9._-]{1,64}\Z")
# Roles `DEFAULT_ORG_ROLES` may grant to every fallback-org login. `admin` and
# `superadmin` are refused: admin comes from `ADMIN_SUBJECTS` or the roles claim.
_DEFAULT_ORG_GRANTABLE_ROLES = ("viewer", "editor", "mcp")
_PRIVILEGED_ROLES = ("admin", "superadmin")

logger = logging.getLogger(__name__)

ASK_RANKERS = ("auto", "cross-encoder", "lexical")
# The providers Ask can start on (ASK_CHAT_MODEL): those Settings offers, and
# "stub", the model of the test suites.
ASK_START_PROVIDERS = (*_ASK_PROVIDERS, "stub")
ASK_SECTIONS_PER_ROUND_MAX = 10
# The deployment mode of the Hugging Face Space: a public demo, so its
# runtime settings are read-only and its MCP server is off by default.
HUGGINGFACE_DEPLOYMENT = "huggingface"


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
    # Embedder recorded on the seeded `default` store (deprecated, #421).
    default_embedder: str = "bge-m3"
    # Whether a model writes Ask's answers (REASONING_ENABLED) — off by
    # default: it needs a model host reachable from the backend. Off, Ask
    # still finds the sections that speak of the question (level "find").
    ask_model_enabled: bool = False
    # Ollama's address (OLLAMA_HOST) and model (REASONING_MODEL_ID).
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "gpt-oss:20b"
    # Tetra (`llvq`), the second local runtime (#470): it speaks Ollama's API
    # one port above it. Its address and model until Settings says otherwise.
    tetra_host: str = _DEFAULT_TETRA_HOST
    tetra_model: str = _DEFAULT_TETRA_MODEL
    # Whether the UI shows Ask: "hidden" (default) or "visible". It hides, it
    # does not turn off: the Ask routes answer either way.
    ask_mode: str = "hidden"
    # What ranks the sections for a question (#462): "auto" (the cross-encoder
    # when torch is installed and the model loads, lexical otherwise),
    # "cross-encoder" or "lexical" (BM25, no dependency).
    ask_ranker: str = "auto"
    # The cross-encoder: a Hugging Face id, fetched on the first question, or
    # a local folder.
    ask_ranker_model: str = "ibm-granite/granite-embedding-reranker-english-r2"
    # Sections read per round of a turn.
    ask_sections_per_round: int = 3
    # Who writes the answers until Settings says otherwise (ASK_CHAT_MODEL):
    # "ollama" or "tetra" (a local model) or a hosted provider ("anthropic",
    # "openai", "mistral", "gemini", "openrouter", "groq", "deepseek",
    # "custom"), each with its key (`<PROVIDER>_API_KEY`): the passages read
    # then leave the machine (#464, #468). Or "stub": a deterministic model
    # for the test suites.
    ask_provider: str = "ollama"
    # The model of each hosted provider, until Settings says otherwise.
    ask_anthropic_model: str = _DEFAULT_ANTHROPIC_MODEL
    ask_openai_model: str = _DEFAULT_OPENAI_MODEL
    # The key of each hosted provider from the environment, by provider id
    # (`<PROVIDER>_API_KEY`, #468), None when unset. A key saved in Settings
    # takes over. Secrets: out of `repr`, never logged.
    hosted_api_keys: dict[str, str | None] = field(
        default_factory=lambda: dict.fromkeys(_API_KEY_VARIABLES), repr=False
    )
    # Sampling temperature of the answers of a local model (ASK_TEMPERATURE).
    # A host that only decodes greedily refuses anything but 0.
    ask_temperature: float = _ANSWER_TEMPERATURE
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
    # `infra/host_guard.py`). On by default with the loopback names, so an
    # install on a workstation is protected without any setting. Bare host
    # names, without a port; loopback is always allowed. "*" turns the check
    # off, which is the Hugging Face Space default (read in `_read_api_env`).
    api_allowed_hosts: list[str] = field(
        default_factory=lambda: ["localhost", "127.0.0.1", "[::1]"]
    )
    # The token that unlocks writes to the runtime settings (Ask, MCP, and
    # the API keys saved there, #466). Empty: Settings is open to whoever
    # reaches Studio, which the loopback-only defaults keep to this machine.
    # A secret: out of `repr`, never logged.
    admin_token: str = field(default="", repr=False)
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
    # Expected `aud` claim on MCP tokens. Empty: audience not checked.
    mcp_oidc_audience: str = ""
    # Space- or comma-separated scopes advertised in RFC 9728 metadata.
    # Empty: STANDARD_SCOPES (`openid profile email offline_access`) + `oidc_scopes`.
    mcp_oidc_scopes: list[str] = field(default_factory=list)
    # Role the token must carry (read through the ClaimMapper). Empty: none.
    mcp_required_role: str = ""
    # Explicit single-tenant org_id fallback when an MCP OIDC token omits an
    # organization claim. Empty (default): fail closed with HTTP 403.
    mcp_single_tenant_org_id: str = ""
    # Independent rollout switch for analysis editing; existing installs
    # retain the current enabled-by-default behavior.
    analysis_editor_enabled: bool = True
    # Offer the sample document shipped with the application while the
    # library is empty (#458).
    sample_document_enabled: bool = True
    # OIDC / multi-tenant authentication.
    auth_mode: str = "disabled"  # "disabled", "fake-oidc", or "oidc"
    oidc_issuer_url: str = ""
    oidc_client_id: str = "docling-studio"
    oidc_audience: str = ""
    oidc_scopes: list[str] = field(default_factory=lambda: ["openid", "profile", "email"])
    oidc_org_id_claim: str = ""
    oidc_roles_claim: str = ""
    oidc_role_map: dict[str, str] = field(default_factory=dict)
    oidc_settings_require_superadmin: bool = False
    # Single-organization deployments: the org a verified OIDC token without an
    # org claim belongs to. Empty (default): such tokens fail closed with 403.
    # A token's own org claim always wins. Also the MCP fallback when
    # `mcp_single_tenant_org_id` is unset.
    default_org_id: str = ""
    # Roles every login placed in `default_org_id` gets (only those: a token
    # with its own org claim never does). `viewer`, `editor`, `mcp`.
    default_org_roles: list[str] = field(default_factory=list)
    # `sub` values or verified emails made org `admin` when placed in
    # `default_org_id`. Required when `default_org_roles` is set.
    admin_subjects: list[str] = field(default_factory=list)
    # Opt-in switch to authenticate `dsk_...` / `X-API-Key` credentials even when
    # `AUTH_MODE=disabled` (in `fake-oidc` and `oidc` modes API keys are always wired).
    api_keys_enabled: bool = False

    @property
    def read_only(self) -> bool:
        """Whether the runtime settings refuse writes: on the public Space."""
        return self.deployment_mode == HUGGINGFACE_DEPLOYMENT

    def __post_init__(self) -> None:
        errors = [
            *self._check_timeouts_and_concurrency(),
            *self._check_size_and_rate_limits(),
            *self._check_embedding_and_mcp(),
            *self._check_modes(),
            *self._check_auth(),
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
        if self.default_table_mode not in ("accurate", "fast"):
            errors.append(
                f"default_table_mode must be 'accurate' or 'fast' (got '{self.default_table_mode}')"
            )
        if self.ask_mode not in ("hidden", "visible"):
            errors.append(f"ask_mode must be 'hidden' or 'visible' (got '{self.ask_mode}')")
        errors.extend(self._check_ask())
        return errors

    def _check_ask(self) -> list[str]:
        errors: list[str] = []
        if self.ask_ranker not in ASK_RANKERS:
            errors.append(f"ask_ranker must be one of {ASK_RANKERS} (got '{self.ask_ranker}')")
        if not self.ask_ranker_model.strip():
            errors.append("ask_ranker_model must not be empty")
        if not (1 <= self.ask_sections_per_round <= ASK_SECTIONS_PER_ROUND_MAX):
            errors.append(
                f"ask_sections_per_round must be between 1 and {ASK_SECTIONS_PER_ROUND_MAX} "
                f"(got {self.ask_sections_per_round})"
            )
        if not self.ask_anthropic_model.strip():
            errors.append("ask_anthropic_model must not be empty")
        if not self.ask_openai_model.strip():
            errors.append("ask_openai_model must not be empty")
        if self.ask_provider not in ASK_START_PROVIDERS:
            errors.append(
                f"ask_provider must be one of {ASK_START_PROVIDERS} (got '{self.ask_provider}')"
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
        if self.default_org_id and (
            self.default_org_id in (".", "..") or not _ORG_ID_RE.fullmatch(self.default_org_id)
        ):
            errors.append(
                "default_org_id must be 1-64 characters from [A-Za-z0-9._-] "
                f"(got '{self.default_org_id}')"
            )
        errors.extend(self._check_default_org_roles())
        if not isinstance(self.oidc_role_map, dict):
            errors.append(
                "oidc_role_map must be a flat mapping of non-empty strings to non-empty strings"
            )
        else:
            for raw_key, raw_value in self.oidc_role_map.items():
                if (
                    not isinstance(raw_key, str)
                    or not isinstance(raw_value, str)
                    or not raw_key.strip()
                    or not raw_value.strip()
                ):
                    errors.append(
                        "oidc_role_map must be a flat mapping of non-empty strings to "
                        "non-empty strings"
                    )
                    break
        return errors

    @property
    def mcp_effective_issuer_url(self) -> str:
        """The MCP authorization server: its own setting, else the app's issuer."""
        return (self.mcp_oidc_issuer_url or self.oidc_issuer_url).strip()

    def _check_default_org_roles(self) -> list[str]:
        if not self.default_org_id:
            return []
        errors: list[str] = []
        for role in self.default_org_roles:
            if role in _PRIVILEGED_ROLES:
                errors.append(
                    f"DEFAULT_ORG_ROLES must not contain '{role}': it would make every "
                    "account the issuer signs in an administrator. Name admins in "
                    "ADMIN_SUBJECTS or grant the role in the token's roles claim."
                )
            elif role not in _DEFAULT_ORG_GRANTABLE_ROLES:
                errors.append(
                    f"DEFAULT_ORG_ROLES has unknown role '{role}' "
                    f"(allowed: {', '.join(_DEFAULT_ORG_GRANTABLE_ROLES)})"
                )
        if self.default_org_roles and not self.admin_subjects:
            errors.append(
                "ADMIN_SUBJECTS must name at least one admin (a 'sub' or verified email) "
                "when DEFAULT_ORG_ID and DEFAULT_ORG_ROLES are both set: otherwise any "
                "account the issuer signs in gets access and nobody administers the org."
            )
        return errors

    @property
    def mcp_effective_single_tenant_org_id(self) -> str:
        """The MCP single-tenant fallback: its own setting, else `default_org_id`."""
        return self.mcp_single_tenant_org_id or self.default_org_id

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
            app_version=_str("APP_VERSION", "app_version"),
            deployment_mode=_str("DEPLOYMENT_MODE", "deployment_mode"),
            **_read_conversion_env(),
            **_read_api_env(),
            **_read_storage_env(),
            **_read_ask_env(),
            **_read_surface_flags_env(),
            **_read_mcp_env(),
            **_read_auth_env(),
        )


# Each reader takes the environment variable and the field it fills: an unset
# variable gives the field's default, declared once, on the dataclass above.


def _default(name: str) -> Any:
    spec = next(f for f in fields(Settings) if f.name == name)
    return spec.default_factory() if spec.default is MISSING else spec.default  # type: ignore[misc]


def _str(env: str, name: str) -> Any:
    raw = os.environ.get(env)
    return _default(name) if raw is None else raw


def _int(env: str, name: str) -> int:
    raw = os.environ.get(env)
    return _default(name) if raw is None else int(raw)


def _float(env: str, name: str) -> float:
    raw = os.environ.get(env)
    return _default(name) if raw is None else float(raw)


def _flag(env: str, name: str, default: bool | None = None) -> bool:
    raw = os.environ.get(env)
    if raw is None:
        return _default(name) if default is None else default
    return raw.lower() in ("1", "true", "yes", "on")


def _list(env: str, name: str) -> list[str]:
    raw = os.environ.get(env)
    return _default(name) if raw is None else _read_list(raw)


def _read_list(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def _read_conversion_env() -> dict[str, Any]:
    return {
        "conversion_engine": _str("CONVERSION_ENGINE", "conversion_engine"),
        "docling_serve_url": _str("DOCLING_SERVE_URL", "docling_serve_url"),
        "docling_serve_api_key": _str("DOCLING_SERVE_API_KEY", "docling_serve_api_key"),
        "conversion_timeout": _int("CONVERSION_TIMEOUT", "conversion_timeout"),
        "document_timeout": _float("DOCUMENT_TIMEOUT", "document_timeout"),
        "lock_timeout": _int("LOCK_TIMEOUT", "lock_timeout"),
        "max_concurrent_analyses": _int("MAX_CONCURRENT_ANALYSES", "max_concurrent_analyses"),
        "default_table_mode": _str("DEFAULT_TABLE_MODE", "default_table_mode"),
        "max_file_size": _int("MAX_FILE_SIZE", "max_file_size"),
        # 0 = batching disabled. Batching preserves memory on very large docs
        # and reports progress after each batch; the local converter merges
        # the batch documents back into one (#344). Enable explicitly for
        # memory-bound deploys.
        "batch_page_size": _int("BATCH_PAGE_SIZE", "batch_page_size"),
    }


def _read_api_env() -> dict[str, Any]:
    cors_raw = os.environ.get("CORS_ORIGINS")
    return {
        "max_page_count": _int("MAX_PAGE_COUNT", "max_page_count"),
        "max_file_size_mb": _int("MAX_FILE_SIZE_MB", "max_file_size_mb"),
        "rate_limit_rpm": _int("RATE_LIMIT_RPM", "rate_limit_rpm"),
        "max_paste_image_size_mb": _int("MAX_PASTE_IMAGE_SIZE_MB", "max_paste_image_size_mb"),
        "paste_allowed_image_types": _list(
            "PASTE_ALLOWED_IMAGE_TYPES", "paste_allowed_image_types"
        ),
        "cors_origins": (
            _default("cors_origins")
            if cors_raw is None
            else [o.strip() for o in cors_raw.split(",")]
        ),
        "api_allowed_hosts": _read_api_allowed_hosts(),
        "admin_token": (os.environ.get("ADMIN_TOKEN") or "").strip(),
    }


def _read_api_allowed_hosts() -> list[str]:
    # Empty counts as unset: compose passes `${API_ALLOWED_HOSTS:-}` through.
    hosts = _read_list(os.environ.get("API_ALLOWED_HOSTS", ""))
    if hosts:
        return hosts
    # The Space is reached by its own domain, through Hugging Face's proxy.
    if _is_space():
        return ["*"]
    return _default("api_allowed_hosts")


def _read_storage_env() -> dict[str, Any]:
    return {
        "opensearch_url": _str("OPENSEARCH_URL", "opensearch_url"),
        "embedding_url": _str("EMBEDDING_URL", "embedding_url"),
        "embedding_dimension": _int("EMBEDDING_DIMENSION", "embedding_dimension"),
        "neo4j_uri": _str("NEO4J_URI", "neo4j_uri"),
        "neo4j_user": _str("NEO4J_USER", "neo4j_user"),
        "neo4j_password": _str("NEO4J_PASSWORD", "neo4j_password"),
        "store_secret_key": read_store_secret_key(),
        "default_embedder": _str("DEFAULT_EMBEDDER", "default_embedder"),
        "upload_dir": _str("UPLOAD_DIR", "upload_dir"),
        "db_path": _str("DB_PATH", "db_path"),
    }


def _is_space() -> bool:
    """Whether DEPLOYMENT_MODE names the Hugging Face Space: some defaults
    differ there, before `Settings` exists to say so."""
    return _str("DEPLOYMENT_MODE", "deployment_mode") == HUGGINGFACE_DEPLOYMENT


def read_store_secret_key() -> str:
    """`STORE_SECRET_KEY`, read when asked rather than from the `settings`
    snapshot, so that the Fernet box sees a key set after import (tests)."""
    return _str("STORE_SECRET_KEY", "store_secret_key")


def _read_ask_env() -> dict[str, Any]:
    # The variables keep their names, the deployment contract: REASONING_*
    # dates from the agent Ask replaced in 0.7.5.
    return {
        "ask_model_enabled": _flag("REASONING_ENABLED", "ask_model_enabled"),
        "ollama_host": _str("OLLAMA_HOST", "ollama_host"),
        "ollama_model": _str("REASONING_MODEL_ID", "ollama_model"),
        "tetra_host": _text("TETRA_HOST", "tetra_host"),
        "tetra_model": _text("TETRA_MODEL", "tetra_model"),
        # Empty counts as unset: compose passes `${ASK_MODE:-hidden}` through.
        "ask_mode": _word("ASK_MODE", "ask_mode"),
        "ask_ranker": _word("ASK_RANKER", "ask_ranker"),
        "ask_ranker_model": _text("ASK_RANKER_MODEL", "ask_ranker_model"),
        "ask_sections_per_round": int(
            os.environ.get("ASK_SECTIONS_PER_ROUND") or _default("ask_sections_per_round")
        ),
        "ask_provider": _word("ASK_CHAT_MODEL", "ask_provider"),
        "ask_anthropic_model": _text("ASK_ANTHROPIC_MODEL", "ask_anthropic_model"),
        "ask_openai_model": _text("ASK_OPENAI_MODEL", "ask_openai_model"),
        "hosted_api_keys": _read_hosted_api_keys(),
        "ask_temperature": _read_temperature(),
    }


def _text(env: str, name: str) -> str:
    """A text setting, spaces around it ignored; empty counts as unset."""
    return (os.environ.get(env) or "").strip() or _default(name)


def _read_hosted_api_keys() -> dict[str, str | None]:
    """`<PROVIDER>_API_KEY`, as each provider names it; blank is no key."""
    return {
        provider: os.environ.get(variable, "").strip() or None
        for provider, variable in _API_KEY_VARIABLES.items()
    }


def _read_temperature() -> float:
    """ASK_TEMPERATURE, or the default when it is unset or not a number: a
    mistyped value must not keep the app from starting."""
    raw = os.environ.get("ASK_TEMPERATURE")
    if raw is None:
        return _default("ask_temperature")
    try:
        return float(raw)
    except ValueError:
        default = _default("ask_temperature")
        logger.warning("ASK_TEMPERATURE=%r is not a number, using %s", raw, default)
        return default


def _word(env: str, name: str) -> str:
    """A keyword setting: case and spaces ignored, empty counts as unset
    (compose passes `${NAME:-}` through)."""
    return (os.environ.get(env) or _default(name)).strip().lower()


def _read_surface_flags_env() -> dict[str, Any]:
    return {
        # 0.6.1 — Surface flags (#257).
        "studio_mode_enabled": _flag("STUDIO_MODE_ENABLED", "studio_mode_enabled"),
        "rag_pipeline_enabled": _flag("RAG_PIPELINE_ENABLED", "rag_pipeline_enabled"),
        # 0.6.0 — RAG-pipeline sub-flags (#210, renamed in #257).
        "inspect_mode_enabled": _flag("INSPECT_MODE_ENABLED", "inspect_mode_enabled"),
        "linked_mode_enabled": _flag("LINKED_MODE_ENABLED", "linked_mode_enabled"),
        "analysis_editor_enabled": _flag("ANALYSIS_EDITOR_ENABLED", "analysis_editor_enabled"),
        "sample_document_enabled": _flag("SAMPLE_DOCUMENT_ENABLED", "sample_document_enabled"),
    }


def _read_mcp_env() -> dict[str, Any]:
    # MCP document server (read-only agent surface).
    # On unless set off; the Hugging Face Space keeps it off by default.
    hosts_raw = os.environ.get("MCP_ALLOWED_HOSTS")
    return {
        "mcp_enabled": _flag("MCP_ENABLED", "mcp_enabled", default=False if _is_space() else None),
        # Empty counts as unset: compose passes `${MCP_ALLOWED_HOSTS:-}` through.
        "mcp_allowed_hosts": (
            _read_list(hosts_raw) if hosts_raw else _default("mcp_allowed_hosts")
        ),
        "mcp_apps_enabled": _flag("MCP_APPS_ENABLED", "mcp_apps_enabled"),
        "mcp_citation_card": _flag("MCP_CITATION_CARD", "mcp_citation_card"),
        "mcp_max_read_tokens": _int("MCP_MAX_READ_TOKENS", "mcp_max_read_tokens"),
        "mcp_max_rounds": _int("MCP_MAX_ROUNDS", "mcp_max_rounds"),
        "mcp_studio_base_url": _str("MCP_STUDIO_BASE_URL", "mcp_studio_base_url"),
        "mcp_auth_mode": (os.environ.get("MCP_AUTH_MODE") or _default("mcp_auth_mode"))
        .strip()
        .lower(),
        "mcp_resource_url": _str("MCP_RESOURCE_URL", "mcp_resource_url").strip(),
        "mcp_oidc_issuer_url": _str("MCP_OIDC_ISSUER_URL", "mcp_oidc_issuer_url").strip(),
        "mcp_oidc_audience": _str("MCP_OIDC_AUDIENCE", "mcp_oidc_audience").strip(),
        "mcp_oidc_scopes": _read_scopes(
            os.environ.get("MCP_OIDC_SCOPES"), _default("mcp_oidc_scopes")
        ),
        "mcp_required_role": _str("MCP_REQUIRED_ROLE", "mcp_required_role").strip(),
        "mcp_single_tenant_org_id": _str(
            "MCP_SINGLE_TENANT_ORG_ID", "mcp_single_tenant_org_id"
        ).strip(),
    }


def _read_scopes(raw: str | None, default: list[str]) -> list[str]:
    """Parse space- or comma-separated OIDC scopes, falling back to `default` when blank."""
    if raw is None or not raw.strip():
        return list(default)
    return [scope for part in raw.replace(",", " ").split() if (scope := part.strip())]


def _read_role_map(raw: str | None) -> dict[str, str]:
    """Parse `OIDC_ROLE_MAP` JSON object into a flat `{str: str}` role alias mapping."""
    if raw is None or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"OIDC_ROLE_MAP must be valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(
            "OIDC_ROLE_MAP must be a JSON object mapping non-empty strings to non-empty strings"
        )
    normalized: dict[str, str] = {}
    for raw_key, raw_value in parsed.items():
        if not isinstance(raw_key, str) or not isinstance(raw_value, str):
            raise ValueError(
                "OIDC_ROLE_MAP must be a flat mapping of non-empty strings to non-empty strings"
            )
        clean_key = raw_key.strip()
        clean_value = raw_value.strip()
        if not clean_key or not clean_value:
            raise ValueError(
                "OIDC_ROLE_MAP must be a flat mapping of non-empty strings to non-empty strings"
            )
        normalized[clean_key] = clean_value
    return normalized


def _read_auth_env() -> dict[str, Any]:
    return {
        "auth_mode": (os.environ.get("AUTH_MODE") or _default("auth_mode")).strip().lower(),
        "oidc_issuer_url": os.environ.get("OIDC_ISSUER_URL", _default("oidc_issuer_url")).strip(),
        "oidc_client_id": (os.environ.get("OIDC_CLIENT_ID") or _default("oidc_client_id")).strip(),
        "oidc_audience": os.environ.get("OIDC_AUDIENCE", _default("oidc_audience")).strip(),
        "oidc_scopes": _read_scopes(os.environ.get("OIDC_SCOPES"), _default("oidc_scopes")),
        "oidc_org_id_claim": os.environ.get(
            "OIDC_ORG_ID_CLAIM", _default("oidc_org_id_claim")
        ).strip(),
        "oidc_roles_claim": os.environ.get(
            "OIDC_ROLES_CLAIM", _default("oidc_roles_claim")
        ).strip(),
        "oidc_role_map": _read_role_map(os.environ.get("OIDC_ROLE_MAP")),
        "oidc_settings_require_superadmin": _flag(
            "OIDC_SETTINGS_REQUIRE_SUPERADMIN",
            "oidc_settings_require_superadmin",
        ),
        "api_keys_enabled": _flag("API_KEYS_ENABLED", "api_keys_enabled"),
        # Empty or blank counts as unset: compose passes `${DEFAULT_ORG_ID:-}` through.
        "default_org_id": _str("DEFAULT_ORG_ID", "default_org_id").strip(),
        "default_org_roles": _read_scopes(
            os.environ.get("DEFAULT_ORG_ROLES"), _default("default_org_roles")
        ),
        "admin_subjects": _read_scopes(
            os.environ.get("ADMIN_SUBJECTS"), _default("admin_subjects")
        ),
    }


# Module-level singleton — import this from other modules.
settings = Settings.from_env()
