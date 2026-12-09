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
xdg.configFile."niri/config.kdl".source = ../../niri/config.kdl;
xdg.configFile."quickshell".source =
  config.lib.file.mkOutOfStoreSymlink "/home/kimo/meppo/replica";
```
The Niri file is copied/linked declaratively. Quickshell intentionally uses an
out-of-store symlink for fast source iteration. Do not replace the latter with a
store copy unless changing the development workflow on purpose.
## Home Manager user services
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
