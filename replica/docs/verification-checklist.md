# Verification before completion

Use the relevant sections for each change. Record actual results, skipped checks and
reasons; don't claim an application was exercised when only its source was parsed.

## Scope and investigation

- [ ] Read the complete existing target and call sites in this session. Checked the
      user's requested behavior and avoided unrelated edits.
- [ ] For a failure, followed `systematic-debugging.md`: logs, real executable,
      wrapper, environment, data and write path. A repeated failure led to new
      evidence, not another guessed variable or theme.
- [ ] Grouped dependent file changes in one `propose_config` batch; reviewed the
      staged result and source hashes. A proposal is not an applied change.

## Hosts and Nix

- [ ] Checked both `nixosConfigurations.sicily` and `.ninkear`, even for a shared
      module. A host-specific option uses the appropriate `hostName` condition.
- [ ] Evaluated effective values, not merely Nix syntax. For example, separate
      `run_readonly` calls (replace the attribute only after verifying its name):

```json
{"intent":"run_readonly","cmd":"nix eval --json .#nixosConfigurations.sicily.config.services.tlp.enable"}
{"intent":"run_readonly","cmd":"nix eval --json .#nixosConfigurations.ninkear.config.services.tlp.enable"}
{"intent":"run_readonly","cmd":"nix-instantiate --parse modules/home/soc-media.nix"}
```

- [ ] Checked desktop DP-1/DP-2 and laptop eDP-1 against the rendered Niri config;
      the shared KDL is transformed by `modules/home/niri.nix`.
- [ ] Compared `home.sessionVariables` with `systemd.user.sessionVariables` and
      service-specific `Environment`/PATH. For `DICPATH`, the project declares both
      session variable sets; a service does not inherit interactive Fish aliases.
- [ ] For generated assets, checked inputs, output paths, encoding and metadata.
      The actual Hunspell recipe uses `pkgs.runCommand` and `pkgs.glibc.bin`:

```nix
nativeBuildInputs = [ pkgs.glibc.bin ];
# In the runCommand body, for both .aff and .dic:
iconv -f KOI8-R -t UTF-8 "$input" > "$out/share/hunspell/ru_RU.aff"
sed -i 's/^SET KOI8-R/SET UTF-8/' "$out/share/hunspell/ru_RU.aff"
```

`$input` above is a placeholder, not the project's literal command; inspect
`modules/home/soc-media.nix` for the two actual store input paths.
- [ ] Verified third-party flake options and themes in the pinned upstream source
      via `fetch_url`/local reads and evaluated relevant configuration via
      `run_readonly` (`nix eval`). Never infer names from another version.
- [ ] Build/rebuild/activation is a separate state-changing operation; report
      whether it occurred and what remains to deploy.

## UI, locks and desktop integration

- [ ] Widget registered in `shell.qml` or `custom_modules.json`, with actual
      callbacks, `closeRequested()` and Escape handling; no placeholder controls.
- [ ] QML imports and `qmllint` environment match the relevant wrapper; `ListView`
      delegates have explicit height; asynchronous output is consumed after exit.
- [ ] Niri bind names match exported IPC functions and are valid on both hosts.
- [ ] No interactive GUI or lock-screen launch through `propose_shell`. Use
      `propose_skill` for supported existing GUI app actions; inspect logs and
      lint QML read-only to investigate a broken lock screen.
- [ ] For audio/recording, distinguished default source, sink monitor and temporary
      recording mix; inspected current graph before changing any route.

## Result and evidence

- [ ] Ran appropriate checks or explained why unavailable; read errors, not just
      exit status. Syntax validation is not a runtime or visual test.
- [ ] No secrets or private application data in the answer. Clearly distinguish
      observed facts, inferred cause, confirmed change and outstanding validation.
