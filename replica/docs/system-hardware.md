# System and hardware

The NixOS host is `sicily`, x86_64, with AMD graphics (`amdgpu` initrd module,
`services.xserver.videoDrivers = [ "amdgpu" ]`, `hardware.graphics.enable` and
32-bit graphics). `lact` is enabled as a service; `lact`, `radeontop`, `libva-utils`
and `mesa-demos` are installed system-wide. Query them manually; Replica has no GPU
control intent.

```sh
radeontop
glxinfo -B
systemctl status lact
```

Bluetooth is enabled with `hardware.bluetooth.enable`, powers on at boot, and
WirePlumber raises BlueZ session priority through `99-bluetooth-default`; `blueman`
is enabled. PipeWire has ALSA, 32-bit ALSA and Pulse compatibility. Device changes
can change the default source/sink, so inspect `wpctl status` before audio routing.

`SystemObserver` is a low-overhead user-runtime monitor, not a replacement for
`lact` or a telemetry daemon. Every configured interval (default 20 s) it reads
thermal/hwmon files, `/proc/meminfo`, free space on `/` and `/home`, and
`systemctl --user --failed --no-legend`. It also syntax-checks changed `replica/*.py`
and QML files. Thresholds and quiet mode persist in:

```text
~/.local/state/replica/observer_config.json
```

Default alerts: 85 °C, 90% RAM, less than 3 GiB disk; deduplication is 30 minutes.
The runtime can request `status`, `quiet_on` or `quiet_off`; do not add hardware
control commands without a broker validator and an explicit user-confirmed design.

Power-control investigations must distinguish the two hosts. `sicily` enables
`power-profiles-daemon`, while `ninkear` enables `services.tlp` and boots with
`amd_pstate=active`. A user-session QML process and `replica-runtime` do not inherit
root access to TLP or `/sys/devices/system/cpu/cpufreq`. Any new control path must
therefore trace the write operation and declare the required `security.polkit` or
`security.sudo` rule in the host-appropriate NixOS module before it is proposed.
