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
    """Binding stand-in: params on a dict; optional loader side-effect.

    Metadata mirrors the real binding's contract (oracle_common/surgepy at the
    pin): getParamInfo names the p-slot the engine calls 'Unison Voices' (index
    6; the real Window/sine oscillators name p[6] so, the audio-input oscillator
    names no such slot), and getParamDisplay names the LFO shape values.
    """

    def __init__(self, dependent=False, ineffective=False, exposed=True, audio_input=False):
        self.vals = {}
        self.dependent, self.ineffective, self.exposed = \
            dependent, ineffective, exposed
        self.audio_input = audio_input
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

    def getParamInfo(self, h):
        if h[0] == "p":
            name = "Unison Voices" if h[3] == 6 and not (self.audio_input and (h[1], h[2]) == (1, 0)) \
                else f"Param {h[3]}"
            return f"Parameter name: {'AB'[h[1]]} Osc {h[2] + 1} {name}\nParameter value type: int\n"
        if h[0] == "d":
            return f"Parameter name: {'AB'[h[1]]} Osc {h[2] + 1} Drift\n"
        return "Parameter name: X\n"

    def getParamDisplay(self, h):
        return {Consts.ls_sine: "Sine", Consts.ls_noise: "Noise",
                Consts.ls_snh: "Sample & Hold"}.get(self.vals[h], "Other")

    def getParamMin(self, h):
        return Consts.ls_sine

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


def test_unison_resolves_by_the_engines_own_parameter_name():
    f = next(x for x in dcv.FACTORS if x["id"] == "unison_voices_s0_o1")
    rb = dcv.apply_factor(FakeSurge(), Consts, f)
    assert rb["applied"] and list(rb["declared"]) == ["s0.o1.p6"]
    assert rb["declared"]["s0.o1.p6"] == {"before": 5.0, "after": 1.0}
    # an oscillator the engine does not name 'Unison Voices' (audio input) is a
    # recorded limit carrying what IS exposed, never a silent skip
    f = next(x for x in dcv.FACTORS if x["id"] == "unison_voices_s1_o0")
    rb = dcv.apply_factor(FakeSurge(audio_input=True), Consts, f)
    assert rb["applied"] is False and rb["declared"] == {}
    assert rb["limit"] == ("no parameter the engine names 'Unison Voices' on "
                           "the targeted oscillator(s)")
    assert rb["exposed"] == ["s1.o0: " + ", ".join(f"B Osc 1 Param {i}" for i in range(12))]
    assert dcv.isolation_audit(rb)["not_exposed"]


def test_drift_absent_from_the_binding_is_a_limit_naming_what_is_exposed():
    class NoDrift(FakeSurge):
        def getPatch(self):
            patch = super().getPatch()
            for sc in range(2):
                for o in range(3):
                    patch["scene"][sc]["osc"][o].pop("drift", None)
            return patch

    f = next(x for x in dcv.FACTORS if x["id"] == "drift_all_osc")
    rb = dcv.apply_factor(NoDrift(), Consts, f)
    assert rb["applied"] is False and rb["candidates_before"] == rb["candidates_after"]
    assert rb["limit"] == "no parameter the engine names 'Drift' on the targeted oscillator(s)"
    assert len(rb["exposed"]) == 6 and rb["exposed"][0].startswith("s0.o0: ")
    # a binding without any metadata is the same limit, not a crash
    class Blind(FakeSurge):
        def getParamInfo(self, h):
            raise TypeError("no metadata")

        def getParamDisplay(self, h):
            raise TypeError("no metadata")

    rb = dcv.apply_factor(Blind(), Consts, f)  # drift still resolves through its key
    assert rb["applied"]
    f = next(x for x in dcv.FACTORS if x["id"] == "unison_voices_s0_o0")
    rb = dcv.apply_factor(Blind(), Consts, f)
    assert rb["applied"] is False and "Unison Voices" in rb["limit"]
    assert all(n.endswith(": ?") or "?" in n for n in rb["exposed"])


def test_random_lfo_shapes_are_replaced_by_the_shape_the_engine_displays_as_sine():
    s = FakeSurge()
    shapes = [Consts.ls_noise, Consts.ls_sine, Consts.ls_snh, 3.0, Consts.ls_sine, 9.0]
    for i, v in enumerate(shapes):
        s.vals[("lfo", 0, i)] = v
    f = next(x for x in dcv.FACTORS if x["id"] == "lfo_random_s0")
    assert f["target"] == "Sine" and "Noise" in f["random_sources"]
    rb = dcv.apply_factor(s, Consts, f)
    d = rb["declared"]
    assert d["s0.lfo0.shape"] == {"before": Consts.ls_noise, "display_before": "Noise",
                                  "after": Consts.ls_sine}
    assert d["s0.lfo2.shape"] == {"before": Consts.ls_snh, "display_before": "Sample & Hold",
                                  "after": Consts.ls_sine}
    assert d["s0.lfo1.shape"]["skipped"] == "not a random source"
    assert d["s0.lfo1.shape"]["before"] == d["s0.lfo1.shape"]["after"] == Consts.ls_sine
    assert dcv.isolation_audit(rb)["effective"]
    # with no sine LFO anywhere, the replacement is the engine's own minimum
    for i in range(6):
        s.vals[("lfo", 0, i)] = Consts.ls_noise
        s.vals[("lfo", 1, i)] = Consts.ls_noise
    rb = dcv.apply_factor(s, Consts, f)
    assert all(v["after"] == Consts.ls_sine for v in rb["declared"].values())
    # surgepy.constants carries no ls_* names at the pin: a string constant target
    # is still honoured for the oscillator kinds, and never consulted for LFOs
    class NoLfoConsts:
        ot_sine = 1.0

    f = next(x for x in dcv.FACTORS if x["id"] == "osc_type_s0_o0")
    assert dcv.apply_factor(FakeSurge(), NoLfoConsts, f)["applied"]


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
    always = lambda row: True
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


# ---- batch job script (tools/diagnose_carrier_variation_batch.sh) ---------
#
# Hermetic: a fake job tree stands in for the Spot instance.  The installer,
# the binding loader and the coordinator are doubles that record what the job
# script asked of them; the job script itself is the real one.  Nothing here
# installs an oracle or renders; these tests pin the routing only.

BATCH = os.path.join(REPO, "tools", "diagnose_carrier_variation_batch.sh")
STAGE = os.path.join(REPO, "tools", "diagnose_carrier_variation_stage.sh")
NOVUO = "reports/sxt-012/diagnostics/novuo"

FAKE_INSTALL = r"""#!/usr/bin/env bash
# double of oracle/fetch-and-build.sh --prebuilt: same output contract, no download
set -euo pipefail
[ "${1:-}" = "--prebuilt" ] || { echo "not --prebuilt" >&2; exit 2; }
echo "fetch-and-build: ok  prebuilt sha256 matches the manifest"
ROOT="$ORACLE_PREBUILT_ROOT/fake/linux-x86_64"
PYROOT="$ORACLE_PREBUILT_ROOT/fake/cpython-3.11.16"
VENV="$ORACLE_PREBUILT_ROOT/fake/venv"
[ "${FAKE_INSTALL_FAIL:-0}" = "0" ] || { echo "fetch-and-build: REFUSING: simulated" >&2; exit 2; }
mkdir -p "$ROOT/build-py311/src/surge-python" "$PYROOT/lib" "$VENV/bin"
echo "fake surgepy" > "$ROOT/build-py311/src/surge-python/surgepy.cpython-311-x86_64-linux-gnu.so"
printf '#!/usr/bin/env bash\nexec %s "$@"\n' "$FAKE_PYTHON" > "$VENV/bin/python"
chmod +x "$VENV/bin/python"
echo "fetch-and-build: OK: prebuilt pinned oracle installed. Export these to use it:"
echo "export ORACLE_SURGE_DIR=$ROOT"
echo "export ORACLE_PYTHON=$VENV/bin/python"
echo "export LD_LIBRARY_PATH=$PYROOT/lib\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
"""

FAKE_COMMON = """class _M:
    def getVersion(self):
        return "1.4.fake"


def import_surgepy():
    return _M()
"""

FAKE_TOOL = """import json, os, sys
job = sys.argv[sys.argv.index("--job-id") + 1]
with open("reports/sxt-012/diagnostics/novuo/plan.json") as f:
    plan = json.load(f)
out = next(s["output"] for s in plan["shards"] if s["job_id"] == job)
with open("reports/sxt-012/diagnostics/novuo/calls.txt", "a") as f:
    f.write(job + "\\n")
if job == "novuo:explodes:seq-poly-8-v1" and os.environ.get("FAKE_EXPLODE") == "1":
    print("simulated shard failure", file=sys.stderr)
    sys.exit(3)
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w") as f:
    json.dump({"job_id": job, "status": "PASS"}, f)
"""


def fake_job_tree(tmp_path):
    import shutil
    import subprocess
    root = tmp_path / "job"
    for rel in ("oracle/build/prebuilt", "tools", NOVUO):
        (root / rel).mkdir(parents=True)
    manifest = json.loads(Path(REPO, "oracle", "manifest.json").read_text())
    artifact = b"fake prebuilt artifact bytes"
    manifest["prebuilt"]["linux-x86_64"]["sha256"] = hashlib.sha256(artifact).hexdigest()
    name = manifest["prebuilt"]["linux-x86_64"]["artifact"]
    (root / "oracle/manifest.json").write_text(json.dumps(manifest))
    (root / "oracle/build/prebuilt" / name).write_bytes(artifact)
    (root / "oracle/fetch-and-build.sh").write_text(FAKE_INSTALL)
    (root / "oracle/fetch-and-build.sh").chmod(0o755)
    (root / "oracle/oracle_common.py").write_text(FAKE_COMMON)
    (root / "tools/diagnose_carrier_variation.py").write_text(FAKE_TOOL)
    shutil.copyfile(BATCH, root / "tools/diagnose_carrier_variation_batch.sh")
    (root / "tools/diagnose_carrier_variation_batch.sh").chmod(0o755)
    (root / ".gitignore").write_text("oracle/build/\n")
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@x"]
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "fake job tree"], check=True)
    plan = {"shards": [
        {"job_id": "novuo:original:seq-notes-coverage-v1", "kind": "variant",
         "output": f"{NOVUO}/original-wet/seq-notes-coverage-v1/shard.json"},
        {"job_id": "positive-controls", "kind": "positive_control",
         "output": f"{NOVUO}/shards/positive-controls.json"},
        {"job_id": "novuo:explodes:seq-poly-8-v1", "kind": "variant",
         "output": f"{NOVUO}/shards/explodes__seq-poly-8-v1.json"},
    ]}
    (root / NOVUO / "plan.json").write_text(json.dumps(plan))
    return root, plan


def run_batch(root, *args, env=None, explode=False):
    import subprocess
    import sys
    e = dict(os.environ, EDA_JOB_DIR=str(root.parent / "work"),
             RS_COMMIT="c0ffee", RS_SRC_SHA256="ab" * 32, RS_SYNTHETIC_HEAD="1",
             FAKE_PYTHON=sys.executable, FAKE_EXPLODE="1" if explode else "0")
    e.update(env or {})
    e.pop("ORACLE_SURGE_DIR", None)
    e.pop("ORACLE_PYTHON", None)
    p = subprocess.run(["bash", "tools/diagnose_carrier_variation_batch.sh", *args],
                       cwd=root, env=e, capture_output=True, text=True, check=False)
    log_path = root / NOVUO / "batch-shard-log.json"
    log = json.loads(log_path.read_text()) if log_path.exists() else None
    return p, log


def test_batch_job_renders_every_plan_shard_and_logs_each(tmp_path):
    root, plan = fake_job_tree(tmp_path)
    p, log = run_batch(root)
    assert p.returncode == 0, p.stderr
    assert log["status"] == log["summary"]["status"] == "PASS"
    assert log["summary"] == {"shards_attempted": 3, "shards_failed": 0, "status": "PASS"}
    assert [s["job_id"] for s in log["shards"]] == [s["job_id"] for s in plan["shards"]]
    for row in log["shards"]:
        out = root / row["output"]
        assert row["exit_code"] == 0 and out.is_file()
        assert row["output_sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    assert (root / NOVUO / "calls.txt").read_text().splitlines() == \
        [s["job_id"] for s in plan["shards"]]
    inst = log["oracle_install"]
    assert inst["status"] == "PASS" and inst["engine_version"] == "1.4.fake"
    assert inst["surgepy_sha256"] == hashlib.sha256(b"fake surgepy\n").hexdigest()
    assert inst["exports"].count("\n") == 2 and "ORACLE_SURGE_DIR=" in inst["exports"]
    assert log["prebuilt"]["manifest_sha256"] == log["prebuilt"]["staged_sha256"]
    assert log["inputs"]["script_sha256"] == hashlib.sha256(Path(BATCH).read_bytes()).hexdigest()
    assert log["inputs"]["tool_sha256"] == \
        hashlib.sha256((root / "tools/diagnose_carrier_variation.py").read_bytes()).hexdigest()
    assert log["source"]["repo_commit"] == "c0ffee"
    assert log["source"]["source_tarball_sha256"] == "ab" * 32
    assert log["source"]["synthetic_head"] is True
    # the install lands under the job's work directory, never $HOME
    assert inst["install_root"] == str(root.parent / "work" / "oracle-root" / "fake" / "linux-x86_64")


def test_batch_job_retains_partial_results_when_a_shard_fails(tmp_path):
    root, _ = fake_job_tree(tmp_path)
    p, log = run_batch(root, explode=True)
    assert p.returncode == 1 and "1 of 3 shard(s) failed" in p.stderr
    assert log["status"] == "FAIL"
    assert log["summary"] == {"shards_attempted": 3, "shards_failed": 1, "status": "FAIL"}
    rows = {s["job_id"]: s for s in log["shards"]}
    bad = rows["novuo:explodes:seq-poly-8-v1"]
    assert bad["exit_code"] == 3 and bad["output_sha256"] is None
    assert "simulated shard failure" in bad["log_tail"]
    # every other shard still ran and still published its output
    assert len(log["shards"]) == 3
    assert all(rows[j]["exit_code"] == 0 for j in rows if j != "novuo:explodes:seq-poly-8-v1")
    assert (root / NOVUO / "shards/positive-controls.json").is_file()


@pytest.mark.parametrize("defect", ["tampered_artifact", "installer_refuses", "missing_artifact"])
def test_batch_job_is_blocked_before_any_render_when_the_oracle_is_unusable(tmp_path, defect):
    root, _ = fake_job_tree(tmp_path)
    name = json.loads((root / "oracle/manifest.json").read_text())["prebuilt"]["linux-x86_64"]["artifact"]
    artifact = root / "oracle/build/prebuilt" / name
    env = {}
    if defect == "tampered_artifact":
        artifact.write_bytes(b"other bytes")
        expect = "differs from the manifest"
    elif defect == "installer_refuses":
        env["FAKE_INSTALL_FAIL"] = "1"
        expect = "fetch-and-build.sh --prebuilt failed (exit 2)"
    else:
        artifact.unlink()
        expect = "staged prebuilt oracle missing"
    p, log = run_batch(root, env=env)
    assert expect in p.stderr
    if defect == "missing_artifact":
        # refused (exit 2) before the log exists: nothing installed, nothing attempted
        assert p.returncode == 2 and log is None
        assert not (root.parent / "work" / "oracle-root").exists()
    else:
        assert p.returncode == 3
        assert log["status"] == "BLOCKED" and expect in log["reason"]
        assert log["shards"] == [] and log["summary"] is None
    assert not (root / NOVUO / "calls.txt").exists()
    if defect == "installer_refuses":
        assert log["oracle_install"]["status"] == "BLOCKED"
        assert log["oracle_install"]["exit_code"] == 2
        assert "REFUSING: simulated" in log["oracle_install"]["log_tail"]


def test_batch_job_argument_selects_a_plan_subset_in_plan_order(tmp_path):
    root, plan = fake_job_tree(tmp_path)
    p, log = run_batch(root, plan["shards"][2]["job_id"], plan["shards"][0]["job_id"], explode=True)
    assert p.returncode == 1  # the subset includes the exploding shard
    assert [s["job_id"] for s in log["shards"]] == [plan["shards"][0]["job_id"], plan["shards"][2]["job_id"]]
    p, log = run_batch(root, "positive-controls", plan["shards"][0]["job_id"])
    assert p.returncode == 0 and log["summary"] == {"shards_attempted": 2, "shards_failed": 0, "status": "PASS"}
    p, _ = run_batch(root, "positive-controls", "novuo:not-in-plan:x")
    assert p.returncode == 2 and "unknown job id" in p.stderr


def test_stage_script_refuses_a_missing_or_mismatched_prebuilt_store(tmp_path):
    import subprocess
    store = tmp_path / "store"
    art = json.loads(Path(REPO, "oracle", "manifest.json").read_text())["prebuilt"]["linux-x86_64"]["artifact"]
    env = dict(os.environ, ORACLE_PREBUILT_URL=str(store))
    cmd = [STAGE, str(tmp_path / "out.tar.gz")]
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    assert p.returncode == 2 and "prebuilt oracle not found" in p.stderr
    store.mkdir()
    (store / art).write_bytes(b"not the pinned artifact")
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    assert p.returncode == 2 and "prebuilt sha256 mismatch" in p.stderr
    assert not (tmp_path / "out.tar.gz").exists()
