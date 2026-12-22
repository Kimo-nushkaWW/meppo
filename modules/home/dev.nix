{ config, pkgs, ...}: let
  flakePath = toString ../..;
in {
  programs.git = {
    enable = true;
    settings = {
      user = {
        name = "Kimo-nushkaWW";
        email = "redbirdshouse5@gmail.com";
      };
      init.defaultBranch = "main";
      credential."https://github.com".helper = "!gh auth git-credential";
    };
  };

  programs.ssh = {
    enable = true;
    enableDefaultConfig = false;
    settings = {
      "*" = {
        AddKeysToAgent = "yes";
        SetEnv = {
          TERM = "xterm-256color";
        };
      };
      "sicily" = {
        hostname = "192.168.0.206";
        user = "kimo";
        identitiesOnly = true;
        identityFile = "~/.ssh/id_ed25519";
      };
      "ninkear" = {
        hostname = "192.168.0.108";
        user = "kimo";
        identitiesOnly = true;
        identityFile = "~/.ssh/id_ed25519";
      };
    };
  };

  programs.vscodium = {
    enable = true;
    mutableExtensionsDir = true;

    profiles.default = {
      extensions = with pkgs.vscode-extensions; [
        charliermarsh.ruff
        dbaeumer.vscode-eslint
        eamodio.gitlens
        esbenp.prettier-vscode
        golang.go
        gruntfuggly.todo-tree
        jnoortheen.nix-ide
        llvm-vs-code-extensions.vscode-clangd
        ms-python.debugpy
        ms-python.python
        pkief.material-icon-theme
      ];

    };
  };


  home.packages = with pkgs; [
    (pkgs.writeShellScriptBin "send-to" ''
      export PATH="${pkgs.rsync}/bin:${pkgs.openssh}/bin:${pkgs.inetutils}/bin:${pkgs.coreutils}/bin:$PATH"
      set -euo pipefail
      if [ $# -lt 1 ]; then
        echo "Usage: send-to <file_or_dir> [target_host]"
        exit 1
      fi
      SRC="$1"
      ME="$(hostname)"
      if [ $# -ge 2 ]; then
        TARGET="$2"
      elif [ "$ME" = "sicily" ]; then
        TARGET="ninkear"
      else
        TARGET="sicily"
      fi
      ssh -o ConnectTimeout=4 "kimo@$TARGET" "mkdir -p ~/Drop"
      rsync -azP "$SRC" "kimo@$TARGET:~/Drop/"
      ssh "kimo@$TARGET" "DISPLAY=:0 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus notify-send 'Drop' 'Получен файл: $(basename "$SRC")'" 2>/dev/null || true
      echo "Sent $(basename "$SRC") -> $TARGET:~/Drop/"
    '')
    gh
    go
    gopls
    delve
    golangci-lint
    gcc
    gnumake
    zip
    unzip
    nixd
    alejandra
    kdePackages.qtdeclarative
    
    # python
    uv
    (python3.withPackages (ps:
      with ps; [
        dbus-python
        pygobject3
        flask
        requests
      ]))
  ];

  home.sessionVariables = {
    GOPATH = "$HOME/go";
    GOBIN = "$HOME/go/bin";
  };

  home.sessionPath = [ "$HOME/go/bin" ];

  home.shellAliases = {
    gr = "go run";
    gt = "go test ./...";
    gb = "go build";
    mpull = "git -C ~/meppo pull --ff-only";
    mpush = "git -C ~/meppo add -A && git -C ~/meppo commit -m 'chore: update meppo' && git -C ~/meppo push";
    check-all = "git -C ~/meppo add -A && nix build ~/meppo#nixosConfigurations.sicily.config.system.build.toplevel --dry-run && nix build ~/meppo#nixosConfigurations.ninkear.config.system.build.toplevel --dry-run && nix flake check ~/meppo";
    sync-push = "check-all && git -C ~/meppo commit -m 'chore: sync patch' && git -C ~/meppo push";
  };

  systemd.user.services.meppo-git-pull = {
    Unit = {
      Description = "Auto fast-forward pull meppo repo on desktop";
      After = [ "network-online.target" ];
    };
    Service = {
      Type = "oneshot";
      Environment = [
        "PATH=${pkgs.git}/bin:${pkgs.inetutils}/bin:${pkgs.libnotify}/bin:${pkgs.coreutils}/bin"
      ];
      ExecStart = ''
        ${pkgs.bash}/bin/bash -c 'cd ~/meppo && [ "$(hostname)" = "sicily" ] && git diff --quiet && git diff --cached --quiet && before=$(git rev-parse HEAD) && git pull --ff-only && after=$(git rev-parse HEAD) && [ "$before" != "$after" ] && notify-send "meppo" "Прилетел новый патч с ноутбука — выполни nrs"; true'
      '';
    };
  };

  systemd.user.timers.meppo-git-pull = {
    Unit = {
      Description = "Periodic git pull for meppo on desktop";
    };
    Timer = {
      OnBootSec = "2min";
      OnUnitActiveSec = "10min";
    };
    Install.WantedBy = [ "timers.target" ];
  };


  xdg.configFile."VSCodium/User/settings.json".source = config.lib.file.mkOutOfStoreSymlink "/home/kimo/meppo/vscodium/settings.json";
}
