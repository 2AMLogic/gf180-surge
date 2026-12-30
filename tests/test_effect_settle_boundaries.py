#!/usr/bin/env python3
"""#318 -- the cross-runner settle-boundary audit is complete and fail-closed.

What this pins, and what it does NOT:

  * PINS: every `model/effects/run_*_model.py` is in the audit's inventory
    with the pre-roll it actually uses (read from source, including the
    Phaser runner's inherited constant); the boundary decision is the
    probe's fail-closed rule (RESOLVED only on measured A and B byte
    identity, never chosen from C); an unmeasured A/B is BLOCKED/NOT_RUN and
    never PASS; malformed or refused comparator records, mixed spectral
    definitions and unequal-length outputs are refused; the committed audit
    records keep that vocabulary and their provenance links.
  * DOES NOT: run the engine (A/B are oracle-gated), re-run any model leg
    (the committed per-leaf records carry those numbers), or establish any
    agreement, support or quality claim. A unit suite cannot discharge the
    live acceptance of #318.
"""

import argparse
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "oracle"))

import audit_effect_settle_boundaries as aud  # noqa: E402

OUT = os.path.join(REPO, "reports", "effect-settle-boundary-audit")


# ------------------------------------------------------------------ helpers
def committed(name):
    with open(os.path.join(REPO, name)) as f:
        return json.load(f)


def write_wav(path, frames, nch=2):
    data = struct.pack("<%df" % (frames * nch), *([0.0] * frames * nch))
    hdr = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE"
    hdr += b"fmt " + struct.pack("<IHHIIHH", 16, 3, nch, 48000,
                                 48000 * nch * 4, nch * 4, 32)
    hdr += b"data" + struct.pack("<I", len(data))
    with open(path, "wb") as f:
        f.write(hdr + data)


def stub_c(prod_metrics, alt_metrics, prod, alt, sensitive=True,
           model_sha=None):
    """A leg-C result shaped like `offline_c`, without running a model."""
    legs = {
        str(prod): {"silent_preroll_blocks": prod, "role": "production",
                    "model_wav_sha256": model_sha or "p" * 64,
                    "frames": prod_metrics["channels"]["mono"]["frames"],
                    "metrics": prod_metrics},
        str(alt): {"silent_preroll_blocks": alt, "role": "zero",
                   "model_wav_sha256": ("a" * 64 if sensitive
                                        else model_sha or "p" * 64),
                   "frames": alt_metrics["channels"]["mono"]["frames"],
                   "metrics": alt_metrics},
    }
    return {
        "status": "MEASURED",
        "reference": {"buffer_sha256": "r" * 64},
        "fixture_settle_blocks": 375,
        "production_preroll_blocks": prod,
        "legs": legs,
        "model_output_preroll_sensitive": sensitive,
        "deltas_vs_production": {},
        "comparator_verdict_by_preroll": {
            k: v["metrics"]["verdict_class"] for k, v in legs.items()},
        "comparator_verdict_depends_on_preroll": True,
    }


def failing_copy(metrics):
    m = json.loads(json.dumps(metrics))
    m["verdict"] = "FAIL against proposed budgets (budget: rms_diff_dbfs)"
    m["verdict_class"] = "FAIL"
    return m


CHORUS = "run_chorus_model.py"
CHORUS_CARRIER = aud.RUNNERS[CHORUS]["carriers"][2]       # fmcombo notes


def chorus_baseline_metrics():
    c = CHORUS_CARRIER
    return aud.extract_metrics(committed(
        "reports/SXT-028c/artifacts/compare-%s__%s.json"
        % (c["slug"], c["seq"])))


# ------------------------------------------------- inventory completeness
def test_inventory_lists_every_runner_with_its_source_preroll():
    inv = aud.inventory()
    got = {r["runner"]: r["production_preroll_blocks"]
           for r in inv["runners"]}
    assert got == {
        "model/effects/run_chorus_model.py": 375,
        "model/effects/run_distortion_sse_model.py": 0,
        "model/effects/run_fx_model.py": 375,   # 240 until issue #16 (F-318-1)
        "model/effects/run_phaser_model.py": 375,
        "model/effects/run_reverb2_model.py": 375,
    }


def test_phaser_preroll_is_inherited_not_redeclared():
    inv = {r["runner"]: r for r in aud.inventory()["runners"]}
    ph = inv["model/effects/run_phaser_model.py"]
    assert ph["inherited_from"] == "run_chorus_model.py"
    assert "imported from run_chorus_model.py" in \
        ph["production_preroll_source"]


def test_every_fixture_carrier_reconciles_settle_and_block_size():
    """The fixture settle is re-derived from each sidecar, never assumed."""
    for r in aud.inventory()["runners"]:
        for c in r["carriers"]:
            assert c["fixture_sidecar"], (r["runner"], c["slug"])
            assert c["fixture_block_size"] == 32
            assert c["fixture_settle_blocks"] == 375
            assert c["runner_preroll_equals_fixture_settle"] == (
                r["production_preroll_blocks"] == 375)


def test_delay_eq_runner_preroll_equals_the_fixture_settle():
    """Resolved by issue #16 (finding F-318-1): the Delay/EQ runner pre-roll
    was 240 blocks = 0.16 s; it is now the fixture settle, 375 = 0.25 s."""
    inv = {r["runner"]: r for r in aud.inventory()["runners"]}
    fx = inv["model/effects/run_fx_model.py"]
    assert fx["production_preroll_blocks"] == 375
    assert all(c["runner_preroll_seconds"] == 0.25 for c in fx["carriers"])


def test_inventory_refuses_an_unaudited_runner(monkeypatch):
    shrunk = dict(aud.RUNNERS)
    shrunk.pop("run_reverb2_model.py")
    monkeypatch.setattr(aud, "RUNNERS", shrunk)
    with pytest.raises(aud.AuditRefused, match="unaudited runner"):
        aud.inventory()


def test_inventory_refuses_an_unclassified_effect_model(monkeypatch):
    nr = dict(aud.NON_RUNNER_MODELS)
    nr.pop("aw-49")
    monkeypatch.setattr(aud, "NON_RUNNER_MODELS", nr)
    with pytest.raises(aud.AuditRefused, match="not classified"):
        aud.inventory()


def test_preroll_resolution_refuses_a_missing_constant(tmp_path):
    src = tmp_path / "run_x_model.py"
    src.write_text("OTHER = 3\n")
    parsed = aud.parse_runner_preroll(str(src))
    with pytest.raises(aud.AuditRefused, match="no module constant"):
        aud.resolve_preroll("run_x_model.py",
                            {"kind": "module_constant",
                             "name": "SETTLE_BLOCKS"}, parsed)


def test_every_runner_reached_model_dir_is_named():
    inv = aud.inventory()
    assert set(inv["runner_reached_models"]) == {
        "delay", "eq", "type-chorus", "type-phaser", "type-reverb 2",
        "type-distortion-sse"}
    for m, v in inv["not_runner_reached_models"].items():
        assert v["status"] == "NOT_RUN", m


# ---------------------------------------------- fail-closed decision rule
@pytest.mark.parametrize("a,b,want", [
    (True, True, ("RESOLVED", 0)),
    (True, False, ("UNRESOLVED", None)),
    (False, True, ("UNRESOLVED", None)),
    (False, False, ("UNRESOLVED", None)),
    (False, None, ("UNRESOLVED", None)),
    (None, None, ("NOT_MEASURED", None)),
    (True, None, ("NOT_MEASURED", None)),
])
def test_probe_rule_v1_is_preserved_verbatim(a, b, want):
    """The #136 probe's own rule, kept so a changed reading stays visible."""
    assert aud.decide_boundary_v1(a, b) == want


@pytest.mark.parametrize("a,b,early,want", [
    (True, True, True, ("RESOLVED", 0)),
    (True, True, False, ("UNRESOLVED", None)),     # fm_bass_1's shape
    (True, True, None, ("NOT_MEASURED", None)),    # committed record only
    (False, True, True, ("UNRESOLVED", None)),
    (True, False, True, ("UNRESOLVED", None)),
    (None, None, None, ("NOT_MEASURED", None)),
    (False, None, None, ("UNRESOLVED", None)),
])
def test_decide_boundary_is_the_probe_rule_tightened(a, b, early, want):
    """RESOLVED needs A, A_early AND B measured identical: strictly fewer
    RESOLVED outcomes than the probe's rule, never more."""
    assert aud.decide_boundary(a, b, None, early) == want
    v1 = aud.decide_boundary_v1(a, b)
    if want[0] == "RESOLVED":
        assert v1 == want


@pytest.mark.parametrize("bstat,declared,pre,ab,want", [
    ("RESOLVED", 0, 0, "MEASURED", "PASS"),
    ("RESOLVED", 0, 375, "MEASURED", "FAIL"),
    ("RESOLVED", 0, 240, "MEASURED", "FAIL"),
    ("UNRESOLVED", None, 375, "MEASURED", "NO_VERDICT"),
    ("NOT_MEASURED", None, 375, "BLOCKED", "BLOCKED"),
    ("NOT_MEASURED", None, 375, "NOT_RUN", "NOT_RUN"),
])
def test_runner_verdict(bstat, declared, pre, ab, want):
    assert aud.runner_verdict(bstat, declared, pre, ab)[0] == want


def test_unmeasured_ab_is_blocked_never_pass():
    base = chorus_baseline_metrics()
    c = stub_c(base, failing_copy(base), 375, 0)
    row = aud.audit_row(CHORUS, CHORUS_CARRIER, "/nonexistent",
                        {"available": False},
                        c_runner=lambda *_a, **_k: c)
    assert row["status"] == "BLOCKED"
    assert row["A_settle_length_invariance"]["status"] == "BLOCKED"
    assert row["boundary"]["status"] == "NOT_MEASURED"
    assert row["boundary"]["declared_preroll_blocks"] is None
    assert row["nc_c_control"]["status"] == "NOT_RUN"
    assert row["coverage"] == "C only"


def test_failed_invariance_is_no_verdict_even_when_c_discriminates(
        monkeypatch):
    """C says 'production PASSes, the other FAILs' -- irrelevant: A failed,
    so the boundary is UNRESOLVED and nothing is chosen by score."""
    base = chorus_baseline_metrics()
    c = stub_c(base, failing_copy(base), 375, 0)
    monkeypatch.setattr(aud, "live_ab_factory", lambda *_a, **_k: {
        "source": "test",
        "A": {"status": "MEASURED", "byte_identical": False},
        "B": {"status": "MEASURED", "byte_identical": True}})
    row = aud.audit_row(CHORUS, CHORUS_CARRIER, "/nonexistent",
                        {"available": True}, surgepy=object(),
                        c_runner=lambda *_a, **_k: c)
    assert row["boundary"]["status"] == "UNRESOLVED"
    assert row["status"] == "NO_VERDICT"
    assert row["escalation"] is None


def test_failed_construction_invariance_is_no_verdict(monkeypatch):
    base = chorus_baseline_metrics()
    c = stub_c(base, base, 375, 0, sensitive=False)
    monkeypatch.setattr(aud, "live_ab_factory", lambda *_a, **_k: {
        "source": "test",
        "A": {"status": "MEASURED", "byte_identical": True},
        "B": {"status": "MEASURED", "byte_identical": False}})
    row = aud.audit_row(CHORUS, CHORUS_CARRIER, "/nonexistent",
                        {"available": True}, surgepy=object(),
                        c_runner=lambda *_a, **_k: c)
    assert row["status"] == "NO_VERDICT"


def test_resolved_wrong_runner_boundary_fails_and_routes_to_12(monkeypatch):
    base = chorus_baseline_metrics()
    c = stub_c(base, failing_copy(base), 375, 0)
    monkeypatch.setattr(aud, "live_ab_factory", lambda *_a, **_k: {
        "source": "test",
        "A": {"status": "MEASURED", "byte_identical": True},
        "A_early": {"status": "MEASURED", "byte_identical": True},
        "B": {"status": "MEASURED", "byte_identical": True}})
    row = aud.audit_row(CHORUS, CHORUS_CARRIER, "/nonexistent",
                        {"available": True}, surgepy=object(),
                        c_runner=lambda *_a, **_k: c)
    assert row["status"] == "FAIL"
    assert row["escalation"]["route"].startswith("#12")
    assert row["escalation"]["committed_verdict"] == "PASS"
    assert row["escalation"]["correct_boundary_verdict"] == "FAIL"
    # NC-C shape: the wrong (production) boundary PASSes -> control FAILs
    assert row["nc_c_control"]["status"] == "FAIL"


def test_missing_fixture_is_a_reasoned_not_run():
    carrier = {"slug": "no-such-carrier", "seq": "seq-poly-8-v1",
               "leaf": "SXT-028c (fx:Chorus)"}
    row = aud.audit_row(CHORUS, carrier, "/nonexistent",
                        {"available": False},
                        c_runner=lambda *_a, **_k: pytest.fail("ran C"))
    assert row["status"] == "NOT_RUN"
    assert "no committed fixture sidecar" in row["reason"]


# ------------------------------------- baselines, definitions, lengths
def test_refused_comparator_record_is_rejected():
    with pytest.raises(aud.AuditRefused, match="no channels"):
        aud.validate_compare_record(
            {"verdict": "NO_VERDICT (refused)", "reason": "x"})


@pytest.mark.parametrize("drop", ["R", "mono"])
def test_missing_channel_is_rejected(drop):
    rec = committed("reports/SXT-028c/artifacts/"
                    "compare-fmcombo__seq-notes-coverage-v1.json")
    del rec["channels"][drop]
    with pytest.raises(aud.AuditRefused, match="channel %s missing" % drop):
        aud.validate_compare_record(rec)


def test_missing_metric_is_rejected():
    rec = committed("reports/SXT-028c/artifacts/"
                    "compare-fmcombo__seq-notes-coverage-v1.json")
    del rec["channels"]["L"]["spectral_corr"]
    with pytest.raises(aud.AuditRefused, match="lacks spectral_corr"):
        aud.validate_compare_record(rec)


def test_metric_delta_refuses_mixed_definitions():
    import compare_audio_reference as car
    base = chorus_baseline_metrics()
    other = json.loads(json.dumps(base))
    other["spectral_corr_definition"] = "legacy-log1p"
    with pytest.raises(aud.AuditRefused, match="incompatible"):
        aud.metric_delta(base, other, car.SPECTRAL_CORR_DEFINITION)


def test_metric_delta_refuses_unequal_lengths_and_keeps_channels():
    import compare_audio_reference as car
    base = chorus_baseline_metrics()
    d = aud.metric_delta(base, base, car.SPECTRAL_CORR_DEFINITION)
    assert set(d) == {"L", "R", "mono"}
    assert all(v == 0 for ch in d.values() for v in ch.values())
    short = json.loads(json.dumps(base))
    short["channels"]["L"]["frames"] -= 32
    with pytest.raises(aud.AuditRefused, match="equal-length"):
        aud.metric_delta(base, short, car.SPECTRAL_CORR_DEFINITION)


def test_equal_length_check_refuses_truncated_model(tmp_path):
    ref, mod = tmp_path / "ref.wav", tmp_path / "mod.wav"
    write_wav(str(ref), 64)
    write_wav(str(mod), 32)
    with pytest.raises(aud.AuditRefused, match="no truncation"):
        aud.equal_length_check(str(ref), str(mod))
    write_wav(str(mod), 64)
    assert aud.equal_length_check(str(ref), str(mod)) == 64


# ---------------------------------------------- committed-record provenance
def test_committed_ab_record_is_tied_to_the_committed_fixture():
    """The #136 A/B record's short-settle buffer IS the committed anchor
    fixture: the audit may ingest it rather than re-run the probe."""
    from compare_chorus_reference import read_wav_stereo_f32
    runner = "run_distortion_sse_model.py"
    carrier = aud.RUNNERS[runner]["carriers"][0]
    ab = aud.committed_ab(runner, carrier)
    assert ab["A"]["byte_identical"] and ab["B"]["byte_identical"]
    buf, _ = read_wav_stereo_f32(os.path.join(
        REPO, "reports", "SXT-028e-sse", "fixtures",
        "syn-d0-m3__seq-poly-8-v1-original.f32.wav"))
    assert aud.sha256_buf(buf) == ab["a_short_buffer_sha256"]


def per_leaf_records():
    out = {}
    for runner in aud.RUNNERS:
        p = os.path.join(OUT, "%s.json" % aud.leaf_file(runner))
        if os.path.exists(p):
            out[runner] = committed(os.path.relpath(p, REPO))
    return out


def test_every_runner_has_a_committed_audit_record():
    assert set(per_leaf_records()) == set(aud.RUNNERS)


def test_committed_rows_use_only_the_status_vocabulary():
    for runner, rec in per_leaf_records().items():
        assert rec["rows"], runner
        for r in rec["rows"]:
            assert r["status"] in aud.STATUSES, (runner, r)


def test_no_committed_row_passes_without_measured_a_and_b():
    for runner, rec in per_leaf_records().items():
        for r in rec["rows"]:
            a = r.get("A_settle_length_invariance") or {}
            if r["status"] == "PASS":
                assert a.get("status") == "MEASURED", (runner, r["carrier"])
                assert r["boundary"]["status"] == "RESOLVED"
                assert r["coverage"] == "A,B,C"
            if a.get("status") in ("BLOCKED", "NOT_RUN"):
                assert r["status"] in ("BLOCKED", "NOT_RUN"), \
                    (runner, r["carrier"])


def test_committed_rows_carry_both_preroll_results_and_provenance():
    for runner, rec in per_leaf_records().items():
        env = rec["environment"]
        for k in ("platform", "python", "numpy", "source_revision",
                  "engine_commit", "oracle_manifest_sha256"):
            assert env.get(k), (runner, k)
        assert env["engine_commit"] == aud.ENGINE_PIN
        for r in rec["rows"]:
            c = r.get("C_model_boundary_vs_engine")
            if not c:
                assert r["status"] in ("NOT_RUN", "BLOCKED", "NO_VERDICT")
                assert r.get("reason"), (runner, r)
                continue
            assert len(c["legs"]) >= 2, (runner, r["carrier"])
            assert str(r["runner_preroll_blocks"]) in c["legs"]
            for leg in c["legs"].values():
                assert set(leg["metrics"]["channels"]) == {"L", "R", "mono"}
            fx = r["fixture"]
            assert fx["sidecar_sha256"] and fx["sequence_file_sha256"]
            assert fx["block_size"] == 32 and fx["settle_blocks"] == 375
            b = r["baseline"]
            assert b["status"] in ("PASS", "STALE", "NOT_RUN"), b


def test_committed_sse_row_reproduces_the_worked_example():
    """C on the #136 anchor: 0 -> 10.5 LSB, 375 -> 672,130 LSB (mono)."""
    rec = per_leaf_records()["run_distortion_sse_model.py"]
    row = rec["rows"][0]
    want = committed("reports/SXT-028e-sse/artifacts/settle-boundary.json")
    got = row["C_model_boundary_vs_engine"]["legs"]
    for pre in ("0", "375"):
        assert got[pre]["metrics"]["channels"]["mono"]["max_abs_diff_lsb"] \
            == want["C_model_boundary_vs_engine"]["silent_preroll_blocks"][
                pre]["max_abs_diff_lsb"]
    # #136's probe rule (A, B) reads this row RESOLVED/PASS; this audit's
    # stricter rule (A0 + A_early) withholds that reading, so the row is
    # NO_VERDICT with the probe reading retained alongside, never relabeled.
    assert row["boundary"]["probe_rule_v1"]["status"] == "RESOLVED"
    assert row["boundary"]["probe_rule_v1"]["runner_verdict_under_v1"] \
        == "PASS"
    assert row["status"] == "NO_VERDICT"
    assert row["A_early_settle_invariance"]["attribution"] \
        == "CONFOUNDED_SYNTH_SIDE"
    assert row["probe_rule_v1_reading_changed"]["route"].startswith("#12")
    assert row["nc_c_control"]["status"] == "NOT_RUN"
    # the wrong boundary (375) still FAILs the declared comparison (data)
    assert got["375"]["metrics"]["verdict_class"] == "FAIL"
    assert got["0"]["metrics"]["verdict_class"] == "PASS"


# ------------------------------------------------- source reconciliation
@pytest.mark.parametrize("pre,want", [(0, "PASS"), (375, "PASS"),
                                      (240, "FAIL"), (374, "FAIL")])
def test_source_reconciliation(pre, want):
    assert aud.source_reconciliation(pre, 375)["status"] == want


def test_source_reconciliation_failure_routes_to_12_without_a_verdict():
    base = chorus_baseline_metrics()
    c = stub_c(base, failing_copy(base), 240, 375)
    esc = aud.escalation("BLOCKED", {"committed_verdict_class": "FAIL"}, c,
                         None, aud.source_reconciliation(240, 375))
    assert esc["route"].startswith("#12")
    assert esc["verdict_by_candidate_preroll"] == {"375": "FAIL"}
    assert aud.escalation("BLOCKED", {}, c, None,
                          aud.source_reconciliation(375, 375)) is None


def test_metric_reproduction_tolerates_rounding_not_a_real_change():
    base = chorus_baseline_metrics()
    ulp = json.loads(json.dumps(base))
    ulp["channels"]["mono"]["spectral_corr"] += 4e-16
    ok, worst, ints_ok = aud.metrics_deviation(base, ulp)
    assert ok and ints_ok and 0 < worst < aud.METRIC_REL_TOL
    real = json.loads(json.dumps(base))
    real["channels"]["mono"]["rms_diff_dbfs"] += 0.01
    assert not aud.metrics_deviation(base, real)[0]
    shifted = json.loads(json.dumps(base))
    shifted["channels"]["R"]["best_shift"] += 1
    assert not aud.metrics_deviation(base, shifted)[0]


# ------------------------------------------ A0 repeatability (fail-closed)
@pytest.mark.parametrize("a,b", [(True, True), (False, True), (None, None),
                                 (True, None)])
def test_unrepeatable_live_render_is_unresolved(a, b):
    """A render that does not reproduce itself cannot support ANY byte-
    identity reading: a nondeterministic engine would otherwise read as
    'the effect evolved during the settle' (or, worse, as identity)."""
    assert aud.decide_boundary(a, b, repeatable=False) == ("UNRESOLVED", None)


def test_measured_repeatability_leaves_the_rule_unchanged():
    assert aud.decide_boundary(True, True, True, True) == ("RESOLVED", 0)
    assert aud.decide_boundary(None, None, repeatable=None) == \
        ("NOT_MEASURED", None)


def test_a_early_failure_is_no_verdict_and_keeps_the_v1_reading(monkeypatch):
    """fm_bass_1's measured shape: A and B identical, A_early differs. The
    probe's rule would RESOLVE 0 and FAIL the runner; this audit reports
    NO_VERDICT and records the changed reading for #12 instead of hiding
    either one."""
    base = chorus_baseline_metrics()
    c = stub_c(base, failing_copy(base), 375, 0)
    monkeypatch.setattr(aud, "live_ab_factory", lambda *_a, **_k: {
        "source": "test",
        "A0_repeatability": {"status": "MEASURED",
                             "all_buses_repeatable": True},
        "A": {"status": "MEASURED", "byte_identical": True},
        "A_early": {"status": "MEASURED", "byte_identical": False},
        "B": {"status": "MEASURED", "byte_identical": True}})
    row = aud.audit_row(CHORUS, CHORUS_CARRIER, "/nonexistent",
                        {"available": True}, surgepy=object(),
                        c_runner=lambda *_a, **_k: c)
    assert row["boundary"]["status"] == "UNRESOLVED"
    assert row["status"] == "NO_VERDICT"
    assert "A_early DIFFERS" in row["runner_boundary_verdict"]["reason"]
    v1 = row["boundary"]["probe_rule_v1"]
    assert v1["status"] == "RESOLVED" and v1["runner_verdict_under_v1"] == \
        "FAIL"
    ch = row["probe_rule_v1_reading_changed"]
    assert ch["under_probe_rule_v1"] == "FAIL"
    assert ch["under_this_audit"] == "NO_VERDICT"
    assert ch["committed_verdict"] == "PASS"
    assert ch["verdict_at_v1_declared_preroll"] == "FAIL"
    assert ch["route"].startswith("#12")


def test_a0_failure_is_no_verdict_even_with_identical_a_and_b(monkeypatch):
    base = chorus_baseline_metrics()
    c = stub_c(base, failing_copy(base), 375, 0)
    monkeypatch.setattr(aud, "live_ab_factory", lambda *_a, **_k: {
        "source": "test",
        "A0_repeatability": {"status": "MEASURED",
                             "all_buses_repeatable": False},
        "A": {"status": "MEASURED", "byte_identical": True},
        "B": {"status": "MEASURED", "byte_identical": True}})
    row = aud.audit_row(CHORUS, CHORUS_CARRIER, "/nonexistent",
                        {"available": True}, surgepy=object(),
                        c_runner=lambda *_a, **_k: c)
    assert row["boundary"]["status"] == "UNRESOLVED"
    assert row["status"] == "NO_VERDICT"
    assert "A0 FAIL" in row["runner_boundary_verdict"]["reason"]
    assert row["D_settle_tracking"]["status"] == "NOT_RUN"


def test_ab_only_row_without_oracle_is_blocked_never_pass():
    runner = "run_phaser_model.py"
    carrier = aud.RUNNERS[runner]["ab_only_carriers"][0]
    row = aud.ab_only_row(runner, carrier, "/nonexistent",
                          {"available": False})
    assert row["status"] == "BLOCKED"
    assert row["C_model_boundary_vs_engine"] is None
    assert "NOT_RUN" in row["C_reason"]


def test_ab_only_carriers_are_the_leaf_renderers_queue():
    """The Phaser A/B-only carriers are exactly the presets the leaf's own
    renderer queues (source-read, no import: the renderer is oracle-gated)."""
    import ast
    src = open(os.path.join(REPO, "tools", "render_phaser_fixtures.py")).read()
    presets = None
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and getattr(
                node.targets[0], "id", None) == "PRESETS":
            presets = ast.literal_eval(node.value)
    got = {(c["slug"], c["preset"])
           for c in aud.RUNNERS["run_phaser_model.py"]["ab_only_carriers"]}
    assert got == set(presets.items())


# ---------------------------------------------------- oracle identity
def _prebuilt(tmp_path, commit=None, sha=None, write_sha=True):
    man = committed("oracle/manifest.json")
    (tmp_path / "BUILDINFO.json").write_text(json.dumps({
        "engine_commit": commit or man["engine"]["commit"],
        "platform": "linux-x86_64"}))
    if write_sha:
        (tmp_path / ".installed-sha256").write_text(
            (sha or man["prebuilt"]["linux-x86_64"]["sha256"]) + "\n")
    return aud.oracle_identity(str(tmp_path))


def test_oracle_identity_accepts_the_manifest_prebuilt(tmp_path):
    idn = _prebuilt(tmp_path)
    assert idn["matches_manifest"] and idn["kind"].startswith("prebuilt")


@pytest.mark.parametrize("kw", [{"commit": "0" * 40}, {"sha": "f" * 64},
                                {"write_sha": False}])
def test_oracle_identity_refuses_a_foreign_prebuilt(tmp_path, kw):
    assert not _prebuilt(tmp_path, **kw)["matches_manifest"]


def test_source_build_identity_defers_to_the_drift_gate(tmp_path):
    idn = aud.oracle_identity(str(tmp_path))
    assert idn["matches_manifest"] and "source build" in idn["kind"]


# ------------------------------------------------------ diagnostics
def test_diff_stats_locates_the_first_differing_block():
    import numpy as np
    a = np.zeros((2, 320), dtype=np.float32)
    b = a.copy()
    assert aud.diff_stats(a, b)["frames_differing"] == 0
    assert aud.diff_stats(a, b)["first_differing_block"] is None
    b[1, 70] = 2.0 ** -21
    d = aud.diff_stats(a, b)
    assert d["first_differing_frame"] == 70
    assert d["first_differing_block"] == 2
    assert d["max_abs_diff_lsb_q10_21"] == 1.0
    assert "shape_mismatch" in aud.diff_stats(a, b[:, :32])


# ------------------------------------------- leg D scratch bundle
def _fake_buses(frames, repeatable=True, slots=()):
    import numpy as np
    z = np.zeros((2, frames), dtype=np.float32)
    names = ["wet", "dry"] + ["bypass_fx%d" % k for k in slots]
    return {"%s_%d" % (n, t): aud._Bus(z, ["h" * 64] * aud.LIVE_REPEATS,
                                       repeatable)
            for n in names for t in (375, 3750)}


@pytest.mark.parametrize("blocks", [2, 32, 120, 240, 375, 3750])
def test_settle_s_for_is_exact_in_the_renderers_arithmetic(blocks):
    s = aud.settle_s_for(blocks)
    assert int(s * 48000) // 32 == blocks


@pytest.mark.parametrize("n", [375, 3750])
def test_d_bundle_is_a_declared_scratch_fixture(tmp_path, n):
    import compare_audio_reference as car
    c = CHORUS_CARRIER
    sc_path = os.path.join(REPO, "reports", "SXT-028c", "fixtures",
                           "%s__%s.json" % (c["slug"], c["seq"]))
    side = committed(os.path.relpath(sc_path, REPO))
    out, ref = aud.d_bundle(CHORUS, c, side, sc_path,
                            _fake_buses(side["render"]["frames"]), n,
                            str(tmp_path / "fx"))
    assert os.path.exists(ref)
    sc = json.load(open(os.path.join(out, "%s__%s.json"
                                     % (c["slug"], c["seq"]))))
    assert int(sc["render"]["settle_s"] * 48000) // 32 == n
    assert sc["audit_scratch"]["settle_blocks"] == n
    assert sc["wet"]["sha256"] == aud.sha256_file(sc["wet"]["wav"])
    assert sc["determinism_gate"]["bit_identical"] is True
    assert not sc["wet"]["wav"].startswith(os.path.join(REPO, "reports"))
    car.declared_tail_region(os.path.join(out, "%s__%s.json"
                                          % (c["slug"], c["seq"])), "wet")


def test_d_bundle_carries_a_failed_gate_and_refuses_wrong_length(tmp_path):
    c = CHORUS_CARRIER
    sc_path = os.path.join(REPO, "reports", "SXT-028c", "fixtures",
                           "%s__%s.json" % (c["slug"], c["seq"]))
    side = committed(os.path.relpath(sc_path, REPO))
    frames = side["render"]["frames"]
    out, _ref = aud.d_bundle(CHORUS, c, side, sc_path,
                             _fake_buses(frames, repeatable=False), 375,
                             str(tmp_path / "a"))
    sc = json.load(open(os.path.join(out, "%s__%s.json"
                                     % (c["slug"], c["seq"]))))
    assert sc["determinism_gate"]["bit_identical"] is False
    with pytest.raises(aud.AuditRefused, match="frames"):
        aud.d_bundle(CHORUS, c, side, sc_path, _fake_buses(frames - 32),
                     375, str(tmp_path / "b"))


# ------------------------------------------- NC-D: D must discriminate
def _d(verdicts):
    return {"status": "MEASURED", "by_settle": {
        n: {"comparator_verdict_by_preroll": v} for n, v in verdicts.items()}}


def test_nc_d_passes_only_when_every_mismatched_preroll_fails():
    ok = _d({"375": {"0": "FAIL", "375": "PASS"},
             "3750": {"0": "FAIL", "375": "FAIL", "3750": "PASS"}})
    assert aud.nc_d_control(ok)["status"] == "PASS"
    blind = _d({"375": {"0": "PASS", "375": "PASS"},
                "3750": {"0": "PASS", "375": "PASS", "3750": "PASS"}})
    r = aud.nc_d_control(blind)
    assert r["status"] == "FAIL"
    assert r["mismatched_verdicts"]["settle 3750 / pre-roll 375"] == "PASS"
    assert aud.nc_d_control({"status": "NOT_RUN"})["status"] == "NOT_RUN"


def test_nc_d_never_decides_the_boundary():
    """Even a perfectly discriminating D leaves an UNRESOLVED row NO_VERDICT:
    the boundary decision takes A0/A/A_early/B only."""
    import inspect
    assert set(inspect.signature(aud.decide_boundary).parameters) == {
        "a_identical", "b_identical", "repeatable", "a_early_identical"}


def test_attribute_a_early_confounded_by_dry_difference():
    ae = {"status": "MEASURED", "byte_identical": False,
          "dry_diagnostic_byte_identical": False}
    assert aud.attribute_a_early(dict(ae))["attribution"] \
        == "CONFOUNDED_SYNTH_SIDE"
    ae["dry_diagnostic_byte_identical"] = True
    assert aud.attribute_a_early(dict(ae))["attribution"] == "EFFECT_SIDE"
    ae["dry_diagnostic_byte_identical"] = None
    assert aud.attribute_a_early(dict(ae))["attribution"] == "UNATTRIBUTED"
    assert "attribution" not in aud.attribute_a_early(
        {"status": "MEASURED", "byte_identical": True})


# ------------------------------------------------- #372 leg E (input taps)
def _h(c):
    import hashlib
    return hashlib.sha256(c.encode()).hexdigest()


SIL = aud.TAP_SILENT_BLOCK_SHA256
PATCH = _h("e")
SUBM = aud.manifest_submodules_sha256()
ENV = {"platform": "test-platform", "machine": "test-machine",
       **aud.manifest_runtime()}
TAP = {"patch_sha256": PATCH, "tap_commit": "a" * 40,
       "surgepy_sha256": _h("tap binary"), "version_string": "1.4.sxt372-effect-tap.aaaaaaa"}
BUILD = {"engine_commit": aud.ENGINE_PIN, "patch_sha256": PATCH,
         "submodules_sha256": SUBM, "tap_commit": TAP["tap_commit"],
         "surgepy_sha256": TAP["surgepy_sha256"], "engine_version_string": TAP["version_string"]}


CAPTURE = {"carrier": "dexie", "sequence": "seq-notes-coverage-v1",
           "sidecar_sha256": _h("synthetic fixture bytes")}


def _obs(settle, audio_in="a", audio_out="b", processed=False,
         silent=True, tail_out="t", tail_in=None, n_audio=3, n_tail=2,
         slot=0, **over):
    sid = aud.slot_identity(slot)
    blocks = []
    for _ in range(settle):
        blocks.append({"phase": "settle",
                       "in_sha256": SIL if silent else _h("noise"),
                       "out_sha256": SIL, "processed": processed,
                       "in_silent": silent})
    for i in range(n_audio):
        blocks.append({"phase": "audio", "in_sha256": _h(audio_in),
                       "out_sha256": _h(audio_out), "processed": True,
                       "in_silent": False})
    for i in range(n_tail):
        blocks.append({"phase": "tail",
                       "in_sha256": SIL if tail_in is None else _h(tail_in),
                       "out_sha256": _h(tail_out), "processed": True,
                       "in_silent": tail_in is None})
    for i, b in enumerate(blocks):
        b["block"] = i
    rec = {"schema": aud.TAP_SCHEMA, "init_block": 0, "settle_blocks": settle,
           "wet_sha256": _h("1"),
           "build": dict(BUILD, sample_rate=48000, tap_enabled=True),
           "environment": dict(ENV), "capture": dict(CAPTURE),
           "instance": {"slot": slot, "scene": sid[1], "effect_type": "delay",
                        "channels": 2, "chain_position": sid[2]},
           "blocks": blocks}
    rec.update(over)
    return rec


EXP = {"slot": 0, "scene": "A", "chain_position": 0, "effect_type": "delay",
       "channels": 2, "audio_blocks": 3, "tail_blocks": 2, "capture": CAPTURE}
NEUTRAL = {"tap_on_sha256": _h("1"), "tap_off_sha256": _h("1"),
           "patched_off_sha256": _h("1"), "unpatched_sha256": _h("1"),
           "environment": dict(ENV), "build": dict(BUILD), "capture": CAPTURE}


def _v(o, n):
    return aud.validate_tap_observation(o, dict(EXP, settle_blocks=n), TAP)


def _validated(**kw):
    return {n: _v(_obs(n, **kw), n) for n in (0, 2, 375)}


def _neutral():
    return aud.validate_tap_neutrality(NEUTRAL, TAP, CAPTURE)


@pytest.mark.parametrize("processed", [False, True])
def test_leg_e_zero_boundary_is_limited_to_observed_output(processed):
    r = aud.infer_effect_boundary(_validated(processed=processed), True, _neutral())
    assert (r["status"], r["boundary"], r["declared_preroll_blocks"],
            r["scope"]) == ("RESOLVED", "ZERO_OUTPUT_ONLY", 0, "output")
    assert r["settle_processing_observed"] is processed


@pytest.mark.parametrize("processed", [False, True])
def test_positive_settles_alone_cannot_establish_zero(processed):
    obs = _validated(processed=processed)
    del obs[0]
    r = aud.infer_effect_boundary(obs, True, _neutral())
    assert r["status"] == "NO_VERDICT" and r["declared_preroll_blocks"] is None
    assert "zero-settle" in r["reason"]


def test_early_convergence_with_different_zero_settle_tail():
    obs = _validated(processed=True)
    obs[0] = _v(_obs(0, tail_out="before convergence"), 0)
    r = aud.infer_effect_boundary(obs, True, _neutral())
    assert (r["boundary"], r["declared_preroll_blocks"]) == ("NONZERO", 375)


def test_zero_settle_input_must_match_even_if_outputs_agree():
    obs = _validated()
    obs[0] = _v(_obs(0, tail_in="different release"), 0)
    r = aud.infer_effect_boundary(obs, True, _neutral())
    assert r["status"] == "NO_VERDICT" and r["declared_preroll_blocks"] is None
    assert "INPUT_DIFFERS" in r["reason"]


def test_zero_and_fixture_match_but_another_settle_differs():
    obs = _validated(processed=True)
    obs[2] = _v(_obs(2, processed=True, audio_out="transient"), 2)
    r = aud.infer_effect_boundary(obs, True, _neutral())
    assert r["status"] == "NO_VERDICT" and r["declared_preroll_blocks"] is None


def test_leg_e_nonzero_when_output_differs_with_identical_input():
    obs = {2: _v(_obs(2, processed=True, audio_out="b"), 2),
           375: _v(_obs(375, processed=True, audio_out="c"), 375)}
    r = aud.infer_effect_boundary(obs, True, _neutral())
    assert r["boundary"] == "NONZERO" and \
        r["declared_preroll_blocks"] == 375


def test_leg_e_contradictory_record_is_no_verdict():
    obs = {2: _v(_obs(2, audio_out="b"), 2),
           375: _v(_obs(375, audio_out="c"), 375)}
    assert aud.infer_effect_boundary(obs, True, _neutral())["status"] == \
        "NO_VERDICT"


def test_leg_e_differing_synth_input_stays_no_verdict_even_if_c_would_fit():
    obs = {2: _v(_obs(2, audio_in="a"), 2),
           375: _v(_obs(375, audio_in="d"), 375)}
    r = aud.infer_effect_boundary(obs, True, _neutral())
    assert r["status"] == "NO_VERDICT" and "INPUT_DIFFERS" in r["reason"]


def test_leg_e_tail_input_difference_is_input_differs_not_nonzero():
    # Judge point 1: identical audio-window input, differing tail input
    # (synth release moving) and differing tail output must NOT be NONZERO.
    obs = {2: _v(_obs(2, processed=True, tail_in="r1", tail_out="t1"), 2),
           375: _v(_obs(375, processed=True, tail_in="r2", tail_out="t2"),
                   375)}
    r = aud.infer_effect_boundary(obs, True, _neutral())
    assert r["status"] == "NO_VERDICT"
    assert "INPUT_DIFFERS" in r["reason"] and "tail" in r["reason"]
    assert "identical effect input" not in r["reason"]
    assert r.get("boundary") is None


def test_leg_e_nonsilent_settle_input_is_no_verdict():
    r = aud.infer_effect_boundary(_validated(silent=False), True, _neutral())
    assert r["status"] == "NO_VERDICT" and "bit-silent" in r["reason"]


@pytest.mark.parametrize("flag,h", [(True, _h("noise")), (False, SIL)])
def test_silence_flag_must_agree_with_the_input_hash(flag, h):
    # Judge point 5: in_silent is checked against the silent-block hash.
    o = _obs(375)
    o["blocks"][3].update(in_silent=flag, in_sha256=h)
    with pytest.raises(aud.AuditRefused, match="contradicts its input"):
        _v(o, 375)


def test_leg_e_requires_early_and_fixture_settles():
    v = _validated()
    del v[2]
    assert aud.infer_effect_boundary(v, True, _neutral())["status"] == \
        "NOT_MEASURED"


@pytest.mark.parametrize("rep,neu", [(False, "ok"), (None, "ok"),
                                     (True, None)])
def test_leg_e_refuses_without_a0_or_neutrality(rep, neu):
    n = _neutral() if neu else None
    assert aud.infer_effect_boundary(_validated(), rep, n)["status"] == \
        "NO_VERDICT"


@pytest.mark.parametrize("bad", [
    {"tap_off_sha256": _h("9")}, {"unpatched_sha256": _h("9")},
    {"environment": ""}, {"environment": {"platform": "p"}},
    {"tap_on_sha256": "zz"},
    {"build": dict(BUILD, patch_sha256=_h("other"))},     # wrong tap build
    {"build": dict(BUILD, submodules_sha256=_h("x"))},
    {"build": {k: v for k, v in BUILD.items() if k != "engine_commit"}}])
def test_neutrality_failures_are_refused(bad):
    with pytest.raises(aud.AuditRefused):
        aud.validate_tap_neutrality(dict(NEUTRAL, **bad), TAP, CAPTURE)


def test_neutrality_without_build_is_refused():
    n = dict(NEUTRAL)
    del n["build"]
    with pytest.raises(aud.AuditRefused):
        aud.validate_tap_neutrality(n, TAP, CAPTURE)


def _mut(f):
    o = _obs(375)
    f(o)
    return o


@pytest.mark.parametrize("mutate", [
    lambda o: o["blocks"].pop(5),                          # missing block
    lambda o: o["blocks"].reverse(),                       # reordered
    lambda o: o["blocks"].__delitem__(slice(-2, None)),    # truncated tail
    lambda o: o["blocks"][3].update(in_sha256="bad"),      # malformed hash
    lambda o: o["blocks"][3].pop("processed"),
    lambda o: o["blocks"][3].update(phase="bogus"),
    lambda o: o.pop("init_block"),
    lambda o: o.update(init_block=1),
    lambda o: o.update(settle_blocks=376),
    lambda o: o.update(schema="sxt372-effect-tap-v2"),
    lambda o: o["instance"].update(slot=3),                # wrong slot
    lambda o: o["instance"].update(scene="B"),
    lambda o: o["instance"].update(effect_type="eq"),
    lambda o: o["instance"].update(channels=1),
    lambda o: o["instance"].update(chain_position=1),      # point 6
    lambda o: o["build"].update(engine_commit="0" * 40),
    lambda o: o["build"].update(sample_rate=44100),
    lambda o: o["build"].update(patch_sha256=""),
    lambda o: o["build"].update(patch_sha256=_h("OTHER")),  # point 2
    lambda o: o["build"].update(submodules_sha256="anything"),  # point 6
    lambda o: o["build"].update(submodules_sha256=_h("x")),  # not manifest
    lambda o: o["build"].update(tap_enabled=False),
    lambda o: o.pop("environment"),
    lambda o: o.update(schema="other"),
])
def test_malformed_tap_records_are_refused(mutate):
    with pytest.raises(aud.AuditRefused):
        _v(_mut(mutate), 375)


@pytest.mark.parametrize("key", aud.TAP_EXPECT_KEYS)
def test_every_expectation_key_is_mandatory(key):
    # Judge point 3: a missing expectation is a refusal, never a skip.
    ex = dict(EXP, settle_blocks=375)
    del ex[key]
    with pytest.raises(aud.AuditRefused, match="mandatory"):
        aud.validate_tap_observation(_obs(375), ex, TAP)


def test_wrong_audio_block_count_is_refused():
    with pytest.raises(aud.AuditRefused, match="audio blocks"):
        _v(_obs(375, n_audio=4), 375)


def test_infer_refuses_build_mismatch_across_settles():
    # Judge point 2, at the inference level: two settles from builds that
    # differ from the neutrality record's build cannot be compared.
    obs = _validated()
    obs[2] = dict(obs[2], build=dict(obs[2]["build"],
                                     patch_sha256=_h("OTHER2")))
    r = aud.infer_effect_boundary(obs, True, _neutral())
    assert r["status"] == "NO_VERDICT" and "build" in r["reason"]


def test_infer_refuses_environment_mismatch_with_neutrality():
    obs = _validated()
    obs[375] = dict(obs[375], environment={"platform": "other",
                                           "machine": "m"})
    r = aud.infer_effect_boundary(obs, True, _neutral())
    assert r["status"] == "NO_VERDICT" and "environment" in r["reason"]


def test_tap_availability_blocks_without_oracle_and_on_vanilla_build():
    assert aud.tap_availability({"available": False})["status"] == "BLOCKED"
    van = {"available": True, "identity": {"buildinfo": {}}}
    r = aud.tap_availability(van)
    assert r["status"] == "BLOCKED" and "vanilla" in r["reason"]
    ok = {"available": True, "identity": {"buildinfo": {
        "effect_tap": {"patch_sha256": PATCH}}}}
    assert aud.tap_availability(ok)["status"] == "AVAILABLE"


# --- inventory-derived expectation (Judge point 3) ------------------------
FX = "run_fx_model.py"
DEXIE = aud.RUNNERS[FX]["carriers"][0]
METALLIC = aud.RUNNERS[FX]["carriers"][1]
# A synthetic sidecar render with 3 audio + 2 tail blocks (the audit derives
# the counts from it exactly as from a committed one).
SMALL_SC = {"sequence": {"id": "seq-notes-coverage-v1", "sha256": aud.sha256_file(
    os.path.join(REPO, "fixtures", "sequences", "seq-notes-coverage-v1.json"))},
            "render": {"sample_rate": 48000, "block_size": 32,
                       "frames": 5 * 32, "tail_s": 64 / 48000.0}}


def _fixture(runner, carrier):
    return committed(os.path.join(aud.RUNNERS[runner]["report"], "fixtures",
                                  "%s__%s.json" % (carrier["slug"],
                                                   carrier["seq"])))


def test_expected_instances_come_from_the_inventory():
    assert aud.expected_tap_instances(FX, DEXIE, _fixture(FX, DEXIE)) == [
        {"slot": 0, "scene": "A", "chain_position": 0,
         "effect_type": "delay", "channels": 2}]
    # metallic carries two Delay instances: both are expected, separately
    assert [i["slot"] for i in aud.expected_tap_instances(
        FX, METALLIC, _fixture(FX, METALLIC))] == [0, 4]
    rv = "run_reverb2_model.py"
    car = aud.RUNNERS[rv]["carriers"][0]
    assert aud.expected_tap_instances(rv, car, _fixture(rv, car))[0][
        "slot"] == _fixture(rv, car)["reverb2_slots"][0]
    assert aud.expected_tap_blocks(_fixture(FX, DEXIE)) == {
        "audio_blocks": 4800, "tail_blocks": 3750}
    assert aud.expected_tap_blocks(SMALL_SC) == {"audio_blocks": 3,
                                                 "tail_blocks": 2}


@pytest.mark.parametrize("chain", ["delay(0)", "ains: delay0",
                                   "sends: delay(0)", "ains: eq(0)", ""])
def test_unparseable_or_inconsistent_inventory_is_refused(chain):
    with pytest.raises(aud.AuditRefused):
        aud.expected_tap_instances(FX, dict(DEXIE, chain=chain), {})


CARRIER = DEXIE
TAP_ORACLE = {"available": True, "identity": {"buildinfo": {
    "effect_tap": dict(TAP)}}}
A0_OK = {"status": "MEASURED", "all_buses_repeatable": True,
         "per_bus": {f"wet_{n}": {"sha256_all": [_h("1")] * 2} for n in (2, 375)}}


def test_observe_without_tap_is_blocked_never_pass():
    r = aud.observe_effect_input(CARRIER, {"available": False})
    assert r["status"] == "BLOCKED" and r["coverage"] == "none"
    r = aud.observe_effect_input(CARRIER, TAP_ORACLE)
    assert r["status"] == "NOT_RUN"


def _bundle(slots=(0,), capture=CAPTURE, **kw):
    b = {"neutrality": dict(NEUTRAL, capture=dict(capture)),
         "instances": {
             str(s): {str(n): _obs(n, slot=s, capture=dict(capture))
                      for n in (0, 2, 375)}
             for s in slots}}
    b.update(kw)
    return b


def _observe(bundle, carrier=CARRIER, a0=A0_OK, env=ENV, sidecar=SMALL_SC):
    return aud.observe_effect_input(
        carrier, TAP_ORACLE, bundle, runner=FX, sidecar=sidecar,
        sidecar_sha256=CAPTURE["sidecar_sha256"], a0=a0, host_env=env)


def test_observe_valid_bundle_is_measured_and_refusals_are_no_verdict():
    r = _observe(_bundle())
    assert r["status"] == "MEASURED"
    assert r["inference"]["per_instance"]["0"]["boundary"] == "ZERO_OUTPUT_ONLY"
    assert "not a repeatability measurement of the tap capture" in \
        r["repeatability_source"]
    bad = _bundle(neutrality=dict(NEUTRAL, tap_off_sha256=_h("9")))
    r = _observe(bad)
    assert r["status"] == "BLOCKED" and "neutrality" in r["reason"]
    trunc = _bundle()
    trunc["instances"]["0"]["375"]["blocks"].pop()
    assert _observe(trunc)["status"] == "NO_VERDICT"


def test_observe_refuses_observations_from_other_tap_patches():
    # Judge point 2 probe: oracle tap patch "e"; observations stamped with
    # OTHER (settle 2) and OTHER2 (settle 375) must not give MEASURED/ZERO.
    b = _bundle()
    b["instances"]["0"]["2"]["build"]["patch_sha256"] = _h("OTHER")
    b["instances"]["0"]["375"]["build"]["patch_sha256"] = _h("OTHER2")
    r = _observe(b)
    assert r["status"] == "NO_VERDICT" and "wrong tap build" in r["reason"]


def test_observe_refuses_self_attested_expectation_and_wrong_slot():
    # Judge point 3 probe: a bundle that declares slot 3 and observes slot 3.
    b = _bundle(slots=(3,), expect=dict(EXP, slot=3))
    r = _observe(b)
    assert r["status"] == "NO_VERDICT" and "self-attests" in r["reason"]
    b = _bundle(slots=(3,))
    r = _observe(b)
    assert r["status"] == "NO_VERDICT" and "inventory slots" in r["reason"]


def test_observe_requires_every_instance_of_the_inventory():
    capture = dict(CAPTURE, carrier=METALLIC["slug"])
    r = _observe(_bundle(slots=(0,), capture=capture), carrier=METALLIC)
    assert r["status"] == "NO_VERDICT" and "missing or extra" in r["reason"]
    r = _observe(_bundle(slots=(0, 4), capture=capture), carrier=METALLIC)
    assert r["status"] == "MEASURED"
    assert sorted(r["inference"]["per_instance"]) == ["0", "4"]


@pytest.mark.parametrize("field,value", [
    ("carrier", "dexie"), ("sequence", "seq-poly-8-v1"),
    ("sidecar_sha256", _h("another sidecar")),
])
def test_one_settle_of_second_instance_from_another_capture_is_refused(field, value):
    b = _bundle(slots=(0, 4), capture=dict(CAPTURE, carrier="metallic"))
    b["instances"]["4"]["2"]["capture"][field] = value
    r = _observe(b, carrier=METALLIC)
    assert r["status"] == "NO_VERDICT" and "tap record capture" in r["reason"]


@pytest.mark.parametrize("source", ["neutrality", "observation"])
def test_capture_identity_is_required(source):
    b = _bundle()
    record = b["neutrality"] if source == "neutrality" else b["instances"]["0"]["0"]
    del record["capture"]
    r = _observe(b)
    assert r["status"] == "NO_VERDICT" and "capture" in r["reason"]


def test_infer_refuses_individually_validated_captures_from_different_rows():
    obs = _validated()
    other = dict(CAPTURE, sequence="seq-poly-8-v1")
    obs[2] = aud.validate_tap_observation(
        _obs(2, capture=other), dict(EXP, capture=other, settle_blocks=2), TAP)
    r = aud.infer_effect_boundary(obs, True, _neutral())
    assert r["status"] == "NO_VERDICT" and "capture" in r["reason"]


def test_audit_row_refuses_mystical_capture_on_same_layout_moire1_row(monkeypatch):
    runner = "run_reverb2_model.py"
    seq = "seq-notes-coverage-v1"
    carriers = {c["slug"]: c for c in aud.RUNNERS[runner]["carriers"]
                if c["seq"] == seq}
    captures = {}
    for slug in ("moire1", "mystical"):
        path = os.path.join(REPO, aud.RUNNERS[runner]["report"], "fixtures",
                            f"{slug}__{seq}.json")
        captures[slug] = {"carrier": slug, "sequence": seq,
                          "sidecar_sha256": aud.sha256_file(path)}
    moire = _fixture(runner, carriers["moire1"])
    mystical = _fixture(runner, carriers["mystical"])
    assert moire["reverb2_slots"] == mystical["reverb2_slots"] == [7]
    counts = aud.expected_tap_blocks(moire)
    assert counts == aud.expected_tap_blocks(mystical)
    monkeypatch.setattr(aud, "host_environment", lambda: ENV)
    monkeypatch.setattr(aud, "live_ab_factory", lambda *args, **kw: {
        "source": "synthetic", "A0_repeatability": A0_OK,
        "A": {"status": "NOT_RUN"}, "A_early": {"status": "NOT_RUN"},
        "B": {"status": "NOT_RUN"}})
    metrics = chorus_baseline_metrics()
    c = stub_c(metrics, metrics, 375, 0, sensitive=False)

    def run(bundle):
        return aud.audit_row(runner, carriers["moire1"], "/unused", TAP_ORACLE,
                             surgepy=object(), c_runner=lambda *_: c,
                             tap_bundle=bundle)["E_effect_input_observation"]

    b = _bundle(slots=(7,), capture=captures["moire1"])
    for n in (0, 2, 375):
        obs = _obs(n, slot=7, capture=captures["moire1"],
                   n_audio=counts["audio_blocks"], n_tail=counts["tail_blocks"])
        obs["instance"]["effect_type"] = "reverb2"
        b["instances"]["7"][str(n)] = obs
    assert run(b)["status"] == "MEASURED"

    b["neutrality"]["capture"] = captures["mystical"]
    refused = run(b)
    assert refused["status"] == "NO_VERDICT"
    assert "neutrality record capture" in refused["reason"]
    for obs in b["instances"]["7"].values():
        obs["capture"] = captures["mystical"]
    assert run(b)["status"] == "NO_VERDICT"
    b["neutrality"]["capture"] = captures["moire1"]
    refused = run(b)
    assert refused["status"] == "NO_VERDICT" and "tap record capture" in refused["reason"]


def test_observe_without_inventory_is_refused():
    r = aud.observe_effect_input(CARRIER, TAP_ORACLE, _bundle(), a0=A0_OK,
                                 host_env=ENV)
    assert r["status"] == "NO_VERDICT" and "inventory" in r["reason"]


@pytest.mark.parametrize("a0", [
    None, {"status": "NOT_RUN"},
    {"status": "MEASURED", "all_buses_repeatable": False}])
def test_observe_repeatability_comes_from_the_audits_own_a0(a0):
    # Judge point 4: no bundle field can supply "repeatable".
    r = _observe(_bundle(), a0=a0)
    assert r["status"] == "NO_VERDICT"
    r = _observe(_bundle(repeatable=True), a0=a0)
    assert r["status"] == "NO_VERDICT" and "self-attests" in r["reason"]


def test_observe_refuses_capture_from_another_environment_than_a0():
    r = _observe(_bundle(), env={"platform": "host-p", "machine": "host-m"})
    assert r["status"] == "NO_VERDICT"
    assert "repeatability is unverifiable" in r["reason"]


def test_leg_e_does_not_change_the_row_decision(monkeypatch):
    base = chorus_baseline_metrics()
    c = stub_c(base, failing_copy(base), 375, 0)
    monkeypatch.setattr(aud, "live_ab_factory", lambda *_a, **_k: {
        "source": "test",
        "A0_repeatability": {"status": "MEASURED",
                             "all_buses_repeatable": True},
        "A": {"status": "MEASURED", "byte_identical": True},
        "A_early": {"status": "MEASURED", "byte_identical": False},
        "B": {"status": "MEASURED", "byte_identical": True}})
    row = aud.audit_row(CHORUS, CHORUS_CARRIER, "/nonexistent",
                        {"available": True}, surgepy=object(),
                        c_runner=lambda *_a, **_k: c)
    assert row["status"] == "NO_VERDICT"
    assert row["E_effect_input_observation"]["status"] == "BLOCKED"


# ============================== #444 =====================================
# Leg E applied: the bundle input of `run`, the leg-E-driven NC-C and
# escalation, and the stated identity-gate extension for an effect-tap
# build. None of this changes what the unit suite does NOT establish (see
# the module docstring): the live acceptance is in reports/SXT-372/.

def _e(status, boundary=None, declared=None, slots=("0",), reason="x"):
    """A leg-E result shaped like `observe_effect_input`'s."""
    inf = {"status": "RESOLVED" if status == "MEASURED" else status,
           "per_instance": {s: {"status": "RESOLVED" if declared is not None
                                          else "NO_VERDICT",
                                "boundary": boundary,
                                "declared_preroll_blocks": declared,
                                "reason": reason} for s in slots}}
    if declared is not None:
        inf["declared_preroll_blocks"] = max(
            v["declared_preroll_blocks"] for v in inf["per_instance"].values())
    return {"status": status, "inference": inf, "reason": reason}


def _c_sensitive(prod=375, wrong="FAIL"):
    base = chorus_baseline_metrics()
    return stub_c(base, failing_copy(base) if wrong == "FAIL" else base,
                  prod, 0)


# --- the `run --tap-bundles` input ---------------------------------------
def test_observe_loads_the_bundle_from_a_path_and_records_its_sha(tmp_path):
    p = tmp_path / "fx" / "dexie__seq-notes-coverage-v1.json"
    p.parent.mkdir()
    p.write_text(json.dumps(_bundle()))
    r = aud.observe_effect_input(
        CARRIER, TAP_ORACLE, runner=FX, sidecar=SMALL_SC,
        sidecar_sha256=CAPTURE["sidecar_sha256"], a0=A0_OK, host_env=ENV,
        bundle_path=str(p))
    assert r["status"] == "MEASURED"
    assert r["bundle_sha256"] == aud.sha256_file(str(p))
    assert r["bundle_path"].endswith("dexie__seq-notes-coverage-v1.json")
    assert r["inference"]["per_instance"]["0"]["boundary"] == "ZERO_OUTPUT_ONLY"


def test_observe_without_a_bundle_file_is_a_reasoned_not_run(tmp_path):
    r = aud.observe_effect_input(
        CARRIER, TAP_ORACLE, runner=FX, sidecar=SMALL_SC,
        sidecar_sha256=CAPTURE["sidecar_sha256"], a0=A0_OK, host_env=ENV,
        bundle_path=str(tmp_path / "absent.json"))
    assert r["status"] == "NOT_RUN" and r["coverage"] == "none"
    assert "--tap-bundles" in r["reason"] and "absent.json" in r["reason"]


@pytest.mark.parametrize("text", ["{not json", "[]", "null"])
def test_observe_refuses_an_unreadable_bundle_path(tmp_path, text):
    p = tmp_path / "b.json"
    p.write_text(text)
    r = aud.observe_effect_input(
        CARRIER, TAP_ORACLE, runner=FX, sidecar=SMALL_SC,
        sidecar_sha256=CAPTURE["sidecar_sha256"], a0=A0_OK, host_env=ENV,
        bundle_path=str(p))
    assert r["status"] == "NO_VERDICT" and r["coverage"] == "refused"


def test_unreadable_bundle_is_local_to_its_row(tmp_path):
    denied = tmp_path / "denied"
    denied.write_text("{}")
    denied.chmod(0)
    try:
        if os.access(denied, os.R_OK):
            # Root can read mode 000. Opening a directory still fails with OSError.
            denied = tmp_path
        result = aud.observe_effect_input(CARRIER, TAP_ORACLE, bundle_path=str(denied))
        assert result["status"] == "NO_VERDICT" and result["coverage"] == "refused"
        assert "cannot read" in result["reason"]
        assert _observe(_bundle())["status"] == "MEASURED"
    finally:
        (tmp_path / "denied").chmod(0o600)


@pytest.mark.parametrize("field,value", [
    ("tap_commit", "c" * 40), ("surgepy_sha256", _h("another binary")),
    ("engine_version_string", "1.4.HEAD.58914e59c")])
def test_child_identity_must_match_a0_and_neutrality(field, value):
    bundle = _bundle()
    bundle["instances"]["0"]["2"]["build"][field] = value
    refused = _observe(bundle)
    assert refused["coverage"] == "refused" and field in refused["reason"]


@pytest.mark.parametrize("n", [2, 375])
def test_shifted_render_refused_even_with_correct_phase_counts(n):
    b = _bundle()
    b["instances"]["0"][str(n)]["wet_sha256"] = _h("one extra block")
    if n == 375:
        b["neutrality"].update({k: _h("one extra block") for k in ("tap_on_sha256", "tap_off_sha256", "patched_off_sha256", "unpatched_sha256")})
    r = _observe(b)
    assert r["status"] == "NO_VERDICT" and f"A0 wet_{n}" in r["reason"]


def test_tap_bundle_mode_requires_a_distinct_destination(tmp_path):
    alias = tmp_path / "alias"
    alias.symlink_to(aud.DEFAULT_OUT)
    for extra in ([], ["--out", str(alias)], ["--out", str(alias / "subdir")]):
        with pytest.raises(aud.AuditRefused, match="distinct --out"):
            aud.main(["run", "--tap-bundles", str(tmp_path), *extra])


def test_observe_refuses_a_bundle_given_twice(tmp_path):
    p = tmp_path / "b.json"
    p.write_text(json.dumps(_bundle()))
    r = aud.observe_effect_input(
        CARRIER, TAP_ORACLE, _bundle(), runner=FX, sidecar=SMALL_SC,
        sidecar_sha256=CAPTURE["sidecar_sha256"], a0=A0_OK, host_env=ENV,
        bundle_path=str(p))
    assert r["status"] == "NO_VERDICT" and "twice" in r["reason"]


def test_run_cli_accepts_a_tap_bundles_directory():
    import inspect
    src = inspect.getsource(aud.main)
    assert '"--tap-bundles"' in src
    assert "tap_bundle_path=" in inspect.getsource(aud.cmd_run)


# --- NC-C and escalation read leg E --------------------------------------
def test_nc_c_uses_a_resolved_leg_e_boundary_when_ab_is_unresolved():
    r = aud.nc_c_control("UNRESOLVED", None, 375, _c_sensitive(), _e(
        "MEASURED", "NONZERO", 375))
    assert r["status"] == "PASS"
    assert r["boundary_source"] == "leg E (#372 effect-input observation)"
    assert r["declared_preroll_blocks"] == 375 and r["wrong_boundary_verdicts"] == {"0": "FAIL"}
    # control: the wrong boundary PASSing the comparator is a FAIL
    r = aud.nc_c_control("UNRESOLVED", None, 375, _c_sensitive(wrong="PASS"),
                         _e("MEASURED", "NONZERO", 375))
    assert r["status"] == "FAIL" and r["wrong_boundary_verdicts"] == {"0": "PASS"}


@pytest.mark.parametrize("e", [
    None, _e("NO_VERDICT"), _e("NOT_RUN"), _e("BLOCKED"),
    _e("MEASURED", "NONZERO", 375, slots=("0", "4")),
])
def test_nc_c_stays_not_run_without_one_resolved_boundary(e):
    if e is not None and e["status"] == "MEASURED":   # disagreeing instances
        e["inference"]["per_instance"]["4"].update(
            boundary="ZERO_OUTPUT_ONLY", declared_preroll_blocks=0)
    r = aud.nc_c_control("UNRESOLVED", None, 375, _c_sensitive(), e)
    assert r["status"] == "NOT_RUN" and "boundary_source" not in r
    assert "leg E" in r["reason"]


def test_nc_c_keeps_the_ab_boundary_source_when_ab_resolved():
    r = aud.nc_c_control("RESOLVED", 0, 375, _c_sensitive(prod=0),
                         _e("MEASURED", "NONZERO", 375))
    assert r["boundary_source"] == "A0/A/A_early/B"
    assert r["declared_preroll_blocks"] == 0 and r["status"] == "FAIL"


def test_nc_c_is_not_applicable_for_an_insensitive_model_whatever_leg_e_says():
    base = chorus_baseline_metrics()
    r = aud.nc_c_control("UNRESOLVED", None, 375,
                         stub_c(base, base, 375, 0, sensitive=False),
                         _e("MEASURED", "NONZERO", 375))
    assert r["status"] == "NOT_RUN" and "insensitivity" in r["reason"]


def test_nc_c_never_passes_vacuously_without_a_wrong_boundary_leg():
    base = chorus_baseline_metrics()
    one = {"legs": {"375": {"silent_preroll_blocks": 375,
                            "metrics": base}}, "model_output_preroll_sensitive": True}
    assert aud.nc_c_control("UNRESOLVED", None, 375, one,
                            _e("MEASURED", "NONZERO", 375))["status"] == "FAIL"


def test_leg_e_boundary_needs_every_instance_resolved_to_one_value():
    assert aud.leg_e_boundary(_e("MEASURED", "NONZERO", 375)) == 375
    assert aud.leg_e_boundary(_e("MEASURED", "ZERO_OUTPUT_ONLY", 0)) == 0
    assert aud.leg_e_boundary(_e("NO_VERDICT")) is None
    assert aud.leg_e_boundary(None) is None
    two = _e("MEASURED", "NONZERO", 375, slots=("0", "4"))
    assert aud.leg_e_boundary(two) == 375
    two["inference"]["per_instance"]["4"].update(declared_preroll_blocks=0)
    assert aud.leg_e_boundary(two) is None
    part = _e("MEASURED", "NONZERO", 375, slots=("0", "4"))
    part["inference"]["per_instance"]["4"].update(
        status="NO_VERDICT", declared_preroll_blocks=None)
    assert aud.leg_e_boundary(part) is None


def test_leg_e_runner_verdict():
    assert aud.leg_e_runner_verdict(_e("MEASURED", "NONZERO", 375), 375)["status"] == "PASS"
    r = aud.leg_e_runner_verdict(_e("MEASURED", "NONZERO", 375), 0)
    assert (r["status"], r["declared_preroll_blocks"]) == ("FAIL", 375)
    assert aud.leg_e_runner_verdict(_e("NO_VERDICT"), 375)["status"] == "NO_VERDICT"
    assert aud.leg_e_runner_verdict(_e("NOT_RUN"), 375)["status"] == "NOT_RUN"
    assert aud.leg_e_runner_verdict(None, 375)["status"] == "NOT_RUN"


@pytest.mark.parametrize("runner", [0, 240])
def test_a_pass_moved_by_leg_e_is_routed_to_12_with_both_numbers(runner):
    c = stub_c(chorus_baseline_metrics(), failing_copy(chorus_baseline_metrics()),
               runner, 375)
    e = _e("MEASURED", "NONZERO", 375)
    esc = aud.escalation("NO_VERDICT", {"committed_verdict_class": "PASS"}, c,
                         None, aud.source_reconciliation(runner, 375), e=e, prod=runner)
    assert esc["route"].startswith("#12")
    assert esc["boundary_source"].startswith("leg E")
    assert esc["declared_preroll_blocks"] == 375 and esc["runner_preroll_blocks"] == runner
    assert esc["verdict_by_candidate_preroll"] == {str(runner): "PASS", "375": "FAIL"}
    assert esc["committed_verdict"] == "PASS"
    assert esc["correct_boundary_verdict"] == "FAIL"
    assert esc["committed_pass_moves"] is True
    assert "NOT replaced" in esc["reason"]


@pytest.mark.parametrize("prod", [240, 375, 0])
def test_escalation_keeps_both_readings_when_ab_and_leg_e_disagree(prod):
    base = chorus_baseline_metrics()
    c = stub_c(base, base, 240, 375)
    c["legs"]["0"] = {"metrics": base}
    c["legs"]["375"] = {"metrics": failing_copy(base)}
    esc = aud.escalation("PASS" if prod == 0 else "FAIL",
                         {"committed_verdict_class": "PASS"}, c, 0, None,
                         e=_e("MEASURED", "NONZERO", 375), prod=prod)
    assert esc["boundaries_disagree"] is True
    assert esc["ab_declared_preroll_blocks"] == 0
    assert esc["leg_e_declared_preroll_blocks"] == 375
    assert esc["verdict_by_candidate_preroll"]["0"] == "PASS"
    assert esc["verdict_by_candidate_preroll"]["375"] == "FAIL"
    assert esc["committed_pass_moves"] is True


@pytest.mark.parametrize("field", ["compiler", "python_version",
                                   "numpy_version"])
def test_writer_and_live_gate_refuse_missing_build_metadata(
        tmp_path, monkeypatch, field):
    import importlib
    writer = importlib.import_module("oracle.sxt372-effect-tap.build_identity")
    eng, bi, tap = _tap_checkout(tmp_path, monkeypatch)
    del tap[field]
    (eng / "BUILDINFO.json").write_text(json.dumps(bi))
    assert writer.main(["--engine-dir", str(eng), "--python", sys.executable,
                        "--check"]) == 2
    idn = aud.oracle_identity(str(eng))
    assert not idn["matches_manifest"]
    assert aud.tap_availability({"available": True, "identity": idn})["status"] \
        == "BLOCKED"


def test_leg_e_routes_nothing_when_the_runner_pre_roll_is_the_boundary():
    c = _c_sensitive(prod=375)
    assert aud.escalation("NO_VERDICT", {"committed_verdict_class": "PASS"}, c,
                          None, None, e=_e("MEASURED", "NONZERO", 375),
                          prod=375) is None
    assert aud.escalation("NO_VERDICT", {"committed_verdict_class": "PASS"}, c,
                          None, None, e=_e("NO_VERDICT"),
                          prod=375) is None
    assert aud.escalation("NO_VERDICT", {"committed_verdict_class": "PASS"}, c,
                          None, None, e=None, prod=375) is None


def test_leg_e_never_edits_the_ab_decision_or_row_verdict(monkeypatch):
    base = chorus_baseline_metrics()
    c = stub_c(base, failing_copy(base), 375, 0)     # C: 375 PASS, 0 FAIL
    monkeypatch.setattr(aud, "live_ab_factory", lambda *_a, **_k: {
        "source": "test",
        "A0_repeatability": A0_OK,
        "A": {"status": "MEASURED", "byte_identical": False},
        "A_early": {"status": "MEASURED", "byte_identical": False,
                    "dry_diagnostic_byte_identical": False},
        "B": {"status": "MEASURED", "byte_identical": True}})
    monkeypatch.setattr(aud, "host_environment", lambda: ENV)
    monkeypatch.setattr(aud, "live_settle_tracking", lambda *_a, **_k: {
        "status": "NOT_RUN", "reason": "not in this test"})
    counts = aud.expected_tap_blocks(_fixture(FX, DEXIE))

    sc_path = os.path.join(REPO, "reports", "sxt-023", "fixtures",
                           "dexie__seq-notes-coverage-v1.json")
    live_capture = {"carrier": "dexie", "sequence": "seq-notes-coverage-v1",
                    "sidecar_sha256": aud.sha256_file(sc_path)}

    def bundle(out_by_settle):
        b = _bundle(capture=live_capture)
        for n in (0, 2, 375):
            b["instances"]["0"][str(n)] = _obs(
                n, capture=dict(live_capture), n_audio=counts["audio_blocks"],
                n_tail=counts["tail_blocks"], processed=True,
                audio_out=out_by_settle[n])
        return b
    run = lambda b: aud.audit_row(   # noqa: E731
        FX, DEXIE, "/nonexistent", TAP_ORACLE, surgepy=object(),
        c_runner=lambda *_a, **_k: c, tap_bundle=b)
    # the effect advances in silence: leg E resolves the fixture settle
    adv = run(bundle({0: "a", 2: "b", 375: "c"}))
    assert adv["status"] == "NO_VERDICT" and adv["boundary"]["status"] == "UNRESOLVED"
    assert adv["A_early_settle_invariance"]["attribution"] == "CONFOUNDED_SYNTH_SIDE"
    assert adv["E_effect_input_observation"]["status"] == "MEASURED"
    assert adv["leg_e_runner_verdict"]["status"] == "PASS"
    assert adv["nc_c_control"]["status"] == "PASS"
    assert adv["nc_c_control"]["boundary_source"].startswith("leg E")
    assert adv["escalation"] is None and ", E" in adv["coverage"]
    # the effect does not advance: leg E resolves 0, the runner's 375 is
    # wrong, its (PASSing) leg FAILs the control and the row is routed
    still = run(bundle({0: "a", 2: "a", 375: "a"}))
    assert still["status"] == "NO_VERDICT"            # the A/B verdict is untouched
    assert still["leg_e_runner_verdict"]["status"] == "FAIL"
    assert still["nc_c_control"]["status"] == "FAIL"
    assert still["nc_c_control"]["wrong_boundary_verdicts"] == {"375": "PASS"}
    assert still["escalation"]["route"].startswith("#12")
    assert still["escalation"]["committed_pass_moves"] is True    # PASS -> FAIL at 0
    refused = run({})
    assert refused["E_effect_input_observation"]["coverage"] == "refused"
    assert refused["coverage"] == "A,B,C"
    # no bundle: leg E NOT_RUN, NC-C NOT_RUN, nothing routed (as before #444)
    rowN = run(None)
    assert rowN["E_effect_input_observation"]["status"] == "NOT_RUN"
    assert rowN["nc_c_control"]["status"] == "NOT_RUN"
    assert rowN["escalation"] is None and rowN["coverage"] == "A,B,C"


# --- the stated identity-gate extension for an effect-tap build ----------

def _git(cwd, *a):
    import subprocess
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
               GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
               GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
    p = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True,
                       text=True, env=env)
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


def _tap_checkout(tmp_path, monkeypatch, commits_on_top=1):
    """Build the real generator's edits on a synthetic pin with one submodule."""
    import importlib
    writer = importlib.import_module("oracle.sxt372-effect-tap.build_identity")
    gen = importlib.import_module("oracle.sxt372-effect-tap.apply_tap_patch")
    sub = tmp_path / "dependency"
    sub.mkdir()
    _git(sub, "init", "-q")
    _git(sub, "commit", "--allow-empty", "-m", "dependency")
    eng = tmp_path / "surge"
    eng.mkdir()
    _git(eng, "init", "-q", "-b", gen.BRANCH)
    _git(eng, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "libs/test")
    for rel in gen.EDITED_FILES:
        src = eng / rel
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_text("".join(anchor for path, anchor, _, _ in gen.EDITS if path == rel))
    _git(eng, "add", "-A")
    _git(eng, "commit", "-q", "-m", "pin")
    pin = _git(eng, "rev-parse", "HEAD")
    monkeypatch.setattr(aud, "ENGINE_PIN", pin)
    monkeypatch.setattr(writer, "PIN", pin)
    monkeypatch.setitem(writer.MANIFEST, "submodules", [
        {"path": "libs/test", "commit": _git(sub, "rev-parse", "HEAD")}])
    gen.apply_edits(eng)
    (eng / gen.HEADER_REL).write_text(gen.HEADER)
    _git(eng, "add", "-A")
    _git(eng, "commit", "-q", "-m", "tap")
    cfg = committed("oracle/sxt372-effect-tap/build.json")
    build_dir = eng / cfg["build_dir_rel"]
    so_dir = build_dir / "src/surge-python"
    so_dir.mkdir(parents=True)
    (so_dir / "surgepy.so").write_bytes(b"synthetic binary probe")
    (build_dir / "CMakeCache.txt").write_text(f"CMAKE_BUILD_TYPE:STRING=Release\nCMAKE_CXX_COMPILER:FILEPATH={sys.executable}\n")
    version = f"1.4.{gen.BRANCH}.{_git(eng, 'rev-parse', '--short', 'HEAD')}"
    monkeypatch.setattr(writer, "engine_version", lambda *_: (version, str(so_dir / "surgepy.so"), 48000, 32,
                                                             *aud.manifest_runtime().values()))
    assert writer.main(["--engine-dir", str(eng), "--python", sys.executable]) == 0
    bi = json.loads((eng / "BUILDINFO.json").read_bytes())
    if commits_on_top > 1:
        _git(eng, "commit", "--allow-empty", "-m", "extra")
    return eng, bi, bi["effect_tap"]


def _sha(b):
    import hashlib
    return hashlib.sha256(b).hexdigest()


def test_effect_tap_build_identity_is_rederived_live_and_accepted(
        tmp_path, monkeypatch):
    eng, bi, tap = _tap_checkout(tmp_path, monkeypatch)
    idn = aud.oracle_identity(str(eng))
    assert idn["kind"].startswith("effect-tap") and idn["mismatches"] == []
    assert idn["matches_manifest"] is True
    assert "installed_artifact_sha256" not in idn      # not a prebuilt install
    assert aud.tap_availability({"available": True, "identity": idn})["status"] \
        == "AVAILABLE"


@pytest.mark.parametrize("mutate,match", [
    (lambda eng, bi, tap: tap.update(parent_commit="0" * 40), "parent_commit"),
    (lambda eng, bi, tap: tap.update(tap_commit=bi["engine_commit"]), "tap_commit"),
    (lambda eng, bi, tap: tap.update(patch_sha256=_h("other patch")), "patch_sha256"),
    (lambda eng, bi, tap: tap.update(submodules_sha256=_h("x")), "submodule"),
    (lambda eng, bi, tap: tap.update(generator_sha256=_h("x")), "generator"),
    (lambda eng, bi, tap: tap.update(generator="../evil.py"), "generator"),
    (lambda eng, bi, tap: tap.update(header_sha256=_h("x")), "header"),
    (lambda eng, bi, tap: tap.pop("patch_sha256"), "patch_sha256"),
    (lambda eng, bi, tap: bi.update(engine_commit="0" * 40), "engine_commit"),
    (lambda eng, bi, tap: tap.update(tap_commit="1" * 40), "tap_commit"),
])
def test_effect_tap_identity_refuses_a_build_that_does_not_match_its_tree(
        tmp_path, monkeypatch, mutate, match):
    eng, bi, tap = _tap_checkout(tmp_path, monkeypatch)
    mutate(eng, bi, tap)
    (eng / "BUILDINFO.json").write_text(json.dumps(bi))
    idn = aud.oracle_identity(str(eng))
    assert not idn["matches_manifest"]
    assert any(match in m for m in idn["mismatches"]), idn["mismatches"]


def test_effect_tap_identity_refuses_a_tree_that_moved_after_the_build(
        tmp_path, monkeypatch):
    eng, bi, tap = _tap_checkout(tmp_path, monkeypatch)
    (eng / "src/common/SurgeSynthesizer.cpp").write_text("modified\n")              # modified tracked file
    idn = aud.oracle_identity(str(eng))
    assert not idn["matches_manifest"]
    assert any("modified tracked files" in m for m in idn["mismatches"])


@pytest.mark.parametrize("defect", ["source", "uninitialized", "wrong submodule"])
def test_writer_and_live_audit_refuse_unverified_source(tmp_path, monkeypatch, defect):
    import importlib
    writer = importlib.import_module("oracle.sxt372-effect-tap.build_identity")
    eng, bi, tap = _tap_checkout(tmp_path, monkeypatch)
    if defect == "source":
        path = "src/common/dsp/Effect.cpp"
        original = _git(eng, "show", f"HEAD^:{path}")
        (eng / path).write_text(original + "\n// a different edit\n")
        _git(eng, "add", path)
        _git(eng, "commit", "--amend", "--no-edit")
    elif defect == "uninitialized":
        _git(eng, "submodule", "deinit", "-f", "libs/test")
    else:
        _git(eng / "libs/test", "commit", "--allow-empty", "-m", "other")
    assert writer.main(["--engine-dir", str(eng), "--python", sys.executable]) == 2
    assert not aud.oracle_identity(str(eng))["matches_manifest"]


def test_engine_probe_accepts_native_diagnostics_beside_a_single_identity(monkeypatch):
    import importlib
    writer = importlib.import_module("oracle.sxt372-effect-tap.build_identity")
    expected = ["1.4.sxt372-effect-tap.1234567", "/build/surgepy.so", 48000.0, 32]
    marker = "SXT372_ID=" + json.dumps(expected)
    monkeypatch.setattr(writer, "run", lambda *args, **kw: "engine diagnostic\n" + marker + "\n")
    assert writer.engine_version("/build", sys.executable) == expected
    monkeypatch.setattr(writer, "run", lambda *args, **kw: marker + "\n" + marker)
    with pytest.raises(writer.Refuse, match="exactly one"):
        writer.engine_version("/build", sys.executable)


def test_buildinfo_check_preserves_historical_timestamp(tmp_path, monkeypatch):
    import importlib
    writer = importlib.import_module("oracle.sxt372-effect-tap.build_identity")
    eng, bi, tap = _tap_checkout(tmp_path, monkeypatch)
    tap["built"] = "2000-01-01T00:00:00Z"
    tap["note"] = "historical build"
    saved = json.dumps(bi)
    (eng / "BUILDINFO.json").write_text(saved)
    args = ["--engine-dir", str(eng), "--python", sys.executable, "--check"]
    assert writer.main(args) == 0
    assert (eng / "BUILDINFO.json").read_text() == saved
    (eng / tap["build_dir_rel"] / "src/surge-python/surgepy.so").write_bytes(b"changed binary")
    assert writer.main(args) == 2


def test_effect_tap_identity_refuses_more_than_one_commit_on_the_pin(
        tmp_path, monkeypatch):
    eng, bi, tap = _tap_checkout(tmp_path, monkeypatch, commits_on_top=2)
    idn = aud.oracle_identity(str(eng))
    assert not idn["matches_manifest"]
    assert any("commits on top of the pin" in m for m in idn["mismatches"])


def test_a_buildinfo_without_installed_sha_is_still_refused_as_a_prebuilt():
    # The extension is keyed on `effect_tap`; a plain BUILDINFO.json keeps
    # the #232 rule untouched (no .installed-sha256 -> refused).
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "BUILDINFO.json"), "w").write(json.dumps(
            {"engine_commit": committed("oracle/manifest.json")["engine"]["commit"],
             "platform": "linux-x86_64"}))
        idn = aud.oracle_identity(d)
    assert idn["kind"] == "prebuilt (#232)" and not idn["matches_manifest"]


def test_version_identity_for_a_tap_build_names_the_tap_commit():
    tap = {"tap_commit": "84cc3100bc52860504e9afcae9f0f505d4e1d183",
           "version_string": "1.4.sxt372-effect-tap.84cc310",
           "surgepy_sha256": _h("so")}
    idn = {"buildinfo": {"effect_tap": tap}}
    assert aud.version_identity_mismatches("1.4.sxt372-effect-tap.84cc310", idn,
                                           _h("so")) == []
    bad = aud.version_identity_mismatches("1.4.HEAD.58914e59c", idn, _h("so"))
    assert any("tap commit" in m for m in bad)             # names the pin, not the tap
    bad = aud.version_identity_mismatches("1.4.sxt372-effect-tap.84cc310", idn,
                                           _h("other so"))
    assert any("loaded surgepy sha256" in m for m in bad)
    assert aud.version_identity_mismatches("1.4.sxt372-effect-tap.84cc31", idn,
                                           _h("so"))      # too short to identify
    # vanilla builds keep the unchanged rule
    vanilla = {"buildinfo": {"engine_commit": "x"}}
    assert aud.version_identity_mismatches("1.4.HEAD.58914e59c", vanilla) == []
    assert aud.version_identity_mismatches("1.4.sxt028c-tap.dae1aee0", vanilla)


def test_oracle_status_probe_reports_the_loaded_module_identity():
    import inspect
    src = inspect.getsource(aud.oracle_status)
    assert "version_identity_mismatches(" in src
    assert "surgepy_module_sha256" in src
    assert "ENGINE_PIN[:9] not in" not in src      # moved into the named rule


# --- the capture tool: tap stream -> audited records ---------------------
CAPTURE_TOOL = os.path.join(REPO, "oracle", "sxt372-effect-tap",
                            "capture_effect_tap.py")
sys.path.insert(0, os.path.dirname(CAPTURE_TOOL))
import capture_effect_tap as cap  # noqa: E402
import struct  # noqa: E402


def _stream(recs, path):
    """recs: [(block, slot, type, processed, in_bytes, out_bytes)]"""
    out = bytearray()
    for block, slot, typ, processed, ib, ob in recs:
        out += cap.RECORD_HEAD.pack(cap.MAGIC, 1,
                                    cap.RECORD_HEAD.size + len(ib) + len(ob),
                                    block, slot, typ, 1 if processed else 0, 32, 0)
        out += ib + ob
    open(path, "wb").write(bytes(out))
    return str(path)


def _block_bytes(seed):
    import hashlib
    # 2 x 32 little-endian float32: L block then R block, from a byte pattern
    return b"".join(struct.pack("<f", float((seed * (j + 3)) % 7) - 3.0)
                    for j in range(64))


def test_capture_parses_the_tap_record_layout_and_hashes_channel_major(
        tmp_path):
    sil = bytes(64 * 4)
    a = _block_bytes(1)
    p = _stream([(0, 0, 1, True, sil, sil), (1, 0, 1, False, sil, sil),
                 (2, 0, 1, True, a, sil)], tmp_path / "effect_tap.bin")
    got = cap.parse_tap_stream(p)
    assert [r[0] for r in got[0]] == [0, 1, 2]
    assert got[0][0][2:] == (True, aud.TAP_SILENT_BLOCK_SHA256,
                             aud.TAP_SILENT_BLOCK_SHA256)
    assert got[0][1][2] is False
    assert got[0][2][3] == _sha(a) and got[0][2][4] == aud.TAP_SILENT_BLOCK_SHA256
    # the layout the generator documents is the one parsed here
    import subprocess
    layout = json.loads(subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(CAPTURE_TOOL),
                                      "apply_tap_patch.py"), "--print-record-layout"],
        capture_output=True, text=True, check=True).stdout)
    assert layout["record_bytes"] == cap.RECORD_HEAD.size + 4 * layout["frames"] * 4
    assert layout["frames"] == aud.BLOCK == 32


@pytest.mark.parametrize("damage", ["truncate", "magic", "version", "frames",
                                    "process"])
def test_capture_refuses_a_damaged_tap_stream(tmp_path, damage):
    sil = bytes(64 * 4)
    p = _stream([(0, 0, 1, True, sil, sil)], tmp_path / "t.bin")
    data = bytearray(open(p, "rb").read())
    if damage == "truncate":
        data = data[:-8]
    elif damage == "magic":
        data[0:4] = b"\x00\x00\x00\x00"
    elif damage == "version":
        data[4:6] = b"\x02\x00"
    elif damage == "process":
        data[20] = 2          # the B `processed` byte of the record header
    else:
        struct.pack_into("<I", data, 24, 16)
    open(p, "wb").write(bytes(data))
    with pytest.raises(Exception, match="records|record"):
        cap.parse_tap_stream(p)


def test_capture_labels_phases_and_refuses_a_gap(tmp_path):
    sil = bytes(64 * 4)
    recs = [(b, 0, 1, True, sil, sil) for b in range(2 + 3 + 2)]
    got = cap.parse_tap_stream(_stream(recs, tmp_path / "t.bin"))
    blocks = cap.label_records(got[0], 2, 3, 2)
    assert [b["phase"] for b in blocks] == ["settle", "settle",
                                            "audio", "audio", "audio", "tail", "tail"]
    assert all(b["block"] == i for i, b in enumerate(blocks))
    assert all(b["in_silent"] for b in blocks) and all(b["processed"] for b in blocks)
    # every record validates against the audit with the derived expectation
    exp = dict(EXP, settle_blocks=2, audio_blocks=3, tail_blocks=2)
    rec = {"schema": aud.TAP_SCHEMA, "init_block": 0, "settle_blocks": 2, "wet_sha256": _h("1"),
           "build": dict(BUILD, sample_rate=48000,
                                                    tap_enabled=True),
           "environment": dict(ENV), "capture": dict(CAPTURE),
           "instance": {"slot": 0, "scene": "A", "chain_position": 0,
                        "effect_type": "delay", "channels": 2},
           "blocks": blocks}
    aud.validate_tap_observation(rec, exp, TAP)
    gap = recs[:3] + recs[4:]                       # block 3 never recorded
    with pytest.raises(Exception, match="one per engine block"):
        cap.label_records(cap.parse_tap_stream(_stream(gap, tmp_path / "g.bin"))[0],
                          2, 3, 2)
    with pytest.raises(Exception, match="one per engine block"):
        cap.label_records(got[0], 2, 4, 2)          # wrong audio count
    d = cap.window_digest(blocks)
    assert d["audio"]["blocks"] == 3 and d["settle"]["processed_blocks"] == 2
    assert sum(v["blocks"] for v in d.values()) == 7


def test_capture_settles_are_zero_early_and_fixture():
    assert cap.SETTLES == (0,) + aud.E_REQUIRED_SETTLES == (0, 2, 375)
    assert cap.EFFECT_TYPE_CONSTS["chorus"] == "fxt_chorus4"
    assert set(cap.EFFECT_TYPE_CONSTS) == {
        "delay", "eq", "chorus", "reverb2", "phaser", "distortion"}


@pytest.mark.parametrize("settle", [0, 2, 375])
def test_first_audio_block_is_at_the_fixture_event_position(settle):
    recs = [(i, 1, True, SIL, SIL) for i in range(settle + 4)]
    blocks = cap.label_records(recs, settle, 2, 2)
    assert blocks[0]["phase"] == ("settle" if settle else "audio")
    assert next(b["block"] for b in blocks if b["phase"] == "audio") == settle
    with pytest.raises(cap.Refuse):
        cap.label_records(recs + [recs[-1]], settle, 2, 2)


def test_explicit_unpatched_source_requires_the_public_pin(tmp_path):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "--allow-empty", "-m", "different engine")
    with pytest.raises(cap.Refuse, match="pin/clean-tree verification"):
        cap.vanilla_dir(str(tmp_path))


def test_render_checks_the_assigned_binary_for_both_roles():
    vanilla_sha = _h("vanilla")
    vanilla = {"engine_version": "1.4.HEAD." + aud.ENGINE_PIN[:9], "surgepy_sha256": vanilla_sha}
    tapped = {"engine_version": TAP["version_string"], "surgepy_sha256": TAP["surgepy_sha256"]}
    cap.verify_render_identity(tapped, TAP)
    cap.verify_render_identity(vanilla, TAP, vanilla_sha)
    for child, expected in [(vanilla, None), (tapped, vanilla_sha),
                            (dict(tapped, surgepy_sha256=vanilla_sha), None),
                            (dict(vanilla, surgepy_sha256=TAP["surgepy_sha256"]), vanilla_sha)]:
        with pytest.raises(cap.Refuse, match="assigned build"):
            cap.verify_render_identity(child, TAP, expected)


def test_inventory_rows_are_the_fifteen_leg_e_rows():
    rows = cap.inventory_rows()
    assert len(rows) == 15
    assert {r[0] for r in rows} == {"run_fx_model.py", "run_chorus_model.py",
                                    "run_reverb2_model.py"}
    metallic = [c for r, c, _s, _p in rows if c["slug"] == "metallic"][0]
    assert [i["slot"] for i in aud.expected_tap_instances(
        "run_fx_model.py", metallic, _fixture("run_fx_model.py", metallic))] == [0, 4]


def test_committed_generator_is_the_evidence_build_generator():
    import subprocess
    cfg = committed("oracle/sxt372-effect-tap/build.json")
    header = subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(CAPTURE_TOOL),
                                      "apply_tap_patch.py"), "--print-header-sha256"],
        capture_output=True, text=True, check=True).stdout.strip()
    ident = cfg["evidence_build_identity"]
    assert header == ident["header_sha256"]
    # the generator's own bytes are the evidence build's generator (a live
    # pin in docs/byte-frozen-sources.json: the audit's identity gate
    # compares this digest with the external build's BUILDINFO.json)
    generator = os.path.join(os.path.dirname(CAPTURE_TOOL), "apply_tap_patch.py")
    assert aud.sha256_file(generator) == ident["generator_sha256"]
    assert cfg["header_rel"] == "src/common/sxt372_effect_tap.h"
    assert cfg["tap_env_var"] == cap.TAP_ENV and cfg["branch"] == "sxt372-effect-tap"
    assert aud._is_sha(ident["patch_sha256"]) and aud._is_git_sha(ident["tap_commit"])
    assert cfg["buildinfo_kind"] == "effect-tap"


# --- replay acceptance: completeness, neutrality, controls, binding -------
@pytest.mark.parametrize("source", ["original", "recapture"])
@pytest.mark.parametrize("bad_digest", [None, "a" * 63, "z" * 64, 0])
def test_summary_comparison_refuses_invalid_neutrality(tmp_path, source, bad_digest):
    import importlib
    compare = importlib.import_module(
        "reports.SXT-372.artifacts.fixture-v3-recapture.compare_with_original")
    group = "fixture-v3" if source == "original" else "fixture-v3-recapture"
    capture = committed(f"reports/SXT-372/artifacts/{group}/capture-run.json")
    row = capture["rows"][0]
    if bad_digest is None:
        row["neutrality"].clear()
    else:
        row["neutrality"]["unpatched_sha256"] = bad_digest
    modified = tmp_path / "capture.json"
    modified.write_text(json.dumps(capture))
    out = tmp_path / "comparison.json"
    with pytest.raises(SystemExit, match=f"{source}.*{row['carrier']}.*sha256"):
        compare.main([f"--{source}-capture", str(modified), "--out", str(out)])
    assert not out.exists()


def _summary_inputs(source):
    """(comparator module, one side's audit option, its committed rows)."""
    import importlib
    compare = importlib.import_module(
        "reports.SXT-372.artifacts.fixture-v3-recapture.compare_with_original")
    if source == "original":
        return compare, "--original-audit", committed(
            "reports/SXT-372/artifacts/fixture-v3/audit.json")
    return compare, "--recapture-replay", committed(
        "reports/SXT-372/artifacts/fixture-v3-recapture/replay/fx.json")


def _summary_replay_paths(compare, fx):
    return [str(fx), *(os.path.join(compare.RECAPTURE, "replay", f"{leaf}.json")
                       for leaf in ("chorus", "reverb2"))]


@pytest.mark.parametrize("source", ["original", "recapture"])
@pytest.mark.parametrize("binding", ["other_capture", "missing"])
def test_summary_comparison_refuses_unbound_audit_row(tmp_path, source, binding):
    compare, option, audit = _summary_inputs(source)
    # dexie is an fx row, so both sides' loaded documents hold it
    index, row = next((i, r) for i, r in enumerate(audit["rows"])
                      if r["carrier"].startswith("dexie"))
    observation = row["E_effect_input_observation"]
    if binding == "missing":
        del observation["bundle_sha256"]
    else:
        # the same case measured on the other capture: the real row
        _, _, other = _summary_inputs(
            "recapture" if source == "original" else "original")
        def key(r):  # the two audit writers spell ``runner`` differently
            return compare.row_key(r["runner"], r["carrier"], r["sequence"])

        match = next(r for r in other["rows"] if key(r) == key(row))
        audit["rows"][index] = match
    modified = tmp_path / "audit.json"
    modified.write_text(json.dumps(audit))
    paths = _summary_replay_paths(compare, modified) if source == "recapture" else [str(modified)]
    out = tmp_path / "comparison.json"
    with pytest.raises(SystemExit, match=f"{source} .*{row['carrier']}.*bundle"):
        compare.main([option, *paths, "--out", str(out)])
    assert not out.exists()


@pytest.mark.parametrize("source", ["original", "recapture"])
@pytest.mark.parametrize("order", ["before", "after"])
def test_summary_comparison_refuses_duplicate_audit_row(tmp_path, source, order):
    compare, option, audit = _summary_inputs(source)
    _, _, other = _summary_inputs(
        "recapture" if source == "original" else "original")
    index, row = next((i, r) for i, r in enumerate(audit["rows"])
                      if r["carrier"].startswith("dexie"))
    # the other capture's dexie row: a last-wins index hides it when it
    # comes first, so the bundle binding never sees it
    extra = next(r for r in other["rows"]
                 if r["carrier"] == row["carrier"]
                 and r["sequence"] == row["sequence"]
                 and compare.leaf_file(r["runner"])
                 == compare.leaf_file(row["runner"]))
    audit["rows"].insert(index + (order == "after"), extra)
    modified = tmp_path / "audit.json"
    modified.write_text(json.dumps(audit))
    paths = _summary_replay_paths(compare, modified) if source == "recapture" else [str(modified)]
    out = tmp_path / "comparison.json"
    with pytest.raises(SystemExit,
                       match=f"duplicate {source} audit row.*{row['carrier']}"):
        compare.main([option, *paths, "--out", str(out)])
    assert not out.exists()


@pytest.mark.parametrize("decision", ["runner_boundary_verdict",
                                      "leg_e_runner_verdict"])
def test_summary_comparison_reports_each_runner_decision(tmp_path, decision):
    compare, option, audit = _summary_inputs("original")
    audit["rows"][0][decision]["status"] = "FAIL"
    modified = tmp_path / "audit.json"
    modified.write_text(json.dumps(audit))
    out = tmp_path / "comparison.json"
    assert compare.main([option, str(modified), "--out", str(out)]) == 0
    summary = json.loads(out.read_text())["summary"]["audit"]
    total = summary["rows_compared"]
    assert summary["statuses_same"] == {
        k: total - (k == decision) for k in compare.STATUSES}
    assert summary["all_compared_fields_same"] == total - 1


@pytest.mark.parametrize("source", ["original", "recapture"])
@pytest.mark.parametrize("decision", ["boundary", "runner_boundary_verdict",
                                      "leg_e_runner_verdict", "nc_c_control"])
def test_summary_comparison_refuses_missing_decision_status(tmp_path, source, decision):
    compare, option, audit = _summary_inputs(source)
    row = next(r for r in audit["rows"] if r["carrier"] == "dexie")
    del row[decision]["status"]
    modified = tmp_path / "audit.json"
    modified.write_text(json.dumps(audit))
    paths = _summary_replay_paths(compare, modified) if source == "recapture" else [str(modified)]
    out = tmp_path / "comparison.json"
    with pytest.raises(SystemExit, match=rf"{source}.*dexie.*{decision}\.status"):
        compare.main([option, *paths, "--out", str(out)])
    assert not out.exists()


def _ab_key(source, leg):
    compare, _, _ = _summary_inputs(source)
    return compare.AB_KEYS["focused" if source == "original" else "cli"][leg]


_LEG_E = ("E_effect_input_observation", "inference", "per_instance")
_LEG_C = ("C_model_boundary_vs_engine",)
# (path to the record, field) of every audit value an agreement count reads;
# "A"/"A0" stand for the leg's key, which the two audit writers spell apart
_COUNTED_AUDIT_FIELDS = [
    (_LEG_E + ("0",), "status"), (_LEG_E + ("0",), "reason"),
    (_LEG_E[:2], "per_instance"),
    (_LEG_C, "comparator_verdict_by_preroll"),
    (_LEG_C + ("comparator_verdict_by_preroll",), "0"),
    (_LEG_C + ("comparator_verdict_by_preroll",), "375"),
    (_LEG_C, "model_output_preroll_sensitive"),
    ((), "escalation"),
    (("A",), "status"), (("A",), "byte_identical"),
    (("A0",), "all_buses_repeatable"),
    (("baseline",), "status"), (("baseline",), "committed_verdict_class"),
]


@pytest.mark.parametrize("sides", [("original",), ("recapture",),
                                   ("original", "recapture")])
@pytest.mark.parametrize(("path", "field"), _COUNTED_AUDIT_FIELDS)
def test_summary_comparison_refuses_missing_audit_result(tmp_path, sides,
                                                         path, field):
    args = []
    for source in sides:
        compare, option, audit = _summary_inputs(source)
        record = next(r for r in audit["rows"] if r["carrier"] == "dexie")
        for key in path:
            record = record[_ab_key(source, key) if key in ("A", "A0") else key]
        del record[field]
        modified = tmp_path / f"{source}.json"
        modified.write_text(json.dumps(audit))
        args += [option, *(_summary_replay_paths(compare, modified)
                           if source == "recapture" else [str(modified)])]
    out = tmp_path / "comparison.json"
    with pytest.raises(SystemExit, match=rf"{sides[0]} .*dexie.*{field}"):
        compare.main([*args, "--out", str(out)])
    assert not out.exists()


@pytest.mark.parametrize("source", ["original", "recapture"])
@pytest.mark.parametrize(("path", "field"), [
    ((), "bundle_sha256"), (("capture",), "sidecar_sha256"),
    (("neutrality", "diagnostics"), "fixture_schedule"),
    (("instances", "0"), "effect_type"),
    (("instances", "0", "window_digests"), "2"),
])
def test_summary_comparison_refuses_missing_capture_field(tmp_path, source,
                                                          path, field):
    compare, _, _ = _summary_inputs(source)
    group = "fixture-v3" if source == "original" else "fixture-v3-recapture"
    capture = committed(f"reports/SXT-372/artifacts/{group}/capture-run.json")
    record = next(r for r in capture["rows"] if r["carrier"] == "dexie")
    for key in path:
        record = record[key]
    del record[field]
    modified = tmp_path / "capture.json"
    modified.write_text(json.dumps(capture))
    out = tmp_path / "comparison.json"
    with pytest.raises(SystemExit, match=rf"{source}.*dexie.*{field}"):
        compare.main([f"--{source}-capture", str(modified), "--out", str(out)])
    assert not out.exists()


@pytest.mark.parametrize("source", ["original", "recapture"])
@pytest.mark.parametrize(("settle", "phase", "field", "value"), [
    ("2", "settle", "input_sha256", "missing"),
    ("0", "audio", "output_sha256", "missing"),
    ("375", "tail", "input_sha256", "g" * 64),
    ("375", "tail", "output_sha256", None),
    ("0", "settle", "input_sha256", "missing"),
    ("0", "settle", "output_sha256", "a" * 64),
])
def test_summary_comparison_refuses_invalid_window_digest(tmp_path, source, settle,
                                                          phase, field, value):
    compare, _, _ = _summary_inputs(source)
    group = "fixture-v3" if source == "original" else "fixture-v3-recapture"
    capture = committed(f"reports/SXT-372/artifacts/{group}/capture-run.json")
    row = next(r for r in capture["rows"] if r["carrier"] == "dexie")
    window = row["instances"]["0"]["window_digests"][settle][phase]
    if value == "missing":
        del window[field]
    else:
        window[field] = value
    modified = tmp_path / "capture.json"
    modified.write_text(json.dumps(capture))
    out = tmp_path / "comparison.json"
    with pytest.raises(SystemExit, match=rf"{source}.*dexie.*{phase}.*{field}"):
        compare.main([f"--{source}-capture", str(modified), "--out", str(out)])
    assert not out.exists()


@pytest.mark.parametrize("historical_first", [False, True])
def test_summary_comparison_hashes_the_replay_bytes_it_parses(tmp_path, monkeypatch,
                                                       historical_first):
    compare, _, _ = _summary_inputs("recapture")
    valid = Path(compare.RECAPTURE, "replay", "fx.json").read_bytes()
    historical = Path(compare.ORIGINAL_AUDIT).with_name("dexie-full-audit.json").read_bytes()
    first, second = (historical, valid) if historical_first else (valid, historical)
    replay, replacement = tmp_path / "fx.json", tmp_path / "replacement.json"
    replay.write_bytes(first)
    replacement.write_bytes(second)
    reads = 0

    def open_then_replace(path, *args, **kwargs):
        nonlocal reads
        stream = open(path, *args, **kwargs)
        if os.fspath(path) == str(replay):
            reads += 1
            if reads == 1:
                replacement.replace(replay)
        return stream

    monkeypatch.setattr(compare, "open", open_then_replace, raising=False)
    out = tmp_path / "comparison.json"
    args = ["--recapture-replay", *_summary_replay_paths(compare, replay),
            "--out", str(out)]
    if historical_first:
        with pytest.raises(SystemExit, match="recapture .*dexie.*bundle_sha256"):
            compare.main(args)
        assert not out.exists()
    else:
        assert compare.main(args) == 0
        doc = json.loads(out.read_text())
        assert doc["inputs_sha256"][os.path.relpath(replay, compare.REPORT)] == (
            hashlib.sha256(valid).hexdigest())
        assert doc["summary"]["audit"]["all_compared_fields_same"] == 15
        assert doc["summary"]["capture"]["observations_same"] == 48
    assert reads == 1


@pytest.mark.parametrize("missing", ["0", "375"])
def test_incomplete_undeclared_capture_is_refused(missing):
    b = _bundle()
    del b["instances"]["0"][missing]
    r = _observe(b)
    assert r["status"] == "NO_VERDICT" and "incomplete" in r["reason"]
    assert not r.get("validated_observations")


def test_explicitly_partial_capture_is_read_but_not_pilot_accepted(monkeypatch):
    b = _bundle(settles=[2, 375])
    del b["instances"]["0"]["0"]
    r = _observe(b)
    assert r["validated_observations"] == 2
    monkeypatch.setattr(cap, "tap_identity", lambda _o: TAP)
    monkeypatch.setattr(cap, "selected_rows",
                        lambda _s: [(FX, CARRIER, SMALL_SC, "unused")])
    monkeypatch.setattr(aud, "expected_tap_instances", lambda *_: [{"slot": 0}])
    args = argparse.Namespace(carrier=None, out="unused")
    for count, repeatable, code in ((2, True, 2), (3, True, 0), (3, False, 2)):
        ab = {"A0_repeatability": dict(A0_OK, all_buses_repeatable=repeatable)}
        monkeypatch.setattr(cap, "check_row", lambda *_: (ab, {
            "status": "MEASURED", "validated_observations": count}))
        assert cap.cmd_check(args, {}) == code


def test_another_host_is_refused_even_when_the_input_differs_first():
    b = _bundle()
    b["instances"]["0"]["0"] = _obs(0, audio_in="other")
    b["instances"]["0"]["375"]["environment"] = dict(ENV, platform="elsewhere")
    r = _observe(b)
    assert r["coverage"] == "refused" and "environment" in r["reason"]


def test_two_internally_equal_neutrality_pairs_that_differ_are_blocked():
    b = _bundle()
    b["neutrality"].update(patched_off_sha256=_h("2"), unpatched_sha256=_h("2"))
    r = _observe(b)
    assert r["status"] == "BLOCKED" and "tap-on differs from unpatched" in r["reason"]


@pytest.mark.parametrize("field", ["python", "numpy"])
def test_capture_from_an_unpinned_runtime_is_refused(field):
    b = _bundle()
    env = dict(ENV, **{field: "0.0.0"})
    for record in [b["neutrality"], *b["instances"]["0"].values()]:
        record["environment"] = env
    r = _observe(b)
    assert r["status"] == "NO_VERDICT" and "runtime" in r["reason"]


@pytest.mark.parametrize("field,value", [
    ("id", "seq-poly-8-v1"), ("sha256", "0" * 64)])
def test_sidecar_sequence_must_match_the_loaded_sequence(field, value):
    sidecar = dict(SMALL_SC, sequence=dict(SMALL_SC["sequence"], **{field: value}))
    r = _observe(_bundle(), sidecar=sidecar)
    assert r["status"] == "NO_VERDICT" and "sequence" in r["reason"]
    with pytest.raises(cap.Refuse, match="sequence"):
        cap.capture_row(FX, CARRIER, sidecar, "unused", {}, "unused", "unused",
                        {}, ENV, {})


@pytest.mark.parametrize("ab,e", [(0, 375), (375, 0)])
def test_nc_c_does_not_pass_when_ab_and_leg_e_disagree(ab, e):
    # 0 PASSes and 375 FAILs the comparator: only one designation can hold
    base = chorus_baseline_metrics()
    c = stub_c(base, failing_copy(base), 0, 375)
    r = aud.nc_c_control("RESOLVED", ab, 375, c, _e(
        "MEASURED", "NONZERO" if e else "ZERO_OUTPUT_ONLY", e))
    assert r["status"] == "FAIL"
    assert r["declared_preroll_blocks"] == ab
    assert r["leg_e_control"]["declared_preroll_blocks"] == e
    assert {r["leg_e_control"]["status"], "FAIL" if ab else "PASS"} >= {"PASS", "FAIL"}
    assert r["boundary_disagreement"] == {"ab_preroll_blocks": ab,
                                          "leg_e_preroll_blocks": e}


# --- #908 store replay: the script fails on incomplete audit coverage ---------
RESTORABLE = "reports/SXT-372/artifacts/fixture-v3-restorable"


def _replay_coverage(tmp_path, mutate=None):
    import importlib
    check = importlib.import_module(
        "reports.SXT-372.artifacts.fixture-v3-restorable.check_replay_coverage")
    paths = []
    for leaf in ("fx", "chorus", "reverb2"):
        doc = committed(f"{RESTORABLE}/replay/{leaf}.json")
        if mutate is not None and leaf == "fx":
            mutate(doc["rows"])
        paths.append(tmp_path / f"{leaf}.json")
        paths[-1].write_text(json.dumps(doc))
    return check.main(["--capture", os.path.join(REPO, RESTORABLE, "capture-run.json"),
                       "--replay", *map(str, paths)])


def test_replay_coverage_accepts_fully_observed_no_verdict_rows(tmp_path, capsys):
    assert _replay_coverage(tmp_path) == 0
    assert ("rows 15/15, instances 16/16, observations 48/48"
            in capsys.readouterr().out)


def _metallic(rows):
    return next(i for i, r in enumerate(rows) if r.get("carrier") == "metallic")


def _refuse_row(rows):
    # the shape cmd_run records when an AuditRefused escapes a row: no runner
    i = _metallic(rows)
    rows[i] = {"leaf": rows[i]["leaf"], "carrier": "metallic",
               "sequence": rows[i]["sequence"], "status": "NO_VERDICT", "coverage": "refused",
               "reason": "injected comparator refusal"}


def _drop_instance(rows):
    leg_e = rows[_metallic(rows)]["E_effect_input_observation"]
    del leg_e["inference"]["per_instance"]["4"]


def _drop_observation(rows):
    rows[_metallic(rows)]["E_effect_input_observation"]["validated_observations"] -= 1


@pytest.mark.parametrize("mutate,named,totals", [
    (_refuse_row, "injected comparator refusal",
     "rows 14/15, instances 14/16, observations 42/48"),
    (_drop_instance, "instance(s) ['4']",
     "rows 14/15, instances 15/16, observations 48/48"),
    (_drop_observation, "5 of 6 observations",
     "rows 14/15, instances 16/16, observations 47/48"),
])
def test_replay_coverage_refuses_a_missing_case(tmp_path, capsys, mutate, named,
                                                totals):
    assert _replay_coverage(tmp_path, mutate) == 1
    got = capsys.readouterr()
    assert "fx|metallic|seq-notes-coverage-v1" in got.err and named in got.err
    assert totals in got.out
