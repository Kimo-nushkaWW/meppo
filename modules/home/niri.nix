{
  lib,
  pkgs,
  ...
}: {
  home.packages = with pkgs; [
    quickshell
    kdePackages.qtdeclarative
    awww
    matugen
  ];

  #NIRI
  xdg.configFile."niri/config.kdl".source = ../../niri/config.kdl;

  home.activation.ensureNiriColors = lib.hm.dag.entryAfter ["writeBoundary"] ''
    if [ ! -e "$HOME/.config/niri/colors.kdl" ]; then
      install -Dm644 /dev/null "$HOME/.config/niri/colors.kdl"
    fi
  '';

  #QUICKSHELL
  xdg.configFile."quickshell".source = ../../replica;

  #MATUGEN
  xdg.configFile."matugen".source = ../../matugen;
}
