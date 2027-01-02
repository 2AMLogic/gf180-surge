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

Exit 0 = exact, 1 = mismatch, 2 = could not run.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))

import compare_rtl_model  # noqa: E402
import compare_sine_rtl_model  # noqa: E402

# leaf: (comparator, top module, init.hex word holding the block count)
LEAVES = {"voice": (compare_rtl_model, "tb_voice", 22),
          "sine": (compare_sine_rtl_model, "tb_sine", 69)}
GUARD = "if (tail_x != (MAX_CTRL_WORDS - expect_words + 7) / 8)"
HEADER_WORDS, SLOTS, SLOT_WORDS = 4, 8, 40      # tb_voice ctrl.hex layout
SEED = 946


def refuse(msg):
    print(f"REFUSING: {msg}", file=sys.stderr)
    sys.exit(2)


def hex_words(path):
    with open(path, encoding="utf-8") as f:
        return f.read().split()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run-dir", required=True,
                    help="directory with model_trace.json + rtl/*.hex")
    ap.add_argument("--leaf", choices=sorted(LEAVES), default="voice")
    ap.add_argument("--tb", help="default: the leaf's testbench")
    ap.add_argument("--out", help="write summary JSON here")
    a = ap.parse_args()
    crm, top, blocks_word = LEAVES[a.leaf]
    tb = a.tb or crm.TB
    if not shutil.which("verilator"):
        refuse("verilator not found")
    run = os.path.abspath(a.run_dir)
    blocks = int(hex_words(os.path.join(run, "rtl", "init.hex"))[blocks_word], 16)
    with open(tb, encoding="utf-8") as f:
        text = f.read()
    if a.leaf == "voice":
        words = len(hex_words(os.path.join(run, "rtl", "ctrl.hex")))
        if words != blocks * (HEADER_WORDS + SLOTS * SLOT_WORDS):
            refuse(f"ctrl.hex has {words} words for {blocks} blocks")
        if text.count(GUARD) != 1:
            refuse("the X-based stream length check was not found exactly once")
        text = text.replace(GUARD, "if (1'b0)")
    build = os.path.join(run, "verilator")
    shutil.rmtree(build, ignore_errors=True)
    os.makedirs(build)
    src = os.path.join(build, "tb.sv")
    with open(src, "w", encoding="utf-8") as f:
        f.write(text)
    # without the unroll limits the single initial block becomes 27 MB of C++
    cmd = ["verilator", "--binary", "--timing", "-Wno-fatal", "-Wno-lint",
           "--x-initial", "unique", "--unroll-count", "1", "--unroll-stmts", "1",
           "-fno-dfg", "-MAKEFLAGS", "OPT_FAST=-O1 OPT_SLOW=-O1",
           "--top-module", top, "--Mdir", build, "-o", "vtb", src]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        refuse("verilator build failed:\n" + r.stderr[-2000:])
    r = subprocess.run([os.path.join(build, "vtb"), "+verilator+rand+reset+2",
                        f"+verilator+seed+{SEED}"],
                       cwd=run, capture_output=True, text=True)
    if r.returncode or "DONE" not in r.stdout:
        refuse("simulation failed:\n" + (r.stdout + r.stderr)[-2000:])
    trace = os.path.join(run, "tb_trace.txt")
    with open(os.path.join(run, "model_trace.json"), encoding="utf-8") as f:
        model = json.load(f)
    checked, fails = crm.compare(model, crm.parse_tb(trace))
    with open(trace, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    version = subprocess.run(["verilator", "--version"], capture_output=True,
                             text=True).stdout.split()[1]
    summary = {"tb": os.path.relpath(tb, REPO), "simulator": f"verilator {version}",
               "verdict": "FAIL" if fails else "PASS", "checked": checked,
               "mismatches": len(fails), "first_failures": fails[:10],
               "blocks": blocks, "tb_trace_sha256": digest}
    text = json.dumps(summary, indent=2) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
