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
import sys
from types import SimpleNamespace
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


def per_render(rb):
    """The stored form of one read-back shared by every render."""
    return [{"readback": rb, "renders": [{"phase": p, "bus": b, "rep": n}
                                         for p, b, n in dcv.render_ids()]}]


def entry(dry_n, wet_n=2, *, factor=None, ineffective=False, dep=()):
    synth = RenderSurge(ineffective=ineffective)
    rb = dcv.apply_factor(synth, Consts, factor)
    for name in dep:
        rb["candidates_after"][name] = 1.0
    # A synchronous test binding has finished all writes at the settle boundary.
    rb["candidates_after_settle"] = rb["candidates_after"].copy()
    if factor and factor["kind"] == "lfo_random":
        for name, h in dcv._resolve(synth, synth.getPatch(), factor).items():
            rb["declared"][name]["display_after_settle"] = synth.getParamDisplay(h)
    return {"status": "PASS", "dry": bus(dry_n), "wet": bus(wet_n),
            "gate_3x": {"dry": gate(dry_n), "wet": gate(wet_n)},
            "readback": rb, "readbacks": per_render(rb)}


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


def drift_entry(dry_n, effective=True):
    f = next(f for f in dcv.FACTORS if f["kind"] == "drift")
    return entry(dry_n, factor=f, ineffective=not effective)


def good_shards(base, stable_factor=None):
    s = {"positive_control": positive_rows(),
         "flake_control": {q: dict(entry(1), sequence=q) for q in SEQS},
         "variants": {"original": {q: entry(5) for q in SEQS}}}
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
        s["variants"][v["id"]] = {q: entry(n, factor=v["factors"][0]) for q in SEQS}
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
    assert ids[0] == "positive-controls"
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
            oscs = [{"type": ("t", sc, o), "p": [("p", sc, o, i) for i in range(12)]}
                    for o in range(3)]
            scene.append({"osc": oscs, "drift": ("d", sc), "level_noise": ("n", sc),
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
            return f"Parameter name: {'AB'[h[1]]} Drift\n"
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
    fxt_off = 0.0
    ot_sine = 1.0
    ls_sine = 0.0
    ls_noise = 5.0
    ls_snh = 6.0


class RenderSurge(FakeSurge):
    """Minimal block-processing binding for the production render path."""

    def __init__(self, fault=None, **kwargs):
        super().__init__(**kwargs)
        self.fault = fault
        self.queued = False
        self.patch["fx"] = [{"type": ("fx", i)} for i in range(dcv.FX_SLOTS)]
        self.vals.update({("t", 0, 0): 7.0, ("p", 0, 0, 6): 2.0,
                          ("d", 0): 0.01, ("d", 1): 0.0,
                          ("lfo", 0, 1): Consts.ls_snh, ("lfo", 0, 2): Consts.ls_sine})

    def setParamVal(self, handle, value):
        if self.fault == "partial_lfo" and handle == ("lfo", 0, 1):
            return
        if self.fault == "changed_skipped_shape" and handle == ("lfo", 0, 0):
            self.vals["lfo", 0, 2] = Consts.ls_noise
        super().setParamVal(handle, value)
        if self.fault == "queued_reset" and handle == ("t", 0, 0):
            self.queued = True

    def processMultiBlock(self, buffer, *segment):
        if self.queued:
            self.vals["p", 0, 0, 6] = 1.0
            self.queued = False

    def getBlockSize(self):
        return dcv.BLOCK

    def createMultiBlock(self, count):
        return np.zeros((2, count * dcv.BLOCK), dtype="<f4")

    def loadPatch(self, path):
        return True

    def ignore(self, *args):
        pass

    pitchBend = channelController = channelAftertouch = allNotesOff = ignore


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
    f = next(f for f in dcv.FACTORS if f["id"] == "unison_voices_s0_o0")
    s["variants"][f["id"]] = {q: entry(4, factor=f, dep=("s0.o0.type",)) for q in SEQS}
    r = dcv.evaluate(s, base=tmp_path)
    assert any("unison_voices_s0_o0" in m and "not isolated" in m
               for m in r["limits"])


def test_unison_resolves_by_the_engines_own_parameter_name():
    f = next(x for x in dcv.FACTORS if x["id"] == "unison_voices_s0_o1")
    rb = dcv.apply_factor(FakeSurge(), Consts, f)
    assert rb["applied"] and list(rb["declared"]) == ["s0.o1.p6"]
    assert rb["declared"]["s0.o1.p6"] == {
        "before": 5.0, "after": 1.0, "parameter_name": "A Osc 2 Unison Voices"}
    # an oscillator the engine does not name 'Unison Voices' (audio input) is a
    # recorded limit carrying what IS exposed, never a silent skip
    f = next(x for x in dcv.FACTORS if x["id"] == "unison_voices_s1_o0")
    rb = dcv.apply_factor(FakeSurge(audio_input=True), Consts, f)
    assert rb["applied"] is False and rb["declared"] == {}
    assert rb["limit"] == ("no parameter the engine names 'Unison Voices' on "
                           "the targeted oscillator(s)")
    assert rb["exposed"] == ["s1.o0: " + ", ".join(f"B Osc 1 Param {i}" for i in range(12))]
    assert dcv.isolation_audit(rb)["not_exposed"]


def test_drift_reads_both_scenes_before_zeroing_only_those_handles():
    s = FakeSurge()
    s.vals["d", 0], s.vals["d", 1] = 0.01, 0.0
    original = s.vals.copy()
    writes, reads = [], []
    get_value = s.getParamVal

    def record_read(handle):
        reads.append(handle)
        return get_value(handle)

    def record_write(handle, value):
        assert ("d", 0) in reads and ("d", 1) in reads
        writes.append((handle, value))
        s.vals[handle] = value

    s.getParamVal = record_read
    s.setParamVal = record_write
    f = next(x for x in dcv.FACTORS if x["kind"] == "drift")
    rb = dcv.apply_factor(s, Consts, f)
    assert rb["applied"] and rb["declared"] == {
        "s0.drift": {"before": 0.01, "after": 0.0},
        "s1.drift": {"before": 0.0, "after": 0.0}}
    assert writes == [(("d", 0), 0.0), (("d", 1), 0.0)]
    assert s.vals == {**original, ("d", 0): 0.0, ("d", 1): 0.0}
    assert dcv.isolation_audit(rb)["effective"]


@pytest.mark.parametrize("kind,key", [
    ("drift", "drift"), ("noise_level", "level_noise"),
    ("noise_colour", "noise_colour"), ("lfo_random", "lfo"),
])
def test_missing_scene_handle_is_a_limit_without_partial_mutation(kind, key):
    s = FakeSurge()
    del s.patch["scene"][0][key]
    original = s.vals.copy()
    f = next(x for x in dcv.FACTORS if x["kind"] == kind)
    rb = dcv.apply_factor(s, Consts, f)
    assert rb["applied"] is False and rb["declared"] == {}
    assert rb["candidates_before"] == rb["candidates_after"]
    assert kind in rb["limit"] and rb["exposed"][0].startswith("s0: ")
    if kind == "drift":
        assert rb["candidates_before"]["s1.drift"] == original["d", 1]
    assert s.vals == original


def test_resolution_without_metadata():
    f = next(x for x in dcv.FACTORS if x["kind"] == "drift")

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
    s["variants"]["drift_all_osc"][SEQS[0]] = drift_entry(1)
    assert dcv.evaluate(s, base=tmp_path)["status"] == "NO_VERDICT"


def test_ineffective_intervention_cannot_be_identified(tmp_path):
    s = good_shards(tmp_path, None)
    s["variants"]["drift_all_osc"] = {
        q: drift_entry(1, effective=False) for q in SEQS}
    assert dcv.evaluate(s, base=tmp_path)["status"] == "NO_VERDICT"


@pytest.mark.parametrize("defect", ["legacy", "partial", "nonzero", "wrong_baseline"])
def test_incomplete_scene_drift_cannot_establish_a_contribution(tmp_path, defect):
    shards = good_shards(tmp_path, "drift_all_osc")
    rb = shards["variants"]["drift_all_osc"][SEQS[0]]["readback"]
    if defect == "legacy":
        rb.update(applied=False, declared={}, limit="oscillator lookup")
    elif defect == "partial":
        del rb["declared"]["s1.drift"]
    elif defect == "nonzero":
        rb["declared"]["s1.drift"]["after"] = rb["candidates_after"]["s1.drift"] = 0.1
        rb["candidates_after_settle"]["s1.drift"] = 0.1
    else:
        rb["declared"]["s0.drift"]["before"] = rb["candidates_before"]["s0.drift"] = 0.2
    result = dcv.evaluate(shards, base=tmp_path)
    assert result["status"] == "NO_VERDICT" and result["conclusion"] is None
    assert result["incomplete_factors"] == ["drift_all_osc"]
    factor = next(row for row in result["factors"] if row["factor"] == "drift_all_osc")
    observed = factor["sequences"][SEQS[0]]
    assert observed["status"] == "NO_VERDICT" and observed["readback"] == rb
    assert len(observed["gate_3x"]["dry"]["hashes"]) == 3
    assert len(observed["dry"]["hashes_in_order"]) == 20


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


def lap_row(seq, gate_wet=(0, 0, 0), stress_wet=(0,)):
    """A Lap Harp row with a stable dry bus and the given wet hash patterns."""
    row = dict(entry(1, 1), sequence=seq)
    hashes = [digest(i) for i in gate_wet]
    row["gate_3x"]["wet"] = {"hashes": hashes, "bit_identical": len(set(hashes)) == 1}
    stress = [digest(stress_wet[i % len(stress_wet)]) for i in range(dcv.REPS)]
    row["wet"] = dict(dcv.bus_summary(stress), hashes_in_order=stress)
    return row


# Job 3 on seq-poly-8-v1: the rare wet mode fell only inside the 3x gate.
GATE_ONLY = {"gate_wet": (1, 0, 0)}
STRESS_ONLY = {"stress_wet": (0, 1)}


@pytest.mark.parametrize("first, second", [
    (GATE_ONLY, STRESS_ONLY), (GATE_ONLY, GATE_ONLY), (STRESS_ONLY, STRESS_ONLY)])
def test_lap_harp_variation_in_either_window_passes(tmp_path, first, second):
    rows = [lap_row(SEQS[0], **first), lap_row(SEQS[1], **second)]
    control = dcv.classify_control(rows)
    assert control["status"] == "PASS"
    for seq, pattern in zip(SEQS, (first, second)):
        counts = control["sequences"][seq]["distinct_hashes"]
        assert counts["gate"]["wet"] == (2 if pattern is GATE_ONLY else 1)
        assert counts["stress"]["wet"] == (2 if pattern is STRESS_ONLY else 1)
    shards = good_shards(tmp_path, "drift_all_osc")
    shards["flake_control"] = dict(zip(SEQS, rows))
    assert dcv.evaluate(shards, base=tmp_path)["status"] == "PASS"


def test_lap_harp_job3_retained_shards_pattern():
    """Read-only replay of job 3's Lap Harp shards. It does not regrade job 3."""
    directory = Path(REPO, NOVUO, "batch/job-3/shards")
    rows = [json.loads((directory / f"lapharp__{q}.json").read_text()) for q in SEQS]
    control = dcv.classify_control(rows)
    poly = control["sequences"]["seq-poly-8-v1"]["distinct_hashes"]
    assert (poly["gate"]["wet"], poly["stress"]["wet"]) == (2, 1)
    recorded = json.loads((directory.parent / "transcript.json").read_text())
    assert recorded["status"] == "NO_VERDICT"
    assert recorded["lap_harp_control"]["status"] == "FAIL"


@pytest.mark.parametrize("pattern", [
    {},                                                # one hash everywhere
    {"gate_wet": (1, 1, 1), "stress_wet": (0,)},       # stable windows that differ
])
def test_NEG_lap_harp_stable_windows_fail_and_stop_before_factors(tmp_path, pattern):
    for stable_seq in SEQS:
        rows = [lap_row(q, **(pattern if q == stable_seq else GATE_ONLY)) for q in SEQS]
        control = dcv.classify_control(rows)
        assert control["status"] == "FAIL"
        assert control["sequences"][stable_seq]["status"] == "FAIL"
        shards = good_shards(tmp_path, "drift_all_osc")
        shards["flake_control"] = dict(zip(SEQS, rows))
        result = dcv.evaluate(shards, base=tmp_path)
        assert result["status"] == "NO_VERDICT" and result["conclusion"] is None
        assert result["factors"] == [] and "factors_tried" not in result


@pytest.mark.parametrize("defect", ["absent_sequence", "absent_gate", "absent_stress",
                                    "short_gate", "short_stress", "dishonest_gate",
                                    "bad_histogram", "failed_shard"])
def test_NEG_lap_harp_incomplete_observation_is_no_verdict(tmp_path, defect):
    rows = [lap_row(q, **GATE_ONLY) for q in SEQS]
    row = rows[1]
    if defect == "absent_sequence":
        rows.pop()
    elif defect == "absent_gate":
        del row["gate_3x"]["dry"]
    elif defect == "absent_stress":
        del row["dry"]
    elif defect == "short_gate":
        row["gate_3x"]["wet"]["hashes"].pop()
    elif defect == "short_stress":
        row["wet"]["hashes_in_order"].pop()
    elif defect == "dishonest_gate":
        row["gate_3x"]["wet"]["bit_identical"] = True
    elif defect == "bad_histogram":
        row["wet"]["distinct_buffers"] = 2
    else:
        row["status"] = "FAIL"
    assert dcv.classify_control(rows)["status"] == "NO_VERDICT"
    shards = good_shards(tmp_path, "drift_all_osc")
    shards["flake_control"] = {r["sequence"]: r for r in rows}
    result = dcv.evaluate(shards, base=tmp_path)
    assert result["status"] == "NO_VERDICT" and result["factors"] == []
    assert "factors_tried" not in result


def test_NEG_always_stable_classifier_fails_lap_harp_control():
    rows = [lap_row(q, **GATE_ONLY) for q in SEQS]
    assert dcv.classify_control(rows, lambda windows: True)["status"] == "FAIL"
    assert dcv.classify_control(rows)["status"] == "PASS"
    assert dcv.classify_control([])["status"] == "NO_VERDICT"


def test_NEG_lap_harp_reported_stable_blocks_the_verdict(tmp_path):
    s = good_shards(tmp_path, "drift_all_osc")
    s["flake_control"] = {q: dict(entry(1, 1), sequence=q) for q in SEQS}
    r = dcv.evaluate(s, base=tmp_path)
    assert r["status"] == "NO_VERDICT" and "Lap Harp" in r["reason"]
    assert r["factors"] == [] and "factors_tried" not in r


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


def write_run(base, pd, data):
    """Shard files, the plan, and the log one batch run would return for them."""
    for sh in pd["shards"]:
        kind = sh["kind"]
        if kind == "positive_control":
            row = {"rows": data[kind], "status": "PASS"}
        elif kind == "flake_control":
            row = data[kind][sh["sequence"]]
        else:
            row = data["variants"][sh["variant"]][sh["sequence"]]
        dcv._write(base / sh["output"],
                   dict(row, **{k: v for k, v in sh.items() if k != "output"}))
    write_log(base, pd)


def write_log(base, pd):
    directory = base / NOVUO
    dcv._write(directory / "plan.json", pd)
    dcv._write(directory / "batch-shard-log.json", {
        "inputs": {"plan_sha256": dcv.sha256_file(directory / "plan.json")},
        "shards": [{"job_id": sh["job_id"], "output": sh["output"], "exit_code": 0,
                    "output_sha256": dcv.sha256_file(base / sh["output"])}
                   for sh in pd["shards"]]})


def test_assemble_verifies_shard_identity_and_status(tmp_path):
    pd = dcv.plan()
    write_run(tmp_path, pd, good_shards(tmp_path, "drift_all_osc"))
    assert dcv.assemble(pd, base=tmp_path)["status"] == "PASS"
    # The positive-control envelope can fail even with three intact rows inside.
    pc_path = tmp_path / pd["shards"][0]["output"]
    pc = json.loads(pc_path.read_text())
    for change in ({"status": "BLOCKED"}, {"job_id": "another-job"}):
        dcv._write(pc_path, dict(pc, **change))
        assert dcv.assemble(pd, base=tmp_path)["status"] == "NO_VERDICT"
    pc_path.write_text("{")
    assert dcv.assemble(pd, base=tmp_path)["status"] == "NO_VERDICT"


@pytest.mark.parametrize("defect", ["copied_control", "other_plan", "no_log"])
def test_a_contribution_needs_one_runs_logged_outputs_and_plan(tmp_path, defect):
    pd = dcv.plan()
    write_run(tmp_path, pd, good_shards(tmp_path, "drift_all_osc"))
    log_path = tmp_path / NOVUO / "batch-shard-log.json"
    if defect == "copied_control":
        # A valid control record, but not the bytes this run logged.
        path = tmp_path / pd["shards"][0]["output"]
        dcv._write(path, dict(json.loads(path.read_text()), provenance="another run"))
    elif defect == "other_plan":
        log = json.loads(log_path.read_text())
        log["inputs"]["plan_sha256"] = "0" * 64
        dcv._write(log_path, log)
    else:
        log_path.unlink()
    result = dcv.assemble(pd, base=tmp_path)
    assert result["status"] == "NO_VERDICT" and result["conclusion"] is None
    assert result["batch_binding"]["status"] == "NO_VERDICT"
    assert "contributing_factors" not in result
    if defect != "copied_control":
        assert result["factors"]  # historical observations stay reported


@pytest.mark.parametrize("fid,fault", [
    ("osc_type_s0_o0", "queued_reset"),
    ("lfo_random_s0", "partial_lfo"),
    ("lfo_random_s0", "changed_skipped_shape"),
    ("osc_type_s0_o0", None),
    ("lfo_random_s0", None),
])
def test_settled_intervention_through_render_and_assemble(tmp_path, monkeypatch, fid, fault):
    f = next(f for f in dcv.FACTORS if f["id"] == fid)
    binding = SimpleNamespace(constants=Consts, createSurge=lambda sr: RenderSurge(fault))
    monkeypatch.setitem(sys.modules, "surgepy", binding)
    monkeypatch.setitem(sys.modules, "surgepy.constants", Consts)
    def dispatch(s, events, block, quant):
        # A snapshot taken after the first event would see this value.
        s.vals["p", 0, 0, 6] = 91.0
        return len(events)

    rfx = SimpleNamespace(rf=SimpleNamespace(dispatch=dispatch))
    seq = {"settle_s": 0.001, "tail_s": 0.001, "events": [{"type": "note_on", "t": 0}]}

    def render(dry, factor):
        return dcv._render_once(binding, rfx, "synthetic", seq, dry, factor)

    data = good_shards(tmp_path, fid)
    for name in SEQS:
        original = data["variants"]["original"][name]
        _, original["readback"] = render(False, None)
        original["readbacks"] = per_render(original["readback"])
        assert original["readback"]["candidates_after_settle"]["s0.o0.p6"] == 2.0
        dcv.render_observations(data["variants"][fid][name],
                                lambda dry: render(dry, f), lambda: None)
    pd = dcv.plan()
    write_run(tmp_path, pd, data)
    result = dcv.assemble(pd, base=tmp_path)
    assert result["batch_binding"]["status"] == "PASS"
    if fault is None:
        assert result["contributing_factors"] == [fid]
        return
    assert result["status"] == "NO_VERDICT" and result["conclusion"] is None
    factor = next(r for r in result["factors"] if r["factor"] == fid)
    for name, observed in factor["sequences"].items():
        assert observed["dry"] == data["variants"][fid][name]["dry"]
        rb = observed["readback"]
        if fault == "queued_reset":
            assert rb["candidates_after"]["s0.o0.p6"] == 2.0
            assert rb["candidates_after_settle"]["s0.o0.p6"] == 1.0
            assert rb["changes_during_settle"] == ["s0.o0.p6"]
            assert "s0.o0.p6" in observed["isolation"]["loader_dependent_changes"]
        elif fault == "changed_skipped_shape":
            pair = rb["declared"]["s0.lfo2.shape"]
            assert pair["display_before"] == "Sine" and "skipped" in pair
            assert pair["after"] == Consts.ls_noise
            assert "s0.lfo2.shape" in observed["reason"]
            assert "s0.lfo2.shape" in observed["isolation"]["loader_dependent_changes"]
        else:
            assert rb["declared"]["s0.lfo0.shape"]["display_after_settle"] == "Sine"
            assert rb["declared"]["s0.lfo1.shape"]["display_after_settle"] == "Sample & Hold"
            assert "s0.lfo1.shape" in observed["reason"]
            assert observed["isolation"]["effective"] is False


@pytest.mark.parametrize("defect", ["controls_last", "reordered_plan", "duplicate", "swapped_variants"])
def test_execution_order_qualifies_the_observations(tmp_path, defect):
    pd = dcv.plan()
    data = good_shards(tmp_path, "drift_all_osc")
    write_run(tmp_path, pd, data)
    path = tmp_path / NOVUO / "batch-shard-log.json"
    log = json.loads(path.read_bytes())
    jobs = log["shards"]
    if defect == "duplicate":
        jobs.insert(1, jobs[0])
    elif defect == "swapped_variants":
        jobs[3], jobs[4] = jobs[4], jobs[3]
    else:
        jobs.append(jobs.pop(0))
        if defect == "reordered_plan":
            pd["shards"].append(pd["shards"].pop(0))
            plan_path = path.with_name("plan.json")
            dcv._write(plan_path, pd)
            log["inputs"]["plan_sha256"] = dcv.sha256_file(plan_path)
    dcv._write(path, log)
    result = dcv.assemble(pd, base=tmp_path)
    assert result["batch_binding"]["status"] == result["status"] == "NO_VERDICT"
    assert "order" in result["batch_binding"]["reason"]
    assert result["conclusion"] is None and "contributing_factors" not in result
    drift = next(row for row in result["factors"] if row["factor"] == "drift_all_osc")
    for name, observed in drift["sequences"].items():
        assert observed["dry"] == data["variants"]["drift_all_osc"][name]["dry"]


@pytest.mark.parametrize("who", ["original", "drift_all_osc"])
def test_pre_settle_observations_preserve_coverage_but_cannot_qualify_a_render(tmp_path, who):
    data = good_shards(tmp_path, "drift_all_osc")
    row = data["variants"][who][SEQS[0]]
    del row["readback"]["candidates_after_settle"]
    result = dcv.evaluate(data, base=tmp_path)
    assert result["status"] == "NO_VERDICT" and result["conclusion"] is None
    assert "drift_all_osc" in result["factors_tried"]
    drift = next(r for r in result["factors"] if r["factor"] == "drift_all_osc")
    observed = drift["sequences"][SEQS[0]]
    assert observed["repeatable_dry"] and "missing post-settle" in observed["reason"]


@pytest.mark.parametrize("fid,key", [
    ("osc_type_s0_o0", "s0.o0.type"),
    ("unison_voices_s0_o0", "s0.o0.p6"),
    ("noise_level_s0", "s0.level_noise"),
    ("noise_colour_s0", "s0.noise_colour"),
    ("drift_all_osc", "s0.drift"),
])
def test_changed_scalar_that_misses_the_target_is_ineligible(tmp_path, fid, key):
    data = good_shards(tmp_path, fid)
    rb = data["variants"][fid][SEQS[1]]["readback"]
    rb["candidates_after_settle"][key] = 0.75
    result = dcv.evaluate(data, base=tmp_path)
    assert result["status"] == "NO_VERDICT"
    factor = next(r for r in result["factors"] if r["factor"] == fid)
    assert f"{key} read 0.75, expected" in factor["sequences"][SEQS[1]]["reason"]


@pytest.mark.parametrize("defect", ["omitted", "false_skip", "wrong_display"])
def test_lfo_selection_covers_the_watched_shapes_in_the_planned_scene(tmp_path, defect):
    fid = "lfo_random_s0"
    data = good_shards(tmp_path, fid)
    rb = data["variants"][fid][SEQS[0]]["readback"]
    key = "s0.lfo1.shape"
    if defect == "omitted":
        del rb["declared"][key]
    elif defect == "false_skip":
        rb["declared"][key]["skipped"] = "not a random source"
    else:
        rb["declared"][key]["display_after_settle"] = "Other"
    result = dcv.evaluate(data, base=tmp_path)
    assert result["status"] == "NO_VERDICT" and result["conclusion"] is None
    factor = next(r for r in result["factors"] if r["factor"] == fid)
    assert key in factor["sequences"][SEQS[0]]["reason"]


def test_settle_changes_common_to_original_and_variant_are_compared_at_the_same_boundary(tmp_path):
    data = good_shards(tmp_path, "drift_all_osc")
    for runs in data["variants"].values():
        for row in runs.values():
            row["readback"]["candidates_after_settle"]["s0.o0.p3"] = 8.0
    assert dcv.evaluate(data, base=tmp_path)["contributing_factors"] == ["drift_all_osc"]
    original = data["variants"]["original"][SEQS[0]]
    first = copy.deepcopy(original["readback"])
    first["candidates_after_settle"]["s0.o0.p3"] = 9.0
    renders = original["readbacks"][0]["renders"]
    original["readbacks"] = [{"renders": renders[:1], "readback": first},
                             {"renders": renders[1:], "readback": original["readback"]}]
    result = dcv.evaluate(data, base=tmp_path)
    assert result["status"] == "NO_VERDICT"
    assert any("settled original" in limit and "s0.o0.p3" in limit for limit in result["limits"])


@pytest.mark.parametrize("unapplied", [1, 45])
def test_drift_is_checked_on_every_render_not_only_the_last(tmp_path, unapplied):
    shards = good_shards(tmp_path, "drift_all_osc")
    good = drift_entry(1)["readback"]
    bad = drift_entry(1, effective=False)["readback"]
    calls = []

    def render(off):
        calls.append(off)
        return audio(0), bad if len(calls) <= unapplied else good

    for q in SEQS:
        calls.clear()
        rec = {"sequence": q}
        dcv.render_observations(rec, render, lambda: None)
        original = shards["variants"]["original"][q]["readback"]
        for side in ("candidates_before", "candidates_after"):
            original[side].update(good["candidates_before"])
        assert rec["readback"] == good and len(rec["readbacks"]) == 2
        shards["variants"]["drift_all_osc"][q] = rec
    result = dcv.evaluate(shards, dcv.plan(), tmp_path)
    assert result["status"] == "NO_VERDICT"
    row = next(r for r in result["factors"] if r["factor"] == "drift_all_osc")
    observed = row["sequences"][SEQS[0]]
    assert "wet bus, gate repetition 1" in observed["reason"]
    assert observed["readbacks"] and observed["dry"]


@pytest.mark.parametrize("who", ["variant", "original"])
def test_last_readback_alone_cannot_identify_a_factor(tmp_path, who):
    fid = dcv.build_variants()[1]["id"]
    shards = good_shards(tmp_path, fid)
    name = fid if who == "variant" else "original"
    del shards["variants"][name][SEQS[0]]["readbacks"]
    result = dcv.evaluate(shards, dcv.plan(), tmp_path)
    assert result["status"] == "NO_VERDICT" and fid in result["incomplete_factors"]


@pytest.mark.parametrize("defect", ["dependent_change", "original_baseline", "variant_baseline"])
def test_drift_attribution_uses_all_watched_states(tmp_path, defect):
    data = good_shards(tmp_path, "drift_all_osc")
    for seq in SEQS:
        subject = "original" if defect == "original_baseline" else "drift_all_osc"
        row = data["variants"][subject][seq]
        last = row["readback"]
        early = copy.deepcopy(last)
        if defect == "dependent_change":
            early["candidates_after"]["s0.o0.type"] = 1.0
        else:
            name = "s0.drift" if subject == "original" else "s0.o0.type"
            early["candidates_before"][name] = early["candidates_after"][name] = 0.0
        renders = row["readbacks"][0]["renders"]
        row["readbacks"] = [{"readback": early, "renders": renders[:-1]},
                            {"readback": last, "renders": renders[-1:]}]
    plan = dcv.plan()
    write_run(tmp_path, plan, data)
    result = dcv.assemble(plan, base=tmp_path)
    assert result["batch_binding"]["status"] == "PASS"
    assert result["status"] == "NO_VERDICT" and result["conclusion"] is None
    assert "contributing_factors" not in result
    drift = next(r for r in result["factors"] if r["factor"] == "drift_all_osc")
    for seq, observed in drift["sequences"].items():
        assert observed["dry"] == data["variants"]["drift_all_osc"][seq]["dry"]
        assert observed["readbacks"] == data["variants"]["drift_all_osc"][seq]["readbacks"]
        assert result["original"][seq]["readbacks"] == data["variants"]["original"][seq]["readbacks"]
        if defect == "dependent_change":
            assert observed["isolation"]["loader_dependent_changes"] == ["s0.o0.type"]
            assert observed["isolation"]["dependent_changes_by_group"] == [{
                "first_render": {"phase": "gate", "bus": "wet", "rep": 1},
                "parameters": ["s0.o0.type"]}]
            assert any("s0.o0.type" in limit for limit in result["limits"])
        else:
            assert "wet bus, gate repetition 1" in observed["reason"]


def test_watched_changes_include_added_and_removed_handles(tmp_path):
    data = good_shards(tmp_path, "drift_all_osc")
    row = data["variants"]["drift_all_osc"][SEQS[0]]
    first = copy.deepcopy(row["readback"])
    first["candidates_after"]["new.slot"] = 1.0
    del row["readback"]["candidates_after"]["s0.o0.type"]
    renders = row["readbacks"][0]["renders"]
    row["readbacks"] = [{"readback": first, "renders": renders[:1]},
                        {"readback": row["readback"], "renders": renders[1:]}]
    result = dcv.evaluate(data, base=tmp_path)
    assert result["status"] == "NO_VERDICT"
    drift = next(r for r in result["factors"] if r["factor"] == "drift_all_osc")
    assert drift["sequences"][SEQS[0]]["isolation"]["loader_dependent_changes"] == [
        "new.slot", "s0.o0.type"]


@pytest.mark.parametrize("defect", ["unreadable", "unbound_summary", "duplicate_rep", "missing_rep"])
def test_incomplete_render_state_refuses_attribution(tmp_path, defect):
    data = good_shards(tmp_path, "drift_all_osc")
    row = data["variants"]["drift_all_osc"][SEQS[0]]
    group = row["readbacks"][0]
    if defect == "unreadable":
        for variant in ("original", "drift_all_osc"):
            rb = data["variants"][variant][SEQS[0]]["readback"]
            rb["candidates_before"]["s0.o0.type"] = rb["candidates_after"]["s0.o0.type"] = "unreadable"
    elif defect == "unbound_summary":
        row["readback"] = copy.deepcopy(group["readback"])
        row["readback"]["candidates_after"]["s0.o0.type"] = 1.0
    elif defect == "duplicate_rep":
        group["renders"][-1] = group["renders"][0]
    else:
        group["renders"].pop()
    result = dcv.evaluate(data, base=tmp_path)
    assert result["status"] == "NO_VERDICT" and result["conclusion"] is None
    drift = next(r for r in result["factors"] if r["factor"] == "drift_all_osc")
    observed = drift["sequences"][SEQS[0]]
    assert observed["status"] == "NO_VERDICT" and observed["dry"] == row["dry"]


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
import coordinator
try:
    import numpy as np
except ImportError:  # the check-shard subcommands run under the system python
    np = None


def fake_render(shard, plan, out):
    job = shard["job_id"]
    with open("reports/sxt-012/diagnostics/novuo/calls.txt", "a") as f:
        f.write(job + "\\n")
    defect = os.environ.get("FAKE_DEFECT") if job == "novuo:original:seq-poly-8-v1" else None
    if defect == "crash":
        print("simulated shard failure", file=sys.stderr)
        sys.exit(3)
    if defect == "silent":
        return
    os.makedirs(os.path.dirname(os.path.dirname(out)), exist_ok=True)
    record = {k: v for k, v in shard.items() if k != "output"}

    def samples(off):
        return np.array([[0.5], [0.25]], dtype="<f4"), {}

    original = "original_wet_dir" in shard
    if shard["kind"] == "positive_control":
        rows = []
        for slug in coordinator.POSITIVE_CONTROLS:
            seq = coordinator.POSITIVE_CONTROL_SEQ
            with open(f"reports/SXT-028c/fixtures/{slug}__{seq}.json") as f:
                sha = json.load(f)["wet"]["sha256"]
            rows.append({"slug": slug, "sequence": seq, "gate_3x": "PASS",
                         "committed_wet_sha256": sha, "rederived_wet_sha256": sha,
                         "byte_identical": True})
        record.update(status="PASS", rows=rows)
    elif original:
        coordinator.write_original_shard(record, shard, out, samples, lambda: None)
    else:
        coordinator.render_observations(record, samples, lambda: None)
    if defect == "wrong_job":
        record["job_id"] = "other"
    if defect == "wrong_sequence":
        record["sequence"] = "other"
    if defect == "failed":
        record["status"] = "FAIL"
    if defect == "no_observations":
        del record["gate_3x"], record["dry"], record["wet"]
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        f.write("{" if defect == "malformed" else json.dumps(record))
    if defect == "no_wet_reference":
        os.remove(os.path.join(shard["original_wet_dir"], coordinator.wet_filenames()[0]))


coordinator.render_shard = fake_render
sys.exit(coordinator.main())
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
    shutil.copytree(Path(REPO, "reports/SXT-028c/fixtures"),
                    root / "reports/SXT-028c/fixtures",
                    ignore=shutil.ignore_patterns("*.f32*", "*.wav"))
    shutil.copyfile(dcv.__file__, root / "tools/coordinator.py")
    (root / "tools/diagnose_carrier_variation.py").write_text(FAKE_TOOL)
    shutil.copyfile(BATCH, root / "tools/diagnose_carrier_variation_batch.sh")
    (root / "tools/diagnose_carrier_variation_batch.sh").chmod(0o755)
    (root / ".gitignore").write_text("oracle/build/\n")
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@x"]
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "fake job tree"], check=True)
    plan = dcv.plan()
    (root / NOVUO / "plan.json").write_text(json.dumps(plan))
    return root, plan


def run_batch(root, *args, env=None, defect=""):
    import subprocess
    import sys
    e = dict(os.environ, EDA_JOB_DIR=str(root.parent / "work"),
             RS_COMMIT="c0ffee", RS_SRC_SHA256="ab" * 32, RS_SYNTHETIC_HEAD="1",
             FAKE_PYTHON=sys.executable, FAKE_DEFECT=defect)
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
    assert log["summary"] == {"shards_attempted": 43, "shards_failed": 0, "status": "PASS"}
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
    root, plan = fake_job_tree(tmp_path)
    jobs = [sh["job_id"] for sh in plan["shards"][:3]]
    p, log = run_batch(root, *jobs, defect="crash")
    assert p.returncode == 1 and "1 of 3 shard(s) failed" in p.stderr
    assert log["status"] == "FAIL"
    assert log["summary"] == {"shards_attempted": 3, "shards_failed": 1, "status": "FAIL"}
    rows = {s["job_id"]: s for s in log["shards"]}
    bad = rows["novuo:original:seq-poly-8-v1"]
    assert bad["exit_code"] == 3 and bad["output_sha256"] is None
    assert "simulated shard failure" in bad["log_tail"]
    # every other shard still ran and still published its output
    assert len(log["shards"]) == 3
    assert all(row["exit_code"] == 0 for row in rows.values() if row is not bad)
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


@pytest.mark.parametrize("defect", ["silent", "wrong_job", "wrong_sequence", "malformed", "failed", "stale",
                                    "no_observations", "no_wet_reference"])
def test_batch_requires_a_fresh_matching_record_even_on_exit_zero(tmp_path, defect):
    root, plan = fake_job_tree(tmp_path)
    shard = plan["shards"][2]
    path = root / shard["output"]
    if defect == "stale":
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(dict(shard, status="PASS")))
        original = path.read_bytes()
    p, log = run_batch(root, shard["job_id"], "positive-controls", defect=defect)
    assert p.returncode == 1 and log["status"] == "FAIL"
    control, bad = log["shards"]
    assert control["output_sha256"] and bad["output_sha256"] is None
    assert bad["exit_code"] != 0 and log["summary"]["shards_failed"] == 1
    if defect == "stale":
        assert path.read_bytes() == original
        assert "pre-existing" in bad["log_tail"]


@pytest.mark.parametrize("defect", ["malformed", "empty", "truncated", "duplicate"])
def test_batch_refuses_invalid_plan_before_install_or_render(tmp_path, defect):
    root, plan = fake_job_tree(tmp_path)
    path = root / NOVUO / "plan.json"
    plan["shards"] = {"empty": [], "truncated": plan["shards"][:-1],
                      "duplicate": plan["shards"] * 2}.get(defect)
    path.write_text("{" if defect == "malformed" else json.dumps(plan))
    p, log = run_batch(root)
    assert p.returncode != 0 and log["status"] == "BLOCKED"
    assert log["shards"] == [] and log["oracle_install"] is None
    assert not (root / NOVUO / "calls.txt").exists()


def test_batch_job_argument_selects_a_plan_subset_in_plan_order(tmp_path):
    root, plan = fake_job_tree(tmp_path)
    first, second = (sh["job_id"] for sh in plan["shards"][:2])
    p, log = run_batch(root, second, first)
    assert p.returncode == 0 and log["summary"]["shards_attempted"] == 2
    assert [s["job_id"] for s in log["shards"]] == [first, second]


@pytest.mark.parametrize("jobs", [("novuo:not-in-plan:x",), ("positive-controls",) * 2])
def test_batch_rejects_invalid_selection(tmp_path, jobs):
    root, _ = fake_job_tree(tmp_path)
    p, log = run_batch(root, *jobs)
    assert p.returncode != 0 and log["status"] == "BLOCKED"
    assert log["shards"] == []


def test_batch_retry_preserves_the_first_log_and_shard(tmp_path):
    root, _ = fake_job_tree(tmp_path)
    job = "positive-controls"
    p, log = run_batch(root, job)
    assert p.returncode == 0 and log["status"] == "PASS"
    files = [root / NOVUO / "batch-shard-log.json", root / log["shards"][0]["output"]]
    original = [path.read_bytes() for path in files]
    assert hashlib.sha256(original[1]).hexdigest() == log["shards"][0]["output_sha256"]
    p, _ = run_batch(root, job)
    assert p.returncode != 0
    assert [path.read_bytes() for path in files] == original
    assert (root / NOVUO / "calls.txt").read_text().splitlines() == [job]


@pytest.fixture
def staged_revisions(tmp_path):
    import shutil
    import subprocess

    root = tmp_path / "repo"
    root.mkdir()
    files = [
        ".gitignore", "refusal.py", "tools/diagnose_carrier_variation.py",
        "tools/diagnose_carrier_variation_batch.sh", "tools/diagnose_carrier_variation_stage.sh",
        "tools/render_fx_fixtures.py", "tools/render_reverb2_fixtures.py",
        "oracle/manifest.json", "oracle/oracle_common.py", "oracle/fetch-and-build.sh",
        "fixtures/render_fixture.py", "fixtures/sequences/seq-poly-8-v1.json",
        *(f"reports/SXT-028c/fixtures/{slug}__seq-poly-8-v1.json"
          for slug in dcv.POSITIVE_CONTROLS),
    ]
    for rel in files:
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(REPO, rel), dest)

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    def commit(message):
        git("add", "-f", ".")
        git("-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", message)
        return git("rev-parse", "HEAD")

    git("init", "-q")
    plan_path = root / NOVUO / "plan.json"
    plan_path.parent.mkdir(parents=True)
    manifest_path = root / "oracle/manifest.json"
    manifest = json.loads(manifest_path.read_text())
    pin = manifest["prebuilt"]["linux-x86_64"]
    store = tmp_path / "store"
    store.mkdir()
    artifact = b"historical prebuilt"
    pin.update(artifact="historical.tar.gz", sha256=hashlib.sha256(artifact).hexdigest())
    (store / pin["artifact"]).write_bytes(artifact)
    manifest_path.write_text(json.dumps(manifest))
    plan_path.write_text(json.dumps(dict(dcv.plan(), shards=[])))
    broken = commit("empty plan")
    plan_path.write_text(json.dumps(dcv.plan()))
    valid = commit("complete plan")
    pin.update(artifact="current.tar.gz", sha256="0" * 64)
    manifest_path.write_text(json.dumps(manifest))
    commit("new pin")

    output = tmp_path / "archive.tar.gz"

    def stage(revision, location=store):
        return subprocess.run([root / "tools" / Path(STAGE).name, output, "--commit", revision],
                              env=dict(os.environ, ORACLE_PREBUILT_URL=str(location)),
                              capture_output=True, text=True)

    return stage, valid, broken, store / "historical.tar.gz", output


def test_stage_validates_the_selected_commit_before_publishing(staged_revisions):
    import tarfile
    stage, valid, broken, path, output = staged_revisions
    result = stage(broken)
    assert result.returncode != 0 and "differs from plan()" in result.stderr
    assert not output.exists() and "Submit" not in result.stdout
    result = stage(valid, path.with_suffix(".absent"))
    assert result.returncode == 2 and "prebuilt oracle not found" in result.stderr
    assert not output.exists()
    result = stage(valid[:12])
    assert result.returncode == 0 and valid in result.stdout, result.stderr
    with tarfile.open(output) as archive:
        assert archive.extractfile("./oracle/build/prebuilt/historical.tar.gz").read() == path.read_bytes()
        staged = json.load(archive.extractfile("./oracle/manifest.json"))
        assert staged["prebuilt"]["linux-x86_64"]["artifact"] == "historical.tar.gz"
        assert json.load(archive.extractfile(f"./{NOVUO}/plan.json")) == dcv.plan()
    before = output.read_bytes()
    path.write_bytes(b"wrong artifact")
    result = stage(valid)
    assert result.returncode != 0 and "sha256 mismatch" in result.stderr
    assert output.read_bytes() == before and "Submit" not in result.stdout


@pytest.mark.parametrize("form", ["file", "file_uri", "directory_uri", "https", "http"])
def test_stage_fetches_the_selected_artifact_from_private_store(staged_revisions, form, monkeypatch):
    import tarfile
    stage, valid, _, path, output = staged_revisions
    if form in ("https", "http"):
        # Exercise curl's request locally. Only the transport is doubled.
        url = f"{form}://store.invalid/private/"
        curl = path.parent / "curl"
        curl.write_text('#!/bin/sh\n[ "$1" = -fsSL ] && [ "$2" = -o ] && '
                        '[ "$4" = "$EXPECTED_URL" ] || exit 1\ncp -- "$SOURCE" "$3"\n')
        curl.chmod(0o755)
        monkeypatch.setenv("PATH", str(path.parent) + os.pathsep + os.environ["PATH"])
        monkeypatch.setenv("EXPECTED_URL", url + path.name)
        monkeypatch.setenv("SOURCE", str(path))
        location = url
    else:
        location = {"file": path, "file_uri": path.as_uri(), "directory_uri": path.parent.as_uri()}[form]
    result = stage(valid, location)
    assert result.returncode == 0, result.stderr
    with tarfile.open(output) as archive:
        assert archive.extractfile("./oracle/build/prebuilt/" + path.name).read() == path.read_bytes()
    before = output.read_bytes()
    path.write_bytes(b"incorrect bytes")
    result = stage(valid, location)
    assert result.returncode != 0 and "sha256 mismatch" in result.stderr
    assert output.read_bytes() == before and "Submit" not in result.stdout
