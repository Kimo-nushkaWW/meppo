{pkgs, inputs, ... }:

{
  imports =
    [ # Include the results of the hardware scan.
      ./hardware-configuration.nix
      ./modules/system
    ];

  environment.systemPackages = with pkgs; [
    #other
    bubblewrap
    inputs.tg-ws-proxy.packages.${pkgs.stdenv.hostPlatform.system}.default
    onlyoffice-desktopeditors

    # wayland / display
    wf-recorder
    jq
    wl-clipboard
    wl-clip-persist
    cliphist

    #core utils
    nftables
    vim 
    wget
    curl
    lact
    radeontop
    libva-utils
    mesa-demos
    fuzzel
    xdg-utils
    xwayland-satellite

    # audio / media
    pavucontrol

    # file management
    gvfs
    libmtp
    usbutils
    tumbler
    file-roller

    # jellyfin stack
    jellyfin-desktop

    # display / notifications
    nitch
    libnotify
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

