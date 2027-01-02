#!/usr/bin/env python3
"""Word-length sweep and cause ablation for the Sine FM voice path (#946).

Renders the SXT-025 acceptance sequence for Hell's Bells through the frozen
voice model (`voice_model.VoiceV2`), changing only the Sine oscillator, and
scores each render against the committed engine dry render with
tools/compare_audio_reference.py's metrics and proposed budgets (unchanged).

  sSS/pPP      SS fractional bits for the signal words and coefficients, PP
               for the phase accumulator and the per-sample phase increment.
               Both are fixed point. s28/p28 is the frozen model and uses its
               code unchanged.
  undo-CAUSE   s28/p28 with one correction removed: cuts (run the cut biquads
               at the stored values), char (restart the character filter every
               block), order (output after the phase step), lowcut (no scene
               low cut)

Exit 0 = completed; the verdicts are in the JSON.
"""

import argparse
import functools
import json
import math
import multiprocessing
import os
import sys
import wave

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in ("model/voice", "tools"):
    sys.path.insert(0, os.path.join(REPO, p))

import voice_model as vm  # noqa: E402

INPUTS = "model/voice/bells_inputs.json"
SEQ = "model/integration/sequences/sxt025-accept-v1.json"
REF = "reports/SXT-042/artifacts/reference-sxt025-accept-v1-bells-dry.wav"
FROZEN = "s28/p28"
CAUSES = ("cuts", "char", "order", "lowcut")
TABLE = ["s21/p28", "s24/p28", "s26/p28", FROZEN, "s30/p28",
         "s28/p24", "s28/p32", "s28/p40"] + ["undo-" + c for c in CAUSES]
FIRST_NOTE = 18000              # samples before the second note-on


def core_class(signal, phase, undo):
    """SineCore at other word lengths, or with one correction removed."""
    def rounded(x, frm, to):
        return vm.qround_half_up(x, frm - to)

    class Core(vm.SineCore):
        def generate(self, omega_q28, depth, master):
            if master is None or (signal, phase, undo) == (28, 28, None):
                return super().generate(omega_q28, depth, master)
            # the exact angular step, requantized at the swept phase length
            w, out = self.omega_exact, []
            w = int(math.floor(w * (1 << phase) + 0.5))
            pi = int(math.floor(math.pi * (1 << phase) + 0.5))
            two = int(math.floor(2 * math.pi * (1 << phase) + 0.5))
            for m in master:
                if undo != "order":
                    out.append(self.sine(self.phase))
                y = self.phase + w + rounded(depth * m, vm.FQ + signal, phase) + pi
                self.phase = y % two - pi
                if undo == "order":
                    out.append(self.sine(self.phase))
            return out

        def sine(self, p):
            num, den = sin_parts(p, phase)
            return ((num << signal) + (den >> 1)) // den

        def char_filter(self, out):
            if undo == "char":
                self.char_y = 0
            super().char_filter(out)

    return Core


def sin_parts(x, f):
    """voice_model._pade_sin_parts at f fractional bits; value = num / den."""
    z = x * x
    num = 479249 * z - (52785432 << 2 * f)
    num = z * num + (1640635920 << 4 * f)
    num = z * num - (11511339840 << 6 * f)
    den = 18361 * z + (3177720 << 2 * f)
    den = z * den + (277920720 << 4 * f)
    den = z * den + (11511339840 << 6 * f)
    return -x * num, den << f


def render(name, max_blocks=None):
    undo = name[5:] if name.startswith("undo-") else None
    signal, phase = (28, 28) if undo else (int(v[1:]) for v in name.split("/"))
    if undo not in (None, *CAUSES):
        raise SystemExit(f"REFUSING: unknown candidate {name!r}")
    inp = vm.InputsV2(os.path.join(REPO, INPUTS))
    if undo == "cuts":
        with open(os.path.join(REPO, INPUTS), encoding="utf-8") as f:
            g = json.load(f)["graph_echo"]
        inp.sine_cuts = [tuple(g[f"osc{i}"]["p"][3:5]) for i in (1, 2, 3)]
    if undo == "lowcut":
        inp.scene_lowcut = None
    if undo in ("char", "order") or name != FROZEN and undo is None:
        vm.SINE_FQ = signal
        core = core_class(signal, phase, undo)
        vm.SineCore = core

        init = vm.VoiceV2._sine_init

        def sine_init(self):
            init(self)
            for i, c in enumerate(self.sine):
                p = self.pitch_voice + inp.osc_pitch_offsets[i]
                c.omega_exact = (2 * math.pi * vm.MIDI_0_FREQ * 2 ** (p / 12)
                                 / (vm.SR * vm.OSC_OVERSAMPLING))
        vm.VoiceV2._sine_init = sine_init

    with open(os.path.join(REPO, SEQ), encoding="utf-8") as f:
        events = json.load(f)["events"]
    with wave.open(os.path.join(REPO, REF)) as w:
        blocks = w.getnframes() // vm.BLOCK_SIZE
    blocks = min(blocks, max_blocks or blocks)
    amp = vm.db_to_linear(vm.qint(inp.master_db))
    halfband = vm.HalfbandD2()
    lowcut = None if inp.scene_lowcut is None else vm.SceneLowCut(inp.scene_lowcut)
    voices, ei, out = [], 0, []
    for b in range(blocks):
        while ei < len(events) and -(-events[ei]["t"] // vm.BLOCK_SIZE) <= b:
            e = events[ei]
            ei += 1
            if e["type"] == "note_on":
                voices.append(vm.VoiceV2(inp, e["note"], e["velocity"]))
                continue
            for v in reversed(voices):
                if v.key == e["note"] and v.gate:
                    v.aeg.release()
                    v.feg.release()
                    v.gate = False
                    break
        left, right = [0] * vm.BLOCK_SIZE_OS, [0] * vm.BLOCK_SIZE_OS
        voices = [v for v in voices if v.process_block(b, left, right, None)]
        for x in vm.scene_post(halfband, lowcut, left):
            m = vm.limit_i(vm.qmul(x, amp), -vm.ONE, vm.ONE)
            out.append((m * 32767) >> vm.FQ if m >= 0 else -((-m * 32767) >> vm.FQ))
    return out


def score(samples, max_blocks=None):
    import numpy as np
    import compare_audio_reference as car
    ref = car.read_wav(os.path.join(REPO, REF))[0].astype(float)
    mod = np.asarray(samples, dtype=float)
    if max_blocks:
        ref = ref[:max_blocks * vm.BLOCK_SIZE]
    if len(ref) != len(mod):
        raise SystemExit("REFUSING: frame count differs from the reference")
    d, b = ref - mod, car.PROPOSED
    m = {"max_abs_diff_lsb": float(np.abs(d).max()),
         "rms_diff_dbfs": car.rms_dbfs(float(np.sqrt((d * d).mean())), 32767.0),
         "spectral_corr": car.spectral_corr(ref, mod, full_scale=car.FULL_SCALE_INT16),
         "first_note_residual_rel_db": float(10 * np.log10(
             (d[:FIRST_NOTE] ** 2).mean() / (ref[:FIRST_NOTE] ** 2).mean()))}
    m["within_budget"] = {
        "max_abs_diff_lsb": m["max_abs_diff_lsb"] <= b["max_abs_diff_lsb"],
        "rms_diff_dbfs": m["rms_diff_dbfs"] <= b["rms_diff_dbfs"],
        "spectral_corr": m["spectral_corr"] >= b["spectral_corr_min"]}
    m["verdict"] = "PASS" if all(m["within_budget"].values()) else "FAIL"
    return m


def row(name, max_blocks=None):
    return {"candidate": name, **score(render(name, max_blocks), max_blocks)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out")
    ap.add_argument("--candidate", action="append", help="default: the table")
    ap.add_argument("--blocks", type=int,
                    help="score only the first N blocks (the tests' short form)")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    # one process per row: a row may replace model classes in its process
    with multiprocessing.get_context("spawn").Pool(a.jobs, maxtasksperchild=1) as pool:
        rows = pool.map(functools.partial(row, max_blocks=a.blocks),
                        a.candidate or TABLE, chunksize=1)
    text = json.dumps({
        "schema_version": 1, "issue": 946, "frozen_candidate": FROZEN,
        "kind": "word-length sweep and cause ablation, Hell's Bells dry "
                "(proposed budgets; not a fidelity verdict or support claim)",
        "reference": REF, "sequence": SEQ, "result": rows,
        **({"first_blocks_only": a.blocks} if a.blocks else {}),
    }, indent=2, sort_keys=True) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
