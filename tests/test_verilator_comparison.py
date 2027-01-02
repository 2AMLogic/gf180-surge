"""#946 Verilator harness controls. Stub only the compiler and simulator
processes so the refusal path runs even on CI hosts without Verilator.
"""
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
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
