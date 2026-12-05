{
  lib,
  config,
  pkgs,
  ...
}: {
  home.packages = with pkgs; [
    whisper-cpp-vulkan
    llama-cpp-vulkan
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
  xdg.configFile."quickshell".source = config.lib.file.mkOutOfStoreSymlink "/home/kimo/meppo/replica";

  #MATUGEN
  xdg.configFile."matugen".source = ../../matugen;
}
