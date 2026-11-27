{pkgs, inputs, ...}: 

{
  #SERVICES
  services.udev.packages = with pkgs; [libmtp];
  services.gvfs.enable = true;
  services.dbus.enable = true;
  services.udisks2.enable = true;
  services.flatpak.enable = true;
  services.blueman.enable = true;
  services.power-profiles-daemon.enable = true;
  services.jellyfin = {
    enable = true;
    openFirewall = true;
    user = "kimo";
    group = "users";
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
  programs.thunar = {
    enable = true;
    plugins = with pkgs.xfce; [
      thunar-archive-plugin
      thunar-volman
    ];
  };
  programs.throne = {
    enable = true;
    tunMode.enable = true; 
  };

}