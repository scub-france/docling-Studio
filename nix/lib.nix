# Pure helpers for consumers that do not use kubenix (NixOS oci-containers,
# docker-compose generation, Helm values, ...). Only needs nixpkgs `lib`.
{ lib }:

rec {
  # The instance submodule, for embedding in another module system.
  instanceModule = import ./instance.nix;

  # Partial instance settings -> fully evaluated instance (defaults applied,
  # types checked). `outputs` holds env, limits, assertions and warnings.
  #   evalInstance { name = "main"; settings = { conversion.doclingServeUrl = "http://serve:5001"; }; }
  evalInstance = { name ? "default", namespace ? "docling-studio", settings ? { } }:
    (lib.evalModules {
      modules = [ (instanceModule { defaultNamespace = namespace; }) settings ];
      specialArgs = { inherit name; };
    }).config;

  # Like evalInstance, but throws on a failed assertion and prints warnings.
  checkedInstance = args:
    let
      inst = evalInstance args;
      failed = inst.outputs.failedAssertions;
    in
    if failed != [ ]
    then throw "\nFailed docling-studio assertions:\n${lib.concatMapStrings (m: "- ${m}\n") failed}"
    else lib.foldr lib.warn inst inst.outputs.warnings;

  # Kubernetes EnvVar list ({ name; value; } or { name; valueFrom; }).
  envFor = args: (checkedInstance args).outputs.env;

  # { plain = { NAME = "value"; }; secrets = { NAME = { name; key; }; }; }
  # for runtimes without valueFrom: the caller resolves `secrets` itself
  # (environmentFiles, docker secrets, ...).
  envAttrsFor = args:
    let env = envFor args; in
    {
      plain = lib.listToAttrs (map (e: lib.nameValuePair e.name e.value) (lib.filter (e: e ? value) env));
      secrets = lib.listToAttrs (map (e: lib.nameValuePair e.name e.valueFrom.secretKeyRef) (lib.filter (e: e ? valueFrom) env));
    };
}
