#!/usr/bin/env python3
"""SXT-022 exactness harness: RTL checkpoint trace vs frozen model trace.

Compares, with INTEGER EQUALITY (any mismatch = FAIL):
  * every declared per-slot checkpoint (T lines) against the model trace's
    `after` state (envelope state machines, oscillator impulse-engine state,
    filter registers, coefficient end-of-block values),
  * the 64-sample oscillator output block (O lines) at every checkpoint,
  * every 48 kHz mono output sample of every block (M lines) against the
    model's mono_block.

Negative controls (run explicitly with --tb): rtl/voice/voice_broken_mutant.sv
(rounding mutant) and rtl/voice/voice_uni_mutant.sv (unison-collapse mutant)
must FAIL this comparison on a uni>=1 / uni>1 fixture respectively.

SIMULATOR-LEVEL FAILURES ARE NOT COMPARISON DISAGREEMENTS (issues #188,
#193). tb_voice.sv `$readmemh`s five files (sinc_main.hex, sinc_deriv.hex,
init.hex, ctrl.hex) into `rtl/` under the run dir; Icarus reports a missing
one on the simulation's STDOUT while still exiting 0 (measured on this
leaf's own testbench, issue #193 evidence -- the same mechanism issue #188
fixed for the wavetable harness's shared helper). `_rtl_compile_common`'s
`report_sim_fails=True` mode recognizes that (plus a failed/timed-out
compile or run) and reports it as a `sim_fails` entry naming the file,
setting `comparison: NOT_RUN`, instead of letting a stimulus-load failure be
parsed as a wall of RTL-vs-model mismatches.

Usage:
  python3 tools/compare_rtl_model.py --run-dir DIR [--mutant]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _voice_checkpoints import check_controls, validate_checkpoints  # noqa: E402
from _rtl_compile_common import (CheckpointKeys, LeafInputError,  # noqa: E402
                                 run_leaf_comparison)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TB = os.path.join(REPO, "rtl", "voice", "tb_voice.sv")
MUTANT = os.path.join(REPO, "rtl", "voice", "voice_broken_mutant.sv")

# The hex stimulus tb_voice.sv `$readmemh`s, relative to the run dir (issue
# #193's pre-flight check axis; single source of truth so the check can
# never drift from what the testbench actually reads).
STIMULUS_RELPATHS = ("rtl/sinc_main.hex", "rtl/sinc_deriv.hex",
                    "rtl/init.hex", "rtl/ctrl.hex")

T_FIELDS = ["b", "slot", "key", "gate",
            "aeg_state", "aeg_phase", "aeg_out",
            "feg_state", "feg_phase", "feg_out",
            "oscstate", "osc_state", "last_level", "pwidth", "pwidth2",
            "dc_uni", "dc", "osc_out", "osc_out2", "bufpos",
            "f_r0", "f_r1", "f_clip",
            "c0", "c1", "c2", "c3", "c4", "c5", "c6", "c7",
            "f4_r0", "f4_r1"]          # SXT-026a: IIR24 second section

U_FIELDS = ["u_oscstate", "u_state", "u_last_level",
            "u_pwidth", "u_pwidth2", "u_dc_uni"]


def parse_tb(path):
    """Parse the RTL trace.  Every T, U and O key must be unique (issues
    #455/#639): a repeated checkpoint -- identical or contradictory, in
    either order -- is refused with LeafInputError rather than resolved
    last-row-wins.  A `U` row keys a per-unison record *inside* the
    (block, slot) checkpoint, so its key is (block, slot, unison); `M` rows
    are a per-block sample *sequence*, not a keyed checkpoint, so they keep
    their append."""
    t = {}      # (block, slot) -> dict
    o = {}      # (block, slot) -> [64]
    m = {}      # block -> [32]
    keys = CheckpointKeys()
    with open(path) as f:
        for line in f:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "T":
                vals = [int(x) for x in parts[1:]]
                d = dict(zip(T_FIELDS, vals))
                keys.put(t, "T", (d["b"], d["slot"]), d)
            elif parts[0] == "U":
                key = (int(parts[1]), int(parts[2]))
                uni = int(parts[3])
                uv = dict(zip(U_FIELDS, [int(x) for x in parts[4:]]))
                keys.claim("U", key + (uni,))
                rec = t.setdefault(key, {})
                rec.setdefault("uni", {})[uni] = uv
            elif parts[0] == "O":
                keys.put(o, "O", (int(parts[1]), int(parts[2])),
                         [int(x) for x in parts[3:]])
            elif parts[0] == "M":
                b = int(parts[1])
                m.setdefault(b, []).append(int(parts[2]))
    keys.raise_if_duplicates(path)
    return t, o, m


def compare(model_trace, tb_trace, *, ctrl=None):
    if ctrl is not None:
        check_controls(ctrl, "voice", model_trace["blocks"])
    validate_checkpoints(model_trace, tb_trace)
    fails = []
    checked = {"checkpoints": 0, "fields": 0, "oscout": 0, "mono": 0}
    mt, mo, mm = tb_trace

    for blk in model_trace["blocks"]:
        b = blk["b"]
        mono_model = blk["mono_block"]
        mono_rtl = mm.get(b)
        if mono_rtl is None or len(mono_rtl) != len(mono_model):
            fails.append(f"block {b}: missing/short M line")
            continue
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
            mapping = {
                "aeg_state": a["aeg"]["state"], "aeg_phase": a["aeg"]["phase"],
                "aeg_out": a["aeg"]["output"],
                "feg_state": a["feg"]["state"], "feg_phase": a["feg"]["phase"],
                "feg_out": a["feg"]["output"],
                "oscstate": a["oscstate"], "osc_state": a["osc_state"],
                "last_level": a["last_level"], "pwidth": a["pwidth"],
                "pwidth2": a["pwidth2"], "dc_uni": a["dc_uni"], "dc": a["dc"],
                "osc_out": a["osc_out"], "osc_out2": a["osc_out2"],
                "bufpos": a["bufpos"],
                "f_r0": a["f_r0"], "f_r1": a["f_r1"], "f_clip": a["f_clip"],
                "f4_r0": a.get("f4_r0", 0), "f4_r1": a.get("f4_r1", 0),
                "c0": a["C_end"][0], "c1": a["C_end"][1], "c2": a["C_end"][2],
                "c3": a["C_end"][3], "c4": a["C_end"][4], "c5": a["C_end"][5],
                "c6": a["C_end"][6], "c7": a["C_end"][7],
            }
            checked["checkpoints"] += 1
            for fld, want in mapping.items():
                checked["fields"] += 1
                got = d.get(fld)
                if got != want:
                    fails.append(f"block {b} slot {rec['slot']} {fld}: "
                                 f"model={want} rtl={got}")
            # per-unison-voice impulse state (U lines); voice 0 also mirrors
            # the legacy scalar fields above
            uni_model = a.get("uni")
            if uni_model is not None:
                uni_rtl = d.get("uni", {})
                for uv_idx, want_u in enumerate(uni_model):
                    got_u = uni_rtl[uv_idx]
                    for fld, want in want_u.items():
                        checked["fields"] += 1
                        got = got_u.get("u_" + fld)
                        if got is None:
                            got = got_u.get(fld)
                        if got != want:
                            fails.append(
                                f"block {b} slot {rec['slot']} uni{uv_idx} "
                                f"{fld}: model={want} rtl={got}")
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
    args = ap.parse_args()

    def grade(model, trace):
        try:
            return compare(model, trace, ctrl=os.path.join(args.run_dir, "rtl", "ctrl.hex"))
        except (KeyError, IndexError, TypeError) as exc:
            raise LeafInputError("model", os.path.join(args.run_dir, "model_trace.json"),
                                 f"malformed checkpoint: {exc}") from exc

    return run_leaf_comparison(
        tb=args.tb,
        # this leaf reports the bare basename, not a repo-relative path
        tb_label=os.path.basename(args.tb),
        run_dir=args.run_dir, out=args.out,
        parse_tb=parse_tb, compare=grade,
        compile_kwargs=dict(
            absolute=True,
            out_name="tb_mut.vvp" if args.tb == MUTANT else "tb.vvp",
            stimulus_files=STIMULUS_RELPATHS),
        default_checked={"checkpoints": 0, "fields": 0, "oscout": 0,
                         "mono": 0})


if __name__ == "__main__":
    sys.exit(main())
