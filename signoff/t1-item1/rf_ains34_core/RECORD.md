# rf_ains34_core — 1800 s parity run (#694, 2026-11-29)

Verdict: **NO_VERDICT — computing at the budget.** `rf_ains34_core` was the
one #580 core that never had a 1800 s measurement: before #514 its inputs
were not ports, so it exited 0 in seconds on a constant-folded shell, and
#514's re-derivation ran from the unchanged committed request at klt's 300 s
default. This run adds `yosys_timeout_s: 1800` to the request
(`regen.py`'s `YOSYS_TIMEOUT_S` table, the budget its four `rf_*` siblings
were measured at) and re-runs it under the same pinned klt `0.9.2`.

Outcome: the same as the siblings — `klt synthesize` exit **1**, Yosys
killed inside `synth`'s generic ABC pass at `4.22.1 Extracting gate netlist
… input.blif` (`exit_status.txt`, `failure.txt`, `timeout-progress.txt`).
Not a proof of non-synthesizability: a timeout is a budget outcome.

**What the run does establish.** The datapath is in the design ABC is
mapping. Cells entering OPT_MERGE **296 122**, dedup removed **6 878**, last
OPT_CLEAN removed **39 100 cells / 14 271 wires** — derived ≈ **250 144**
cells reaching ABC, against the pre-#514 shell's 7 467 finished instances
with no adder or multiplier. The figures are those of `rf_bins12_core` to the
cell (`rf_global34_core` differs by 8 cells and 6 wires) — the same
20-product biquad shape, which is what the issue predicted from the RTL.

**`timeout-progress.txt` is byte-identical to the committed 300 s record**
(md5 `46a746b2a703f7fc60de24792a8412a7`). Every pre-ABC pass had already
completed inside the 300 s run (Yosys's own cumulative CPU was flat at
00:00:30 from the first reading), so the extra 1500 s went entirely to ABC
computing. `failure.txt` differs only in `300.0s` → `1800.0s` and in no
longer carrying uvx's first-install banner.

## Environment

As found and as run: ambient `TMPDIR` length 29 (below the #802 36-character
wrap threshold), `COLUMNS` unset; `regen.py` applied its own guard
(`COLUMNS=1000`; no private short `TMPDIR` needed). klt `0.9.2` (tagged) from
a throwaway `uvx --from klayout-tools==0.9.2` environment; Yosys `0.67+post`
(`b8e7da6f40ae8f…`), the host-provisioned binary, same sha1 as every
committed record. One group at a time on the shared host; no hand-launched
Yosys.

```
KLT='uvx --from klayout-tools==0.9.2 klt' python3 signoff/t1-item1/regen.py rf_ains34_core
```

## In-run CPU readings

`ps -o pid,ppid,etime,time,comm` sampled at ~60 s intervals (PID pair yosys
1257449 / yosys-abc 1277011; ABC's PPID equalled the Yosys PID at every
paired reading):

| wall clock | yosys CPU | yosys-abc CPU | yosys-abc elapsed |
|---|---|---|---|
| 13:35:31 (first paired live snap) | 00:00:30 | 00:01:02 | 01:02 |
| 13:43:31 | 00:00:30 | 00:09:00 | 09:02 |
| 13:53:05 | 00:00:30 | 00:18:30 | 18:36 |
| 14:03:50 (last paired live snap) | 00:00:30 | 00:29:11 | 29:21 |
| 14:04:18 (orphan sample, post-kill) | — (killed) | 00:29:41 | 29:51 |

Across the paired live interval (13:35:31–14:03:50, Yosys alive), `yosys`
stayed flat at 00:00:30 cumulative CPU and `yosys-abc` advanced from 00:01:02
to 00:29:11 (+28:09 CPU over 28:19 elapsed, ≈1.0 CPU-second per wall second)
— the **computing** signature of the #802 guarded re-runs, not the
klayout-tools#5780 wedge (flat CPU on both processes). No reading was taken
at entry to `4.22.1`, so extraction alone is not isolated; the Yosys figure
covers all pre-ABC passes through BLIF extraction.

## Cleanup

As on every earlier timeout, klt left the `yosys-abc` child alive after
killing Yosys (post-kill snap above shows it reparented, PPID 3966 ≠ 1257449).
Identity checked (`comm` = `yosys-abc`, PPID changed, pinned by pidfd), then
SIGTERM via `pidfd_send_signal`; it exited within 5 s. No `yosys` process
remained on the host afterwards.

## Reading

`rf_ains34_core` joins its siblings as a measured-compute NO_VERDICT at the
1800 s budget. The pre-#514 exit-0 record was the only item-1 "PASS" this
group ever had, and it described a shell; that record is gone, and nothing in
this directory is datapath synthesizability evidence. Synthesizability
evidence only: no P&R, timing, equivalence, fidelity or `met` claim.
