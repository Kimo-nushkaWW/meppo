{...}: {
  networking = {
    hostName = "sicily";
    networkmanager.enable = true;
  };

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

  networking.firewall.checkReversePath = "loose";
}
