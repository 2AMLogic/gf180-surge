# gf180-surge roadmap

A hardware canary for a Surge XT subset synthesis engine on the gf180mcu open
PDK, driving toward the README's proposed first product: a live, polyphonic
instrument that preserves a selected set of complete Surge presets, including
their effects, at 48 kHz. A preset counts as supported only when its complete
wet sound passes the fidelity contract against the pinned Surge engine; the RTL
must match a frozen fixed-point model exactly, and physical-flow evidence is
graded by `klt signoff`. Two counts measure progress: corpus entries that read
`supported` (0 today) and T1 items that read `met` (2 of 11 today).

Status as of 2026-12-21, `main` @ `5a334dac`. This file orders the work. It is
a reading aid only and establishes no fidelity, synthesis, hardware or
preset-quality claim: the evidence of record is the backlog DAG in the
[README](../README.md) (`docs/dag.json`), `reports/`, and `signoff/`. Labels
and PR states are as read on 2026-12-21.

## Where it stands

**Fidelity and coverage (backlog DAG, rendered in the README).**
26 nodes: 14 PASS, 11 BLOCKED, 1 IN PROGRESS. Unchanged since 2026-11-13.

- PASS on committed evidence under `reports/`: native oracle, patch graphs,
  render fixtures, resource accounting, cost probes, patch-image compiler,
  timed control, first dry voice slice, Reverb1, leaf generation, effect
  expansion and the coverage publication. Seven pass with a recorded
  prerequisite waiver.
- [`reports/coverage-v1/README.md`](../reports/coverage-v1/README.md) is the
  headline: of 3,561 corpus entries, **0 supported**, 164 adapted, 1,132
  unsupported, 2,265 unresolved. No complete-wet integration record is PASS
  and no listening record exists.
- BLOCKED: the profile freeze (#12), Delay and EQ (#16), and the nodes for
  favorites, effects contribution, one complete wet preset, wavetable, FPGA
  and gf180 qualification.

**T1 evidence (`signoff/block-manifest.signoff.json`, tracker #497).**
`klt signoff` reads 2 of 11 items `met`:

| Item | State | Evidence or blocker |
|---|---|---|
| 1 Design sources | unmet, partial | [`signoff/t1-item1/README.md`](../signoff/t1-item1/README.md): 4 of 11 product groups synthesize and are attested; 7 are NO_VERDICT (#580, #694) |
| 2 Layout, 3 DRC, 4 LVS | unmet, partial | [`signoff/t1-physical/README.md`](../signoff/t1-physical/README.md): 3 of 11 groups routed; DRC clean on the curated deck for all 3; LVS match on 2, mismatch on `ext_mem_instr` (#804) |
| 5 Corner verification, 6 statistical, 8 characterization | unmet | need the frozen profile (#12) |
| 7 Post-layout verification | unmet | needs routed netlists for all groups |
| 9 Testbenches shipped | **met** | `signoff/t1-item9-attestation.json` |
| 10 Repo hygiene | **met** | `signoff/item-10.attestation.json` |
| 11 Power delivery | unmet, partial | ERC reads `clean` for the 3 routed groups under klt 0.9.2 (#803); uncited until all 11 groups have evidence |

Measured since 2026-11-13, all recorded in the two READMEs above:

- **Synthesis.** The six NO_VERDICT groups were re-run at a 1800 s Yosys budget
  and all timed out in the generic ABC pass; the guarded re-runs were
  computing, not wedged (#802). The diagnosis differs between them:
  - For `logical4_core` and `rf_{bins12,global2,global34,send34}_core`, the
    operator census (#695) shows the cells are the multiply and accumulator
    arithmetic itself. The item 1 README calls the remaining drivers schedule
    and contract questions for #12.
  - `galactic_core` has its own measurements: narrowing the widths (#641) and
    removing the loops (#657) did not reach a verdict. Its
    [record](../signoff/t1-item1/galactic_core/RECORD.md) leaves an upstream
    or tool-pin question (klayout-tools, Yosys or ABC version or script) over
    generic ABC on about 2.8e5 cells of arithmetic.

  The item 1 README says raising the budget again is not the next step.
- **`rf_ains34_core`** left the exit-0 set: once its inputs became ports (#475)
  the datapath survives and it times out at 300 s like its siblings.
- **`ext_mem_instr` LVS.** The four open input pins have committed
  connectivity and geometry probes (#679, #747). Two of three bounded
  place-and-route trials were spent (#804): neither strap offset cleared the
  opens, and one slot remains.
- **Closed from the previous Now list:** #622, #631, #649, #653, #654, #667,
  #167, #677, #678 and #679.

## Now

1. **Run the physical flow on the remaining 8 groups** (#554, ready). The
   operator authorized it on 2026-12-21: a 4 h wall-clock cap per group, no
   retries, a group that hits the cap recorded as NO_VERDICT. #554 owns this
   one batch. Only `reverb1_core` of the 8 has a usable netlist; the other
   seven each depend on an item 1 netlist first:
   - `logical4_core` and `rf_{bins12,global2,global34,send34}_core`: #580.
   - `rf_ains34_core`: #580, after #694.
   - `galactic_core`: NO_VERDICT, with the upstream or tool-pin question above
     (#579 closed without a netlist).

   #587 still lists those seven for physical flow. That overlap in the issue
   text is unresolved: until both issues are revised, do not dispatch a second
   batch from #587. Done when each of the 8 groups has committed evidence or a
   NO_VERDICT record, with hours and cost recorded on #554. Items 2, 3, 4 and
   11 stay uncited until all 11 groups have run.
2. **Rebuild the two tap-patched oracle builds from source under a recorded
   identity** (#565, ready). The operator named the approved private store on
   2026-12-21; never a public location. #94 and #305 name the SXT-028c tap
   build.
3. **Close the `rf_ains34_core` item 1 record** (#694, PR #843 with changes
   requested). Done when the synthesis test fails an exit-0 netlist that has
   lost its declared input ports and the group's record states its outcome at
   the stated budget. #580 is blocked on it.
4. **Re-scope the harness-reporting test fold** (#634, back in triage on
   2026-12-21 after PR #656 closed). The constraint named on the issue is the
   Icarus 12 versus 13 pin.

## Next

- **Decide the fate of #580** once #694 lands: its remaining acceptance is a
  netlist or a NO_VERDICT record per group, and five groups already carry a
  NO_VERDICT record at 1800 s.
- **Manifest citation decision for T1 items 2, 3, 4 and 11** (#587), once all
  11 groups have evidence. This is separate from the #554 batch.
- **Effect-input observation** (#372, PR #445 blocked; then #444, #318). Done
  when Delay/EQ, Chorus and Reverb 2 have a settle-boundary verdict.
- **Carrier reproducibility under decision record 0019** (#382 with PR #446
  parked; #381; then #310). Done when the Novuo one-factor transcript and the
  one-command census are committed.
- **Deduplicate byte-identical evidence artifacts in `reports/`** (#172, in
  triage).
- **Velocity leaf** (#70); its oracle-dependent legs are #308, blocked.

## Later

- **Freeze profile v1** (#12). The operator's stated order is: #16 completes
  its acceptance, then #12 re-runs cost closure. Gates T1 items 5, 6 and 8.
- **One complete wet preset, and the first `supported` entry.** First: which
  preset path has every leaf verified once budgets are frozen?
- **Corner timing and post-layout verification** (T1 items 5, 7). First: do
  all 11 groups route, and against which frozen constraints?
- **FPGA qualification** (#304), then gf180 qualification (#24).

## Blocked and waiting

- **Operator decisions:** #16 (review and decision-record ratification remain;
  no Builder work is left per its 2026-11-02 note), #426 (the last open child
  of #331), the parked PRs #446 and #445, and PR #50.
- **`ext_mem_instr` LVS** (#804): one trial slot remains and no candidate
  setting with a measured prediction is identified. klayout-tools#6905 is
  closed: `v0.10.9` detects disconnected routed pins. That is detection; a
  routing fix for these four pins is not shown.
- **Oracle host or tap builds:** #94, #101, #135, #150, #155, #270, #305,
  #307, #308, #317. The LP 24 dB leaf (#72) is blocked with them.
- **Hardware access:** #304. No FPGA board or capture rig is available; the
  procedure is `docs/fpga-capture-calibration-procedure.md`.
- **klayout-tools pin:** no upstream release is being waited on.
  [`v0.10.9`](https://github.com/2AMLogic/klayout-tools/releases/tag/v0.10.9)
  (2026-12-20) contains the `klt drc --rerun` fix (klayout-tools#6986) and the
  LVS provenance path fix (klayout-tools#5812); request-level placement density
  (klayout-tools#4716) is in 0.9.x and later. The open work is deciding whether
  to adopt and validate a newer pin than 0.8.0 (question 3). The recorded 0.8.0
  and 0.9.2 results stand as measured.

Dispatchable today: Now items 1 and 2. Item 3 is claimed; item 4 needs
curation first.

## Not planned

- Counting a preset with a substituted generic effect as supported; sibling
  DSP as a reference (the only DSP oracle is the pinned Surge engine).
- Copying Surge-derived code, tables or assets without a license decision
  record; a distribution-license determination.
- Weakening a product goal or acceptance rule to make a task pass
  (`CLAUDE.md`); feature cuts are visible contract revisions under #12.

## Open direction questions

1. Seven of the 8 groups #554 now authorizes have no synthesized netlist.
   Does the 4 h cap apply to synthesis as well as place-and-route, given that
   the item 1 README records klt capping `yosys_timeout_s` at 3600 s?
2. For the five cores in the #695 census, the item 1 README calls the
   obstacle a schedule and contract question. Should they be re-scheduled to
   share multipliers so they synthesize, or does the project wait for a
   tool-side change? `galactic_core`'s upstream question is separate.
3. `signoff/requirements.txt` pins `klayout-tools==0.8.0` while ERC and the
   long synthesis runs use 0.9.2 by override. Should the pin move, accepting
   the re-attestation and DRC/LVS regeneration #803 describes?
4. Is the last #804 trial slot to be spent on a die-area congestion
   diagnostic, or held until a newer pin offers more?
5. Is FPGA hardware for #304 planned, or does hardware qualification stay
   parked indefinitely?
