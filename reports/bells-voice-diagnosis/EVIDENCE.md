# Why the Hell's Bells voice fails its dry reference (2027-01-02)

> **Historical baseline.** “Landed” here means the voice at `7fc7ec5c`,
> before #946. The diagnostic still reproduces `none@21` with that chain's
> fixed-point phase and Q10.21 signal. The other candidates use double
> precision phase. See [the Sine correction](../SXT-946/EVIDENCE.md) for
> the current fixed-point sweep, RTL checks and remaining dry and wet failures.

Part of #18 (finding F-48a, raised in #48). Hell's Bells is the one preset the
SXT-025 gate found. Two things stand between it and a complete wet preset:

- **The voice** (this record). With our own voice the wet render fails every
  full-render budget.
- **The effect path, separately.** Even when fed the *engine's* dry bus, the
  SXT-025 integration check FAILS one proposed sub-budget: over the tail, the
  16-22 kHz band deviates 25.67 dB from the reference
  (`reports/sxt-025/artifacts/compare__sxt025-accept-v1.json`). That is a
  Reverb 1 word-length and dither question for SXT-013. Fixing the voice does
  not fix it.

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
| landed model | 16,740 | -27.85 | 0.785 | 0.006 | +2.0 | FAIL |
| all four corrections, 21 fractional bits | 12,188 | -30.45 | 0.952 | 0.447 | -6.0 | FAIL |
| all four, 24 bits | 3,817 | -39.05 | 0.996 | 0.924 | -37.6 | FAIL (max, rms) |
| all four, 26 bits | 2,622 | -43.04 | 0.998 | 0.970 | -25.3 | FAIL (rms) |
| all four, 28 bits | 2,032 | -44.68 | 0.998 | 0.979 | -23.1 | FAIL (rms) |
| all four, double precision | 1,991 | -42.14 | 0.997 | 0.963 | -23.6 | FAIL (rms) |
| **engine, rebuilt with `-ffp-contract=off`** (STALE conversion, see below) | 1,555 | **-43.90** | 0.998 | 0.975 | -21.0 | **FAIL (rms)** |
| committed engine dry bus (check of this harness) | 0 | -300 (floor) | 1.000 | 1.000 | -300 (floor) | PASS |

Model samples become int16 the way every committed reference did: clip, scale
by 32767, truncate (`oracle_common.write_wav_mono16`). The first version of
this record rounded instead. That changed 160,003 samples of the landed render
by 1 LSB and made the engine differ from itself. With truncation the landed
render equals the committed model WAV byte for byte, and the engine's own dry
bus agrees exactly (`engine-same-build.json`, now scored from the committed
SXT-025 fixture, which needs no engine).

The `-ffp-contract=off` row could not be re-run: it needs that macOS build, and
its audio was not kept. Its file still holds the rounded numbers. The two
conversions differ by at most 1 LSB per sample, so the corrected rms lies
between -43.94 and -43.86 dBFS and the FAIL stands.

To save time, every row except the landed one was rendered under PyPy 3.11 and
scored under CPython 3.12. The 28-bit row was rendered under both: the WAV
files are byte-identical.

The landed row reproduces the recorded max and rms (16,740 / -27.851) exactly. Its
spectral value differs from the recorded 0.9212; the metric was redefined in
#110.

Wet bus through the existing Reverb 1 path, graded two ways. Both fail.

`tools/compare_fx_reference.py`, the comparator shared by the effect slices
(mono, full 17.5 s; tail budget -20 dB):

| voice feeding the reverb | rms dBFS | spectral | tail residual | |
|---|---|---|---|---|
| landed | -16.29 | 0.9133 | +2.1 dB | FAIL (max, rms, spectral, tail) |
| all four corrections, 28 bits | -33.75 | 0.9987 | -15.5 dB | FAIL (max, rms, tail) |

`model/integration/compare_integration.py`, the SXT-025 gate (tail budget
-50 dB, band budget 1 dB):

| dry bus feeding the reverb | tail residual | worst tail band | overall |
|---|---|---|---|
| engine (SXT-025 record) | -52.82 dB | 25.67 dB in 16000-22000 Hz | FAIL on the band-energy sub-budget |
| landed voice | +1.07 dB | 27.75 dB in 16000-22000 Hz | FAIL against proposed budgets |
| all four corrections, 28 bits | -7.73 dB | 27.66 dB in 16000-22000 Hz | FAIL against proposed budgets |

Both voice-fed renders also fail the decay-curve budget of 1 dB. The maximum
deviations are 5.69 dB for the landed voice and 1.27 dB for the 28-bit
candidate. Only the engine-fed row passes both broadband tail and decay.

The shared comparator has no band-energy check, so its table alone would hide
the effect-path failure. The dB columns follow each tool's own definition and
are not comparable across the two tables.

## 2. Causes

Each was found by reading the pinned engine and comparing behaviour; no engine
code is copied. The last column is double precision with that one correction
removed (all four present: -42.14 dBFS, -23.6 dB on the first note).

| # | defect in the landed model | evidence | without this correction |
|---|---|---|---|
| 1 | Per-oscillator low/high cut filters run. The engine has them off for this old patch | `engine-cut-probe.json`: all six parameters are **inert** in the engine; the control parameter changes the render | -27.88, +2.7 dB: **decisive** |
| 2 | The character filter restarts from zero every block. The engine keeps its state | `SineCore.block` sets `o1 = o2 = 0` per call | -27.50, +2.8 dB: **decisive** |
| 3 | The scene low cut (-72, 6.9 Hz) is not applied | same probe: the engine reacts to it | -41.06, -16.4 dB: visible on the first note |
| 4 | FM oscillators output the sine after the phase step; the engine outputs before it | source reading only | -41.82, -22.6 dB: **not discriminated** on this carrier |
| 5 | 21 fractional bits are too few for the FM source | the bits rows above | see section 1 |

`engine-cut-probe.json` is a new run, on the pinned Linux x86_64 oracle
(`oracle/fetch-and-build.sh --prebuilt`). The first probe ignored a failed
patch load and never checked that its writes landed, so it could not tell an
inert parameter from an experiment that did not happen. The probe now refuses
unless the preset blob matches, the load succeeds, all 16 effect slots read
back Off, every parameter reads back at its new value, and the control changes
the render. The answer is the same: all six are inert.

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
4. Resolve the Reverb 1 tail-band failure (SXT-013). It is independent of the
   voice.
5. Run the integrated wet gate, including the wrong-order control.

Only the baseline uses fixed-point phase. The other rows measure signal
precision on one preset and one sequence. No listening test was run.

## 5. Reproduce

Both wet inputs and outputs were regenerated on Linux x86_64 (Intel Xeon
Platinum 8488C, glibc 2.39) with CPython 3.12.3, NumPy 2.4.2 and
`OPENBLAS_NUM_THREADS=1`. The dry WAVs came directly from the two
`--candidate` runs. Both wet WAV hashes matched the earlier records
exactly. This identifies the rerun environment only. The original run's
environment is unknown and cross-host byte equality remains unproved.

| candidate | dry WAV SHA-256 | wet WAV SHA-256 |
|---|---|---|
| `none@21` | `e095d007ad0a070256d6b32c09bb43245ae8b058b564b0221e41be4d51570a04` | `beccc60d4b95b5880fcd7f30687d952dea936835a54b7e2299d934a7dfb411d9` |
| `cuts+order+char+hp@28` | `6fe3f1d36da028e12aa713ab8e50a0e6bf92f0b4f601f1c070630fe6b9de2d6a` | `a424ec517b9b3ad56a126569ac367fcca62f7181e7ee2f3e6c357475e737a386` |

```bash
export OPENBLAS_NUM_THREADS=1
python model/voice/diagnose_bells_voice.py --out ablation.json      # about 2 min, 4 jobs
for candidate in none@21 cuts+order+char+hp@28; do
  mkdir -p "$candidate"
  python model/voice/diagnose_bells_voice.py --candidate "$candidate" --wav "$candidate/dry.wav"
  python model/integration/run_model.py --sequence sxt025-accept-v1 \
    --voice-dry-wav "$candidate/dry.wav" --out-dir "$candidate"
  sha256sum "$candidate"/*.wav
  python tools/compare_fx_reference.py --model "$candidate/model__sxt025-accept-v1-wet.f32.wav" \
    --ref reports/sxt-025/fixtures/hells_bells__sxt025-accept-v1-wet.f32.wav \
    --preset bells --json "$candidate/wet.json"
  # Expected exit 1 for the integration FAIL on each candidate.
  label="landed voice"
  if [ "$candidate" = "cuts+order+char+hp@28" ]; then label="all four corrections, 28 bits"; fi
  python model/integration/compare_integration.py --sequence sxt025-accept-v1 \
    --artifacts "$candidate" --issue-label "Hell's Bells voice diagnosis (#18): $label"
done
python model/voice/diagnose_bells_voice.py --fixture-control
# external engine, cpython 3.11:
python model/voice/diagnose_bells_voice.py --probe-cuts
ORACLE_BUILD_DIR_REL=build-py311-fpcontract-off \
  python model/voice/diagnose_bells_voice.py --engine-control
```
