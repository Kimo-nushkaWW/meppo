{hostName, ...}: {
  imports = [
    ./dev.nix
    ./browsers.nix
    ./niri.nix
    ./desktop.nix
    ./kitty.nix
    ./shell.nix
    ./soc-media.nix
  ] ++ (if hostName == "sicily" then [ ./gaming.nix ] else []);
}
