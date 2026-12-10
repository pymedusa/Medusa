{
  description = "Medusa video library manager and NixOS service";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
    pyproject-nix.url = "github:pyproject-nix/pyproject.nix";
    pyproject-nix.inputs.nixpkgs.follows = "nixpkgs";
    uv2nix.url = "github:pyproject-nix/uv2nix";
    uv2nix.inputs.pyproject-nix.follows = "pyproject-nix";
    uv2nix.inputs.nixpkgs.follows = "nixpkgs";
    pyproject-build-systems.url = "github:pyproject-nix/build-system-pkgs";
    pyproject-build-systems.inputs.pyproject-nix.follows = "pyproject-nix";
    pyproject-build-systems.inputs.nixpkgs.follows = "nixpkgs";
  };
  outputs = { self, nixpkgs, pyproject-nix, uv2nix, pyproject-build-systems }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAllSystems = nixpkgs.lib.genAttrs systems;
    in {
      packages = forAllSystems (system: let pkgs = import nixpkgs { inherit system; }; in rec {
        medusa = pkgs.callPackage ./nix/package.nix { inherit pyproject-nix uv2nix pyproject-build-systems; };
        default = medusa;
      });
      apps = forAllSystems (system: {
        default = { type = "app"; program = "${self.packages.${system}.default}/bin/medusa"; meta.description = "Medusa"; };
      });
      nixosModules.default = { pkgs, ... }: {
        imports = [ ./nix/module.nix ];
        services.medusa.package = nixpkgs.lib.mkDefault self.packages.${pkgs.stdenv.hostPlatform.system}.medusa;
      };
      checks = forAllSystems (system: let pkgs = import nixpkgs { inherit system; }; in {
        package = self.packages.${system}.default;
        secrets = import ./nix/test-secrets.nix {
          inherit pkgs;
          nixosSystem = nixpkgs.lib.nixosSystem;
          module = self.nixosModules.default;
        };
        module = (nixpkgs.lib.nixosSystem {
          inherit system;
          modules = [ self.nixosModules.default {
            system.stateVersion = "25.11";
            services.medusa = {
              enable = true;
              secretsFile = "/run/secrets/medusa.ini";
              settings = {
                General.web_port = 9090;
                General.root_dirs = [ "/srv/tv" "/srv/anime" ];
                General.web_password._secret = "/run/secrets/medusa-password";
                CUSTOM_PROVIDER.nested.values = [ "one" "two" ];
              };
            };
          } ];
        }).config.systemd.units."medusa.service".unit;
        configuration = pkgs.runCommand "medusa-configuration-tests" { nativeBuildInputs = [ self.packages.${system}.medusa.pythonEnv ]; } ''
          export PYTHONPATH=${./nix}:${self.packages.${system}.medusa}/share/medusa
          python ${./nix/test_config.py}
          touch $out
        '';
      });
    };
}
