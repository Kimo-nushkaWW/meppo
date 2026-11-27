{
  description = "Begin my personal flake";

  inputs = {
    nixpkgs.url = "https://channels.nixos.org/nixpkgs-unstable/nixexprs.tar.zst";
  };

  outputs = { nixpkgs, ... } @ inputs: 
  let 
    system = "x86_64-linux";
  in 
  {
    nixosConfigurations.sicily = nixpkgs.lib.nixosSystem {
      modules = [
        ./configuration.nix
      ];
    };
  };
}
