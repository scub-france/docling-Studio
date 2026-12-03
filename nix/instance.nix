# One Docling Studio instance: its typed options and the read-only `outputs`
# derived from them (env vars, limits, names). Shared by the kubenix module and
# by `lib.evalInstance` / `lib.envFor` for non-kubenix consumers.
#
# Every option maps to an environment variable documented in
# docs/configuration.md and read by document-parser/infra/settings.py.
# docs/operations/deploying-with-nix.md has the full mapping table.
{ defaultNamespace ? "docling-studio"
  # { url; apiKeySecretRef; } of the module's Docling Serve, when enabled.
, serve ? null
}:
{ name, config, lib, ... }:

let
  inherit (lib) mkOption types literalExpression;

  secretRef = types.submodule {
    options = {
      name = mkOption {
        type = types.str;
        description = "Name of the Kubernetes Secret.";
      };
      key = mkOption {
        type = types.str;
        description = "Key inside the Secret.";
      };
    };
  };

  mkSecretRefOption = envName: mkOption {
    type = types.nullOr secretRef;
    default = null;
    example = { name = "docling-studio"; key = envName; };
    description = "Secret holding `${envName}` (rendered as `valueFrom.secretKeyRef`).";
  };

  mkNullStr = description: mkOption {
    type = types.nullOr types.str;
    default = null;
    inherit description;
  };

  mib = 1024 * 1024;
  lim = config.limits;
  bodyLimitMb =
    if lim.requestBodyLimitMb != null then lim.requestBodyLimitMb
    else if lim.maxUploadMb == 0 then 0
    else lim.maxUploadMb + lim.requestBodyHeadroomMb;

  checks = import ./checks.nix { inherit lib; } { inherit name config; };
in
{
  options = {
    enable = mkOption {
      type = types.bool;
      default = true;
      description = "Whether to render this instance.";
    };

    fullname = mkOption {
      type = types.str;
      default = "docling-${name}";
      defaultText = literalExpression ''"docling-''${name}"'';
      description = ''
        Base name of the Deployment, Service and `app` label; the PVC is
        `<fullname>-data`. Changing it on a running instance orphans its PVC.
      '';
    };

    namespace = mkOption {
      type = types.str;
      default = defaultNamespace;
      defaultText = literalExpression "config.docling-studio.namespace";
      description = "Namespace of this instance's resources.";
    };

    image = mkOption {
      type = types.str;
      default = "ghcr.io/scub-france/docling-studio:latest-${config.conversion.engine}";
      defaultText = literalExpression ''"ghcr.io/scub-france/docling-studio:latest-''${conversion.engine}"'';
      description = ''
        Single image built from the root `Dockerfile` (nginx on port 3000 in
        front of the backend). Pin a version tag or digest in production.
      '';
    };

    imagePullPolicy = mkOption {
      type = types.enum [ "Always" "IfNotPresent" "Never" ];
      default = "IfNotPresent";
      description = "Image pull policy.";
    };

    appVersion = mkNullStr "APP_VERSION shown in the app. Null keeps the version baked into the image.";

    servicePort = mkOption {
      type = types.port;
      default = 80;
      description = "Port of the ClusterIP Service (targets the container's `http` port, 3000).";
    };

    deploymentMode = mkOption {
      type = types.enum [ "self-hosted" "huggingface" ];
      default = "self-hosted";
      description = "DEPLOYMENT_MODE.";
    };

    storage = {
      size = mkOption {
        type = types.str;
        default = "10Gi";
        description = "Size of the PVC holding the SQLite DB, uploads and model cache.";
      };
      storageClass = mkNullStr "StorageClass of the PVC. Null uses the cluster default.";
    };

    limits = {
      maxUploadMb = mkOption {
        type = types.ints.unsigned;
        default = 50;
        description = "MAX_FILE_SIZE_MB: largest upload in MiB, enforced by the backend. 0 = unlimited.";
      };
      requestBodyHeadroomMb = mkOption {
        type = types.ints.unsigned;
        default = 10;
        description = ''
          MiB added to `maxUploadMb` for the multipart envelope; the sum is the
          request body limit (NGINX_MAX_BODY_SIZE and `outputs.requestBodyLimitBytes`).
        '';
      };
      requestBodyLimitMb = mkOption {
        type = types.nullOr types.ints.unsigned;
        default = null;
        description = ''
          Explicit request body limit in MiB, replacing `maxUploadMb + requestBodyHeadroomMb`.
          0 = unlimited. Must be >= `maxUploadMb`.
        '';
      };
      maxPageCount = mkOption {
        type = types.ints.unsigned;
        default = 0;
        description = "MAX_PAGE_COUNT: most pages per PDF. 0 = unlimited.";
      };
      rateLimitRpm = mkOption {
        type = types.ints.unsigned;
        default = 100;
        description = ''
          RATE_LIMIT_RPM: requests per minute per client address as the backend
          sees it (behind the bundled nginx, all clients share it). 0 = off.
        '';
      };
      conversionTimeoutSeconds = mkOption {
        type = types.ints.positive;
        default = 900;
        description = "CONVERSION_TIMEOUT: seconds before an analysis is stopped.";
      };
      lockTimeoutSeconds = mkOption {
        type = types.ints.positive;
        default = 300;
        description = "LOCK_TIMEOUT. Must be < conversionTimeoutSeconds.";
      };
      documentTimeoutSeconds = mkOption {
        type = types.ints.positive;
        default = 120;
        description = "DOCUMENT_TIMEOUT. Must be < lockTimeoutSeconds.";
      };
      maxConcurrentAnalyses = mkOption {
        type = types.ints.positive;
        default = 3;
        description = "MAX_CONCURRENT_ANALYSES.";
      };
      maxPasteImageMb = mkOption {
        type = types.ints.unsigned;
        default = 10;
        description = "MAX_PASTE_IMAGE_SIZE_MB: clipboard-paste image limit in MiB. 0 = unlimited. Must fit in the request body limit.";
      };
      batchPageSize = mkOption {
        type = types.ints.unsigned;
        default = 0;
        description = "BATCH_PAGE_SIZE: local engine only, pages per conversion batch. 0 = one pass.";
      };
      mcp = {
        maxReadTokens = mkOption {
          type = types.ints.positive;
          default = 4000;
          description = "MCP_MAX_READ_TOKENS: ceiling on one MCP read (bootstrap default, Settings can override).";
        };
        maxRounds = mkOption {
          type = types.ints.between 1 20;
          default = 5;
          description = "MCP_MAX_ROUNDS: Chunkless RAG round cap (bootstrap default, Settings can override).";
        };
      };
      resources = mkOption {
        type = types.nullOr types.attrs;
        default = {
          requests = { cpu = "50m"; memory = "256Mi"; };
          limits = { cpu = "1000m"; memory = "2Gi"; };
        };
        description = ''
          Container resources. The `remote` image is light; the `local` image
          runs Docling in-process and needs several GiB per concurrent analysis.
        '';
      };
    };

    conversion = {
      engine = mkOption {
        type = types.enum [ "local" "remote" ];
        default = "remote";
        description = "CONVERSION_ENGINE. Also picks the default image tag.";
      };
      doclingServeUrl = mkOption {
        type = types.nullOr types.str;
        default = if serve != null && config.conversion.engine == "remote" then serve.url else null;
        defaultText = literalExpression "docling-studio.doclingServe.outputs.serviceUrl when doclingServe is enabled and engine = \"remote\", else null";
        description = ''
          DOCLING_SERVE_URL. Required with the remote engine: set it, or enable
          `docling-studio.doclingServe`, which this then defaults to.
        '';
      };
      apiKeySecretRef = mkSecretRefOption "DOCLING_SERVE_API_KEY" // {
        default =
          if serve != null && config.conversion.doclingServeUrl == serve.url
          then serve.apiKeySecretRef else null;
        defaultText = literalExpression "docling-studio.doclingServe.apiKeySecretRef when this instance uses that Serve";
      };
      tableMode = mkOption {
        type = types.enum [ "accurate" "fast" ];
        default = "accurate";
        description = "DEFAULT_TABLE_MODE.";
      };
    };

    auth = {
      mode = mkOption {
        type = types.enum [ "disabled" "oidc" "fake-oidc" ];
        default = "disabled";
        description = ''
          AUTH_MODE. `fake-oidc` is a development mode that accepts unsigned
          tokens; it is refused unless `allowFakeOidc` is set.
        '';
      };
      allowFakeOidc = mkOption {
        type = types.bool;
        default = false;
        description = "Development only: allow `auth.mode = \"fake-oidc\"`.";
      };
      issuer = mkNullStr "OIDC_ISSUER_URL. Required with `mode = \"oidc\"`.";
      clientId = mkNullStr "OIDC_CLIENT_ID (backend default: docling-studio).";
      audience = mkNullStr "OIDC_AUDIENCE. Null: audience not checked.";
      claimPreset = mkOption {
        type = types.enum [ "standard" "zitadel" ];
        default = "standard";
        description = "OIDC_CLAIM_PRESET.";
      };
      orgIdClaim = mkNullStr "OIDC_ORG_ID_CLAIM (overrides the preset).";
      rolesClaim = mkNullStr "OIDC_ROLES_CLAIM (overrides the preset).";
    };

    mcp = {
      enable = mkOption {
        type = types.bool;
        default = true;
        description = "MCP_ENABLED: mount the HTTP MCP server at /mcp.";
      };
      allowedHosts = mkOption {
        type = types.listOf types.str;
        default = [ "127.0.0.1:*" "localhost:*" "[::1]:*" ];
        example = [ "studio.example.com" "127.0.0.1:*" "localhost:*" "[::1]:*" ];
        description = ''
          MCP_ALLOWED_HOSTS: Host header patterns accepted on /mcp (DNS-rebinding
          protection, not authentication). Add the public host clients use.
        '';
      };
      studioBaseUrl = mkNullStr "MCP_STUDIO_BASE_URL: base of citation deep links, e.g. https://studio.example.com.";
      appsEnabled = mkOption {
        type = types.bool;
        default = true;
        description = "MCP_APPS_ENABLED.";
      };
      citationCard = mkOption {
        type = types.bool;
        default = false;
        description = "MCP_CITATION_CARD.";
      };
      auth = {
        mode = mkOption {
          type = types.enum [ "none" "oidc" ];
          default = "none";
          description = ''
            MCP_AUTH_MODE. `none`: /mcp is unauthenticated. `oidc`: /mcp is an
            OAuth protected resource accepting Bearer JWTs from the issuer.
          '';
        };
        resourceUrl = mkNullStr "MCP_RESOURCE_URL: canonical https URL of /mcp, e.g. https://studio.example.com/mcp.";
        issuer = mkOption {
          type = types.nullOr types.str;
          default = config.auth.issuer;
          defaultText = literalExpression "auth.issuer";
          description = "MCP_OIDC_ISSUER_URL. Defaults to `auth.issuer`.";
        };
        audience = mkNullStr "MCP_OIDC_AUDIENCE as a literal (an audience is not a secret).";
        audienceSecretRef = mkSecretRefOption "MCP_OIDC_AUDIENCE";
        requiredRole = mkNullStr "MCP_REQUIRED_ROLE. Null: any valid token.";
      };
    };

    askMode = mkOption {
      type = types.enum [ "hidden" "visible" ];
      default = "hidden";
      description = "ASK_MODE.";
    };

    reasoning = {
      enable = mkOption {
        type = types.bool;
        default = false;
        description = "REASONING_ENABLED (needs an image built with WITH_REASONING=true).";
      };
      ollamaHost = mkNullStr "OLLAMA_HOST.";
      modelId = mkNullStr "REASONING_MODEL_ID.";
      maxIterations = mkOption {
        type = types.nullOr (types.ints.between 1 20);
        default = null;
        description = "REASONING_MAX_ITERATIONS (bootstrap default, Settings can override).";
      };
    };

    docsUiStrategy = mkOption {
      type = types.enum [ "unified" "separated" ];
      default = "unified";
      description = "DOCS_UI_STRATEGY: Documents/Analyses UI layout.";
    };

    storeSecretKeySecretRef = mkSecretRefOption "STORE_SECRET_KEY" // {
      description = ''
        Secret holding STORE_SECRET_KEY, the Fernet key that seals stored
        credentials (store passwords, Google Drive tokens). Required with
        `googleDrive.mode = "google"`; it must never change once used.
      '';
    };

    googleDrive = {
      mode = mkOption {
        type = types.enum [ "disabled" "fake" "google" ];
        default = "disabled";
        description = ''
          GOOGLE_DRIVE_MODE. `google` uses the live Drive API and needs
          `clientId`, `clientSecretSecretRef` and `storeSecretKeySecretRef`;
          `fake` is an in-memory fixture for development.
        '';
      };
      enable = mkOption {
        type = types.bool;
        default = false;
        description = "GOOGLE_DRIVE_ENABLED: bootstrap default of the `integrations.google_drive` flag.";
      };
      clientId = mkNullStr "GOOGLE_DRIVE_CLIENT_ID (OAuth client ID, not a secret).";
      clientSecretSecretRef = mkSecretRefOption "GOOGLE_DRIVE_CLIENT_SECRET";
      scopes = mkOption {
        type = types.nullOr (types.listOf types.str);
        default = null;
        description = "GOOGLE_DRIVE_SCOPES. Null keeps the backend default (drive.readonly, openid, email, profile).";
      };
    };

    featureFlags = {
      rules = mkOption {
        type = types.nullOr types.attrs;
        default = null;
        description = ''
          OpenFeature per-org/user/role targeting rules. Rendered as a
          ConfigMap `<fullname>-feature-flags`, mounted read-only, and passed
          as FEATURE_FLAGS_RULES_PATH.
        '';
      };
      rulesPath = mkNullStr ''
        FEATURE_FLAGS_RULES_PATH to a file you mount yourself. Use `rules`
        instead to let the module render and mount it.
      '';
    };

    analysisEditor = mkOption {
      type = types.bool;
      default = true;
      description = "ANALYSIS_EDITOR_ENABLED.";
    };

    features = {
      ragPipeline = mkOption {
        type = types.bool;
        default = true;
        description = "RAG_PIPELINE_ENABLED: the Docs and Runs pages.";
      };
      studioMode = mkOption {
        type = types.bool;
        default = false;
        description = "STUDIO_MODE_ENABLED: the older Studio pages (deprecated).";
      };
    } // lib.mapAttrs
      (opt: env: mkOption {
        type = types.nullOr types.bool;
        default = null;
        description = "${env} (bootstrap default of an OpenFeature switch). Null keeps the backend default.";
      })
      (import ./feature-switches.nix);

    apiAllowedHosts = mkOption {
      type = types.listOf types.str;
      default = [ ];
      description = "API_ALLOWED_HOSTS: Host allow-list for /api. Empty: no check.";
    };

    corsOrigins = mkOption {
      type = types.nullOr (types.listOf types.str);
      default = null;
      description = "CORS_ORIGINS. Null keeps the backend default (only needed when the UI is served elsewhere).";
    };

    extraEnv = mkOption {
      type = types.listOf types.attrs;
      default = [ ];
      example = [{ name = "STORE_SECRET_KEY"; valueFrom.secretKeyRef = { name = "docling-studio"; key = "store-secret-key"; }; }];
      description = ''
        Extra container env entries (Kubernetes EnvVar form). Variables the
        typed options manage are rejected; secrets must use `valueFrom`.
      '';
    };

    securityContext = mkOption {
      type = types.attrs;
      default = {
        allowPrivilegeEscalation = false;
        capabilities = {
          drop = [ "ALL" ];
          # The entrypoint starts nginx as root, then drops to `appuser` with su.
          add = [ "CHOWN" "SETUID" "SETGID" "DAC_OVERRIDE" ];
        };
      };
      description = "securityContext of the main container.";
    };

    podSecurityContext = mkOption {
      type = types.attrs;
      default = { seccompProfile.type = "RuntimeDefault"; };
      description = "securityContext of the pod.";
    };

    extraPodSpec = mkOption {
      type = types.attrs;
      default = { };
      example = { nodeSelector."kubernetes.io/arch" = "amd64"; };
      description = "Merged into the pod spec (nodeSelector, tolerations, ...).";
    };

    outputs = mkOption {
      type = types.attrs;
      readOnly = true;
      description = ''
        Derived values for the layers the consumer adds (ingress, auth proxy,
        edge checks): names, ports, body limits, MCP paths, env, assertions.
      '';
    };
  };

  config.outputs = rec {
    inherit (config) fullname namespace servicePort;
    serviceName = config.fullname;
    containerPort = 3000;
    serviceHost = "${serviceName}.${namespace}.svc.cluster.local";
    serviceUrl = "http://${serviceHost}:${toString config.servicePort}";
    pvcName = "${config.fullname}-data";
    selectorLabels = { app = config.fullname; };
    labels = selectorLabels // {
      "app.kubernetes.io/name" = "docling-studio";
      "app.kubernetes.io/instance" = name;
    };
    healthPath = "/api/health";

    maxUploadBytes = lim.maxUploadMb * mib;
    requestBodyLimitMb = bodyLimitMb;
    maxPasteImageBytes = lim.maxPasteImageMb * mib;
    # 0 means unlimited, as in nginx.
    requestBodyLimitBytes = bodyLimitMb * mib;
    nginxMaxBodySize = if bodyLimitMb == 0 then "0" else "${toString bodyLimitMb}M";
    # The longest a request may legitimately take (uploads, MCP streams).
    proxyTimeoutSeconds = lim.conversionTimeoutSeconds;

    # Paths that stream (no response buffering at the ingress).
    streamingPaths = lib.optional config.mcp.enable "/mcp";
    # Paths the app authenticates itself, which an auth proxy in front must let through.
    selfAuthenticatedPaths = lib.optionals (config.mcp.enable && config.mcp.auth.mode == "oidc") [
      "/mcp"
      "/.well-known/oauth-protected-resource"
      "/.well-known/oauth-authorization-server"
    ];

    # Module-rendered feature-flag rules: ConfigMap name, mount dir, file path.
    featureFlagsConfigMap = if config.featureFlags.rules == null then null else "${config.fullname}-feature-flags";
    featureFlagsMountPath = "/etc/docling-studio/feature-flags";
    featureFlagsRulesPath =
      if config.featureFlags.rules != null then "${featureFlagsMountPath}/rules.json"
      else config.featureFlags.rulesPath;

    env = import ./env.nix { inherit lib; } config;
    inherit (checks) assertions warnings;
    failedAssertions = map (a: a.message) (lib.filter (a: !a.assertion) checks.assertions);
  };
}
