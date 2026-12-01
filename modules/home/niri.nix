{ config, pkgs, ... }:

{
  home.packages = with pkgs; [
    swww
    matugen
  ];

  #NIRI
  xdg.configFile."niri/config.kdl".source =
    config.lib.file.mkOutOfStoreSymlink "${config.home.homeDirectory}/meppo/niri/config.kdl";

  #QUICKSHELL
  xdg.configFile."quickshell".source =
    config.lib.file.mkOutOfStoreSymlink "${config.home.homeDirectory}/meppo/quickshell";

  #MATUGEN
  xdg.configFile."matugen".source =
    config.lib.file.mkOutOfStoreSymlink "${config.home.homeDirectory}/meppo/matugen";
}
