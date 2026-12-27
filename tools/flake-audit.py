#!/usr/bin/env python3
"""Build a small, deterministic dependency graph for a Nix desktop flake."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path


RELATIVE_PATH = re.compile(r"(?<![\w\"'])((?:\.\.?/)+[A-Za-z0-9_./-]+)")
NIX_INPUT = re.compile(
    r'(?m)^\s*(?:([A-Za-z][\w-]*)\.url|([A-Za-z][\w-]*)\s*=\s*\{\s*url)\s*=\s*"([^"]+)"'
)
QML_IMPORT = re.compile(r"(?m)^\s*import\s+([^\s]+)")
QML_COMPONENT = re.compile(r"(?m)^\s*([A-Z][A-Za-z0-9_]*)\s*\{")

IGNORED_DIRS = {".git", ".direnv", "graphify-out", "flake-audit-out", "result"}
SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


class Audit:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.nodes: dict[str, dict[str, str]] = {}
        self.edges: list[dict[str, str]] = []
        self.edge_keys: set[tuple[str, str, str]] = set()
        self.findings: list[dict[str, str]] = []
        self.files: list[Path] = []
        self.qml_by_name: defaultdict[str, list[Path]] = defaultdict(list)

    def relative(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.root).as_posix()
        except ValueError:
            return path.as_posix()

    def file_node(self, path: Path) -> str:
        path = path.resolve()
        node_id = f"file:{self.relative(path)}"
        if node_id not in self.nodes:
            suffix = path.suffix.lower()
            kind = {
                ".nix": "nix",
                ".qml": "qml",
                ".kdl": "niri",
                ".toml": "config",
                ".json": "data",
            }.get(suffix, "file")
            self.nodes[node_id] = {
                "id": node_id,
                "kind": kind,
                "label": self.relative(path),
            }
        return node_id

    def named_node(self, node_id: str, kind: str, label: str) -> str:
        self.nodes.setdefault(node_id, {"id": node_id, "kind": kind, "label": label})
        return node_id

    def edge(self, source: str, target: str, relation: str) -> None:
        key = (source, target, relation)
        if key not in self.edge_keys:
            self.edge_keys.add(key)
            self.edges.append({"source": source, "target": target, "relation": relation})

    def finding(self, severity: str, code: str, message: str, source: Path) -> None:
        self.findings.append(
            {
                "severity": severity,
                "code": code,
                "message": message,
                "source": self.relative(source),
            }
        )

    def add_local_reference(self, source: Path, raw: str, relation: str) -> None:
        candidate = (source.parent / raw).resolve()
        if candidate.is_dir():
            default_nix = candidate / "default.nix"
            if default_nix.exists():
                candidate = default_nix
        if not candidate.exists():
            self.finding(
                "error",
                "missing-reference",
                f"{raw} does not exist relative to {self.relative(source)}",
                source,
            )
            return
        self.edge(self.file_node(source), self.file_node(candidate), relation)

    def scan(self) -> None:
        self.files = [
            path
            for path in self.root.rglob("*")
            if path.is_file() and not any(part in IGNORED_DIRS for part in path.parts)
        ]
        for path in self.files:
            self.file_node(path)
            if path.suffix == ".qml":
                self.qml_by_name[path.stem].append(path)

        self.scan_flake()
        for path in self.files:
            if path.suffix == ".nix":
                self.scan_nix(path)
            elif path.suffix == ".qml":
                self.scan_qml(path)
            elif path.suffix == ".kdl":
                self.scan_kdl(path)
            elif path.name == "config.toml" and path.parent.name == "matugen":
                self.scan_matugen(path)

    def scan_flake(self) -> None:
        flake = self.root / "flake.nix"
        if not flake.exists():
            self.finding("error", "missing-flake", "flake.nix is missing", self.root)
            return

        source = self.file_node(flake)
        text = flake.read_text(encoding="utf-8")
        for match in NIX_INPUT.finditer(text):
            name = match.group(1) or match.group(2)
            url = match.group(3)
            target = self.named_node(f"input:{name}", "flake-input", name)
            self.edge(source, target, f"declares-input:{url}")

        for raw in RELATIVE_PATH.findall(text):
            self.add_local_reference(flake, raw, "references")

        lock = self.root / "flake.lock"
        if not lock.exists():
            self.finding("warning", "missing-lock", "flake.lock is missing", flake)
            return
        try:
            lock_data = json.loads(lock.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            self.finding("error", "invalid-lock", f"flake.lock is invalid JSON: {exc}", lock)
            return

        lock_nodes = lock_data.get("nodes", {})
        locked_repositories: defaultdict[tuple[str, str, str], list[str]] = defaultdict(list)
        for name, entry in lock_nodes.items():
            if name == "root":
                continue
            target = self.named_node(f"input:{name}", "flake-input", name)
            locked = entry.get("locked", {})
            if locked.get("type") and locked.get("repo"):
                key = (locked["type"], locked.get("owner", ""), locked["repo"])
                locked_repositories[key].append(name)
            for dependency in entry.get("inputs", {}).values():
                dependencies = dependency if isinstance(dependency, list) else [dependency]
                for dependency_name in dependencies:
                    if isinstance(dependency_name, str):
                        self.edge(target, f"input:{dependency_name}", "lock-input")

        for repository, names in locked_repositories.items():
            if len(names) > 1:
                self.finding(
                    "warning",
                    "duplicate-locked-input",
                    f"{repository[2]} is locked more than once: {', '.join(sorted(names))}",
                    lock,
                )

    def scan_nix(self, path: Path) -> None:
        text = path.read_text(encoding="utf-8")
        for raw in RELATIVE_PATH.findall(text):
            if raw == "./...":  # Go's recursive package pattern, not a Nix path.
                continue
            self.add_local_reference(path, raw, "imports-or-source")
        if "/home/" in text:
            self.finding("warning", "hardcoded-home", "contains a hardcoded /home path", path)
        if "mkOutOfStoreSymlink" in text:
            self.finding(
                "warning",
                "out-of-store-config",
                "uses mkOutOfStoreSymlink; deployment depends on a mutable external path",
                path,
            )

    def scan_qml(self, path: Path) -> None:
        source = self.file_node(path)
        text = path.read_text(encoding="utf-8")
        for raw in QML_IMPORT.findall(text):
            import_name = raw.strip('"')
            if raw.startswith('"'):
                self.add_local_reference(path, import_name, "qml-local-import")
            else:
                target = self.named_node(f"qml-import:{import_name}", "qml-import", import_name)
                self.edge(source, target, "qml-import")

        for component in QML_COMPONENT.findall(text):
            candidates = self.qml_by_name.get(component, [])
            if not candidates:
                continue
            same_directory = [candidate for candidate in candidates if candidate.parent == path.parent]
            target_path = (same_directory or candidates)[0]
            if target_path != path:
                self.edge(source, self.file_node(target_path), "qml-component")

    def scan_kdl(self, path: Path) -> None:
        source = self.file_node(path)
        text = path.read_text(encoding="utf-8")
        for included in re.findall(r'(?m)^\s*include\s+"([^"]+)"', text):
            self.add_local_reference(path, included, "niri-include")
        if path.name == "config.kdl" and "include \"colors.kdl\"" not in text:
            self.finding("info", "no-color-include", "does not include a generated colors file", path)
        _ = source

    def scan_matugen(self, path: Path) -> None:
        source = self.file_node(path)
        for key, raw in re.findall(r'(?m)^(input_path|output_path)\s*=\s*"([^"]+)"', path.read_text(encoding="utf-8")):
            if key == "input_path" and raw.startswith("~/.config/matugen/templates/"):
                candidate = self.root / "matugen/templates" / raw.removeprefix("~/.config/matugen/templates/")
                if candidate.exists():
                    self.edge(source, self.file_node(candidate), "matugen-template")
                else:
                    self.finding("error", "missing-template", f"{raw} is missing", path)
            elif key == "output_path":
                target = self.named_node(f"runtime:{raw}", "runtime-output", raw)
                self.edge(source, target, "generates")

    def graph(self) -> dict[str, object]:
        return {
            "tool": "flake-audit",
            "version": 1,
            "root": str(self.root),
            "nodes": sorted(self.nodes.values(), key=lambda node: node["id"]),
            "edges": sorted(self.edges, key=lambda edge: (edge["source"], edge["target"], edge["relation"])),
            "findings": sorted(
                self.findings,
                key=lambda finding: (SEVERITY_ORDER[finding["severity"]], finding["source"], finding["code"]),
            ),
        }

    def report(self) -> str:
        graph = self.graph()
        counts = Counter(finding["severity"] for finding in self.findings)
        degrees = Counter()
        for edge in self.edges:
            degrees[edge["source"]] += 1
            degrees[edge["target"]] += 1
        lines = [
            "# Flake Audit",
            "",
            "Deterministic local dependency report generated by `flake-audit`.",
            "",
            f"- Files scanned: {len(self.files)}",
            f"- Graph nodes: {len(self.nodes)}",
            f"- Graph edges: {len(self.edges)}",
            f"- Findings: {counts['error']} errors, {counts['warning']} warnings, {counts['info']} info",
            "",
            "## Findings",
            "",
        ]
        if not self.findings:
            lines.append("No structural findings.")
        else:
            for finding in graph["findings"]:
                lines.append(
                    f"- **{finding['severity'].upper()}** `{finding['code']}` "
                    f"[{finding['source']}] {finding['message']}"
                )

        lines.extend(["", "## Most Connected Files", ""])
        for node_id, degree in degrees.most_common(12):
            node = self.nodes[node_id]
            if node_id.startswith("file:"):
                lines.append(f"- `{node['label']}`: {degree} connections")

        lines.extend(["", "## Useful Commands", "", "```bash", "nix run .#flake-audit", "nix run .#flake-audit -- --check", "```"])
        return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="flake root (default: current directory)")
    parser.add_argument("--out", type=Path, help="output directory (default: <root>/flake-audit-out)")
    parser.add_argument("--check", action="store_true", help="exit non-zero when structural errors are found")
    args = parser.parse_args()

    audit = Audit(args.root)
    audit.scan()
    output = args.out or audit.root / "flake-audit-out"
    output.mkdir(parents=True, exist_ok=True)
    (output / "graph.json").write_text(json.dumps(audit.graph(), indent=2) + "\n", encoding="utf-8")
    (output / "REPORT.md").write_text(audit.report(), encoding="utf-8")

    graph = audit.graph()
    print(
        f"Scanned {len(audit.files)} files: {len(graph['nodes'])} nodes, "
        f"{len(graph['edges'])} edges, {len(graph['findings'])} findings."
    )
    print(f"Report: {output / 'REPORT.md'}")
    if args.check and any(finding["severity"] == "error" for finding in audit.findings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
