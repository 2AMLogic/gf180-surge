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

Coordinator: `tools/diagnose_carrier_variation.py`. Frozen plan, transcript,
batch job records and retained shard observations:
`reports/sxt-012/diagnostics/novuo/` (`plan.json`, `transcript.json`,
`batch-shard-log.json`, `shards/`, `original-wet/`, `batch/job-1/`,
`batch/job-2/`).

- **Diagnostic result, NO_VERDICT.** Job 2 retained only the final render's
  parameter read-back in each shard, taken before the engine processed the
  settle blocks. All 19 factors lack the settled state needed for attribution.
  The previous run also looked for drift on each oscillator. The native
  binding places drift on each scene. Both drift shards recorded `applied: false` and an
  empty declaration. Their 3x gates and 20-repeat hashes remain in the
  transcript as observations of the unmodified parameter state.
- **Live rerun, BLOCKED.** The coordinator's probe returned
  `engine checkout not found: oracle/build/surge`. This worker lacked
  `ORACLE_PREBUILT_URL` and the fleet's `repo-script-submit.py`. The corrected
  drift intervention is NOT_RUN on both sequences. The [SXT-028h native
  screen](../SXT-028h/artifacts/carrier-drift-screen.json) recorded Novuo
  scene A at 0.01 and scene B at 0.0. Those values come from a separate
  screen. The next batch must read both scenes on each fresh instance,
  zero both as one factor, and record the actual before/after values.
- **Observed interventions in job 2.** Each shard records the normalized
  pre-settle read-back in `readback.declared`. The coordinator used the
  engine's parameter metadata for unison voices and LFO shapes.
  - **9 factors changed a declared value before settle.** The dry bus had
    20/20 distinct buffers and failed the 3x gate on both sequences for
    `osc_type_s0_o0` and `osc_type_s0_o1` (Window -> Sine), `osc_type_s1_o0` (Audio In -> Sine),
    `unison_voices_s0_o0` and `unison_voices_s0_o1` (2 -> 1 voice),
    `noise_level_s1` (0 dB -> -inf), `noise_colour_s0` (6.22 % -> 0 %),
    `lfo_random_s0` (LFO 1 and Scene LFO 4, Noise -> Sine) and `lfo_random_s1`
    (Scene LFO 6, Noise -> Sine). For the first Window oscillator the final
    read-back still showed two unison voices immediately after the type setter.
    Its voice count after the queued type reload is unknown.
  - **8 factors already at the target before settle.** The immediate
    read-back matched the initial value for
    `osc_type_s0_o2`, `osc_type_s1_o1`, `osc_type_s1_o2` (already Sine),
    `noise_level_s0` (already -inf dB), `noise_colour_s1` (already 0 %),
    `unison_voices_s0_o2`, `unison_voices_s1_o1`, `unison_voices_s1_o2`
    (already 1 voice).
  - **One unavailable parameter.** The Audio In oscillator has no
    `Unison Voices` parameter (`unison_voices_s1_o0`). Its shard records
    the exposed oscillator controls.
- **Controls.** The unmodified original is unstable on the ALL-OFF dry bus in
  the same run on both sequences (3x gate: 3 distinct dry hashes; stress: 20/20
  distinct dry and 20/20 distinct wet buffers), so the environment reproduces
  F-028f-3. All three SXT-028c positive controls (`fmcombo`, `fmtwang2`,
  `alienappears`) re-derived byte-identically to their committed wet sha256 on
  the batch instance, in both jobs, and in a single-probe re-derivation on the
  dispatch worker `loom-crew-4`. Lap Harp was not reported stable on either
  sequence (control PASS): its dry bus is bit-repeatable (one dry hash across
  all 23 renders, and the **same** hash in both jobs on two different Spot
  instances), but its wet bus shows 2 distinct buffers per run and fails its
  own wet 3x gate. That is a wet-only bimodality under this harness; it is an
  observation about the control, not a finding about the carrier.
- **Coverage.** Job 2 returned 38 variant shards across two sequences,
  including 34 with setter calls for 17 factors, two with missing unison
  controls and two with the failed drift lookup. It also returned two
  original shards, two Lap Harp shards and one positive-control shard.
  The positive controls ran last, as recorded in the instance log.
- **Agreement.** The dry gate and stress hashes show variation on both
  sequences for all nine factors with observed pre-settle changes. The effect
  of zeroing scene drift is unknown.
- **Route.** Rendered on the Spot batch fleet through the `repo-script` job
  kind (2am#6381), never on a dispatch worker: `tools/diagnose_carrier_variation_stage.sh`
  cuts the committed harness subset plus the manifest-pinned prebuilt oracle
  into one source tarball; `tools/diagnose_carrier_variation_batch.sh` installs
  that oracle on the instance (`oracle/fetch-and-build.sh --prebuilt`: sha256
  gate, CPython 3.11.16, numpy 1.26.4, private install root) and renders every
  frozen-plan shard **one process per shard, sequentially, in one job**. The
  43 shards were not fanned out to 43 instances: each renders in ~19 s, so one
  instance for ~13 min was the bounded choice; the plan's `job_id` per shard
  is the shard identity, independent of the batch job id.
  - Historical job 2 `rs-20261228T093055Z-24b4a8b4` (source commit `24b4a8b4`,
    tarball sha256 `2575ae09c93a…`): `m6i.4xlarge` Spot, `us-east-1`,
    image `ami-0acb2e711dd62cf72`, 795 s wall, 43/43 shards exit 0. Records:
    `batch/job-2/` (`group.json`, `run.json`, `status.json`, `harness.log`,
    the submitter log and the original `plan.json`) and `batch-shard-log.json`
    (per-shard exit code, wall,
    output sha256; oracle identity: surgepy `55c216e6…`, engine
    `1.4.HEAD.58914e59c`, 48 kHz, block 32). Every collected shard file and
    all 46 original wet buffers were re-hashed on the dispatch worker against
    the instance's log before `assemble`, and `assemble` re-verifies the wet
    references against the transcript.
  - First job `rs-20261228T090251Z-4d9b7e43` (source commit `4d9b7e43`):
    39/43 shards, then the two `lfo_random` variants crashed on both sequences
    (`surgepy.constants` at the pin has no `ls_sine`), and its read-backs
    showed `unison`/`drift` resolving to nothing (`p[7]` does not exist). That
    run is **superseded**, retained under `batch/job-1/` (its 37 shard records
    and batch log; its original-wet buffers are identified by hash in
    `original-wet-shard-*.json`, bytes not committed). Its positive-control
    rows and Lap Harp dry hashes are identical to job 2's. No
    Novuo dry or wet hash recurs between the two jobs.
  - The revised `plan.json` puts the three positive controls first and keeps
    the historical `drift_all_osc` job ID for the two scene controls. Staging
    validates the selected commit's coordinator, plan and prebuilt artifact
    from the private store. Each batch reserves its log before starting the
    oracle install, so a retry preserves the first run's log and shards.
    The batch wrapper requires a fresh, matching record and a logged SHA-256
    for each job, and a shard counts as completed only when it holds its
    control rows or gate/stress observations (and, for the original, its wet
    references). The coordinator checks that all original and variant renders
    for each sequence start from the same watched parameter values. It reads
    them again immediately after the setter (`candidates_after`) and after
    settle, before the first event (`candidates_after_settle`).
    Assembly compares the settled variant with the settled original, checks
    every planned target, and reports which render groups changed another
    watched control. For a scene's LFOs it checks the settled numeric values
    and shape displays for both replaced and skipped sources.
    A contributing-factor claim requires the logged execution order to match
    the frozen plan, including positive controls first, and the returned files
    to match their logged digests. Job 2 ran the controls last and recorded
    pre-settle state only. Its 43 shards and 46 original wet buffers remain
    available for inspection. The next run needs a fresh staged tree.
- **Provenance of the shard records.** Each shard's `provenance.repo_commit`
  is the batch runner's synthetic local commit of the job tree (2am#6911), by
  design of the route; the submitted commits are `source.repo_commit` in each
  `batch-shard-log.json` and `commit` in each `run.json`. The transcript's
  `provenance` block (`engine_commit`, `submodules`, `runtime`,
  `environment`) is still copied verbatim from `oracle/manifest.json` and
  describes the macOS arm64 build of record; the oracle that actually rendered
  is the manifest's `prebuilt.linux-x86_64` artifact (`d2cc7029…`), identified
  in `batch-shard-log.json`. `script_sha256` is a one-shot historical stamp of
  the coordinator's bytes at reassembly time (docs/byte-frozen-sources.md).
  The instance log and shard records identify the earlier rendering code.
- **Open dependency.** #382 requires a new batch with the positive controls
  first, the original and Lap Harp controls, and the corrected variants on
  both sequences. The 3x gate and the 20-repeat stress run remain separate.
  Any policy decision about a seed, drift control or statistical contract
  belongs to the owner or SXT-017 (#12) via #310.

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
