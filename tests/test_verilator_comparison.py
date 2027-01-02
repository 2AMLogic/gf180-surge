"""#946 Verilator harness controls. Stub only the compiler and simulator
processes so the refusal path runs even on CI hosts without Verilator.
"""
import json
from pathlib import Path
import subprocess
import sys
import threading

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _rtl_compile_common as rcc  # noqa: E402
import _voice_checkpoints as vc  # noqa: E402
import compare_rtl_model_verilator as vt  # noqa: E402


@pytest.fixture(params=["voice", "sine"])
def bench(request, tmp_path, monkeypatch):
    """Two silent blocks with no active slots, in each leaf's wire format."""
    leaf = request.param
    rtl = tmp_path / "rtl"
    rtl.mkdir()
    init = [0] * (1161 if leaf == "voice" else 76)
    init[22 if leaf == "voice" else 69] = 2
    init[-1] = 0x946
    if leaf == "voice":
        init[40] = 1
        (rtl / "sinc_main.hex").write_text("00000000\n" * 3084)
        (rtl / "sinc_deriv.hex").write_text("00000000\n" * 3072)
    (rtl / "init.hex").write_text("".join(f"{v:08x}\n" for v in init))
    stride = 324 if leaf == "voice" else 10
    (rtl / "ctrl.hex").write_text("".join(
        f"{b:08x}\n" + "00000000\n" * (stride - 1) for b in range(2)))
    blocks = [{"b": b, "mono_block": [0] * 32, "voices": []} for b in range(2)]
    (tmp_path / "model_trace.json").write_text(json.dumps({"blocks": blocks}))
    trace = tmp_path / "tb_trace.txt"
    out = tmp_path / "result.json"
    out.write_text('{"verdict":"PASS"}')
    response = {"trace": "M 0 0\n" * 32 + "M 1 0\n" * 32, "warning": ""}
    trace.write_text(response["trace"])  # stale, but a perfect match

    def run(cmd, **kwargs):
        if cmd == ["verilator", "--version"]:
            return subprocess.CompletedProcess(cmd, 0, "Verilator test", "")
        if cmd[0] == "verilator":
            assert "--binary" in cmd
            return subprocess.CompletedProcess(cmd, 0, "", "")
        assert Path(cmd[0]).name == "vtb"
        assert not trace.exists()
        if response["trace"] is not None:
            trace.write_text(response["trace"])
        return subprocess.CompletedProcess(cmd, 0, "DONE qmuls=0 blocks=2\n",
                                           response["warning"])

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(sys, "argv", ["compare_rtl_model_verilator.py",
                        "--run-dir", str(tmp_path), "--leaf", leaf, "--out", str(out)])
    return response


def refused(tmp_path, reason):
    assert vt.main() == 2
    result = json.loads((tmp_path / "result.json").read_text())
    assert result["verdict"] == "FAIL" and result["comparison"] == "NOT_RUN"
    assert not any(result["checked"].values())
    assert reason in result["first_failures"][0]


@pytest.mark.parametrize("fault", ["short", "duplicate", "gap", "samples", "json"])
def test_model_must_cover_every_block(bench, tmp_path, fault):
    path = tmp_path / "model_trace.json"
    model = json.loads(path.read_text())
    blocks = model["blocks"]
    if fault == "short":
        model["blocks"] = blocks[:1]
    elif fault in ("duplicate", "gap"):
        blocks[1]["b"] = 0 if fault == "duplicate" else 2
    elif fault == "samples":
        blocks[1]["mono_block"].pop()
    path.write_text("{" if fault == "json" else json.dumps(model))
    refused(tmp_path, "model_trace.json")


def test_missing_declared_input_invalidates_pass(bench, tmp_path):
    rtl = tmp_path / "rtl"
    name = "sinc_main.hex" if (rtl / "sinc_main.hex").exists() else "init.hex"
    (rtl / name).unlink()
    refused(tmp_path, name)


@pytest.mark.parametrize("backend,code", [(vt.compare_rtl_model, 1), (vt, 2)])
@pytest.mark.parametrize("failure", ["open", "flock"])
def test_lock_failure_replaces_pass_before_simulation(tmp_path, monkeypatch, backend, code, failure):
    run = tmp_path / "run"
    run.mkdir()
    out = tmp_path / "report.json"
    out.write_text('{"verdict":"PASS","comparison":"PASS"}')
    monkeypatch.setattr(sys, "argv", ["compare", "--run-dir", str(run), "--out", str(out)])

    def deny(*args):
        raise PermissionError(f"{failure} denied")

    with monkeypatch.context() as patch:
        patch.setattr(rcc.os if failure == "open" else rcc.fcntl, failure, deny)
        assert backend.main() == code
    report = json.loads(out.read_text())
    assert report["verdict"] == "FAIL" and report["comparison"] == "NOT_RUN"
    assert report["input_error"]["input"] == "run_dir"
    assert f"{failure} denied" in report["input_error"]["reason"]
    assert not any(report["checked"].values()) and not report["sim_fails"]


@pytest.mark.parametrize("name", ["ctrl.hex", "init.hex"])
def test_short_stimulus_invalidates_pass(bench, tmp_path, name):
    path = tmp_path / "rtl" / name
    path.write_text(path.read_text()[:-9])
    refused(tmp_path, name)


def test_successful_exit_without_new_trace_is_refused(bench, tmp_path):
    bench["trace"] = None
    refused(tmp_path, "missing current-run output")


def test_load_warning_even_with_a_matching_trace_is_refused(bench, tmp_path):
    bench["warning"] = "%Warning: rtl/ctrl.hex:0: $readmem file not found"
    refused(tmp_path, "ctrl.hex")


@pytest.mark.parametrize("fault", ["short", "extra", "gap", "duplicate"])
def test_rtl_must_cover_every_block(bench, tmp_path, fault):
    if fault == "short":
        bench["trace"] = bench["trace"][:-6]
    elif fault == "extra":
        bench["trace"] += "M 2 0\n" * 32
    else:
        bench["trace"] = bench["trace"].replace("M 1", "M 0" if fault == "duplicate" else "M 2")
    refused(tmp_path, "tb_trace.txt")


def test_complete_trace_is_graded_and_disagreement_is_a_failure(bench, tmp_path):
    out = tmp_path / "result.json"
    assert vt.main() == 0
    result = json.loads(out.read_text())
    assert result["comparison"] == "PASS"
    assert result["blocks"] == 2 and result["checked"]["mono"] == 64
    bench["trace"] = bench["trace"][:-2] + "1\n"
    assert vt.main() == 1
    result = json.loads(out.read_text())
    assert result["comparison"] == "FAIL" and result["mismatches"] == 1
    assert "block 1 sample 31" in result["first_failures"][0]


@pytest.fixture
def checkpoint(bench, tmp_path):
    """A single zero-valued checkpoint on a nonzero slot, requested by ctrl.hex."""
    ctrl = tmp_path / "rtl/ctrl.hex"
    words = ctrl.read_text().split()
    path = tmp_path / "model_trace.json"
    model = json.loads(path.read_text())
    after = {"aeg": dict(state=0, phase=0, output=0)}
    if (tmp_path / "rtl/sinc_main.hex").exists():
        words[324 + 4 + 3 * 40] = "3"  # active and checkpoint
        model["unison"] = {"voices": 1}
        uni = dict.fromkeys((f[2:] for f in vt.compare_rtl_model.U_FIELDS), 0)
        after.update(feg=after["aeg"], C_end=[0] * 8, uni=[uni])
        after.update(dict.fromkeys(vt.compare_rtl_model.T_FIELDS[10:23], 0))
        state = "T 1 3" + " 0" * 31 + "\nU 1 3 0" + " 0" * 6 + "\n"
    else:
        words[11] = "8"  # occupied mask
        words.extend("0 2 0 0 0 0 0".split())
        model.update(legacy=False, n_unison=1)
        after.update(dict.fromkeys(("fb_v", "fm_v", "firstblock", "hp_r0", "hp_r1",
                                    "lp_r0", "lp_r1", "char_py", "char_px",
                                    "gain_end", "prior_valid"), 0))
        after.update(phase=[0], lv0=[0], lv1=[0], om_prior=[0])
        state = ("T 1 3 0 0 1" + " 0" * 68 + "\n"
                 "S 1 3" + " 0" * 9 + "\nG 1 3 0\n")
    ctrl.write_text("\n".join(words) + "\n")
    model["blocks"][1]["voices"] = [{"slot": 3, "after": after, "oscout_block": [0] * 64}]
    path.write_text(json.dumps(model))
    bench["trace"] += state + "O 1 3" + " 0" * 64 + "\n"
    return model


def test_requested_checkpoint_is_graded(bench, checkpoint, tmp_path):
    assert vt.main() == 0
    checked = json.loads((tmp_path / "result.json").read_text())["checked"]
    assert checked["checkpoints"] == 1 and checked["oscout"] == 64


@pytest.mark.parametrize("change", ["short", "long"])
def test_every_rtl_row_has_exact_width(bench, checkpoint, tmp_path, change):
    lines = bench["trace"].splitlines()
    for tag in ("TUOM" if "unison" in checkpoint else "TSGOM"):
        i = next(i for i, row in enumerate(lines) if row.startswith(tag + " "))
        bad = lines.copy()
        bad[i] = bad[i].rsplit(" ", 1)[0] if change == "short" else bad[i] + " 0"
        bench["trace"] = "\n".join(bad) + "\n"
        refused(tmp_path, f"{tag} width")
        report = json.loads((tmp_path / "result.json").read_text())
        assert report["input_error"]["input"] == "rtl_trace"


@pytest.mark.parametrize("fault", ["none", "missing", "contradictory"])
def test_scalar_voice_requires_unison_echo(tmp_path, fault):
    model = {"format": vc.MW_FORMAT, "blocks": [{"b": 0, "voices": [
        {"slot": 0, "after": {"oscstate": 0}, "oscout_block": [0] * 64}]}]}
    trace = tmp_path / "trace.txt"
    echo = "" if fault == "missing" else "U 0 0 0 0 0 0 0 0 %d\n" % (fault == "contradictory")
    trace.write_text(echo + "T" + " 0" * 33 + "\nO 0 0" + " 0" * 64 + "\n" + "M 0 0\n" * 32)
    parsed = vt.compare_rtl_model.parse_tb(trace)
    if fault == "none":
        vc.validate_traces(model, parsed)
    else:
        with pytest.raises(rcc.LeafInputError, match="unison"):
            vc.validate_traces(model, parsed)


@pytest.mark.parametrize("values,counts", [
    ("model=82063 rtl=None", False), ("model=None rtl=1", False),
    ("model=1 rtl=1", False), ("model=-1 rtl=0", True),
])
def test_mutant_requires_two_unequal_integers(values, counts):
    result = {"comparison": "FAIL", "mismatches": 1, "checked": {"fields": 1},
              "first_failures": [f"block 0 slot 0 f4_r1: {values}"]}
    assert rcc.has_integer_mismatch(result) is counts


@pytest.mark.parametrize("fault", ["missing", "duplicate", "wrong-slot", "after", "oscout_block",
                                   "both-traces", "short", "long", "non-integer", "state"])
def test_model_checkpoint_must_match_control(bench, checkpoint, tmp_path, fault):
    voices = checkpoint["blocks"][1]["voices"]
    rec = voices[0]
    if fault == "missing":
        voices.clear()
    elif fault == "duplicate":
        voices.append(rec)
    elif fault == "wrong-slot":
        rec["slot"] = 2
    elif fault == "state":
        del rec["after"]["uni" if "unison" in checkpoint else "char_py"]
    elif fault == "both-traces":
        # A key-set check between the traces alone cannot catch this loss.
        del rec["after"], rec["oscout_block"]
        bench["trace"] = bench["trace"].split("T ", 1)[0]
    elif fault == "short":
        rec["oscout_block"].pop()
    elif fault == "long":
        rec["oscout_block"].append(0)
    elif fault == "non-integer":
        rec["oscout_block"][0] = False
    else:
        del rec[fault]
    (tmp_path / "model_trace.json").write_text(json.dumps(checkpoint))
    refused(tmp_path, "model_trace.json")


@pytest.mark.parametrize("fault", ["missing-T", "missing-O", "aux", "extra", "wrong-slot",
                                   "short", "long"])
def test_rtl_checkpoint_must_match_control(bench, checkpoint, tmp_path, fault):
    trace = bench["trace"]
    if fault == "aux":
        fault = "missing-U" if "unison" in checkpoint else "missing-S"
    if fault.startswith("missing"):
        trace = "".join(line for line in trace.splitlines(keepends=True)
                        if not line.startswith(fault[-1]))
    elif fault == "extra":
        trace += trace[trace.index("T "):].replace(" 1 3 ", " 1 4 ")
    elif fault == "wrong-slot":
        trace = trace.replace(" 1 3 ", " 1 4 ")
    elif fault == "short":
        trace = trace[:-2] + "\n"
    else:
        trace = trace.rstrip() + " 0\n"
    bench["trace"] = trace
    refused(tmp_path, "tb_trace.txt")


# ---- the request bit and the model record can be lost together -------------

@pytest.mark.parametrize("interval", [True, 0, -1, "1", None, 1, 128])
def test_canonical_cadence_cannot_be_redefined(bench, tmp_path, interval):
    path = tmp_path / "model_trace.json"
    model = json.loads(path.read_text())
    model["checkpoint_every"] = interval
    path.write_text(json.dumps(model))
    refused(tmp_path, "invalid checkpoint_every")


def _cadence_run(tmp_path, leaf, edit=None):
    """67 blocks, one voice on slot 3: created at block 0, released at 66."""
    words, blocks = [], []
    for b in range(67):
        gate = b < 66
        full = b in (0, 1, 64, 66)
        bits = {"gate": gate, "full": full, "create": b == 0, "release": b == 66}
        if edit:
            edit(b, bits)
        flags = 2 * bits["full"] | 4 * bits["create"] | 8 * bits["release"]
        if leaf == "voice":
            record = [flags | 1, 60, int(bits["gate"])] + [0] * 37
            words += [b, 0, 0, 0] + [0] * 120 + record + [0] * 160
        else:
            words += [b, 8] + [0] * 8 + [60, flags | bits["gate"]] + [0] * 5
            words += [0] * 16 * bits["create"]
        rec = {"slot": 3}
        if bits["full"]:
            rec.update(after={}, oscout_block=[])
        blocks.append({"b": b, "voices": [rec]})
    path = tmp_path / "ctrl.hex"
    path.write_text("".join(f"{w:x}\n" for w in words))
    vc.check_controls(path, leaf, blocks)


@pytest.mark.parametrize("leaf", ["voice", "sine"])
def test_declared_cadence_is_accepted(tmp_path, leaf):
    _cadence_run(tmp_path, leaf)


@pytest.mark.parametrize("leaf", ["voice", "sine"])
@pytest.mark.parametrize("block", [0, 1, 64, 66])
def test_losing_request_and_record_together_is_refused(tmp_path, leaf, block):
    def drop(b, bits):
        if b == block:
            bits["full"] = False
    with pytest.raises(rcc.LeafInputError, match=rf"\({block}, 3\) is off the declared cadence"):
        _cadence_run(tmp_path, leaf, drop)


@pytest.mark.parametrize("leaf", ["voice", "sine"])
def test_a_released_voice_cannot_claim_to_be_held(tmp_path, leaf):
    def hide(b, bits):
        if b == 66:
            bits.update(gate=True, full=False)
    with pytest.raises(rcc.LeafInputError, match="disagrees with its note events"):
        _cadence_run(tmp_path, leaf, hide)


def test_no_checkpoint_anywhere_is_refused(bench, checkpoint, tmp_path):
    """Everything agrees on zero checkpoints, and the audio still matches."""
    ctrl = tmp_path / "rtl/ctrl.hex"
    words = ctrl.read_text().split()
    words[324 + 4 + 3 * 40 if "unison" in checkpoint else 21] = (
        "1" if "unison" in checkpoint else "0")
    ctrl.write_text("\n".join(words) + "\n")
    rec = checkpoint["blocks"][1]["voices"][0]
    del rec["after"], rec["oscout_block"]
    (tmp_path / "model_trace.json").write_text(json.dumps(checkpoint))
    bench["trace"] = bench["trace"].split("T ", 1)[0]
    refused(tmp_path, "off the declared cadence")


# ---- two comparisons in one run directory -----------------------------------

def test_overlapping_runs_cannot_grade_each_others_trace(tmp_path):
    """A mutant run is in flight when a clean run starts in the same directory.
    Without the lock the clean trace replaces the mutant's before its parse."""
    (tmp_path / "model_trace.json").write_text(
        json.dumps({"blocks": [{"b": 0, "voices": []}]}))
    trace = tmp_path / "tb_trace.txt"
    mutant_wrote, clean_wrote = threading.Event(), threading.Event()
    codes = {}

    def mutant(*_a, **_k):
        trace.write_text("wrong")
        mutant_wrote.set()
        clean_wrote.wait(1)          # the overlap window
        return rcc.SimResult(str(trace), None, "", [], "")

    def clean(*_a, **_k):
        trace.write_text("right")
        clean_wrote.set()
        return rcc.SimResult(str(trace), None, "", [], "")

    def launch(name, simulate):
        codes[name] = rcc.run_leaf_comparison(
            tb=name, tb_label=name, run_dir=str(tmp_path),
            out=str(tmp_path / f"{name}.json"), simulate=simulate,
            parse_tb=lambda p: Path(p).read_text(),
            compare=lambda _m, t: ({"mono": 1}, [] if t == "right" else ["model=right"]),
            compile_kwargs={}, default_checked={"mono": 0})

    first = threading.Thread(target=launch, args=("mutant", mutant))
    first.start()
    assert mutant_wrote.wait(10)
    second = threading.Thread(target=launch, args=("clean", clean))
    second.start()
    first.join(10)
    second.join(10)
    assert codes == {"mutant": 1, "clean": 0}
    assert json.loads((tmp_path / "mutant.json").read_text())["comparison"] == "FAIL"
