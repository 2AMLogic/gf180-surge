#!/usr/bin/env python3
"""RTL-vs-frozen-model exactness under Verilator, for two testbenches.

  --leaf voice   rtl/voice/tb_voice.sv             tools/compare_rtl_model.py
  --leaf sine    rtl/oscillators/sine/tb_sine.sv   tools/compare_sine_rtl_model.py

Stimulus, trace parser and integer-equality comparison are the named tool's;
only the simulator differs. It exists for long runs, which take hours under
iverilog (#946).

Verilator is 2-state, which changes two things:
  * tb_voice.sv checks the length of the control stream by counting X words
    past its end. That one check is replaced here by counting the words in
    ctrl.hex; nothing else is altered, and tb_sine.sv runs as committed.
  * an uninitialised read cannot show up as X, so registers and memories start
    at seeded random values instead, and a dependence on one shows up as a
    mismatch.

The shared leaf harness replaces any old verdict on input or simulator
failure. PASS requires consecutive 32-sample blocks in both traces, from
block zero through the final block declared by init.hex. Both sides must
cover every checkpoint requested in ctrl.hex, including the last block
of a released Sine voice and all 64 oscillator samples at each checkpoint.

Exit 0 = exact, 1 = mismatch or publication failure, 2 = comparison NOT_RUN.
"""

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))

from _voice_checkpoints import check_inputs, grade  # noqa: E402
import compare_rtl_model  # noqa: E402
import compare_sine_rtl_model  # noqa: E402
from _rtl_compile_common import (LeafInputError, SimResult, run_compiled,  # noqa: E402
                                 run_leaf_comparison)

# leaf: (comparator, top module)
LEAVES = {"voice": (compare_rtl_model, "tb_voice"),
          "sine": (compare_sine_rtl_model, "tb_sine")}
GUARD = "if (tail_x != (MAX_CTRL_WORDS - expect_words + 7) / 8)"
SEED = 946


def simulate(tb, run, *, leaf, metadata):
    """Return the same SimResult as the Icarus backend, including load failures."""
    _, top = LEAVES[leaf]
    try:
        text = Path(tb).read_text(encoding="utf-8")
        if leaf == "voice":
            if text.count(GUARD) != 1:
                raise ValueError("the X-based stream length check was not found exactly once")
            text = text.replace(GUARD, "if (1'b0)")
        version = subprocess.run(["verilator", "--version"], check=True,
                                 capture_output=True, text=True).stdout.split()
        if len(version) < 2:
            raise ValueError("missing Verilator version")
        metadata["simulator"] = f"verilator {version[1]}"
        with tempfile.TemporaryDirectory(dir=run, prefix="verilator-") as build:
            src = Path(build) / "tb.sv"
            src.write_text(text, encoding="utf-8")
            # Without the unroll limits the initial block becomes 27 MB of C++.
            cmd = ["verilator", "--binary", "--timing", "-Wno-fatal", "-Wno-lint",
                   "--x-initial", "unique", "--unroll-count", "1", "--unroll-stmts", "1",
                   "-fno-dfg", "-MAKEFLAGS", "OPT_FAST=-O1 OPT_SLOW=-O1",
                   "--top-module", top, "--Mdir", build, "-o", "vtb", str(src)]
            subprocess.run(cmd, capture_output=True, text=True, check=True)
            sim = run_compiled([os.path.join(build, "vtb"), "+verilator+rand+reset+2",
                                f"+verilator+seed+{SEED}"], run, simulator="verilator")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        detail = (getattr(exc, "stderr", None) or "")[-2000:]
        return SimResult(None, None, "", [f"verilator failed: {exc} {detail}"], "")
    if not sim.sim_fails and not re.search(r"^DONE\b", sim.stdout, re.MULTILINE):
        return SimResult(None, None, sim.stdout, ["missing DONE marker"], sim.stdout[-2000:])
    return sim


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run-dir", required=True,
                    help="directory with model_trace.json + rtl/*.hex")
    ap.add_argument("--leaf", choices=sorted(LEAVES), default="voice")
    ap.add_argument("--tb", help="default: the leaf's testbench")
    ap.add_argument("--out", help="write summary JSON here")
    a = ap.parse_args()
    crm, _ = LEAVES[a.leaf]
    tb = a.tb or crm.TB
    run = Path(a.run_dir).resolve()
    metadata = {}
    checked = {"checkpoints": 0, "fields": 0, "oscout": 0, "mono": 0}
    if a.leaf == "sine":
        checked["voices"] = 0

    def parse_trace(path):
        try:
            trace = crm.parse_tb(path)
        except KeyError as exc:
            raise LeafInputError("rtl_trace", path, f"missing field {exc}") from exc
        with open(path, "rb") as f:
            metadata["tb_trace_sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
        return trace

    def compare(model, trace):
        result = grade(crm.compare, run, model, trace)
        metadata["blocks"] = len(model["blocks"])
        return result

    return run_leaf_comparison(
        tb=tb, tb_label=os.path.relpath(tb, REPO), run_dir=str(run), out=a.out,
        parse_tb=parse_trace, compare=compare, default_checked=checked,
        validate_model=lambda model: check_inputs(run, a.leaf, model),
        simulate=simulate, compile_kwargs=dict(leaf=a.leaf, metadata=metadata),
        extra_summary_fields=lambda model, sim: metadata, refusal_exit=2)


if __name__ == "__main__":
    sys.exit(main())
