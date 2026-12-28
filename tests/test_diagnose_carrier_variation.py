"""#382: unit tests for tools/diagnose_carrier_variation.py.

PINS: variant isolation (each variant starts from the original and changes
only its declared factor), read-back accounting, control routing
(stable original dry bus / failed positive control / always-stable classifier
vs Lap Harp -> NO_VERDICT or FAIL; missing oracle -> BLOCKED), and that a
missing observation can never become PASS.

DOES NOT: run the oracle or establish the diagnostic result.  That result is
NOT_RUN / BLOCKED until a batch run returns shard files; synthetic inputs
here establish classifier behaviour only.
"""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "dcv", os.path.join(REPO, "tools", "diagnose_carrier_variation.py"))
dcv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dcv)

SEQS = dcv.SEQUENCES


def audio(i):
    return np.array([[i, 0.25], [0.5, -i]], dtype="<f4")


def digest(i):
    return hashlib.sha256(audio(i).tobytes()).hexdigest()


def bus(n):
    hs = [digest(i % n) for i in range(dcv.REPS)]
    return dict(dcv.bus_summary(hs), hashes_in_order=hs)


def gate(n):
    hashes = [digest(i % n) for i in range(dcv.GATE_REPS)]
    return {"hashes": hashes, "bit_identical": len(set(hashes)) == 1}


def entry(dry_n, wet_n=2, effective=True, dep=(), original=False):
    before = {"a": 1.0, "b": 2.0}
    after = {"a": 0.0 if effective and not original else 1.0, "b": 2.0}
    for d in dep:
        before[d], after[d] = 0.0, 1.0
    declared = {} if original else {"a": {"before": 1.0, "after": after["a"]}}
    return {"status": "PASS", "dry": bus(dry_n), "wet": bus(wet_n),
            "gate_3x": {"dry": gate(dry_n), "wet": gate(wet_n)},
            "readback": {"declared": declared, "applied": not original,
                         "candidates_before": before, "candidates_after": after}}


def positive_rows():
    rows = []
    for slug in dcv.POSITIVE_CONTROLS:
        seq = dcv.POSITIVE_CONTROL_SEQ
        sidecar = Path(REPO, "reports/SXT-028c/fixtures", f"{slug}__{seq}.json")
        expected = json.loads(sidecar.read_text())["wet"]["sha256"]
        rows.append({"slug": slug, "sequence": seq, "gate_3x": "PASS",
                     "committed_wet_sha256": expected, "rederived_wet_sha256": expected,
                     "byte_identical": True})
    return rows


def good_shards(base, stable_factor=None):
    s = {"positive_control": positive_rows(),
         "flake_control": {q: dict(entry(1), sequence=q) for q in SEQS},
         "variants": {"original": {q: entry(5, original=True) for q in SEQS}}}
    for sh in dcv.plan()["shards"]:
        if "original_wet_dir" not in sh:
            continue
        refs = []
        for name in dcv.wet_filenames():
            i = (int(name.split("-")[1][:2]) - 1) % 2
            rel = Path(sh["original_wet_dir"], name)
            dest = base / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(audio(i).tobytes())
            refs.append({"path": str(rel), "sha256": digest(i), "frames": 2})
        s["variants"]["original"][sh["sequence"]]["original_wet_references"] = refs
    for v in dcv.build_variants()[1:]:
        n = 1 if v["id"] == stable_factor else 4
        s["variants"][v["id"]] = {q: entry(n) for q in SEQS}
    return s


# ---- isolation ----------------------------------------------------------

def test_matrix_is_one_factor_from_original():
    vs = dcv.build_variants()
    assert dcv.validate_matrix(vs) == []
    assert vs[0]["id"] == "original" and vs[0]["factors"] == []
    assert all(v["start_from"] == "original" and len(v["factors"]) == 1
               for v in vs[1:])
    kinds = {f["kind"] for f in dcv.FACTORS}
    assert kinds == {"osc_type", "unison", "noise_level", "noise_colour",
                     "drift", "lfo_random"}


def test_accumulated_or_two_factor_variant_is_rejected():
    vs = dcv.build_variants()
    bad = copy.deepcopy(vs)
    bad[3]["factors"].append(vs[4]["factors"][0])
    assert any("exactly 1" in m for m in dcv.validate_matrix(bad))
    chained = copy.deepcopy(vs)
    chained[2]["start_from"] = chained[1]["id"]
    assert any("does not start from the original" in m
               for m in dcv.validate_matrix(chained))
    assert dcv.validate_matrix(vs[1:]) != []  # original must be first


def test_plan_freezes_reps_jobs_and_covers_both_sequences():
    p = dcv.plan()
    assert p["reps_per_bus"] == 20 and p["gate_reps"] == 3
    ids = [s["job_id"] for s in p["shards"]]
    assert len(set(ids)) == len(ids)
    for v in p["variants"]:
        for q in SEQS:
            assert f"novuo:{v['id']}:{q}" in ids
    assert "positive-controls" in ids
    assert all(s["output"].startswith("reports/sxt-012/diagnostics/novuo/")
               for s in p["shards"])
    assert p["status"] == "NOT_RUN"


class FakeSurge:
    """Binding stand-in: params on a dict; optional loader side-effect."""

    def __init__(self, dependent=False, ineffective=False, exposed=True):
        self.vals = {}
        self.dependent, self.ineffective, self.exposed = \
            dependent, ineffective, exposed
        scene = []
        for sc in range(2):
            oscs = [{"type": ("t", sc, o), "drift": ("d", sc, o),
                     "p": [("p", sc, o, i) for i in range(12)]}
                    for o in range(3)]
            scene.append({"osc": oscs, "level_noise": ("n", sc),
                          "noise_colour": ("nc", sc),
                          "lfo": [{"shape": ("lfo", sc, i)} for i in range(6)]})
        self.patch = {"scene": scene}
        for h in self._all(self.patch):
            self.vals[h] = 5.0

    def _all(self, o):
        if isinstance(o, tuple):
            yield o
        elif isinstance(o, dict):
            for v in o.values():
                yield from self._all(v)
        elif isinstance(o, list):
            for v in o:
                yield from self._all(v)

    def getPatch(self):
        if not self.exposed:
            return {"scene": [{"osc": [{} for _ in range(3)]} for _ in range(2)]}
        return self.patch

    def getParamVal(self, h):
        return self.vals[h]

    def setParamVal(self, h, v):
        if self.ineffective:
            return
        self.vals[h] = v
        if self.dependent and h[0] == "t":  # type change resets its params
            self.vals[("p", h[1], h[2], 0)] = 0.0


class Consts:
    ot_sine = 1.0
    ls_sine = 0.0
    ls_noise = 5.0
    ls_snh = 6.0


def test_apply_factor_changes_only_declared_params():
    for f in dcv.FACTORS:
        s = FakeSurge()
        rb = dcv.apply_factor(s, Consts, f)
        assert rb["applied"]
        changed = {k for k in rb["candidates_before"]
                   if rb["candidates_after"][k] != rb["candidates_before"][k]}
        assert changed <= set(rb["declared"]), (f["id"], changed)
        iso = dcv.isolation_audit(rb)
        assert iso["effective"] or f["kind"] == "lfo_random"


def test_original_applies_nothing():
    s = FakeSurge()
    rb = dcv.apply_factor(s, Consts, None)
    assert rb["applied"] is False and rb["declared"] == {}
    assert rb["candidates_before"] == rb["candidates_after"]


def test_ineffective_setter_and_not_exposed_are_recorded_not_hidden():
    f = next(x for x in dcv.FACTORS if x["id"] == "drift_all_osc")
    rb = dcv.apply_factor(FakeSurge(ineffective=True), Consts, f)
    assert dcv.isolation_audit(rb)["effective"] is False
    rb = dcv.apply_factor(FakeSurge(exposed=False), Consts, f)
    iso = dcv.isolation_audit(rb)
    assert iso["not_exposed"] and rb.get("limit")


def test_loader_dependent_change_is_disclosed():
    f = next(x for x in dcv.FACTORS if x["id"] == "osc_type_s0_o0")
    rb = dcv.apply_factor(FakeSurge(dependent=True), Consts, f)
    iso = dcv.isolation_audit(rb)
    assert iso["loader_dependent_changes"] == ["s0.o0.p0"]


def test_loader_dependent_surfaces_in_limits(tmp_path):
    s = good_shards(tmp_path, "drift_all_osc")
    s["variants"]["unison_voices_s0_o0"] = {
        q: entry(4, dep=("x",)) for q in SEQS}
    r = dcv.evaluate(s, base=tmp_path)
    assert any("unison_voices_s0_o0" in m and "not isolated" in m
               for m in r["limits"])


# ---- classification and controls ---------------------------------------

def test_identifies_contributing_factor_when_isolated_removal_is_stable(tmp_path):
    r = dcv.evaluate(good_shards(tmp_path, "drift_all_osc"), base=tmp_path)
    assert r["status"] == "PASS"
    assert r["contributing_factors"] == ["drift_all_osc"]
    assert "not a determinism claim" in r["conclusion"]
    assert set(r["factors_tried"]) == {f["id"] for f in dcv.FACTORS}


def test_no_stable_factor_is_bounded_no_verdict_listing_all_tried(tmp_path):
    r = dcv.evaluate(good_shards(tmp_path), base=tmp_path)
    assert r["status"] == "NO_VERDICT" and r["conclusion"] is None
    for f in dcv.FACTORS:
        assert f["id"] in r["reason"]


def test_stable_on_only_one_sequence_is_not_identified(tmp_path):
    s = good_shards(tmp_path, None)
    s["variants"]["drift_all_osc"][SEQS[0]] = entry(1)
    assert dcv.evaluate(s, base=tmp_path)["status"] == "NO_VERDICT"


def test_ineffective_intervention_cannot_be_identified(tmp_path):
    s = good_shards(tmp_path, None)
    s["variants"]["drift_all_osc"] = {
        q: entry(1, effective=False) for q in SEQS}
    assert dcv.evaluate(s, base=tmp_path)["status"] == "NO_VERDICT"


def test_NEG_stable_original_dry_bus_is_no_verdict(tmp_path):
    s = good_shards(tmp_path, "drift_all_osc")
    s["variants"]["original"][SEQS[0]]["dry"] = bus(1)
    r = dcv.evaluate(s, base=tmp_path)
    assert r["status"] == "NO_VERDICT" and "F-028f-3" in r["reason"]


def test_NEG_failed_positive_control_is_no_verdict(tmp_path):
    for mutate in (lambda r: r.update(byte_identical=False),
                   lambda r: r.update(gate_3x="FAIL")):
        s = good_shards(tmp_path, "drift_all_osc")
        mutate(s["positive_control"][1])
        r = dcv.evaluate(s, base=tmp_path)
        assert r["status"] == "NO_VERDICT"
        assert "positive-control" in r["reason"]
    s = good_shards(tmp_path, "drift_all_osc")
    s["positive_control"].pop()
    assert dcv.evaluate(s, base=tmp_path)["status"] == "NO_VERDICT"
    s["positive_control"] = None
    assert dcv.evaluate(s, base=tmp_path)["status"] == "NO_VERDICT"


def test_NEG_always_stable_classifier_fails_lap_harp_control():
    rows = [dict(entry(1), sequence=q) for q in SEQS]
    always = lambda row: True  # noqa: E731
    assert dcv.classify_control(rows, always)["status"] == "FAIL"
    assert dcv.classify_control(rows)["status"] == "PASS"
    assert dcv.classify_control([])["status"] == "NO_VERDICT"


def test_NEG_lap_harp_reported_stable_blocks_the_verdict(tmp_path):
    s = good_shards(tmp_path, "drift_all_osc")
    s["flake_control"] = {q: dict(entry(1, 1), sequence=q) for q in SEQS}
    r = dcv.evaluate(s, base=tmp_path)
    assert r["status"] == "NO_VERDICT" and "Lap Harp" in r["reason"]


def test_missing_observations_never_become_pass(tmp_path):
    s = good_shards(tmp_path, "drift_all_osc")
    del s["variants"]["noise_level_s1"][SEQS[1]]
    r = dcv.evaluate(s, base=tmp_path)
    assert r["status"] == "NO_VERDICT"
    assert "noise_level_s1" in r["incomplete_factors"]
    s = good_shards(tmp_path, "drift_all_osc")
    del s["variants"]["original"]
    assert dcv.evaluate(s, base=tmp_path)["status"] == "NO_VERDICT"
    assert not dcv.bus_stable(None) and not dcv.bus_stable({})
    assert not dcv.bus_stable(dcv.bus_summary([]))


def test_missing_oracle_is_blocked_with_actual_error(tmp_path):
    p = dcv.plan()
    r = dcv.assemble(p, base=str(tmp_path),
                     probe=lambda: (False, "engine checkout not found: /x"))
    assert r["status"] == "BLOCKED"
    assert "engine checkout not found: /x" in r["reason"]
    assert r["conclusion"] is None
    assert r["status"] in dcv.STATUSES


def test_no_shards_and_oracle_present_is_not_run(tmp_path):
    r = dcv.assemble(dcv.plan(), base=str(tmp_path),
                     probe=lambda: (True, None))
    assert r["status"] == "NOT_RUN" and r["conclusion"] is None


def test_probe_blocked_in_this_environment_or_ok():
    ok, err = dcv.probe_oracle()
    assert ok or err  # an unavailable oracle must carry its actual error


def test_render_shard_refuses_when_oracle_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(dcv, "probe_oracle", lambda: (False, "no engine"))
    p = dcv.plan()
    try:
        dcv.render_shard(p["shards"][0], p, str(tmp_path / "x.json"))
    except dcv.Blocked as e:
        assert "no engine" in str(e)
    else:
        raise AssertionError("expected Blocked")
    assert not (tmp_path / "x.json").exists()


@pytest.mark.parametrize("defect", [
    "missing_control_sequence", "empty_original", "absent_wet", "one_dry_repeat",
    "failed_variant", "blocked_control", "bad_histogram", "reordered_counts",
    "malformed_hash", "missing_gate", "dishonest_gate", "missing_readback",
    "duplicate_positive", "wrong_positive_digest",
])
def test_incomplete_evidence_blocks_an_otherwise_passing_matrix(tmp_path, defect):
    s = good_shards(tmp_path, "drift_all_osc")
    other = s["variants"]["noise_level_s1"][SEQS[1]]
    if defect == "missing_control_sequence":
        del s["flake_control"][SEQS[1]]
    elif defect == "empty_original":
        s["variants"]["original"][SEQS[1]] = {}
    elif defect == "absent_wet":
        del other["wet"]
    elif defect == "one_dry_repeat":
        hs = [digest(0)]
        other["dry"] = dict(dcv.bus_summary(hs), hashes_in_order=hs)
    elif defect == "failed_variant":
        other["status"] = "FAIL"
    elif defect == "blocked_control":
        s["flake_control"][SEQS[0]]["status"] = "BLOCKED"
    elif defect == "bad_histogram":
        other["dry"]["distinct_buffers"] = 1
    elif defect == "reordered_counts":
        other["wet"]["hashes_in_order"] = [digest(0)] * dcv.REPS
    elif defect == "malformed_hash":
        other["wet"]["hashes_in_order"][0] = {}
    elif defect == "missing_gate":
        del other["gate_3x"]["dry"]
    elif defect == "dishonest_gate":
        other["gate_3x"]["dry"]["bit_identical"] = True
    elif defect == "missing_readback":
        del other["readback"]
    elif defect == "duplicate_positive":
        s["positive_control"][1] = s["positive_control"][0]
    else:
        s["positive_control"][0]["rederived_wet_sha256"] = digest(0)
    result = dcv.evaluate(s, base=tmp_path)
    assert result["status"] == "NO_VERDICT" and result["conclusion"] is None


@pytest.mark.parametrize("hashes", [[digest(0), digest(1), digest(2)], [digest(1)] * 3])
def test_stable_stress_cannot_override_dry_gate(tmp_path, hashes):
    shards = good_shards(tmp_path, "drift_all_osc")
    row = shards["variants"]["drift_all_osc"][SEQS[1]]
    row["gate_3x"]["dry"] = {"hashes": hashes, "bit_identical": len(set(hashes)) == 1}
    r = dcv.evaluate(shards, base=tmp_path)
    assert r["status"] == "NO_VERDICT"
    factor = next(f for f in r["factors"] if f["factor"] == "drift_all_osc")
    seq = factor["sequences"][SEQS[1]]
    assert seq["dry_stable"] and not seq["repeatable_dry"]
    assert seq["gate_3x"]["dry"]["hashes"] == hashes


def test_original_retains_each_stereo_buffer_and_refuses_overwrite(tmp_path):
    sh = next(sh for sh in dcv.plan()["shards"] if "original_wet_dir" in sh)
    path = tmp_path / sh["output"]
    wet = []

    def render(off):
        if off:
            return audio(100), {}
        samples = audio(len(wet))
        wet.append(samples.tobytes())
        return samples, {}

    def fail():
        raise RuntimeError("interrupted")

    with pytest.raises(RuntimeError, match="interrupted"):
        dcv.write_original_shard({}, sh, path, render, fail)
    assert not path.parent.exists()
    wet.clear()
    dcv.write_original_shard({}, sh, path, render, lambda: None)
    rec = json.loads(path.read_text())
    refs = rec["original_wet_references"]
    assert [Path(ref["path"]).name for ref in refs] == dcv.plan()["original_wet_files"]
    assert len(refs) == len(wet) == dcv.GATE_REPS + dcv.REPS
    assert dcv.reference_error(rec, sh["original_wet_dir"], tmp_path) is None
    with pytest.raises(FileExistsError):
        dcv.write_original_shard({}, sh, path, render, lambda: None)
    assert [(tmp_path / ref["path"]).read_bytes() for ref in refs] == wet


@pytest.mark.parametrize("defect", ["missing", "changed", "wrong_path", "hash_only"])
def test_original_wet_reference_required_for_conclusion(tmp_path, defect):
    shards = good_shards(tmp_path, "drift_all_osc")
    row = shards["variants"]["original"][SEQS[1]]
    ref = row["original_wet_references"][-1]
    path = tmp_path / ref["path"]
    if defect == "missing":
        path.unlink()
    elif defect == "changed":
        path.write_bytes(audio(22).tobytes())
    elif defect == "wrong_path":
        ref["path"] = row["original_wet_references"][0]["path"]
    else:
        del row["original_wet_references"]
    assert dcv.evaluate(shards, base=tmp_path)["status"] == "NO_VERDICT"


def test_assemble_verifies_shard_identity_and_status(tmp_path):
    pd = dcv.plan()
    data = good_shards(tmp_path, "drift_all_osc")
    for sh in pd["shards"]:
        kind = sh["kind"]
        if kind == "positive_control":
            row = {"rows": data[kind], "status": "PASS"}
        elif kind == "flake_control":
            row = data[kind][sh["sequence"]]
        else:
            row = data["variants"][sh["variant"]][sh["sequence"]]
        path = tmp_path / sh["output"]
        dcv._write(path, dict(row, **{k: v for k, v in sh.items() if k != "output"}))
    assert dcv.assemble(pd, base=tmp_path)["status"] == "PASS"
    # The positive-control envelope can fail even with three intact rows inside.
    pc_path = tmp_path / pd["shards"][-1]["output"]
    pc = json.loads(pc_path.read_text())
    for change in ({"status": "BLOCKED"}, {"job_id": "another-job"}):
        dcv._write(pc_path, dict(pc, **change))
        assert dcv.assemble(pd, base=tmp_path)["status"] == "NO_VERDICT"
    pc_path.write_text("{")
    assert dcv.assemble(pd, base=tmp_path)["status"] == "NO_VERDICT"
