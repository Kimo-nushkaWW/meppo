{hostName ? "sicily", pkgs, ...}: {
  networking = {
    inherit hostName;
    networkmanager = {
      enable = true;
      settings = {
        connectivity = {
          uri = "http://nmcheck.gnome.org/check_network_status.txt";
          interval = 60;
        };
      };
    };
  };

  environment.systemPackages = [ pkgs.captive-browser ];

  networking.firewall = {
    enable = true;
    allowedUDPPortRanges = [
      {
        from = 3478;
        to = 3497;
      }
      {
        from = 50000;
        to = 65535;
      }
    ];
  };

  networking.firewall.interfaces.wlp0s20f0u5.allowedTCPPorts = [8096];

  networking.firewall.checkReversePath = "loose";

  services.openssh.enable = true;
  services.avahi = {
    enable = true;
    nssmdns4 = true;
    openFirewall = true;
  };
}
