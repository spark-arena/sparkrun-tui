"""Independently released Sparkrun terminal UI plugin."""

__version__ = "0.1.0"
SPARKRUN_PLUGIN_API_VERSION = 1
# This plugin contributes only a lazy command. Recursive class discovery would
# import Textual (and Click) during console-free API initialization.
SPARKRUN_PLUGIN_SCAN_SUBMODULES = False


def _load_command():
    from .cli import tui

    return tui


def register(v):
    from sparkrun.plugins import register_cli_command

    register_cli_command(_load_command, name="tui")
