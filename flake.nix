{
  description = "Begin my personal flake";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    tg-ws-proxy = {
      url = "github:pialtor/tg-ws-proxy-flake";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    zen-browser = {
      url = "github:0xc000022070/zen-browser-flake";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = { nixpkgs, tg-ws-proxy, zen-browser, ... } @ inputs: 
  let 
    system = "x86_64-linux";
  in 
  {
    nixosConfigurations.sicily = nixpkgs.lib.nixosSystem {
      inherit system;
      specialArgs = {inherit inputs; };
      modules = [
        ./configuration.nix
      ];
    };
  };
}
