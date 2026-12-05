{pkgs, ...}: {
  home.packages = with pkgs; [
    discord
    telegram-desktop
    (writeShellApplication {
      name = "niri-record";
      runtimeInputs = [wf-recorder jq libnotify procps coreutils];
      text = ''
        if pgrep -x "wf-recorder" > /dev/null; then
          pkill -SIGINT -x "wf-recorder"
          notify-send "Запись экрана" "Видео сохранено в ~/Videos/Recordings"
          exit 0
        fi

        OUTPUT=$(niri msg --json focused-output | jq -r '.name')

        if [ -z "$OUTPUT" ] || [ "$OUTPUT" == "null" ]; then
          notify-send "Ошибка записи" "Не удалось определить активный монитор"
          exit 1
        fi

        mkdir -p "$HOME/Videos/Recordings"
        FILE="$HOME/Videos/Recordings/rec_''${OUTPUT}_$(date +'%Y-%m-%d_%H-%M-%S').mp4"

        notify-send "Запись экрана ($OUTPUT)" "Запись началась..."
        wf-recorder -o "$OUTPUT" -a -f "$FILE" &
      '';
    })
    (writeShellApplication {
      name = "niri-record-mic";
      runtimeInputs = [wf-recorder jq libnotify procps coreutils pulseaudio]; # pulseaudio дает утилиту pactl
      text = ''
          # Функция очистки виртуальных аудиоустройств
          cleanup_audio() {
            pactl list short modules | grep "niri_rec_mix" | awk '{print $1}' | xargs -r -n1 pactl unload-module
          }

          if pgrep -x "wf-recorder" > /dev/null; then
            pkill -SIGINT -x "wf-recorder"
            # Ждем завершения записи файла перед удалением аудио-микшера
            while pgrep -x "wf-recorder" > /dev/null; do sleep 0.1; done
            cleanup_audio
            notify-send "Запись (Микрофон + Система)" "Видео сохранено в ~/Videos/Recordings"
            exit 0
          fi

        OUTPUT=$(niri msg --json focused-output | jq -r '.name')
          if [ -z "$OUTPUT" ] || [ "$OUTPUT" == "null" ]; then
            notify-send "Ошибка записи" "Не удалось определить активный монитор"
            exit 1
          fi

          # На всякий случай чистим зависшие модули от прошлых сбоев
          cleanup_audio

          # Создаем виртуальный микшер и направляем туда звук системы и микрофон
          pactl load-module module-null-sink sink_name=niri_rec_mix sink_properties=device.description="Niri_Record_Mix" > /dev/null
          pactl load-module module-loopback source="@DEFAULT_SINK@.monitor" sink=niri_rec_mix latency_msec=1 > /dev/null
          pactl load-module module-loopback source="@DEFAULT_SOURCE@" sink=niri_rec_mix latency_msec=1 > /dev/null

          mkdir -p "$HOME/Videos/Recordings"
          FILE="$HOME/Videos/Recordings/rec_full_''${OUTPUT}_$(date +'%Y-%m-%d_%H-%M-%S').mp4"

          notify-send "Запись со звуком и микрофоном ($OUTPUT)" "Запись началась..."
          wf-recorder -o "$OUTPUT" -a="niri_rec_mix.monitor" -f "$FILE" &
      '';
    })
  ];
}
