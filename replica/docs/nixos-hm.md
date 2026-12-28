# NixOS and Home Manager in meppo
Read this before changing Nix modules, desktop packages, or `systemd.user.services`.
## Repository topology
```text
flake.nix                 flake inputs and nixosConfigurations.sicily
configuration.nix         main NixOS entry point
modules/system/           system modules
home.nix                  Home Manager entry point for user kimo
modules/home/             Home Manager modules
modules/home/niri.nix     Niri, Quickshell, Replica runtime service
```
`flake.nix` imports Home Manager as a NixOS module and imports `home.nix` for `kimo`.
Do not add a user package to `configuration.nix` when it belongs only to the desktop
user; prefer the applicable module under `modules/home/`.
## Flake shape
```nix
{
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  outputs = { nixpkgs, home-manager, ... } @ inputs: {
    nixosConfigurations.sicily = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [
        ./configuration.nix
        home-manager.nixosModules.home-manager
      ];
    };
  };
}
```
Inputs are pinned in `flake.lock`. Do not manually change the lock file while making
an unrelated service or QML change. Preserve `specialArgs`/`extraSpecialArgs` if a
module needs flake inputs.
## Module arguments and packages
```nix
{ lib, config, pkgs, ... }: {
  home.packages = with pkgs; [
    quickshell
    piper-tts
    sox
  ];
}
```
`with pkgs` is local to this list. Outside it, use `pkgs.packageName`. A package being
installed interactively does not make it available to a declarative service after
rebuild; add it to the relevant Nix module and its service PATH when necessary.
## Managed config files
```nix
xdg.configFile."niri/config.kdl".text = /* rendered per host in modules/home/niri.nix */ "...";
xdg.configFile."quickshell".source =
  config.lib.file.mkOutOfStoreSymlink "/home/kimo/meppo/replica";
```
The Niri file is rendered declaratively from the shared source with host-specific changes. Quickshell intentionally uses an
out-of-store symlink for fast source iteration. Do not replace the latter with a
store copy unless changing the development workflow on purpose.
## Home Manager user services
Home Manager service syntax is Nix attribute syntax mapped to systemd units.

```nix
programs.ssh = {
  enable = true;
  settings = {
    "*" = {
      AddKeysToAgent = "yes";
      SetEnv = {
        TERM = "xterm-256color";
      };
    };
  };
};
```
Home Manager service syntax is Nix attribute syntax mapped to systemd units.
```nix
systemd.user.services.replica-runtime = {
  Unit = {
    Description = "Replica resident voice and agent runtime";
    After = [ "default.target" ];
  };
  Service = {
    ExecStart = "${lib.getExe pkgs.python3} ${config.xdg.configHome}/quickshell/runtime_server.py";
    Restart = "always";
    RestartSec = 2;
  };
  Install.WantedBy = [ "default.target" ];
};
```
The user service does not inherit an interactive Fish shell profile. Never rely on
aliases, shell functions, or a manually exported terminal `PATH`.
## Service PATH
Set executable lookup explicitly in `Service.Environment`, using `lib.makeBinPath`.
```nix
Service.Environment = [
  "PATH=${lib.makeBinPath [
    pkgs.python3
    pkgs.pulseaudio
    pkgs.whisper-cpp-vulkan
    pkgs.llama-cpp-vulkan
    pkgs.niri
    pkgs.piper-tts
    pkgs.sox
  ]}:/run/current-system/sw/bin"
];
```
`lib.makeBinPath` produces paths to package `bin` directories. Add a command here
when `runtime_server.py` or a child process runs it. Adding only `home.packages` is
not enough for a systemd user service.
Keep any project-specific fallback paths only when actually required. Prefer a Nix
package over a hard-coded `/home/kimo/.nix-profile/bin` dependency.
## Activation actions
```nix
home.activation.ensureNiriColors = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
  if [ ! -e "$HOME/.config/niri/colors.kdl" ]; then
    install -Dm644 /dev/null "$HOME/.config/niri/colors.kdl"
  fi
'';
```
Activation snippets run during Home Manager activation. Make them idempotent. Do not
put recurring daemon behavior here; use `systemd.user.services` instead.
## Nix syntax details
```nix
let
  system = "x86_64-linux";
in {
  services.example.enable = true;
  environment.variables.FOO = "bar";
  imports = [ ./child.nix ];
}
```
Lists use whitespace-separated values, strings need quotes, and every assignment ends
with `;`. Attribute paths can be dotted. `//` is an attribute-set merge, not a
comment. Use `#` for comments.
## Parse before a full rebuild
```sh
nix-instantiate --parse modules/home/niri.nix
nix-instantiate --parse flake.nix
nix-instantiate --parse home.nix
```
This catches syntax errors only; it does not evaluate package option types or activate
the configuration. Parse the exact edited file first. Broader rebuilds are an explicit
deployment action and should not be guessed or performed for a narrow code change.
## Service diagnostics
```sh
systemctl --user status replica-runtime
systemctl --user restart replica-runtime
journalctl --user -u replica-runtime -n 100 --no-pager
```
Use these after activation when debugging an existing service. A successful Nix parse
cannot show an executable missing from the service path or a runtime Python exception.

## Declared stack: exact availability

| Location | Declares |
| --- | --- |
| `modules/home/niri.nix` | `whisper-cpp-vulkan`, `llama-cpp-vulkan`, `quickshell`, `socat`, Qt declarative, `awww`, `matugen`; the `replica-runtime` unit's PATH also includes `pulseaudio`, `niri`, `wl-clipboard`, `procps`, `piper-tts`, and `sox`. |
| `modules/home/soc-media.nix` | Discord, Telegram, `playerctl`, `wireplumber`, and the generated `niri-record` / `niri-record-mic` commands; recording has `wf-recorder`, `jq`, `libnotify`, PipeWire's Pulse tools and Niri in its runtime inputs. |
| `modules/home/dev.nix` | `uv` and `python3.withPackages` containing `dbus-python`, `pygobject3`, `flask`, and `requests`. |
| `configuration.nix` | `wf-recorder`, `jq`, `wl-clipboard`, `wl-clip-persist`, `cliphist`, `lact`, `radeontop`, `libva-utils`, `mesa-demos`, `fuzzel`, `xwayland-satellite`, `pavucontrol`, `libnotify`, and desktop/file tools. |

`whisper-cli` comes from `whisper-cpp-vulkan`; `llama-server` comes from
`llama-cpp-vulkan`. The runtime can start an optional fast local router when
`REPLICA_FAST_LLM_MODEL` is configured, while the architect uses the configured cloud pool. Piper and Sox are available to the
user service because they are explicitly in its PATH; they are not currently listed
in `home.packages`. `tts_engine.py` can fall back to `ffmpeg`, but **ffmpeg is not
declared in this flake or runtime PATH**. Do not write a feature that assumes it.

## Python and local services

Do not use `pip install` or make a venv at runtime. Add a Python dependency to the
`python3.withPackages (ps: with ps; [ ... ])` list in `modules/home/dev.nix` (or a
purpose-built Nix package), then rebuild. A running systemd service sees only its
declared PATH, not Fish aliases or an interactive `uv` environment.

`modules/system/services.nix` enables PipeWire with Pulse compatibility and SearXNG:

```text
SearXNG JSON endpoint: http://127.0.0.1:8888/search?q=<query>&format=json
bind address:          127.0.0.1
formats:               html, json
```

`architect_tools.web_search_docs()` uses that endpoint by default, then falls back to
Wikipedia/DuckDuckGo Lite if it is unavailable. It is local-only; never document it
as a public web service.

For the resident daemon use the full unit name:

```sh
systemctl --user status replica-runtime.service
systemctl --user restart replica-runtime.service
journalctl --user -u replica-runtime.service -n 100 --no-pager
```

## Activation boundary

The source for Quickshell is an out-of-store link:
`~/.config/quickshell -> /home/kimo/meppo/replica`. QML/Python changes therefore
appear at that path immediately, but the Python daemon still needs its explicit
restart. Niri's source is `niri/config.kdl`; `colors.kdl` is ensured empty at
activation and later generated by Matugen. The Fish `wallpaper <file>` helper calls
`awww img` and then `matugen image`, updating Niri, Kitty, and
`~/.local/state/replica/colors.json` from the three templates.
## Frequent mistakes
- Adding a command to `home.packages` but not `Service.Environment`.
- Using system-level `systemd.services` for a desktop session process.
- Editing a generated `~/.config` file instead of its project source.
- Omitting `;` after an assignment or mixing JSON commas into Nix.
- Putting a Home Manager option in `modules/system/` without the HM context.
- Changing `flake.lock` while only adding one service executable.
## Checklist
1. Identify system versus user ownership.
2. Read the target module and preserve its argument list.
3. Add runtime executables to both package declaration and service PATH where needed.
4. Run `nix-instantiate --parse` on the edited Nix file.

## Adding missing packages (`modules/home/*.nix`)
Check the `Home Modules` map in `README.md` to pick the matching module under `modules/home/` (or create `modules/home/<domain>.nix` via `create_file` and add `./<domain>.nix` to `imports` in `modules/home/default.nix`).
Never dump unrelated packages into `home.nix` or `configuration.nix`.
Because Home Manager is integrated into the NixOS flake (`flake.nix`), always remind the user in `reply` after applying a `.nix` edit to run: `sudo nixos-rebuild switch --flake ~/meppo#sicily` (or `~/meppo#ninkear` on the laptop`.

## Hosts (`sicily` and `ninkear`)
- Both hosts share `configuration.nix`, `home.nix`, `modules/`, `niri/`, `matugen/`, and `replica/`.
- Host-specific behavior is gated via `hostName` (`"sicily"` for desktop, `"ninkear"` for laptop).
- Users can transfer files between hosts with `send-to <path>` (lands in `~/Drop/` on peer `.local` host) or `localsend`.


## Host isolation, environment and external options

Use `hostName == "sicily"` or `hostName == "ninkear"` for host-specific
settings. `modules/home/niri.nix` renders desktop DP-1/DP-2 or laptop eDP-1,
touchpad and brightness binds; inspect both results after changing shared settings.
`home.sessionVariables` supplies the login environment; `systemd.user.sessionVariables`
sets the user manager environment. `soc-media.nix` declares `DICPATH` in both because
services and interactive applications can start from different environments.

For assets, `soc-media.nix` uses `pkgs.runCommand` with `pkgs.glibc.bin` in
`nativeBuildInputs` for `iconv`, converts Hunspell KOI8-R files to UTF-8 and updates
`SET` in the affix file. `glibcLocales` is not the iconv executable package.
Before choosing an external flake module option, inspect its pinned source with
`fetch_url` or local `list_dir`/`read_file`, and use `run_readonly` with `nix eval`
to check the actual evaluated option or value. Do not invent option names.
