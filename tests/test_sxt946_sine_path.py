"""#946: the Sine voice path that failed Hell's Bells (finding F-48a).

Each corrected cause has a check that fails when the correction is removed.
Nothing here is a fidelity, preset-support or hardware claim.
"""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in ("model/oscillators/sine", "model/voice", "oracle", ""):
    sys.path.insert(0, os.path.join(REPO, p))

import patch_deactivation as pd  # noqa: E402
import voice_model as vm  # noqa: E402
import sine_model as sm  # noqa: E402
from tools._rtl_compile_common import has_integer_mismatch  # noqa: E402
from tools._stimulus_io import write_hex  # noqa: E402

BELLS = os.path.join(REPO, "model", "voice", "bells_inputs.json")
SWEEP = os.path.join(REPO, "model", "voice", "sweep_sine_word_length.py")
SINE_INPUTS = os.path.join(REPO, "model", "oscillators", "sine", "inputs")
ART = os.path.join(REPO, "reports", "SXT-946", "artifacts")
HAS_IVERILOG = all(shutil.which(x) for x in ("iverilog", "vvp"))


def _xml(rev, attrs=""):
    return (f'<patch revision="{rev}"><parameters>'
            f'<a_osc1_param3 type="2" value="-60.0"{attrs} />'
            f'<a_lowcut type="2" value="-72.0"{attrs} />')


def _bells(tmp_path, edit):
    with open(BELLS, encoding="utf-8") as f:
        d = json.load(f)
    edit(d)
    p = tmp_path / "bells.json"
    p.write_text(json.dumps(d))
    return str(p)


# ------------------------------------------- cause 1: which cuts the patch runs
@pytest.mark.parametrize("rev,attrs,cut,scene", [
    (9, "", True, False),
    (12, ' deactivated="0"', True, False),      # old patches: always off
    (13, ' deactivated="0"', False, False),
    (28, ' deactivated="1"', True, True),
    (28, "", True, False),
])
def test_deactivation_rule(rev, attrs, cut, scene):
    xml = _xml(rev, attrs)
    assert pd.sine_cut_deactivated(xml, "a_osc1_param3") is cut
    assert pd.scene_lowcut_deactivated(xml) is scene


def test_bells_runs_no_oscillator_cut_but_runs_the_scene_low_cut():
    inp = vm.InputsV2(BELLS)
    assert inp.sine_cuts == [(None, None)] * 3
    assert inp.scene_lowcut == -72.0


@pytest.mark.parametrize("carrier", ["badnews", "tentacles", "popcorn2k"])
def test_sxt040_carriers_run_no_oscillator_cut(carrier):
    inp = sm.Inputs(os.path.join(SINE_INPUTS, carrier + ".json"))
    osc = sm.SineOsc(inp, 60)
    assert osc.hp is None and osc.lp is None
    assert inp.scene_lowcut == -72.0


def test_a_patch_with_active_cuts_runs_them(tmp_path):
    def on(d):
        d["not_in_graphs"]["deactivated"].update(osc1_lowcut=False,
                                                 osc2_highcut=False)
        d["graph_echo"]["osc1"]["p"][3] = 0.0
    inp = vm.InputsV2(_bells(tmp_path, on))
    assert inp.sine_cuts == [(0.0, None), (None, 70.0), (None, None)]
    cut, plain = (vm.VoiceV2(i, 60, 100) for i in (inp, vm.InputsV2(BELLS)))
    assert cut.sine[0].hp is not None and cut.sine[1].lp is not None
    assert cut.sine[2].hp is None and cut.sine[2].lp is None
    dc = [1 << vm.SINE_FQ] * 64
    got, same = list(dc), list(dc)
    for _ in range(40):                 # a 440 Hz high-pass removes DC
        got, same = list(dc), list(dc)
        for v, buf in ((cut, got), (plain, same)):
            f = v.sine[0].hp
            if f is not None:
                f.process_block(buf)
    assert abs(got[-1]) < dc[0] // 1000 and same == dc


@pytest.mark.parametrize("edit", [
    lambda n: n.pop("deactivated"),
    lambda n: n["deactivated"].pop("osc3_lowcut"),
    lambda n: n["deactivated"].update(scene_lowcut="0"),
    lambda n: n.update(scene_lowcut_slope=1),
])
def test_missing_or_partial_flags_are_refused(tmp_path, edit):
    with pytest.raises(vm.Refuse):
        vm.InputsV2(_bells(tmp_path, lambda d: edit(d["not_in_graphs"])))


# ------------------------------------------------ cause 2: character filter state
def test_character_state_is_per_voice_and_per_oscillator_and_persists():
    inp = vm.InputsV2(BELLS)
    a, b = vm.VoiceV2(inp, 60, 100), vm.VoiceV2(inp, 48, 100)
    cores = a.sine + b.sine
    assert len({id(c) for c in cores}) == 6
    assert all(c.char_y == 0 for c in cores)            # starts at zero
    x = [1 << vm.SINE_FQ] * 64
    a.sine[1].char_filter(x)
    kept = a.sine[1].char_y
    assert kept == x[-1] != 0
    assert all(c.char_y == 0 for c in cores if c is not a.sine[1])
    y = [0]
    a.sine[1].char_filter(y)                            # next block continues
    assert y[0] == vm.qround_half_up(a.sine[1].char_a1 * kept, vm.SINE_FQ) != 0


# ------------------------------------------------------- cause 3: scene low cut
def test_scene_low_cut_is_a_6_875_hz_high_pass_with_no_dc():
    f = vm.SceneLowCut(-72.0)
    settled = f.process([vm.ONE] * 48000)
    assert settled[0] > 0.99 * vm.ONE and abs(settled[-1]) <= 1

    def gain(hz):
        lc, n = vm.SceneLowCut(-72.0), 48000
        y = lc.process([vm.qint(0.5 * math.sin(2 * math.pi * hz * i / 48000))
                        for i in range(2 * n)])[n:]
        return math.sqrt(2 * sum(v * v for v in y) / n) / (0.5 * vm.ONE)
    # at the corner a Q = 0.4 biquad high-pass has gain Q
    assert gain(6.875) == pytest.approx(0.4, abs=0.01)
    assert gain(1000) == pytest.approx(1.0, abs=1e-3)


def test_attacky_scene_lowcut_ablation():
    """Detect removal of the scene filter independently of the Classic
    runner's current default. #948 owns the shared runner and RTL changes."""
    pytest.importorskip("numpy")
    r = subprocess.run(
        [sys.executable, os.path.join(REPO, "model", "voice",
                                      "measure_classic_lowcut.py"),
         "--sequence", "seq-notes-repeated-v1", "--blocks", "300"],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)["result"]["seq-notes-repeated-v1"]
    assert d["without_lowcut"]["proposed_budgets"] == "FAIL"
    assert d["with_lowcut"]["proposed_budgets"] == "PASS"
    assert d["with_lowcut"]["rms_diff_dbfs"] < d["without_lowcut"]["rms_diff_dbfs"] - 20


def test_attacky_grades_before_rounding(monkeypatch):
    pytest.importorskip("numpy")
    import measure_classic_lowcut as trial

    path = os.path.join(REPO, trial.REF.format("seq-notes-repeated-v1"))
    ref, _ = trial.car.read_wav(path)
    samples = ref - 164
    samples[:len(ref) // 4] -= 1
    # -45.99859587 dBFS misses the -46 dBFS budget despite the displayed value.
    row = trial.score(ref, samples)
    assert row["rms_diff_dbfs"] == -46.0
    assert row["spectral_corr"] > trial.car.PROPOSED["spectral_corr_min"]
    assert row["proposed_budgets"] == "FAIL"

    limit = trial.car.PROPOSED["spectral_corr_min"]
    monkeypatch.setattr(trial.car, "spectral_corr", lambda *a, **kw: limit - 1e-7)
    row = trial.score(ref, ref)
    assert row["spectral_corr"] == limit
    assert row["proposed_budgets"] == "FAIL"


# ------------------------- undoing one cause fails against the engine's render
def test_undoing_cause_1_or_cause_2_fails_against_the_reference():
    """First 250 blocks (one note) against the committed engine render."""
    pytest.importorskip("numpy")
    r = subprocess.run(
        [sys.executable, SWEEP, "--blocks", "250", "--jobs", "2"]
        + [x for c in ("s28/p28", "undo-cuts", "undo-char")
           for x in ("--candidate", c)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    dB = {x["candidate"]: x["first_note_residual_rel_db"]
          for x in json.loads(r.stdout)["result"]}
    assert dB["s28/p28"] < LIMIT_DB
    assert dB["undo-cuts"] > LIMIT_DB and dB["undo-char"] > LIMIT_DB


LIMIT_DB = -20.0


def test_committed_sweep_and_verdicts():
    with open(os.path.join(ART, "word-length-sweep.json"), encoding="utf-8") as f:
        d = json.load(f)
    rows = {r["candidate"]: r for r in d["result"]}
    frozen = rows[d["frozen_candidate"]]
    assert d["frozen_candidate"] == "s28/p28" and vm.SINE_FQ == 28
    assert all(frozen["within_budget"][k]
               for k in ("max_abs_diff_lsb", "spectral_corr"))
    for c in ("undo-cuts", "undo-char"):
        assert not any(rows[c]["within_budget"].values())
    for c in ("undo-order", "undo-lowcut"):
        assert rows[c]["rms_diff_dbfs"] > frozen["rms_diff_dbfs"]
    assert rows["s21/p28"]["rms_diff_dbfs"] > frozen["rms_diff_dbfs"]
    with open(os.path.join(ART, "cut-activation-probe.json"), encoding="utf-8") as f:
        assert json.load(f)["model_follows_flags"] is True


# ------------------------------------------------------- RTL: causes 1, 2 and 3
RTL_UNDO = {
    "cuts": ("      if (cfg[SAPP][2*o])   biquad_process(o, 1'b1);\n"
             "      if (cfg[SAPP][2*o+1]) biquad_process(o, 1'b0);\n",
             "      biquad_process(o, 1'b1);\n"
             "      biquad_process(o, 1'b0);\n"),
    "char": ("        char_y[s][o] = sat32(64'(qmul28(char_y[s][o], ",
             "        char_y[s][o] = sat32(64'(qmul28(k == 0 ? 0 : char_y[s][o], "),
    "lowcut": ("      if (lc_on) bl = clamp8(scene_lowcut(bl));\n", ""),
}


@pytest.fixture(scope="module")
def short_run(tmp_path_factory):
    if not HAS_IVERILOG:
        pytest.skip("iverilog/vvp not present")
    d = tmp_path_factory.mktemp("bells")
    with open(os.path.join(REPO, "fixtures", "sequences",
                           "leaf48-smoke-bells-v1.json"), encoding="utf-8") as f:
        seq = json.load(f)
    on = next(e for e in seq["events"] if e["type"] == "note_on")
    off = next(e for e in seq["events"] if e["type"] == "note_off"
               and e["note"] == on["note"])
    seq.update(id="sxt946-short", tail_s=0.01,
               events=[{**on, "t": 0}, {**off, "t": 320}])     # 25 blocks
    (d / "seq.json").write_text(json.dumps(seq))
    r = subprocess.run(
        [sys.executable, os.path.join(REPO, "model", "voice", "run_model.py"),
         "--sequence", str(d / "seq.json"), "--inputs", BELLS,
         "--out-dir", str(d)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    # Give both the clean RTL and the unconditional-cut mutant the actual
    # dormant coefficients. The normal runner zeros these six unused banks.
    # Keep the mask off and the model trace unchanged.
    init = d / "rtl" / "init.hex"
    words = [int(w, 16) for w in init.read_text().split()]
    graph = json.loads(Path(BELLS).read_text())["graph_echo"]
    coeffs = []
    for i in (1, 2, 3):
        low, high = graph[f"osc{i}"]["p"][3:5]
        coeffs.extend(vm.biquad_hp_coeffs(low / 12, fq=vm.SINE_FQ))
        coeffs.extend(vm.biquad_lp2b_coeffs(high / 12, fq=vm.SINE_FQ))
    assert words[1153] == 0 and all(coeffs[::5])
    words[48:78] = coeffs
    write_hex(init, words)
    return str(d)


@pytest.mark.parametrize("undo", [None, *RTL_UNDO])
def test_rtl_is_exact_and_fails_with_a_cause_undone(short_run, tmp_path, undo):
    with open(os.path.join(REPO, "rtl", "voice", "tb_voice.sv"),
              encoding="utf-8") as f:
        text = f.read()
    if undo:
        old, new = RTL_UNDO[undo]
        assert text.count(old) == 1
        text = text.replace(old, new)
    tb, out = tmp_path / "tb.sv", tmp_path / "out.json"
    tb.write_text(text)
    r = subprocess.run(
        [sys.executable, os.path.join(REPO, "tools", "compare_rtl_model.py"),
         "--run-dir", short_run, "--tb", str(tb), "--out", str(out)],
        capture_output=True, text=True, cwd=REPO)
    d = json.loads(out.read_text()) if out.exists() else {}
    assert r.returncode == (1 if undo else 0), r.stdout + r.stderr
    assert d["verdict"] == d["comparison"] == ("FAIL" if undo else "PASS"), d
    assert not d["sim_fails"]
    assert all(d["checked"][k] > 0 for k in ("mono", "checkpoints", "fields", "oscout"))
    if undo:
        assert has_integer_mismatch(d), d
    else:
        assert d["mismatches"] == 0 and d["checked"]["mono"] == 25 * 32
