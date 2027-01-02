{
  lib,
  config,
  pkgs,
  hostName ? "sicily",
  ...
}: let
  stateDir = "${config.xdg.stateHome}/replica";
  profilePaths = [
    "/run/current-system/sw/bin"
    "${config.home.profileDirectory}/bin"
    "${config.home.homeDirectory}/.nix-profile/bin"
  ];
  overlayTools = with pkgs; [coreutils grim slurp tesseract translate-shell wl-clipboard niri];
  desktopTools = overlayTools ++ (with pkgs; [
    quickshell socat pipewire wireplumber libnotify networkmanager bluez brightnessctl
    playerctl gtk3 systemd power-profiles-daemon util-linux
  ]);
  desktopPath = lib.concatStringsSep ":" ([ (lib.makeBinPath desktopTools) ] ++ profilePaths);
  overlay = pkgs.writeShellScriptBin "replica-overlay" ''
    export REPLICA_BIN_PATH="${lib.makeBinPath overlayTools}"
    export REPLICA_STATE_DIR="${stateDir}"
    exec ${lib.getExe pkgs.python3} ${lib.escapeShellArg "${config.xdg.configHome}/quickshell/screen_overlay_helper.py"} "$@"
  '';
  quickshellWrapper = pkgs.writeShellScriptBin "replica-quickshell" ''
    export REPLICA_STATE_DIR="${stateDir}"
    export REPLICA_BIN_PATH="${desktopPath}"
    export PATH="${desktopPath}"
    if [ "$#" -eq 0 ]; then
      exec ${lib.getExe pkgs.quickshell} >/tmp/quickshell.log 2>&1
    else
      exec ${lib.getExe pkgs.quickshell} "$@"
    fi
  '';
  shellLaunch = ''"${lib.getExe quickshellWrapper}"'';
in {
  home.packages = desktopTools ++ (with pkgs; [
    whisper-cpp-vulkan llama-cpp-vulkan kdePackages.qtdeclarative awww matugen overlay
  ]) ++ lib.optionals (hostName == "sicily") [pkgs.ydotool];

  #NIRI
  xdg.configFile."niri/config.kdl".text =
    let
      base = builtins.readFile ../../niri/config.kdl;
      filteredBase = if hostName == "ninkear" then builtins.replaceStrings
        [ "spawn-at-startup \"vesktop\"" "spawn-at-startup \"Telegram\"" "spawn-at-startup \"Throne\"" ]
        [ "// spawn-at-startup \"vesktop\"" "spawn-at-startup \"Telegram\" \"-startintray\"" "spawn-at-startup \"Throne\" \"-tray\"" ]
        base else base;
      configuredBase = builtins.replaceStrings
        [ ''spawn-at-startup "quickshell"'' ''spawn "quickshell"'' ''spawn "replica-overlay"'' ]
        [ ''spawn-at-startup ${shellLaunch}'' ''spawn ${shellLaunch}'' ''spawn "${lib.getExe overlay}"'' ]
        filteredBase;
      desktopOutputs = ''
        output "DP-1" {
            mode "2560x1440@164.835"
            scale 1
            transform "normal"
            position x=0 y=0
            variable-refresh-rate on-demand=true
            focus-at-startup
        }
        output "DP-2" {
            mode "1920x1080@239.760"
            scale 1
            transform "normal"
            position x=2560 y=180
        }
      '';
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
        [ "input {" "binds {" ''open-on-output "DP-2"'' ]
        [ laptopInput laptopBinds ''open-on-output "eDP-1"'' ]
        configuredBase
        + ''

          output "eDP-1" {
              mode "1920x1080@60"
              scale 1.0
          }
        '';
    in
      if hostName == "ninkear" then withLaptop else configuredBase + desktopOutputs;
  home.activation.ensureNiriColors = lib.hm.dag.entryAfter ["writeBoundary"] ''
    if [ ! -e "$HOME/.config/niri/colors.kdl" ]; then
      install -Dm644 /dev/null "$HOME/.config/niri/colors.kdl"
    fi
  '';

  #QUICKSHELL
  xdg.configFile."autostart/vesktop.desktop" = lib.mkIf (hostName == "ninkear") {
    source = config.lib.file.mkOutOfStoreSymlink "/dev/null";
  };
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
        "REPLICA_STATE_DIR=${stateDir}"
        "QML_IMPORT_PATH=${pkgs.kdePackages.qtdeclarative}/lib/qt-6/qml:${pkgs.kdePackages.qtwayland}/lib/qt-6/qml:${pkgs.quickshell}/lib/qt-6/qml"
        "PATH=${lib.concatStringsSep ":" ([
          (lib.makeBinPath ((with pkgs; [
            pulseaudio whisper-cpp-vulkan llama-cpp-vulkan procps piper-tts sox
            kdePackages.qtdeclarative nix git
          ]) ++ lib.optionals (hostName == "sicily") [ pkgs.ydotool ]))
          desktopPath
        ])}"
      ];
    };
    Install.WantedBy = [ "default.target" ];
  };

  #MATUGEN
  xdg.configFile."matugen".source = ../../matugen;

  home.activation.linkReplicaState = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
    state_dir=${lib.escapeShellArg stateDir}
    mkdir -p "$state_dir" "/home/kimo/meppo/replica/state/plugins"
    for item in plugins lessons.json skills.json custom_modules.json; do
      target="/home/kimo/meppo/replica/state/$item"
      link="$state_dir/$item"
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
