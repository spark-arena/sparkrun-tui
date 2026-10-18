from types import SimpleNamespace
from unittest.mock import Mock

from click.testing import CliRunner
import pytest

from sparkrun_tui.cli import tui


@pytest.fixture
def target(monkeypatch, tmp_path):
    context = SimpleNamespace(config=SimpleNamespace(cache_dir=tmp_path, monitor_backend="NV-MONITOR"))
    cluster = object()
    resolved = SimpleNamespace(host_list=["h1", "h2"], cluster_name="lab", cluster_def=cluster, describe=lambda: "Cluster: lab — 2 host(s)")
    resolver = Mock(return_value=(context, resolved))
    monkeypatch.setattr("sparkrun_tui.cli.resolve_target", resolver)
    return context, resolved, resolver


def test_dry_run_resolves_target_without_opening_session(target, monkeypatch):
    monitor = Mock(side_effect=AssertionError("dry run must not monitor"))
    monkeypatch.setattr("sparkrun.api.open_live_monitor", monitor)
    result = CliRunner().invoke(tui, ["--cluster", "lab", "--dry-run", "--interval", "5"])
    assert result.exit_code == 0, result.output
    assert "every 5s" in result.output
    assert "h1" in result.output and "h2" in result.output
    assert "Backend: nv-monitor" in result.output
    assert target[2].call_args.args[1:] == (None, None, "lab")
    monitor.assert_not_called()


@pytest.mark.parametrize("interval", ["0", "-1", "1.5"])
def test_invalid_interval_never_resolves_hosts(interval, monkeypatch):
    resolver = Mock(side_effect=AssertionError("invalid interval must fail before resolution"))
    monkeypatch.setattr("sparkrun_tui.cli.resolve_target", resolver)
    result = CliRunner().invoke(tui, ["--interval", interval])
    assert result.exit_code == 2
    resolver.assert_not_called()


@pytest.mark.parametrize("failure", [None, RuntimeError("UI failed"), KeyboardInterrupt()])
def test_session_is_closed_and_target_context_forwarded(target, monkeypatch, failure):
    context, resolved, _ = target
    session = Mock()
    monitor = Mock(return_value=session)
    app = Mock()
    app.return_value.run.side_effect = failure
    monkeypatch.setattr("sparkrun.api.open_live_monitor", monitor)
    monkeypatch.setattr("sparkrun_tui.app.ClusterMonitorApp", app)
    result = CliRunner().invoke(tui, ["--hosts", "h1,h2", "--backend", "BASH"])
    assert result.exit_code == (0 if failure is None else 1)
    monitor.assert_called_once_with(["h1", "h2"], cluster=resolved.cluster_def, interval=2, backend="bash", sctx=context)
    assert app.call_args.kwargs["cluster"] == "lab"
    assert app.call_args.kwargs["sctx"] is context
    session.close.assert_called_once()


def test_session_is_closed_if_app_construction_fails(target, monkeypatch):
    session = Mock()
    monkeypatch.setattr("sparkrun.api.open_live_monitor", Mock(return_value=session))
    monkeypatch.setattr("sparkrun_tui.app.ClusterMonitorApp", Mock(side_effect=RuntimeError("construction failed")))
    result = CliRunner().invoke(tui, [])
    assert result.exit_code == 1
    session.close.assert_called_once()


def test_monitor_failure_is_a_cli_error(target, monkeypatch):
    from sparkrun.api import SparkrunError

    monkeypatch.setattr("sparkrun.api.open_live_monitor", Mock(side_effect=SparkrunError("unavailable")))
    result = CliRunner().invoke(tui, [])
    assert result.exit_code == 1
    assert "Error: unavailable" in result.output
