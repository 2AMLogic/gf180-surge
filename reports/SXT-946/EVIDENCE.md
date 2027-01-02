# The Sine voice path that failed Hell's Bells (issue #946, finding F-48a)

**Outcome.** The Hell's Bells dry render now agrees with the pinned engine on
two of the three proposed budgets. The rms budget is still missed, so the
verdict stays **FAIL**, dry and wet. RTL and model are exactly equal on the
smoke and canonical sequences. All six SXT-040 Sine renders now pass the same
proposed budgets; two did before.

The budgets are `[PROPOSED]` (#12) and were not changed. This record makes no
preset-support, listening-quality, synthesis or hardware claim.
Supported-preset delta: 0.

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

| RTL vs model, integer equality | blocks | fields | mono samples | mismatches |
|---|---|---|---|---|
| Bells smoke (`leaf48-smoke-bells-v1`) | 122 | 6,755 | 3,904 | 0 |
| Bells canonical (`sxt025-accept-v1`) | 26,250 | 813,925 | 840,000 | 0 |
| SXT-040, three carriers (`seq-notes-repeated-v1`) | 6,150 each | `exact-*.json` | 196,800 each | 0 |

The canonical run used Verilator 5.050 (`tools/compare_rtl_model_verilator.py`);
iverilog would have needed several hours. The smoke run used both, and the two
traces are byte-identical. That tool replaces one testbench check, the X-based
stream length guard, with its own count, and starts uninitialised state at
random values because Verilator is 2-state.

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
(`artifacts/cut-activation-probe.json`).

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
* The same two, and cause 3, undone in `tb_voice.sv` fail RTL exactness.
* A patch with active cuts still runs them.

## What is not fixed

* **The rms budget.** #946 reports that the engine differs from itself by
  −43.9 dBFS when built without fused multiply-add, which is already outside the
  −46 dBFS budget. This record did not repeat that measurement. Whether the
  budget suits this preset is for #12.
* **The wet tail.** Reverb 1's high-frequency decay floor (+27.7 dB in the
  16–22 kHz band) is a separate recorded finding and did not move.
* **Classic and SXT-043 carriers still lack the scene low cut.** The engine runs
  it there too. On the SXT-022 Attacky fixture it is most of the residual
  (`artifacts/classic-scene-lowcut.json`, `model/voice/measure_classic_lowcut.py`):

  | sequence | landed | with the low cut |
  |---|---|---|
  | `seq-notes-repeated-v1` | 2,328 / −33.3, FAIL | 341 / −63.0, PASS |
  | `seq-notes-coverage-v1` | 4,760 / −30.1, FAIL | 757 / −59.1, PASS |
  | `seq-modwheel-v1` | 12,686 / −32.3, FAIL | 14,973 / −38.0, FAIL |

  SXT-043, `seq-notes-repeated-v1`, measured once with an uncommitted patch:
  bass2 −32.8 → −71.2 dBFS and bass5 −22.4 → −55.4 dBFS, both FAIL → PASS;
  digibass stays FAIL at −16.6, for some other reason.

  These renders were **not** moved here. About ten leaves share that scene bus,
  several with their own testbench and with tests requiring byte-identity to
  SXT-022, so they have to move together (#948). Their committed FAIL
  verdicts stand. The landed renders were re-run and are byte-identical:
  SXT-022 on all three sequences, SXT-043 on `seq-notes-repeated-v1` for all
  three carriers.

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
python3 tools/run_sxt040_checks.py
python3 -m pytest tests/test_sxt946_sine_path.py
```
