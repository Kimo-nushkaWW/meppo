{ config, pkgs, inputs, ...} :

{
  imports = [
    ./modules/home
  ];

  home.username = "kimo";
  home.homeDirectory = "/home/kimo";
  home.stateVersion = "26.11";

  home.enableNixpkgsReleaseCheck = false;
}