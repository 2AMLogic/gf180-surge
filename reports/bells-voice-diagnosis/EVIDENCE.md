# Why the Hell's Bells voice fails its dry reference (2027-01-02)

Part of #18 (finding F-48a, raised in #48). Hell's Bells is the one preset the
SXT-025 gate found. Its effect path already matches the engine when fed the
engine's dry bus. With our own voice the wet render fails, so the voice is what
stands between us and one complete wet preset.

**Status: diagnosis only.** The landed voice model and RTL are unchanged and
still **FAIL**. No preset is supported by this record.

## 1. Result

`model/voice/diagnose_bells_voice.py` swaps the Sine oscillator chain in memory
and scores the full acceptance sequence against the committed engine dry
render, with the metrics and proposed budgets of
`tools/compare_audio_reference.py` (max 3,500 LSB, rms -46 dBFS, spectral
corr 0.98). "First note" is the residual over the first 18,000 samples,
relative to the reference.

| candidate | max LSB | rms dBFS | spectral | waveform corr | first note, dB | |
|---|---|---|---|---|---|---|
| landed model | 16,741 | -27.85 | 0.785 | 0.006 | +2.0 | FAIL |
| all four corrections, 21 fractional bits | 12,188 | -30.45 | 0.952 | 0.447 | -6.0 | FAIL |
| all four, 24 bits | 3,818 | -39.05 | 0.996 | 0.924 | -37.6 | FAIL |
| all four, 26 bits | 2,623 | -43.04 | 0.998 | 0.970 | -25.3 | FAIL (rms) |
| all four, 28 bits | 2,033 | -44.68 | 0.998 | 0.979 | -23.1 | FAIL (rms) |
| all four, double precision | 1,991 | -42.13 | 0.997 | 0.963 | -23.6 | FAIL (rms) |
| **engine, rebuilt with `-ffp-contract=off`** | 1,555 | **-43.90** | 0.998 | 0.975 | -21.0 | **FAIL (rms)** |
| engine, requalified build (check of this harness) | 1 | -97.5 | 1.000 | 1.000 | -67.1 | PASS |

The landed row reproduces the recorded max and rms (16,740 / -27.851). Its
spectral value differs from the recorded 0.9212; the metric was redefined in
#110.

Wet bus through the existing Reverb 1 path (mono, full 17.5 s):

| voice feeding the reverb | rms dBFS | spectral | tail residual | |
|---|---|---|---|---|
| landed | -16.29 (as recorded) | 0.913 | +2.1 dB | FAIL |
| all four corrections, 28 bits | -33.75 | 0.9987 | -15.5 dB | FAIL (max, rms, tail) |

## 2. Causes

Each was found by reading the pinned engine and comparing behaviour; no engine
code is copied. The last column is double precision with that one correction
removed (all four present: -42.13 dBFS, first note -23.6 dB).

| # | defect in the landed model | evidence | without this correction |
|---|---|---|---|
| 1 | Per-oscillator low/high cut filters run. The engine has them off for this old patch | `engine-cut-probe.json`: all six parameters are **inert** in the engine; the control parameter changes the render | -27.88, +2.7 dB: **decisive** |
| 2 | The character filter restarts from zero every block. The engine keeps its state | `SineCore.block` sets `o1 = o2 = 0` per call | -27.50, +2.8 dB: **decisive** |
| 3 | The scene low cut (-72, 6.9 Hz) is not applied | same probe: the engine reacts to it | -41.05, -16.4 dB: visible on the first note |
| 4 | FM oscillators output the sine after the phase step; the engine outputs before it | source reading only | -41.81, -22.6 dB: **not discriminated** on this carrier |
| 5 | 21 fractional bits are too few for the FM source | the bits rows above | see section 1 |

On cause 5: FM depth is 0 dB through two FM stages, so a small error in the
modulator integrates into a large phase error.

The bits rows are not monotonic on the first note (24 bits reads better than
28). With a residual this sensitive to rounding, single rows are samples, not a
ranking; the step from 21 to 24 and above is the finding.

## 3. The rms budget on this carrier

The engine built without FMA misses the proposed -46 dBFS rms budget against
the engine built with it (-43.90 dBFS), and the corrected model lands in the
same range. A waveform residual here therefore measures rounding as well as
correctness. This is evidence for the budget freeze (#12). **No budget is
changed here**, and the corrected chain is reported as FAIL.

## 4. What is left for one complete wet preset

1. Correct causes 1 to 4 in the voice model and choose the oscillator word
   length (24 fails max; 26 and 28 pass max and spectral). Re-issue the
   evidence bound to the old render.
2. Put the same change in the RTL where it applies and re-prove RTL equals
   model.
3. Operator, through #12: how to grade a carrier whose reference is this
   sensitive to rounding, or choose another carrier.
4. Run the integrated wet gate, including the wrong-order control.

Limits: phase is double precision in every candidate, so the bits rows are not
an RTL word-length proof. One preset and one sequence. No listening test.

## 5. Reproduce

```bash
python model/voice/diagnose_bells_voice.py --out ablation.json      # about 2 min, 4 jobs
python model/voice/diagnose_bells_voice.py --candidate cuts+order+char+hp@28 --wav dry.wav
python model/integration/run_model.py --sequence sxt025-accept-v1 \
  --voice-dry-wav dry.wav --out-dir OUT
# external engine, cpython 3.11:
python model/voice/diagnose_bells_voice.py --probe-cuts
ORACLE_BUILD_DIR_REL=build-py311-fpcontract-off \
  python model/voice/diagnose_bells_voice.py --engine-control
```
