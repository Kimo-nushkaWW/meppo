{
  lib,
  config,
  pkgs,
  hostName ? "sicily",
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
    wl-clipboard
  ] ++ lib.optionals (hostName == "sicily") [
    pkgs.wtype
    (pkgs.writeShellScriptBin "replica-overlay" ''
      export REPLICA_BIN_PATH="${lib.makeBinPath [
        pkgs.coreutils
        pkgs.python3
        pkgs.grim
        pkgs.slurp
        pkgs.tesseract
        pkgs.translate-shell
        pkgs.wl-clipboard
        pkgs.niri
      ]}:/etc/profiles/per-user/kimo/bin:/run/current-system/sw/bin"
      export PATH="$REPLICA_BIN_PATH:$PATH"
      export REPLICA_STATE_DIR="$HOME/.local/state/replica"
      exec ${lib.getExe pkgs.python3} /home/kimo/meppo/replica/screen_overlay_helper.py "$@"
    '')
  ];

  #NIRI
  xdg.configFile."niri/config.kdl".text =
    let
      base = builtins.readFile ../../niri/config.kdl;
      overlayBinPath = lib.makeBinPath [
        pkgs.coreutils
        pkgs.python3
        pkgs.grim
        pkgs.slurp
        pkgs.tesseract
        pkgs.translate-shell
        pkgs.wl-clipboard
        pkgs.niri
        pkgs.socat
        pkgs.pipewire
        pkgs.wireplumber
        pkgs.libnotify
        pkgs.networkmanager
        pkgs.bluez
        pkgs.brightnessctl
      ];
      quickshellStartup = ''
        spawn-at-startup "${lib.getExe' pkgs.coreutils "env"}" "HOME=${config.home.homeDirectory}" "REPLICA_STATE_DIR=${config.home.homeDirectory}/.local/state/replica" "REPLICA_BIN_PATH=${overlayBinPath}" "PATH=${overlayBinPath}" "${lib.getExe pkgs.quickshell}"
      '';
      configuredBase = builtins.replaceStrings
        [ ''spawn-at-startup "quickshell"'' ''spawn "quickshell"'' ]
        [ quickshellStartup ''spawn "${lib.getExe pkgs.quickshell}"'' ]
        base;
      laptopInput = ''
        input {
            touchpad {
                tap
                drag true
                natural-scroll
                dwt
                accel-profile "adaptive"
                accel-speed -0.15
                scroll-factor 0.8
                click-method "clickfinger"
            }
      '';
      laptopBinds = ''
        binds {
            XF86MonBrightnessUp allow-when-locked=true { spawn "brightnessctl" "set" "+5%"; }
            XF86MonBrightnessDown allow-when-locked=true { spawn "brightnessctl" "set" "5%-"; }
      '';
      withLaptop = builtins.replaceStrings
        [ "input {" "binds {" ]
        [ laptopInput laptopBinds ]
        configuredBase
        + ''

          output "eDP-1" {
              mode "1920x1080@60"
              scale 1.0
          }
        '';
    in
      if hostName == "ninkear" then withLaptop else configuredBase;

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

  home.activation.linkReplicaState = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
    mkdir -p "$HOME/.local/state/replica" "/home/kimo/meppo/replica/state/plugins"
    for item in plugins lessons.json skills.json custom_modules.json; do
      target="/home/kimo/meppo/replica/state/$item"
      link="$HOME/.local/state/replica/$item"
      if [ ! -e "$target" ]; then
        [ "$item" = "plugins" ] && mkdir -p "$target" || echo "[]" > "$target"
      fi
      if [ ! -L "$link" ]; then
        rm -rf "$link"
        ln -s "$target" "$link"
      fi
    done
  '';

}
