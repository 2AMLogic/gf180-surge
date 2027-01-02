"""Regression tests for the #947 diagnostics (engine doubles only).

They establish what the tools refuse, not anything about the native engine:
  oracle/requalify_host.py             identity, case-set and control gates
  model/voice/diagnose_bells_voice.py  cut probe, PCM conversion, finite JSON
"""

import contextlib
import copy
import importlib.util
import json
import os
import sys
import types
import wave

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in ("oracle", "model/voice"):
    sys.path.insert(0, os.path.join(REPO, _p))

import oracle_common as oc  # noqa: E402

_reexec = oc.reexec_under_pinned_python
import requalify_host as rq  # noqa: E402

oc.reexec_under_pinned_python = _reexec     # the tool disables it at import
import diagnose_bells_voice as dbv  # noqa: E402
from model.integration import compare_integration as ci  # noqa: E402

RECORDS = os.path.join(REPO, "reports", "oracle-requalification")
MANIFEST = rq.load_json("oracle/manifest.json")


def record(name):
    """Simulate complete identity for testing the gates beyond BLOCKED."""
    with open(os.path.join(RECORDS, name), encoding="utf-8") as f:
        rec = json.load(f)
    pins = MANIFEST["submodules"] + MANIFEST["nested_submodules_observed"]
    rec["build"]["submodules"] = {m["path"]: m["commit"] for m in pins}
    for row in rec["results"]:
        row["surgepy_module_sha256"] = rec["build"]["surgepy_module_sha256"]
    return rec["build"], rec["results"]


@pytest.fixture(scope="module")
def cases():
    return rq.collect_cases()[0]


@pytest.fixture
def good():
    return record("arm64-macos27-sdk26.5.json")


@pytest.fixture
def control():
    return record("control-fp-contract-off.json")


def verdict(identity, cases, results):
    return rq.grade(identity, cases, results, MANIFEST)[0]


def test_complete_matching_run_passes(good, cases):
    assert len(cases) == 50
    assert verdict(good[0], cases, good[1]) == "PASS"
    assert rq.expectation_problems("PASS", "PASS", *good) == []


@pytest.mark.parametrize("name", ["arm64-macos27-sdk26.5.json",
                                  "arm64-macos27-sdk27.3-target13.json",
                                  "control-fp-contract-off.json"])
def test_original_mac_records_remain_blocked(name, cases):
    rec = rq.load_json(os.path.join(RECORDS, name))
    status, why = rq.grade(rec["build"], cases, rec["results"], MANIFEST)
    assert status == "BLOCKED"
    assert "submodules: missing" in why and any("worker" in reason for reason in why)


@pytest.mark.parametrize("key,value", [
    ("engine_commit", "UNKNOWN (CalledProcessError)"), ("engine_commit", "0" * 40),
    ("engine_tree_clean", False), ("delay_effect_tu_flags", None), ("fp_contract", "UNKNOWN"),
    ("surgepy_module_sha256", None), ("surgepy_module_sha256", "g" * 64),
    ("surgepy_module_sha256", "a" * 63), ("clang", "UNKNOWN (FileNotFoundError)"),
    ("engine_version_string", None), ("engine_version_string", "1.4.sxt037-tap.ff8b4dba4"),
    ("submodules", {}), ("surgepy_module", "surgepy.cpython-311-x86_64-linux-gnu.so")])
def test_missing_or_wrong_identity_is_blocked(good, cases, key, value):
    identity = dict(good[0], **{key: value})
    assert rq.identity_problems(identity, MANIFEST)
    assert verdict(identity, cases, good[1]) == "BLOCKED"


@pytest.mark.parametrize("path", ["libs/sst/sst-effects", "libs/sst/sst-plugininfra/libs/miniz"])
def test_one_drifted_submodule_is_blocked(good, cases, path):
    identity = copy.deepcopy(good[0])
    identity["submodules"][path] = "0" * 40
    assert verdict(identity, cases, good[1]) == "BLOCKED"
    del identity["submodules"][path]
    assert verdict(identity, cases, good[1]) == "BLOCKED"


def test_submodule_heads_rejects_uninitialised(monkeypatch):
    a, b, c = "a" * 40, "b" * 40, "c" * 40
    # _run strips its output, so the first line has lost its leading space.
    def status(argv):
        assert argv[-3:] == ["submodule", "status", "--recursive"]
        return f"{a} libs/x (v1)\n-{b} libs/y\n+{c} libs/x/z (v2)"

    monkeypatch.setattr(rq, "_run", status)
    heads = rq.submodule_heads()
    assert heads["libs/x"] == a and heads["libs/x/z"] == c
    assert heads["libs/y"].startswith("UNKNOWN")


def test_worker_import_must_match_parent_live_and_on_regrade(monkeypatch, good, cases):
    monkeypatch.setattr(rq.rf, "import_surgepy", object)
    monkeypatch.setattr(oc, "binding_provenance", lambda _: {"module_sha256": "b" * 64})
    with pytest.raises(rq.Refuse, match="worker module"):
        rq.run_case(cases[0], good[0]["surgepy_module_sha256"])
    good[1][0]["surgepy_module_sha256"] = "b" * 64
    assert verdict(good[0], cases, good[1]) == "BLOCKED"


def test_omitted_stereo_sidecars_are_no_verdict(good, cases):
    mono = [c for c in cases if c["kind"] == "mono"]
    rows = [r for r in good[1] if r["id"].startswith("sxt-012/")]
    assert len(rows) == 40
    assert verdict(good[0], mono, rows) == "NO_VERDICT"
    assert verdict(good[0], cases, rows) == "NO_VERDICT"


@pytest.mark.parametrize("source", ["good", "control"])
@pytest.mark.parametrize("slug", ["fm_bass_copy", "dexie"])
def test_equal_count_fm_bass_substitution_for_dexie(request, cases, source, slug):
    identity, rows = request.getfixturevalue(source)

    def substitute(items):
        # Copy both buses and their hashes. Try a new ID and a false Dexie label.
        out = [r for r in items if not r["id"].startswith("sxt-023/dexie__")]
        out.extend(dict(r, id=r["id"].replace("fm_bass_1", slug)) for r in items
                   if r["id"].startswith("sxt-023/fm_bass_1__"))
        return out

    substituted, rendered = substitute(cases), substitute(rows)
    assert len(substituted) == len(rendered) == 50
    assert verdict(identity, substituted, rendered) == "NO_VERDICT"
    if slug != "dexie" and source == "control":
        assert rq.expectation_problems("FAIL", "FAIL", identity, rendered)


@pytest.mark.parametrize("field", ["sequence", "sequence_sha256", "blob", "preset"])
def test_wrong_binding_is_no_verdict(good, cases, field):
    changed = copy.deepcopy(cases)
    dexie = next(c for c in changed if c["id"].startswith("sxt-023/dexie__"))
    dexie[field] = cases[0][field]
    assert verdict(good[0], changed, good[1]) == "NO_VERDICT"


def test_status_field_is_not_trusted(good, cases):
    good[1][0]["rendered_sha256"] = ["0" * 64] * 3
    assert good[1][0]["status"] == "PASS"
    assert verdict(good[0], cases, good[1]) == "FAIL"


def test_nonrepeatable_row_is_not_a_failure_control(good, cases):
    good[1][0]["rendered_sha256"][1] = "0" * 64
    v = verdict(good[0], cases, good[1])
    assert v == "NO_VERDICT"
    assert rq.expectation_problems("FAIL", v, *good)


def test_failure_control_needs_the_flag_and_every_delay_bus(good, control, cases):
    assert verdict(control[0], cases, control[1]) == "FAIL"
    assert rq.expectation_problems("FAIL", "FAIL", *control) == []
    default_build = dict(control[0], fp_contract="not given on the command line (clang default)")
    assert rq.expectation_problems("FAIL", "FAIL", default_build, control[1])
    row = next(r for r in control[1] if r["id"].startswith("sxt-023/dexie") and
               r["id"].endswith("/wet"))
    row["rendered_sha256"] = [row["recorded_sha256"]] * 3
    assert rq.expectation_problems("FAIL", "FAIL", *control)


@pytest.mark.parametrize("flags", [["-O3"], ["-ffp-contract=off", "-ffp-contract=on"],
                                   ["-ffp-contract=off", "-ffast-math"], "-ffp-contract=off"])
def test_control_rejects_inconsistent_realised_flags(control, cases, flags):
    control[0]["delay_effect_tu_flags"] = flags
    assert control[0]["fp_contract"] == "off"
    assert verdict(control[0], cases, control[1]) == "BLOCKED"
    assert rq.expectation_problems("FAIL", "FAIL", *control)


@pytest.mark.parametrize("bad", [None, "", "a" * 63, "x" * 64, ["a" * 64]])
def test_invalid_delay_hashes_are_not_a_failure_control(control, cases, bad):
    for row in control[1]:
        if row["id"] in rq.DELAY_WET:
            row["rendered_sha256"] = [bad] * 3
    assert verdict(control[0], cases, control[1]) == "NO_VERDICT"
    assert rq.expectation_problems("FAIL", "FAIL", *control)


@pytest.mark.parametrize("invalid,exit_code", [("null_hash", 1), ("nonfinite_metric", 2)])
def test_regrade_refuses_invalid_control(monkeypatch, tmp_path, control, invalid, exit_code):
    row = next(r for r in control[1] if r["id"] in rq.DELAY_WET)
    if invalid == "null_hash":
        row["rendered_sha256"] = [None] * 3
    else:
        row["difference"]["rms"] = float("nan")
    path = tmp_path / "control.json"
    path.write_text(json.dumps({"build": control[0], "results": control[1]}))
    monkeypatch.setattr(sys, "argv", ["requalify_host.py", "--regrade", str(path),
                                      "--expect", "FAIL"])
    assert rq.main() == exit_code


@pytest.mark.parametrize("kind,invalid", [("mono", np.inf), ("stereo", np.nan)])
def test_nonfinite_render_refused_before_comparison(monkeypatch, cases, kind, invalid):
    case = cases[0] if kind == "mono" else next(c for c in cases if c["id"] in rq.DELAY_WET)
    monkeypatch.setattr(rq.rf, "import_surgepy", object)
    monkeypatch.setattr(oc, "binding_provenance", lambda _: {"module_sha256": "a" * 64})
    monkeypatch.setattr(oc, "git_blob_sha1", lambda _: case["blob"])
    buf = np.full((2, 32), invalid, dtype=np.float32)
    monkeypatch.setattr(rq.rf, "render_bus", lambda *a, **kw: (buf[0], {}))
    monkeypatch.setattr(rq.rfx, "render_bus_stereo", lambda *a, **kw: (buf, ["b" * 64], {}))
    with pytest.raises(rq.Refuse, match="non-finite"):
        rq.run_case(case, "a" * 64)


# ---- diagnose_bells_voice -------------------------------------------------

class Engine:
    """Responds to the scene low cut only, like the recorded observation."""
    load_ok, ignore, fx_stuck = True, (), False

    def __init__(self):
        self.v = {f"fx{i}": 6.0 for i in range(16)}
        self.v.update({f"osc{o}p{p}": -72.0 if p == 3 else 70.0 for o in range(3)
                       for p in range(7)}, lowcut=-72.0)

    def loadPatch(self, _path):
        return self.load_ok

    def getPatch(self):
        return {"fx": [{"type": f"fx{i}"} for i in range(16)],
                "scene": [{"osc": [{"p": [f"osc{o}p{p}" for p in range(7)]} for o in range(3)],
                           "lowcut": "lowcut"}]}

    def setParamVal(self, p, x):
        if not (p in self.ignore or (self.fx_stuck and p == "fx3")):
            self.v[p] = float(x)

    def getParamVal(self, p):
        return self.v[p]

    def createMultiBlock(self, n):
        return np.zeros((2, n * 32), dtype=np.float32)

    def processMultiBlock(self, buf):
        buf[:] = 0.25 + self.v["lowcut"] / 1000

    def allNotesOff(self):
        pass

    def playNote(self, *_a):
        pass


@pytest.fixture
def probe(monkeypatch):
    def run(**attrs):
        cls = type("E", (Engine,), attrs)
        sp = types.SimpleNamespace(createSurge=lambda _sr: cls(), getVersion=lambda: "double")
        fake_oc = types.SimpleNamespace(git_blob_sha1=lambda _p: "b" * 40,
                                        binding_provenance=lambda _m: {"module_sha256": "a" * 64})
        monkeypatch.setattr(dbv, "engine", lambda: (fake_oc, None, None, sp))
        monkeypatch.setattr(dbv, "preset_path", lambda _oc: "x.fxp")
        return dbv.probe_cuts()
    return run


def test_probe_records_readback_and_module(probe):
    out = probe()
    assert out["surgepy_module_sha256"] == "a" * 64 and out["preset_blob_sha1"] == "b" * 40
    row = out["parameters"]["osc1_lowcut_to_20"]
    assert row == {"effect": "INERT", "readback": {"before": -72.0, "set": 20.0, "after": 20.0}}
    assert out["parameters"][dbv.PROBE_CONTROL]["effect"] == "CHANGES_RENDER"


@pytest.mark.parametrize("attrs,why", [
    ({"load_ok": False}, "loadPatch"), ({"ignore": ("osc1p3",)}, "did not land"),
    ({"fx_stuck": True}, "read back Off"),
    ({"processMultiBlock": lambda self, buf: buf.fill(0.25)}, "control parameter")])
def test_probe_refuses_an_experiment_that_did_not_run(probe, attrs, why):
    with pytest.raises(SystemExit, match=why):
        probe(**attrs)


def test_preset_blob_is_checked(tmp_path):
    fake = types.SimpleNamespace(engine_dir=lambda: str(tmp_path), git_blob_sha1=lambda _p: "0" * 40)
    with pytest.raises(SystemExit, match="blob"):
        dbv.preset_path(fake)


# ---- probe_sine_cuts ------------------------------------------------------

@pytest.fixture
def cut_probe(monkeypatch):
    """The module over an engine double, and a factory for its faults."""
    path = os.path.join(REPO, "model", "voice", "probe_sine_cuts.py")
    spec = importlib.util.spec_from_file_location("probe_sine_cuts", path)
    module = importlib.util.module_from_spec(spec)
    with monkeypatch.context() as ctx:
        ctx.setattr(oc, "reexec_under_pinned_python", lambda _: None)
        spec.loader.exec_module(module)
    want = module.expected_state()["stored"]

    def fault(flags=want[0], lowcut=-60.0, **attrs):
        class E(Engine):
            def __init__(self):
                super().__init__()
                self.v.update({f"osc{o}p3": lowcut for o in range(3)})

            def releaseNote(self, *_a):
                pass
        for k, v in attrs.items():
            setattr(E, k, v)
        monkeypatch.setattr(module.pd, "read_flags", lambda *_a: (flags, 0))
        return types.SimpleNamespace(createSurge=lambda _sr: E(), getVersion=lambda: "double")
    return module, want, fault


def test_cut_probe_accepts_the_intended_dry_state(cut_probe):
    module, want, fault = cut_probe
    out, flags, slope, cuts = module.engine_render(fault(), "x.fxp", want)
    assert len(out) == module.FRAMES and (flags, slope, cuts) == (want[0], 0, want[1])
    active = module.expected_state()["cuts_active"]
    assert active[1] == [[-12.0, 24.0]] * 3
    assert not any(active[0].values()) and all(want[0][k] for k in module.CUT_FLAGS)


@pytest.mark.parametrize("fault,why", [
    ({"fx_stuck": True}, "read back Off"),
    ({"load_ok": False}, "loadPatch"),
    ({"lowcut": -59.0}, "cut settings"),
    ({"flags": {"osc1_lowcut": False}}, "cut settings")])
def test_cut_probe_refuses_an_unintended_state(cut_probe, fault, why):
    module, want, make = cut_probe
    with pytest.raises(SystemExit, match=why):
        module.engine_render(make(**fault), "x.fxp", want)


@pytest.mark.parametrize("blob_ok,why", [(False, "blob"), (True, "loadPatch")])
def test_cut_probe_checks_the_blob_and_the_first_load(monkeypatch, tmp_path, cut_probe, blob_ok, why):
    module, _want, make = cut_probe
    blob = rq.load_json(dbv.SIDECAR)["preset"]["census_blob_sha1"] if blob_ok else "0" * 40
    monkeypatch.setattr(oc, "git_blob_sha1", lambda _p: blob)
    monkeypatch.setattr(oc, "apply_engine_env", lambda: None)
    monkeypatch.setattr(oc, "import_surgepy", lambda: make(load_ok=False))
    out = tmp_path / "probe.json"
    monkeypatch.setattr(sys, "argv", ["probe_sine_cuts.py", "--out", str(out)])
    with pytest.raises(SystemExit, match=why):
        module.main()
    assert not out.exists()


def test_committed_cut_probe_records_what_it_read_back():
    rec = rq.load_json("reports/SXT-946/artifacts/cut-activation-probe.json")
    engine = rq.load_json("reports/bells-voice-diagnosis/engine-cut-probe.json")["result"]
    for key in ("preset_blob_sha1", "fx_types_readback", "surgepy_module_sha256"):
        assert rec[key] == engine[key]


def test_pcm_matches_the_repository_writer(tmp_path):
    x = np.concatenate([np.linspace(-1.2, 1.2, 4001), [0.99999, -0.99999, 1e-5, -1e-5]])
    path = str(tmp_path / "x.wav")
    oc.write_wav_mono16(path, x, 48000)
    with contextlib.closing(wave.open(path)) as w:
        want = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    assert np.array_equal(dbv.to_pcm(x), want)
    assert not np.array_equal(np.round(np.clip(x, -1, 1) * 32767.0), want)   # the old rule


def test_engine_dry_bus_agrees_exactly_and_stays_strict_json():
    m = dbv.fixture_control()
    assert m["max_abs_diff_lsb"] == 0.0 and m["verdict"] == "PASS"
    assert m["first_note_residual_rel_db"] == -300.0
    json.dumps(m, allow_nan=False)


@pytest.mark.parametrize("candidate", ["none@21", "order+char+hp@0", "cuts+order+char+hp@28"])
def test_diagnosis_reproduces_pre_946_first_note(candidate):
    """The historical baseline and both cut settings must survive model changes."""
    rows = rq.load_json("reports/bells-voice-diagnosis/ablation.json")["result"]
    row = next(r for r in rows if r["candidate"] == candidate)
    ref = dbv.read_ref()[:dbv.FIRST_NOTE]
    blocks = (dbv.FIRST_NOTE + 31) // 32
    pcm = dbv.to_pcm(dbv.render(candidate, blocks=blocks))[:dbv.FIRST_NOTE]
    residual = dbv.residual_rel_db(ref - pcm, ref)
    assert residual == pytest.approx(row["first_note_residual_rel_db"], abs=1e-10)


def test_band_finding_does_not_claim_other_tail_checks_passed():
    t = np.arange(48000) / 48000
    ref = np.sin(2 * np.pi * 440 * t)
    tail = ci.tail_checks(ref, ref, ref * 0.5, ref * 0.5, 0)
    assert not tail["tail_rms_ok"] and not tail["decay_curve_ok"]
    assert tail["band_energy_finding"] and "PASS" not in tail["band_energy_finding"]
    assert ci.tail_status(tail) == "FAIL"
    for path in ("reports/bells-voice-diagnosis/integration-landed-voice.json",
                 "reports/bells-voice-diagnosis/integration-corrected-chain-28bit.json",
                 "reports/sxt-026a/artifacts/compare__sxt025-accept-v1.json"):
        rec = rq.load_json(path)
        assert rec["statuses"]["tail"] == ci.tail_status(rec["tail"]) == "FAIL"
        assert "PASS" not in rec["tail"]["band_energy_finding"]
        assert rec["tail"]["band_energy_worst_band"] == "16000-22000"
    engine = rq.load_json("reports/sxt-025/artifacts/compare__sxt025-accept-v1.json")
    assert ci.tail_status(engine["tail"]) == engine["statuses"]["tail"]


# ---- #317 host control ----------------------------------------------------

@pytest.fixture
def attribution(monkeypatch):
    path = os.path.join(REPO, "reports", "SXT-028e-sse", "artifacts-arm64-macos",
                        "control-attribution.py")
    spec = importlib.util.spec_from_file_location("control_attribution", path)
    module = importlib.util.module_from_spec(spec)
    with monkeypatch.context() as ctx:
        ctx.setattr(oc, "reexec_under_pinned_python", lambda _: None)
        spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("source", ["linux", "darwin"])
@pytest.mark.parametrize("key,field", [("preset", "census_blob_sha1"), ("sequence", "sha256")])
def test_attribution_requires_both_bindings(monkeypatch, attribution, source, key, field):
    linux = rq.load_json(attribution.r.CONTROL_SIDECAR)
    darwin = rq.load_json(attribution.DARWIN)
    blob = linux["preset"]["census_blob_sha1"]
    monkeypatch.setattr(oc, "git_blob_sha1", lambda _: blob)
    _, seq, inputs = attribution.verified_inputs(linux, darwin)
    assert inputs["preset_blob_sha1"] == blob and seq["id"] == attribution.SEQUENCE
    sidecar = linux if source == "linux" else darwin
    sidecar[key][field] = "0" * len(sidecar[key][field])
    with pytest.raises(rq.Refuse, match="mismatch"):
        attribution.verified_inputs(linux, darwin)


def test_attribution_pins_assets_before_render(monkeypatch, attribution, tmp_path):
    def check_environment(*args):
        assert os.environ["SURGE_DATA_HOME"] == str(tmp_path / "resources" / "data")
        raise rq.Refuse("reached render")

    monkeypatch.setenv("ORACLE_SURGE_DIR", str(tmp_path))
    monkeypatch.setenv("SURGE_DATA_HOME", "wrong")
    monkeypatch.setattr(oc, "import_surgepy", object)
    linux = rq.load_json(attribution.r.CONTROL_SIDECAR)
    monkeypatch.setattr(oc, "git_blob_sha1", lambda _: linux["preset"]["census_blob_sha1"])
    monkeypatch.setattr(attribution.r, "render_leg", check_environment)
    with pytest.raises(rq.Refuse, match="reached render"):
        attribution.main()
