"""The plugin-owned ``sparkrun tui`` command."""

import click

from . import __version__, _run_monitor
from ._compat import resolve_target


@click.command("tui")
@click.option("--hosts", "-H", help="Comma-separated host list")
@click.option("--hosts-file", type=click.Path(exists=True, dir_okay=False), help="File with hosts (one per line, # comments)")
@click.option("--cluster", "cluster_name", help="Use a saved cluster by name")
@click.option("--interval", "-i", default=2, show_default=True, type=click.IntRange(min=1), help="Sampling interval in seconds")
@click.option("--backend", type=click.Choice(["bash", "nv-monitor"], case_sensitive=False), help="Override the monitoring backend")
@click.option("--dry-run", is_flag=True, help="Show the target hosts without starting monitoring")
@click.version_option(version=__version__, prog_name="sparkrun-tui")
@click.pass_context
def tui(ctx, hosts, hosts_file, cluster_name, interval, backend, dry_run):
    """Monitor cluster resources, launch recipes, and browse workload logs.

    Uses the configured default cluster or hosts when no target is supplied.
    Press r to browse and launch recipes. Select a node with Enter to browse
    workloads; press k to stop a workload, d to dump logs, and q to quit.

    Examples:

      {app_command} tui --cluster mylab

      {app_command} tui --hosts spark-1,spark-2 --interval 5
    """
    from sparkrun import api

    sctx, target = resolve_target(ctx, hosts, hosts_file, cluster_name)
    backend = (backend or sctx.config.monitor_backend or "bash").lower()
    if dry_run:
        click.echo("[dry-run] Would open TUI for %d host(s) every %ds:" % (len(target.host_list), interval))
        click.echo("  " + target.describe())
        for host in target.host_list:
            click.echo("  " + host)
        click.echo("  Backend: " + backend)
        return

    from sparkrun.plugins import MonitorUIContext

    try:
        # Let core derive cluster-scoped transport/SSH settings. Passing global
        # SSH defaults here would override settings on the selected cluster.
        session = api.open_live_monitor(
            target.host_list,
            cluster=target.cluster_def,
            interval=interval,
            backend=backend,
            sctx=sctx,
        )
        try:
            _run_monitor(
                MonitorUIContext(
                    session=session,
                    hosts=tuple(target.host_list),
                    interval=interval,
                    cache_dir=str(sctx.config.cache_dir),
                    cluster=target.cluster_name,
                    sctx=sctx,
                )
            )
        finally:
            session.close()
    except api.SparkrunError as exc:
        raise click.ClickException(str(exc)) from exc
