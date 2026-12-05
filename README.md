# Sparkrun TUI

An independently released plugin for interactive cluster monitoring and workload
logs. When enabled, it supplies the interactive `sparkrun cluster monitor` UI
and adds `sparkrun tui` as a shortcut.
The plugin owns the Textual app, log viewer, and runtime log colorizers; Sparkrun
continues to own telemetry, workload status, transport, and log APIs.

The plugin requires Sparkrun **>=0.4.4,<0.5** and plugin API **1**.
Core retains `cluster monitor --simple`, `--json`, and `--dry-run`. Disabling or
removing the plugin restores core's built-in interactive UI. This repository
does not modify the Sparkrun checkout.

## Install and use

Sparkrun 0.4.4 on the alpha channel automatically installs, trusts, and enables
this plugin through its default plugin catalog. Other channels can install it
explicitly from the public repository:

```sh
sparkrun plugins add https://github.com/spark-arena/sparkrun-tui --enable
sparkrun cluster monitor
sparkrun cluster monitor --cluster mylab
sparkrun tui
sparkrun tui --cluster mylab
sparkrun tui --hosts spark-1,spark-2 --interval 5
sparkrun tui --cluster mylab --dry-run
```

Accept the source trust prompt on first install. The `--enable` option enables
the plugin, including if you previously disabled it. For reviewed noninteractive
installs, add `--trust` to supply source consent.
The `tui` shortcut accepts `--hosts` / `-H`, `--hosts-file`, `--cluster`,
`--interval` / `-i`, `--backend`, `--dry-run`, and `--version`.
Omitting a target uses the same cluster/host defaults as core commands.

Select a node with Enter to browse its workloads. From the host or workload
list, press `r` to browse recipes, filter by runtime or registry, and launch with
editable parameters after placement and memory checks. Enable **All registries**
to include registries hidden from default searches. A successful launch opens
its logs automatically. The launch reuses the placement checked in the parameter
dialog. Leaving host selections unchanged preserves the scheduler's eligible
candidate hosts; editing them selects your own candidate set.

Recipes with container `post_exec` hooks run the core post-launch lifecycle,
including readiness and `stop_after_post`. Recipes with local `post_commands`
must be launched with `sparkrun run` because those commands need the terminal;
you can still inspect them with a dry run. The trust prompt lists both hooks and
container-isolation overrides before authorization. If you quit during a launch
or stop, the UI asks for confirmation and reports any work the shell must wait for.

In the workload list, Enter opens logs, `d` dumps logs, and `k` opens a stop
confirmation. Logs wrap by default and show runtime metric sparklines when the
engine emits supported statistics (vLLM, SGLang, llama.cpp, and TensorFold).
Node stats and sparklines adapt to the terminal width. Press `q` to close the
current view or quit. Sampling intervals must be at least one second; runtime
log metrics are collected when workloads first appear and then every 30 seconds.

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
requirements are satisfied by the tested Sparkrun 0.4.4 development environment.
The plugin supports Rich 14 and 15. A future plugin release requiring newer UI
dependencies will need those installed in the host environment first. Separate UI versions do not yet mean isolated dependency
environments. Installing the same plugin both editably and as a managed plugin
in one Python environment is rejected by Sparkrun.

## Develop independently

Following the [OCI Relay development workflow](https://github.com/spark-arena/oci-relay/blob/main/docs/development.md)
and [SparkRoute's branch selection](https://github.com/sparksq/sparkrun-sparkroute-plugin/blob/main/dev.sh),
use Bash 4+, Python 3.12+, Git, and `uv`:

```bash
# No checkout needed: use a compatible Sparkrun development branch.
export SPARKRUN_BRANCH=develop-next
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
that branch and selects its latest commit. Cloning and fetching use `--depth 1`
to download only the latest snapshot, including when switching branches in an
already active shell:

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

The tests cover responsive rendering, themes, recipe filtering and launch
checks, stop confirmations, runtime metrics, log streaming/paging/search/dumps,
host targeting, cleanup, lazy plugin loading, and development config isolation.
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

`register(v)` uses the public `sparkrun.plugins.register_monitor_ui` hook for
interactive `cluster monitor` and `register_cli_command` for the lazy `tui`
shortcut. Recursive submodule scanning is disabled, so API bootstrap does not
import Click or Textual through this plugin. Help and dry-run also avoid loading
the UI. Core opens and closes the `cluster monitor` session; the callback uses
the supplied `MonitorUIContext` without opening another session. The `tui`
shortcut opens `sparkrun.api.open_live_monitor` and calls the same adapter. Logs
use `sparkrun.api.open_log_target`. Sessions close even if UI startup fails.

The recipe picker uses core's catalog, planning, launch, and stop APIs. Recipe
resolution, runtime families, overrides, and memory-fit checks also use core
helpers. The plugin uses core's monitoring/log data types and job
metadata reader; `_compat.py` adapts private shared CLI context/host resolution
helpers. These are coupling points to promote to public frontend APIs before
widening the current `>=0.4.4,<0.5` compatibility range. The plugin owns all five
UI modules (`app`, `logs`, `colorize`, `metrics`, and `recipes`) and never imports
core's `_monitor_*` UI modules.

The UI is synced with the Sparkrun 0.4.3 checkout at `8913c94d`.
It includes scheduler-plan reuse, recipe trust disclosure, plain-text rendering
of recipe content, post-launch lifecycle handling, and safe shutdown while
background work is running. To develop against the same core code, set
`SPARKRUN_CHECKOUT` to a checkout that includes those UI changes and the monitor
UI hook introduced in 0.4.4. The plugin requires 0.4.4 for structured runtime metrics.

For a release, update `project.version` in `pyproject.toml` and `__version__` in
`src/sparkrun_tui/__init__.py`, run the tests and managed smoke check, and publish
the Git revision/tag. `plugin.toml` is the managed installer manifest; a wheel is
optional for this install path. No release or remote repository is created by
the development scripts. Source provenance is recorded in [NOTICE](NOTICE).

## Structured runtime metrics

Requires the Sparkrun 0.4.4 alpha checkout containing the public metrics API.
Runtimes declaring that API are
polled in the background every two seconds, with at most four concurrent reads.
The log footer labels these readings as service-wide, including when viewing
one TP worker. It reports collection failures and the age of the last reading.
Flare acceptance is displayed as drafts per round rather than a percentage.
Runtimes without structured metrics continue using their existing log parsers.
