#!/usr/bin/env python3
"""Isolate the scene low cut on a Classic-oscillator carrier (#946, #948).

The engine runs the scene low cut on the SXT-022 Attacky fixture (its
parameter is at the -72 minimum). Render the voice loop once and put it
through the scene stage twice, explicitly bypassed and active, independent
of the default in the Classic runner. Score both against the same committed
engine dry renders. The trial changes no landed render. Exit 0 = completed.
"""

import argparse
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in ("model/voice", "tools"):
    sys.path.insert(0, os.path.join(REPO, p))

import numpy as np  # noqa: E402
import compare_audio_reference as car  # noqa: E402
import voice_model as vm  # noqa: E402

INPUTS = "model/voice/attacky_inputs_v2.json"
REF = "reports/sxt-022/artifacts/reference-{}-dry.wav"
SEQUENCES = ("seq-notes-repeated-v1", "seq-notes-coverage-v1", "seq-modwheel-v1")
ENGINE_LOWCUT = -72.0


def render(seq, blocks):
    """(samples without the low cut, samples with the low cut)"""
    inp = vm.InputsV2(os.path.join(REPO, INPUTS))
    with open(os.path.join(REPO, "fixtures", "sequences", seq + ".json"),
              encoding="utf-8") as f:
        events = json.load(f)["events"]
    amp = vm.db_to_linear(vm.qint(inp.master_db))
    chains = [(vm.HalfbandD2(), lc, []) for lc in
              (None, vm.SceneLowCut(ENGINE_LOWCUT))]
    voices, ei = [], 0
    for b in range(blocks):
        while ei < len(events) and -(-events[ei]["t"] // vm.BLOCK_SIZE) <= b:
            e = events[ei]
            ei += 1
            if e["type"] == "note_on":
                voices.append(vm.VoiceV2(inp, e["note"], e["velocity"]))
            elif e["type"] == "note_off":
                for v in reversed(voices):
                    if v.key == e["note"] and v.gate:
                        v.aeg.release()
                        v.feg.release()
                        v.gate = False
                        break
            elif e["type"] == "cc" and e["controller"] == 1:
                inp.modwheel.set_target(e["value"])
        left, right = [0] * vm.BLOCK_SIZE_OS, [0] * vm.BLOCK_SIZE_OS
        voices = [v for v in voices if v.process_block(b, left, right, None)]
        inp.modwheel.process_block()
        for halfband, lowcut, out in chains:
            for x in vm.scene_post(halfband, lowcut, left):
                m = vm.limit_i(vm.qmul(x, amp), -vm.ONE, vm.ONE)
                out.append((m * 32767) >> vm.FQ if m >= 0
                           else -((-m * 32767) >> vm.FQ))
    return chains[0][2], chains[1][2]


def score(ref, samples):
    samples = np.asarray(samples, dtype=float)
    d, b = ref - samples, car.PROPOSED
    m = {"max_abs_diff_lsb": float(np.abs(d).max()),
         "rms_diff_dbfs": car.rms_dbfs(float(np.sqrt((d * d).mean())), 32767.0),
         "spectral_corr": car.spectral_corr(ref, samples, full_scale=car.FULL_SCALE_INT16)}
    ok = (m["max_abs_diff_lsb"] <= b["max_abs_diff_lsb"]
          and m["rms_diff_dbfs"] <= b["rms_diff_dbfs"]
          and m["spectral_corr"] >= b["spectral_corr_min"])
    # Only the displayed metrics are rounded. Grade at the comparator's precision.
    m["rms_diff_dbfs"] = round(m["rms_diff_dbfs"], 2)
    m["spectral_corr"] = round(m["spectral_corr"], 6)
    return {**m, "proposed_budgets": "PASS" if ok else "FAIL"}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sequence", action="append", choices=SEQUENCES)
    ap.add_argument("--blocks", type=int, help="score only the first N blocks")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = {}
    for seq in a.sequence or SEQUENCES:
        ref = car.read_wav(os.path.join(REPO, REF.format(seq)))[0].astype(float)
        blocks = min(a.blocks or len(ref), len(ref) // vm.BLOCK_SIZE)
        bypassed, active = render(seq, blocks)
        ref = ref[:len(bypassed)]
        rows[seq] = {"without_lowcut": score(ref, bypassed),
                     "with_lowcut": score(ref, active)}
    text = json.dumps({
        "schema_version": 1, "issue": 946, "inputs": INPUTS,
        "kind": "effect of the scene low cut on a Classic carrier "
                "(proposed budgets; not a fidelity verdict or support claim)",
        "result": rows}, indent=2, sort_keys=True) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
