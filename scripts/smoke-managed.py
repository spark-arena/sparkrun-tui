#!/usr/bin/env python3
"""Exercise managed plugin releases against a host without an installed TUI."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]


def run(argv, *, cwd, env):
    result = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise RuntimeError("Command failed: %r\n%s%s" % (argv, result.stdout, result.stderr))
    return result.stdout


def smoke(python: Path) -> None:
    # Do not resolve the executable symlink: that would leave its virtualenv.
    python = python.absolute()
    with tempfile.TemporaryDirectory(prefix="sparkrun-tui-managed-") as temporary:
        root = Path(temporary)
        source = root / "source"
        source.mkdir()
        for name in ("pyproject.toml", "plugin.toml", "LICENSE", "NOTICE", "README.md"):
            shutil.copyfile(ROOT / name, source / name)
        shutil.copytree(ROOT / "src", source / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
        env = dict(os.environ)
        for name in tuple(env):
            if name.startswith("SPARKRUN_") or name in {"PYTHONPATH", "STATEFUL_ROOT"}:
                env.pop(name)
        env.update(
            SPARKRUN_CONFIG_DIR=str(root / "config"),
            SPARKRUN_APPLICATION_CONFIG=str(root / "config/config.yaml"),
            SPARKRUN_CACHE_DIR=str(root / "cache"),
            SPARKRUN_NO_TELEMETRY="1",
            SPARKRUN_NO_INSTALLED_PLUGINS="1",
        )

        def git(*args):
            return run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=source, env=env)

        def commit(message):
            git("add", ".")
            git("-c", "user.name=TUI smoke test", "-c", "user.email=test@example.invalid", "commit", "-m", message)

        def cli(*args):
            return run([str(python), "-m", "sparkrun", *args], cwd=root, env=env)

        git("init", "--initial-branch=main")
        commit("Initial TUI snapshot")
        version = tomllib.loads((source / "pyproject.toml").read_text())["project"]["version"]
        core_version = cli("--version")
        cli("plugins", "add", str(source), "--trust")
        assert version in cli("tui", "--version")
        help_text = cli("tui", "--help")
        assert "--hosts-file" in help_text and "--interval" in help_text
        assert "h1" in cli("tui", "--hosts", "h1,h2", "--dry-run")
        rows = json.loads(cli("plugins", "list", "--json", "--check"))
        row = next(row for row in rows if row["name"] == "tui")
        assert row["managed"] and row["version"] == version and row["load_check"] == "passed", row
        print("PASS: plugins add, load check, tui help/version/dry-run")

        # Render the installed source snapshot with fixture data. No SSH or
        # host-monitor sessions are opened by this headless UI check.
        code = """
import asyncio
from pathlib import Path
from sparkrun.application import initialize
from sparkrun.core.monitoring import HostActivity, MonitorFrame
sctx = initialize()
import sparkrun_tui
from sparkrun.core.monitor_ui import registered_monitor_ui
assert registered_monitor_ui() is sparkrun_tui._run_monitor
from sparkrun_tui.app import ClusterMonitorApp
assert Path(sparkrun_tui.__file__).is_relative_to(sctx.config.config_path.parent)
class Session:
    closed = False
    def frame(self): return MonitorFrame(hosts=(HostActivity(host='test-host'),))
    def history(self, host): return []
    def close(self): self.closed = True
session = Session()
app = ClusterMonitorApp(session, ['test-host'], cache_dir=str(sctx.config.cache_dir), sctx=sctx)
async def check():
    async with app.run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        assert app.title == 'sparkrun tui'
        assert app.query_one('#host-table').row_count == 1
        await pilot.press('q')
asyncio.run(check())
assert session.closed
"""
        run([str(python), "-c", code], cwd=root, env=env)
        print("PASS: managed TUI headless rendering and quit")

        # Change only the plugin release, keeping this host untouched.
        next_version = version + ".post1"
        for relative in ("pyproject.toml", "src/sparkrun_tui/__init__.py"):
            path = source / relative
            path.write_text(path.read_text().replace('"' + version + '"', '"' + next_version + '"'))
        commit("Independent TUI release")
        cli("plugins", "update", "tui")
        assert next_version in cli("tui", "--version")
        assert cli("--version") == core_version
        cli("plugins", "rollback", "tui")
        rolled_back = cli("tui", "--version")
        assert version in rolled_back and next_version not in rolled_back
        print("PASS: independent plugin update and rollback; core version unchanged")

        cli("plugins", "disable", "tui")
        disabled = subprocess.run([str(python), "-m", "sparkrun", "tui", "--help"], cwd=root, env=env, capture_output=True, text=True)
        assert disabled.returncode != 0 and "No such command" in disabled.stderr
        cli("plugins", "enable", "tui")
        assert version in cli("tui", "--version")
        cli("plugins", "remove", "tui", "--yes")
        rows = json.loads(cli("plugins", "list", "--all", "--json"))
        assert not any(row["name"] == "tui" for row in rows)
        print("PASS: disable, enable and remove")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True, help="Python with Sparkrun installed but without an editable/wheel TUI")
    smoke(parser.parse_args().python)
