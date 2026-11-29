{pkgs, config, ... }:

{
  home.packages = with pkgs; [
    discord
    telegram-desktop
  ];

}