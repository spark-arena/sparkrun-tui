#!/usr/bin/env python3
"""Prepare private development config and verify installed TUI registration."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import tempfile


def configure(destination: Path, base: Path) -> Path:
    import yaml

    destination = destination.absolute()
    if destination.is_symlink():
        raise ValueError("development config directory must not be a symlink")
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination.chmod(0o700)
    config = destination / "config.yaml"
    if config.is_symlink():
        raise ValueError("development config file must not be a symlink")
    first = not config.exists()
    original = base / "config.yaml" if first else config
    data = yaml.safe_load(original.read_text()) if original.is_file() else {}
    data = {} if data is None else data
    if not isinstance(data, dict):
        raise ValueError("Sparkrun config must be a mapping")
    plugins = data.setdefault("plugins", {})
    if not isinstance(plugins, dict) or not isinstance(plugins.setdefault("enabled", {}), dict):
        raise ValueError("plugins and plugins.enabled must be mappings")
    plugins["enabled"]["tui"] = True
    if first:
        # Copy definitions, not authentication files, plugin installations or
        # daemon state. No symlinks back to the user's writable configuration.
        for name in ("clusters", "recipes", "registries.yaml"):
            source, target = base / name, destination / name
            if source.exists() and not target.exists():
                if source.is_dir():
                    shutil.copytree(source, target)
                else:
                    shutil.copyfile(source, target)
    fd, temporary = tempfile.mkstemp(prefix=".config-", dir=destination)
    try:
        with os.fdopen(fd, "w") as stream:
            yaml.safe_dump(data, stream, sort_keys=False)
        os.replace(temporary, config)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return config


def verify() -> None:
    import sparkrun_tui
    from sparkrun.application import initialize
    from sparkrun.core.cli_registry import registered_cli_commands
    from sparkrun.core.installed_plugins import installed_plugin_inventory
    from sparkrun.core.monitor_ui import registered_monitor_ui

    expected = Path(__file__).resolve().parents[1] / "src/sparkrun_tui/__init__.py"
    if Path(sparkrun_tui.__file__).resolve() != expected:
        raise RuntimeError("The TUI import is shadowed by another installation")
    initialize()
    rows = [row for row in installed_plugin_inventory() if row.name == "tui"]
    if len(rows) != 1 or not rows[0].selected or not rows[0].loaded or rows[0].failure:
        raise RuntimeError("TUI installed-plugin registration failed: " + str(rows))
    commands = [spec for spec in registered_cli_commands() if spec.name == "tui" and not spec.parent]
    if len(commands) != 1 or commands[0].command is not sparkrun_tui._load_command:
        raise RuntimeError("The tui command did not come from this plugin")
    if registered_monitor_ui() is not sparkrun_tui._run_monitor:
        raise RuntimeError("The cluster monitor UI did not come from this plugin")
    print("TUI installed, enabled and registered from " + str(expected.parent))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("configure")
    setup.add_argument("--destination", type=Path, required=True)
    setup.add_argument("--base", type=Path, required=True)
    commands.add_parser("verify")
    args = parser.parse_args()
    if args.command == "configure":
        print("Development config: " + str(configure(args.destination, args.base)))
    else:
        verify()


if __name__ == "__main__":
    main()
