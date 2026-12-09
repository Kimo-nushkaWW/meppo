# PipeWire audio in Replica
This project runs audio through PipeWire/WirePlumber compatibility tools, not Python
audio packages. Read this before changing recording, TTS, routing, or audio scripts.
## Command ownership
- `wpctl` controls PipeWire default devices and volume.
- `pactl` manages PulseAudio-compatible virtual sinks/sources.
- `pw-cat` records or plays raw/encoded streams against PipeWire.
- `playerctl` controls MPRIS media players.
- `piper` synthesizes speech; `sox` converts/plays audio where required.
- Nix provides executables through the Home Manager service `PATH`.
Never add `pyttsx3`, `pyaudio`, or `speech_recognition` as an improvised replacement.
They are not declared project dependencies and will not be present in the Nix runtime.
## Discover devices
```sh
wpctl status
wpctl get-volume @DEFAULT_AUDIO_SINK@
pactl get-default-sink
pactl get-default-source
pactl list short sinks
pactl list short sources
```
Use `wpctl status` to find ids and default routing. Names may differ between boots.
Do not hard-code a card id when `@DEFAULT_AUDIO_SINK@` is the intended target.
## Volume and media
```sh
wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%+
wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.50
wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle
playerctl play-pause
playerctl next
playerctl previous
```
`0.50` is 50 percent in `wpctl` form. The runtime's capability broker has an allowlist
for its voice `volume` and `media` intents; extend that broker deliberately for new
actions rather than running unvalidated shell text.
## Record with pw-cat
```sh
pw-cat --record /tmp/replica-input.wav
pw-cat --record --target @DEFAULT_AUDIO_SOURCE@ /tmp/replica-input.wav
pw-cat --record --rate 16000 --channels 1 --format s16 /tmp/replica-input.wav
```
`--record` makes `pw-cat` a capture client. Confirm the installed command supports a
symbolic target before relying on it; otherwise pass a node name/id found via status.
Record format must match the later STT consumer. A Whisper pipeline commonly needs
mono PCM at 16 kHz.
Stop a foreground recording with its owned process signal. Do not launch a detached
recording process and then guess which PID to stop.
## Playback and target sinks
```sh
pw-cat --playback /tmp/replica-response.wav
pw-cat --playback --target @DEFAULT_AUDIO_SINK@ /tmp/replica-response.wav
pw-cat --playback --target replica_sink /tmp/replica-response.wav
```
`--target` routes the client to a sink name or id. Verify target existence with
`pactl list short sinks` before treating a playback failure as a synthesis issue.
## Virtual sinks and microphones
Create a null sink with a monitor/source class only when a feature actually needs a
virtual microphone. The PulseAudio server returns a module id; retain it for cleanup.
```sh
pactl load-module module-null-sink \
  sink_name=replica_sink \
  sink_properties=device.description=Replica_Sink \
  media.class=Audio/Source/Virtual
pactl list short sinks
pactl list short sources
pactl set-default-sink replica_sink
```
Some WirePlumber/Pulse compatibility versions require properties in `sink_properties`:
```sh
pactl load-module module-null-sink \
  sink_name=replica_sink \
  sink_properties='media.class=Audio/Source/Virtual device.description=Replica_Sink'
```
The null sink normally exposes `replica_sink.monitor` as a source. Check actual names
with `pactl list short sources`; do not assume a virtual source was created merely
because the module command returned an id.
```sh
pactl unload-module 42
pactl set-default-source replica_sink.monitor
```
Unload only the exact module id created by this feature. A virtual sink changes the
session graph; creating it at every invocation leaks nodes and confuses user routing.
## Piper to Sox pipeline
Piper emits WAV audio. A simple local synthesis/playback path is:
```sh
piper --model /path/to/voice.onnx --output_file /tmp/replica-tts.wav <<'EOF'
Привет, это локальная речь.
EOF
sox /tmp/replica-tts.wav -d
```
For stream-oriented workflows, use an explicit intermediate WAV unless both commands'
formats and stdin/stdout options were verified. The project runtime owns TTS in
`replica/tts_engine.py`; keep its process lifecycle and cancellation behavior intact.
## Diagnose routing
```sh
wpctl status
pactl info
pactl list short sink-inputs
pactl list short source-outputs
pw-cli ls Node
```
The usual sequence is: confirm server, confirm target node, run `pw-cat` manually,
then inspect client routing. A command exit status alone does not prove audible output.
Check mute, volume, selected sink, and physical device independently.
## Common failures
- `pw-cat --record` captures the wrong default source after Bluetooth changes.
- A monitor source is mistaken for a physical microphone.
- The service cannot find `piper` or `sox` because its systemd `PATH` lacks them.
- A `pactl` module id is discarded, preventing safe removal.
- `playerctl` succeeds but controls a different active player.
- An STT model receives stereo/48 kHz audio instead of expected mono/16 kHz PCM.
## Change checklist
1. Read `nixos-hm.md` for runtime `PATH` before adding an executable.
2. Verify nodes with `wpctl`/`pactl`, not assumptions.
3. Keep record/play processes owned and cancellable.
4. Test one short capture and playback on the real target.
5. Keep temporary WAV paths private and remove them after a completed workflow.
6. Never send microphone audio to a remote service unless the feature explicitly requires it.
