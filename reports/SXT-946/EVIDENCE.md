# The Sine voice path that failed Hell's Bells (issue #946, finding F-48a)

**Outcome.** The Hell's Bells dry render now agrees with the pinned engine on
two of the three proposed budgets. The rms budget is still missed, so the
verdict stays **FAIL**, dry and wet. RTL and model are exactly equal on the
smoke and canonical sequences. All six SXT-040 Sine renders now pass the same
proposed budgets; two did before.

The budgets are `[PROPOSED]` (#12) and were not changed. This record makes no
preset-support, listening-quality, synthesis or hardware claim.
Supported-preset delta: 0.

**Scope of PR #949.** This is the Sine portion of #946. The Classic
requirement in #946 remains open. #948 tracks the coordinated scene-bus
change, native flag readback, RTL checks and evidence republication across
Classic, wavetable and play-mode leaves. Its prerequisite is the Sine work
here. The Attacky experiment below measures the outstanding gap.

## Results

Reference: pinned engine `surge@58914e59`, 48 kHz, dry unless stated.
Budgets: max ≤ 3500 LSB (wet: 8192 at 24 bits), rms ≤ −46 dBFS, spectral ≥ 0.98.

| Hell's Bells, `sxt025-accept-v1` | max LSB | rms dBFS | spectral | verdict |
|---|---|---|---|---|
| dry, before | 16,740 | −27.85 | 0.785 | FAIL |
| dry, now | 1,791 | **−41.48** | 0.9972 | **FAIL** (rms only) |
| wet (Reverb 1), before | 1,748,980 | −16.29 | 0.913 | FAIL |
| wet (Reverb 1), now | 255,129 | **−30.62** | 0.9982 | **FAIL** (max, rms, tail) |

| SXT-040 carrier | sequence | before: max / rms / spectral | now | verdict |
|---|---|---|---|---|
| badnews | coverage | 210 / −61.7 / 0.9700 | 18 / −76.5 / 0.9998 | FAIL → PASS |
| badnews | repeated | 62 / −71.1 / 0.9752 | 18 / −77.1 / 0.9997 | FAIL → PASS |
| tentacles | coverage | 3,458 / −26.4 / 0.9867 | 10 / −91.2 / 1.0000 | FAIL → PASS |
| tentacles | repeated | 3,165 / −27.9 / 0.9892 | 2 / −101.9 / 1.0000 | FAIL → PASS |
| popcorn2k | coverage | 1,789 / −47.2 / 0.9908 | 694 / −53.1 / 0.9990 | PASS → PASS |
| popcorn2k | repeated | 906 / −49.1 / 0.9836 | 730 / −50.1 / 0.9876 | PASS → PASS |

| RTL vs model, integer equality | blocks | checkpoints | fields | mono samples | mismatches |
|---|---|---|---|---|---|
| Bells smoke (`leaf48-smoke-bells-v1`) | 122 | 193 | 6,755 | 3,904 | 0 |
| Bells canonical (`sxt025-accept-v1`) | 26,250 | 23,255 | 813,925 | 840,000 | 0 |
| Bad News (`seq-notes-repeated-v1`) | 6,150 | 411 | 39,045 | 196,800 | 0 |
| Tentacles (`seq-notes-repeated-v1`) | 6,150 | 411 | 32,880 | 196,800 | 0 |
| Popcorn 2K (`seq-notes-repeated-v1`) | 6,150 | 6,507 | 618,165 | 196,800 | 0 |

The canonical run used Verilator 5.050 (`tools/compare_rtl_model_verilator.py`);
iverilog would have needed several hours. The smoke run used both, and the two
traces are byte-identical. That tool replaces one testbench check, the X-based
stream length guard, with its own count, and starts uninitialised state at
random values because Verilator is 2-state.

The comparator now checks the declared stimulus files, control length,
consecutive block numbers and 32 samples per block on both sides, up to the
block count in `init.hex`. These checks are shared by both simulators and by
the Sine `--trace` reuse path. The parser checks each row's exact width
before combining fields. The comparator checks both traces against the
checkpoint requests in the control stream.
Each requested block and slot needs one state and 64 oscillator samples.
This includes eight retiring voices per SXT-040 run that the old model
omitted from grading. The requests themselves are checked against the declared
cadence (blocks 0 and 1, every 64th block, every block of a released voice),
because the runner derives a request and its model record from one predicate
and could lose both. A comparison holds a lock on its run directory from
reading the model to writing the report. Before that, a mutant run overlapped
by a clean run in the same directory could be graded on the clean trace.
If the directory cannot be opened or locked, the comparator replaces the
previous verdict at a writable output path with `comparison: NOT_RUN` and
zero coverage, as it does for input and simulator failures. The rerun
reproduced the canonical and three SXT-040
trace hashes. The full counts above refer to comparisons that ran.

SXT-042's keytrack controls were re-run on the corrected voice. Zeroing the
cutoff route, and swapping its source for velocity, could not be told apart from
the baseline before; both now degrade every metric (`reports/SXT-042/EVIDENCE.md`
§13).

## The causes

1. **Cuts that should not run.** Whether an oscillator cut runs is a
   `deactivated` flag, not its value, and a cut left at the end of its range is
   not an identity. The flags are now read from the engine's own saved state and
   checked against the loader's migration rule (`oracle/patch_deactivation.py`).
   Hell's Bells and all three SXT-040 carriers have every oscillator cut
   deactivated. A sidecar without flags is refused.
2. **Character filter state.** One state per oscillator per voice, kept across
   blocks. It starts at zero: the pinned class can seed itself from the first
   sample, but its `starting` flag is initialised false. SXT-040 had modelled
   that seeding and is corrected too.
3. **Scene low cut.** The −72 minimum is a 6.875 Hz high-pass, and the engine
   runs it. It is now modelled for Hell's Bells and SXT-040.
4. **Output before the phase step** in the FM branch.
5. **Word length.** Sine signals and coefficients went from Q10.21 to Q3.28.

With cuts switched on in a test configuration, the model follows the engine as
well: residual −26.5 dB, against +17.2 dB with the flags inverted
(`artifacts/cut-activation-probe.json`). The probe refuses unless the preset
blob matches the SXT-025 record, both loads succeed, all 16 FX slots read back
Off and the cut flags and values are the intended ones. It was re-run with
those checks on the pinned prebuilt engine: every residual is unchanged, and
the record now names the preset blob and the loaded engine module.

Causes 1 and 3 have to be corrected together. On badnews and tentacles,
removing the cuts alone makes the render worse, because the wrongly run low
cuts were partly standing in for the missing scene low cut.

## Word length and ablation

`artifacts/word-length-sweep.json`, canonical dry render. `sSS/pPP` is the
number of fractional bits in the signal words and in the phase.

| candidate | max LSB | rms dBFS | spectral | first-note residual dB |
|---|---|---|---|---|
| s21/p28 | 12,166 | −30.4 | 0.952 | −6.0 |
| s24/p28 | 3,743 | −39.5 | 0.9963 | −38.2 |
| s26/p28 | 2,694 | −42.8 | 0.9976 | −24.9 |
| **s28/p28 (used)** | **1,791** | **−41.5** | **0.9972** | **−22.8** |
| s30/p28 | 2,002 | −42.0 | 0.9973 | −22.8 |
| s28/p24 | 3,182 | −40.3 | 0.9966 | −15.9 |
| s28/p32 | 1,764 | −41.4 | 0.9973 | −23.0 |
| s28/p40 | 1,760 | −41.4 | 0.9973 | −23.1 |
| undo cause 1 | 15,770 | −28.7 | 0.727 | +2.6 |
| undo cause 2 | 19,982 | −27.5 | 0.792 | +2.8 |
| undo cause 3 | 2,840 | −40.6 | 0.9971 | −16.4 |
| undo cause 4 | 1,906 | −41.2 | 0.9972 | −21.9 |

From 26 signal bits up, rms moves between −41.4 and −42.8 dBFS with no trend:
the FM chain amplifies rounding, so a longer word gives a different error, not a
smaller one. 28 bits was chosen because the signal then shares the phase's
Q3.28 format, still fits 32 bits with headroom to ±8, and has the smallest max
error of the lengths that fit. s26 has the better rms and a worse max; neither
meets the rms budget.

Cause 4 is a correctness fix with almost no measurable effect on this render.

## Checks that fail when a cause comes back

`tests/test_sxt946_sine_path.py`:

* Undoing cause 1, and separately cause 2, leaves a first-note residual above
  0 dB against the engine; the limit is −20 dB and the model gives −29.8 dB.
* On the 25-block control the clean RTL matches all 800 mono samples. The
  bench receives the stored low and high cut coefficients for all three
  oscillators with their activation flags off. Running both cuts anyway,
  resetting character state and bypassing the scene filter separately
  produce 96, 100 and 41 mismatches respectively before early termination.
  A control requires nonzero coverage and two unequal integer values.
* A patch with active cuts still runs them.

In `tests/test_sxt040_sine.py`, Popcorn 2K notes 84–89 start together at
velocity 103. Clipping the halfband output before the low cut changed block
0 sample 11 from −673478 to −673125. Clipping the sum before decimation
and passing the full halfband output to the filter restores agreement on
all 128 samples. Adding note 90 also exercises clipping before decimation.
The sidecar checks reject non-boolean cut flags and reserve the oscillator
probe for the SXT-043 schema. `tests/test_verilator_comparison.py` exercises
missing and short inputs, stale output, load warnings, duplicate slots,
missing state, incomplete oscillator blocks, a checkpoint lost from the request
and the record together, and a mutant run overlapped by a clean one. A bench
that writes no mono samples, and a model shortened against its `init.hex`,
both read `NOT_RUN` (`tests/test_sxt040_sine.py`). The cut probe's refusals are
in `tests/test_oracle_requalification.py`. The Bad News terminal-block
control in `tests/test_sxt040_sine.py` detects a one-word error after release
even though the rendered audio agrees (SXT-040 §2).

### Comparator regression checks (PR #949)

* Removing the last field from the Bells T row previously counted 17
  missing values as mismatches. Icarus 12 and Verilator 5.050 now report
  NOT_RUN with zero coverage. An extra integer on the Bad News S row at
  block 137, slot 0 gives the same refusal through `--trace`.
* With an unreadable run directory and a writable report outside it,
  both backends replaced a prior PASS with NOT_RUN. Icarus exited 1 and
  Verilator exited 2. The tests also inject a lock failure after open.
* SXT-035 alone allows a diagnostic interval. With `--ckpt-every 1`,
  note 60 at velocity 30 from sample 0 to 320 and a 0.01 s tail, Icarus
  and Verilator produced identical traces and PASS on 25 checkpoints,
  725 fields and 800 mono samples. Dropping the request and model record
  together at block 2 gives NOT_RUN in
  `tests/test_sxt022_rtl_harness_reporting.py::test_modwheel_diagnostic_cadence`.
  The three default SXT-035 runs reproduced the voice checkpoint counts in
  [the SXT-035 record](../sxt-035/EVIDENCE.md) and the committed model WAVs.

## What is not fixed

* **The rms budget.** #946 reports that the engine differs from itself by
  −43.9 dBFS when built without fused multiply-add, which is already outside the
  −46 dBFS budget. This record did not repeat that measurement. Whether the
  budget suits this preset is for #12.
* **The wet tail.** The voice-fed run fails relative RMS (−6.07 dB),
  decay curve (1.68 dB maximum deviation) and band energy (27.68 dB
  deviation at 16–22 kHz). The [engine-fed run](../sxt-025/artifacts/compare__sxt025-accept-v1.json)
  isolates a 25.67 dB deviation in that band. The voice-fed run alone
  cannot attribute the difference to Reverb 1.
* **Classic and SXT-043 carriers still lack the scene low cut.** The
  filter-only comparison on the SXT-022 Attacky fixture uses two explicit
  branches and the same pinned reference
  (`artifacts/classic-scene-lowcut.json`, `model/voice/measure_classic_lowcut.py`):

  | sequence | bypassed | with the low cut |
  |---|---|---|
  | `seq-notes-repeated-v1` | 2,328 / −33.3, FAIL | 341 / −63.0, PASS |
  | `seq-notes-coverage-v1` | 4,760 / −30.1, FAIL | 757 / −59.1, PASS |
  | `seq-modwheel-v1` | 12,686 / −32.3, FAIL | 14,973 / −38.0, FAIL |

  **The SXT-043 trial findings are withdrawn.** The Digibass trial used
  the invalid revision-1 reference (peak 1 LSB). The unmodified Digibass
  model on `seq-notes-repeated-v1` still scores **FAIL** against
  [revision 2](../SXT-043/artifacts/rev2/budget-digibass-seq-notes-repeated-v1.json)
  with 3,013 LSB maximum error, −33.90 dBFS rms and 0.998225 spectral
  correlation. This comparison uses the reference with peak 14,437 LSB.
  #948 requires new trials against revision 2 for all three carriers.

  The Attacky trial grades the full-precision metrics before rounding for
  display. A −45.99859587 dBFS residual still fails when shown as −46.00.
  All three trials reproduced with unchanged results.

  The committed SXT-022 and SXT-043 renders and verdicts are unchanged.
  Several Classic leaves require byte equality to SXT-022, so the corrected
  renders must move together. The Attacky regression checks that removing
  the filter fails the proposed budget regardless of the runner's default.

## Reproduce

```bash
# needs the pinned engine
python3 model/voice/extract_inputs_v2.py --help
python3 model/voice/probe_sine_cuts.py --help
# does not
python3 model/voice/sweep_sine_word_length.py --out reports/SXT-946/artifacts/word-length-sweep.json
python3 model/voice/measure_classic_lowcut.py --out reports/SXT-946/artifacts/classic-scene-lowcut.json
python3 model/voice/run_model.py --inputs model/voice/bells_inputs.json \
  --sequence model/integration/sequences/sxt025-accept-v1.json --out-dir /tmp/bells
python3 tools/compare_rtl_model_verilator.py --run-dir /tmp/bells
python3 tools/run_sxt040_checks.py --simulator verilator
python3 -m pytest tests/test_sxt946_sine_path.py tests/test_sxt040_sine.py tests/test_verilator_comparison.py
```
