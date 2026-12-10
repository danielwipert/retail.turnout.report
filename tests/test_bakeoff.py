from turnout.extract.bakeoff import compare, recommend, report_markdown


def q(ticker, value, status="verified", cost=0.01):
    return {
        "ticker": ticker, "period_end": "2026-09-29",
        "usage": {"cost_usd": cost, "prompt_tokens": 1000, "calls": 1},
        "fields": {"comp_sales_pct": {"value": value, "status": status}},
    }


def test_majority_marks_the_odd_model_as_false_pass():
    results = {
        "cheap/a": [q("TXRH", 4.3, cost=0.001)],
        "mid/b": [q("TXRH", 4.3, cost=0.01)],
        "mid/c": [q("TXRH", -0.9, cost=0.02)],  # picked the wrong line
    }
    comp = compare(results)
    assert comp["stats"]["mid/c"]["suspected_false_pass"] == 1
    assert comp["stats"]["cheap/a"]["suspected_false_pass"] == 0
    assert recommend(comp["stats"]) == "cheap/a"
    assert "Recommended:** `cheap/a`" in report_markdown(comp, 1)


def test_model_with_far_fewer_verified_is_not_recommended():
    results = {
        "cheap/a": [q("TXRH", 4.3, status="flagged", cost=0.001), q("WMT", 4.5, status="flagged", cost=0.001)],
        "mid/b": [q("TXRH", 4.3), q("WMT", 4.5)],
    }
    assert recommend(compare(results)["stats"]) == "mid/b"


def test_retired_model_still_votes_but_is_not_recommended():
    results = {
        "retired/cheap": [q("TXRH", 4.3, cost=0.001)],
        "live/b": [q("TXRH", 4.3, cost=0.01)],
        "live/c": [q("TXRH", -0.9, cost=0.02)],
    }
    comp = compare(results)
    usable = {"live/b", "live/c"}
    # the retired model's answer still makes 4.3 the majority, so live/c is caught
    assert comp["stats"]["live/c"]["suspected_false_pass"] == 1
    assert recommend(comp["stats"], usable) == "live/b"
    report = report_markdown(comp, 1, usable)
    assert "| `retired/cheap` | **no** |" in report
    assert "can't be recommended" in report


def test_openrouter_usable_models_needs_structured_output():
    import httpx

    from turnout.extract.llm import openrouter_usable_models

    def handler(request):
        return httpx.Response(200, json={"data": [
            {"id": "a/json", "supported_parameters": ["temperature", "max_tokens", "structured_outputs"]},
            {"id": "b/format", "supported_parameters": ["temperature", "max_tokens", "response_format"]},
            {"id": "c/plain", "supported_parameters": ["temperature", "max_tokens"]},
            {"id": "d/reasoning", "supported_parameters": ["max_tokens", "structured_outputs"]},  # no temperature
            {"id": "e/none"},
        ]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert openrouter_usable_models(client) == {"a/json", "b/format"}


def test_current_data_is_the_reference_when_it_has_the_field():
    results = {
        "new/a": [q("WMT", 4.5, cost=0.01)],
        "new/b": [q("WMT", 4.5, cost=0.02)],
    }
    ref = {("WMT", "2026-09-29", "comp_sales_pct"): 4.8}
    comp = compare(results, ref)
    # both disagree with current data -> both suspect, and the row is listed for a human to settle
    assert comp["stats"]["new/a"]["suspected_false_pass"] == 1
    assert comp["disagreements"][0]["basis"] == "current data"
    # agreeing with current data clears them
    comp = compare(results, {("WMT", "2026-09-29", "comp_sales_pct"): 4.5})
    assert comp["stats"]["new/a"]["suspected_false_pass"] == 0 and comp["disagreements"] == []
    assert recommend(comp["stats"]) == "new/a"


def test_model_with_no_results_is_shown_as_failed():
    comp = compare({"ok/a": [q("TXRH", 4.3)], "dead/b": []})
    assert "no results (its job failed" in report_markdown(comp, 1)
    assert recommend(comp["stats"]) == "ok/a"
