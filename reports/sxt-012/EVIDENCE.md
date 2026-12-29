# SXT-012 evidence record — render fixtures

Branch: `loom/sxt-012-render-fixtures` · Issue: #7 (SXT-012) · Date: 2026-09-20

Engine (external, GPL-3.0-or-later): `surge-synthesizer/surge@58914e59c608ed4384ba6002e44c3465c58b2e71`,
surgepy build `1.4.HEAD.58914e59c`, 48 kHz, compiled block size 32, tempo 120
(`oracle/manifest.json` runtime block; `fixtures/manifest.json` `engine` block).

Tooling commit at render time: `9bab0e8` ("SXT-012: versioned event-sequence library +
render harness (pinned inputs)"), `pinned_inputs_clean: true` recorded in every sidecar
and in `fixtures/manifest.json.generated_by`.

**Claim discipline.** This record and everything under `fixtures/` establishes
*reference-vs-reference* behavior of the pinned engine under the documented harness:
fixture coverage, wet/dry captures, metadata integrity, and render-to-render
repeatability or characterized variation. It establishes **no** fidelity claim
(nothing is compared to our model/RTL), **no** preset-support claim, and **no**
musical-quality claim (no listening record exists).

## Deliverables

| Deliverable | Artifact |
|---|---|
| Versioned event-sequence library | `fixtures/sequences/seq-*.json` (10 sequences, ids `seq-*-v1`), schema + policies in `fixtures/README.md`, provenance generator `fixtures/sequences/generate_sequences.py` |
| Render harness | `fixtures/render_fixture.py` (reset/quantization/tail/dry policies in its docstring and `fixtures/README.md`) |
| Wet + diagnostic dry renders | `fixtures/audio/<preset>/<seq>-{wet,dry}.wav` — 30 fixtures, 60 WAVs, 25,548,240 bytes (24.4 MiB) committed |
| Per-fixture metadata | `fixtures/audio/<preset>/<seq>.json` sidecars + aggregate `fixtures/manifest.json` (hashes of sequences, presets, WAVs, engine + tool identity, policies) |
| Repeatability report | `reports/sxt-012/repeatability.json` (3 fresh-instance renders per bus per fixture) |
| Variation mechanism diagnostic | `reports/sxt-012/variation-mechanism.json`, produced by `fixtures/diagnose_variation.py` |
| Negative controls | `reports/sxt-012/negative-controls.txt` + perturbation sequences `reports/sxt-012/nc-*.json` |
| Comparator | `fixtures/verify_fixtures.py` (integrity pass: 30/30 fixtures, 11 checks each) |

Pilot presets (factory bank, all Single-scene, census-blob verified at every load):
`Basses/Sub 4.fxp` (Sine, 0 FX — the SXT-010 capture preset), `Leads/Koala 2.fxp`
(Classic, 1× Delay), `Basses/Behemoth.fxp` (Classic, 1× Reverb1).

## Acceptance checklist (issue #7)

| # | Acceptance item | Status | Evidence |
|---|---|---|---|
| 1 | Fixtures span low/mid/high registers, soft/medium/hard velocity, short/long holds, releases, repeated notes, declared polyphony | **PASS** (with a recorded caveat) | `seq-notes-coverage-v1` (registers C2/C4/C6 × velocities 30/70/120, 200 ms holds, releases with gaps), `seq-notes-holds-v1` (short vs long 1200 ms holds, release velocity 100), `seq-notes-repeated-v1` (fast + moderate same-pitch repeats), `seq-poly-8-v1` (8 simultaneous voices — the declared fixture polyphony target, plan §3). All rendered for all 3 presets (wet+dry). Caveat (bounded finding, not silently dropped): on these three presets velocity does not map to audio (`vca_velsense = 0.0` on all; vel 70 vs 127 renders bit-identically — `negative-controls.txt` NC0). The fixtures deliver the velocity dimension into the engine; audible velocity coverage requires a velocity-routed preset in a future fixture expansion. |
| 2 | Tempo changes, sustain, bend, mod wheel, pressure, and macro sweeps included where a preset relies on them | **PASS** for sustain/bend/wheel/pressure/macro; **NO_VERDICT for tempo-change rendering** | Sequences exist and rendered: `seq-sustain-pedal-v1`, `seq-pitchbend-v1`, `seq-modwheel-v1`, `seq-pressure-v1`, `seq-macro-sweep-v1` (macros 1/2 via default CC 41/42). **Tempo limitation:** `surgepy` exposes no transport-tempo setter (engine `time_data` is not bound; only patch-load tempo is honored), so `seq-tempo-change-v1` records its 120→90→150 BPM events but the renderer cannot apply them mid-render; the committed render runs at the pinned 120 BPM and the sidecars record `tempo_events_applied: 0`, `tempo_events_renderable: false`. The sequence library is harness-ready for a tempo-capable renderer; declaring tempo-synced behavior covered would be false and is not done. |
| 3 | Wet output plus diagnostic dry/stems; no per-render peak normalization or time warping | **PASS** for wet+dry; **NOT_RUN** for per-voice/per-stage stems | Every fixture has a WET render (unmodified patch, all stored effects active — the product reference) and a DRY render: identical fresh instance, but all 16 FX-slot `type` parameters set to `fxt_off` via `setParamVal` before settle; read-back verified `Off` (`dry_fx_bypass_verified: true` in every sidecar); nothing else differs. Zero-FX preset sanity: all Sub 4 wet and dry renders are bit-identical (bypass provably perturbs nothing); FX presets differ wet-vs-dry (e.g. Koala repeated notes max\|Δ\| ≈ 0.24). Raw renders: mono (L+R)/2 int16, hard clip to [-1,1] (0 clipped samples across all 60 WAVs), **no normalization, no time warping, no fades**. Per-voice/per-stage stems beyond this dry bus: surgepy has no per-voice tap — NOT_RUN, not approximated. Stereo: the committed bus is mono per the deliverable; stereo-field diagnostics are future work. |
| 4 | Repeat runs under the pinned environment are bit-identical, or variation is quantified and recorded | **PASS** — both branches of the rule, per class | 3 fresh-instance renders per bus per fixture (`repeatability.json`): **20/30 fixtures bit-identical on both buses** (all Sub 4 + all Behemoth fixtures). **10/30 with quantified variation** (all Koala 2 fixtures): max\|Δ\| 0.258–0.306 across renders, relative max diff 1.58–1.86 × peak (full decorrelation). Mechanism diagnosed (`variation-mechanism.json`): the engine seeds its audio RNG from wall-clock time (`RNGGen`, `SurgeStorage.h:2130-2139`, no seed API, none exposed by surgepy) and free-running oscillator phase consumes `rand_01()` at voice start when the stored `retrigger` flag is off (`ClassicOscillator.cpp:238`, `SineOscillator.cpp:122`). Attribution control: Koala 2 unmodified varies, with `retrigger` forced on (diagnostic adaptation, never used for committed fixtures) 3 renders are bit-identical; Behemoth/Sub 4 identical under both conditions. **Reference-vs-reference only** — this says nothing about model-vs-reference agreement. |
| 5 | Negative control: perturbing event timing or a controller value must produce a detectably different fixture | **PASS** — demonstrated, with the granularity boundary characterized | `negative-controls.txt`, deterministic fixture `sub4__seq-sustain-pedal-v1` (committed sha `bf9bad26…`): controller-value perturbation (pedal CC64 127→0) → `6f091a7d…` **detected**; timing perturbation +1 sample of a block-aligned onset → `ea49fcea…` **detected**; two onsets inside the same engine block (t=1 vs t=2) → **bit-identical**, demonstrating the documented 32-sample scheduling-granularity ceiling (comparator cannot, and must not, distinguish sub-block timing through this harness). Metadata-hash tamper → comparator **REFUSED exit 2** (`sidecar_agrees_wet_hash` failure); single flipped WAV byte → **REFUSED exit 2** (`wet_sha256_matches` failure); restored tree → **ALL CHECKS PASS exit 0**. Velocity-value perturbation: not detectable on the pilot presets because the presets ignore velocity (NC0 characterization above) — a fixture-set limitation, recorded, not a comparator failure. |

## Scheduling granularity (documented limitation)

Event times in the library are exact integer samples at 48 kHz. The engine
consumes events only at compiled block starts (32 samples ≈ 0.667 ms); the
harness dispatches each event before the first block whose start is ≥ `t`
(never early, ≤ 31 samples late). Sub-block timing is **not representable**
through `processMultiBlock`. The sequence files stay sample-accurate so a
future sample-accurate harness can render the same library without a format
change; comparing renders from this harness at sub-block precision is invalid.

## Escalations (issue stop/escalate condition)

1. **Free-phase preset class.** Presets whose stored oscillators free-run at
   voice start (retrigger off) vary between fresh engine instances by initial
   phase (quantified above; relative max diff > 1.5 × peak — fully
   decorrelated waveforms). This class cannot pass any raw-waveform bit or
   sample budget. Escalated to the fidelity-policy milestone (SXT-013): the
   declared error budgets must specify phase-agnostic comparison methods for
   this class (onset-aligned spectral/level/envelope comparisons), and any
   bit-exactness claim must be restricted to presets/configurations that are
   deterministic under the pinned engine (e.g. retrigger-on, or a visible
   contract revision if retrigger forcing is ever adopted as an adaptation).
2. **Tempo rendering.** A tempo-capable harness (surge-testrunner path or a
   binding extension upstream of SXT-014) is required before tempo-dependent
   fixture renders can qualify. Until then, tempo-synced LFO/FX behavior is
   NOT covered by any fixture and no claim may rely on it.

## Fixture policy for source-nonrepeatable presets (#310)

Option A is recorded in
[`decision-records/0019-source-nondeterministic-carrier-policy.md`](../../decision-records/0019-source-nondeterministic-carrier-policy.md):
exact original-carrier refusal stays, with a reproducibility census specified
(not yet implemented: NOT_RUN). Limits: no cause of the voice-path variation is
established here, no coverage/support claim follows, and an always-pass
classifier is checked to fail the Lap Harp and named-carrier controls by
`tests/test_sxt310_fixture_policy.py`.

## Novuo dry-bus variation diagnostic (#382, follow-up of #310)

Coordinator: `tools/diagnose_carrier_variation.py` at source commit `88824928`
(sha256 `1703ba90…`, stamped into every job-4 shard record and the transcript).
`plan.json`, `transcript.json`, `batch-shard-log.json`, `shards/` and
`original-wet/` under `reports/sxt-012/diagnostics/novuo/` are the live job-4
run. `batch/job-1/` to `batch/job-4/` hold the job records; the three
superseded jobs keep their shard records there.

### Job 4: bounded NO_VERDICT (`rs-20261229T085432Z-88824928`, 2026-12-29)

- **Result.** `assemble` returned `NO_VERDICT: no isolated intervention
  established dry-bus repeatability`, with all 19 factor rows in the
  transcript and no incomplete row. No contributing factor is named.
  `positive_control` PASS, `batch_binding` PASS, `lap_harp_control` PASS.
- **Control rule (frozen in the source commit before submission).** A sequence
  passes the Lap Harp control if its 3x gate or its stress run holds more than
  one distinct hash within a bus. The windows are assessed separately, and both
  sequences must pass. It applies from this run on; job 3 is not regraded.
- **Lap Harp windows (distinct hashes, dry / wet).**

  | Sequence | 3x gate | 20-render stress | Status |
  |---|---|---|---|
  | `seq-notes-coverage-v1` | 1 / 2 | 1 / 2 | PASS |
  | `seq-poly-8-v1` | 1 / 2 | 1 / 2 | PASS |

  The wet hashes are the two modes per sequence already seen in jobs 2 and 3.
  In this run both windows varied on both sequences, so the live data did not
  exercise the gate-only branch of the rule; the tests do.
- **Controls before the factors.** `fmcombo`, `fmtwang2` and `alienappears`
  re-derived byte-identically to their committed SXT-028c wet sha256. The
  unmodified original's ALL-OFF dry bus was unstable on both sequences (3
  distinct hashes in the 3x gate, 20/20 distinct in stress; wet the same).
- **Factor matrix (19 rows x 2 sequences, each alone against the original).**

  | Class | Rows | Dry bus |
  |---|---|---|
  | Effective (10) | `osc_type_s0_o0`, `osc_type_s0_o1`, `osc_type_s1_o0`, `unison_voices_s0_o0`, `unison_voices_s0_o1`, `noise_colour_s0`, `noise_level_s1`, `drift_all_osc`, `lfo_random_s0`, `lfo_random_s1` | 20/20 distinct, 3x gate fails |
  | Already at target (8) | `osc_type_s0_o2`, `osc_type_s1_o1`, `osc_type_s1_o2`, `unison_voices_s0_o2`, `unison_voices_s1_o1`, `unison_voices_s1_o2`, `noise_level_s0`, `noise_colour_s1` | 20/20 distinct, 3x gate fails |
  | Not exposed (1) | `unison_voices_s1_o0` (Audio In oscillator) | 20/20 distinct, 3x gate fails |

  `factors_tried` lists the 18 rows with a recorded setter attempt; the 19th is
  the unexposed row. Both scene drift values (0.01 / 0.0) were read and zeroed
  together as one factor.
- **Attribution limits.** The three oscillator replacements also changed
  dependent oscillator slots during settle, so they are not scalar
  interventions. The result covers these 19 single factors, two sequences and
  this environment. It does not exclude a combination of factors or a mechanism
  outside the plan (no oscillator free-phase / retrigger factor exists), and it
  says nothing about other carriers.
- **Agreement.** None claimed. Reference-vs-reference only.
- **Route and identities.** Spot batch fleet, `repo-script` job kind, staged by
  `tools/diagnose_carrier_variation_stage.sh` from commit `88824928` (tarball
  sha256 `3170af4c…`), submitted with `--wait-for-capacity 600`. The first
  submission exhausted its capacity wait and launched nothing; the second
  launched one `m6i.4xlarge` Spot instance (`us-east-1d`,
  `ami-0acb2e711dd62cf72`, 790 s, no relaunch). Oracle: prebuilt
  `linux-x86_64` artifact `d2cc7029…` (matches `oracle/manifest.json`), engine
  `1.4.HEAD.58914e59c`, CPython 3.11.16, numpy 1.26.4, surgepy `55c216e6…`,
  48 kHz, block 32. Submodule commits are those pinned in
  `oracle/manifest.json` (copied into the transcript, not re-derived on the
  instance). Render script sha256 `38924bf9…`. The assembly checkout was
  `88824928`, the same as the source commit, on the dispatch worker. Shard
  records' `provenance.repo_commit` is the runner's synthetic commit
  (2am#6911). The transcript's `environment` block describes the manifest's
  macOS build of record, not the instance.
- **Integrity.** 43/43 shard files and 46/46 original wet buffers were
  re-hashed on the dispatch worker against the instance's records.
- **Retention.** Before collection, job 3's plan (copy), transcript, shards,
  batch log and 46 original wet buffers were moved byte-identical to
  `batch/job-3/`. The `original_wet_references[].path` entries inside its two
  `shard.json` files still name `original-wet/<seq>/…`; those bytes are now
  under `batch/job-3/original-wet/<seq>/…`. Job 2's buffers are unchanged.
- **Routed (recorded, not applied).** Widening the factor plan, a seed or drift
  control (option B) or a statistical contract (option C) is the owner's or
  SXT-017's (#12) call through #310.

### Job 3: NO_VERDICT on a failed control (superseded, retained under `batch/job-3/`)

Job 3 ran under the earlier stress-only control. The text below is its record;
paths it gives relative to the diagnostic directory are now under
`batch/job-3/`.

- **Diagnostic result, NO_VERDICT (live job 3, `rs-20261228T152409Z-19c3a5bf`,
  2026-12-28).** `assemble` returned `NO_VERDICT: Lap Harp control: Lap Harp
  classified stable on ['seq-poly-8-v1']`. The transcript stops at that
  control: it names no factor and carries no `factors_tried`, because
  `evaluate` returns before the factor loop when a control fails. No
  contributing-factor claim is made from this run. `batch_binding` is PASS:
  the logged execution order equals the frozen plan with the positive controls
  first, and every returned file matches its logged sha256.
- **Coverage (what the run observed; observations, not a claim).**
  - Positive controls first: `fmcombo`, `fmtwang2` and `alienappears` all
    re-derived byte-identically to their committed SXT-028c wet sha256 on the
    batch instance (`positive_control`: PASS).
  - Unmodified original: the ALL-OFF dry bus is unstable on both sequences
    (3x gate: 3 distinct dry hashes; stress: 20/20 distinct dry and 20/20
    distinct wet buffers), so the environment reproduces F-028f-3. Each
    original shard published its 23 wet references under
    `original-wet/<seq>/` (`gate-01..03`, `stress-01..20`), re-hashed against
    `shard.json` before `assemble`.
  - Every render of every attempted factor has a settled read-back: all 42
    carrier and Lap Harp shards hold per-render read-backs that cover all 46
    renders (3 gate + 20 stress, wet and dry) with `candidates_after_settle`,
    one state group per shard.
  - Both scene drift values were read on every fresh instance (scene A 0.01,
    scene B 0.0, matching the SXT-028h screen) and zeroed together as one
    factor; both read 0.0 after settle on every render.
  - 19 factors x 2 sequences, each changed alone against the original:
    - **10 effective** (the settled watched value reached the target):
      `osc_type_s0_o0` and `osc_type_s0_o1` (Window -> Sine), `osc_type_s1_o0`
      (Audio In -> Sine), `unison_voices_s0_o0` and `unison_voices_s0_o1`
      (2 -> 1 voice), `noise_level_s1` (1.0 -> 0), `noise_colour_s0`
      (6.22 % -> 0 %), `drift_all_osc` (both scenes -> 0), `lfo_random_s0`
      (LFO 1 and Scene LFO 10, Noise -> Sine) and `lfo_random_s1` (Scene LFO
      12, Noise -> Sine). The three oscillator replacements also changed
      dependent oscillator slots during settle (disclosed as
      loader-dependent changes): for the two Window oscillators the queued
      reload reset `Unison Voices` from 2 to 1, which job 2 could not see.
    - **8 already at the target** (recorded as tried, not effective):
      `osc_type_s0_o2`, `osc_type_s1_o1`, `osc_type_s1_o2` (already Sine),
      `noise_level_s0` (already -inf dB), `noise_colour_s1` (already 0 %),
      `unison_voices_s0_o2`, `unison_voices_s1_o1`, `unison_voices_s1_o2`
      (already 1 voice).
    - **1 not exposed**: the Audio In oscillator has no `Unison Voices`
      parameter (`unison_voices_s1_o0`); its shard lists the exposed controls.
  - **Dry-bus observation.** Every one-factor variant shows 20/20 distinct dry
    buffers and fails the 3x dry gate on both sequences, exactly as the
    original does: no single tested factor's removal made the ALL-OFF dry bus
    repeatable. Because the Lap Harp control fired, this is an observation
    read from the shard records, not the coordinator's verdict; the frozen
    tool did not reach the issue's permitted "no single factor does; factors
    tried: ..." record in this run.
- **Lap Harp control, FAIL on `seq-poly-8-v1` (the run's NO_VERDICT cause).**
  The Lap Harp wet bus is a two-mode system whose two buffers recur with the
  same sha256 on two different Spot instances, in job 2 and in job 3. In every
  shard of both jobs the rare mode is the very first wet render (`gate-01`)
  plus at most one later render, at a position that differs per run:
  - `seq-poly-8-v1`: modes `dd9d1222…` (rare) and `aa3ce619…` (common). Job 3:
    `dd9d` at gate-01, then `aa3c` for every later render (gate-02 through
    stress-20). Job 2: `dd9d` at gate-01 and again at stress-12, `aa3c`
    elsewhere.
  - `seq-notes-coverage-v1`: modes `70556a73…` (rare) and `af5f7d03…`
    (common). Job 3: `7055` at gate-01 and stress-06. Job 2: `7055` at
    gate-01 and stress-20.
  The dry bus is bit-repeatable (one dry hash over all 23 dry renders per
  sequence, the same hash as job 2), and the wet 3x gate fails on both
  sequences in both jobs (the gate's first hash is always the rare mode). The
  coordinator's `stress_stable` classifier reads only the 20-render stress
  window, so on `seq-poly-8-v1` in job 3, where the rare mode fell only inside
  the gate, it reported the control stable (20/20 one wet buffer) and the
  control failed, which is what a control must do when its subject looks
  stable to it. This is an observation about the control under a bimodal bus,
  not a finding about the carrier.
- **Agreement.** None claimed. Reference-vs-reference only; nothing here
  compares the model or RTL to the engine.
- **Routed decisions (recorded, not applied).**
  1. The Lap Harp classifier is stress-only while the 3x gate on the same
     shard shows the variation the stress window missed. Changing the control
     is a coordinator edit (it re-stamps every shard record) and a
     control-design decision taken after seeing this result, so it belongs to
     the owner via #310, not to this change.
  2. No single factor among the 19 made the dry bus repeatable. The plan's
     factor list has no oscillator free-phase / retrigger factor, which the
     SXT-012 escalation (`variation-mechanism.json`) named for the Koala 2
     class. Widening the plan, or adopting a seed or drift control (option B)
     or a statistical contract (option C), is the owner's or SXT-017's (#12)
     call through #310.
- **Route.** Rendered on the Spot batch fleet through the `repo-script` job
  kind (2am#6381), never on a dispatch worker: `tools/diagnose_carrier_variation_stage.sh`
  cut the committed harness subset at `19c3a5bf` (origin/main) plus the
  manifest-pinned prebuilt oracle into one source tarball (sha256
  `a48f9d94…`); `repo-script-submit.py --no-wait --wait-for-capacity 600`
  launched it and `--collect` gathered it; `tools/diagnose_carrier_variation_batch.sh`
  installed that oracle on the instance (`oracle/fetch-and-build.sh --prebuilt`:
  sha256 gate, CPython 3.11.16, numpy 1.26.4, private install root; surgepy
  `55c216e6…`, engine `1.4.HEAD.58914e59c`, 48 kHz, block 32) and rendered
  all 43 frozen-plan shards one process per shard, sequentially, in one job:
  `m6i.4xlarge` Spot, `us-east-1b`, image `ami-0acb2e711dd62cf72`, 795 s wall,
  43/43 shards exit 0. Records: `batch/job-3/` (`group.json`, `run.json`,
  `status.json`, `harness.log`, `submit.log`, `collect.log`); the plan the
  instance ran is `batch/job-3/plan.json` (sha256 `b1babc0a…` in the log).
  Every collected shard file and all 46 original wet buffers were re-hashed
  on the dispatch worker against the instance's log before `assemble` (43/43
  and 46/46 match), and `assemble` binds the records to that one log.
- **Superseded runs (retained for inspection; `assemble` does not read them).**
  - Job 2 `rs-20261228T093055Z-24b4a8b4` (source commit `24b4a8b4`, tarball
    sha256 `2575ae09c93a…`) ran the pre-revision plan (controls last) and
    kept only the final pre-settle read-back per shard, so all 19 factors
    lack the settled state attribution needs. Its 41 shard records, batch
    log, transcript and 46 original wet buffers were moved byte-identical (git
    rename, 100 % similarity) to `batch/job-2/` before job 3 was collected;
    they had been re-hashed against that job's log first (43/43 shard files
    and 46/46 wet buffers match). The `original_wet_references[].path` entries
    inside its two `shard.json` files still name the collection-time location
    `original-wet/<seq>/…`; the bytes they describe now live under
    `batch/job-2/original-wet/<seq>/…`. No Novuo dry or wet hash recurs
    between jobs 2 and 3; the Lap Harp dry hashes and its two wet modes do.
  - Job 1 `rs-20261228T090251Z-4d9b7e43` (source commit `4d9b7e43`): 39/43
    shards, then the two `lfo_random` variants crashed on both sequences
    (`surgepy.constants` at the pin has no `ls_sine`), and its read-backs
    showed `unison`/`drift` resolving to nothing. Retained under
    `batch/job-1/` (37 shard records and the batch log; its original-wet
    buffers are identified by hash in `original-wet-shard-*.json`, bytes not
    committed).
- **Provenance of the shard records.** Each shard's `provenance.repo_commit`
  is the batch runner's synthetic local commit of the job tree (2am#6911), by
  design of the route; the submitted commit is `source.repo_commit` in
  `batch-shard-log.json` and `commit` in `run.json`. The transcript's
  `provenance` block (`engine_commit`, `submodules`, `runtime`,
  `environment`) is copied verbatim from `oracle/manifest.json` and describes
  the macOS arm64 build of record; the oracle that actually rendered is the
  manifest's `prebuilt.linux-x86_64` artifact (`d2cc7029…`), identified in
  `batch-shard-log.json`. `script_sha256` is a one-shot historical stamp of
  the coordinator's bytes at write time (docs/byte-frozen-sources.md); for
  job 3 it equals the tool as committed at its source commit `19c3a5bf`, not the current tool.
- **Status of this increment against #382's acceptance.** PASS: frozen order
  with controls first and digests match; positive controls re-derived; settled
  read-back on every render; both drift scenes read and zeroed as one factor;
  original dry bus unstable in the same run; job-2 original wet references in
  the tree byte-identical. FAIL: Lap Harp not reported stable (reported stable
  on `seq-poly-8-v1`). FAIL: a transcript that names a factor or records the
  bounded NO_VERDICT with every factor tried (the transcript stopped at the
  control and carries no `factors_tried`). #382 stayed open after this job.

## Licensing / provenance

Everything under `fixtures/` and `reports/sxt-012/` is original to this
repository (Apache-2.0 per `LICENSE`). The harness imports the externally
pinned GPL engine at runtime only; no Surge source, tables, presets, or
assets are copied into this repository. The committed WAVs are this project's
own renders of loaded presets, not redistributed upstream content. Method
reference (fixture/corpus + repeatability discipline) was taken from the
sibling project's published specs per the issue's "reusable substrate" notes;
no sibling code was copied (adapt, attribute, pin — REUSE-AUDIT respected).

## Explicitly NOT established by this work

- Any model-vs-reference or RTL-vs-model agreement (none exists yet to test).
- Any preset support/coverage claim; census numbers remain inventory only.
- Any fidelity, quality, or musical usefulness claim (no listening record).
- Stereo-field behavior, long-tail (> 2.5 s) decay, tempo-synced behavior,
  per-voice stems, polyphony beyond 8 voices, MPE, alternate tunings — all
  out of the pilot scope and unrendered.
- Byte-exact reproduction on hosts other than the recorded environment
  (`oracle/manifest.json` `environment` block); other hosts must re-run.
