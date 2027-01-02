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
