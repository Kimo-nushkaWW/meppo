# System and hardware: both hosts

Start with `inspect_system` targets `hardware` and `environment`. These observe the
current machine, not its peer. Read `modules/system/hardware.nix`, `services.nix`
and `hosts/<host>/hardware-configuration.nix`; do not infer driver support from a
CPU model or apply the current host's measurements to the other host.

## Host-specific settings

| Setting | sicily | ninkear |
| --- | --- | --- |
| Niri outputs | DP-1, DP-2 | eDP-1; touchpad and brightness binds |
| LACT, GameMode, Steam, Jellyfin | enabled | disabled |
| CPU governor | `performance` | not set by this module |
| kernel parameter | shared `amdgpu.ppfeaturemask=0xffffffff` | shared parameter plus `amd_pstate=disable` |
| zram, powertop | not enabled here | enabled |
| `services.tlp.enable` | false | false |
| power-profiles-daemon | enabled | enabled |

These are declared settings; inspect evaluated configuration and the live host before
concluding that a driver, mode or service is active. For example, as separate
`run_readonly` calls from the repository:

```json
{"intent":"run_readonly","cmd":"nix eval --json .#nixosConfigurations.sicily.config.services.lact.enable"}
{"intent":"run_readonly","cmd":"nix eval --json .#nixosConfigurations.ninkear.config.boot.kernelParams"}
{"intent":"run_readonly","cmd":"systemctl status power-profiles-daemon.service"}
{"intent":"run_readonly","cmd":"systemctl status tlp.service"}
```

The validator evaluates both hosts and rejects simultaneous TLP and
power-profiles-daemon. Power controls need the actual daemon, a complete write path
and the invoking uid/permissions, not only a UI getter. User QML and the Replica
runtime do not automatically have permission to write sysfs or run root commands.
Check declared polkit/sudo rules before proposing a change.

## Ninkear battery and microphone

`ninkear-battery-guard` is a system oneshot with a one-minute timer. While
`Discharging`, it warns once at 15% using `/tmp/bat_warned_15`; at 7% or less it
warns, waits 20 seconds, rechecks status, then suspends if still discharging.
It clears the warning marker when no longer discharging. Its notification targets
UID 1000's user bus; check the bus and notification server if the alert is absent.

```json
{"intent":"run_readonly","cmd":"systemctl status ninkear-battery-guard.timer"}
{"intent":"run_readonly","cmd":"journalctl -u ninkear-battery-guard.service -n 100 --no-pager"}
{"intent":"list_dir","path":"/sys/class/power_supply"}
```

`ninkear-mic-fix` runs after `sound.target` and tries ALSA cards 0 and 1: Capture
45%, Mic Boost and Internal Mic Boost 0%. It tolerates missing controls. For a quiet
microphone, inspect card/device and current routing before changing these values;
PipeWire source selection and ALSA gain are different layers.

## GPU and LACT

Both hosts declare `amdgpu` in initrd and X video drivers, graphics and 32-bit
support. LACT service and package are desktop-only. `radeontop`, `libva-utils` and
`mesa-demos` are declared in `configuration.nix`; availability and actual GPU
support must be checked on the host. `radeontop` is interactive, so use
`inspect_system` for initial facts rather than presenting it as `run_readonly`.

```json
{"intent":"run_readonly","cmd":"systemctl status lact.service"}
{"intent":"run_readonly","cmd":"journalctl -u lact.service -n 100 --no-pager"}
{"intent":"run_readonly","cmd":"lspci -nnk"}
```

The feature mask is a boot parameter, not proof every tuning capability is safe or
available. Replica has no general GPU-control intent. Inspect hardware and user
requirements before proposing tuning or host-specific permissions.

## Bluetooth and audio

Bluetooth powers on at boot in `hardware.nix`; `services.nix` enables PipeWire,
ALSA (including 32-bit), Pulse compatibility and a WirePlumber BlueZ rule with
`priority.session = 2000`. The rule influences priority; it does not guarantee a
particular default sink or profile. `inspect_system` target `audio` reports live
routing; `network` includes Bluetooth status when available. See
`pipewire-audio.md` for virtual microphone and graph boundaries.

```json
{"intent":"run_readonly","cmd":"systemctl --user status pipewire.service"}
{"intent":"run_readonly","cmd":"systemctl --user status wireplumber.service"}
{"intent":"run_readonly","cmd":"journalctl --user -u wireplumber.service -n 100 --no-pager"}
{"intent":"run_readonly","cmd":"systemctl status bluetooth.service"}
```

Don't restart services as a read-only diagnostic. A device reconnect may change the
actual default source or sink; compare the live graph with intended routing.

## Observer boundary

`system_observer.py` monitors thermals/hwmon, memory, free space, failed user units
and changed Replica Python/QML syntax. Defaults are 20-second polling, 85 °C, 90%
RAM, under 3 GiB free and 30-minute deduplication; settings and quiet mode live in
`~/.local/state/replica/observer_config.json`. It reports conditions and is not a
GPU tuning daemon or privileged power controller. Inspect the implementation when
changing thresholds or adding a new action, and validate new control through the
capability broker and user confirmation.
