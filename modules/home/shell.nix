{...}: {
programs.btop.enable = true;
  home.shellAliases = {
    ll = "ls -la";
    nrs = "sudo nixos-rebuild switch --flake ~/meppo#(hostname)";
  };

  programs.fish = {
    enable = true;

    interactiveShellInit = ''
      set -g fish_greeting
    '';

    functions = {
      wallpaper = {
        body = ''
          if test (count $argv) -eq 0
            echo "need path: wallpaper <file>"
            return 1
          end

          set -l img (realpath $argv)
          awww img "$img" --transition-type grow
          and matugen image "$img"
        '';
      };
    };
  };
}
