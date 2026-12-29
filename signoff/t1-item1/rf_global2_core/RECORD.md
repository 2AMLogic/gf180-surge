# rf_global2_core multiplier-sharing pilot (#580, 2026-12-29)

The original at `26e2c778` evaluated five products per channel at each
of two slot call sites. The pilot at `04c0279e` selects the slot, channel
and coefficient **before** a single signed multiplier. Each slot retains
two 80-bit registers per channel. The 32×32 feedforward product plus an
80-bit state fits in 81 signed bits. Both feedback products use that entire
sum and round at 29 fractional bits before subtracting. Only the audio
result saturates to 32 bits. Inputs and coefficients are held stable by
the caller through `block_done`.

## Synthesis — NO_VERDICT

The one guarded run, on RTL `04c0279e`, exited **1 at the 1,800 s Yosys limit**.
Full synthesis of the occupancy fix is **NOT_RUN**. The post-fix operator
counts below come from the diagnostic pre-ABC probe.
The last recorded step was `4.22.1. Extracting gate netlist` in generic
ABC. The scratch directory contained the 4,130,382-byte ABC input BLIF.
At 09:17:46 UTC, Yosys had used 00:00:06 CPU and its ABC child 00:06:09.
At 09:40:45 the readings were 00:00:06 and 00:28:41. ABC advanced
22:32 CPU in 22:59 elapsed. Its process had exited after the timeout.

`request.json`, `exit_status.txt`, `failure.txt` and `timeout-progress.txt`
record the attempt. No report or mapped netlist was produced. Instance count
is unavailable. Mapped-port checks, P&R, timing, RTL-to-netlist equivalence
and Surge fidelity are **NOT_RUN** for this pilot. The existing tests still
reject the block-done-only shell, the missing-input shell and instance claims
on each of the five census groups' timeout records.

The partial item 1 inventory still covers 4/11 groups. The remaining netlist
decision for this group is [#922](https://github.com/2AMLogic/gf180-surge/issues/922).

### Synthesis inputs and command

The `sv2v` route defines `SYNTHESIS`. The open_pdks revision for gf180mcuD
is `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. The 9-track
`gf180mcu_fd_sc_mcu9t5v0__tt_025C_1v80` Liberty SHA-256 is
`c0b6946a2d48a4604c687a29d3c8b1e05b3da5a42866b21592eaacfeae6e9ca7`.
The RTL SHA-256 for this synthesis attempt is
`0165415ccbf20960356f24b2dfdb95f2bf4694733ea20685a98f9ebf43d335b1`.
The host supplied the pinned sv2v v0.0.13 and Yosys 0.67+post
`b8e7da6f40ae8f552c116bf6c359b07c6533e159`, with bundled ABC 1.01
(compiled 2026-12-28). The isolated environment supplied the tagged
`klayout-tools==0.9.2`. The invocation below uses an executable scratch
directory and the PDK root containing the pinned variant. Run at the recorded
revision to reproduce the original inputs. The run used a
short private TMPDIR, with `COLUMNS=1000` set by `regen.py`.

```sh
scratch=$(mktemp -d "$PWD/.global2-tools.XXXXXXXX")
uv venv "$scratch/synth"
uv pip install --python "$scratch/synth/bin/python" klayout-tools==0.9.2
KLT="$scratch/synth/bin/klt" python3 signoff/t1-item1/regen.py rf_global2_core
cat signoff/t1-item1/rf_global2_core/exit_status.txt
```

For publication, the installed Yosys data directory prefix on the
`techmap.v` frontend line of the generated excerpt is abbreviated
`<yosys-data>/`. All pass numbers and cell counts come from `regen.py`.

## Exactness and cycle measurements

**Historical exactness finding — FAIL.** The review of `dace3878` triggered
#580's exactness stop. An unoccupied slot skipped processing but retained
the previous occupant's four registers. With the expanded bench, both the
original RTL (`26e2c778`) and the reviewed pilot matched 10/12 cases.
All 72 blocks ran on each. The two six-block unload/reload cases produced
68 wrong output words for slot 1 and 52 for slot 2, plus five mismatching
checkpoints per case. On the first slot 1 reload, the model expected 34,375
at left frame 0 and the RTL returned 38,148.

The corrected RTL (SHA-256
`5ab1a94ff529c6027c9601f1e2188d59ce4dac02f1de8e2f618f6d4feb070e9c`)
clears each unoccupied slot in GATE, including during whole-block bypass.
Occupied slots retain their history while disabled. Each new case primes both
slots, unloads and reloads one with its peer active, repeats the unload under
bypass, then reloads and disables the occupied slot. Every block checks
the audio, both slots' state and the ring flag.

A second replay changed only a comment in a scratch model, giving revision
`10a93541`. Replaying its captured traces through the reviewed comparator
under `d8ac909c` returned PASS on all ten of its cases. The corrected
comparator returned FAIL (exit 1) on all twelve, reporting both revisions
and comparing zero words and checkpoints. The CLI regression also replays a
trace without a revision header and requires the same refusal.

| Check | Status | Coverage and observation |
|---|---|---|
| RTL versus frozen model | PASS | Corrected RTL ran 12/12 cases and 72/72 blocks. All 4,608 output words, 576 per-instance register values and 72 ring flags matched exactly. |
| Full-width feedback | PASS | The pilot also matched the model on two directed blocks in `test_rtl_full_width_feedback_with_clipped_audio`. Opposite audio rails clip while signed feedback exceeds 64 bits. Disabling both slots on the next block preserves both histories. Truncating `op` to 64 signed bits at the feedback multiplier caused 14 mismatches on this case. |
| Existing SXT-028d failure controls | PASS | Generic substitute differed on 4/4 blocks. Truncating 6 blocks to 3 lost the final checkpoint. Reversed order differed on 8/8 blocks and pooled state on 6/6. NC-E now changes only the originating revision. The matching trace checked 64 words and one checkpoint. The stale trace was refused before any comparison. The prior NC-E compared two strings locally and did not exercise this gate. See `reports/SXT-028d/negative-controls/`. |
| Pilot RTL failure controls | PASS | On `both-slots-all-fx` alone, reversing slot traversal in a scratch core caused 65 mismatches. Redirecting slot 2 state reads and writes to slot 1 caused 205. The registered audio-rounding mutant also failed the live comparator. |
| Bounded completion | PASS | One single-cycle done per accepted block. Suppressing the done pulse in a scratch core failed at interval 642. Holding done high failed at the next start. The idle-restart mutant in `test_bench_rejects_second_completion_after_idle_restart` produced a separate pulse on idle edge 643 and the bench rejected it. |
| Verilator lint | PASS | Verilator 5.050 classified 70/70 RTL files and ran all 11 groups. Diagnostic agreement was 669/669. This core now emits zero diagnostics, retiring its 3 PROCASSINIT, 1 UNUSEDSIGNAL, 10 WIDTHEXPAND and 10 WIDTHTRUNC waivers. All lint failure controls fired. |
| Operator sharing | PASS | 20 → 1 coarse product operators. The corrected RTL has 35,261 generic cells entering ABC against the original 249,489. Operator shapes, tool revisions and probe commands are in [the census](census.md). |

The bench pulses start for one rising edge, checks done after each following
rising edge and allows the very next edge after done to accept another
block. Its `C <block> <intervals>` trace counts accepted-start to done.
Each case ends with 643 idle edges. A spurious start on idle edge 1 can
finish 642 intervals later. The earlier drain stopped on edge 642.
The counts below cover all 72 declared blocks for each revision. The mid-run reset occurs
between blocks.

| Observed path | Blocks | Original intervals | Pilot intervals | Delta |
|---|---:|---:|---:|---:|
| Both slots active (including NO_SENDS) | 27 | 66 | 642 | +576 |
| One active, other disabled or unoccupied | 22 | 66 | 322 | +256 |
| Inactive ring input, gate open | 9 | 66 | 2 | −64 |
| Whole-block bypass, either mode | 14 | 2 | 2 | 0 |

For `n` active slots the bound is **1 gate + n × 32 frames × 2 channels
× 5 products + 1 done**. The measured maximum equals the bound at `n=2`.
Worst-case latency rises from 2.0625 to **20.0625 cycles per stereo frame**
(+18). For contiguous full blocks, accepted starts are one further edge
apart, 67 intervals originally and **643** in the pilot (20.09375/frame).

**Integrated fit — BLOCKED on #12.** At the SXT-016 candidate clock of
48 MHz and 48 kHz stereo, `32 × F / 48000` gives 32,000 gross cycles per
block. The continuous-block schedule requires 643, leaving 31,357 gross.
Applying the SXT-015 provisional 20% reserve (6,400 cycles) leaves **24,957**
for all other work. Plan §5 requires both scenes' voices and unison, other
effects, modulation, control, transfers and memory contention/waits to come
out of that remainder. The pilot uses on-chip registers. The integrated
allocation, memory implementation and achievable clock are pending.

## Reproduce the simulations

Use Icarus Verilog `12.0-2build2` with its matching `vvp`, CPython 3.12
and `requirements-ci.txt`. The frozen model SHA-256 is
`d8ac909c2fc2b72d3cfef7252420d02fa5373ab57935a5f634272afa5cf020b5`.
Run from the repository root. The baseline replay uses the **pilot bench**
with its original-schedule expectation.

```sh
scratch=$(mktemp -d)
rtl=rtl/effects/rf-rf-global2
git show "26e2c778:$rtl/rf_global2_core.sv" > "$scratch/baseline.sv"
iverilog -g2012 -Ptb_rf_global2.BASELINE_TIMING=1 -o "$scratch/baseline.vvp" \
    "$scratch/baseline.sv" "$rtl/tb_rf_global2.sv"
PYTHONPATH=tools python3 - "$scratch" <<'PYREPLAY'
from pathlib import Path
import sys
import compare_rtl_model_rf_global2 as sim

work = Path(sys.argv[1])
baseline_mismatches = {"slot1-unload-reload": 73, "slot2-unload-reload": 57}
for case in sim.declared_cases():
    checked, failures = sim.compare_case(case, sim.run_case(work / "baseline.vvp", case, work))
    assert checked == {"outputs": 384, "checkpoints": 6}
    assert len(failures) == baseline_mismatches.get(case["name"], 0), case["name"]
PYREPLAY
python3 tools/compare_rtl_model_rf_global2.py --workdir "$scratch/pilot" --out "$scratch/exact.json"
cmp "$scratch/exact.json" reports/SXT-028d/rtl-exactness.json
rg '^C ' "$scratch" -g '*_trace.txt'
python3 tools/rf_global2_negative_controls.py
python3 tools/check_rtl_lint.py
python3 -m pytest -q tests/test_sxt028d.py tests/test_t1_item1_synthesis.py \
    tests/test_byte_frozen_sources.py tests/test_rtl_lint.py
python3 -m pytest -q tests/test_compare_rtl_model_live.py tests/test_negative_controls_live.py -k rf_global2
```

## Verification and attestation

The no-simulator CI job at `aaaf8d99` **FAIL**ed with 1 failure, 3,315
passes and 123 skips. The NC-C no-op test invoked Icarus through NC-E, and
the registry skipped NC-A through NC-D. The registry now runs all four
model controls without Icarus. The required RTL case
`tests/test_sxt028d.py::test_rtl_stale_revision_control` runs all five
with Icarus. The full report requires that run. A simulator that exits
successfully without writing a trace now produces a failed comparison
with zero words and checkpoints checked.

At `e11ada38`, comparator runs shared `/tmp/sxt028d_rtl`, so a broken run
could simulate another run's compiled image and report PASS. Each invocation
now compiles, stimulates and traces in its own new directory (`--workdir`
names the parent).
`tests/test_sxt028d.py::test_overlapping_runs_cannot_exchange_compiled_images`
overlaps a healthy run with the audio-rounding mutant and requires PASS and
FAIL respectively. It fails on the `e11ada38` comparator. The NC-C no-op test
now also clears the `IVERILOG` and `VVP` overrides. Both were checked with
Icarus 13.0 on a dispatch host.

The following measurements are from the Icarus run at `aaaf8d99`.

- **PASS** — `tests/test_sxt028d.py`, `tests/test_t1_item1_synthesis.py`,
  `tests/test_byte_frozen_sources.py` and `tests/test_rtl_lint.py` together
  passed 138 tests and 15 subtests. Four additional rf_global2 tests in
  `test_compare_rtl_model_live.py` and `test_negative_controls_live.py`
  passed, including the scratch audio-rounding mutant.
- **PASS** — klt 0.8.0 regenerated item 9 with 239/239 checks including the
  full-suite cold start. The JUnit report recorded 3,381 tests, zero failures,
  zero errors and 37 skips. Skipped cases are outside the executed coverage.
  The suite used six pytest workers, the pinned CI dependencies and Icarus
  `12.0-2build2` with its interpreter path relocated to the extracted package.
  Reproduction on an installed toolchain:

  ```sh
  PYTEST_ADDOPTS="-n 6" klt signoff --attest 9 --inventory signoff/t1-item9-inventory.json \
      -o signoff/t1-item9-attestation.json
  klt signoff --attest 9 --inventory signoff/t1-item9-inventory.json \
      --check signoff/t1-item9-attestation.json
  ```

  The committed envelope matched the fresh check. Re-rendering
  `signoff/block-manifest.json` reproduced the committed partial verdict
  byte for byte.

## Historical #802 guarded re-measurement (2026-11-21)

File references in this section refer to the original RTL and artifacts as of
`26e2c778`.

Verdict: **NO_VERDICT — computing at the budget (guarded re-run).** The 1800 s
timeout is unchanged (`failure.txt`), and #802 adds in-run paired CPU
readings for this guarded re-run (the historical 2026-11-14 run carries no
in-run CPU readings): across the sampled paired live interval
(`03:22:20`–`03:44:21`, while Yosys was alive), `yosys-abc` advanced from
00:00:35 to 00:22:29 CPU (+21:54 CPU over 22:01 elapsed, ≈1.0 CPU-second per
wall second). This guarded re-run was not idle, so the yosys-abc handshake
wedge (klayout-tools#5780) is excluded for this re-run **by measurement** —
not inferred from the timeout. Synthesizability evidence only; no timing,
area or fidelity claim.

### Environment (as found, recorded before any change)

| Field | Value |
|---|---|
| Ambient `TMPDIR` | `/tmp/loom-nt/<id>`, length **29** (below the #5780 wrap threshold of 36) |
| Ambient `COLUMNS` | unset |
| klt (run) | **`0.9.2`** (tagged), throwaway `uvx --from klayout-tools==0.9.2 klt`; host klt untouched |
| Yosys | `0.67+post` (`b8e7da6f40ae8f…`, host-provisioned `~/.cache/yosys-0.67/bin/yosys`) — same sha1 as every committed record |
| yosys-abc | UC Berkeley ABC 1.01, compiled Nov 19 2026 20:03:50, linked `libreadline.so.8` (the upstream #5780 fix is `klayout-tools#5975` in klt's Python launcher, absent from klt `0.9.2`) |
| Guard exported | `TMPDIR=/tmp/s1` (7 chars), `COLUMNS=1000` |
| Yosys budget | 1800.0 s (unchanged) |

### In-run CPU readings (60 s apart, `ps -o pid,etime,time`)

Two groups ran concurrently (this one and `rf_bins12_core`, the #802 bound).
The two `yosys`/`yosys-abc` pairs were profile-identical (within 2 s of each
other all run); PID pairs: yosys 1466945 / abc 1508503 and yosys 1466949 /
abc 1508729. `yosys` stayed flat at `00:00:32` cumulative process CPU across
all paired live samples (covering all pre-ABC passes through BLIF extraction;
no pass-entry reading was taken to isolate extraction alone) while blocked on
the abc pipe, and `yosys-abc` advanced at ≈1.0 CPU-second per wall second
across the sampled paired window:

| wall clock | yosys CPU | yosys-abc CPU (pair a / pair b) | yosys-abc elapsed |
|---|---|---|---|
| 03:22:20 (≈T+1 min) | 00:00:32 | 00:00:35 / 00:00:35 | 00:35 |
| 03:25:20 | 00:00:32 | 00:03:35 / (03:35 in next snap) | 03:35 |
| 03:30:21 | 00:00:32 | 00:08:33 / 00:08:33 | 08:36 |
| 03:35:21 | 00:00:32 | 00:13:31 / 00:13:31 | 13:36 |
| 03:44:21 (last paired live snap) | 00:00:32 | 00:22:29 / 00:22:27 | 22:36 |
| 03:52:22 (orphan sample, post-kill) | — (killed) | 00:30:27 / 00:30:25 | 30:37 |

Across the paired live readings (`03:22:20`–`03:44:21`, while `yosys` was
still alive), `yosys-abc` advanced from 00:00:35 to 00:22:29 CPU (pair a;
+21:54 CPU over 22:01 elapsed, ≈1.0 CPU-second per wall second), while
`yosys` stayed flat at 00:00:32 cumulative CPU. The `03:52:22` row (00:30:27
/ 00:30:25 CPU at 30:37 elapsed) is an orphan sample taken after `yosys` died
and includes post-kill time, so the in-run result uses the earlier paired
readings. In the wedge both processes sit idle (abc waits on stdin, yosys
waits for the echo) — flat CPU on both is its signature; this guarded re-run
is the opposite.

### Outcome

- `klt synthesize` exit **1**: Yosys killed at the 1800.0 s budget
  (`exit_status.txt`, `failure.txt`), last log line `4.22.1 Extracting gate
  netlist of module '\rf_global2_core' to '<abc-temp-dir>/input.blif'`
  (`timeout-progress.txt`).
- The refreshed `failure.txt` and `timeout-progress.txt` are **byte-identical
  to the committed 2026-11-14 records** (md5 checked) — the negative control
  #695 relies on reproduces under the guard (klt `0.9.2`).
- Both orphaned `yosys-abc` children were found reparented after the kill
  (post-kill orphan snap at `03:52:22` showed 00:30:27 / 00:30:25 CPU at
  30:37 elapsed) and killed on the host; none left running.

**Reading.** In this guarded re-run, the timeout is real compute in the
generic ABC pass over this group's ~250k-cell arithmetic (per-construct
attribution: `census.md`), not a tool handshake failure. The follow-up is the
arithmetic/schedule question (SXT-017, #554), not a budget or environment
change.
