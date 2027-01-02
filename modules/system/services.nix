{lib,pkgs, hostName ? "sicily", inputs, ...}: {
security.sudo.enable = true;
  #SERVICES
  #sddm
  services.displayManager.sddm = {
    enable = true;
    wayland.enable = true;
  };

  services.udev.packages = with pkgs; [libmtp];
  services.gvfs.enable = true;
  services.dbus.enable = true;
  services.udisks2.enable = true;
  services.flatpak.enable = true;
  services.upower.enable = true;
  services.power-profiles-daemon.enable = true;
  services.jellyfin = {
    enable = (hostName == "sicily");
    openFirewall = false;
    user = "jellyfin";
    group = "jellyfin";
  };

  # Local-only backend for Replica's web search.
  services.searx = {
    enable = true;
    settings = {
      server.bind_address = "127.0.0.1";
      server.port = 8888;
      server.secret_key = "replica-local-searx-secret-key-sicily-9842";
      search.formats = ["html" "json"];
      limiter = false;
    };
  };

  services.pipewire = {
    enable = true;
    alsa.enable = true;
    alsa.support32Bit = true;
    pulse.enable = true;
  };
  services.pipewire.wireplumber.extraConfig."99-bluetooth-default" = {
    "monitor.bluez.rules" = [
      {
        matches = [{"device.name" = "~bluez_card.*";}];
        actions = {
          update-props = {
            "priority.session" = 2000;
          };
        };
      }
    ];
  };

  #PROGRAMS
  #steam
  programs.steam = {
    enable = (hostName == "sicily");
    gamescopeSession.enable = (hostName == "sicily");
  };
  programs.gamescope.enable = (hostName == "sicily");

  #qylock
  programs.qylock = {
    enable = true;
    theme = "minecraft";
    sddm.enable = true;
    quickshell.enable = true;
  };
  environment.systemPackages = [
    (pkgs.lib.hiPrio (pkgs.runCommand "qylock-lock-wrapped" { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      mkdir -p $out/bin
      makeWrapper ${inputs.qylock.packages.${pkgs.stdenv.hostPlatform.system}.qylock-quickshell}/bin/qylock-lock $out/bin/qylock-lock         --set-default QS_THEME "minecraft"         --prefix QML_IMPORT_PATH : "${inputs.qylock.packages.${pkgs.stdenv.hostPlatform.system}.qylock-quickshell}/share/qylock/imports"
    ''))
  ];

  programs.thunar = {
    enable = true;
    plugins = with pkgs; [
      thunar-archive-plugin
      thunar-volman
    ];
  };
  programs.throne = {
    enable = true;
    tunMode.enable = true;
  };

  programs.ydotool = lib.mkIf (hostName == "sicily") {
    enable = true;
    group = "users";
  };

  virtualisation.docker.enable = true;

}
