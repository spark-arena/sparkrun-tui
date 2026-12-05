import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cli_env(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    (config / "config.yaml").write_text("plugins:\n  enabled:\n    tui: true\n")
    env = dict(os.environ)
    for name in tuple(env):
        if name.startswith("SPARKRUN_") or name == "STATEFUL_ROOT":
            env.pop(name)
    env.update(
        SPARKRUN_CONFIG_DIR=str(config),
        SPARKRUN_APPLICATION_CONFIG=str(config / "config.yaml"),
        SPARKRUN_CACHE_DIR=str(tmp_path / "cache"),
        SPARKRUN_NO_TELEMETRY="1",
        SPARKRUN_NO_EXTERNAL_PLUGINS="1",
    )
    return env


def cli(env, *args):
    return subprocess.run([sys.executable, "-m", "sparkrun", *args], env=env, capture_output=True, text=True, timeout=30)


def test_metadata_matches_managed_contract():
    from packaging.requirements import Requirement
    from packaging.specifiers import SpecifierSet
    from sparkrun.core.plugin_manifest import read_manifest
    from sparkrun.core.plugin_compatibility import HostSnapshot, evaluate_plugin_compatibility
    import sparkrun_tui

    manifest = read_manifest(ROOT)
    assert manifest.version == sparkrun_tui.__version__
    assert manifest.plugin_api == 1 and manifest.name == "tui"
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["entry-points"]["sparkrun.plugins"][manifest.name] == manifest.module
    core = next(req for req in map(Requirement, project["dependencies"]) if req.name == "sparkrun")
    assert core.specifier == SpecifierSet(manifest.to_dict()["requires_sparkrun"]) == SpecifierSet(">=0.4.4,<0.5")
    assert evaluate_plugin_compatibility(manifest.to_dict(), HostSnapshot.current()).status == "compatible"


@pytest.mark.parametrize(
    "version,expected",
    [
        ("0.4.0", "incompatible"),
        ("0.4.1", "incompatible"),
        ("0.4.2", "incompatible"),
        ("0.4.3", "incompatible"),
        ("0.4.4", "compatible"),
        ("0.5.0", "incompatible"),
    ],
)
def test_core_version_compatibility(version, expected):
    from dataclasses import replace
    from sparkrun.core.plugin_manifest import read_manifest
    from sparkrun.core.plugin_compatibility import HostSnapshot, evaluate_plugin_compatibility

    host = replace(HostSnapshot.current(), core_version=version)
    result = evaluate_plugin_compatibility(read_manifest(ROOT).to_dict(), host)
    assert result.status == expected, result.reasons


@pytest.mark.parametrize("version,expected", [("14.3.4", "compatible"), ("15.0.0", "compatible"), ("16.0.0", "incompatible")])
def test_rich_version_compatibility(version, expected):
    from dataclasses import replace
    from sparkrun.core.plugin_manifest import read_manifest
    from sparkrun.core.plugin_compatibility import HostSnapshot, evaluate_plugin_compatibility

    host = HostSnapshot.current()
    host = replace(host, packages={**host.packages, "rich": version})
    result = evaluate_plugin_compatibility(read_manifest(ROOT).to_dict(), host)
    assert result.status == expected, result.reasons


def test_actual_plugin_bootstrap_stays_console_free(cli_env):
    code = """
import sys
from sparkrun.application import initialize
from sparkrun.core.installed_plugins import installed_plugin_inventory
from sparkrun.core.cli_registry import registered_cli_commands
from sparkrun.core.monitor_ui import registered_monitor_ui
import sparkrun_tui
initialize()
row, = [row for row in installed_plugin_inventory() if row.name == 'tui']
assert row.loaded and row.selected and not row.failure, row
commands = [spec for spec in registered_cli_commands() if spec.name == 'tui']
assert len(commands) == 1
assert registered_monitor_ui() is sparkrun_tui._run_monitor
assert 'click' not in sys.modules
assert 'textual' not in sys.modules
assert not any('sparkrun_tui.' + name in sys.modules for name in ('app', 'logs', 'colorize', 'metrics', 'recipes'))
"""
    result = subprocess.run([sys.executable, "-c", code], env=cli_env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_ui_modules_are_owned_by_plugin(cli_env):
    code = """
import sys
import sparkrun_tui.app
assert all('sparkrun_tui.' + name in sys.modules for name in ('app', 'logs', 'colorize', 'metrics', 'recipes'))
assert not any(name.startswith('sparkrun.cli._monitor_') for name in sys.modules)
"""
    result = subprocess.run([sys.executable, "-c", code], env=cli_env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_installed_plugin_discovery_help_and_disable(cli_env):
    result = cli(cli_env, "tui", "--help")
    assert result.returncode == 0, result.stderr
    assert "--hosts-file" in result.stdout
    assert "--interval" in result.stdout
    inventory = cli(cli_env, "plugins", "list", "--json")
    row = next(row for row in json.loads(inventory.stdout) if row["name"] == "tui")
    assert row["source"] == "installed" and row["enabled"]
    result = cli(cli_env, "plugins", "disable", "tui")
    assert result.returncode == 0, result.stderr
    result = cli(cli_env, "tui", "--help")
    assert result.returncode != 0 and "No such command" in result.stderr


def test_real_host_resolution_and_errors(cli_env, tmp_path):
    result = cli(cli_env, "tui", "--hosts", "h1,h2", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "h1" in result.stdout and "h2" in result.stdout
    hosts = tmp_path / "hosts.txt"
    hosts.write_text("# lab\nh3\nh4 # worker\n")
    result = cli(cli_env, "tui", "--hosts-file", str(hosts), "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "h3" in result.stdout and "h4" in result.stdout
    result = cli(cli_env, "tui", "--cluster", "missing", "--dry-run")
    assert result.returncode == 1 and "not found" in result.stderr
    result = cli(cli_env, "tui", "--dry-run")
    assert result.returncode == 1 and "No hosts specified" in result.stderr


def test_default_cluster_is_preserved(cli_env):
    result = cli(cli_env, "cluster", "create", "lab", "--hosts", "h1,h2")
    assert result.returncode == 0, result.stderr
    result = cli(cli_env, "cluster", "set-default", "lab")
    assert result.returncode == 0, result.stderr
    result = cli(cli_env, "tui", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "lab (default)" in result.stdout
    assert "h1" in result.stdout and "h2" in result.stdout
    # Explicit hosts override the default cluster.
    result = cli(cli_env, "tui", "--hosts", "h3", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "h3" in result.stdout and "h1" not in result.stdout


def test_config_default_hosts(cli_env):
    config = Path(cli_env["SPARKRUN_APPLICATION_CONFIG"])
    data = yaml.safe_load(config.read_text())
    data["cluster"] = {"hosts": ["h5"]}
    config.write_text(yaml.safe_dump(data))
    result = cli(cli_env, "tui", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "h5" in result.stdout


@pytest.mark.parametrize(
    "args",
    [
        ["tui", "--help"],
        ["tui", "--hosts", "h1", "--dry-run"],
        ["cluster", "monitor", "--help"],
        ["cluster", "monitor", "--hosts", "h1", "--dry-run"],
    ],
)
def test_help_and_dry_run_do_not_import_textual(cli_env, args):
    code = """
import json, sys
from click.testing import CliRunner
from sparkrun.cli import main
result = CliRunner().invoke(main, json.loads(sys.argv[1]))
assert result.exit_code == 0, (result.output, result.exception)
assert 'textual' not in sys.modules
assert 'sparkrun_tui.app' not in sys.modules
"""
    result = subprocess.run([sys.executable, "-c", code, json.dumps(args)], env=cli_env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("failure", [False, True])
def test_cluster_monitor_uses_plugin_app_and_core_session_cleanup(cli_env, failure):
    code = """
import sys
from unittest.mock import Mock, patch
from click.testing import CliRunner
from sparkrun.cli import main
from sparkrun.core.monitor_ui import registered_monitor_ui
import sparkrun_tui
session = Mock()
with patch('sparkrun.api.open_live_monitor', return_value=session) as opened:
    with patch('sparkrun_tui.app.ClusterMonitorApp') as app:
        if sys.argv[1] == 'True':
            app.return_value.run.side_effect = RuntimeError('UI failed')
        result = CliRunner().invoke(main, ['cluster', 'monitor', '--hosts', 'h1,h2', '--interval', '5', '--backend', 'bash'])
        assert result.exit_code == (1 if sys.argv[1] == 'True' else 0), (result.output, result.exception)
        assert registered_monitor_ui() is sparkrun_tui._run_monitor
        opened.assert_called_once()
        assert opened.call_args.args == (['h1', 'h2'],)
        assert opened.call_args.kwargs['interval'] == 5
        assert opened.call_args.kwargs['backend'] == 'bash'
        app.assert_called_once()
        assert app.call_args.args == (session, ['h1', 'h2'])
        assert app.call_args.kwargs['interval'] == 5
        assert app.call_args.kwargs['sctx'] is opened.call_args.kwargs['sctx']
        app.return_value.run.assert_called_once_with()
        session.close.assert_called_once_with()
        assert not any(name.startswith('sparkrun.cli._monitor_') for name in sys.modules)
"""
    result = subprocess.run([sys.executable, "-c", code, str(failure)], env=cli_env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("mode", ["--simple", "--json"])
def test_cluster_monitor_noninteractive_modes_do_not_import_plugin_ui(cli_env, mode):
    code = """
import sys
from unittest.mock import patch
from click.testing import CliRunner
from sparkrun.cli import main
from sparkrun.core.monitor_ui import registered_monitor_ui
import sparkrun_tui
with patch('sparkrun.api.live_monitor', return_value=iter(())):
    with patch('sparkrun.api.open_live_monitor', side_effect=AssertionError('interactive session opened')):
        result = CliRunner().invoke(main, ['cluster', 'monitor', '--hosts', 'h1', sys.argv[1]])
assert result.exit_code == 0, (result.output, result.exception)
assert registered_monitor_ui() is sparkrun_tui._run_monitor
assert 'textual' not in sys.modules
assert 'sparkrun_tui.app' not in sys.modules
"""
    result = subprocess.run([sys.executable, "-c", code, mode], env=cli_env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_disabled_plugin_leaves_builtin_monitor_available(cli_env):
    result = cli(cli_env, "plugins", "disable", "tui")
    assert result.returncode == 0, result.stderr
    code = """
import sys
from sparkrun.application import initialize
from sparkrun.core.monitor_ui import registered_monitor_ui
initialize()
assert registered_monitor_ui() is None
assert 'sparkrun_tui' not in sys.modules
"""
    result = subprocess.run([sys.executable, "-c", code], env=cli_env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    result = cli(cli_env, "cluster", "monitor", "--help")
    assert result.returncode == 0, result.stderr
    assert "--simple" in result.stdout and "--json" in result.stdout
