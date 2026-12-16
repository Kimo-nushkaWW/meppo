{
  pkgs,
  inputs,
  hostName ? "sicily",
  ...
}: {
  imports = [
    ./hosts/${hostName}/hardware-configuration.nix
    ./modules/system
  ];

  environment.systemPackages = with pkgs; [
    bubblewrap
    inputs.tg-ws-proxy.packages.${pkgs.stdenv.hostPlatform.system}.default
    onlyoffice-desktopeditors

    wf-recorder
    jq
    wl-clipboard
    wl-clip-persist
    cliphist
    brightnessctl

    nftables
    vim
    wget
    curl
    radeontop
    libva-utils
    mesa-demos
    fuzzel
    xdg-utils
    rsync
    localsend
    xwayland-satellite

    pavucontrol

    gvfs
    libmtp
    usbutils
    tumbler
    file-roller

    nitch
    libnotify
  ] ++ pkgs.lib.optionals (hostName == "sicily") [
    lact
    jellyfin-desktop
  ];

  system.stateVersion = "26.11";
}
