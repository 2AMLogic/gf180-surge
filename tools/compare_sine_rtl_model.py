#!/usr/bin/env python3
"""SXT-040 exactness harness: RTL checkpoint trace vs frozen model trace.

Compares, with INTEGER EQUALITY (any mismatch = FAIL):
  * every declared per-slot checkpoint (T/S/G lines) against the model
    trace's `after` state: the envelope state machine, the per-unison-voice
    sine engines (legacy quadrature r/i/dr/di + playingramp; modern phase /
    lastvalue / omegaPrior), the shared lags (FB/FM), applyFilter TDF2
    registers, the character-filter state, and the block gain bookkeeping,
  * the 64-sample oscillator output block (O lines) at every checkpoint,
  * every 48 kHz mono output sample of every block (M lines) against the
    model's mono_block.

SIMULATOR-LEVEL FAILURES ARE NOT COMPARISON DISAGREEMENTS (issues #188,
#193, #201). tb_sine.sv `$readmemh`s two files (init.hex, ctrl.hex) into
`rtl/` under the run dir; Icarus reports a missing one on the simulation's
STDOUT while still exiting 0 (measured on this leaf's own testbench, issue
#208 evidence -- the same mechanism issue #188 fixed for the wavetable
harness's shared helper and #193/PR #202 fixed for compare_rtl_model.py /
compare_control_rtl.py). `_rtl_compile_common`'s `report_sim_fails=True`
mode recognizes that (plus a failed/timed-out compile or run) and reports it
as a `sim_fails` entry naming the file, setting `comparison: NOT_RUN`,
instead of letting a stimulus-load failure be parsed as a wall of
RTL-vs-model mismatches. This also covers the `--trace` reuse path, which
skips the simulator entirely and so always reports `comparison` from the
comparison itself (`sim_fails` is always empty there).

Usage:
  python3 tools/compare_sine_rtl_model.py --run-dir DIR \
      [--tb rtl/oscillators/sine/tb_sine.sv] [--out JSON]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _voice_checkpoints import check_inputs, grade, trace_rows, validate_traces  # noqa: E402
from _rtl_compile_common import (CheckpointKeys, SimResult,  # noqa: E402
                                 run_leaf_comparison)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TB = os.path.join(REPO, "rtl", "oscillators", "sine", "tb_sine.sv")
MUTANT = os.path.join(REPO, "rtl", "oscillators", "sine",
                      "sine_broken_mutant.sv")

# The hex stimulus tb_sine.sv `$readmemh`s, relative to the run dir (issue
# #193/#208's pre-flight check axis; single source of truth so the check
# can never drift from what the testbench actually reads).
STIMULUS_RELPATHS = ("rtl/init.hex", "rtl/ctrl.hex")

MAXUNI = 16
LEGACY_U_FIELDS = ["quad_r", "quad_i", "quad_dr", "quad_di", "pramp"]
MODERN_U_FIELDS = ["phase", "lv0", "lv1", "om_prior"]
T_HEADER = ["b", "slot", "key", "legacy", "n_unison", "aeg_state", "aeg_phase", "aeg_out"]
T_FIELDS = {
    0: T_HEADER + [f"u{u}_{f}" for u in range(MAXUNI) for f in MODERN_U_FIELDS] + ["prior_valid"],
    1: T_HEADER + [f"u{u}_{f}" for u in range(MAXUNI) for f in LEGACY_U_FIELDS],
}
S_FIELDS = ["fb_v", "fm_v", "firstblock", "hp_r0", "hp_r1", "lp_r0", "lp_r1",
            "char_py", "char_px"]


def _t_width(values):
    if len(values) < 4 or values[3] not in T_FIELDS:
        raise ValueError("missing or invalid Sine T layout flag")
    return len(T_FIELDS[values[3]])


def parse_tb(path):
    """Parse the RTL trace.  Every T, S, G and O key must be unique (issues
    #455/#639): a repeated checkpoint -- identical or contradictory, in
    either order -- is refused with LeafInputError rather than resolved
    last-row-wins.  T, S and G rows merge into one (block, slot) record on
    purpose, so uniqueness here is per tag+key, not per record; `M` rows are
    a per-block sample *sequence* and keep their append."""
    t = {}      # (block, slot) -> dict
    o = {}      # (block, slot) -> [64]
    m = {}      # block -> [32]
    keys = CheckpointKeys()
    widths = {"T": _t_width, "S": 2 + len(S_FIELDS), "G": 3, "O": 2 + 64, "M": 2}
    for tag, vals in trace_rows(path, widths):
        if tag == "M":
            m.setdefault(vals[0], []).append(vals[1])
            continue
        key = (vals[0], vals[1])
        if tag == "O":
            keys.put(o, tag, key, vals[2:])
        else:
            keys.claim(tag, key)
            d = t.setdefault(key, {})
            if tag == "T":
                d.update(zip(T_FIELDS[vals[3]], vals))
            elif tag == "S":
                d.update(zip(S_FIELDS, vals[2:]))
            elif tag == "G":
                d["gain_end"] = vals[2]
    keys.raise_if_duplicates(path)
    return t, o, m


def compare(model_trace, tb_trace):
    validate_traces(model_trace, tb_trace, sine=True)
    fails = []
    checked = {"checkpoints": 0, "fields": 0, "voices": 0, "oscout": 0,
               "mono": 0}
    mt, mo, mm = tb_trace

    for blk in model_trace["blocks"]:
        b = blk["b"]
        mono_model = blk["mono_block"]
        mono_rtl = mm[b]
        for k, (a, bv) in enumerate(zip(mono_model, mono_rtl)):
            checked["mono"] += 1
            if a != bv:
                fails.append(f"block {b} sample {k}: mono model={a} rtl={bv}")
                if len(fails) > 40:
                    return checked, fails
        for rec in blk["voices"]:
            if "after" not in rec:
                continue
            key = (b, rec["slot"])
            d = mt[key]
            a = rec["after"]
            n = model_trace["n_unison"]
            legacy = model_trace["legacy"]
            u_fields = LEGACY_U_FIELDS if legacy else MODERN_U_FIELDS
            mapping = {
                "aeg_state": a["aeg"]["state"],
                "aeg_phase": a["aeg"]["phase"],
                "aeg_out": a["aeg"]["output"],
                "n_unison": n,
                "legacy": 1 if legacy else 0,
                "fb_v": a["fb_v"], "fm_v": a["fm_v"],
                "firstblock": a["firstblock"],
                "hp_r0": a["hp_r0"], "hp_r1": a["hp_r1"],
                "lp_r0": a["lp_r0"], "lp_r1": a["lp_r1"],
                "char_py": a["char_py"], "char_px": a["char_px"],
                "gain_end": a["gain_end"],
            }
            if not legacy:
                mapping["prior_valid"] = a["prior_valid"]
            for u in range(MAXUNI):
                for fld in u_fields:
                    want = a[fld][u] if u < n else 0
                    mapping[f"u{u}_{fld}"] = want
            checked["checkpoints"] += 1
            checked["voices"] += n
            for fld, want in mapping.items():
                checked["fields"] += 1
                got = d[fld]
                if got != want:
                    fails.append(f"block {b} slot {rec['slot']} {fld}: "
                                 f"model={want} rtl={got}")
            omodel = rec["oscout_block"]
            ortl = mo[key]
            for k, (av, bv) in enumerate(zip(omodel, ortl)):
                checked["oscout"] += 1
                if av != bv:
                    fails.append(f"block {b} slot {rec['slot']} osout[{k}]: "
                                 f"model={av} rtl={bv}")
            if len(fails) > 40:
                return checked, fails
    return checked, fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True,
                    help="directory with model_trace.json + rtl/*.hex")
    ap.add_argument("--tb", default=TB)
    ap.add_argument("--out", help="write summary JSON here")
    ap.add_argument("--trace", default=None,
                    help="reuse an existing tb_trace.txt (skip iverilog/vvp)")
    args = ap.parse_args()

    def checked_compare(model, trace):
        check_inputs(args.run_dir, "sine", model)
        return grade(compare, args.run_dir, model, trace)

    def reuse(_tb, _run_dir, **_kwargs):
        return SimResult(args.trace, None, "", [], "")

    return run_leaf_comparison(
        tb=args.tb, tb_label=os.path.relpath(args.tb, REPO),
        run_dir=args.run_dir, out=args.out,
        parse_tb=parse_tb, compare=checked_compare,
        # Offline trace reuse skips only the simulator, never a coverage check.
        simulate=reuse if args.trace else None,
        compile_kwargs=dict(out_name="tb.vvp", direct_exec=True,
                            suppress_stdout=False,
                            stimulus_files=STIMULUS_RELPATHS),
        default_checked={"checkpoints": 0, "fields": 0, "voices": 0,
                         "oscout": 0, "mono": 0})


if __name__ == "__main__":
    sys.exit(main())
