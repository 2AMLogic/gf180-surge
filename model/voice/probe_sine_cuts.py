#!/usr/bin/env python3
"""Does the model follow the patch's Sine cut flags, as the engine does? (#946)

ORACLE-GATED (pinned surgepy, cpython 3.11). Renders one note of Hell's Bells
on the engine's dry bus for two patch states and compares each with the frozen
voice model, whose inputs come from the same flags:

  stored       the factory patch: the engine deactivates all six cuts
  cuts_active  a test configuration, not a preset: the engine's own saved
               state with the six cuts switched on at -12 (220 Hz) and
               24 (1760 Hz), written outside the repository

Each engine render is also scored against the model with the WRONG flags, so
the comparison is shown to react to them. Nothing is scored unless the preset
blob matches the SXT-025 record, both loads succeed, every FX slot reads back
Off after settling, and the cut flags and values are the intended ones.
Exit 0 = the model with the right flags is the closer one in both states;
1 = it is not; 2 = refusal.
"""

import argparse
import json
import math
import os
import re
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in ("model/voice", "oracle"):
    sys.path.insert(0, os.path.join(REPO, p))

import oracle_common as oc  # noqa: E402

oc.reexec_under_pinned_python(REPO)

import diagnose_bells_voice as dbv  # noqa: E402
import patch_deactivation as pd  # noqa: E402
import voice_model as vm  # noqa: E402

INPUTS = os.path.join(REPO, "model", "voice", "bells_inputs.json")
NOTE, VELOCITY, OFF, FRAMES, SETTLE = 36, 30, 9600, 18000, 375
CUTS = {"param3": "-12.00000000000000", "param4": "24.00000000000000"}
CUT_FLAGS = [f"osc{o}_{cut}" for o in (1, 2, 3) for cut in ("lowcut", "highcut")]


def activate_cuts(src, dst):
    """Same-length edit of the engine-saved patch (the .fxp header sizes stay
    valid): value and deactivated flag of each Sine cut, scene A."""
    with open(src, "rb") as f:
        data = f.read().decode("latin-1")
    for osc in (1, 2, 3):
        for param, value in CUTS.items():
            pat = rf'(<a_osc{osc}_{param} type="2" value=")([^"]*)(" deactivated=")1"'
            data, n = re.subn(pat, lambda m: m.group(1) + value.rjust(len(m.group(2)), "0")
                              + m.group(3) + '0"', data)
            if n != 1:
                raise SystemExit(f"REFUSING: osc{osc} {param} not found")
    with open(dst, "wb") as f:
        f.write(data.encode("latin-1"))


def load(surgepy, path):
    s = surgepy.createSurge(48000.0)
    if not s.loadPatch(path):
        raise SystemExit("REFUSING: loadPatch failed")
    return s


def expected_state():
    """Cut flags and values each leg must have: the committed sidecar for the
    stored patch, and the same with the six cuts on at CUTS for the other."""
    with open(INPUTS, encoding="utf-8") as f:
        d = json.load(f)
    flags = d["not_in_graphs"]["deactivated"]
    cuts = [d["graph_echo"][f"osc{o}"]["p"][3:5] for o in (1, 2, 3)]
    return {"stored": (flags, cuts),
            "cuts_active": ({**flags, **dict.fromkeys(CUT_FLAGS, False)},
                            [[float(v) for v in CUTS.values()]] * 3)}


def engine_render(surgepy, path, want):
    """Mono dry bus; also the flags and cut values of the loaded state."""
    s = load(surgepy, path)
    flags, slope = pd.read_flags(s, path, (1, 2, 3))
    patch = s.getPatch()
    for i in range(16):
        s.setParamVal(patch["fx"][i]["type"], 0)
    s.allNotesOff()
    s.processMultiBlock(s.createMultiBlock(SETTLE))
    dbv.require_fx_off(s)
    cuts = [[s.getParamVal(o["p"][j]) for j in (3, 4)]
            for o in s.getPatch()["scene"][0]["osc"]]
    if flags != want[0] or any(abs(a - b) > dbv.READBACK_TOL
                               for got, exp in zip(cuts, want[1]) for a, b in zip(got, exp)):
        raise SystemExit(f"REFUSING: unexpected cut settings: {flags} {cuts}")
    out = []
    for blocks, event in ((OFF // 32, lambda: s.playNote(0, NOTE, VELOCITY, 0)),
                          (-(-(FRAMES - OFF) // 32), lambda: s.releaseNote(0, NOTE, 0))):
        event()
        buf = s.createMultiBlock(blocks)
        s.processMultiBlock(buf)
        out += [(float(a) + float(b)) / 2 for a, b in zip(buf[0], buf[1])]
    return out[:FRAMES], flags, slope, cuts


def model_render(flags, slope, cuts):
    with open(INPUTS, encoding="utf-8") as f:
        d = json.load(f)
    d["not_in_graphs"]["deactivated"] = flags
    d["not_in_graphs"]["scene_lowcut_slope"] = slope
    for i, pair in enumerate(cuts):
        d["graph_echo"][f"osc{i + 1}"]["p"][3:5] = pair
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "inputs.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        inp = vm.InputsV2(p)
    amp = vm.db_to_linear(vm.qint(inp.master_db))
    hb, lc = vm.HalfbandD2(), None
    if inp.scene_lowcut is not None:
        lc = vm.SceneLowCut(inp.scene_lowcut)
    v, out = vm.VoiceV2(inp, NOTE, VELOCITY), []
    for b in range(-(-FRAMES // 32)):
        if b == OFF // 32:
            v.aeg.release()
            v.feg.release()
        left, right = [0] * 64, [0] * 64
        if v is not None and not v.process_block(b, left, right, None):
            v = None
        out += [vm.qmul(x, amp) / vm.ONE for x in vm.scene_post(hb, lc, left)]
    return out[:FRAMES]


def residual_db(ref, mod):
    return 10 * math.log10(sum((a - b) ** 2 for a, b in zip(ref, mod))
                           / sum(a * a for a in ref))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out")
    a = ap.parse_args()
    surgepy = oc.import_surgepy()
    oc.apply_engine_env()
    stored = dbv.preset_path(oc)
    want, rows, ok = expected_state(), {}, True
    with tempfile.TemporaryDirectory() as t:
        s = load(surgepy, stored)
        saved, active = os.path.join(t, "saved.fxp"), os.path.join(t, "active.fxp")
        s.savePatch(saved)
        activate_cuts(saved, active)
        for name, path in (("stored", stored), ("cuts_active", active)):
            ref, flags, slope, cuts = engine_render(surgepy, path, want[name])
            wrong = {k: (v if k == "scene_lowcut" else not v) for k, v in flags.items()}
            right_db = residual_db(ref, model_render(flags, slope, cuts))
            wrong_db = residual_db(ref, model_render(wrong, slope, cuts))
            ok &= right_db < wrong_db
            rows[name] = {"engine_flags": flags, "cut_values": cuts,
                          "model_residual_rel_db": round(right_db, 2),
                          "model_with_flags_inverted_rel_db": round(wrong_db, 2)}
    text = json.dumps({
        "schema_version": 1, "issue": 946, "preset": dbv.PRESET,
        "preset_blob_sha1": oc.git_blob_sha1(stored), "fx_types_readback": "all 16 Off",
        "surgepy_module_sha256": oc.binding_provenance(surgepy)["module_sha256"],
        "kind": "Sine cut activation: engine vs model, one note, dry "
                "(cuts_active is a test configuration, not a preset)",
        "engine": surgepy.getVersion(), "frames": FRAMES,
        "residual": "model minus engine, dB relative to the engine render",
        "result": rows, "model_follows_flags": ok}, indent=2, sort_keys=True) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit as exc:
        if isinstance(exc.code, str):
            print(exc.code, file=sys.stderr)
            sys.exit(2)
        raise
