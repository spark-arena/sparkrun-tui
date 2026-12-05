"""Structured service metrics preserve units and ignore rank log filters."""

from dataclasses import replace
from types import SimpleNamespace

from sparkrun.api import RuntimeMetric, RuntimeMetricsSample, RuntimeMetricsFrame
from sparkrun_tui.metrics import StructuredRuntimeMetrics


def frame(*metrics, rates=(), segment=1):
    return RuntimeMetricsFrame(
        "ok", RuntimeMetricsSample("work", "flare", "head", "process", 1.0, tuple(metrics)), tuple(rates), segment=segment
    )


def test_service_totals_and_flare_ratios_have_distinct_labels():
    series = StructuredRuntimeMetrics()
    sample = frame(
        RuntimeMetric("active_requests", 2, "requests"),
        RuntimeMetric("pending_requests", 1, "requests"),
        RuntimeMetric("kv_free_pages", 25, "pages"),
        RuntimeMetric("kv_total_pages", 100, "pages"),
        rates=(
            RuntimeMetric("generated_tokens_per_second", 42, "tokens/second"),
            RuntimeMetric("flare.accepted_drafts_per_round", 3, "drafts/round"),
            RuntimeMetric("flare.planned_draft_depth", 2.5, "drafts/round"),
        ),
    )
    series.observe(sample)
    text = series.render(500)
    assert text.startswith("Service")
    assert "42.0t/s" in text and "75.0%" in text and "3.0/round" in text and "depth" in text
    assert "300%" not in text


def test_unavailable_is_stale_not_zero_and_recovery_starts_new_chart():
    series = StructuredRuntimeMetrics()
    sample = frame(RuntimeMetric("active_requests", 2, "requests"))
    series.observe(sample)
    series.observe(RuntimeMetricsFrame("unavailable", segment=1))
    assert "unavailable" in series.render(100) and "last sample" in series.render(100)
    assert not series._series
    series.observe(replace(sample, segment=2))
    assert len(series._series["active_requests"]) == 1


def test_rank_measurements_are_not_added_to_service_totals():
    series = StructuredRuntimeMetrics()
    series.observe(
        frame(RuntimeMetric("active_requests", 2, "requests"), RuntimeMetric("active_requests", 99, "requests", scope="rank", rank=1))
    )
    assert "2.0" in series.render(200) and "99" not in series.render(200)


def test_worker_filtered_log_pane_still_shows_service_attribution():
    # Exercise the pane method without needing a running SSH log stream.
    from sparkrun_tui.logs import LogPane

    series = StructuredRuntimeMetrics()
    series.observe(frame(RuntimeMetric("active_requests", 2, "requests")))

    class Widget:
        display = False
        text = ""

        def update(self, text):
            self.text = text

    widget = Widget()
    pane = SimpleNamespace(
        cluster_id="work",
        size=SimpleNamespace(width=200),
        target=SimpleNamespace(sources=[SimpleNamespace(host="worker3", container="rank3")]),
        app=SimpleNamespace(structured_metrics_for=lambda cid: series),
        query_one=lambda *a: widget,
    )
    LogPane._refresh_metrics_footer(pane)
    assert widget.display and widget.text.startswith("Service") and "2.0" in widget.text
