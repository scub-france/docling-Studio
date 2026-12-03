# kubenix module: `docling-studio.instances.<name>` -> Namespace (optional),
# PersistentVolumeClaim, Deployment and ClusterIP Service per instance.
#
# No Ingress, TLS or auth proxy: those depend on the cluster. Each instance
# exposes `outputs` (service name/port, body limits, MCP paths) for the layer
# the consumer adds. See docs/operations/deploying-with-nix.md.
{ config, lib, ... }:

let
  inherit (lib) mkOption mkEnableOption mkIf types mapAttrs' nameValuePair filterAttrs
    attrValues concatMap unique genAttrs optionalAttrs recursiveUpdate concatStringsSep;

  cfg = config.docling-studio;
  instances = filterAttrs (_: inst: inst.enable) cfg.instances;

  allAssertions = concatMap (inst: inst.outputs.assertions) (attrValues instances);
  allWarnings = concatMap (inst: inst.outputs.warnings) (attrValues instances);
  failed = map (a: a.message) (lib.filter (a: !a.assertion) allAssertions);

  # Fails evaluation on a broken assertion and prints the warnings, since
  # kubenix has no `assertions`/`warnings` options of its own.
  checked = value:
    if failed != [ ]
    then throw "\nFailed docling-studio assertions:\n${concatStringsSep "\n" (map (m: "- ${m}") failed)}"
    else lib.foldr (w: v: lib.warn w v) value allWarnings;

  storageMounts = map
    (sub: {
      name = "storage";
      mountPath = { data = "/app/data"; uploads = "/app/uploads"; cache = "/home/appuser/.cache"; }.${sub};
      subPath = sub;
    })
    [ "data" "uploads" "cache" ];

  probe = inst: initialDelaySeconds: periodSeconds: {
    httpGet = { path = inst.outputs.healthPath; port = "http"; };
    inherit initialDelaySeconds periodSeconds;
    timeoutSeconds = 5;
  };

  mkDeployment = name: inst:
    let o = inst.outputs; in
    {
      metadata = { name = o.serviceName; inherit (o) namespace labels; };
      spec = {
        # SQLite on a ReadWriteOnce volume: one pod, never two at once.
        replicas = 1;
        strategy.type = "Recreate";
        selector.matchLabels = o.selectorLabels;
        template = {
          metadata.labels = o.labels;
          spec = recursiveUpdate
            {
              securityContext = inst.podSecurityContext;
              initContainers = [{
                name = "init-storage";
                inherit (inst) image imagePullPolicy;
                command = [
                  "sh"
                  "-c"
                  ''
                    mkdir -p /app/data /app/uploads /home/appuser/.cache
                    chown -R appuser:appuser /app/data /app/uploads /home/appuser/.cache
                  ''
                ];
                securityContext = {
                  runAsUser = 0;
                  allowPrivilegeEscalation = false;
                  capabilities = { drop = [ "ALL" ]; add = [ "CHOWN" "DAC_OVERRIDE" "FOWNER" ]; };
                };
                volumeMounts = storageMounts;
              }];
              containers = [
                ({
                  name = "docling-studio";
                  inherit (inst) image imagePullPolicy securityContext;
                  ports = [{ name = "http"; containerPort = o.containerPort; protocol = "TCP"; }];
                  inherit (o) env;
                  volumeMounts = storageMounts ++ lib.optional (o.featureFlagsConfigMap != null) {
                    name = "feature-flags";
                    mountPath = o.featureFlagsMountPath;
                    readOnly = true;
                  };
                  startupProbe = probe inst 5 5 // { failureThreshold = 60; };
                  readinessProbe = probe inst 0 10;
                  livenessProbe = probe inst 0 20 // { failureThreshold = 3; };
                } // optionalAttrs (inst.limits.resources != null) {
                  inherit (inst.limits) resources;
                })
              ];
              volumes = [{ name = "storage"; persistentVolumeClaim.claimName = o.pvcName; }]
                ++ lib.optional (o.featureFlagsConfigMap != null) {
                name = "feature-flags";
                configMap.name = o.featureFlagsConfigMap;
              };
            }
            inst.extraPodSpec;
        };
      };
    };
in
{
  options.docling-studio = {
    enable = mkEnableOption "Docling Studio";

    namespace = mkOption {
      type = types.str;
      default = "docling-studio";
      description = "Default namespace of the instances.";
    };

    createNamespace = mkOption {
      type = types.bool;
      default = true;
      description = "Render a Namespace object for each namespace the instances use.";
    };

    instances = mkOption {
      type = types.attrsOf (types.submodule (import ./instance.nix { defaultNamespace = cfg.namespace; }));
      default = { };
      description = "Docling Studio instances, keyed by name (e.g. main, staging).";
    };

    assertions = mkOption {
      type = types.listOf types.attrs;
      readOnly = true;
      description = "All instance assertions, NixOS-shaped, for consumers that forward them.";
    };

    warnings = mkOption {
      type = types.listOf types.str;
      readOnly = true;
      description = "All instance warnings, for consumers that forward them to NixOS `warnings`.";
    };
  };

  config = {
    docling-studio.assertions = if cfg.enable then allAssertions else [ ];
    docling-studio.warnings = if cfg.enable then allWarnings else [ ];

    kubernetes.resources = mkIf cfg.enable (checked (
      optionalAttrs cfg.createNamespace
        {
          namespaces = genAttrs (unique (map (i: i.namespace) (attrValues instances))) (_: { });
        }
      // {
        persistentVolumeClaims = mapAttrs'
          (_: inst: nameValuePair inst.outputs.pvcName {
            metadata = { name = inst.outputs.pvcName; inherit (inst.outputs) namespace labels; };
            spec = {
              accessModes = [ "ReadWriteOnce" ];
              resources.requests.storage = inst.storage.size;
            } // optionalAttrs (inst.storage.storageClass != null) {
              storageClassName = inst.storage.storageClass;
            };
          })
          instances;

        configMaps = mapAttrs'
          (_: inst: nameValuePair inst.outputs.featureFlagsConfigMap {
            metadata = { name = inst.outputs.featureFlagsConfigMap; inherit (inst.outputs) namespace labels; };
            data."rules.json" = builtins.toJSON inst.featureFlags.rules;
          })
          (filterAttrs (_: inst: inst.featureFlags.rules != null) instances);

        deployments = mapAttrs' (name: inst: nameValuePair inst.outputs.serviceName (mkDeployment name inst)) instances;

        services = mapAttrs'
          (_: inst: nameValuePair inst.outputs.serviceName {
            metadata = { name = inst.outputs.serviceName; inherit (inst.outputs) namespace labels; };
            spec = {
              type = "ClusterIP";
              selector = inst.outputs.selectorLabels;
              ports = [{ name = "http"; port = inst.servicePort; targetPort = "http"; protocol = "TCP"; }];
            };
          })
          instances;
      }
    ));
  };
}
