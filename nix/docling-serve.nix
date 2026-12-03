# Optional Docling Serve for the `remote` conversion engine:
# `docling-studio.doclingServe` -> one Deployment + ClusterIP Service.
#
# One Serve for the whole module rather than one per instance: Serve keeps its
# models in memory (GiBs), and every Studio instance sends it the same kind of
# stateless request, so several instances share it. Instances with
# `conversion.engine = "remote"` and no `conversion.doclingServeUrl` use it.
# Its limits are derived from those instances: Studio calls the synchronous
# `/v1/convert/file`, which Serve aborts with a 504 after
# DOCLING_SERVE_MAX_SYNC_WAIT (120 s by default), so that wait follows the
# longest CONVERSION_TIMEOUT among them.
{ config, lib, ... }:

let
  inherit (lib) mkOption mkEnableOption types literalExpression optional optionals
    filterAttrs attrValues attrNames concatStringsSep;

  cfg = config.docling-studio;
  serve = cfg.doclingServe;
  port = 5001;
  mib = 1024 * 1024;

  serviceHost = "${serve.name}.${serve.namespace}.svc.cluster.local";
  serviceUrl = "http://${serviceHost}:${toString port}";

  # Instances that send their conversions to this Serve.
  consumers = filterAttrs
    (_: i: i.enable && i.conversion.engine == "remote" && i.conversion.doclingServeUrl == serviceUrl)
    cfg.instances;
  consumerList = attrValues consumers;
  maxOf = f: lib.foldl' lib.max 0 (map f consumerList);
  anyUnlimited = f: lib.any (i: f i == 0) consumerList;

  derived = {
    maxSyncWaitSeconds = if consumerList == [ ] then 900 else maxOf (i: i.limits.conversionTimeoutSeconds);
    maxFileSizeBytes =
      if consumerList == [ ] || anyUnlimited (i: i.limits.maxUploadMb) then null
      else maxOf (i: i.limits.maxUploadMb) * mib;
    maxNumPages =
      if consumerList == [ ] || anyUnlimited (i: i.limits.maxPageCount) then null
      else maxOf (i: i.limits.maxPageCount);
  };

  plain = name: value: { inherit name; value = toString value; };
  ifSet = name: value: optional (value != null) (plain name value);

  env =
    [
      (plain "DOCLING_SERVE_MAX_SYNC_WAIT" serve.maxSyncWaitSeconds)
      (plain "DOCLING_SERVE_MAX_DOCUMENT_TIMEOUT" serve.maxDocumentTimeoutSeconds)
      (plain "DOCLING_SERVE_ENG_LOC_NUM_WORKERS" serve.numWorkers)
      (plain "DOCLING_SERVE_LOAD_MODELS_AT_BOOT" (lib.boolToString serve.loadModelsAtBoot))
    ]
    ++ ifSet "DOCLING_SERVE_MAX_FILE_SIZE" serve.maxFileSizeBytes
    ++ ifSet "DOCLING_SERVE_MAX_NUM_PAGES" serve.maxNumPages
    ++ ifSet "DOCLING_SERVE_ARTIFACTS_PATH" serve.artifactsPath
    ++ ifSet "OMP_NUM_THREADS" serve.ompNumThreads
    ++ optional (serve.apiKeySecretRef != null) {
      name = "DOCLING_SERVE_API_KEY";
      valueFrom.secretKeyRef = { inherit (serve.apiKeySecretRef) name key; };
    }
    ++ serve.extraEnv;

  # Same check as the `docling-serve` healthcheck in docker-compose.yml: the
  # `/v1/convert/*` routes answer 404 until the conversion pipeline is wired,
  # and 400/405/422 to an empty POST once it is.
  convertProbe = {
    exec.command = [
      "sh"
      "-c"
      ''curl -s -X POST --max-time 5 -o /dev/null -w 'status=%{http_code}' ''${DOCLING_SERVE_API_KEY:+-H "X-Api-Key: $DOCLING_SERVE_API_KEY"} http://localhost:${toString port}/v1/convert/file | grep -qE 'status=(200|400|405|422)' ''
    ];
    timeoutSeconds = 10;
  };

  labels = {
    app = serve.name;
    "app.kubernetes.io/name" = "docling-serve";
    "app.kubernetes.io/part-of" = "docling-studio";
  };

  secretRef = types.submodule {
    options = {
      name = mkOption { type = types.str; description = "Name of the Kubernetes Secret."; };
      key = mkOption { type = types.str; description = "Key inside the Secret."; };
    };
  };

  prefix = "docling-studio.doclingServe";
  checks = {
    assertions = [
      {
        assertion = lib.all (i: serve.maxSyncWaitSeconds >= i.limits.conversionTimeoutSeconds) consumerList;
        message = "${prefix}.maxSyncWaitSeconds (${toString serve.maxSyncWaitSeconds}) is below the conversionTimeoutSeconds of an instance using it (${toString derived.maxSyncWaitSeconds}): Serve would answer 504 to conversions Studio still waits for.";
      }
      {
        assertion = serve.maxFileSizeBytes == null || lib.all (i: i.limits.maxUploadMb != 0 && i.limits.maxUploadMb * mib <= serve.maxFileSizeBytes) consumerList;
        message = "${prefix}.maxFileSizeBytes (${toString serve.maxFileSizeBytes}) is below limits.maxUploadMb of an instance using it: Serve would refuse files Studio accepts.";
      }
    ];
    warnings = optional (consumerList == [ ])
      "${prefix} is enabled but no instance uses it (they need conversion.engine = \"remote\" and no conversion.doclingServeUrl).";
  };
in
{
  options.docling-studio.doclingServe = {
    enable = mkEnableOption ''
      a Docling Serve Deployment and Service for the remote conversion engine,
      shared by every instance that does not set conversion.doclingServeUrl'';

    name = mkOption {
      type = types.str;
      default = "docling-serve";
      description = "Name of the Deployment, Service and `app` label.";
    };

    namespace = mkOption {
      type = types.str;
      default = cfg.namespace;
      defaultText = literalExpression "config.docling-studio.namespace";
      description = "Namespace of Docling Serve. Instances in other namespaces reach it by its cluster DNS name.";
    };

    image = mkOption {
      type = types.str;
      # Keep in sync with the `docling-serve` service in docker-compose.yml.
      default = "quay.io/docling-project/docling-serve-cpu:v1.37.0";
      description = "Docling Serve image (models baked in at DOCLING_SERVE_ARTIFACTS_PATH).";
    };

    imagePullPolicy = mkOption {
      type = types.enum [ "Always" "IfNotPresent" "Never" ];
      default = "IfNotPresent";
      description = "Image pull policy.";
    };

    replicas = mkOption {
      type = types.ints.positive;
      default = 1;
      description = "Replicas. Each loads its own models; requests are stateless.";
    };

    resources = mkOption {
      type = types.nullOr types.attrs;
      default = {
        requests = { cpu = "1"; memory = "2Gi"; };
        limits = { cpu = "4"; memory = "6Gi"; };
      };
      description = ''
        Container resources. The layout and table models take about 2 GiB once
        loaded; each conversion worker adds page images and model activations,
        so raise the memory limit with `numWorkers` and long, image-heavy PDFs.
      '';
    };

    numWorkers = mkOption {
      type = types.ints.positive;
      default = 2;
      description = "DOCLING_SERVE_ENG_LOC_NUM_WORKERS: conversions Serve runs at once. Others queue (the queue time counts against maxSyncWaitSeconds).";
    };

    ompNumThreads = mkOption {
      type = types.nullOr types.ints.positive;
      default = null;
      description = "OMP_NUM_THREADS for the model runtime. Null keeps Docling's default (4).";
    };

    maxSyncWaitSeconds = mkOption {
      type = types.ints.positive;
      default = derived.maxSyncWaitSeconds;
      defaultText = literalExpression "max conversionTimeoutSeconds of the instances using it (900 without any)";
      description = "DOCLING_SERVE_MAX_SYNC_WAIT: how long the synchronous convert endpoint Studio calls waits before a 504.";
    };

    maxDocumentTimeoutSeconds = mkOption {
      type = types.ints.positive;
      default = serve.maxSyncWaitSeconds;
      defaultText = literalExpression "maxSyncWaitSeconds";
      description = "DOCLING_SERVE_MAX_DOCUMENT_TIMEOUT: longest processing time of one document.";
    };

    maxFileSizeBytes = mkOption {
      type = types.nullOr types.ints.positive;
      default = derived.maxFileSizeBytes;
      defaultText = literalExpression "max limits.maxUploadMb of the instances using it, in bytes (unset if one is unlimited)";
      description = "DOCLING_SERVE_MAX_FILE_SIZE (bytes). Null: unlimited.";
    };

    maxNumPages = mkOption {
      type = types.nullOr types.ints.positive;
      default = derived.maxNumPages;
      defaultText = literalExpression "max limits.maxPageCount of the instances using it (unset if one is unlimited)";
      description = "DOCLING_SERVE_MAX_NUM_PAGES. Null: unlimited.";
    };

    loadModelsAtBoot = mkOption {
      type = types.bool;
      default = true;
      description = "DOCLING_SERVE_LOAD_MODELS_AT_BOOT: load the models before answering, so the first conversion is not slow.";
    };

    artifactsPath = mkOption {
      type = types.nullOr types.str;
      default = null;
      description = "DOCLING_SERVE_ARTIFACTS_PATH. Null keeps the image's (where its models are baked in).";
    };

    apiKeySecretRef = mkOption {
      type = types.nullOr secretRef;
      default = null;
      description = ''
        Secret holding DOCLING_SERVE_API_KEY. Set on Serve, and used by default
        as `conversion.apiKeySecretRef` of the instances that use this Serve.
      '';
    };

    nodeSelector = mkOption { type = types.attrsOf types.str; default = { }; description = "Pod nodeSelector."; };
    tolerations = mkOption { type = types.listOf types.attrs; default = [ ]; description = "Pod tolerations."; };
    affinity = mkOption { type = types.attrs; default = { }; description = "Pod affinity."; };

    extraEnv = mkOption {
      type = types.listOf types.attrs;
      default = [ ];
      example = [{ name = "DOCLING_SERVE_ENABLE_UI"; value = "true"; }];
      description = "Extra env entries for Docling Serve (Kubernetes EnvVar form).";
    };

    outputs = mkOption {
      type = types.attrs;
      readOnly = true;
      description = "serviceName, namespace, serviceHost, servicePort, serviceUrl, consumers, env, assertions, warnings.";
    };
  };

  config.docling-studio.doclingServe.outputs = {
    serviceName = serve.name;
    inherit (serve) namespace;
    inherit serviceHost serviceUrl env labels;
    servicePort = port;
    consumers = attrNames consumers;
    assertions = optionals serve.enable checks.assertions;
    warnings = optionals serve.enable checks.warnings;
  };

  config.kubernetes.resources = lib.mkIf (cfg.enable && serve.enable) {
    deployments.${serve.name} = {
      metadata = { inherit (serve) name namespace; inherit labels; };
      spec = {
        inherit (serve) replicas;
        selector.matchLabels.app = serve.name;
        template = {
          metadata.labels = labels;
          spec = {
            securityContext = {
              runAsNonRoot = true;
              seccompProfile.type = "RuntimeDefault";
            };
            containers = [
              ({
                name = "docling-serve";
                inherit (serve) image imagePullPolicy;
                ports = [{ name = "http"; containerPort = port; protocol = "TCP"; }];
                inherit env;
                securityContext = {
                  allowPrivilegeEscalation = false;
                  capabilities.drop = [ "ALL" ];
                };
                # Model loading takes a while on a cold node: up to 10 minutes.
                startupProbe = convertProbe // { periodSeconds = 10; failureThreshold = 60; };
                readinessProbe = convertProbe // { periodSeconds = 15; failureThreshold = 3; };
                livenessProbe = {
                  httpGet = { path = "/livez"; port = "http"; };
                  periodSeconds = 30;
                  timeoutSeconds = 5;
                  failureThreshold = 3;
                };
              } // lib.optionalAttrs (serve.resources != null) { inherit (serve) resources; })
            ];
          }
          // lib.optionalAttrs (serve.nodeSelector != { }) { inherit (serve) nodeSelector; }
          // lib.optionalAttrs (serve.tolerations != [ ]) { inherit (serve) tolerations; }
          // lib.optionalAttrs (serve.affinity != { }) { inherit (serve) affinity; };
        };
      };
    };

    services.${serve.name} = {
      metadata = { inherit (serve) name namespace; inherit labels; };
      spec = {
        type = "ClusterIP";
        selector.app = serve.name;
        ports = [{ name = "http"; inherit port; targetPort = "http"; protocol = "TCP"; }];
      };
    };
  };
}
