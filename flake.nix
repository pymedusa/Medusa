{
  description = "Medusa video library manager and NixOS service";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAllSystems = nixpkgs.lib.genAttrs systems;
    in {
      packages = forAllSystems (system: let pkgs = import nixpkgs { inherit system; }; in rec {
        medusa = pkgs.callPackage ./nix/package.nix { };
        default = medusa;
      });
      apps = forAllSystems (system: {
        default = { type = "app"; program = "${self.packages.${system}.default}/bin/medusa"; meta.description = "Medusa"; };
      });
      nixosModules.default = import ./nix/module.nix;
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
        configuration = pkgs.runCommand "medusa-configuration-tests" { nativeBuildInputs = [ pkgs.python311 ]; } ''
          export PYTHONPATH=${./nix}:${self.packages.${system}.medusa}/share/medusa
          python ${./nix/test_config.py}
          touch $out
        '';
      });
    };
}
