# PipeWire audio in Replica

This project uses `pactl` (PulseAudio compatibility) for virtual routing and native 
PipeWire tools for playback and recording. Read this before changing recording, 
TTS, routing, or audio scripts.

## Command ownership

- `pactl` manages virtual sinks, sources, and loopbacks (via `pipewire-pulse`).
- `wpctl` controls PipeWire default devices, volume, mute, and node selection.
- `pw-cat` records or plays raw/encoded streams against PipeWire.
- `playerctl` controls MPRIS media players.
- `piper` synthesizes speech; `sox` converts/plays audio where required.

Nix provides executables through the Home Manager service `PATH`. Never add
`pyttsx3`, `pyaudio`, or `speech_recognition` as an improvised replacement.

## Discover devices

```sh
wpctl status
pactl list short sources
pactl list short sinks
```

Use `wpctl status` to find node ids and defaults. Use `pactl` names (e.g., `replica_sink`) 
for routing logic in `audio_manager.py`.

## Volume and media

```sh
wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%+
wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.50
wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle
playerctl play-pause
```

`0.50` is 50 percent in `wpctl` form. The runtime capability broker has an allowlist
for voice `volume` and `media` intents.

## Record and playback with pw-cat

```sh
pw-cat --record --rate 16000 --channels 1 --format s16 /tmp/replica-input.wav
pw-cat --playback --target replica_sink /tmp/replica-response.wav
```

`--target` accepts a node name or id. Verify it with `wpctl status` before treating 
a playback failure as a synthesis issue.

## Virtual sinks and microphones (pactl)

Replica creates a virtual pipeline so TTS can be routed to apps like Discord.

```sh
# 1. Create null sink (the 'cable' input)
sink_mod=$(pactl load-module module-null-sink \
  sink_name=replica_sink \
  sink_properties=device.description=Replica_Sink)

# 2. Create virtual source (the 'cable' output for apps)
mic_mod=$(pactl load-module module-remap-source \
  master=replica_sink.monitor \
  source_name=replica_mic \
  source_properties=device.description=Replica_Virtual_Mic)
```

Select `Replica_Virtual_Mic` in your application settings. To stop, use `pactl unload-module <id>`. 
`audio_manager.py` автоматизирует это, находя ID модулей по именам `replica_sink` и `replica_mic` в выводе `pactl list short modules`.

## Mix a physical microphone

To hear your own voice along with Replica in the virtual mic, loop your physical 
source into the `replica_sink`. `audio_manager.py` также принудительно возвращает 
статус дефолтного источника физическому устройству после создания петли, чтобы 
избежать рекурсии:

```sh
phys_src=$(pactl get-default-source)
loop_mod=$(pactl load-module module-loopback \
  source=$phys_src \
  sink=replica_sink \
  latency_msec=20)
pactl set-default-source $phys_src
```
## Split pw-cat playback

One `pw-cat` client has one target. For a WAV file, start two owned clients:

```sh
pw-cat --playback --target @DEFAULT_AUDIO_SINK@ /tmp/reply.wav &
out_pid=$!
pw-cat --playback --target replica_sink /tmp/reply.wav &
mic_pid=$!
wait "$out_pid" "$mic_pid"
```

For a raw mono s16 stream, `tee` can branch bytes; both branches must use the same
format. `tts_engine.py` already routes Piper raw audio to `replica_sink` only when
loopback is enabled; preserve that ownership and cancellation model.

## Defaults, per-device volume, and checks

```sh
wpctl status                              # ids, defaults, and node names
wpctl set-default <sink-id>
wpctl set-default <source-id>
wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.50
wpctl set-volume <node-id> 5%+
wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle
wpctl set-default <virtual-source-id>    # only when an app needs it globally
wpctl set-volume <virtual-source-id> 70%
```

`CapabilityBroker` only controls `@DEFAULT_AUDIO_SINK@` for voice `volume` intents;
direct device/source operations are administrative and require explicit validation.

## Piper to Sox pipeline

```sh
piper --model /path/to/voice.onnx --output_file /tmp/replica-tts.wav <<'EOF'
Привет, это локальная речь.
EOF
sox /tmp/replica-tts.wav -d
```

For stream workflows, use an intermediate WAV unless stdin/stdout formats are known.
The runtime owns TTS in `replica/tts_engine.py`; keep its process lifecycle intact.

## Diagnose routing

```sh
wpctl status
pw-cli info all
pw-dump > /tmp/pipewire-routing.json
```

Confirm the server, target node, mute, volume, selected sink, and physical device
independently. An exit status alone does not prove audible output.

## Common failures

- `pw-cat --record` captures the wrong default source after Bluetooth changes.
- A monitor source is mistaken for a physical microphone.
- The service cannot find `piper` or `sox` because its systemd `PATH` lacks them.
- A virtual node id or `pw-loopback` PID is discarded, preventing safe removal.
- `playerctl` controls a different active player.
- STT receives stereo/48 kHz audio instead of mono/16 kHz PCM.
- `wpctl set-default` fails with `is not a valid number` when passed a `node.name` instead of a numeric node id; resolve the id first via `pw-cli ls Node` or `wpctl status`.

## Change checklist

1. Read `nixos-hm.md` for runtime `PATH` before adding an executable.
2. Verify nodes with `wpctl`/`pw-cli`, not assumptions.
3. Keep record/play processes owned and cancellable.
4. Test one short capture and playback on the real target.
5. Keep temporary WAV paths private and remove them after a completed workflow.
6. Never send microphone audio to a remote service unless explicitly required.


Use `inspect_system` target `audio` to inspect the live graph; use `run_readonly` for permitted status and journal queries. Check the actual default sink and source before changing loopbacks.
