{ ... }:

{
  imports = [
    ./networking.nix
    ./services.nix
    ./hardware.nix
    ./nix-user.nix
  ];
}
