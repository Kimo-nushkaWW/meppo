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
    socat
    kdePackages.qtdeclarative
    awww
    matugen
    slurp
    grim
    tesseract
    translate-shell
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

  systemd.user.services.replica-runtime = {
    Unit = {
      Description = "Replica resident voice and agent runtime";
      After = [ "default.target" ];
    };
    Service = {
      ExecStart = "${lib.getExe pkgs.python3} ${config.xdg.configHome}/quickshell/runtime_server.py";
      Restart = "always";
      RestartSec = 2;
      EnvironmentFile = [ "-%h/.config/replica/coder_api.env" ];
      Environment = [
        "REPLICA_TTS_VOICE_EFFECT=1"
        "PATH=${lib.makeBinPath [
          pkgs.python3
          pkgs.pulseaudio
          pkgs.whisper-cpp-vulkan
          pkgs.llama-cpp-vulkan
          pkgs.niri
          pkgs.wl-clipboard
          pkgs.procps
          pkgs.piper-tts
          pkgs.sox
        ]}:/etc/profiles/per-user/kimo/bin:/run/current-system/sw/bin:/home/kimo/.nix-profile/bin"
      ];
    };
    Install.WantedBy = [ "default.target" ];
  };

  #MATUGEN
  xdg.configFile."matugen".source = ../../matugen;
}
