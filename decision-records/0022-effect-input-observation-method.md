# 0022 — Effect-input paired observation method for the settle-boundary audit (#372)

- **Status:** RECORDED — method, adapter and first live application (#444).
  Live oracle runs: **PASS** for the tap build, neutrality and leg-E
  coverage; per-row verdicts in [Evidence status](#evidence-status). No
  contract revision, no budget change, nothing re-baselined.
- **Date:** 2026-10-11
- **Applied:** 2026-12-28 (#444), first live application
- **Issue:** [#372](https://github.com/2AMLogic/gf180-surge/issues/372)
  (parent audit [#318](https://github.com/2AMLogic/gf180-surge/issues/318);
  budget gate [#12](https://github.com/2AMLogic/gf180-surge/issues/12);
  application [#444](https://github.com/2AMLogic/gf180-surge/issues/444))
- **Builds on:** [0005](0005-oracle-tap-instrumentation.md) (observation-only
  external tap class)

## Problem

For SXT-023 Delay/EQ, Chorus and Reverb 2 the #318 invariance A/A_early differ
because the synth output feeding the effect also moves during the silent
settle (`CONFOUNDED_SYNTH_SIDE`). The failure control forbids choosing the
pre-roll that scores better, so no re-run of the wet-bus-only method can give
a verdict.

## Decision

1. **Observe, per effect instance, the paired input/output.** An external,
   observation-only tap (DR-0005 class) records for every block from
   initialisation through settle, note sequence and tail: block index, phase
   (`init|settle|audio|tail`), a hash of the effect input and of the effect
   output (both stereo channels), whether the effect's process call ran, and
   whether the input was bit-silent; plus build identity and instance
   identity (slot, scene, chain position, effect type, channels). Schema
   `sxt372-effect-tap-v2`, validated by
   `tools/audit_effect_settle_boundaries.py` (`validate_tap_observation`).
2. **Licence boundary.** The tap is a patch of the GPL pinned engine
   (`58914e59c608ed4384ba6002e44c3465c58b2e71`). Following DR-0005 it, its
   generating script and the patched tree stay **external**; this repository
   commits only method prose, the patch/source **hashes** and an acquisition
   recipe. Committing a derived patch here would need a separate visible
   licence decision. No maintainer-only source is a required input: the
   recipe is public pinned checkout + external patch script. The recipe
   itself (script hash, build command) is recorded by the application
   below (point 10).
3. **Build identity.** Pin engine commit, every submodule, patch sha256,
   compiler/runtime/platform and 48 kHz in the oracle `BUILDINFO.json`
   (`effect_tap.patch_sha256`). A vanilla prebuilt is refused as an
   observation build (`tap_availability`). Every observation's build
   (`engine_commit`, `submodules_sha256` = the digest of
   `oracle/manifest.json` `submodules`, `patch_sha256`) must equal the
   oracle's tap identity, so it is also equal across settle lengths;
   otherwise the bundle is refused.
4. **Capture and instance identity.** Each observation and the neutrality
   record must include a `capture` object with the `carrier` slug, `sequence`
   ID and `sidecar_sha256`. The audit takes the slug and ID from its row and
   hashes the exact bytes of that row's committed fixture sidecar. It checks
   all three fields on every instance at every settle length.
   The expected slot, scene, chain position, effect type and channel count
   come from the `RUNNERS` carrier chain or the Reverb 2 sidecar's
   `reverb2_slots`. Audio and tail block counts come from the sidecar render.
   The audit refuses bundle-supplied `expect` and `repeatable` fields.
   Every inventory instance must be observed, including both Delay slots of
   `metallic`.

   The adapter's `FX_SLOT_GROUPS` maps the pinned engine's public slot
   numbering to its group indices. Scene inserts and global inserts have a
   serial processing position. The sends run in parallel and their position
   identifies the send. The mapping records this interface convention.
   Engine implementation and assets stay in the external oracle.
   [Slot enum in SurgeStorage.h](https://github.com/surge-synthesizer/surge/blob/58914e59c608ed4384ba6002e44c3465c58b2e71/src/common/SurgeStorage.h#L335-L352),
   [send indices](https://github.com/surge-synthesizer/surge/blob/58914e59c608ed4384ba6002e44c3465c58b2e71/src/common/SurgeSynthesizer.cpp#L4856-L4864),
   [processing loops in SurgeSynthesizer.cpp](https://github.com/surge-synthesizer/surge/blob/58914e59c608ed4384ba6002e44c3465c58b2e71/src/common/SurgeSynthesizer.cpp#L5102-L5178).
5. **Neutrality.** Tap-on and tap-off outputs in the patched build must be
   bit-identical. Patched-off and unpatched outputs must also be bit-identical.
   The neutrality record and every observation must name the same row capture,
   tap build and environment (platform and machine).
6. **Repeatability source and its limit.** "Repeatable" is this audit's own
   A0 leg (wet-bus repeatability in fresh instances, measured on the
   tap-capable oracle that ran the audit); no bundle field supplies it. It
   is accepted only for a capture whose environment (platform, machine)
   equals the host that measured A0; otherwise NO_VERDICT (unverifiable).
   A0 is **not** a repeatability measurement of the tap capture itself;
   for the capture the method relies on neutrality (tap-on = tap-off) only.
7. **Inference rule** (written before C is graded, never reads C or any
   score; `infer_effect_boundary`):
   - A0 repeatable and neutrality PASS required.
   - settle input must be bit-silent, checked on the data: every settle
     input hash must equal the silent-block hash (sha256 of
     32 frames x 2 channels of zero float32); `in_silent` must agree with
     the hash on every block;
   - the effect input must be identical across settle lengths
     (including 0 when supplied) over every graded window (audio **and** tail); otherwise
     **NO_VERDICT `INPUT_DIFFERS`**. The native signal path is *not* altered
     to force equal inputs; controlled replay would be a separate diagnostic
     with its own equivalence check;
   - If audio and tail outputs agree at every measured settle, declare
     **ZERO_OUTPUT_ONLY** (0 blocks) only when the comparison includes a
     validated zero-settle capture. Equality at positive settles alone
     leaves zero at **NO_VERDICT**. Record whether a settle process call ran.
     Control and initialization state can change outside that call, so the
     zero claim covers only the observed output windows.
   - If the outputs differ after processing silence with identical graded
     inputs, declare **NONZERO** using the fixture settle (375 blocks).
     This includes early convergence where 2 and 375 agree but 0 differs.
     If 0 matches 375 while another settle differs, return **NO_VERDICT**.
     Differing output without observed settle processing also gives
     **NO_VERDICT**.
   - Missing either the 2- or 375-block observation gives NOT_MEASURED.
8. **Leg separation.** Leg E is recorded beside A0/A/A_early/B/C
   (`row["E_effect_input_observation"]`); it never edits the legacy decision,
   old C numbers or comparator definitions. New results go to a distinct
   output directory; historical records (source revision of the committed
   table, e.g. Delay/EQ runner pre-roll 240 then, 375 now) stay baselines.
9. **Escalation.** A committed PASS that moves under a RESOLVED leg-E verdict
   is routed to #12 with both numbers, per #318.
10. **Application (#444).** The tap, its build and its capture:
    - *Tap.* `oracle/sxt372-effect-tap/apply_tap_patch.py` (original,
      Apache-2.0; route 1 of the #565 curator note, as DR-0006/0007) writes
      an original header and inserts six call lines located by short
      functional anchors: one at the first statement of
      `SurgeSynthesizer::process()` (the engine block index) and three around
      the ring-out gate of `Effect::process_ringout`, the single per-block
      entry point of every effect at every chain position. The tap copies the
      block the effect received and the block it left (`BLOCK_SIZE` frames,
      L then R, little-endian float32) and records whether `process()` ran in
      that call or only `process_only_control()` — the `processed` flag of
      the schema. It computes nothing; the capture tool hashes. With
      `SXT372_TAP_DIR` unset every entry point returns at once.
    - *Recipe.* Public pinned checkout → `oracle/fetch-and-build.sh
      --verify-only` (pin + submodules) → `apply_tap_patch.py --commit`
      (one commit on the pin) → `oracle/sxt372-effect-tap/build.sh` →
      `oracle/build_tap_oracle.sh` (Release, Unix Makefiles, `-j2`, private
      sysroot; no host-wide install) →
      `oracle/sxt372-effect-tap/build_identity.py` writes the checkout's
      `BUILDINFO.json` (`kind: effect-tap`): tap commit, parent commit,
      patch sha256 of `git diff <pin> HEAD`, generator / header sha256,
      submodule digest, surgepy sha256, engine version string. The engine
      sources, the patched tree and the binary stay outside the repository.
    - *Identity gate, stated extension.* `oracle_identity` recognizes that
      BUILDINFO kind and re-derives every field live from the checkout
      (`tap_build_identity`): HEAD is the recorded tap commit, one clean
      commit whose parent is the pin; the committed diff hashes to the
      recorded patch sha256 and the header to its sha256; every submodule is
      at the manifest pin; the generator is the committed script by sha256.
      `oracle_status` requires the engine's version string to name the
      BUILDINFO tap commit (an effect-tap build reports the tap commit, not
      the pin) and the loaded module's sha256 to equal the record's. A
      prebuilt's `.installed-sha256` does not apply: nothing was installed.
      The prebuilt (#232) and source-build rules are unchanged.
    - *Capture schedule.* `oracle/sxt372-effect-tap/capture_effect_tap.py`
      renders every inventory row (the audit's own `inventory()` table) in a
      fresh subprocess and engine instance per render, with the fixture
      renderer's reset, ceil-quantized scheduling and tail policy: ONE
      `init` block of silence (the block in which `loadFx` constructs every
      instance and its `process()` first runs), then `settle_blocks` silent
      blocks (0, 2, 375), then the scheduled audio and tail. The init block
      is identical at every settle length so the zero-settle capture has
      one; `settle_blocks` never counts it. The expected instance identity
      and block counts are derived by the audit module from its inventory
      and the committed sidecar, never from the tap; the engine's effect
      type id is read from `surgepy.constants` in the render subprocess.
    - *Neutrality record.* Four renders of the settle-375 schedule on the
      A0 host: tap on (the observation render itself), tap off, tap off in a
      second fresh instance (patched off), and the vanilla pinned prebuilt
      (unpatched). A fixture-schedule render (no init block) of the vanilla
      oracle is kept as a diagnostic against the committed fixture bytes.
    - *Audit input.* `run --tap-bundles DIR` loads
      `DIR/<leaf>/<slug>__<seq>.json` per row and records its sha256; NC-C
      takes its boundary from a RESOLVED leg-E inference when A/B did not
      resolve one, and `escalation` routes a runner pre-roll that is not the
      leg-E boundary to #12 with both numbers. The A0/A/A_early/B decision,
      the row verdict, leg C's numbers and the committed table are untouched.
    - *Scope limit (stated).* All captures share the init block, so a
      ZERO_OUTPUT_ONLY verdict establishes "no evolution between the first
      and the N-th silent block"; the `init()`-state-to-first-block
      transition is inside the observed init block but is not compared
      against a capture with no silent block at all. The declared pre-roll 0
      is supported for an effect only as far as that.

## Evidence status

Updated 2026-12-28 by the first live application (#444); the record of it is
`reports/SXT-372/EVIDENCE.md`. Coverage and agreement are reported
separately there (section 8).

| Item | Status |
|---|---|
| Unit tests of the rule and of the refusals they exercise (wrong/missing block, order, truncation, malformed hash, unknown phase, missing init, wrong slot/scene/effect/channels/chain position, wrong engine/rate/patch/submodule digest, tap disabled, missing environment, missing expectation key, self-attested `expect`/`repeatable`, missing or extra instance, wrong-tap observations, neutrality failure or build/environment mismatch, A0 absent/failed or from another environment, non-silent settle, `in_silent` contradicting its hash, audio- or tail-window input difference, early convergence before block 2, missing zero comparison, mixed capture identities across settles or instances, swapped Reverb 2 carriers, and mismatched neutrality capture; plus, from #444: the `--tap-bundles` input (missing, unreadable or doubly-given bundle), the leg-E-driven NC-C and escalation, the effect-tap identity gate (parent not the pin, tap commit not on the pin, patch / header / submodule / generator mismatch, tree moved after the build, more than one commit on the pin, version string not naming the tap commit, loaded module not the recorded one) and the capture tool's record layout, phase labelling and gap refusal) | PASS (`tests/test_effect_settle_boundaries.py`, 210 tests, synthetic fixtures + committed sidecars for row identity and inventory). Refusals not listed here are not claimed tested. |
| External tap patch build + acquisition recipe + hashes | PASS — `oracle/sxt372-effect-tap/` (generator, build identity, capture), `reports/SXT-372/artifacts/tap-build-identity.json`; built from the public pinned checkout, one commit `84cc3100` on the pin, patch sha256 `7ebe0f25…cfc2ec6`, version `1.4.sxt372-effect-tap.84cc310` |
| Tap-on/off and patched-off/unpatched neutrality, live | PASS — bit-identical on 15 / 15 rows on the A0 host (`reports/SXT-372/artifacts/capture-run.json`) |
| Leg E on Delay dexie/metallic, EQ fm_bass_1, Chorus, Reverb 2 rows | coverage PASS (15 / 15 rows, 16 / 16 instances at settle 0, 2, 375); agreement: 6 rows RESOLVED `NONZERO` (375), 9 rows NO_VERDICT `INPUT_DIFFERS` (`reports/SXT-372/artifacts/audit/`) |
| NC-C wrong-boundary controls on resolved sensitive rows | 4 PASS, 2 FAIL (`alienappears`: the comparator does not discriminate the boundary), 9 NOT_RUN (no resolved boundary) |
| #12 routing of moved PASS | nothing moved (every resolved boundary is the runners' pre-roll); the route is exercised by unit test only |

Unit tests establish rule and refusal behaviour only; they establish no
boundary, fidelity or support claim.
