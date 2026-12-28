# SXT-372 effect-input observation on the fixture schedule

This record covers the effect-input settle audit for the 15 Delay, EQ, Chorus and Reverb 2 fixture rows in [#444](https://github.com/2AMLogic/gf180-surge/issues/444). Runner agreement concerns the number of silent blocks processed before the fixture events. The experiment measures output dependence under the pinned engine. Preset fidelity, musical quality, RTL agreement and hardware playback each require separate evidence.

## Fixture-schedule result, 2026-12-28

**Coverage was 15/15 rows, 16/16 instances and 48/48 observations. Runner agreement was NO_VERDICT on all 15 rows.** Every instance received different input in the audio window at 0 and 375 silent blocks. DR-0022 therefore withholds the effect-state boundary. All six earlier runner PASSes are withdrawn.

| Family | Rows | Instances | Neutrality PASS | Runner NO_VERDICT | NC-C NOT_RUN |
|---|---:|---:|---:|---:|---:|
| Delay | 2 | 3 | 2 | 2 | 2 |
| EQ | 1 | 1 | 1 | 1 | 1 |
| Chorus | 6 | 6 | 6 | 6 | 6 |
| Reverb 2 | 6 | 6 | 6 | 6 | 6 |

The dexie pilot ran first. At 375 its tap-on, two tap-off and vanilla renders all produced `f3f37ec5159cf0dce51561956912e1b2b7aa42d32c9312884282bad7213702f9`. A fresh A0 reproduced that hash and the 2-block capture hash. The pilot observed the first audio block at index 0, 2 and 375 in the respective runs.

The full capture gave the same four-way neutrality on 15/15 rows. All 30 required wet-bus joins (2 and 375 blocks on 15 rows) matched the repeatable A0 render. Both metallic Delay histories were observed separately. The checker found `INPUT_DIFFERS` on all 16 instances. No resolved boundary designated a wrong-boundary control or moved a committed model PASS to #12. The 240-block historical runner case is covered by a synthetic regression that routes its PASS and the resolved 375-block FAIL together.

The focused rerun called the live A0/A/A_early/B and leg-E checks on each saved bundle, reran the model comparator for every leg-C candidate and evaluated NC-C and escalation from those records. The normal audit CLI also reran all legs including D for dexie. The corrected run’s 375-block model hashes match the historical #318 audit for 12/12 Chorus and Reverb 2 rows. Comparing against the shifted-v2 audit instead gives 10/12. The difference is the pair of alienappears model WAVs. Their committed leaf comparisons remain STALE.

- [Capture record](artifacts/fixture-v3/capture-run.json) with child versions, module digests, actual schedules, raw bundle SHA-256 values and per-window digests.
- [Fixture-schedule audit](artifacts/fixture-v3/audit.json) with the pilot, per-instance reasons, A0 wet-bus repeats, leg-C comparisons, NC-C and escalation.
- [Full dexie audit](artifacts/fixture-v3/dexie-full-audit.json) through the supported `run --tap-bundles` entry point.
- [#372 acceptance reconciliation](ACCEPTANCE-RECONCILIATION.md): the per-row verdict and coverage table, each #372 criterion's status, the bounded gaps kept open and the #12/#318 routing.

**Private raw artifact publication is BLOCKED.** All 15 local bundle files (103,149,404 bytes) were read back and checked against the capture record. The writer refused because `KLT_ARTIFACT_BROKER` was unset. Upload and remote verification are NOT_RUN. The broker input in the Doctor worktree is `.evidence-scratch/sxt-372-captures-v3/`. There is no v3 store manifest.

### Replay acceptance tightened after the capture

The audit and collector now refuse undeclared incomplete schedules, require all four neutrality hashes to agree (else BLOCKED), bind each capture to the sidecar's sequence and the pinned CPython and NumPy, and hold NC-C to both boundaries when A/B and leg E disagree. BUILDINFO now records the compiler, CPython and NumPy. Pilot acceptance also requires a repeatable A0 on the capture host. The #12 escalation keeps both readings when A/B and leg E disagree. The live identity gate applies the writer's build-metadata checks, and the stream decoder refuses a process flag other than 0 or 1. These are covered by synthetic regressions in `tests/test_effect_settle_boundaries.py`.

The capture and audit records above were produced by the tool revision at `9f682f6f` and were not regenerated. Against the committed summaries, all 15 rows have four equal neutrality hashes, name the pinned runtime, and have sidecars matching the loaded sequence. Replaying the raw bundles under the new gates is **NOT_RUN**: they are not on the host that made this change. The committed tap BUILDINFO predates the compiler and runtime fields; the compiler named above is from the build notes, and the live gate and `--check` both refuse that record, so a replay needs BUILDINFO rewritten by the writer on the capture build. Publication of the v3 bundles remains **BLOCKED**: an artifact broker is configured on the later host, but the bytes are not there. A fresh checkout cannot regrade the run. Closing this needs the original bytes from the capture host or a new identified capture.

## Correction to the first application

**STALE** for runner agreement at reviewed head `c20fe722`. In all 15 rows the old tap observed 1, 3 and 376 processed blocks before the first event. This invalidates all six reported runner PASSes and the NC-C designations derived from those boundaries. The four neutrality hashes agreed on the shifted schedule.

The retained [capture run](artifacts/shifted-v2/capture-run.json) and [audit table](artifacts/shifted-v2/audit/audit-table.md) identify the original observation. Joining the records by carrier and sequence gives the following results.

| Historical comparison | Matching rows |
|---|---:|
| Capture labeled 2 vs A0 wet_2 | 0/15 |
| Capture labeled 375 vs A0 wet_375 | 1/15 |
| Vanilla diagnostic with exactly 375 vs A0 wet_375 | 15/15 |
| Model WAV at 375 vs the historical #318 model WAV, Chorus and Reverb 2 | 10/12 |

The shifted pilot on dexie produced `2378dae0…` at 376 blocks and A0 produced `f3f37ec5…` at 375. Five of the six runner PASS rows have this wet-hash mismatch. The sixth still has the wrong event position. Nine shifted rows had unresolved instances, including metallic’s send Delay. Both alienappears sequences account for the two differing model hashes. The [original manifest](../../manifests/artifacts/sxt-372-captures-2026-12-28.manifest.json) identifies the old v2 bundles only.

## Acquisition and grading

The public engine pin is `58914e59c608ed4384ba6002e44c3465c58b2e71`. The capture runtime uses the Linux CPython 3.11.16 and NumPy 1.26.4 pins in [oracle/manifest.json](../../oracle/manifest.json). The original tap generator remains byte-frozen. The writer and audit replay its edits against the pinned C++ blobs and check each initialized submodule’s HEAD. BUILDINFO verification checks the measured binary and preserves the original build timestamp.

The v3 observation assigns initialization to processed block zero. That block is part of the settle window at positive pre-roll and the audio window at zero. Each instance must have one record per scheduled block, including the full tail. Each child must match its assigned engine version and module digest. Every observation names the binary used for A0 and neutrality. The adapter checks the captured wet bus at 2 and 375 against A0 on the same host. A0 measures wet-bus repeatability. Per-instance block hashes and neutrality supply the evidence for leg E.

### Builds used on 2026-12-28

Both Release bindings were built on Linux x86-64 with GCC 13.3.0, CMake 3.28.3, Unix Makefiles and at most two build jobs. The source drift gate verified the engine pin, all 22 direct submodules and the five observed nested pins. Development headers came from packages extracted into a private sysroot.

The private prebuilt location was unavailable. For the uninstrumented comparison, the builder compiled the surgepy target at the verified pin and saved the extension under `build-py311/src/surge-python` in a second clean checkout with the same pins. It then applied the committed generator to the first checkout, configured and rebuilt the same target with the original flags. Each unpatched child loaded the saved vanilla module. A private XDG documents directory held the engine’s user files.

| Build | Engine version | Loaded module SHA-256 |
|---|---|---|
| Vanilla | `1.4.HEAD.58914e59c` | `e1b89abf764f80eb7e1f876d26e4117f88603ba0b6c1e95fd59c0eaafb347bb0` |
| Tap | `1.4.sxt372-effect-tap.fb8b20e` | `874e88c1e3b4928982ec2527c20e94fe5bb9c55beac81ab0df5c81d018432d65` |

The generated patch SHA-256 was `7ebe0f251cb73e93c4ef6a9de7317e47d1225527d0933962f9d541ff1cfc2ec6`. Both builds imported at 48 kHz and block size 32. The first identity writer mistook a native filesystem diagnostic for a sample rate. After the probe began reading a tagged JSON record, the writer and a separate read-only `--check` verified the built module. [Tap BUILDINFO](artifacts/fixture-v3/tap-build-identity.json)

## Reproduce

The [oracle recipe](../../oracle/README.md#effect-input-observation-tap-sxt372-effect-tap-372444-dr-0022) describes acquiring the pin and building the tap. Capture, pilot inspection and full audit use the pinned interpreter.

```sh
unset SXT372_TAP_DIR
"$ORACLE_PYTHON" oracle/sxt372-effect-tap/build_identity.py \
    --engine-dir "$ORACLE_SURGE_DIR" --python "$ORACLE_PYTHON" --check
"$ORACLE_PYTHON" oracle/sxt372-effect-tap/capture_effect_tap.py \
    --vanilla-dir "$VANILLA_ROOT" --out "$CAPTURES" --carrier dexie__seq-notes-coverage-v1
"$ORACLE_PYTHON" oracle/sxt372-effect-tap/capture_effect_tap.py \
    --out "$CAPTURES" --check --carrier dexie__seq-notes-coverage-v1
"$ORACLE_PYTHON" oracle/sxt372-effect-tap/capture_effect_tap.py \
    --vanilla-dir "$VANILLA_ROOT" --out "$CAPTURES"
for runner in run_fx_model.py run_chorus_model.py run_reverb2_model.py; do
    "$ORACLE_PYTHON" tools/audit_effect_settle_boundaries.py run \
        --runner "$runner" --tap-bundles "$CAPTURES" --out "$FRESH_AUDIT"
done
"$ORACLE_PYTHON" tools/audit_effect_settle_boundaries.py table --out "$FRESH_AUDIT"
```
