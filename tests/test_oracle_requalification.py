"""Regression tests for the two #947 oracle tools (engine doubles only).

They establish what the tools refuse, not anything about the native engine:
  oracle/requalify_host.py             identity, case-set and control gates
  model/voice/diagnose_bells_voice.py  cut probe, PCM conversion, finite JSON
"""

import contextlib
import copy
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

RECORDS = os.path.join(REPO, "reports", "oracle-requalification")
MANIFEST = rq.load_json("oracle/manifest.json")


def record(name):
    """A committed record plus the submodule identity it did not capture."""
    with open(os.path.join(RECORDS, name), encoding="utf-8") as f:
        rec = json.load(f)
    rec["build"]["submodules"] = {m["path"]: m["commit"] for m in MANIFEST["submodules"]}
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
    assert verdict(good[0], cases, good[1]) == "PASS"
    assert rq.expectation_problems("PASS", "PASS", *good) == []


@pytest.mark.parametrize("key,value", [
    ("engine_commit", "UNKNOWN (CalledProcessError)"), ("engine_commit", "0" * 40),
    ("engine_tree_clean", False), ("delay_effect_tu_flags", None), ("fp_contract", "UNKNOWN"),
    ("surgepy_module_sha256", None), ("clang", "UNKNOWN (FileNotFoundError)"),
    ("submodules", {}), ("surgepy_module", "surgepy.cpython-311-x86_64-linux-gnu.so")])
def test_missing_or_wrong_identity_is_blocked(good, cases, key, value):
    identity = dict(good[0], **{key: value})
    assert verdict(identity, cases, good[1]) == "BLOCKED"


def test_one_drifted_submodule_is_blocked(good, cases):
    identity = copy.deepcopy(good[0])
    identity["submodules"]["libs/sst/sst-effects"] = "0" * 40
    assert verdict(identity, cases, good[1]) == "BLOCKED"


def test_submodule_heads_rejects_uninitialised(monkeypatch):
    a, b, c = "a" * 40, "b" * 40, "c" * 40
    # _run strips its output, so the first line has lost its leading space.
    monkeypatch.setattr(rq, "_run", lambda _argv: f"{a} libs/x (v1)\n-{b} libs/y\n+{c} libs/z (v2)")
    heads = rq.submodule_heads()
    assert heads["libs/x"] == a and heads["libs/z"] == c
    assert heads["libs/y"].startswith("UNKNOWN")


def test_omitted_stereo_sidecars_are_no_verdict(good, cases):
    mono = [c for c in cases if c["kind"] == "mono"]
    rows = [r for r in good[1] if r["id"].startswith("sxt-012/")]
    assert len(rows) == 40
    assert verdict(good[0], mono, rows) == "NO_VERDICT"
    assert verdict(good[0], cases, rows) == "NO_VERDICT"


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
