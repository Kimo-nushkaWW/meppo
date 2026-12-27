{
  description = "Begin my personal flake";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

    qylock = {
      url = "github:Darkkal44/qylock";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    quickshell = {
      url = "git+https://git.outfoxxed.me/outfoxxed/quickshell";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    home-manager = {
      url = "github:nix-community/home-manager";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    tg-ws-proxy = {
      url = "github:pialtor/tg-ws-proxy-flake";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    zen-browser = {
      url = "github:0xc000022070/zen-browser-flake";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    spicetify-nix = {
      url = "github:Gerg-L/spicetify-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = {
    nixpkgs,
    quickshell,
    home-manager,
    qylock,
    ...
  } @ inputs: let
    system = "x86_64-linux";
    pkgs = nixpkgs.legacyPackages.${system};
    flakeAudit = pkgs.writeShellApplication {
      name = "flake-audit";
      runtimeInputs = [pkgs.python3];
      text = ''
        exec python3 ${./tools/flake-audit.py} "$@"
      '';
    };
  in {
    apps.${system}.flake-audit = {
      type = "app";
      program = "${flakeAudit}/bin/flake-audit";
    };

    packages.${system}.flake-audit = flakeAudit;

    checks.${system}.flake-audit = pkgs.runCommand "flake-audit-check" {} ''
      ${flakeAudit}/bin/flake-audit --root ${./.} --out "$out/report" --check
    '';

    nixosConfigurations = let
      mkHost = hostName:
        nixpkgs.lib.nixosSystem {
          inherit system;
          specialArgs = {inherit inputs hostName;};
          modules = [
            ./configuration.nix
            qylock.nixosModules.default

            {
              nixpkgs.overlays = [quickshell.overlays.default];
            }
            home-manager.nixosModules.home-manager
            {
              home-manager = {
                useGlobalPkgs = true;
                useUserPackages = true;
                backupFileExtension = "hm-backup";
                users.kimo = import ./home.nix;
                extraSpecialArgs = {inherit inputs hostName;};
              };
            }
          ];
        };
    in {
      sicily = mkHost "sicily";
      ninkear = mkHost "ninkear";
    };
  };
}
