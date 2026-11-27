{ pkgs, ... }:

{
  #USER
  users.users.kimo = {
    isNormalUser = true;
    extraGroups = ["wheel" "i2c" "networkmanager"];
    packages = with pkgs; [tree];
  };

  #GARBAGE COLLECTION
  nix.gc = {
    automatic = true;
    dates = "weekly";
    options = "--delete-older-than 7d";
  };

  #NIX
  nix.optimise.automatic = true;
  nix.settings.experimental-features = [ "nix-command" "flakes" ];
}