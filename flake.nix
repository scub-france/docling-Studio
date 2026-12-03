{
  description = "Docling Studio deployment contract: kubenix module and env helpers";

  # Consumers should make both follow their own pins:
  #   inputs.docling-studio.inputs.nixpkgs.follows = "nixpkgs";
  #   inputs.docling-studio.inputs.kubenix.follows = "kubenix";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    kubenix = {
      url = "github:hall/kubenix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = { self, nixpkgs, kubenix }:
    let
      inherit (nixpkgs) lib;
      systems = [ "x86_64-linux" "aarch64-linux" "aarch64-darwin" ];
      forAllSystems = f: lib.genAttrs systems (system: f system nixpkgs.legacyPackages.${system});

      tests = system: pkgs: import ./nix/tests.nix {
        inherit lib pkgs;
        dsLib = self.lib;
        kubenixModule = self.kubenixModules.default;
        evalKubenix = kubenix.evalModules.${system};
      };
    in
    {
      kubenixModules = {
        default = self.kubenixModules.docling-studio;
        docling-studio = ./nix/kubenix-module.nix;
      };

      lib = import ./nix/lib.nix { inherit lib; };

      # Rendered manifests of the documented examples:
      #   nix build .#example-manifests && cat result
      packages = forAllSystems (system: pkgs: {
        example-manifests = (tests system pkgs).examplesYAML;
        example-serve-manifests = (tests system pkgs).serveYAML;
      });

      checks = forAllSystems (system: pkgs: {
        nix-module = (tests system pkgs).check;
      });

      formatter = forAllSystems (_: pkgs: pkgs.nixpkgs-fmt);
    };
}
