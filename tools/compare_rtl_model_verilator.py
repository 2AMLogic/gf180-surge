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
block zero through the final block declared by init.hex.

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

import compare_rtl_model  # noqa: E402
import compare_sine_rtl_model  # noqa: E402
from _rtl_compile_common import (LeafInputError, SimResult, run_compiled,  # noqa: E402
                                 run_leaf_comparison)

# leaf: (comparator, top module, init.hex word holding the block count)
LEAVES = {"voice": (compare_rtl_model, "tb_voice", 22),
          "sine": (compare_sine_rtl_model, "tb_sine", 69)}
GUARD = "if (tail_x != (MAX_CTRL_WORDS - expect_words + 7) / 8)"
VOICE_STRIDE = 4 + 8 * 40  # block header and eight fixed-size slot records
BLOCK = 32
SEED = 946
HEX_WORD = re.compile(rb"[0-9a-fA-F]{1,8}")


def hex_words(path):
    """Read the runner's 32-bit words without materialising millions of controls."""
    try:
        with path.open("rb") as f:
            for line in f:
                for word in line.split():
                    if not HEX_WORD.fullmatch(word):
                        raise LeafInputError("stimulus", str(path), "invalid hex word")
                    yield int(word, 16)
    except OSError as exc:
        raise LeafInputError("stimulus", str(path), str(exc)) from exc


def check_controls(path, leaf, count):
    words = hex_words(path)
    if leaf == "voice":
        size = sum(1 for _ in words)
        if size != count * VOICE_STRIDE:
            raise LeafInputError("stimulus", str(path),
                                 f"{size} words for {count} blocks, expected {count * VOICE_STRIDE}")
        return

    # SXT-040 streams only occupied slots. A new slot adds 16 omega words.
    try:
        for b in range(count):
            header = [next(words) for _ in range(10)]
            mask = header[1]
            if header[0] != b or mask >= 1 << 16:
                raise LeafInputError("stimulus", str(path), f"invalid block {b} header")
            for _ in range(mask.bit_count()):
                record = [next(words) for _ in range(7)]
                if record[1] & 4:
                    for _ in range(16):
                        next(words)
    except StopIteration:
        raise LeafInputError("stimulus", str(path), f"short stream at block {b}")
    if next(words, None) is not None:
        raise LeafInputError("stimulus", str(path), f"extra words after {count} blocks")


def check_inputs(run, leaf, model):
    crm, _, index = LEAVES[leaf]
    for rel in crm.STIMULUS_RELPATHS:
        if not (run / rel).is_file():
            raise LeafInputError("stimulus", str(run / rel), "missing declared input")
    init = run / "rtl/init.hex"
    cfg = list(hex_words(init))
    if len(cfg) <= index or not cfg[index]:
        raise LeafInputError("stimulus", str(init), "missing or zero block count")
    # tb_voice's Classic appendix ends after the last 16-word draw set.
    # Its Sine appendix and the SXT-040 layout have fixed sizes.
    if leaf == "voice":
        if len(cfg) < 129 or cfg[128] > 64:
            raise LeafInputError("stimulus", str(init), "invalid draw table")
        expected = 1161 if cfg[40] else 129 + 16 * cfg[128]
    else:
        expected = 76
    if len(cfg) != expected:
        raise LeafInputError("stimulus", str(init), f"expected {expected} words")
    count = cfg[index]
    path = str(run / "model_trace.json")
    blocks = model["blocks"]
    if len(blocks) != count:
        raise LeafInputError("model", path, f"{len(blocks)} blocks, init.hex declares {count}")
    for b, block in enumerate(blocks):
        if block["b"] != b:
            raise LeafInputError("model", path, f"expected block {b}, got {block['b']}")
        mono = block.get("mono_block")
        if not isinstance(mono, list) or len(mono) != BLOCK or not all(
                type(x) is int for x in mono):
            raise LeafInputError("model", path, f"block {b} needs {BLOCK} integer samples")
    if leaf == "voice":
        for name, length in (("sinc_main.hex", 257 * 12), ("sinc_deriv.hex", 256 * 12)):
            rom = run / "rtl" / name
            if sum(1 for _ in hex_words(rom)) != length:
                raise LeafInputError("stimulus", str(rom), f"expected {length} words")
    check_controls(run / "rtl/ctrl.hex", leaf, count)


def simulate(tb, run, *, leaf, metadata):
    """Return the same SimResult as the Icarus backend, including load failures."""
    _, top, _ = LEAVES[leaf]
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
    crm, _, _ = LEAVES[a.leaf]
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
        count = len(model["blocks"])
        mono = trace[2]
        if list(mono) != list(range(count)) or any(len(v) != BLOCK for v in mono.values()):
            raise LeafInputError("rtl_trace", str(run / "tb_trace.txt"),
                                 f"expected {count} consecutive blocks of {BLOCK} samples")
        try:
            result = crm.compare(model, trace)
        except (KeyError, IndexError, TypeError) as exc:
            raise LeafInputError("model", str(run / "model_trace.json"),
                                 f"malformed checkpoint: {exc}") from exc
        metadata["blocks"] = count
        return result

    return run_leaf_comparison(
        tb=tb, tb_label=os.path.relpath(tb, REPO), run_dir=str(run), out=a.out,
        parse_tb=parse_trace, compare=compare, default_checked=checked,
        validate_model=lambda model: check_inputs(run, a.leaf, model),
        simulate=simulate, compile_kwargs=dict(leaf=a.leaf, metadata=metadata),
        extra_summary_fields=lambda model, sim: metadata, refusal_exit=2)


if __name__ == "__main__":
    sys.exit(main())
