"""CLI entry point for `docling-studio`."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.error import HTTPError, URLError

from pydantic import ValidationError

from docling_studio_cli import studio as studio_module
from docling_studio_cli.auth import (
    check_studio_auth,
    clear_cached_tokens,
    fetch_current_principal,
    fetch_studio_auth_config,
    resolve_studio_token,
)
from docling_studio_cli.models import (
    ColabAuthMethod,
    ColabGpuType,
    ConversionJobConfig,
    ImportJobConfig,
    StudioAuthMode,
)
from docling_studio_cli.pipeline import run_conversion_pipeline
from docling_studio_cli.providers import (
    get_provider,
    list_provider_descriptors,
    list_providers,
)
from docling_studio_cli.settings import (
    CliSettings,
    default_config_path,
    default_tokens_path,
    load_settings,
)
from docling_studio_cli.studio import check_studio_health, import_into_studio

if TYPE_CHECKING:
    from docling_studio_cli.providers.base import PromptFn


def _default_prompt(label: str, default: str = "") -> str:
    suffix = f" ({default})" if default != "" else ""
    try:
        answer = input(f"{label}{suffix}: ").strip()
    except EOFError:
        return default
    return answer if answer != "" else default


def _build_provider_overrides(args: argparse.Namespace) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    colab_overrides = {
        "gpu": getattr(args, "colab_gpu", None),
        "auth": getattr(args, "colab_auth", None),
    }
    if any(v is not None for v in colab_overrides.values()):
        overrides["colab"] = colab_overrides

    local_overrides = {
        "device": getattr(args, "local_device", None),
    }
    if any(v is not None for v in local_overrides.values()):
        overrides["local"] = local_overrides

    serve_overrides = {
        "url": getattr(args, "docling_serve_url", None),
        "api_key": getattr(args, "docling_serve_api_key", None),
    }
    if any(v is not None for v in serve_overrides.values()):
        overrides["docling_serve"] = serve_overrides
    return overrides


def _studio_auth_overrides(args: argparse.Namespace) -> dict[str, Any]:
    return {
        key: getattr(args, key)
        for key in (
            "studio_token",
            "studio_api_key",
            "studio_client_id",
            "studio_client_secret",
            "studio_scopes",
            "studio_persona",
            "studio_callback_port",
        )
        if getattr(args, key, None) is not None
    }


def _studio_auth_kwargs(args: argparse.Namespace, settings: CliSettings) -> dict[str, Any]:
    return {
        "studio_token": settings.studio_token,
        "studio_api_key": settings.studio_api_key,
        "studio_client_id": settings.studio_client_id,
        "studio_client_secret": settings.studio_client_secret,
        "studio_scopes": settings.studio_scopes,
        "studio_persona": settings.studio_persona,
        "callback_port": settings.studio_callback_port,
        "open_browser": not getattr(args, "no_browser", False),
        "tokens_path": default_tokens_path(getattr(args, "config", None)),
    }


def _cmd_convert(args: argparse.Namespace) -> int:
    try:
        settings = load_settings(
            config_path=args.config,
            provider=args.provider,
            workers=args.workers,
            batch_pages=args.batch_pages,
            studio_url=args.studio_url,
            output_dir=args.output_dir,
            **_studio_auth_overrides(args),
            **_build_provider_overrides(args),
        )
        job = ConversionJobConfig(
            pdf=args.pdf,
            provider=settings.provider,
            pipeline=settings.to_pipeline_options(),
            output_dir=settings.output_dir,
            studio_url=settings.studio_url,
            request_timeout_seconds=settings.request_timeout_seconds,
        )
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(part) for part in err["loc"])
            print(f"Error ({loc}): {err['msg']}", file=sys.stderr)
        return 2

    provider = get_provider(job.provider)
    suffix = "parallel-" if job.pipeline.workers > 1 else ""
    output_dir = job.output_dir / f"{job.pdf.stem}-{suffix}{uuid.uuid4().hex[:8]}"
    output_dir.mkdir(parents=True)
    saved_pdf = output_dir / job.pdf.name
    saved_json = output_dir / f"{job.pdf.stem}.docling.json"
    shutil.copy2(job.pdf, saved_pdf)

    try:
        run_conversion_pipeline(
            job.pdf,
            saved_json,
            provider,
            job.pipeline,
            settings,
        )
        document = json.loads(saved_json.read_text(encoding="utf-8"))
        if not isinstance(document, dict):
            raise TypeError("Provider returned JSON that is not a Docling document")
    except Exception as exc:
        detail = (
            str(exc)
            if isinstance(exc, (RuntimeError, OSError, TypeError, ValueError))
            else type(exc).__name__
        )
        print(
            f"Conversion failed: {detail}\nPDF retained at {saved_pdf}",
            file=sys.stderr,
        )
        return 1

    print(f"Saved PDF and Docling JSON to {output_dir}")
    if job.studio_url:
        try:
            result = import_into_studio(
                job.studio_url,
                saved_pdf,
                document,
                timeout=job.request_timeout_seconds,
                **_studio_auth_kwargs(args, settings),
            )
        except (
            HTTPError,
            PermissionError,
            ValidationError,
            ValueError,
            KeyError,
            RuntimeError,
        ) as exc:
            print(
                f"Studio import failed; files remain at {output_dir}: {exc}",
                file=sys.stderr,
            )
            return 1
        except (URLError, TimeoutError) as exc:
            print(f"Studio unavailable; files are ready for manual import: {exc}")
        else:
            print(
                f"Imported into Studio: document={result.document_id} "
                f"analysis={result.analysis_id} url={result.document_url}"
            )
    return 0


def _cmd_import(args: argparse.Namespace) -> int:
    try:
        settings = load_settings(
            config_path=args.config,
            studio_url=args.studio_url,
            **_studio_auth_overrides(args),
        )
        if not settings.studio_url:
            print(
                "Error: --studio-url (or DOCLING_STUDIO_STUDIO_URL / saved config) is required for import",
                file=sys.stderr,
            )
            return 2
        pdf_resolved = args.pdf.expanduser().resolve()
        json_candidate = (
            args.json if args.json is not None else pdf_resolved.with_suffix(".docling.json")
        )
        job = ImportJobConfig(
            pdf=args.pdf,
            json_path=json_candidate,
            studio_url=settings.studio_url,
            request_timeout_seconds=settings.request_timeout_seconds,
        )
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(part) for part in err["loc"])
            print(f"Error ({loc}): {err['msg']}", file=sys.stderr)
        return 2

    document = json.loads(job.json_path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        print(
            "Error: JSON file does not contain a Docling document object",
            file=sys.stderr,
        )
        return 2

    try:
        result = import_into_studio(
            job.studio_url,
            job.pdf,
            document,
            timeout=job.request_timeout_seconds,
            **_studio_auth_kwargs(args, settings),
        )
    except (
        HTTPError,
        PermissionError,
        URLError,
        TimeoutError,
        ValidationError,
        ValueError,
        KeyError,
        RuntimeError,
    ) as exc:
        print(f"Studio import failed: {exc}", file=sys.stderr)
        return 1

    print(
        f"Imported into Studio: document={result.document_id} "
        f"analysis={result.analysis_id} url={result.document_url}"
    )
    return 0


def _cmd_providers(_args: argparse.Namespace) -> int:
    for descriptor in list_provider_descriptors():
        print(
            f"{descriptor.name}\t{descriptor.description} (settings: {descriptor.settings_model})"
        )
    return 0


def _run_verification(
    provider_name: str,
    settings: CliSettings,
    *,
    open_browser: bool = True,
    tokens_path: Path | None = None,
) -> bool:
    provider = get_provider(provider_name)
    check = provider.verify(settings)
    status_label = "OK" if check.ok else "FAILED"
    stream = sys.stdout if check.ok else sys.stderr
    print(f"[{status_label}] Provider '{provider.name}': {check.summary}", file=stream)
    all_ok = check.ok

    if settings.studio_url:
        studio_check = check_studio_health(settings.studio_url)
        studio_label = "OK" if studio_check.ok else "FAILED"
        studio_stream = sys.stdout if studio_check.ok else sys.stderr
        print(
            f"[{studio_label}] Docling Studio: {studio_check.summary}",
            file=studio_stream,
        )
        all_ok = all_ok and studio_check.ok
        if studio_check.ok:
            auth_check, _ = check_studio_auth(
                settings.studio_url,
                explicit_token=settings.studio_token,
                api_key=settings.studio_api_key,
                client_id_override=settings.studio_client_id,
                client_secret=settings.studio_client_secret,
                scopes=settings.studio_scopes,
                persona=settings.studio_persona,
                callback_port=settings.studio_callback_port,
                open_browser=open_browser,
                tokens_path=tokens_path,
                url_opener=studio_module.urlopen,
            )
            auth_label = "OK" if auth_check.ok else "FAILED"
            auth_stream = sys.stdout if auth_check.ok else sys.stderr
            print(
                f"[{auth_label}] Studio Auth: {auth_check.summary}",
                file=auth_stream,
            )
            all_ok = all_ok and auth_check.ok
    return all_ok


def _cmd_verify(args: argparse.Namespace) -> int:
    try:
        settings = load_settings(
            config_path=args.config,
            provider=args.provider_name,
            studio_url=args.studio_url,
            **_studio_auth_overrides(args),
            **_build_provider_overrides(args),
        )
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(part) for part in err["loc"])
            print(f"Error ({loc}): {err['msg']}", file=sys.stderr)
        return 2

    ok = _run_verification(
        settings.provider,
        settings,
        open_browser=not getattr(args, "no_browser", False),
        tokens_path=default_tokens_path(args.config),
    )
    return 0 if ok else 1


def _cmd_login(args: argparse.Namespace) -> int:
    try:
        settings = load_settings(
            config_path=args.config,
            studio_url=args.studio_url,
            **_studio_auth_overrides(args),
        )
        if not settings.studio_url:
            print(
                "Error: --studio-url (or DOCLING_STUDIO_STUDIO_URL / saved config) is required for login",
                file=sys.stderr,
            )
            return 2
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(part) for part in err["loc"])
            print(f"Error ({loc}): {err['msg']}", file=sys.stderr)
        return 2

    tokens_path = default_tokens_path(args.config)
    try:
        auth_config = fetch_studio_auth_config(settings.studio_url)
        has_static = bool(settings.studio_token or settings.studio_api_key)
        if auth_config.mode == StudioAuthMode.DISABLED and not has_static:
            print(
                f"Docling Studio at {settings.studio_url} has authentication disabled "
                "(no login required)."
            )
            return 0
        token = resolve_studio_token(
            settings.studio_url,
            explicit_token=settings.studio_token,
            api_key=settings.studio_api_key,
            client_id_override=settings.studio_client_id,
            client_secret=settings.studio_client_secret,
            scopes=settings.studio_scopes,
            persona=settings.studio_persona,
            callback_port=settings.studio_callback_port,
            open_browser=not getattr(args, "no_browser", False),
            force_refresh=True,
            tokens_path=tokens_path,
            auth_config=auth_config,
        )
        principal = fetch_current_principal(settings.studio_url, bearer_token=token)
    except (HTTPError, URLError, TimeoutError, RuntimeError, ValueError) as exc:
        print(f"Studio login failed: {exc}", file=sys.stderr)
        return 1

    roles = ", ".join(principal.roles) or "none"
    print(
        f"Signed in to {settings.studio_url} ({auth_config.mode.value}): "
        f"{principal.display_name or principal.user_id} (user={principal.user_id}, "
        f"org={principal.org_id}, roles={roles})"
    )
    if not has_static:
        print(f"Cached Studio credentials in {tokens_path}")
    return 0


def _cmd_logout(args: argparse.Namespace) -> int:
    try:
        settings = load_settings(
            config_path=args.config,
            studio_url=args.studio_url,
        )
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(part) for part in err["loc"])
            print(f"Error ({loc}): {err['msg']}", file=sys.stderr)
        return 2

    target_url = None if getattr(args, "all_studios", False) else settings.studio_url
    removed = clear_cached_tokens(
        studio_url=target_url,
        tokens_path=default_tokens_path(args.config),
    )
    if target_url:
        print(f"Cleared {removed} cached Studio token entry(ies) for {target_url}")
    else:
        print(f"Cleared {removed} cached Studio token entry(ies)")
    return 0


def run_configure_flow(
    args: argparse.Namespace,
    prompt: PromptFn = _default_prompt,
) -> int:
    """Guided or flag-driven flow to configure a conversion provider and verify it."""
    config_path = (args.config or default_config_path()).expanduser().resolve()
    current = load_settings(config_path=config_path)
    existing = current.model_dump(mode="json")

    available_names = [p.name for p in list_providers()]
    chosen_provider = args.provider_name
    interactive = not getattr(args, "no_input", False)

    if interactive:
        if not chosen_provider:
            choices_str = "/".join(available_names)
            chosen_provider = (
                prompt(f"Conversion provider [{choices_str}]", current.provider).strip().lower()
            )
        provider = get_provider(chosen_provider)
        existing["provider"] = provider.name
        try:
            provider_updates = provider.configure_interactive(current, prompt)
            for key, value in provider_updates.items():
                existing[key] = value

            workers_ans = prompt(
                "Default parallel workers",
                str(current.workers),
            ).strip()
            existing["workers"] = int(workers_ans)

            batch_default = str(current.batch_pages) if current.batch_pages is not None else "25"
            batch_ans = (
                prompt(
                    "Default page batch size ('none' for full PDF at once)",
                    batch_default,
                )
                .strip()
                .lower()
            )
            existing["batch_pages"] = (
                None if batch_ans in {"none", "null", "0", ""} else int(batch_ans)
            )

            studio_ans = prompt(
                "Default Docling Studio URL (leave empty if none)",
                current.studio_url or "",
            ).strip()
            existing["studio_url"] = studio_ans or None
        except (ValidationError, ValueError) as exc:
            print(f"Configuration error: {exc}", file=sys.stderr)
            return 2

    # Apply any explicit CLI flags on top of interactive answers or existing config
    if chosen_provider:
        existing["provider"] = chosen_provider
    if args.studio_url is not None:
        existing["studio_url"] = args.studio_url
    if args.workers is not None:
        existing["workers"] = args.workers
    if args.batch_pages is not None:
        existing["batch_pages"] = args.batch_pages
    if args.output_dir is not None:
        existing["output_dir"] = str(args.output_dir)
    for key, value in _studio_auth_overrides(args).items():
        if key not in {"studio_token", "studio_api_key", "studio_client_secret"}:
            existing[key] = value

    for section, values in _build_provider_overrides(args).items():
        nested = dict(existing.get(section) or {})
        for k, v in values.items():
            if v is not None:
                nested[k] = v
        existing[section] = nested

    try:
        validated = CliSettings.model_validate(existing)
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(part) for part in err["loc"])
            print(f"Error ({loc}): {err['msg']}", file=sys.stderr)
        return 2

    saved_path = validated.save(config_path)
    print(f"Saved provider '{validated.provider}' configuration to {saved_path}")

    if not args.no_verify:
        ok = _run_verification(
            validated.provider,
            validated,
            open_browser=not getattr(args, "no_browser", False),
            tokens_path=default_tokens_path(args.config),
        )
        if not ok:
            return 1
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    config_path = (args.config or default_config_path()).expanduser().resolve()
    if args.config_action == "path":
        print(config_path)
        return 0
    if args.config_action == "reset":
        if config_path.is_file():
            config_path.unlink()
        print(f"Reset configuration at {config_path}")
        return 0
    if args.config_action == "show":
        try:
            settings = load_settings(config_path=config_path)
        except ValidationError as exc:
            print(f"Invalid configuration: {exc}", file=sys.stderr)
            return 2
        display = settings.model_dump(mode="json")
        for secret_field in ("studio_token", "studio_api_key", "studio_client_secret"):
            if display.get(secret_field):
                display[secret_field] = "***"
        print(json.dumps(display, indent=2))
        return 0
    if args.config_action == "set":
        existing: dict[str, Any] = {}
        if config_path.is_file():
            raw = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                existing = dict(raw)

        top_updates = {
            "studio_url": args.studio_url,
            "provider": args.provider,
            "workers": args.workers,
            "batch_pages": None if args.clear_batch_pages else args.batch_pages,
            "output_dir": args.output_dir,
            "request_timeout_seconds": args.request_timeout_seconds,
        }
        for key, value in top_updates.items():
            if value is not None:
                existing[key] = value
        if args.clear_batch_pages:
            existing["batch_pages"] = None
        if args.clear_studio_url:
            existing["studio_url"] = None
        if getattr(args, "studio_client_id", None) is not None:
            existing["studio_client_id"] = args.studio_client_id
        if getattr(args, "studio_persona", None) is not None:
            existing["studio_persona"] = args.studio_persona
        if getattr(args, "studio_callback_port", None) is not None:
            existing["studio_callback_port"] = args.studio_callback_port

        colab_dict = dict(existing.get("colab") or {})
        if args.colab_gpu is not None:
            colab_dict["gpu"] = args.colab_gpu
        if args.clear_gpu:
            colab_dict["gpu"] = None
        if args.colab_auth is not None:
            colab_dict["auth"] = args.colab_auth
        if colab_dict:
            existing["colab"] = colab_dict

        local_dict = dict(existing.get("local") or {})
        if args.local_device is not None:
            local_dict["device"] = args.local_device
        if local_dict:
            existing["local"] = local_dict

        serve_dict = dict(existing.get("docling_serve") or {})
        if args.docling_serve_url is not None:
            serve_dict["url"] = args.docling_serve_url
        if args.docling_serve_api_key is not None:
            serve_dict["api_key"] = args.docling_serve_api_key
        if serve_dict:
            existing["docling_serve"] = serve_dict

        try:
            validated = CliSettings.model_validate(existing)
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(part) for part in err["loc"])
                print(f"Error ({loc}): {err['msg']}", file=sys.stderr)
            return 2
        saved_path = validated.save(config_path)
        print(f"Saved settings to {saved_path}")
        display = validated.model_dump(mode="json")
        for secret_field in ("studio_token", "studio_api_key", "studio_client_secret"):
            display.pop(secret_field, None)
        print(json.dumps(display, indent=2))
        return 0
    return 2


def _add_provider_option_groups(
    parser: argparse.ArgumentParser,
    gpu_choices: tuple[str, ...],
    auth_choices: tuple[str, ...],
) -> None:
    colab_group = parser.add_argument_group("Google Colab provider options (colab)")
    colab_group.add_argument(
        "--colab-gpu",
        "--gpu",
        dest="colab_gpu",
        choices=gpu_choices,
        default=None,
        help="GPU accelerator to request on Colab (T4, L4, G4, H100, A100)",
    )
    colab_group.add_argument(
        "--colab-auth",
        dest="colab_auth",
        choices=auth_choices,
        default=None,
        help="Colab CLI authentication method (oauth2 or adc)",
    )

    local_group = parser.add_argument_group("Local Docling provider options (local)")
    local_group.add_argument(
        "--local-device",
        dest="local_device",
        default=None,
        help="Device override for local Docling (e.g. cpu, cuda, mps)",
    )

    serve_group = parser.add_argument_group("Docling Serve provider options (docling-serve)")
    serve_group.add_argument(
        "--docling-serve-url",
        dest="docling_serve_url",
        default=None,
        help="Base URL of a remote docling-serve instance (e.g. http://gpu-box:5001)",
    )
    serve_group.add_argument(
        "--docling-serve-api-key",
        dest="docling_serve_api_key",
        default=None,
        help="Optional Bearer token / API key for docling-serve",
    )


def _add_studio_auth_options(
    parser: argparse.ArgumentParser,
    *,
    include_ephemeral: bool = True,
) -> None:
    auth_group = parser.add_argument_group("Docling Studio authentication options (OIDC)")
    if include_ephemeral:
        auth_group.add_argument(
            "--studio-token",
            dest="studio_token",
            default=None,
            help="Explicit Bearer token for Docling Studio (overrides cached OIDC token)",
        )
        auth_group.add_argument(
            "--studio-api-key",
            dest="studio_api_key",
            default=None,
            help="Scoped Docling Studio API key (dsk_...) for headless CI/CD authentication",
        )
        auth_group.add_argument(
            "--studio-client-secret",
            dest="studio_client_secret",
            default=None,
            help="OAuth2 client_secret for headless client_credentials grant (pair with --studio-client-id)",
        )
        auth_group.add_argument(
            "--studio-scope",
            dest="studio_scopes",
            default=None,
            help="Optional space- or comma-separated OAuth2 scopes for client_credentials / OIDC auth",
        )
        auth_group.add_argument(
            "--no-browser",
            action="store_true",
            help="Print the OIDC login URL instead of automatically opening a web browser",
        )
    auth_group.add_argument(
        "--studio-client-id",
        dest="studio_client_id",
        default=None,
        help="OIDC client_id override for CLI PKCE login (defaults to /api/auth/config clientId)",
    )
    auth_group.add_argument(
        "--studio-persona",
        dest="studio_persona",
        default=None,
        help="Persona id/email for headless fake-oidc authentication (e.g. alice)",
    )
    auth_group.add_argument(
        "--studio-callback-port",
        dest="studio_callback_port",
        type=int,
        default=None,
        help="Local loopback port for OIDC PKCE callback (default: random ephemeral port)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="docling-studio",
        description="Convert PDFs with pluggable compute providers (Colab, local, docling-serve) and import them into Docling Studio.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="Path to JSON settings file (default: ~/.config/docling-studio/settings.json)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    provider_names = [p.name for p in list_providers()]
    gpu_choices = tuple(g.value for g in ColabGpuType)
    auth_choices = tuple(a.value for a in ColabAuthMethod)

    configure_parser = subparsers.add_parser(
        "configure",
        help="Guided interactive (or flag-based) flow to configure a provider, save defaults, and verify connectivity/auth",
    )
    configure_parser.add_argument(
        "provider_name",
        nargs="?",
        choices=provider_names,
        default=None,
        help="Provider to configure (colab, docling-serve, local); prompted if omitted",
    )
    configure_parser.add_argument(
        "--no-input",
        action="store_true",
        help="Run non-interactively using only passed flags and existing settings",
    )
    configure_parser.add_argument(
        "--no-verify",
        action="store_true",
        help="Skip provider authentication / endpoint health verification after saving",
    )
    configure_parser.add_argument(
        "--studio-url",
        default=None,
        help="Default Docling Studio base URL",
    )
    configure_parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Default number of parallel worker sessions",
    )
    configure_parser.add_argument(
        "--batch-pages",
        type=int,
        default=None,
        help="Default page batch size",
    )
    configure_parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Default directory for saved PDFs and Docling JSONs",
    )
    _add_provider_option_groups(configure_parser, gpu_choices, auth_choices)
    _add_studio_auth_options(configure_parser)
    configure_parser.set_defaults(func=run_configure_flow)

    verify_parser = subparsers.add_parser(
        "verify",
        help="Verify authentication, dependencies, or endpoint reachability for a provider and Studio",
    )
    verify_parser.add_argument(
        "provider_name",
        nargs="?",
        choices=provider_names,
        default=None,
        help="Provider to verify (defaults to the configured default provider)",
    )
    verify_parser.add_argument(
        "--studio-url",
        default=None,
        help="Docling Studio URL to verify (overrides settings/env)",
    )
    _add_provider_option_groups(verify_parser, gpu_choices, auth_choices)
    _add_studio_auth_options(verify_parser)
    verify_parser.set_defaults(func=_cmd_verify)

    login_parser = subparsers.add_parser(
        "login",
        help="Sign in to Docling Studio via OIDC (browser PKCE or fake-oidc persona) and cache credentials",
    )
    login_parser.add_argument(
        "--studio-url",
        default=None,
        help="Docling Studio base URL (overrides settings/env)",
    )
    _add_studio_auth_options(login_parser)
    login_parser.set_defaults(func=_cmd_login)

    logout_parser = subparsers.add_parser(
        "logout",
        help="Clear cached Docling Studio OIDC tokens from local storage",
    )
    logout_parser.add_argument(
        "--studio-url",
        default=None,
        help="Docling Studio base URL to clear (defaults to configured studio_url)",
    )
    logout_parser.add_argument(
        "--all",
        dest="all_studios",
        action="store_true",
        help="Clear cached tokens for all Docling Studio instances",
    )
    logout_parser.set_defaults(func=_cmd_logout)

    convert_parser = subparsers.add_parser(
        "convert",
        help="Convert a PDF with a compute provider and optionally upload to Docling Studio",
    )
    convert_parser.add_argument("pdf", type=Path, help="PDF file to convert")
    convert_parser.add_argument(
        "--provider",
        choices=provider_names,
        default=None,
        help="Compute provider to run Docling (overrides settings/env; default: colab)",
    )
    convert_parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Number of parallel worker sessions to split the PDF across",
    )
    convert_parser.add_argument(
        "--batch-pages",
        type=int,
        default=None,
        help="Convert and save this many pages at a time to limit peak memory use",
    )
    convert_parser.add_argument(
        "--studio-url",
        default=None,
        help="Docling Studio base URL (overrides settings/env)",
    )
    convert_parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory for the saved PDF and Docling JSON (overrides settings/env)",
    )
    _add_provider_option_groups(convert_parser, gpu_choices, auth_choices)
    _add_studio_auth_options(convert_parser)
    convert_parser.set_defaults(func=_cmd_convert)

    import_parser = subparsers.add_parser(
        "import",
        help="Upload a PDF and an existing Docling JSON directly to a Docling Studio instance",
    )
    import_parser.add_argument("pdf", type=Path, help="PDF file to upload")
    import_parser.add_argument(
        "--json",
        type=Path,
        default=None,
        help="Docling JSON file (defaults to <pdf-stem>.docling.json beside the PDF)",
    )
    import_parser.add_argument(
        "--studio-url",
        default=None,
        help="Docling Studio base URL (overrides settings/env)",
    )
    _add_studio_auth_options(import_parser)
    import_parser.set_defaults(func=_cmd_import)

    providers_parser = subparsers.add_parser(
        "providers",
        help="List available PDF conversion providers",
    )
    providers_parser.set_defaults(func=_cmd_providers)

    config_parser = subparsers.add_parser(
        "config",
        help="Inspect or update persistent CLI default settings (backed by pydantic-settings)",
    )
    config_subparsers = config_parser.add_subparsers(dest="config_action", required=True)

    config_show = config_subparsers.add_parser(
        "show",
        help="Show effective CLI settings (merged from env, .env, and settings.json)",
    )
    config_show.set_defaults(func=_cmd_config)

    config_path_cmd = config_subparsers.add_parser(
        "path",
        help="Print the path to the persistent JSON settings file",
    )
    config_path_cmd.set_defaults(func=_cmd_config)

    config_reset = config_subparsers.add_parser(
        "reset",
        help="Remove the persistent JSON settings file and restore built-in defaults",
    )
    config_reset.set_defaults(func=_cmd_config)

    config_set = config_subparsers.add_parser(
        "set",
        help="Persist default values to settings.json",
    )
    config_set.add_argument("--studio-url", help="Default Docling Studio URL")
    config_set.add_argument(
        "--clear-studio-url",
        action="store_true",
        help="Clear the default Docling Studio URL",
    )
    config_set.add_argument(
        "--provider",
        choices=provider_names,
        help="Default conversion provider",
    )
    config_set.add_argument(
        "--workers",
        type=int,
        help="Default number of parallel worker sessions",
    )
    config_set.add_argument(
        "--batch-pages",
        type=int,
        help="Default page batch size",
    )
    config_set.add_argument(
        "--clear-batch-pages",
        action="store_true",
        help="Clear default page batch size",
    )
    config_set.add_argument(
        "--output-dir",
        type=Path,
        help="Default output directory for saved conversions",
    )
    config_set.add_argument(
        "--request-timeout-seconds",
        type=int,
        help="Default HTTP timeout in seconds for Studio requests",
    )
    config_set.add_argument(
        "--clear-gpu",
        action="store_true",
        help="Reset default Colab GPU back to CPU (None)",
    )
    _add_provider_option_groups(config_set, gpu_choices, auth_choices)
    _add_studio_auth_options(config_set, include_ephemeral=False)
    config_set.set_defaults(func=_cmd_config)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
