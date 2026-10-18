# Sparkrun TUI

An independently released plugin for interactive cluster monitoring and workload
logs. It adds `sparkrun tui` using the UI extracted from `sparkrun cluster monitor`.
The plugin owns the Textual app, log viewer, and runtime log colorizers; Sparkrun
continues to own telemetry, workload status, transport, and log APIs.

This is a local prototype targeting Sparkrun **0.4.x** and plugin API **1**.
The original `cluster monitor` command remains available in core, including
`--simple` and `--json`. This repository does not modify the Sparkrun checkout.

## Install and use

Once this repository is published, install through Sparkrun's managed plugin flow:

```sh
sparkrun plugins add https://github.com/spark-arena/sparkrun-tui
sparkrun tui
sparkrun tui --cluster mylab
sparkrun tui --hosts spark-1,spark-2 --interval 5
sparkrun tui --cluster mylab --dry-run
```

Accept the source trust prompt on first install. If you previously disabled the
plugin, use `sparkrun plugins enable tui` (or add with `--enable`). For reviewed
noninteractive installs, `plugins add ... --trust` supplies source consent.
The new command accepts `--hosts` / `-H`, `--hosts-file`, `--cluster`,
`--interval` / `-i`, `--backend`, `--dry-run`, and `--version`.
Omitting a target uses the same cluster/host defaults as core commands.

Select a node with Enter to browse workload logs; press `d` to dump logs and
`q` to quit. Sampling intervals must be at least one second.

```sh
sparkrun plugins list
sparkrun plugins update tui
sparkrun plugins rollback tui
sparkrun plugins disable tui
sparkrun plugins enable tui
sparkrun plugins remove tui
```

The plugin version is separate from the core version. The default install tracks
`main`; `plugins update tui` can advance it without a core release. To pin a
published release, add with `--ref refs/tags/v0.1.0`; change that ref explicitly to
advance a pin. `sparkrun update` may also update managed plugins unless invoked
with `--no-update-plugins`.

Managed installation copies the Python source and checks dependencies; it does
not run pip or install dependencies. The declared Textual, Rich, and Click
requirements are satisfied by the tested Sparkrun 0.4.0 environment. A future
plugin release requiring newer UI dependencies will need those installed in the
host environment first. Separate UI versions do not yet mean isolated dependency
environments. Installing the same plugin both editably and as a managed plugin
in one Python environment is rejected by Sparkrun.

## Develop independently

Following the [OCI Relay development workflow](https://github.com/spark-arena/oci-relay/blob/main/docs/development.md)
and [SparkRoute's branch selection](https://github.com/sparksq/sparkrun-sparkroute-plugin/blob/main/dev.sh),
use Bash 4+, Python 3.12+, Git, and `uv`:

```bash
# No checkout needed: clone/update Sparkrun's main branch automatically.
source dev.sh
sparkrun tui --help
sparkrun tui --cluster mylab
pytest -q
ruff check src tests scripts
deactivate
```

`dev.sh` creates this repo's `.venv`, installs both checkouts editably, checks
dependencies, and verifies that the installed plugin registered this repo's
command. Editing UI source takes effect on the next launch.

Without `SPARKRUN_CHECKOUT`, it manages a clone of
`https://github.com/spark-arena/sparkrun.git` in `.dev/sparkrun`.
`SPARKRUN_BRANCH` selects the branch, defaulting to `main`. Each sourcing fetches
that branch and selects its latest commit, including when switching branches in
an already active shell:

```bash
export SPARKRUN_BRANCH=develop-next  # or another compatible alpha/beta branch
source dev.sh
```

An explicit checkout takes precedence over `SPARKRUN_BRANCH` and is used as-is,
without fetching, switching branches, or changing its files:

```bash
export SPARKRUN_CHECKOUT=/path/to/oss-sparkrun
source dev.sh
```

To return to branch selection, `unset SPARKRUN_CHECKOUT` and source again.
The script treats `SPARKRUN_CHECKOUT` and `SPARKRUN_BRANCH` as caller inputs and
does not overwrite them. It refuses to refresh a managed clone with uncommitted
changes or an unexpected origin. Branch selection still requires a host that
provides the plugin APIs and satisfies the compatibility range in `pyproject.toml`.
The development clone does not change the host requirements for published plugin
releases.

The shell uses private `.dev/config/config.yaml`. On first setup it snapshots
`config.yaml`, cluster definitions, recipes, and registry definitions from
`SPARKRUN_CONFIG_DIR` or `~/.config/sparkrun`, then enables `tui`. Re-sourcing keeps
development config edits and re-enables the plugin. Authentication and service
state files are not copied. Config snapshots may contain credentials, so `.dev`
is private and ignored by Git. Normal workload caches remain shared so the UI can
read existing job metadata. `deactivate` restores the prior shell settings.

The tests cover rendering, themes, log streaming/paging/search/dumps, host
targeting, cleanup, lazy plugin loading, and development config isolation.
To exercise the actual managed install/update/rollback path using a Python
environment containing Sparkrun but **without** the editable TUI:

```sh
python scripts/smoke-managed.py --python ../oss-sparkrun/.venv/bin/python
```

That smoke check creates temporary Git/config/cache directories, installs the
snapshot through `plugins add`, simulates a UI-only version update, rolls it
back, and checks disable/enable/remove. It does not contact cluster hosts or
change this repo's Git history or the user's configuration.

## Compatibility boundary and release

`register(v)` uses the public `sparkrun.plugins.register_cli_command` hook and a
lazy loader. Recursive submodule scanning is disabled, so API bootstrap does not
import Click or Textual through this plugin. Help and dry-run also avoid loading
the UI. The command opens `sparkrun.api.open_live_monitor`; logs use
`sparkrun.api.open_log_target`. The monitoring session closes even if UI startup
fails.

The prototype still uses core's monitoring/log data types and job metadata
reader. `_compat.py` also adapts private shared CLI context/host resolution
helpers. Those are the remaining coupling points to promote to public frontend
APIs before widening the current `>=0.4.0,<0.5` compatibility range. The plugin
never imports core's `_monitor_tui`, `_monitor_logs`, or `_monitor_colorize`.

For a release, update `project.version` in `pyproject.toml` and `__version__` in
`src/sparkrun_tui/__init__.py`, run the tests and managed smoke check, and publish
the Git revision/tag. `plugin.toml` is the managed installer manifest; a wheel is
optional for this install path. No release or remote repository is created by
the development scripts. Source provenance is recorded in [NOTICE](NOTICE).
