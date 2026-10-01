from copy import deepcopy
from datetime import datetime, timezone
from io import BytesIO
import json
import zipfile

import pytest

from research_observations import (AXES, SOURCES_CONTRACT, ResearchError, digest, encode, read_json,
                                    validate_sources, make_observation)
from research_replay import run_experiment, validate_experiment
from research_artifacts import (example_experiment, example_sources, build_zip, read_observation_zip)

NOW = datetime(2026, 9, 30, 12, tzinfo=timezone.utc)
CONTEXT_FILES = {"fixture": "a" * 64}
CONTEXT = {"files": CONTEXT_FILES, "sha256": digest(CONTEXT_FILES),
           "binding": "CAPTURE_TIME_ONLY_NOT_HISTORICAL_POLICY"}


def sources():
    return {"contract": SOURCES_CONTRACT, "records": [{
        "series": "UMCSENT", "value": 80, "observed_on": "2026-08-01",
        "released_at": "2026-09-01T12:00:00+00:00", "retrieved_at": "2026-09-01T13:00:00+00:00",
        "vintage": "provided-v1", "source_ref": "fixture://sentiment", "evidence_excerpt": "fixture value 80"}]}


def axes(pack):
    identity = validate_sources(pack, now=NOW)[0]["evidence_id"]
    return {code: {"signal": "SUPPORTIVE", "assessor": "USER_AUTHORED",
                   "evidence_ids": [identity], "memo": "fixture assessment, independence not certified"}
            for code in AXES}


def observation(pack=None, timing="HINDSIGHT", **kwargs):
    pack = pack or sources()
    return make_observation(pack, axes(pack), opportunity="LOW", deployment="DEFENSIVE",
                            timing=timing, cutoff="2026-09-15T12:00:00+00:00" if timing == "HINDSIGHT" else None,
                            memo="fixture aggregate", invalidation="fixture reversal", now=NOW, context=CONTEXT, **kwargs)


def test_axes_match_monthly_review_contract_and_defaults_unrated():
    assert list(AXES) == ["TREND_BREADTH", "CREDIT_LIQUIDITY", "GROWTH_EARNINGS", "RATES_DOLLAR", "VOLATILITY_STRUCTURE"]
    blank = {code: {"signal": "UNRATED", "assessor": "USER_AUTHORED", "evidence_ids": [], "memo": ""} for code in AXES}
    result = make_observation(example_sources(), blank, opportunity="UNRATED", deployment="UNRATED",
                              timing="CONTEMPORANEOUS", now=NOW, context=CONTEXT)
    assert result["payload"]["automatic_thresholds"] == "UNSET"
    assert result["payload"]["orders_enabled"] is False
    assert result["payload"]["methodology_context"] == CONTEXT


def test_observation_full_input_hash_evidence_and_record_time():
    pack = sources()
    result = observation(pack)
    assert result["sha256"] == digest(result["payload"])
    assert result["payload"]["input_sha256"] == digest(pack)
    assert result["payload"]["recorded_at"] == NOW.isoformat()
    assert result["payload"]["timing"] == "HINDSIGHT"
    assert result["payload"]["invalidation"] == "fixture reversal"
    assert all(r["eligible_by_declared_lineage"] for r in result["payload"]["axes"].values())


@pytest.mark.parametrize("field,value,reason", [
    ("released_at", None, "RELEASE_UNKNOWN"),
    ("vintage", None, "VINTAGE_UNKNOWN"),
    ("retrieved_at", "2026-09-16T12:00:00+00:00", "RETRIEVED_AFTER_CUTOFF"),
    ("released_at", "2026-09-16T12:00:00+00:00", "RELEASE_AFTER_CUTOFF"),
])
def test_unavailable_or_revised_sources_do_not_become_historical_information(field, value, reason):
    pack = sources()
    pack["records"][0][field] = value
    if field == "released_at" and value:
        pack["records"][0]["retrieved_at"] = value
    result = observation(pack)
    for row in result["payload"]["axes"].values():
        assert row["eligible_by_declared_lineage"] is False
        assert reason in next(iter(row["lineage"].values()))["exclusions"]
    assert result["payload"]["authority"] == "MANUAL_RESEARCH_ONLY"


@pytest.mark.parametrize("field,value", [
    ("series", "ConferenceBoard"), ("value", True), ("value", float("nan")),
    ("observed_on", "20261001"), ("released_at", "2026-09-01T12:00:00"),
    ("retrieved_at", "2027-01-01T00:00:00+00:00"), ("vintage", ""),
    ("evidence_excerpt", ""), ("unexpected", "ignored"),
])
def test_invalid_source_never_passes(field, value):
    pack = sources()
    pack["records"][0][field] = value
    with pytest.raises(ResearchError):
        validate_sources(pack, now=NOW)


def test_document_evidence_has_its_own_content_bound_identity():
    pack = sources()
    doc = {key: value for key, value in pack["records"][0].items() if key not in {"series", "value"}}
    pack["documents"] = [doc]
    records = validate_sources(pack, now=NOW)
    assert records[1]["series"] == "RESEARCH_DOCUMENT"
    assert records[1]["evidence_id"] == digest(doc)
    assert records[1]["unit"] == "TEXT"
    pack["documents"].append(doc)
    with pytest.raises(ResearchError, match="DUPLICATE"):
        validate_sources(pack, now=NOW)


@pytest.mark.parametrize("mutation", ["missing_axis", "unknown_evidence", "no_evidence", "unknown_signal", "no_memo"])
def test_structured_axis_contract(mutation):
    pack, ratings = sources(), axes(sources())
    code = next(iter(AXES))
    if mutation == "missing_axis":
        del ratings[code]
    elif mutation == "unknown_evidence":
        ratings[code]["evidence_ids"] = ["a" * 64]
    elif mutation == "no_evidence":
        ratings[code]["evidence_ids"] = []
    elif mutation == "unknown_signal":
        ratings[code]["signal"] = "+"
    else:
        ratings[code]["memo"] = ""
    with pytest.raises(ResearchError):
        make_observation(pack, ratings, opportunity="UNRATED", deployment="UNRATED", timing="CONTEMPORANEOUS",
                         now=NOW, context=CONTEXT)


def test_contemporaneous_cutoff_cannot_be_backdated():
    with pytest.raises(ResearchError, match="AUTOMATIC"):
        make_observation(sources(), axes(sources()), opportunity="UNRATED", deployment="UNRATED",
                         timing="CONTEMPORANEOUS", cutoff="2026-09-01T00:00:00+00:00", now=NOW, context=CONTEXT)


@pytest.mark.parametrize("raw", [b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'{}' * 2,
                                b"[" * 2000, b"x" * 4_000_001],
                         ids=["duplicate", "nan", "infinity", "multiple_objects", "depth", "size"])
def test_untrusted_json_size_duplicates_and_nonfinite_fail_closed(raw):
    with pytest.raises(ResearchError):
        read_json(raw)


def test_synthetic_replay_known_returns_and_no_fabricated_full_v2():
    result = run_experiment(example_experiment(), now=NOW)["payload"]
    control, candidate = result["results"]["control"], result["results"]["candidate"]
    assert control["terminal_nav_usd"] == pytest.approx(990)
    assert candidate["terminal_nav_usd"] == pytest.approx(995)
    assert control["metrics"]["twr_pct"] == pytest.approx(-1)
    assert candidate["metrics"]["twr_pct"] == pytest.approx(-0.5)
    assert control["metrics"]["mdd_pct"] == pytest.approx(-10)
    assert candidate["metrics"]["mdd_pct"] == pytest.approx(-5.238095238)
    assert result["production_comparator_certified"] is False
    assert result["acceptance_criteria"] == "UNSET"
    assert result["comparisons"]["candidate"]["false_defense_classification"] == "UNSET"
    assert result["comparisons"]["candidate"]["causal_attribution"] == "NOT_ESTABLISHED"


def test_fee_solver_conserves_capital_and_never_borrows():
    spec = example_experiment()
    spec["costs"]["commission_bps"] = 100
    payload = run_experiment(spec, now=NOW)["payload"]
    row = payload["results"]["control"]["history"][0]
    assert row["nav"] == pytest.approx(1000 / 1.01)
    assert row["cost"] == pytest.approx(1000 - 1000 / 1.01)
    assert row["cash"] >= 0
    for result in payload["results"].values():
        for r in result["history"]:
            assert r["nav"] + r["cost"] == pytest.approx(r["pre_trade_nav"])
            assert r["cash"] >= 0


def test_sell_and_buy_costs_are_both_charged_without_duplicate_cash_or_dividend():
    spec = example_experiment()
    spec["costs"]["commission_bps"] = 100
    spec["strategies"][0]["schedule"].append({
        "execute_on": "2020-01-03", "decided_at": "2020-01-02T21:00:00+00:00",
        "information_cutoff": "2020-01-02T21:00:00+00:00", "weights": {}})
    result = run_experiment(spec, now=NOW)["payload"]["results"]["control"]
    expected = (1000 / 1.01) * 1.1 * .99
    assert result["terminal_nav_usd"] == pytest.approx(expected)
    assert result["trades"][-1]["notional_usd"] < 0
    assert result["history"][-1]["units"]["TEST"] == 0


def test_flows_are_shared_and_do_not_create_artificial_performance():
    spec = example_experiment()
    for row in spec["prices"]:
        row["prices"]["TEST"] = 100
    spec["flows"] = {"2020-01-03": 500, "2020-01-06": 500}
    result = run_experiment(spec, now=NOW)["payload"]
    for strategy in result["results"].values():
        assert strategy["metrics"]["twr_pct"] == pytest.approx(0)
        assert strategy["terminal_nav_usd"] == pytest.approx(2000)
        assert strategy["profit_after_modeled_cost_usd"] == pytest.approx(0)
        assert [r["external_flow"] for r in strategy["history"]] == [0, 500, 500]


def test_random_multiple_assets_conserve_capital_through_repeated_rebalances():
    import random
    rng = random.Random(42)
    spec = example_experiment()
    for row in spec["prices"]:
        row["prices"]["OTHER"] = rng.uniform(30, 100)
    for strategy in spec["strategies"]:
        strategy["schedule"] = []
        for i, row in enumerate(spec["prices"]):
            decided = spec["prices"][i - 1]["close_at"] if i else "2020-01-01T20:00:00+00:00"
            a, b = rng.uniform(0, .6), rng.uniform(0, .4)
            strategy["schedule"].append({"execute_on": row["date"], "decided_at": decided,
                                          "information_cutoff": decided, "weights": {"TEST": a, "OTHER": b}})
    spec["costs"] = {"commission_bps": 7, "slippage_bps": 8}
    spec["flows"] = {"2020-01-03": 75}
    payload = run_experiment(spec, now=NOW)["payload"]
    for result in payload["results"].values():
        for row, price_row in zip(result["history"], spec["prices"]):
            assert row["nav"] + row["cost"] == pytest.approx(row["pre_trade_nav"])
            assert row["nav"] == pytest.approx(row["cash"] + sum(row["units"][t] * p for t, p in price_row["prices"].items()))
            assert row["cash"] >= 0


@pytest.mark.parametrize("mutation", ["same_close", "future_cutoff", "intraday_decision", "duplicate_session",
                                    "missing_price", "negative_price", "negative_flow", "off_session_flow",
                                    "weights_over_one", "unsupported_ticker", "missing_control", "double_control",
                                    "future_price", "nan_cost", "unknown_field", "duplicate_schedule"])
def test_replay_rejects_lookahead_incomplete_grid_and_unsupported_assumptions(mutation):
    spec = example_experiment()
    event = spec["strategies"][0]["schedule"][0]
    if mutation == "same_close":
        event["decided_at"] = spec["prices"][0]["close_at"]
    elif mutation == "future_cutoff":
        event["information_cutoff"] = "2020-01-02T22:00:00+00:00"
    elif mutation == "intraday_decision":
        event["execute_on"] = "2020-01-03"
        event["decided_at"] = "2020-01-03T18:00:00+00:00"
    elif mutation == "duplicate_session":
        spec["prices"][1] = deepcopy(spec["prices"][0])
    elif mutation == "missing_price":
        spec["prices"][1]["prices"] = {}
    elif mutation == "negative_price":
        spec["prices"][1]["prices"]["TEST"] = -1
    elif mutation == "negative_flow":
        spec["flows"] = {"2020-01-02": -1}
    elif mutation == "off_session_flow":
        spec["flows"] = {"2020-01-04": 100}
    elif mutation == "weights_over_one":
        event["weights"] = {"TEST": 1.1}
    elif mutation == "unsupported_ticker":
        event["weights"] = {"QQQ": .5}
    elif mutation == "missing_control":
        spec["strategies"][0]["role"] = "BENCHMARK"
    elif mutation == "double_control":
        spec["strategies"][1]["role"] = "CONTROL"
    elif mutation == "future_price":
        spec["price_source"]["retrieved_at"] = "2027-01-01T00:00:00+00:00"
    elif mutation == "nan_cost":
        spec["costs"]["slippage_bps"] = float("nan")
    elif mutation == "unknown_field":
        spec["taxes"] = 0
    else:
        spec["strategies"][0]["schedule"].append(deepcopy(event))
    with pytest.raises(ResearchError):
        run_experiment(spec, now=NOW)


def test_oos_frozen_methods_and_reset_metrics_are_separate_from_authentication():
    spec = example_experiment()
    result = run_experiment(spec, now=NOW)["payload"]["results"]["control"]
    assert result["oos_qualification"] == "DECLARED_UNVERIFIED"
    assert result["oos_metrics"]["twr_pct"] == pytest.approx(-1)
    spec["strategies"][0]["schedule"] = []
    spec["strategies"][0]["frozen_at"] = "2020-01-03T20:00:00+00:00"
    result = run_experiment(spec, now=NOW)["payload"]["results"]["control"]
    assert result["oos_qualification"] == "NOT_QUALIFIED"


def test_replay_is_deterministic_and_method_schedule_is_in_result_hash():
    spec = example_experiment()
    a, b = run_experiment(spec, now=NOW), run_experiment(spec, now=NOW)
    assert a == b
    spec["strategies"][0]["definition"] += " changed"
    changed = run_experiment(spec, now=NOW)
    assert changed["sha256"] != a["sha256"]
    assert changed["payload"]["results"]["control"]["method_sha256"] != a["payload"]["results"]["control"]["method_sha256"]


def test_observation_chain_allows_explicit_hindsight_but_rejects_future_signal():
    obs = observation()
    spec = example_experiment()
    spec["observation_sha256"] = obs["sha256"]
    with pytest.raises(ResearchError, match="BINDING"):
        run_experiment(spec, now=NOW)
    result = run_experiment(spec, now=NOW, observation=obs)
    assert result["payload"]["observation_binding"] == "HINDSIGHT_ONLY_NOT_PROSPECTIVE_SIGNAL"
    live = observation(timing="CONTEMPORANEOUS")
    spec["observation_sha256"] = live["sha256"]
    with pytest.raises(ResearchError, match="LOOKAHEAD"):
        run_experiment(spec, now=NOW, observation=live)


def test_zip_contains_exact_input_and_verified_manifest_and_reusable_observation():
    pack, obs = sources(), observation()
    raw = build_zip(sources=pack, observation=obs)
    assert raw == build_zip(sources=pack, observation=obs)
    imported_pack, imported_obs = read_observation_zip(raw)
    assert (imported_pack, imported_obs) == (pack, obs)
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        manifest = read_json(archive.read("manifest.json"))
        assert manifest["files"]["sources.json"]["sha256"] == digest(pack)
    altered = deepcopy(pack)
    altered["records"][0]["value"] = 81
    with pytest.raises(ResearchError, match="BINDING"):
        build_zip(sources=altered, observation=obs)


def test_zip_corruption_extra_entry_duplicates_and_payload_mutation_are_rejected():
    pack, obs = sources(), observation()
    raw = build_zip(sources=pack, observation=obs)
    for bad_name in ("../outside", "observation.json"):
        stream = BytesIO(raw)
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(stream, "a") as archive:
                archive.writestr(bad_name, b"tampered")
        with pytest.raises(ResearchError):
            read_observation_zip(stream.getvalue())
    with pytest.raises(ResearchError):
        read_observation_zip(b"not a zip")


def test_comparison_zip_requires_every_chain_input():
    pack, obs, spec = sources(), observation(), example_experiment()
    spec["observation_sha256"] = obs["sha256"]
    result = run_experiment(spec, now=NOW, observation=obs)
    with pytest.raises(ResearchError, match="CHAIN"):
        build_zip(experiment=spec, result=result)
    raw = build_zip(sources=pack, observation=obs, experiment=spec, result=result)
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        assert set(archive.namelist()) == {"README.txt", "manifest.json", "sources.json",
                                         "observation.json", "experiment.json", "result.json"}


def test_cli_dry_run_explicit_export_and_no_overwrite(tmp_path, capsys):
    from run_research_experiment import main
    input_path, output_path = tmp_path / "input.json", tmp_path / "result.zip"
    input_path.write_bytes(encode(example_experiment()))
    assert main([str(input_path), "--output", str(output_path)]) == 0
    assert not output_path.exists()
    assert '"writes": false' in capsys.readouterr().out
    assert main([str(input_path), "--output", str(output_path), "--apply"]) == 0
    previous = output_path.read_bytes()
    assert main([str(input_path), "--output", str(output_path), "--apply"]) == 1
    assert output_path.read_bytes() == previous


class FakeSt:
    def __init__(self, *, files=None, submits=None, confirms=False, state=None):
        self.files = files or {}
        self.submits = submits or set()
        self.confirms = confirms
        self.session_state = state if state is not None else {}
        self.downloads, self.errors, self.warnings = [], [], []
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def expander(self, *args, **kwargs): return self
    def form(self, *args, **kwargs): return self
    def caption(self, *args, **kwargs): pass
    def write(self, *args, **kwargs): pass
    def dataframe(self, *args, **kwargs): pass
    def json(self, *args, **kwargs): pass
    def file_uploader(self, *args, key, **kwargs): return self.files.get(key)
    def selectbox(self, label, options, **kwargs): return options[0]
    def multiselect(self, *args, **kwargs): return []
    def text_area(self, *args, **kwargs): return ""
    def date_input(self, *args, value, **kwargs): return value
    def checkbox(self, *args, **kwargs): return self.confirms
    def form_submit_button(self, label, **kwargs): return label in self.submits
    def download_button(self, label, *args, **kwargs): self.downloads.append(label)
    def error(self, message): self.errors.append(message)
    def warning(self, message): self.warnings.append(message)


def test_ui_no_action_load_and_unconfirmed_calculation_do_not_write_or_compute(monkeypatch):
    from ui.research_experiment_panel import render_research_experiment_panel
    import research_replay
    def forbidden(*args, **kwargs): raise AssertionError("must not calculate")
    monkeypatch.setattr(research_replay, "run_experiment", forbidden)
    blank = FakeSt()
    render_research_experiment_panel(blank)
    assert not blank.errors and not blank.session_state
    uploaded = FakeSt(files={"research_experiment_upload": BytesIO(encode(example_experiment()))},
                      submits={"오프라인 비교 계산"})
    render_research_experiment_panel(uploaded)
    assert uploaded.warnings and not uploaded.session_state


def test_ui_confirmed_calculation_and_input_change_hides_old_download():
    from ui.research_experiment_panel import render_research_experiment_panel
    spec = example_experiment()
    st = FakeSt(files={"research_experiment_upload": BytesIO(encode(spec))},
                submits={"오프라인 비교 계산"}, confirms=True)
    render_research_experiment_panel(st)
    assert not st.errors
    assert "입력·비교 결과 ZIP 보관" in st.downloads
    spec["initial_cash"] = 2000
    changed = FakeSt(files={"research_experiment_upload": BytesIO(encode(spec))}, state=st.session_state)
    render_research_experiment_panel(changed)
    assert "입력·비교 결과 ZIP 보관" not in changed.downloads


def test_ui_confirmed_observation_captures_then_exports_without_db(monkeypatch):
    from ui.research_experiment_panel import render_research_experiment_panel
    import research_observations
    monkeypatch.setattr(research_observations, "capture_methodology_context", lambda: CONTEXT)
    st = FakeSt(files={"research_sources_upload": BytesIO(encode(example_sources()))},
                submits={"기회 관찰 자료 만들기"}, confirms=True)
    render_research_experiment_panel(st)
    assert not st.errors
    assert "관찰 자료 ZIP 보관" in st.downloads
    obs = st.session_state["research_observation_download"]["observation"]
    assert obs["payload"]["orders_enabled"] is False
    assert all(row["signal"] == "UNRATED" for row in obs["payload"]["axes"].values())


def test_streamlit_panel_load_without_business_io():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_string("import streamlit as st\nfrom ui.research_experiment_panel import render_research_experiment_panel\nrender_research_experiment_panel(st)", default_timeout=10).run()
    assert not app.exception
    assert len(app.get("file_uploader")) == 4



def test_import_recomputes_eligibility_instead_of_trusting_modified_derived_fields():
    from research_observations import validate_observation
    pack = sources()
    pack["records"][0]["vintage"] = None
    obs = observation(pack)
    tampered = deepcopy(obs)
    tampered["payload"]["axes"]["TREND_BREADTH"]["eligible_by_declared_lineage"] = True
    tampered["sha256"] = digest(tampered["payload"])
    with pytest.raises(ResearchError, match="DERIVED"):
        validate_observation(pack, tampered, now=NOW)


def test_source_and_research_taxonomy_stable_codes_unique_labels():
    from research_observations import SIGNALS, ASSESSORS, TIMINGS, OPPORTUNITIES, DEPLOYMENTS, SOURCE_REGISTRY
    from research_replay import ROLES
    for taxonomy in (AXES, SIGNALS, ASSESSORS, TIMINGS, OPPORTUNITIES, DEPLOYMENTS, ROLES):
        assert len(taxonomy.values()) == len(set(taxonomy.values()))
        assert all(code.upper() == code for code in taxonomy)
    assert "ConferenceBoard" not in SOURCE_REGISTRY


def test_unmodified_baseline_can_be_reused_and_all_research_outputs_leave_spec_unchanged():
    spec = example_experiment()
    before = deepcopy(spec)
    result = run_experiment(spec, now=NOW)
    build_zip(experiment=spec, result=result)
    assert spec == before
