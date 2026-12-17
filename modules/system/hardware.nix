{pkgs, lib, hostName ? "sicily", ...}: {
  #NIRI
  programs.niri.enable = true;

  #BOOT EFI
  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;

  #AMD GPU
  boot.initrd.kernelModules = ["amdgpu"];

  boot.kernelParams = [
    "amdgpu.ppfeaturemask=0xffffffff"
  ] ++ lib.optional (hostName == "ninkear") "amd_pstate=active";

  services.xserver.videoDrivers = ["amdgpu"];

  hardware.graphics = {
    enable = true;
    enable32Bit = true;
  };

  programs.gamemode.enable = (hostName == "sicily");

  services.lact.enable = (hostName == "sicily");

  #LIB
  programs.nix-ld.enable = true;
  programs.nix-ld.libraries = with pkgs; [
    stdenv.cc.cc
    openssl
    curl
    zlib
  ];

  #TIME AND LANGUAGE
  time.timeZone = "Asia/Yekaterinburg";

  i18n.defaultLocale = "ru_RU.UTF-8";
  i18n.extraLocaleSettings = {
    LC_ADDRESS = "ru_RU.UTF-8";
    LC_IDENTIFICATION = "ru_RU.UTF-8";
    LC_MEASUREMENT = "ru_RU.UTF-8";
    LC_MONETARY = "ru_RU.UTF-8";
    LC_NAME = "ru_RU.UTF-8";
    LC_NUMERIC = "ru_RU.UTF-8";
    LC_PAPER = "ru_RU.UTF-8";
    LC_TELEPHONE = "ru_RU.UTF-8";
    LC_TIME = "ru_RU.UTF-8";
  };

  #BLUETOOTH
  hardware.bluetooth = {
    enable = true;
    powerOnBoot = true;
  };

  #FONTS
  fonts.packages = with pkgs; [
    nerd-fonts.jetbrains-mono
    noto-fonts
    noto-fonts-color-emoji
    noto-fonts-cjk-sans
    corefonts
    vista-fonts
    liberation_ttf
    dejavu_fonts
    monocraft
  ];

  #OTHER
  nixpkgs.config.allowUnfree = true;
  security.rtkit.enable = true;
  hardware.i2c.enable = true;
  powerManagement.cpuFreqGovernor = lib.mkIf (hostName == "sicily") "performance";
  zramSwap.enable = (hostName == "ninkear");
  powerManagement.powertop.enable = lib.mkIf (hostName == "ninkear") true;
  services.tlp = lib.mkIf (hostName == "ninkear") {
    enable = true;
    settings = {
      CPU_SCALING_GOVERNOR_ON_AC = "performance";
      CPU_SCALING_GOVERNOR_ON_BAT = "powersave";

      CPU_ENERGY_PERF_POLICY_ON_AC = "performance";
      CPU_ENERGY_PERF_POLICY_ON_BAT = "power";

      CPU_MIN_PERF_ON_AC = 0;
      CPU_MAX_PERF_ON_AC = 100;
      CPU_MIN_PERF_ON_BAT = 0;
      CPU_MAX_PERF_ON_BAT = 60;

      CPU_BOOST_ON_AC = 1;
      CPU_BOOST_ON_BAT = 0;

      # Power saving for Intel/AMD chips
      PCIE_ASPM_ON_AC = "performance";
        PCIE_ASPM_ON_BAT = "powersave";

        # Дополнительная экономия
        WIFI_PWR_ON_AC = "off";
        WIFI_PWR_ON_BAT = "on";

        SATA_LINKPWR_ON_AC = "max_performance";
        SATA_LINKPWR_ON_BAT = "min_power";

        USB_AUTOSUSPEND = 1;
        RUNTIME_PM_ON_AC = "on";
        RUNTIME_PM_ON_BAT = "auto";
        USB_AUTOSUSPEND_DEVICE_TYPE_EXCLUDE = "bluetooth";
      };
  };

  systemd.services.ninkear-mic-fix = lib.mkIf (hostName == "ninkear") {
    description = "Set clean ALSA capture gain on Ninkear A15 Pro";
    wantedBy = [ "multi-user.target" ];
    after = [ "sound.target" ];
    serviceConfig = {
      Type = "oneshot";
      ExecStart = ''
        ${pkgs.bash}/bin/bash -c 'for c in 0 1; do ${pkgs.alsa-utils}/bin/amixer -c $c sset Capture 45% 2>/dev/null || true; ${pkgs.alsa-utils}/bin/amixer -c $c sset "Mic Boost" 0% 2>/dev/null || true; ${pkgs.alsa-utils}/bin/amixer -c $c sset "Internal Mic Boost" 0% 2>/dev/null || true; done'
      '';
    };
  };


  systemd.services.ninkear-battery-guard = lib.mkIf (hostName == "ninkear") {
    description = "Notify and suspend Ninkear laptop on critical battery";
    serviceConfig = {
      Type = "oneshot";
      ExecStart = ''
        ${pkgs.bash}/bin/bash -c '
          BAT=$(ls -d /sys/class/power_supply/BAT* 2>/dev/null | head -n1)
          [ -z "$BAT" ] && exit 0
          STATUS=$(cat "$BAT/status" 2>/dev/null || echo Unknown)
          CAP=$(cat "$BAT/capacity" 2>/dev/null || echo 100)
          [ "$STATUS" != "Discharging" ] && rm -f /tmp/bat_warned_15 && exit 0
          if [ "$CAP" -le 7 ]; then
            DISPLAY=:0 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus ${pkgs.libnotify}/bin/notify-send -u critical "Батарея: $CAP%" "Сон через 20 секунд — подключи питание" 2>/dev/null || true
            sleep 20
            STATUS2=$(cat "$BAT/status" 2>/dev/null || echo Unknown)
            [ "$STATUS2" = "Discharging" ] && systemctl suspend
          elif [ "$CAP" -le 15 ] && [ ! -f /tmp/bat_warned_15 ]; then
            touch /tmp/bat_warned_15
            DISPLAY=:0 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus ${pkgs.libnotify}/bin/notify-send -u normal "Батарея: $CAP%" "Осталось мало заряда" 2>/dev/null || true
          fi
        '
      '';
    };
  };

  systemd.timers.ninkear-battery-guard = lib.mkIf (hostName == "ninkear") {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnBootSec = "1min";
      OnUnitActiveSec = "1min";
    };
  };

}
