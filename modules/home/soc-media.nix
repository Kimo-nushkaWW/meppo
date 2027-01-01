{pkgs, inputs, config, ...}: let
  recordRuntimeInputs = with pkgs; [
    wf-recorder
    jq
    libnotify
    procps
    coreutils
    pulseaudio
    quickshell
    niri
    gnugrep
    gawk
    findutils
  ];

  recordScript = ''
    MODE="''${1:-screen}"

    cleanup_audio() {
      # Игнорируем отсутствие старого микшера при обычном старте.
      pactl list short modules | grep "niri_rec_mix" | awk '{print $1}' | xargs -r -n1 pactl unload-module || true
    }

    if pgrep -x "wf-recorder" > /dev/null; then
      pkill -SIGINT -x "wf-recorder" || true
      while pgrep -x "wf-recorder" > /dev/null; do sleep 0.1; done
      cleanup_audio
      quickshell ipc call replica setRecording "" || true
      notify-send "Запись остановлена" "Видео сохранено в ~/Videos/Recordings"
      exit 0
    fi

    OUTPUT=$(niri msg --json focused-output | jq -r '.name')
    if [ -z "$OUTPUT" ] || [ "$OUTPUT" == "null" ]; then
      notify-send "Ошибка записи" "Не удалось определить активный монитор"
      exit 1
    fi

    mkdir -p "$HOME/Videos/Recordings"
    cleanup_audio

    if [ "$MODE" == "mic" ]; then
      pactl load-module module-null-sink sink_name=niri_rec_mix sink_properties=device.description="Niri_Record_Mix" > /dev/null
      pactl load-module module-loopback source="@DEFAULT_SINK@.monitor" sink=niri_rec_mix latency_msec=1 > /dev/null
      pactl load-module module-loopback source="@DEFAULT_SOURCE@" sink=niri_rec_mix latency_msec=1 > /dev/null
      FILE="$HOME/Videos/Recordings/rec_full_''${OUTPUT}_$(date +'%Y-%m-%d_%H-%M-%S').mp4"
      AUDIO_ARGS=(-a="niri_rec_mix.monitor")
      LABEL="Экран + Микрофон"
    else
      FILE="$HOME/Videos/Recordings/rec_''${OUTPUT}_$(date +'%Y-%m-%d_%H-%M-%S').mp4"
      AUDIO_ARGS=(-a)
      LABEL="Экран"
    fi

    (
      # shellcheck disable=SC2329
      finish_recording() {
        cleanup_audio
        quickshell ipc call replica setRecording "" || true
      }

      trap 'exit 130' INT
      trap 'exit 143' TERM
      trap finish_recording EXIT

      quickshell ipc call replica setRecording "$MODE" || true
      notify-send "Запись ($LABEL)" "Старт на мониторе $OUTPUT..."
      wf-recorder -o "$OUTPUT" "''${AUDIO_ARGS[@]}" -f "$FILE"
    ) &
  '';

  recordApp = pkgs.writeShellApplication {
    name = "niri-record";
    runtimeInputs = recordRuntimeInputs;
    text = recordScript;
  };

  ru_RU_utf8 = pkgs.runCommand "hunspell-dict-ru-ru-utf8" { nativeBuildInputs = [ pkgs.glibc.bin ]; } ''
    mkdir -p $out/share/hunspell
    # Перекодируем .aff и .dic из KOI8-R в UTF-8
    iconv -f KOI8-R -t UTF-8 ${pkgs.hunspellDicts.ru_RU}/share/hunspell/ru_RU.aff > $out/share/hunspell/ru_RU.aff
    iconv -f KOI8-R -t UTF-8 ${pkgs.hunspellDicts.ru_RU}/share/hunspell/ru_RU.dic > $out/share/hunspell/ru_RU.dic
    # Исправляем заголовок SET в .aff файле, чтобы hunspell знал о смене кодировки
    sed -i 's/^SET KOI8-R/SET UTF-8/' $out/share/hunspell/ru_RU.aff
  '';
in {
  imports = [inputs.spicetify-nix.homeManagerModules.default];

  programs.spicetify = let
    spicePkgs = inputs.spicetify-nix.legacyPackages.${pkgs.system};
  in {
    enable = true;
    enabledExtensions = with spicePkgs.extensions; [
      adblock
      hidePodcasts
      shuffle # shuffle+
    ];
    theme = spicePkgs.themes.comfy;
    colorScheme = "rose-pine";
  };

  home.sessionVariables = {
    DICPATH = "${config.home.profileDirectory}/share/hunspell";
  };
  systemd.user.sessionVariables = {
    DICPATH = "${config.home.profileDirectory}/share/hunspell";
  };

  home.file.".local/share/TelegramDesktop/tdata/dictionaries/ru_RU/ru_RU.aff" = {
    source = "${ru_RU_utf8}/share/hunspell/ru_RU.aff";
    force = true;
  };
  home.file.".local/share/TelegramDesktop/tdata/dictionaries/ru_RU/ru_RU.dic" = {
    source = "${ru_RU_utf8}/share/hunspell/ru_RU.dic";
    force = true;
  };
  xdg.mimeApps = {
    enable = true;
    defaultApplications = {
      "image/jpeg" = ["imv.desktop"];
      "image/png" = ["imv.desktop"];
      "image/gif" = ["imv.desktop"];
      "image/webp" = ["imv.desktop"];
      "image/bmp" = ["imv.desktop"];
      "image/tiff" = ["imv.desktop"];
      "video/mp4" = ["mpv.desktop"];
      "video/webm" = ["mpv.desktop"];
      "video/x-matroska" = ["mpv.desktop"];
      "video/quicktime" = ["mpv.desktop"];
      "video/x-flv" = ["mpv.desktop"];
      "video/x-msvideo" = ["mpv.desktop"];
      "video/x-ms-wmv" = ["mpv.desktop"];
      "video/mpeg" = ["mpv.desktop"];
    };
  };

  home.packages = with pkgs; [
    mpv
    imv
    vesktop
    telegram-desktop
    hunspell
    ru_RU_utf8
    hunspellDicts.en_US
    pulseaudio
    playerctl
    wireplumber
    (pkgs.callPackage ./mcli-pkg.nix { })
    recordApp
    (writeShellApplication {
      name = "niri-record-mic";
      runtimeInputs = [recordApp];
      text = ''
        exec niri-record mic
      '';
    })
  ];
}
