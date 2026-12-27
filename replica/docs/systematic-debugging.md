# Systematic debugging: playbook

Use this guide for a failure, regression, crash, or a report that a previous change
«не помогло». Work from observed behavior to a reproducible cause. Do not present a
proposed fix as applied, or a successful syntax check as proof of runtime behavior.

## 1. Fix the observation and scope

1. Identify the host (`sicily` or `ninkear`), affected app, action, actual result,
   expected result and when it started. Ask only for facts unavailable to tools.
2. Use `inspect_system` with `processes`, `logs`, `windows`, `hardware`, or
   `environment` as appropriate. Capture the error and its timestamp.
3. Follow the whole path: key binding → wrapper → executable → configuration →
   data → service → external call. `search_code` locates callers; `read_file`
   reads them, including error handling and writes, not only the status label.
4. If a file is truncated, continue with `start_line`. Read the actual target
   file in this session before proposing changes.

For power or service bugs, `validate_investigation` expects environment evidence
and a service search. It can reject a getter-only patch or error suppression that
does not repair the failing operation. Search old and new CLI consumers before
replacing a daemon. Check uid, polkit/sudo boundary, both host definitions and
active services; observed permissions matter more than an assumed desktop session.

## 2. Trace packaged executables

A name on PATH may be a symlink to a Nix wrapper, another wrapper, and then a binary.
Use separate tool calls (no shell operators in `run_readonly`):

```json
{"intent":"run_readonly","cmd":"which qylock-lock"}
{"intent":"run_readonly","cmd":"readlink -f /run/current-system/sw/bin/qylock-lock"}
{"intent":"read_file","files":["/run/current-system/sw/bin/qylock-lock"]}
{"intent":"list_dir","path":"/nix/store/OBSERVED-PACKAGE"}
```

Replace `OBSERVED-PACKAGE` with the path actually returned by the tools. Follow
`exec`, environment exports, `--prefix`/`--set`, config paths and the next script.
Inspect the executable and imports under that store path, not a guessed package.
`read_file`/`list_dir` enforce sensitive-path rules and OS permissions; binary
files need diagnostic utilities rather than text reading.

```json
{"intent":"run_readonly","cmd":"file /nix/store/OBSERVED-PACKAGE/bin/PROGRAM"}
{"intent":"run_readonly","cmd":"ldd /nix/store/OBSERVED-PACKAGE/bin/PROGRAM"}
{"intent":"run_readonly","cmd":"strings /nix/store/OBSERVED-PACKAGE/bin/PROGRAM"}
```

`ldd` is for trusted binaries; it may execute code for some executables. Prefer
`readelf` for an untrusted executable. Output is bounded; avoid dumping secrets.
Do not assume wrapper variables survived into a systemd user service: inspect the
unit and compare the actual environment. Never print credential-bearing variables.

## 3. Logs and QML

```json
{"intent":"run_readonly","cmd":"systemctl --user status replica-runtime.service"}
{"intent":"run_readonly","cmd":"journalctl --user -u replica-runtime.service -n 100 --no-pager"}
{"intent":"run_readonly","cmd":"systemctl status lact.service"}
{"intent":"run_readonly","cmd":"qmllint /home/kimo/meppo/replica/shell.qml"}
```

The project wrapper in `modules/home/niri.nix` redirects its no-argument
Quickshell launch to `/tmp/quickshell.log`; `inspect_system` logs can retrieve it.
A manually launched process or another wrapper may log elsewhere. Missing imports
in `qmllint` can reflect its import path, not invalid application code: compare
actual wrapper and service paths and pass a measured `QML_IMPORT_PATH` in `env`.
See `quickshell.md` for a lock-screen example. Do not launch a GUI or lock screen
via `propose_shell` to diagnose it.

## 4. Source, rendered configuration and application data

Home Manager transforms `niri/config.kdl` in `modules/home/niri.nix`: inspect both
source and `~/.config/niri/config.kdl`, then check which host produced the latter.
The runtime unit explicitly sets `PATH` and `QML_IMPORT_PATH`; Fish exports alone
are not evidence of a service environment.

Inspect the relevant application directory with `list_dir` and specific files with
`read_file` in `~/.config/` and `~/.local/share/`. For Telegram dictionaries, check
both `.aff` and `.dic` paths and the `.aff` encoding header; see `external-packages.md`.
Treat application data as potentially private and report only relevant facts.
Sensitive paths, including `~/.config/replica`, are intentionally blocked.

## 5. Test a hypothesis and close the loop

- State the observation, suspected cause and what evidence would disprove it.
- Compare the failing path against a working one, or the evaluated configuration
  against the source. Use `nix eval` and `fetch_url` to check external options.
- After «не помогло», obtain new logs, effective config and wrapper/data paths.
  Never rotate through guessed variables, theme names or Nix options blindly.
- Propose the smallest coherent fix, including every dependent call site, and run
  applicable validation. For Nix, compare both hosts. For QML, inspect imports,
  registration and callbacks. Report tests actually run and remaining uncertainty.
- Changes requiring confirmation remain proposals until confirmed and applied;
  use `verification-checklist.md` before reporting completion.
