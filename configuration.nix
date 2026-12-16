{
  config,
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

  assertions = [
    {
      assertion =
        (hostName == "sicily" && config.fileSystems."/".device == "/dev/disk/by-uuid/3cf3adc3-08ed-4665-a803-2e0f4867bc88")
        || (hostName == "ninkear" && config.fileSystems."/".device == "/dev/disk/by-uuid/fea409ae-ef91-48ad-8469-2b4dbdb445ef");
      message = "Host mismatch: selected flake configuration does not match root filesystem UUID!";
    }
  ];

  system.stateVersion = "26.11";
}
