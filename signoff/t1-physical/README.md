# T1 physical-flow evidence (#544, #554), Phases A, A2 and B

Per-block gf180mcu physical-flow evidence for the 4 product groups that have
a synthesized netlist today (`control_top`, `ext_mem_instr`, `wavetable_core`,
`reverb1_core`; see `signoff/t1-item1/README.md`). For new local runs,
`regen.py` launches the version in
`signoff/requirements.txt` through `uvx` (0.10.14 as of #804).
Run `python3 signoff/t1-physical/regen.py [group...]` to generate new evidence.
The adopted `ext_mem_instr` route and its DRC, LVS and pin probes use 0.10.14.
The [archived four-open baseline](baselines/ext_mem_instr/klt-0.8.0/) and
the other Phase A P&R, DRC, LVS and pin-probe records retain their 0.8.0
producer. Archive paths in reports are the paths at measurement time.
The Phase B batch and local checks have separate producer versions below.

Each group holds `request.json` (place-and-route), a routed stream
(`<g>.gds.gz` or `<g>.gds.ref.json`), the as-built
netlist `<g>.v`, `lvs.request.json`, and `pnr` / `drc` / `lvs` / `erc` reports
(`*.report.json.gz`), plus `exit_status.json`. Reports are gzipped
deterministically. Their content hashes bind the
**uncompressed** stream. ERC uses `erc-supply-spec.json`, which declares `ties[]`.
A check that did not run is recorded `null` in `exit_status.json` with no
report, never as a pass. `lvs.request.json` is one definition,
`regen.lvs_request` in `regen.py` (#911): the group flow, the bounded trials
and the tie-cell control all write it, each naming its own stream and
reference netlist relative to its own request file.

The retained Phase A DRC and LVS failure controls also come from 0.8.0.
ERC uses `klayout-tools==0.9.2` (#803), the first release with the gf180mcu
antenna-ratio table (2AMLogic/klayout-tools#4003). `regen.py` selects that
release through `ERC_KLT`. Refresh only
the ERC reports with `python3 signoff/t1-physical/regen.py --erc-only`
(stages each selected layout, rewrites only `erc.report.json.gz` and
the `erc` field of `exit_status.json`); the lowercase failure control with
`--erc-control`.

## Routed layout storage and replay (#940)

Group and trial writers measure the **uncompressed GDS**. Up to and including
5 MB (5,000,000 bytes), they write deterministic `<g>.gds.gz`. Above that
limit they upload the raw file with the pinned `klt artifact put`. The entry
names the full repository-relative `.gds` path, including any trial slug,
and records the raw size, SHA-256 and `application/x-gdsii` media type.
The writer keeps the uploaded manifest in `.klt/` until broker verification
and a download both succeed. A missing or corrupt download leaves the
previous selection, reports and pending raw input in place. Retrying the
same route reuses the pending manifest.

The writer records the Git revision at launch. For batch jobs it writes
the submission command and revision to `.klt/submission.json` before
starting klt. If the submitter stops after klt writes `par-submit.json`
but before saving the receipt, keep the staging directory and use
`--attach` to collect the same job. The summary keeps both commands.
The report's `client_klt_version` identifies the attaching client, which
can differ from the submitter and the remote runner.

Before uploading, the writer saves the revision, the actual command, exit,
P&R report and request and output hashes in `.klt/route.json`. The manifest
uses the saved revision even if HEAD has moved. The P&R report supplies
the PDK, klt and OpenROAD versions. Publish the saved route without routing
again with

```sh
python3 signoff/t1-physical/regen.py control_top --resume-pnr
```

For a trial, repeat the original `trial.py` command with `--resume-pnr`.
The trial writes measured exits to `run.json` as each stage finishes.
Unrun checks have null exits. A failed fetch leaves extraction unrun.
Once `klt extract` returns, the trial records its command and exit even
on failure. A zero exit stays NO_VERDICT until the probe reads its outputs.
To retry either failure, keep the saved route and use the same check pin.
Recovery checks the saved DRC and LVS report hashes and their stream
bindings before reusing those results.

For oversized raw outputs already beside the group reports, `--pack` and
`--checks-only` require the same saved route, matching request, as-built
netlist and P&R report. A report alone cannot identify which command or
revision produced the bytes. Retry the same command after a failed fetch
or check. A successful `--checks-only` retry removes the pending raw file
and saved route only when both match the selected revision.
A new route refuses to start while a saved route is pending. To discard
the route, delete its `.klt/` directory. Never commit scratch, split the
GDS, use LFS or compress it to fit the limit.

Each stored revision gets its own `layout-*.manifest.json` and
`*.summary.md` in [manifests/artifacts](../../manifests/artifacts/). Commit
both files and the adjacent `<g>.gds.ref.json` in the group or trial directory.
The latter selects the manifest by basename and raw SHA-256. It takes
precedence over any older gzip or unpacked file. A broken selection fails
closed. Preserve earlier manifests, summaries and historical Git layouts.
Use the physical writer for layouts. The generic evidence writer merges runs.

### Offline comparisons

The hosted tests compare report and probe hashes against the selected
entry, or hash the decompressed Git layout. To compare an independently
regenerated **raw** GDS, name the logical output path and the new file.
For example, from the repository root, with `candidate` pointing at that file,
run

```sh
flow=signoff/t1-physical
layout="$flow/control_top/control_top.gds"
python3 "$flow/regen.py" --compare-stream "$layout" "$candidate"
python3 tools/check_artifact_manifests.py
```

A mismatch fails. Neither this comparison, the summary, a schema check nor
`klt artifact verify --local` establishes custody.

### Worker checks

Use a worker configured with `KLT_ARTIFACT_BROKER` for stored layouts.
Keep the broker address and temporary URLs out of Git and logs. With the
same variables, the following command checks the selected layout and cleans
up after itself.

```sh
python3 "$flow/regen.py" --verify-stream "$layout"
```

For a stored stream, the worker runs broker-backed
`klt artifact verify MANIFEST --format json`. Only an exit-zero `ok` for
the exact name, digest and size counts as custody. The worker then uses
`klt artifact get MANIFEST#NAME` and checks the staged size and SHA-256.
Retain the sanitized verification and staging lines with the revision.
Without the broker, record custody as **NOT_RUN**. A scratch result covers
only that fixture. A Git layout is unpacked locally.

The same staging applies to `--checks-only`, `--erc-only`, extraction,
geometry and trial geometry repair. It restores any previous unpacked input
even after an interrupted check. For example, to reuse a saved DRC, run
`python3 signoff/t1-physical/regen.py control_top --checks-only --reuse-drc`.
The DRC input hash must match and its exit must be recorded. LVS and ERC
retain their own measured exits. To repair geometry, repeat the original
`trial.py` command with `--rerun-geometry`. The trial directory selects
its own stream even when the group has the same basename.

### Public release with the first stored revision

In the change that first stores a layout, publish the GDS as a GitHub
release asset. A gzip asset is fine. Download it, decompress if needed,
and check that the raw SHA-256 equals the selected manifest entry. Publish
that digest with the asset, link the root README's GDS entry directly to
the asset and use that asset for any layout preview. The public copy and
the worker custody check serve separate purposes. This preparation leaves
all existing layouts in Git and publishes no new layout.

## Recorded outcomes (as the tools reported them, nothing waived)

| group | P&R | DRC | LVS | ERC (klt 0.9.2, `--pdk gf180mcu`) |
|---|---|---|---|---|
| control_top | ok (route) | clean (was 94045) | match | clean, exit 0; 25884 gates x 5 metals = 129420 levels checked, 0 skipped, all `pass` |
| ext_mem_instr | `ok_partial` (route), four unsupported LEF rules | clean, 0 violations | **match**, including power | clean, exit 0. All 88,170 gate/metal pairs checked across 17,634 gates and five metals. Zero skipped |
| wavetable_core | ok (route) | clean (was 19850) | match | clean, exit 0; 513 gates x 5 metals = 2565 levels checked, 0 skipped, all `pass` |
| reverb1_core | ok (route), **batch job** `klt-par-f97d8ba8898c` (runner klt 0.10.0, 2174 s) | clean (0) | **NOT_RUN** (`null`; 2 attempts, the second cut off at 8859 s) | **NOT_RUN** (`null`; not started, LVS precedes it) |

"Clean" is the curated `gf180mcu` deck's verdict (`klt drc`, 0 violations,
within the deck’s reported rule coverage). The 0.10.14 `ext_mem_instr` report
lists 84 checked rules and 63 skipped rules. `reverb1_core`'s two
NOT_RUN cells are recorded, not waived: see Phase B.

## Phase B (#554): `reverb1_core` on the batch fleet

`reverb1_core` is the one further group with a real datapath netlist (36290
instances, the sv2v route; `signoff/t1-item1/reverb1_core/`). Its route did
not finish on a shared single-threaded host in ~2h20m (builder note,
2026-11-06). The operator ruling of 2026-12-21 authorized one run per group on
the batch fleet's heavy profile with a 4 h wall-clock cap and no retry; a run
that hits the cap is NO_VERDICT. #554 records 0.60 instance-hours for this
job. Its dollar cost is outstanding.

**How it ran** (`regen.py reverb1_core --submit-only`, then `--attach`)

- Die 2250 um (`DIE_UM`): ext_mem_instr's edge scaled by sqrt(36290/8856);
  4872 pin bits at 1.12 um pitch leave 1.6x around the core. Same deck, io,
  power, tapcell, clock and seed as the Phase A requests; the netlist is the
  committed `../../t1-item1/reverb1_core/reverb1_core_synth.v`, bound in the
  report by `provenance.input.content_hash`.
- **One fleet job**: `klt-par-f97d8ba8898c`, launched 2026-12-27T16:20:36Z,
  heavy image profile, `m6i.4xlarge` Spot (16 vCPU), `threads: max` (16
  effective), `elapsed_seconds` 2174 (36 min), state `done`, exit 0 -- under
  both the 4 h request cap (`batch.job_timeout_s` 14400) and the heavy
  profile's own 7200 s ceiling. `batch.capacity_wait_s` 600.
- **A per-group klt override, like `ERC_KLT`.** The original 0.8.0 pin refused a
  single-unit batch request before any upload (`backend 'batch' dispatches
  one job per pdk.rebuild_corners unit and needs at least two corners; a
  single-unit request runs on this host`, exit 1; the single-unit form is
  klayout-tools #5799). `PNR_BATCH_KLT` submits with klt 0.10.9 (2am's
  `batch-image-pins.env` pin); the report is the **runner's own** and records
  klt 0.10.0 (`9152898a`), KLayout 0.30.14, OpenROAD `26Q4-1310-g98c6045c72`
  -- a different engine build from the Phase A groups' `26Q3-1510-g6cb3f2b704`.
  Its deck hash equals the Phase A groups' (`sha256:c0b6946a...`).
- **Staging.** The batch backend uploads the request's directory and refuses
  a netlist outside it, so the request is staged under `.klt/batch/` with a
  copy of the committed netlist beside it; the staged request differs from
  the committed `request.json` only in the `netlist` path. `batch-submit.json`
  is the submit record (`job_id`, `launched_at`, `request_sha256`).
  A blocking run now uses the same submit and attach steps. After a
  collection error, keep the staged request and manifest and reattach to
  the same job. A failed submit may have reached the fleet. Inspect its
  diagnostics and staging before taking further action.

**Recorded outcome (as the tools reported them, nothing waived).**

- P&R `ok`, `route` reached: utilization 20.58 %, wirelength 3 953 570 um,
  `route_drc_violation_count` 0, global-route overflow 0, 4874 pins.
  Recorded findings in the P&R report: **25 antenna violations** (Phase A: 0
  each), 579 setup violations / worst slack -101.754 ns (constrained at
  20 ns; control_top 1916 / -92.3, ext_mem_instr 792 / -27.7), 458
  max-transition and 46 max-capacitance violations. No timing closure is
  claimed for any group. `def_net_names.single_pin_markers` 928 (tie-cell
  outputs, the Phase A corroboration signal).
- DRC (klt 0.8.0, this host, KLayout 0.30.14): **clean**, 0 violations,
  curated deck, nothing skipped beyond the deck's own rule exclusions. The
  run took ~59 min on a host at load average 23-55.
- LVS and ERC: **NOT_RUN** (`null` in `exit_status.json`, no report), twice.
  Measured on ext_mem_instr (8856 instances,
  `trials/ext_mem_instr/m4-strap-offset-0p0/run.json`) DRC took 383 s and LVS
  1167 s; reverb1_core has 4.1x the instances.
  - Attempt 1 (2026-12-27, PR #884): the session's wall-clock ended during LVS
    on a host at load average 23-55.
  - Attempt 2 (2026-12-27 20:45:04Z-23:12:44Z): the same command, started
    detached so it could outlive a single tool call. The `--reuse-drc`
    binding passed (the DRC report's input hash equals the committed
    stream's; the measured DRC exit 0 is retained) and `lvs.request.json`
    was rewritten byte-identical. `klt lvs` (0.8.0, one thread) then ran
    **8859 s (2 h 27 m) without writing a report** and was interrupted at the
    session's wall-clock end (SIGINT): no `lvs` exit recorded,
    `exit_status.json` unchanged, the unpacked stream removed, the directory
    byte-identical to the committed one. ERC never started; it follows LVS.
    Through the run the process held 96-100 % of one core with RSS steady at
    ~0.9 GB (compute-bound, not starved). The host's load average was 5 at
    the start, 17-24 at 21:43Z, 60-68 at 22:26Z and 8 at the end, so
    memory-bandwidth contention is not excluded -- but the run had already
    taken 7.6x ext_mem_instr's LVS time and not finished. **NO_VERDICT**: this
    is an elapsed-time record, not a verdict of any kind.
  `lvs.request.json` is written. Resume with
  `python3 signoff/t1-physical/regen.py reverb1_core --checks-only --reuse-drc`
  on a quiet host with a budget above 2.5 h for LVS alone, or give LVS a
  batch-fleet route: a tool/host decision, not a repo change (the stream,
  netlist, deck and configuration are not changed to get a result). It opens
  the packed stream and DRC report directly,
  verifies the DRC input hash against the stream, retains the measured DRC
  exit and runs LVS then ERC. `--pack` applies the storage rule to pending
  streams, compresses reports and preserves the recorded process exits. Until then `reverb1_core` has a stream and
  is not passing evidence (tests/test_t1_physical_flow.py,
  `test_not_run_checks_cannot_count_as_coverage`).

Not established: why 25 antenna violations appear here and nowhere in Phase A
(different engine build, 16 threads, or the design), LVS connectivity of this
stream (no LVS has finished on it in two attempts; the historical Phase A open inputs were measured separately; `open_pin_probe.py` and `pin_geometry_probe.py` were
not run on it), how long `klt lvs` needs for 36290 instances on this host
(more than 8859 s), and any timing, corner or
"gf180mcu implementation" claim. #554 tracks the remaining physical-flow work.
#587 tracks the manifest-citation decision after all 11 groups have evidence.

## Triage (#544 Phase A2)

### DRC: flow-configuration artefacts, not layout defects
The Phase A violations came from the `gf180mcu_9t_6M` power preset, two
settings of which conflict with the curated deck. Measured on `wavetable_core`
(19850 violations): the tapcell change alone gave 19096, dropping `split_cuts`
alone gave 19096, both gave 0.

- Tap pitch 100 um (preset) vs the deck's `comp.tap_distance.{nwell,psub}.mv.1`
  limit of 15 um. Set to 30 um.
- pdngen `split_cuts` 0.128 um on the Metal1-Metal4 connect: source of every
  `metal2/3/4.ongrid.1`, `via2/3.ongrid.1` and `via2/3.width.1` hit (the
  `VIA_via2_3_*` cells). Removed; `ongrid` kept.

`regen.py` now writes the preset's strap geometry explicitly (`POWER`) with
those two differences, and all three groups were regenerated with it. The old
counts above come from the Phase A reports. Not a statement about the other
rules: only the curated deck was run.

### Historical four-open LVS baseline under klt 0.8.0

The following measurements describe the [archived Phase A stream and
checks](baselines/ext_mem_instr/klt-0.8.0/). Its LVS report records 14 errors (8 topology, 6
`net.split`), unchanged in kind by the power-config change. Named in the report:

- unmatched layout instances `clkinv_12_0`, `clkinv_12_1`, `clkinv_16_0`,
  `inv_8_0`; unmatched reference instances `CLKLOAD1`, `CLKLOAD2`, `CLKLOAD3`,
  `_10285_` (same masters: `clkinv_12` x2, `clkinv_16`, `inv_8`);
- layout nets `VDD`, `VSS`, `$15509`, `$16017`, `$21170`, `$5283` reported as
  split (the reference net's role is divided across several layout nets).

Cause (measured, #544 Phase A3): the detailed router left the input pin of
these four cells unconnected, so they are opens in the layout, not an
extraction artefact. `klt extract` of the committed stream (same deck,
`abstract_cells`) puts each cell's `I` pin on a net with no other pin:
`clkinv_12_0` `$21170`, `clkinv_12_1` `$5283`, `clkinv_16_0` `$16017`,
`inv_8_0` `$15509`. The reference connects `_10285_`'s `I` to `net331` (which
fans out to many gates) and the three `CLKLOAD*` inputs to clock-tree nets.
`clkinv_12_0` is the real logic inverter `_10285_` (its output `$18523` drives
an `aoi22`, `buf_12`, `nor2` and `xnor2`), so the layout has a floating gate
input there; the other three are CTS dummy loads whose output is also
unconnected, which is why they match nothing. In the stream, the Metal1
polygon over the `I` pin of all four has no Via1 touching it, while the
sampled `clkinv_2` cells (which match) have one. The remaining `VDD`/`VSS`/
`$N` `net.split` entries are the same defect seen from the nets. Two other
checks are consistent with this: everything else in the design extracts and
matches (9544 nets), and P&R reports 0 unrouted nets, but its
`partially_routed_net_count` is `null` ("OpenROAD exposes no per-net
connectivity check; only nets with no routed wire at all are counted"), so
an open pin on an otherwise routed net is invisible to it.

Not established: why the router skipped these four pins. They are all from
larger inverter masters, and they are 100 % of the `clkinv_12`, `clkinv_16`
and `inv_8` instances in this block -- but "all are the larger inverter
masters" is incomplete as a pattern: `inv_12` and `clkinv_8` are also larger
inverter masters and are unaffected. The per-master instance counts are in
the committed probe record below, as data, not as a cause. The original stream and its 14-error LVS report are retained for comparison
with the bounded trials.

The connectivity half of that measurement is committed and re-runnable (as of
2026-11-14): `python3 signoff/t1-physical/open_pin_probe.py <group>` re-runs
`klt extract` on the committed stream with the pinned `klayout-tools`
(`signoff/requirements.txt`, via `uvx`; minutes per group, one group at a
time, `$PDK_ROOT` set for pin directions) and rewrites the committed record
`<group>/open_pin_probe.json`, present for `ext_mem_instr` and, as the
negative control, `control_top`. The records carry the exact argv, the
uncompressed stream hash, the tool version and the pinned liberty identity;
the test in `tests/test_t1_physical_flow.py` re-binds them to the streams.
Each record's corroboration block annotates the P&R report's
`def_net_names.single_pin_markers` with the tie-cell output subset tally
(`tiel`/`ZN` + `tieh`/`Z`) computed from its own findings (#747): the marker
number equals exactly that subset (ext_mem_instr 44+2=46, control_top
37+1=38), not `single_pin_nets`, and the open input pins are not in it --
still a cheap corroboration only, not a substitute signal, with no cause
claim. `python3 signoff/t1-physical/open_pin_probe.py --rederive <group>`
recomputes that block alone from the committed findings, without
re-extracting.
The Metal1/Via1 geometry half now has its own committed, re-runnable
measurement (#804 step 1): `python3 signoff/t1-physical/pin_geometry_probe.py
<group>` (pinned `klayout-tools` klayout module, LEF pin geometry resolved
under `$PDK_ROOT` and recorded by revision + content hash, never by host
path) rewrites `<group>/pin_geometry_probe.json`, present for
`ext_mem_instr` and, as the negative control, `control_top`; the tests in
`tests/test_t1_physical_flow.py` re-bind both to their streams and to the
connectivity records. Measured (record, not cause claim): for the wide
inverter masters the LEF `I` pin is two RECTs while the GDS label sits on
the second only, and the first rect is M1-disconnected from the labelled
cluster in the flattened stream, joining it only through the cell's
transistor gates; all four open inputs are instances whose router Via1
access landed on that unlabelled first rect (`clkinv_12_1`, `clkinv_16_0`,
`inv_8_0`) or whose M2 stub dead-ends (`clkinv_12_0`), while every
non-isolated instance's access via landed on the labelled cluster.
`control_top` places `inv_8` too, and it is not isolated there, so the
master identity alone does not decide the open; where the router drops
the access via does. On the failing four, three pins also sit under an
M4 PDN strap (the fourth's nearest strap centre is 1.4 um away), which
motivates the trial order below.

#### Bounded P&R trials (#804 steps 2-3)

`python3 signoff/t1-physical/trial.py <group> <slug> --set leaf=value`
runs one bounded trial: it builds the group request exactly as
`regen.build_request` does, overlays ONE leaf, then runs place-and-route,
DRC, LVS and both probes inside `trials/<group>/<slug>/` (never the
committed group directories), recording commands, exit codes, wall times
and the baseline-relative request diff in `run.json`. The generated floorplan TCL records the PDN strap
offsets. The place TCL records the density passed to `global_placement`. The tests in
`tests/test_t1_physical_flow.py` re-bind every recorded trial to its own
bytes and pin each recorded outcome.

The first three records used klt 0.8.0. The two strap offsets consumed
the first two of the three authorized slots.

1. `placement-density-0p45` -- **invalid placebo, no slot consumed**:
   klayout-tools 0.8.0 has no request-level placement density (the
   generated `global_placement -density 0.6` is a module constant; a
   request field appears only in 0.9.x, klayout-tools #4716) and unknown
   top-level keys are silently ignored, so the run was a baseline replica
   that tested no setting. Its driver was killed by a builder-step exit
   after the route stage; recorded as the replica it was.
2. `m4-strap-offset-0p0` -- `power.straps[1].offset_um` 22.4 -> 0.0 (one
   leaf; the Metal4 `add_pdn_stripe ... -offset {0.0}` line in the
   archived floorplan TCL is the knob reaching pdngen). Complete run,
   P&R exit 0 in 54 min. **Not a fix.** The open-input SET moved:
   `clkinv_12_1` and `clkinv_16_0` inputs now connect, but `inv_12_0` --
   open in no baseline record -- lost its input; 3 opens remain
   (`clkinv_12_0`, `inv_12_0`, `inv_8_0`, same 21090 inputs examined),
   LVS got worse (31 errors: 24 topology, 7 net.split; the unmatched
   layout instances now also name eight `buf_4` cells), DRC stays clean.
   This offset changed which inputs were open and reduced their count
   from four to three. It did not satisfy the zero-open, LVS-match criterion.
3. `m5-strap-offset-0p0` -- `power.straps[2].offset_um` 44.8 -> 0.0 (one
   leaf; the Metal5 `add_pdn_stripe ... -offset {0.0}` line in the
   archived floorplan TCL is the knob reaching pdngen). Complete run,
   P&R exit 0 in 40 min, geometry probe exit 0 first try (the packed-
   stream fix #826 added). The probe found the same four open inputs as
   the baseline among 21,090 examined. LVS reported 14 errors (8 topology,
   6 net.split) and DRC reported zero violations. The trial stream retained
   all 24 baseline horizontal M5 strap centres and added one at y = 10.08 µm.
   The baseline and trial geometry records give the same distance to the
   nearest centre at each open input, respectively 14.78, 0.90, 12.54 and
   2.432 µm for `clkinv_12_0`, `clkinv_12_1`, `clkinv_16_0` and `inv_8_0`.
   Only `clkinv_12_1` and `inv_8_0` overlap an M5 strap in either stream.
   This comparison leaves the local M5 overlap hypothesis untested.

Also preserved: the m4 trial's own first attempt (`interrupted-attempt/`),
killed by a builder-step exit after its route stage completed (its
generated TCLs and route metrics show the same one-leaf flow), re-run
here from byte-identical request bytes. The trial retains each OpenROAD
invocation's metadata, stdout and stderr as individual files under
`openroad-logs/<invocation-id>/` so the provenance audit can inspect them
directly. These include one floorplan invocation that exited 1 during an
aborted first launch of the re-run with a mis-set `PDK_ROOT`
(`aborted-first-launch-pnr.failure.txt`), superseded by the successful
run minutes later.

**Bounded finding.** Both tested 0.0 µm offsets failed to clear all open
inputs. With M4, two baseline opens cleared, one new input opened and three
were open in total. With M5, the same four remained open with the same local
strap overlap. The baseline geometry distinguishes the M2 dead-end at
`clkinv_12_0` from access on the unlabelled LEF rect at the other three pins.

#### Final placement-density trial (klt 0.10.14)

The original P&R report measured 24.2% floorplan utilization and 26.8%
routed utilization. The selected target of 0.45 gives the placer more
room around cells than the 0.60 default while exceeding both measured
utilizations. The die, straps, timing constraint, seed and synthesized
netlist are the Phase A inputs.

The [default-density run](baselines/ext_mem_instr/klt-0.10.14/run.json)
used the original request bytes under klt 0.10.14 and OpenROAD
`26Q4-5064-g53b84b1bfd`. Its place script used 0.6. After detailed routing,
the corner sweep exited 1 on `define_corners`. P&R took 33 min 59 s and
produced no GDS. DRC, LVS and both probes were NOT_RUN. The archived
invocation records bind the executed place and corner scripts by SHA-256.

For the [0.45 trial](trials/ext_mem_instr/placement-density-0p45-klt-0p10p14/run.json),
the router was the original Phase A build `26Q3-1510-g6cb3f2b704`.
The binary came from the upstream `openroad/ubuntu24.04` image of that tag
(manifest `sha256:07c75d60542da1166a9e27590366ce0d7b59a6deaffce766570ebe676dc671e8`).
It supports the seeded placement and corner sweep commands generated by
0.10.14. The place invocation hashes the archived script containing
`global_placement -density 0.45`. P&R exited 0 in 60 min 29 s and wrote
the GDS and as-built reference netlist. Klt reported `ok_partial` because
OpenROAD skipped the four Via1–Via4 `LEF58_EOLENCLOSURE` rules.
The failed default run used a different router build, so these runs
cannot isolate the effect of density alone.

The final trial **qualified**. The extraction found zero isolated input pins
among 21,133 examined. The 117 single-pin nets were outputs. The geometry
probe found no isolated input masters. LVS matched the as-built netlist with
zero errors and matched VDD/VSS connectivity. The report lists VNW and VPW as
unchecked. Curated DRC recorded zero violations. All five trial commands
exited 0. P&R still reported 689 setup violations at the 20 ns constraint.

`regen.build_request` now sets 0.45 only for `ext_mem_instr`. The group
adopts the trial's exact GDS (SHA-256
`3228fdd427fb408de5e74cd5cece2dcbb85570e4385a1d0576cb14c1f88ea9a7`),
as-built netlist and router report, including its original invocation paths.
The group regeneration ran
`python3 signoff/t1-physical/regen.py ext_mem_instr --checks-only` on that
stream. DRC and LVS reproduced the trial verdicts. ERC under 0.9.2 reported
zero findings and graded all 88,170 gate/metal pairs. The group probes use
`open_pin_probe.py ext_mem_instr` and `pin_geometry_probe.py ext_mem_instr`.
The [trial record](trials/ext_mem_instr/placement-density-0p45-klt-0p10p14/run.json)
retains the separate process exits, input-pin coverage and probe results.
All three #804 trial slots are spent.

### ERC: re-run under klt 0.9.2 with the gf180mcu antenna table (#803)

The Phase-A `not_checked` was a tool gap, not a missing input: klt 0.8.0 had
no gf180mcu antenna table, so every gate reported `unchecked` with reason
`missing_antenna_pdk` and `"pdk": null`. klt 0.9.2 ships one
(2AMLogic/klayout-tools#4003), and the three committed streams were re-run
(`regen.py --erc-only`, same streams, `--pdk gf180mcu`):

- `erc-supply-spec.json` stackup role names are now the case-sensitive table
  keys `Metal1`..`Metal5` (was `metal1`..`metal5`); the mapping applies to the
  `vias[].between` endpoints and both `ties[].connect_to` values. Layer/
  datatype pairs, label layers, stack order, the `poly` gate role, via
  geometry and the supply/tap declarations are unchanged. The pre-mapping
  lowercase spec is retained as the failure control
  `negative-control/erc-supply-spec-lowercase.json`.
- Recorded outcome (as the tool reports it): all three groups `clean`, exit
  0, `erc_finding_count` 0. Every gate carries exactly one graded level for
  each of `Metal1`..`Metal5` with a table limit (400.0, w/o-diode, from
  gf180mcu-pdk `antenna.rb` rules `ANT.16_i_ANT.2`..`.6` at f6eeac7) and a
  rule source; `coverage.checked` reconciles to exactly the gate/metal pairs
  and `coverage.skipped` is empty. Per metal, checked == gate count (e.g.
  wavetable_core: 513 per metal, 2565 total). The gate role `poly` is
  inapplicable and stays ungraded, as klt intends for stackup[0].
- Antenna-ratio model caveat, inherited from the klt table (not a claim this
  repo can upgrade): the limit compares cumulative connected **area** / gate
  area, while the foundry deck's own ANT rules measure perimeter x
  thickness / gate area; klt does not model protection diodes. A `clean`
  here is the tool's verdict under that approximation.
- `provenance.label_layers` record per-metal label counts; `Metal4` carries
  0 label texts in all three tops (observation, recorded, unexplained --
  klt warns about it on stderr, which the committed JSON does not capture).
- The lowercase control on the same wavetable_core stream and the same klt
  0.9.2 misses every table key: exit 4, `not_checked`, 0 checked, all 2565
  intended metal levels skipped with reason `missing_antenna_limit`
  (committed as `negative-control/erc.report.json.gz` +
  `exit_status.json:erc = 4`). The lookup is by role name verbatim; this is
  the reproducible failure `tests/test_t1_physical_flow.py`'s coverage check
  rejects, alongside a stale 0.8.0-shape `missing_antenna_pdk` report.

The #803 ERC refresh used the historical Phase A streams from 0.8.0. Item 11 remains
`unmet`/`no_evidence` at the manifest level: this is 4 of 11 groups, and the
all-11-groups citation rule in `tests/test_t1_physical_flow.py` is unchanged.

### Reproducibility
Cheap `--check` (re-hash stream, deck and reference against the recorded
hashes, no engine re-run) exits 0 / `match` for `wavetable_core`
`klt drc --check drc.report.json` and, run from the group directory (the
reference path is recorded relative to it), `klt lvs --check lvs.report.json`;
both need the stream gunzipped to the recorded path first.

Full `--rerun` of the DRC re-ran the deck and agreed on every verdict-bearing
field (status, violation count, rule counts, input hash) and still exits 3:
the only drift is `provenance.pdk` (`fresh: null`). That is a klt 0.8.0 gap,
not a layout difference: `--rerun` rebuilds the request from the report and
ignores `--pdk`, `--pdk-root` and `$PDK`, so the PDK is never resolved
(tried all three). LVS `--rerun` is unusable for these reports: klt does not
record `reference.form`, so the gate-level Verilog is re-read as SPICE and
fails to parse (klt's own message says to use cheap mode). Only
`wavetable_core` was checked; report both upstream rather than waiving them.

**`--rerun` re-test under klt 0.9.2 (#803, wavetable_core, from copies of the
committed reports and a fresh 0.9.2 pair, 2026-11-21).** Both observations
re-checked; the tracking issue is #803 (an issue, not a PR); measured outputs
are summarized below. Upstream status, re-checked 2026-11-23: the DRC filing
2AMLogic/klayout-tools#6986 is closed **COMPLETED** (2026-11-23T06:59:11Z) --
upstream independently reproduced the drift from the written reproducer alone
(the filing's "Curator verification": `main` at `6bd18bbc8`, KLayout 0.30.12,
explicit layout path, both PDK flags tried) and fixed it there. The #803
step-5 artifacts are a separate fact, also re-checked 2026-11-23: they are
**not attached** to the filing as of that date (it links only the two command
lines, `> drc.report.json` and `--check drc.report.json --rerun`); upstream
resolved the bug from the written reproducer, and the attachment request
stays tracked by #803. No tagged klt release contains the fix (latest
`v0.9.2`, 2026-11-15, re-checked 2026-11-23), so the klt 0.9.2 measurement
below stands as scoped:

- **DRC: still reproduces.** On a *fresh* 0.9.2 DRC report (clean, PDK
  resolved, exit 0), `klt drc --check --rerun` still exits 3 with the only
  drift `provenance.pdk` `fresh: null` -- `--pdk`/`--pdk-root`/`$PDK` on the
  rerun are still ignored. Filed upstream as
  2AMLogic/klayout-tools#6986, since closed COMPLETED (2026-11-23) and fixed
  from the written reproducer; the fix landed after the `v0.9.2` tag, so the
  0.9.2 measurement stands. Re-running the *committed 0.8.0* report under
  0.9.2 additionally and expectedly drifts on curated-deck content
  (`coverage.deck_layers/deck_scope/inapplicable/rules_skipped/
  unmodeled_rules`, `provenance.deck.content_hash`) and records
  `provenance.klayout_version_mismatch` (0.30.13 resolved vs 0.30.12 tested);
  no verdict-bearing field drifts.
- **LVS: fixed upstream for 0.9.2-generated reports.** klt 0.9.2 echoes a
  `reference_conversion` block (2AMLogic/klayout-tools#4353, PR #4356) and
  `--check --rerun` of a fresh 0.9.2 LVS report now replays the gate-level
  Verilog (measured: `match`, and the rerun agrees on every verdict-bearing
  field). The *committed 0.8.0* reports predate the echo and still exit 1 on
  the SPICE parse (klt's message says so); cheap `--check` remains their
  verification route. Residual on fresh reports: the rerun still exits 3 on
  `provenance.pin_order_sources.0.path` (`$PDK_ROOT`-neutral committed vs
  absolute-home fresh) -- already upstream as
  2AMLogic/klayout-tools#5812.

### Negative control
`negative-control/` holds a one-sliver layout that `klt drc` fails on
`metal2.width.1`, a netlist mutation of `wavetable_core` that `klt lvs`
reports as `mismatch` against the committed stream (`regen.py` there rebuilds
both), and the lowercase ERC supply spec (pre-role-mapping) whose 0.9.2
report skips every intended metal level with `missing_antenna_limit`
(`signoff/t1-physical/regen.py --erc-control` rebuilds it).
`tests/test_t1_physical_flow.py` asserts each fails its targeted check
while the unmutated group stays clean/matching/fully covered.

## What this does not establish

- Coverage is 4 of 11 product groups with a routed stream, 3 of 11 with a
  complete DRC/LVS/ERC record. `signoff/block-manifest.json` is unchanged:
  items 2/3/4/11 stay uncited (`unmet`) until all 11 groups have passing
  evidence; `tests/test_t1_physical_flow.py` fails on an earlier citation.
  The other 7 groups await usable netlists for the #554 batch.
- No timing closure, corners, "gf180mcu implementation" claim, or fidelity claim.
