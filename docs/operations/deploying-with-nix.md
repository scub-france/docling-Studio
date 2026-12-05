# Deploying with Nix and kubenix

The repository is a Nix flake. It ships the part of a Kubernetes deployment
that only depends on Docling Studio: which environment variables exist, sane
limits that agree with each other, probes, storage and security context.
What depends on your cluster stays in your configuration: the ingress, TLS,
an authenticating proxy, network policies.

| Output | What it is |
|--------|------------|
| `kubenixModules.default` (alias `kubenixModules.docling-studio`) | A [kubenix](https://github.com/hall/kubenix) module: options under `docling-studio`, which render a Namespace (optional), a PersistentVolumeClaim, a Deployment and a ClusterIP Service per instance, plus an optional shared Docling Serve. |
| `lib.envFor`, `lib.envAttrsFor`, `lib.evalInstance` | The same instance options as a pure function, for NixOS `oci-containers`, Compose generation or anything else that is not kubenix. Needs only nixpkgs `lib`. |
| `packages.<system>.example-manifests`, `example-serve-manifests` | The rendered YAML of the examples below. |
| `checks.<system>.nix-module` | Evaluation tests of the module: rendered env, limits, and the configurations it must refuse. |

The module renders the single image built by the root `Dockerfile`: nginx on
port 3000 serves the UI and proxies `/api`, `/mcp` and the OAuth discovery
paths to the backend in the same container.

!!! note "Option path"
    The options live at the top level, `docling-studio.*`, not under
    `services.`: kubenix configurations have no `services` namespace, and
    existing configurations already use this path.

## Add the flake input

```nix
{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    kubenix.url = "github:hall/kubenix";
    docling-studio = {
      url = "github:scub-france/Docling-Studio";
      inputs.nixpkgs.follows = "nixpkgs";
      inputs.kubenix.follows = "kubenix";
    };
  };
}
```

Pin a release tag (`github:scub-france/Docling-Studio/v0.8.0`) so the module
and the image you deploy describe the same environment variables.

## Minimal example

```nix
kubenix.evalModules.${system} {
  module = { kubenix, ... }: {
    imports = [
      kubenix.modules.k8s
      inputs.docling-studio.kubenixModules.default
    ];

    docling-studio = {
      enable = true;
      namespace = "docling-studio";
      instances.main = {
        image = "ghcr.io/scub-france/docling-studio:0.8.0-remote";
        conversion.doclingServeUrl = "http://docling-serve.docling-serve.svc.cluster.local:5001";
      };
    };
  };
}
```

This renders `Namespace/docling-studio`, `PersistentVolumeClaim/docling-main-data`,
`Deployment/docling-main` and `Service/docling-main` (port 80 → container
port 3000). The Deployment runs one replica with the `Recreate` strategy (SQLite
on a ReadWriteOnce volume), an `init-storage` container that prepares the
volume's `data`, `uploads` and `cache` subpaths, startup, readiness and
liveness probes on `/api/health`, and drops every capability except the four
the entrypoint needs to start nginx as root and switch to `appuser`.

More examples, used by the tests: [`nix/examples.nix`](https://github.com/scub-france/Docling-Studio/blob/main/nix/examples.nix)
(OIDC with an OAuth-protected `/mcp`, raised limits on the local engine).

## Options

Every option renders one environment variable from
[Configuration](../configuration.md). Options left at `null` render nothing,
so the backend default applies; the limits and paths are always rendered,
because they are the contract.

| Option (under `docling-studio.instances.<name>`) | Variable | Default |
|------|------|------|
| `appVersion` | `APP_VERSION` | the image's |
| `deploymentMode` | `DEPLOYMENT_MODE` | `self-hosted` |
| `conversion.engine` | `CONVERSION_ENGINE` | `remote` (also picks the image tag `latest-remote` / `latest-local`) |
| `conversion.doclingServeUrl` | `DOCLING_SERVE_URL` | the module's Docling Serve when `doclingServe.enable`; otherwise required with `remote` |
| `conversion.apiKeySecretRef` | `DOCLING_SERVE_API_KEY` (secret) | none |
| `conversion.tableMode` | `DEFAULT_TABLE_MODE` | `accurate` |
| `limits.maxUploadMb` | `MAX_FILE_SIZE_MB` | `50` |
| `limits.requestBodyHeadroomMb`, `limits.requestBodyLimitMb` | `NGINX_MAX_BODY_SIZE` | upload + `10` MiB |
| `limits.maxPageCount` | `MAX_PAGE_COUNT` | `0` (unlimited) |
| `limits.rateLimitRpm` | `RATE_LIMIT_RPM` | `100` |
| `limits.conversionTimeoutSeconds` | `CONVERSION_TIMEOUT` | `900` |
| `limits.lockTimeoutSeconds` | `LOCK_TIMEOUT` | `300` |
| `limits.documentTimeoutSeconds` | `DOCUMENT_TIMEOUT` | `120` |
| `limits.maxConcurrentAnalyses` | `MAX_CONCURRENT_ANALYSES` | `3` |
| `limits.batchPageSize` | `BATCH_PAGE_SIZE` | `0` |
| `limits.maxPasteImageMb` | `MAX_PASTE_IMAGE_SIZE_MB` | `10` |
| `limits.mcp.maxReadTokens` | `MCP_MAX_READ_TOKENS` | `4000` |
| `limits.mcp.maxRounds` | `MCP_MAX_ROUNDS` | `5` |
| `limits.resources` | container `resources` | 50m / 256Mi requested, 1 CPU / 2Gi limit |
| `auth.mode` | `AUTH_MODE` | `disabled` |
| `auth.issuer` | `OIDC_ISSUER_URL` | required with `oidc` |
| `auth.clientId` | `OIDC_CLIENT_ID` | backend default |
| `auth.audience` | `OIDC_AUDIENCE` | none |
| `auth.claimPreset` | `OIDC_CLAIM_PRESET` | `standard`; rendered when `auth.mode` or `mcp.auth.mode` uses OIDC |
| `auth.orgIdClaim`, `auth.rolesClaim` | `OIDC_ORG_ID_CLAIM`, `OIDC_ROLES_CLAIM` | none; same rule as `claimPreset` |
| `mcp.enable` | `MCP_ENABLED` | `true` |
| `mcp.allowedHosts` | `MCP_ALLOWED_HOSTS` | loopback only |
| `mcp.studioBaseUrl` | `MCP_STUDIO_BASE_URL` | none |
| `mcp.appsEnabled`, `mcp.citationCard` | `MCP_APPS_ENABLED`, `MCP_CITATION_CARD` | `true`, `false` |
| `mcp.auth.mode` | `MCP_AUTH_MODE` | `none` |
| `mcp.auth.resourceUrl` | `MCP_RESOURCE_URL` | required with `oidc` |
| `mcp.auth.issuer` | `MCP_OIDC_ISSUER_URL` | `auth.issuer` |
| `mcp.auth.audience` or `mcp.auth.audienceSecretRef` | `MCP_OIDC_AUDIENCE` | none |
| `mcp.auth.requiredRole` | `MCP_REQUIRED_ROLE` | none |
| `askMode` | `ASK_MODE` | `hidden` |
| `reasoning.enable`, `reasoning.ollamaHost`, `reasoning.modelId`, `reasoning.maxIterations` | `REASONING_ENABLED`, `OLLAMA_HOST`, `REASONING_MODEL_ID`, `REASONING_MAX_ITERATIONS` | off |
| `analysisEditor` | `ANALYSIS_EDITOR_ENABLED` | `true` |
| `features.ragPipeline`, `features.studioMode` | `RAG_PIPELINE_ENABLED`, `STUDIO_MODE_ENABLED` | `true`, `false` |
| `features.{inspectMode, linkedMode, chunking, ingestion, graphView, analysisImport, pasteImage, adminConfigWrite, disclaimerBanner}` | `INSPECT_MODE_ENABLED`, `LINKED_MODE_ENABLED`, `CHUNKING_ENABLED`, `INGESTION_ENABLED`, `GRAPH_VIEW_ENABLED`, `ANALYSIS_IMPORT_ENABLED`, `PASTE_IMAGE_ENABLED`, `ADMIN_CONFIG_WRITE_ENABLED`, `DISCLAIMER_BANNER_ENABLED` | `null`: backend default |
| `featureFlags.rules` | `FEATURE_FLAGS_RULES_PATH` | none; rendered as ConfigMap `<fullname>-feature-flags`, mounted read-only at `/etc/docling-studio/feature-flags/rules.json` |
| `featureFlags.rulesPath` | `FEATURE_FLAGS_RULES_PATH` | none; a file you mount yourself |
| `docsUiStrategy` | `DOCS_UI_STRATEGY` | `unified` |
| `storeSecretKeySecretRef` | `STORE_SECRET_KEY` (secret) | none |
| `googleDrive.mode` | `GOOGLE_DRIVE_MODE` | `disabled` (the other Drive variables render only when it is not) |
| `googleDrive.enable` | `GOOGLE_DRIVE_ENABLED` | `false` |
| `googleDrive.clientId` | `GOOGLE_DRIVE_CLIENT_ID` | none |
| `googleDrive.clientSecretSecretRef` | `GOOGLE_DRIVE_CLIENT_SECRET` (secret) | none |
| `googleDrive.scopes` | `GOOGLE_DRIVE_SCOPES` | backend default |
| `apiAllowedHosts` | `API_ALLOWED_HOSTS` | none (no check) |
| `corsOrigins` | `CORS_ORIGINS` | backend default |
| — | `UPLOAD_DIR`, `DB_PATH` | `/app/uploads`, `/app/data/docling_studio.db` on the PVC |

Other options: `image`, `imagePullPolicy`, `fullname` (default `docling-<name>`;
the PVC is `<fullname>-data`), `namespace`, `servicePort` (80),
`storage.size` (10Gi), `storage.storageClass`, `securityContext`,
`podSecurityContext`, `extraPodSpec` (node selectors, tolerations) and
`extraEnv`.

No typed option, set them with `extraEnv` if you need them:
`PASTE_ALLOWED_IMAGE_TYPES`, `MAX_FILE_SIZE` (Docling-level byte cap),
`LLM_PROVIDER_TYPE` (only `ollama` works), `DEFAULT_EMBEDDER`, and the
deprecated ingestion variables `EMBEDDING_URL`, `EMBEDDING_DIMENSION`,
`OPENSEARCH_URL`, `NEO4J_URI`, `NEO4J_USER` and `NEO4J_PASSWORD` (the password
through `valueFrom.secretKeyRef`).

Secrets are only accepted as references (`{ name; key; }`, rendered as
`valueFrom.secretKeyRef`). `extraEnv` takes any other variable, but evaluation
fails when it sets a variable a typed option manages, or puts a
password, secret, key or token in plain `value`.

## Checks at evaluation time

Evaluation fails, with the instance and the option named, when:

- the request body limit is below `limits.maxUploadMb`, or finite while the upload size is unlimited;
- the timeouts break `documentTimeoutSeconds < lockTimeoutSeconds < conversionTimeoutSeconds` (the backend would refuse to start);
- `conversion.engine = "remote"` has no Docling Serve: neither `doclingServeUrl` nor `docling-studio.doclingServe.enable` (the backend would fall back to `http://localhost:5001`, where nothing listens in the pod);
- `doclingServe.maxSyncWaitSeconds` is below the `conversionTimeoutSeconds` of an instance using it, or `doclingServe.maxFileSizeBytes` below its upload size;
- `auth.mode = "oidc"` has no issuer; `auth.mode = "fake-oidc"` is set without `auth.allowFakeOidc = true` (development only);
- `mcp.auth.mode = "oidc"` has no `resourceUrl` (absolute `https`, `http` only on localhost, no query or fragment), or no issuer (`mcp.auth.issuer` or `auth.issuer`);
- with `mcp.auth.mode = "oidc"`, `mcp.allowedHosts` does not contain the `resourceUrl` host exactly: `/mcp` would answer `421` to every valid token. `studio.example.com:*` only matches requests that carry a port, so it does not cover port 443;
- both `mcp.auth.audience` and `mcp.auth.audienceSecretRef` are set;
- `limits.maxPasteImageMb` is above the request body limit;
- `googleDrive.mode = "google"` lacks `clientId`, `clientSecretSecretRef` or `storeSecretKeySecretRef` (Drive tokens are sealed with `STORE_SECRET_KEY`);
- `featureFlags.rules` has no `flags` attribute set, or both `rules` and `rulesPath` are set;
- neither `features.ragPipeline` nor `features.studioMode` is on.

It warns when `/mcp` is unauthenticated (`mcp.auth.mode = "none"`) while
`mcp.allowedHosts` accepts a host other than loopback: anyone who reaches it
reads every document. It also warns on `googleDrive.mode = "fake"` (a
development fixture) and on a `doclingServe` no instance uses.

kubenix has no `assertions` or `warnings` options:

- a failed assertion fails the evaluation of the manifests, with every failed message listed;
- warnings are **not printed** by the module. They are collected in
  `docling-studio.warnings` (instances and Docling Serve) and the consumer
  forwards them, so each prints once. In a NixOS configuration that evaluates
  kubenix:

  ```nix
  warnings = kubenixEval.config.docling-studio.warnings;
  assertions = kubenixEval.config.docling-studio.assertions;  # optional: NixOS-style report
  ```

`lib.envFor` (no module system around it) prints the warnings with `lib.warn` instead.

## What each instance exports

`config.docling-studio.instances.<name>.outputs` is read-only and is what your
ingress layer should derive from instead of repeating values:

| Output | Example | Use |
|--------|---------|-----|
| `serviceName`, `namespace`, `servicePort`, `serviceHost`, `serviceUrl` | `docling-main`, …, `80`, `docling-main.docling-studio.svc.cluster.local` | Ingress backend, auth proxy upstream. |
| `labels`, `selectorLabels`, `pvcName`, `containerPort`, `healthPath` | | Network policies, monitors, backups. |
| `maxUploadBytes` | `52428800` | |
| `requestBodyLimitBytes`, `requestBodyLimitMb`, `nginxMaxBodySize` | `62914560`, `60`, `"60M"` | Ingress body limits (`0` = unlimited). |
| `proxyTimeoutSeconds` | `900` | Read timeouts of the layers in front (uploads, MCP streams). |
| `streamingPaths` | `[ "/mcp" ]` | Paths to serve without response buffering. |
| `selfAuthenticatedPaths` | `[ "/mcp" "/.well-known/oauth-protected-resource" "/.well-known/oauth-authorization-server" ]` with `mcp.auth.mode = "oidc"`, else `[ ]` | Paths an authenticating proxy must let through: Studio checks the tokens itself. |
| `env`, `assertions`, `warnings`, `failedAssertions` | | Debugging, other runtimes. |

## What you add

- **Ingress and TLS** to `outputs.serviceName:outputs.servicePort`. Do not
  buffer `outputs.streamingPaths`, and give the routes a timeout of at least
  `outputs.proxyTimeoutSeconds`. claude.ai only connects to MCP servers on
  port 443.
- **Authentication for the UI.** With `auth.mode = "disabled"`, Studio's
  routes are open: put an authenticating proxy (oauth2-proxy, your ingress's
  forward auth) in front, and route `outputs.selfAuthenticatedPaths` around it
  straight to the Service. Match each of those paths exactly and as a prefix
  of `<path>/`, so `/mcp` does not also match `/mcpfoo`.
- **The public host in `mcp.allowedHosts`** (and in `apiAllowedHosts` if you
  turn that check on), and `mcp.studioBaseUrl` for citation links.
- **The Secrets** the `*SecretRef` options point to (`conversion.apiKeySecretRef`,
  `mcp.auth.audienceSecretRef`, `storeSecretKeySecretRef`,
  `googleDrive.clientSecretSecretRef`). Keep `STORE_SECRET_KEY` stable: rotating it
  invalidates every credential sealed with it.
- **Docling Serve** for the remote engine, unless you enable `doclingServe` (below).

## Docling Serve

The `remote` image converts through [Docling Serve](https://github.com/docling-project/docling-serve).
If none runs in the cluster, the module can run one:

```nix
docling-studio = {
  enable = true;
  doclingServe = {
    enable = true;
    apiKeySecretRef = { name = "docling-serve"; key = "api-key"; };  # optional
  };
  instances.main = { };          # remote engine, no doclingServeUrl: uses it
  instances.staging = { };       # shares the same Serve
};
```

It renders `Deployment/docling-serve` and `Service/docling-serve` (port 5001)
in `docling-studio.namespace`. One Serve for the module rather than one per
instance: it keeps its models in memory (GiBs) and the requests are
stateless, so instances share it. An instance with
`conversion.engine = "remote"` and no `conversion.doclingServeUrl` uses it,
and gets its URL and, by default, its API key. Setting `doclingServeUrl`
points an instance elsewhere.

| Option (under `docling-studio.doclingServe`) | Variable | Default |
|------|------|------|
| `image` | | `quay.io/docling-project/docling-serve-cpu:v1.37.0`, the version `docker-compose.yml` runs |
| `replicas` | | `1` (each replica loads its own models) |
| `resources` | | 1 CPU / 2Gi requested, 4 CPU / 6Gi limit |
| `numWorkers` | `DOCLING_SERVE_ENG_LOC_NUM_WORKERS` | `2` conversions at once; others queue |
| `maxSyncWaitSeconds` | `DOCLING_SERVE_MAX_SYNC_WAIT` | the longest `conversionTimeoutSeconds` of the instances using it |
| `maxDocumentTimeoutSeconds` | `DOCLING_SERVE_MAX_DOCUMENT_TIMEOUT` | `maxSyncWaitSeconds` |
| `maxFileSizeBytes` | `DOCLING_SERVE_MAX_FILE_SIZE` | the largest `limits.maxUploadMb` of those instances, in bytes; unset if one is unlimited |
| `maxNumPages` | `DOCLING_SERVE_MAX_NUM_PAGES` | the largest `limits.maxPageCount`; unset if one is unlimited |
| `loadModelsAtBoot` | `DOCLING_SERVE_LOAD_MODELS_AT_BOOT` | `true` |
| `artifactsPath` | `DOCLING_SERVE_ARTIFACTS_PATH` | the image's, where its models are baked in |
| `ompNumThreads` | `OMP_NUM_THREADS` | Docling's default |
| `apiKeySecretRef` | `DOCLING_SERVE_API_KEY` (secret), also on the instances that use it | none |
| `name`, `namespace`, `imagePullPolicy`, `nodeSelector`, `tolerations`, `affinity`, `extraEnv` | | |

Why the wait matters: Studio posts to Serve's synchronous
`/v1/convert/file` and waits up to its `CONVERSION_TIMEOUT`, but Serve gives
up on a synchronous request after `DOCLING_SERVE_MAX_SYNC_WAIT`, 120 seconds by
default, and answers `504`. The module aligns the two, and fails evaluation if
you set the wait lower. Time spent queued behind `numWorkers` counts against
it.

Probes: the startup and readiness probes run the same check as the
`docker-compose.yml` healthcheck, an empty `POST /v1/convert/file` (with the
API key when one is set) that answers `404` until the conversion pipeline is
ready and `400`/`405`/`422` once it is. The startup probe allows 10 minutes
for the models to load. Liveness is `GET /livez`. The pod runs as the image's
non-root user, with every capability dropped.

`docling-studio.doclingServe.outputs` gives `serviceName`, `namespace`,
`serviceHost`, `servicePort`, `serviceUrl` and `consumers` (the instances using it).

## Request size, from the edge to the backend

An upload crosses every layer in front of the backend, and the smallest limit
wins with an error that does not say which layer refused it.

```mermaid
flowchart LR
    Client --> Edge("Edge proxy / CDN") --> Ingress --> Proxy("Auth proxy (optional)") --> Nginx("nginx in the pod<br/>NGINX_MAX_BODY_SIZE") --> Backend("Backend<br/>MAX_FILE_SIZE_MB")
```

| Layer | Limit | Set from |
|-------|-------|----------|
| Backend | `MAX_FILE_SIZE_MB` (MiB, per file; `413` with "File too large") | `limits.maxUploadMb` |
| Docling Serve (remote engine) | `DOCLING_SERVE_MAX_FILE_SIZE`, `DOCLING_SERVE_MAX_NUM_PAGES` | derived from the instances using the module's Serve |
| nginx in the pod | `client_max_body_size` on `/api/` | `NGINX_MAX_BODY_SIZE` = `outputs.nginxMaxBodySize` (upload + headroom for the multipart envelope) |
| Auth proxy | its own body or buffer limit, and an upstream timeout (oauth2-proxy: `--upstream-timeout`, 30s by default) | `outputs.requestBodyLimitBytes`, `outputs.proxyTimeoutSeconds` |
| Ingress | body limit or request buffering (e.g. a buffering middleware's `maxRequestBodyBytes`) | `outputs.requestBodyLimitBytes` |
| Edge proxy / CDN | the plan's maximum request size | check that it is ≥ `outputs.requestBodyLimitBytes` |

Each layer in front of nginx should allow at least `requestBodyLimitBytes`, so
that the backend, which gives a clear message, is the one that refuses a file
that is too big.

## Without kubenix

`lib.envFor` evaluates the same options and checks, then returns the
Kubernetes env list; `lib.envAttrsFor` splits it into plain values and secret
references for runtimes without `valueFrom`:

```nix
let
  env = inputs.docling-studio.lib.envAttrsFor {
    name = "main";
    settings = {
      conversion.doclingServeUrl = "http://127.0.0.1:5001";
      limits.maxUploadMb = 100;
    };
  };
in {
  virtualisation.oci-containers.containers.docling-studio = {
    image = "ghcr.io/scub-france/docling-studio:0.8.0-remote";
    environment = env.plain;   # NGINX_MAX_BODY_SIZE = "110M", ...
    # env.secrets: { DOCLING_SERVE_API_KEY = { name; key; }; } to map onto environmentFiles
  };
}
```

## Public access with Zitadel

For a public host with oauth2-proxy in front of the UI and OAuth-protected
`/mcp`, see [Deploy with Zitadel](deploying-with-zitadel.md).

## Check and render

```bash
nix flake check                        # evaluation tests
nix build .#example-manifests && cat result
nix build .#example-serve-manifests && cat result
```
