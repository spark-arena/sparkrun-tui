"""Small adapter to Sparkrun 0.4's shared CLI host/context resolution.

These helpers are not yet public plugin APIs. Keep this dependency in one place
until core exports a frontend targeting contract. The UI itself belongs here.
"""


def resolve_target(ctx, hosts, hosts_file, cluster_name):
    from sparkrun.cli._common import _get_context, resolve_host_context

    sctx = _get_context(ctx)
    # The shared resolver may set ssh_user; give it an operation-local view so
    # opening a monitor cannot change the parent CLI's connection defaults.
    from copy import copy

    config = copy(sctx.config)
    target = resolve_host_context(hosts, hosts_file, cluster_name, config, sctx=sctx)
    return sctx, target
