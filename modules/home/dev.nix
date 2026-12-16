{pkgs, ...}: let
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

     userSettings = {
        "explorer.confirmDelete" = false;
        "security.workspace.trust.untrustedFiles" = "open";
        "editor.fontFamily" = "Monocraft";
        "editor.cursorBlinking" = "expand";
        "editor.cursorSmoothCaretAnimation" = "on";
        "editor.fontLigatures" = true;
        "workbench.editor.empty.hint" = "hidden";

        "terminal.integrated.fontFamily" = "Monocraft";
        "diffEditor.renderSideBySide" = false;
        "diffEditor.ignoreTrimWhitespace" = false;
        "emmet.triggerExpansionOnTab" = true;

        "files.autoSave" = "afterDelay";
        "files.autoSaveDelay" = 1000;
        "workbench.colorTheme" = "Monokai Pro";
        "explorer.fileNesting.patterns" = {
          "*.ts" = "\${capture}.js";
          "*.js" = "\${capture}.js.map, \${capture}.min.js, \${capture}.d.ts";
          "*.jsx" = "\${capture}.js";
          "*.tsx" = "\${capture}.ts";
          "tsconfig.json" = "tsconfig.*.json";
          "package.json" = "package-lock.json, yarn.lock, pnpm-lock.yaml, bun.lockb, bun.lock";
          "*.sqlite" = "\${capture}.\${extname}-*";
          "*.db" = "\${capture}.\${extname}-*";
          "*.sqlite3" = "\${capture}.\${extname}-*";
          "*.db3" = "\${capture}.\${extname}-*";
          "*.sdb" = "\${capture}.\${extname}-*";
          "*.s3db" = "\${capture}.\${extname}-*";
        };

        # Настройки редактора
        "editor.minimap.enabled" = true;
        "editor.fontSize" = 17;
        "editor.find.seedSearchStringFromSelection" = "selection";
        "editor.autoClosingComments" = "always";
        "editor.autoClosingQuotes" = "always";
        "editor.definitionLinkOpensInPeek" = true;
        "explorer.autoReveal" = false;
        "workbench.list.openMode" = "doubleClick";
        "editor.hover.delay" = 1000;
        "editor.stickyScroll.enabled" = false;
        "editor.scrollbar.horizontal" = "visible";
        "editor.scrollbar.vertical" = "visible";
        "editor.scrollbar.scrollByPage" = true;
        "editor.selectionHighlight" = false;
        "editor.unicodeHighlight.ambiguousCharacters" = false;
        "editor.unicodeHighlight.includeStrings" = false;
        "search.defaultViewMode" = "tree";
        "debug.inlineValues" = "on";
        "debug.terminal.clearBeforeReusing" = true;
        "workbench.editor.enablePreview" = false;

        # Настройки терминала
        "terminal.integrated.cursorStyle" = "line";
        "terminal.integrated.cursorBlinking" = true;
        "terminal.integrated.cursorWidth" = 2;
        "terminal.integrated.fontSize" = 19;
        "terminal.integrated.allowedLinkSchemes" = [
          "file"
          "http"
          "https"
          "mailto"
          "vscode"
          "vscode-insiders"
          "docker-desktop"
        ];

        # Отключение ненужных функций
        "editor.accessibilitySupport" = "off";
        "editor.roundedSelection" = false;
        "window.density.editorTabHeight" = "compact";
        "window.commandCenter" = false;
        "explorer.compactFolders" = false;
        "workbench.startupEditor" = "none";
        "workbench.cloudChanges.autoResume" = "off";
        "workbench.cloudChanges.continueOn" = "off";
        "workbench.enableExperiments" = false;
        "workbench.quickOpen.closeOnFocusLost" = false;

        # Настройки Go и Python
        "gopls" = {
          "ui.navigation.expandWorkspaceToModule" = true;
        };
        "python.languageServer" = "Jedi";
        "python.analysis.typeCheckingMode" = "off";
        "python.analysis.diagnosticMode" = "workspace";
        "python.analysis.autoSearchPaths" = true;
        "python.analysis.autoImportCompletions" = true;
        "python.analysis.importFormat" = "absolute";
        "python.analysis.completeFunctionParens" = true;
        "python.analysis.autoFormatStrings" = true;
        "python.analysis.indexing" = true;

        # Настройки Nix
        "nix.enableLanguageServer" = true;
        "nix.formatterPath" = "alejandra";
        "nix.serverPath" = "nixd";
        "nix.serverSettings" = {
          "nixd" = {
            "formatting" = {
              "command" = [ "alejandra" ];
            };
            "nixpkgs" = {
              "expr" = "import <nixpkgs> { }";
            };
            "options" = {
              "home-manager" = {
                "expr" = ''(builtins.getFlake "/nix/store/cvadpmpw2v6wjzicfpgbbcw0aav36dh2-source").nixosConfigurations.sicily.options.home-manager.users.type.getSubOptions []'';
              };
              "nixos" = {
                "expr" = ''(builtins.getFlake "/nix/store/cvadpmpw2v6wjzicfpgbbcw0aav36dh2-source").nixosConfigurations.sicily.options'';
              };
            };
          };
        };

        # Дополнительные настройки
        "editor.inlineSuggest.showToolbar" = "always";
        "roo-cline.debug" = false;
      };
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

  home.shellAliases = {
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

}
