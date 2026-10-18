"""UI regression tests extracted from Sparkrun's live monitor suite."""

from __future__ import annotations

import pytest
from sparkrun.core.cluster_status import ContainerDetail, RunningWorkload
from sparkrun.core.monitoring import HostActivity, MonitorFrame, MonitorSample
from sparkrun.api import LogLine, LogSource


def _activity_with_local_job(telemetry=None):
    from sparkrun.core.cluster_status import ContainerDetail, RunningWorkload

    wl = RunningWorkload(
        cluster_id="sparkrun_deadbeefdeadbeef_aabbccddeeff",
        recipe_name="qwen3-1.7b-vllm",
        runtime_name="vllm",
        containers=(
            ContainerDetail(name="sparkrun_deadbeefdeadbeef_aabbccddeeff_solo", role="solo", status="Up (pid 42)", image="(local process)"),
        ),
    )
    return HostActivity(host="h1", telemetry=telemetry, workloads=(wl,), used_slots=1, free_slots=0)


def test_render_node_stats_and_workload_rows(tmp_path):
    pytest.importorskip("textual")
    from sparkrun_tui.app import _render_node_stats
    from sparkrun_tui.logs import workload_rows

    act = _activity_with_local_job(MonitorSample(hostname="h1", gpu_util_pct="7"))
    stats_out = _render_node_stats("h1", act)
    assert "GPU" in stats_out
    assert "Workloads" not in stats_out

    rows = workload_rows(act, cache_dir=str(tmp_path))
    texts = [r.text for r in rows]
    joined = "\n".join(texts)
    assert "sparkrun_deadbeefdeadbeef_aabbccddeeff" in joined
    assert "qwen3-1.7b-vllm" in joined
    assert "(local process)" in joined or "solo" in joined


def test_render_node_stats_shows_without_telemetry():
    pytest.importorskip("textual")
    from sparkrun_tui.app import _render_node_stats

    # No telemetry sample (e.g. a provider-less substrate) still renders node stats.
    out = _render_node_stats("h1", _activity_with_local_job(None))
    assert "telemetry unavailable" in out
    assert "h1" in out


def test_container_count_counts_across_workloads():
    pytest.importorskip("textual")
    from sparkrun_tui.app import _container_count

    assert _container_count(_activity_with_local_job()) == 1
    assert _container_count(HostActivity(host="h1")) == 0


def _gb10_sample() -> MonitorSample:
    """Shaped like the live GB10 probe: unified memory, so no GPU-mem fields."""
    return MonitorSample(
        hostname="spark-41e1",
        cpu_name="X925 (10) + A725 (10)",
        gpu_name="NVIDIA GB10",
        gpu_count="1",
        mem_used_mb="113431",
        mem_total_mb="124610",
        mem_used_pct="91.0",
        gpu_util_pct="96",
        gpu_temp_c="71",
        gpu_power_w="45.68",
        gpu_clock_mhz="2515",
        cpu_usage_pct="18.1",
        cpu_temp_c="82.4",
        net_send_bytes_s="1537000000",
        net_recv_bytes_s="1234500000",
    )


def test_sparkline_empty_flat_ramp_and_pinned_scale():
    pytest.importorskip("textual")
    from sparkrun_tui.app import _series, _sparkline, _SPARK_GLYPHS

    # No history yet → blank, so a cell's spark region is visibly empty.
    assert _sparkline([]) == " " * 20

    # A flat window has no span to scale against: one mid glyph per point.
    assert _sparkline([5.0, 5.0, 5.0]) == " " * 17 + "▄▄▄"

    # A full ramp covers every glyph, oldest left.
    assert _sparkline([i / 7 for i in range(8)], width=8) == _SPARK_GLYPHS

    # Percent metrics pin 0-100 so the glyph stays absolute (a 50% window still
    # reads mid-scale), and short series are right-aligned.
    assert _sparkline([0.0, 100.0], width=4, lo=0.0, hi=100.0) == "  ▁█"

    # An over-long series keeps the NEWEST points (a rising trend must not read
    # as flat history), and a non-finite remote value is dropped, not raised on.
    assert _sparkline([0.0] * 25 + [7.0]) == "▁" * 19 + "█"
    assert _series([(1.0, MonitorSample(gpu_temp_c="nan")), (2.0, MonitorSample(gpu_temp_c="inf"))], "gpu_temp_c") == []
    assert _sparkline(_series([(1.0, MonitorSample(gpu_temp_c="nan"))], "gpu_temp_c")) == " " * 20


def test_spark_palette_degrades_without_theme_variables():
    pytest.importorskip("textual")
    from sparkrun_tui.app import _at, _spark_palette

    # A theme missing the expected variables renders uncolored sparks, not a crash.
    assert _spark_palette({}, dark=True) == ()
    assert _spark_palette({}, dark=False) == ()
    # A short/absent palette yields no color for any cell.
    assert _at((), 0) is None
    assert _at(("#123456",), 1) is None
    assert _at(("#123456",), 0) == "#123456"


def test_fmt_bitrate_units_adapt_to_magnitude():
    pytest.importorskip("textual")
    from sparkrun_tui.app import _fmt_bitrate

    assert _fmt_bitrate(0.0) == "0.0 b/s"
    assert _fmt_bitrate(60.0) == "480.0 b/s"  # below 1 kb/s stays in bits
    assert _fmt_bitrate(1000.0) == "8.0 kb/s"
    assert _fmt_bitrate(1_000_000.0) == "8.0 Mb/s"
    assert _fmt_bitrate(1_537_000_000.0) == "12.3 Gb/s"
    assert _fmt_bitrate(125_000_000_000.0) == "1.0 Tb/s"
    assert _fmt_bitrate(10**15) == "8000.0 Tb/s"  # clamps at the largest unit


@pytest.mark.parametrize("theme", ["textual-dark", "textual-light"])
def test_render_node_stats_every_sparkline_resolves_to_a_unique_color(tmp_path, theme):
    """Each sparkline gets a distinct theme color — checked at the resolved-style
    level, because a color name Rich accepts but Textual cannot resolve (e.g.
    ``bright_red``) silently renders as the default foreground.

    Both theme families are pinned: a light theme steps the palette the other way
    (darken instead of lighten), where an aliased pair would otherwise go unseen.
    """
    pytest.importorskip("textual")
    import asyncio
    from textual.widgets import Static

    from sparkrun_tui.app import ClusterMonitorApp, _SPARK_GLYPHS

    # nv-shaped sample: all nine grid series plus the App/Cache row.
    s = _gb10_sample()
    s.mem_bufcache_mb = "45678"
    act = HostActivity(host="h1", telemetry=s)
    session = _FakeLiveMonitorSession(MonitorFrame(hosts=(act,)))
    session.set_history("h1", [(1.0, s), (2.0, s)])
    app = ClusterMonitorApp(session, ["h1"], interval=1, cache_dir=str(tmp_path))
    app.theme = theme

    async def _run():
        async with app.run_test(size=(180, 40)) as pilot:
            await pilot.pause(0.05)
            assert app.current_theme.dark == theme.endswith("dark")  # the switch took effect
            widget = app.query_one("#node-stats", Static)
            runs = []
            for y in range(widget.size.height):
                for seg in widget.render_line(y):
                    glyphs = seg.text.strip()
                    if glyphs and set(glyphs) <= set(_SPARK_GLYPHS):
                        runs.append(seg)
            return [seg.style.color for seg in runs]

    colors = asyncio.run(_run())
    assert len(colors) == 11  # one colored sparkline per cell
    assert len(set(colors)) == 11
    assert None not in colors  # a fallback-to-default means the color never applied


def test_render_node_stats_gb10_header_and_grid():
    pytest.importorskip("textual")
    from sparkrun_tui.app import _render_node_stats, _SPARK_GLYPHS

    s = _gb10_sample()
    history = [(float(i), _gb10_sample()) for i in range(3)]
    out = _render_node_stats("10.0.4.30", HostActivity(host="10.0.4.30", telemetry=s), history)

    # Header: host │ hostname │ RAM used/total │ CPU │ GPU (count)
    assert "10.0.4.30" in out
    assert "spark-41e1" in out
    assert "RAM 113431/124610 MB" in out
    assert "X925 (10) + A725 (10)" in out
    assert "NVIDIA GB10 (1)" in out

    # 3x3 grid labels and formatted values.
    for label in ("GPU %", "GPU Temp", "GPU Power", "CPU %", "CPU Temp", "GPU Clock", "RAM %", "Net Send", "Net Recv"):
        assert label in out
    assert "45.68 W" in out
    assert "82.4 °C" in out
    assert "12.3 Gb/s" in out  # 1537000000 B/s * 8 / 1e9
    assert "9.9 Gb/s" in out  # 1234500000 B/s * 8 / 1e9

    # History feeds the sparklines.
    assert any(g in out for g in _SPARK_GLYPHS)

    # The bash backend carries no bufcache, so no App/Cache row appears.
    assert "App" not in out
    assert "Cache" not in out


def test_render_node_stats_sparse_sample_without_history():
    pytest.importorskip("textual")
    from sparkrun_tui.app import _render_node_stats, _SPARK_GLYPHS

    out = _render_node_stats("h1", HostActivity(host="h1", telemetry=MonitorSample(cpu_usage_pct="5")))

    # Values render without history; empty fields degrade to '-', sparks stay blank.
    assert "5.0 %" in out
    assert " - " in out
    assert not any(g in out for g in _SPARK_GLYPHS)

    # Header omits every empty segment (no hostname/RAM/CPU/GPU in this sample).
    assert out.splitlines()[0] == "  [bold]h1[/bold]"


def test_render_node_stats_nv_monitor_app_cache_row():
    pytest.importorskip("textual")
    from sparkrun_tui.app import _render_node_stats, _SPARK_GLYPHS

    nv = MonitorSample(
        hostname="nv1",
        mem_bufcache_mb="45678",
        mem_used_mb="113431",
        mem_total_mb="124610",
        mem_used_pct="91.0",
    )
    history = [
        (1.0, MonitorSample(mem_used_pct="90.0", mem_bufcache_mb="40000")),
        (2.0, MonitorSample(mem_used_pct="91.0", mem_bufcache_mb="45678")),
    ]
    out = _render_node_stats("nv1", HostActivity(host="nv1", telemetry=nv), history)

    # Fourth row replaces the old "Memory breakdown" bars, keeping the math.
    assert "App" in out
    assert "Cache" in out
    assert "113431 MB (91.0%)" in out
    assert "45678 MB (36.7%)" in out
    assert any(g in out for g in _SPARK_GLYPHS)

    # Same sample without bufcache (bash backend): row is absent.
    bash = MonitorSample(mem_used_mb="113431", mem_total_mb="124610", mem_used_pct="91.0")
    assert "App" not in _render_node_stats("h", HostActivity(host="h", telemetry=bash), history)


class _FakeLiveMonitorSession:
    def __init__(self, frame: MonitorFrame) -> None:
        self._frame = frame
        self._history: dict[str, list[tuple[float, MonitorSample]]] = {}
        self.closed = False

    def frame(self) -> MonitorFrame:
        return self._frame

    def set_frame(self, frame: MonitorFrame) -> None:
        self._frame = frame

    def history(self, host: str) -> list[tuple[float, MonitorSample]]:
        return list(self._history.get(host, []))

    def set_history(self, host: str, points: list[tuple[float, MonitorSample]]) -> None:
        self._history[host] = list(points)

    def close(self) -> None:
        self.closed = True


class _DummyLogTarget:
    def __init__(self, **kwargs):
        self.sources = [LogSource(host="h1", container="c1", role="head", rank=0)]
        self.runtime = "vllm-ray"
        self.follow_cancel = None

    def follow(self, tail=200, cancel=None):
        self.follow_cancel = cancel
        yield LogLine(host="h1", container="c1", text="line from c1")

    def page(self, *args, **kwargs):
        return []

    def dump(self, *args, **kwargs):
        return 1


def test_cluster_monitor_app_detail_panel_and_node_selection(tmp_path):
    pytest.importorskip("textual")
    import asyncio
    from textual.widgets import DataTable, Static
    from sparkrun_tui.app import ClusterMonitorApp, _SPARK_GLYPHS
    from sparkrun_tui.logs import WorkloadList

    w1 = RunningWorkload(
        cluster_id="cid1",
        containers=(
            ContainerDetail(name="c1", role="head", status="Up", image="img"),
            ContainerDetail(name="c2", role="worker", status="Up", image="img"),
        ),
    )
    act1 = HostActivity(host="h1", telemetry=MonitorSample(hostname="h1", cpu_usage_pct="10"), workloads=(w1,))
    act2 = HostActivity(host="h2", telemetry=MonitorSample(hostname="h2", cpu_usage_pct="20"), workloads=())
    frame = MonitorFrame(hosts=(act1, act2))
    session = _FakeLiveMonitorSession(frame)

    app = ClusterMonitorApp(session, ["h1", "h2"], interval=1, cache_dir=str(tmp_path))

    async def _run():
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause(0.05)

            # 1. Detail panel split: #node-stats and #workload-list
            stats = app.query_one("#node-stats", Static)
            wl = app.query_one("#workload-list", WorkloadList)
            assert stats is not None
            assert wl is not None

            # Initially h1 selected; list unfocused but its selection bar is already visible
            assert "h1" in str(stats.content)
            assert wl.highlighted == 1
            styles1 = [seg.style for seg in wl.render_line(1) if seg.text.strip()]
            styles2 = [seg.style for seg in wl.render_line(2) if seg.text.strip()]
            assert styles1[0].bgcolor != styles2[0].bgcolor
            assert app._pinned_host is None

            # 2. Moving table cursor to h2 updates detail panel
            table = app.query_one("#host-table", DataTable)
            table.move_cursor(row=1)
            await pilot.pause(0.05)
            assert "h2" in str(stats.content)
            assert "No sparkrun workloads running" in wl._rows[0].text

            # 3. Enter on empty host h2: notifies and keeps focus on table
            await pilot.press("enter")
            await pilot.pause(0.05)
            assert app._pinned_host is None
            assert table.has_focus

            # 4. Move cursor back to h1 and enter -> pins host, focuses list, reveals highlight
            table.move_cursor(row=0)
            await pilot.pause(0.05)
            assert "h1" in str(stats.content)

            await pilot.press("enter")
            await pilot.pause(0.05)
            assert app._pinned_host == "h1"
            assert wl.has_focus
            assert wl.highlighted == 1  # first container c1

            # 5. Frame update refreshes meters while pinned and preserves highlight
            act1_updated = HostActivity(host="h1", telemetry=MonitorSample(hostname="h1", cpu_usage_pct="95"), workloads=(w1,))
            session.set_frame(MonitorFrame(hosts=(act1_updated, act2)))
            app._refresh()
            await pilot.pause(0.05)
            assert "95.0 %" in str(stats.content)
            assert wl.highlighted == 1

            # 5b. No history yet: values render, sparklines stay blank.
            assert not any(g in str(stats.content) for g in _SPARK_GLYPHS)

            # 5c. History lands: the sparkline seam (session.history -> render) shows glyphs.
            s95 = act1_updated.telemetry
            assert s95 is not None
            session.set_history("h1", [(1.0, s95), (2.0, s95), (3.0, s95)])
            app._refresh()
            await pilot.pause(0.05)
            assert any(g in str(stats.content) for g in _SPARK_GLYPHS)
            assert "95.0 %" in str(stats.content)

            # 6. Container disappears: highlight moves to nearest selectable row
            w1_disappeared = RunningWorkload(
                cluster_id="cid1",
                containers=(ContainerDetail(name="c2", role="worker", status="Up", image="img"),),
            )
            act1_disappeared = HostActivity(
                host="h1", telemetry=MonitorSample(hostname="h1", cpu_usage_pct="95"), workloads=(w1_disappeared,)
            )
            session.set_frame(MonitorFrame(hosts=(act1_disappeared, act2)))
            app._refresh()
            await pilot.pause(0.05)
            assert wl.highlighted == 1
            assert wl._rows[wl.highlighted].container == "c2"

    asyncio.run(_run())


def test_cluster_monitor_app_open_and_close_log_pane(tmp_path, monkeypatch):
    pytest.importorskip("textual")
    import asyncio
    from textual.widgets import DataTable, Static
    from sparkrun_tui.app import ClusterMonitorApp
    from sparkrun_tui.logs import WorkloadList, LogPane

    w1 = RunningWorkload(
        cluster_id="cid1",
        containers=(ContainerDetail(name="c1", role="head", status="Up", image="img"),),
    )
    act1 = HostActivity(host="h1", telemetry=MonitorSample(hostname="h1", cpu_usage_pct="10"), workloads=(w1,))
    frame = MonitorFrame(hosts=(act1,))
    session = _FakeLiveMonitorSession(frame)

    dummy_target = _DummyLogTarget()
    monkeypatch.setattr("sparkrun_tui.logs.open_log_target", lambda *a, **kw: dummy_target)

    app = ClusterMonitorApp(session, ["h1"], interval=1, cache_dir=str(tmp_path))

    async def _run():
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause(0.05)
            table = app.query_one("#host-table", DataTable)
            wl = app.query_one("#workload-list", WorkloadList)
            stats = app.query_one("#node-stats", Static)

            # Select h1
            await pilot.press("enter")
            await pilot.pause(0.05)
            assert wl.has_focus

            # Enter on c1 opens log pane
            await pilot.press("enter")
            await pilot.pause(0.1)

            # WorkloadList is hidden, LogPane is mounted
            assert wl.display is False
            log_pane = app.query_one("#log-pane", LogPane)
            assert log_pane is not None
            assert stats is not None and stats.display is True  # node stats stay visible
            assert app.has_class("-logs-open") or app.screen.has_class("-logs-open")

            # Enter inside log pane does not trigger action_select_node or break UI
            await pilot.press("enter")
            await pilot.pause(0.05)
            assert len(app.query("#log-pane")) == 1
            assert wl.display is False
            assert not wl.has_focus

            # Node stats keep updating while log pane is open
            act1_updated = HostActivity(host="h1", telemetry=MonitorSample(hostname="h1", cpu_usage_pct="88"), workloads=(w1,))
            session.set_frame(MonitorFrame(hosts=(act1_updated,)))
            app._refresh()
            await pilot.pause(0.05)
            assert "88.0 %" in str(stats.content)

            # Escape in log pane closes pane and sets its cancel event
            await pilot.press("escape")
            await pilot.pause(0.1)

            assert dummy_target.follow_cancel is not None
            assert dummy_target.follow_cancel.is_set()
            assert len(app.query("#log-pane")) == 0
            assert wl.display is True
            assert wl.has_focus
            assert wl.highlighted == 1  # c1 remains highlighted
            assert not app.has_class("-logs-open")
            assert not app.screen.has_class("-logs-open")

            # Escape in workload list unpins and returns to host table
            await pilot.press("escape")
            await pilot.pause(0.05)
            assert app._pinned_host is None
            assert table.has_focus

    asyncio.run(_run())


def test_cluster_monitor_app_table_refocus_closes_log_pane(tmp_path, monkeypatch):
    pytest.importorskip("textual")
    import asyncio
    from textual.widgets import DataTable
    from sparkrun_tui.app import ClusterMonitorApp
    from sparkrun_tui.logs import LogPane

    w1 = RunningWorkload(
        cluster_id="cid1",
        containers=(ContainerDetail(name="c1", role="head", status="Up", image="img"),),
    )
    act1 = HostActivity(host="h1", workloads=(w1,))
    act2 = HostActivity(host="h2", workloads=())
    frame = MonitorFrame(hosts=(act1, act2))
    session = _FakeLiveMonitorSession(frame)

    dummy_target = _DummyLogTarget()
    monkeypatch.setattr("sparkrun_tui.logs.open_log_target", lambda *a, **kw: dummy_target)

    app = ClusterMonitorApp(session, ["h1", "h2"], interval=1, cache_dir=str(tmp_path))

    async def _run():
        async with app.run_test(size=(100, 40)) as pilot:
            await pilot.pause(0.05)
            table = app.query_one("#host-table", DataTable)

            # Pin h1 and open log pane
            await pilot.press("enter")  # select h1
            await pilot.pause(0.05)
            await pilot.press("enter")  # open c1 log pane
            await pilot.pause(0.1)

            log_pane = app.query_one("#log-pane", LogPane)
            assert log_pane is not None

            # User clicks table on h2 row
            await pilot.click("#host-table", offset=(3, 2))
            await pilot.pause(0.1)

            # Log pane is closed and cancelled
            assert dummy_target.follow_cancel is not None
            assert dummy_target.follow_cancel.is_set()
            assert len(app.query("#log-pane")) == 0
            assert app._pinned_host is None
            assert table.has_focus

    asyncio.run(_run())


def test_cluster_monitor_app_dump_modal(tmp_path, monkeypatch):
    pytest.importorskip("textual")
    import asyncio
    from sparkrun_tui.app import ClusterMonitorApp
    from sparkrun_tui.logs import DumpLogScreen, LogScope

    w1 = RunningWorkload(
        cluster_id="cid1",
        containers=(ContainerDetail(name="c1", role="head", status="Up", image="img"),),
    )
    act1 = HostActivity(host="h1", workloads=(w1,))
    frame = MonitorFrame(hosts=(act1,))
    session = _FakeLiveMonitorSession(frame)

    app = ClusterMonitorApp(session, ["h1"], interval=1, cache_dir=str(tmp_path))

    async def _run():
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause(0.05)

            # Select h1
            await pilot.press("enter")
            await pilot.pause(0.05)

            # 'd' in workload list pushes DumpLogScreen
            await pilot.press("d")
            await pilot.pause(0.1)

            assert isinstance(app.screen, DumpLogScreen)
            assert app.screen.host == "h1"
            assert app.screen.container == "c1"
            assert app.screen.chosen_scope == LogScope.CONTAINER

            # Cancel modal
            await pilot.press("escape")
            await pilot.pause(0.05)
            assert not isinstance(app.screen, DumpLogScreen)

    asyncio.run(_run())
