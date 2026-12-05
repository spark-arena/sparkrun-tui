"""Independently released Sparkrun terminal UI plugin."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sparkrun.plugins import MonitorUIContext

__version__ = "0.1.0"
SPARKRUN_PLUGIN_API_VERSION = 1
# Commands and monitor UI callbacks import their dependencies only on use.
# Recursive discovery would import Textual during console-free initialization.
SPARKRUN_PLUGIN_SCAN_SUBMODULES = False


def _load_command():
    from .cli import tui

    return tui


def _run_monitor(context: MonitorUIContext) -> None:
    from .app import ClusterMonitorApp

    ClusterMonitorApp(
        context.session,
        list(context.hosts),
        interval=context.interval,
        cache_dir=context.cache_dir,
        cluster=context.cluster,
        sctx=context.sctx,
    ).run()


def register(v):
    from sparkrun.plugins import register_cli_command, register_monitor_ui

    register_cli_command(_load_command, name="tui")
    register_monitor_ui(_run_monitor)
