{ config, lib, pkgs, inputs, ... }:

{
  imports =
    [ # Include the results of the hardware scan.
      ./hardware-configuration.nix
      ./modules/system
    ];

  environment.systemPackages = with pkgs; [
    #other
    discord
    bubblewrap
    telegram-desktop
    inputs.tg-ws-proxy.packages.${pkgs.stdenv.hostPlatform.system}.default
    vscodium
    inputs.zen-browser.packages.${pkgs.stdenv.hostPlatform.system}.default

    #core utils
    nftables
    vim 
    git
    wget
    curl
    lact
    radeontop
    libva-utils
    mesa-demos
    xdg-utils

    #python
    uv
    (python3.withPackages (ps:
      with ps; [
        dbus-python
        pygobject3
        flask
        requests
      ]))

    # audio / media
    pavucontrol

    # file management
    gvfs
    mtpfs
    jmtpfs
    libmtp
    usbutils
    xfce.thunar
    xfce.tumbler
    file-roller

    # jellyfin stack
    jellyfin-desktop

    # display / notifications
    kitty
    nitch
  ];

  # i18n.defaultLocale = "en_US.UTF-8";
  # console = {
  #   font = "Lat2-Terminus16";
  #   keyMap = "us";
  #   useXkbConfig = true; # use xkb.options in tty.
  # };

  # services.xserver.enable = true;

  # Configure keymap in X11
  # services.xserver.xkb.layout = "us";
  # services.xserver.xkb.options = "eurosign:e,caps:escape";

  # Enable CUPS to print documents.
  # services.printing.enable = true;

  system.stateVersion = "26.11";
}

