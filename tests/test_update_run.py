"""The one-button run: fallback model and when a run counts as failed. No network."""

from __future__ import annotations

import argparse
import json

import pytest

from turnout import cli
from turnout.universe import Chain

CHAIN = Chain(ticker="TST", name="Test", tier="watch", group="limited_service")


class FakeExtractor:
    def __init__(self, model):
        self.model = model


@pytest.fixture()
def wired(tmp_path, monkeypatch):
    """Two fake quarters; the 'main' model fails on the second one."""
    import turnout.extract.llm as llm
    import turnout.extract.run as run

    qdirs = [tmp_path / "raw" / "2026-09-30", tmp_path / "raw" / "2026-06-30"]
    monkeypatch.setattr(llm, "OpenRouterExtractor", FakeExtractor)
    monkeypatch.setattr(run, "quarter_dirs", lambda ticker: qdirs)
    monkeypatch.setattr(run, "result_path", lambda t, pe, out=None: tmp_path / "out" / t / f"{pe}.json")
    calls = []

    def fake_extract(chain, qdir, extractor):
        calls.append((qdir.name, extractor.model))
        if extractor.model == "main" and qdir.name == "2026-06-30":
            raise RuntimeError("main: extraction failed after retries: model returned an empty answer")
        if extractor.model == "backup-broken":
            raise RuntimeError("backup failed too")
        return {"ticker": chain.ticker, "period_end": qdir.name, "model": extractor.model,
                "fields": {"comp_sales_pct": {"value": 1.0, "status": "verified"}},
                "usage": {"cost_usd": 0.001}}

    monkeypatch.setattr(run, "extract_quarter", fake_extract)
    return tmp_path, calls


def test_fallback_model_rescues_a_failed_quarter(wired):
    tmp_path, calls = wired
    results = cli._run_model("main", [CHAIN], None, False, None, fallback="backup")
    assert [r["model"] for r in results] == ["main", "backup"]
    assert ("2026-06-30", "backup") in calls


def test_answers_from_either_model_are_reused(wired, monkeypatch):
    tmp_path, calls = wired
    cli._run_model("main", [CHAIN], None, False, None, fallback="backup")
    calls.clear()
    import turnout.extract.run as run
    monkeypatch.setattr(run, "reverify", lambda saved, chain, qdir: saved)
    cli._run_model("main", [CHAIN], None, False, None, fallback="backup")
    assert calls == []  # nothing asked again


def test_without_fallback_the_quarter_is_an_error(wired):
    results = cli._run_model("main", [CHAIN], None, False, None)
    assert "error" in results[1]


def test_a_few_failures_do_not_fail_the_run(monkeypatch, wired):
    tmp_path, _ = wired
    monkeypatch.setattr(cli, "_settings", lambda: {"extraction_model": "main", "fallback_model": "backup-broken"})
    monkeypatch.setattr(cli, "_targets", lambda args: [CHAIN])
    import turnout.extract.run as run
    monkeypatch.setattr(run, "check_series", lambda rs: 0)
    monkeypatch.setattr(run, "reverify", lambda saved, chain, qdir: saved)
    args = argparse.Namespace(model=None, force=False, quarters=None)
    # 1 of 2 quarters fails (50%) -> red
    assert cli.cmd_extract(args) == 1
    # with a lower share it stays green
    monkeypatch.setattr(cli, "MAX_FAILED_SHARE", 0.6)
    assert cli.cmd_extract(args) == 0
