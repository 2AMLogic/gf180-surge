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

**Private raw artifact publication is BLOCKED.** All 15 local bundle files (103,149,404 bytes) were read back and checked against the capture record. The writer refused because `KLT_ARTIFACT_BROKER` was unset. Upload and remote verification are NOT_RUN. The broker input in the Doctor worktree is `.evidence-scratch/sxt-372-captures-v3/`. There is no v3 store manifest for these bytes. Separately identified captures that are in the store are described below.

### Replay acceptance tightened after the capture

The audit and collector now refuse undeclared incomplete schedules, require all four neutrality hashes to agree (else BLOCKED), bind each capture to the sidecar's sequence and the pinned CPython and NumPy, and hold NC-C to both boundaries when A/B and leg E disagree. BUILDINFO now records the compiler, CPython and NumPy. Pilot acceptance also requires a repeatable A0 on the capture host. The #12 escalation keeps both readings when A/B and leg E disagree. The live identity gate applies the writer's build-metadata checks, and the stream decoder refuses a process flag other than 0 or 1. These are covered by synthetic regressions in `tests/test_effect_settle_boundaries.py`.

The capture and audit records above were produced by the tool revision at `9f682f6f` and were not regenerated. Against the committed summaries, all 15 rows have four equal neutrality hashes, name the pinned runtime, and have sidecars matching the loaded sequence. Replaying the raw bundles under the new gates is **NOT_RUN**: they are not on the host that made this change. The committed tap BUILDINFO predates the compiler and runtime fields; the compiler named above is from the build notes, and the live gate and `--check` both refuse that record, so a replay needs BUILDINFO rewritten by the writer on the capture build. Publication of the v3 bundles remains **BLOCKED**: an artifact broker is configured on the later host, but the bytes are not there. A fresh checkout cannot regrade the run. Closing this needs the original bytes from the capture host or a new identified capture.

## Restorable capture, 2026-12-30

**The current capture is [fixture-v3-restorable](artifacts/fixture-v3-restorable/).** Its 15 observation bundles **and the tap build that made them** are in the private store. Both were restored into an empty directory and replayed from a fresh clone on `loom-crew-3`. This closes the BLOCKED fresh-checkout replay and the NOT_RUN restored-build pilot of [#908](https://github.com/2AMLogic/gf180-surge/issues/908), for the recorded environment only. The two earlier captures stay as observations. The scratch build behind the 2026-12-28 recapture is still unrecovered, and the original fixture-v3 bytes are still unpublished.

| | Value |
|---|---|
| Host and platform | `loom-crew-3`, `x86_64`, `Linux-7.0.0-1021-aws-x86_64-with-glibc2.39` |
| Runtime | CPython 3.11.16, NumPy 1.26.4 |
| Tap commit | `50d68374c3e29584a07626acea22e4bc5345bc53` |
| Tap module SHA-256 | `aaa60b07d666c26491fcf3610ce93aa3e9a069eeb5fb014d88a6343d9149efa6` |
| Patch SHA-256 | `7ebe0f251cb73e93c4ef6a9de7317e47d1225527d0933962f9d541ff1cfc2ec6` (unchanged; `core.abbrev` 7) |
| Bundles | 15 files, 103,149,851 bytes, [manifest](../../manifests/artifacts/sxt-372-captures-fixture-v3-restorable.manifest.json) |
| Tap checkout and module | 1 archive, 878,005,340 bytes, SHA-256 `a7077c4a8e98eb3676de1238cffcac6ba0d0a053e931ccdeb73ec4f7921e1321`, [manifest](../../manifests/artifacts/surge-oracle-tap-restore-sxt372-effect-tap-50d6837.manifest.json) |

**Build and capture.** The pin was cloned at depth 1 with its submodules, passed `fetch-and-build.sh --verify-only`, and received the generator's one commit. `build.sh` ran with two jobs from 00:13:27Z to 00:28:43Z ([log](artifacts/fixture-v3-restorable/tap-build.log), progress lines removed). The X11, ALSA, JACK and curl headers came from `-dev` packages extracted into a private sysroot. [BUILDINFO](artifacts/fixture-v3-restorable/tap-build-identity.json) is the writer's output, byte for byte, and `--check` accepted it. The dexie pilot ran first. Its `--check` printed the verdict and then a native backtrace with exit 0; the cause was not established. The [capture record](artifacts/fixture-v3-restorable/capture-run.json) has four-way neutrality on 15/15 rows.

**Store checks and failure controls** ([log](artifacts/fixture-v3-restorable/store-verify.log)). `klt artifact verify` reports 0 of 15 and 0 of 1 failed, and `check_artifact_manifests.py` PASS. The digest join is 15/15 against the new manifest and 0/15 against the shifted-v2 manifest. The identity gate refuses the old v3 BUILDINFO and accepts the new one.

**Restore and replay.** [restore-and-replay.sh](artifacts/fixture-v3-restorable/restore-and-replay.sh) installs the pinned runtime into the empty directory, fetches and unpacks the archive, requires BUILDINFO to equal the committed copy and pass `--check`, fetches the bundles, and runs the dexie pilot and all rows with a fresh A0 before the audit. The builder's own engine checkout and runtime were renamed out of the way first. The run used a fresh clone at `03bbe922` with no tracked change.

The script did **not** finish in one pass. It was stopped by the session's one-hour background limit during the `reverb2` audit. Restore, identity check, pilot, all-rows check and the `fx` and `chorus` audits had completed. The `reverb2` audit was run as a separate command from the same clone, restored build and bundles, partly alongside the stopped run. `table` and the comparison were then run by hand on the three records. The script's last three steps have therefore not run as part of the script.

**Script changes after that run (review of #927).** The audit CLI exits 0 when it refuses a row, so the script now runs [check_replay_coverage.py](artifacts/fixture-v3-restorable/check_replay_coverage.py) before the comparison and exits 1, naming each missing row, instance or observation. It also sets `ORACLE_MANIFEST` to the checkout's `oracle/manifest.json` when it fetches the runtime, so an inherited value no longer selects the artifact. Checked offline only: the check reads the committed records as 15/15 rows, 16/16 instances and 48/48 observations, and controls in `tests/test_effect_settle_boundaries.py` make it refuse a refused row, a missing instance and a missing observation. With an alternate manifest and an empty store, the changed script asks for the committed artifact and the earlier one asked for the alternate. The changed script has **not** been run through a restore and replay.

| Replay from restored inputs | Coverage | Result |
|---|---:|---|
| Dexie pilot, fresh A0 | 1/1 | accepted, NO_VERDICT (`INPUT_DIFFERS`) |
| Rows audited ([fx](artifacts/fixture-v3-restorable/replay/fx.json), [chorus](artifacts/fixture-v3-restorable/replay/chorus.json), [reverb2](artifacts/fixture-v3-restorable/replay/reverb2.json), [table](artifacts/fixture-v3-restorable/replay/audit-table.md)) | 15/15 | runner NO_VERDICT 15/15 |
| Instances observed | 16/16 | `INPUT_DIFFERS` 16/16 |
| Observations validated | 48/48 | boundary UNRESOLVED 15/15 |
| NC-C | NOT_RUN 15/15 | nothing routed to #12 |
| Leg D NC-D control | 15/15 | PASS 12, FAIL 3 (`fm_bass_1`, both `alienappears` rows) |
| Carriers without a committed fixture | NOT_RUN 4/4 | not compared |

All three audit records have `source_tree_dirty: false` and name the same revision. This is the clean-tree repeat that was outstanding. The `reverb2` log also has two `Surge Error [Patch Database Error] std::bad_alloc` messages. The two concurrent audits shared one engine documents directory; whether that caused the messages was not established.

**Differences from the original fixture-v3 capture** ([record](artifacts/fixture-v3-restorable/vs-original.json); its `recapture` fields refer to this capture). Neutrality hashes equal 15/15, observation digests equal 48/48, sidecar digests equal 15/15, and every compared audit field equal on 15/15 rows (16/16 leg-E instances). Bundle digests equal 0/15, as expected because each bundle embeds its tap commit, module digest and host. No committed PASS moved and nothing is routed to #12.

**Limits.** The A0 gate requires the recorded hostname, machine and platform string, so this replay works on `loom-crew-3` only while it reports the platform above. A kernel update or loss of that host would again need a new capture. The archive holds no compiler, runtime or vanilla root: the replay also needs the host compiler named in BUILDINFO, the private vanilla prebuilt and the public CPython download pinned in `oracle/manifest.json`. All 15 rows are NO_VERDICT, so nothing here is a boundary, fidelity or support claim.

### Replay

```sh
# on loom-crew-3, from a clean checkout; KLT_ARTIFACT_BROKER set
ORACLE_PREBUILT_URL=<private store> \
    reports/SXT-372/artifacts/fixture-v3-restorable/restore-and-replay.sh <empty dir>
```

Allow more than one hour on a loaded host.

## Recapture and store replay on a second host, 2026-12-28

**Superseded as the current capture by [fixture-v3-restorable](#restorable-capture-2026-12-30) on 2026-12-30.** The statements in this section describe 2026-12-28. The 15 observation bundles were retained in the private store and replayed on `loom-crew-1` using the build that made them. **Replay from a fresh checkout is BLOCKED.** The manifest restores the bundles. The only documented location for the matching tap checkout and module is the builder’s scratch directory. [#908](https://github.com/2AMLogic/gf180-surge/issues/908) remains open for recovery of that build and a dexie pilot from restored inputs on the recorded host. The original `artifacts/fixture-v3/` records remain the first observation. Publication of those original bundles is still **BLOCKED**.

| | Original fixture-v3 | Recapture |
|---|---|---|
| Host | `c5e7cd5eaa53` | `loom-crew-1` |
| Runtime | CPython 3.11.16, NumPy 1.26.4 | CPython 3.11.16, NumPy 1.26.4 |
| Tools | revision `9f682f6f` (capture blob `f1548187`, audit blob `f45d5a23`) | `d3218bec` (capture blob `0e9ac5c3`, audit blob `6b656440`) |
| Tap commit | `fb8b20e77518` | `c336bfe8a805` |
| Tap module SHA-256 | `874e88c1e3b4928982ec2527c20e94fe5bb9c55beac81ab0df5c81d018432d65` | `ef1bdfce4c00c534f58edb61cf317111f353bd0e33ba1244ded0d58138a0c392` |
| Generator, header, patch, submodule digests | `a2e8cdc2…`, `3983dae4…`, `7ebe0f25…`, `61823b18…` | the same four |
| Unpatched comparison | source build, module `e1b89abf…` | prebuilt (#232, artifact `d2cc7029…`), module `55c216e6411dbf152443718ef3cbd1a8304a890a97fb81f5448b7e636ccdf0b9` |
| Bundles | 15 files, 103,149,404 bytes, in no store | 15 files, 103,149,851 bytes, [`sxt-372-captures-fixture-v3-recapture.manifest.json`](../../manifests/artifacts/sxt-372-captures-fixture-v3-recapture.manifest.json) |
| BUILDINFO | predates the compiler and runtime fields; the gate refuses it | written by `build_identity.py` with compiler, CPython and NumPy; `--check` accepts it |

**Build.** The recapture host had the pinned toolchain (GCC 13.3.0, CMake 3.28.3) but neither the X11, ALSA and curl development headers nor Python 3.11.16. The vanilla prebuilt root and its per-user CPython 3.11.16 / NumPy 1.26.4 came from `oracle/fetch-and-build.sh --prebuilt` under a scratch `ORACLE_PREBUILT_ROOT`. The headers came from nine `-dev` packages fetched with `apt-get download` and extracted with `dpkg -x` into a private sysroot. Nothing host-wide was installed. A clean checkout at the pin passed `fetch-and-build.sh --verify-only`, `apply_tap_patch.py --commit` wrote the one observation commit, and `oracle/sxt372-effect-tap/build.sh` built `surgepy` (Release, Unix Makefiles, at most two jobs, 15:59:43Z to 16:10:16Z). The writer then wrote [BUILDINFO](artifacts/fixture-v3-recapture/tap-build-identity.json) (`1.4.sxt372-effect-tap.c336bfe`, patch `7ebe0f25…`, module `ef1bdfce…`), and a separate `--check` accepted it against the live tree, build and engine version. The committed copy is byte-identical to the writer's output ([build log](artifacts/fixture-v3-recapture/tap-build.log), make progress lines removed).

The engine checkout's `core.abbrev` was set to 7 before the build so that `git diff <pin> HEAD` reproduces the recorded patch SHA-256 `7ebe0f25…`. A fresh clone auto-sizes the abbreviation to 9 characters, and the identical diff then hashes to `11bd8c64…`. The patch bytes are the generator's; only the abbreviated blob ids in the `index` lines depend on this setting.

**Capture.** The dexie pilot ran first: at 375 blocks its tap-on, two tap-off and vanilla renders all produced `f3f37ec5159cf0dce51561956912e1b2b7aa42d32c9312884282bad7213702f9`, the original capture's hash. The full capture ([record](artifacts/fixture-v3-recapture/capture-run.json), 16:13:47Z to 16:14:56Z) gave the same four-way neutrality on 15/15 rows. All 15 bundles were re-hashed against the record.

**Store.** `tools/store_evidence.py --bench sxt-372-captures --run-id fixture-v3-recapture` stored the 15 bundles through the fleet broker. `klt artifact verify` reports `ok (0 of 15 failed)`, `tools/check_artifact_manifests.py` PASS, and every `bundle_sha256` in the recapture's record appears in its manifest (15/15). The original fixture-v3 digests appear in that manifest 0/15 and in the shifted-v2 manifest 0/15 ([log](artifacts/fixture-v3-recapture/store-verify.log)). The two failure controls were re-run on the recapture host: the digest join is 0/15 against the shifted-v2 manifest, and the audit's identity gate refuses the old v3 BUILDINFO (`BUILDINFO effect_tap records no compiler`) while accepting the recapture's.

**Replay from the store.** `klt artifact get --all` restored the 15 entries into a fresh directory (15/15 re-hash to the manifest). With `SXT372_TAP_DIR` unset, the identity gate re-derived the live tap (`1.4.sxt372-effect-tap.c336bfe`, module `ef1bdfce…`) and the pinned interpreter ran two replays over the restored bundles:

- `capture_effect_tap.py --check` accepted the restored bundles with a fresh live A0: the dexie pilot, then all 15 rows ([pilot](artifacts/fixture-v3-recapture/replay/pilot-check-dexie.log), [all rows](artifacts/fixture-v3-recapture/replay/leg-e-preview-all-rows.log)). Exit 0 means the identity gate accepted the tap, A0 is repeatable and every instance at every settle validated.
- `audit_effect_settle_boundaries.py run --tap-bundles` ran every leg including D through the supported entry point for the three runners ([fx](artifacts/fixture-v3-recapture/replay/fx.json), [chorus](artifacts/fixture-v3-recapture/replay/chorus.json), [reverb2](artifacts/fixture-v3-recapture/replay/reverb2.json), [table](artifacts/fixture-v3-recapture/replay/audit-table.md)).

| Replay from the store | Coverage | Agreement |
|---|---:|---|
| Rows audited | 15/15 | runner NO_VERDICT 15/15 |
| Instances observed | 16/16 | `INPUT_DIFFERS` 16/16 |
| Observations validated (0, 2 and 375 blocks) | 48/48 | boundary UNRESOLVED 15/15 |
| NC-C | NOT_RUN 15/15 | no escalation, nothing routed to #12 |
| Wet-bus repeatability A0 | MEASURED 15/15 | repeatable on all buses 15/15 |
| Leg D diagnostic and its NC-D control | MEASURED 15/15 | NC-D PASS 12/15, FAIL 3/15 (see below); no boundary is decided by D |
| Carriers without a committed fixture | NOT_RUN 4/4 | outside the capture; not compared |

Coverage is the share of the capture's rows, instances and observations that ran; the last column is what the replay measured, and its agreement with the original records is given below. All 15 rows are NO_VERDICT (`INPUT_DIFFERS`): the boundary stays unidentifiable by this method and nothing here is a verdict, a fidelity or a support claim.

**Differences from the original.** The comparator hashes the same bytes it parses and checks each audit row against its capture’s bundle digest. Every field an agreement count reads must be recorded on each side, or the comparison stops and names it: both digests of each measured window, the four audit decision statuses, leg E status and reason, the pre-roll verdicts, escalation, invariance, baseline and the capture fields. The zero-block settle window records explicit nulls, and so does an escalation that routed nothing. [Comparison method](artifacts/fixture-v3-recapture/compare_with_original.py) · [Comparison record](artifacts/fixture-v3-recapture/vs-original.json)

- Neutrality hashes: equal to the original's on 15/15 rows, and four-way equal on each.
- Observation digests: every per-window input and output digest of all 48 observations equals the original's.
- Bundle files: 0/15 `bundle_sha256` values equal the original's. Each bundle embeds its tap commit, module SHA-256 and hostname, so equal digests were not expected.
- Verdicts: leg E per instance equal in status and reason on 16/16; boundary, A/B runner verdict (`runner_boundary_verdict`), leg-E runner verdict and NC-C equal on 15/15; comparator verdict by pre-roll equal on 15/15; A, A_early, B and A0 outcomes equal on 15/15; committed-baseline reproduction equal on 15/15; sidecar digests equal on 15/15.
- Coverage of the comparison: capture 15/15 rows and audit 15/15 rows (16 instances, 48 observations) were compared, every row present in all four record groups. Four replay rows have no runner and no bundle and are not compared: `melon`, `grant_me`, `harp` and `novuo` have no committed fixture and are NOT_RUN, as in the reconciliation.
- Not in the original, so not compared: the original was a focused rerun without leg D or its control. Through the supported entry point the replay measured D on 15/15 rows and its NC-D control (a mismatched pre-roll must FAIL the leaf's comparator) PASSes on 12 and FAILs on 3: `fm_bass_1` and both `alienappears` rows, where D cannot discriminate settle history. That is a limit of the diagnostic and leaves every boundary decision unchanged. The per-row NC-D status equals the committed shifted-v2 audit's on 15/15.
- Side findings reproduced, not moved: the committed PASS of both `alienappears` rows is again STALE (13 reproduced PASS, 2 STALE, committed verdict class PASS on 15/15) and `dexie` again differs on B. Both are the reconciliation's side finding for #318; neither is routed to #12.
- Build record: 10 of the 17 compared fields are equal (parent commit; generator, header, patch and submodule digests; module size; build type; CMake generator; sample rate; block size). The other 7 are `built`, `tap_commit`, `version_string`, `surgepy_sha256`, and `compiler`, `python_version` and `numpy_version`, which the original did not record.
- The `reverb2` record carries `source_tree_dirty: true`: this document, a tracked file, was edited while that runner replayed. No tracked file under `model/`, `tools/`, `oracle/` or `tests/` was modified, and all three records name the same source revision and audit tool blob.

No committed PASS moved and nothing is routed to #12. The contingent exposure recorded in the acceptance reconciliation is unchanged.

The first `--check` run after the build ended with a native backtrace (frames in `surgepy`, `libstdc++` and a `libc` thread start) and exited 0; only its last six lines were kept, and its verdict line was not. Four reruns and the store-fetched pilot printed the verdict alone, and the record above uses those and the all-rows run. The cause was not established.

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

### Replay prerequisites for the retained bundles

The [build log](artifacts/fixture-v3-recapture/tap-build.log) locates the tap checkout at `/home/ubuntu/.cache/issue-908-scratch/surge` on `loom-crew-1`. The [recapture manifest](../../manifests/artifacts/sxt-372-captures-fixture-v3-recapture.manifest.json) contains 15 observation JSONs. The registered private tap prebuilts cover `sxt028a-tap` and `sxt028c-tap`. There is no recorded restore source for this `sxt372-effect-tap` checkout and its built module.

Restoring this run requires the clean `sxt372-effect-tap` branch at the exact tap commit in [BUILDINFO](artifacts/fixture-v3-recapture/tap-build-identity.json), the pinned submodules and engine data, and the recorded build directory with its module and CMake cache. The writer probes the compiler and the pinned CPython/NumPy runtime. The A0 gate also compares hostname, machine and platform with the [capture record](artifacts/fixture-v3-recapture/capture-run.json) (`loom-crew-1`, `x86_64`, `Linux-7.0.0-1018-aws-x86_64-with-glibc2.39`). Building the patch again can produce a different tap commit and module digest.

The commands below apply on that host with the matching build and pinned interpreter available. The recorded pilot used the scratch build. A dexie pilot after restoring the build and bundles from retained inputs is **NOT_RUN**. To complete #908, retain the matching build and checkout in the approved private store, document their restoration in the recorded environment, and record that pilot with a fresh A0.

```sh
set -eu
scratch=/home/ubuntu/.cache/issue-908-scratch
runtime="$scratch/oracle-root/58914e59c608ed4384ba6002e44c3465c58b2e71"
export ORACLE_SURGE_DIR="$scratch/surge"
export ORACLE_BUILD_DIR_REL=build-py311-sxt372-effect-tap
export ORACLE_PYTHON="$runtime/venv/bin/python"
export LD_LIBRARY_PATH="$runtime/cpython-3.11.16/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
MANIFEST=manifests/artifacts/sxt-372-captures-fixture-v3-recapture.manifest.json
FETCHED=$(mktemp -d)
FRESH_AUDIT=$(mktemp -d)
unset SXT372_TAP_DIR
cmp reports/SXT-372/artifacts/fixture-v3-recapture/tap-build-identity.json \
    "$ORACLE_SURGE_DIR/BUILDINFO.json"
"$ORACLE_PYTHON" oracle/sxt372-effect-tap/build_identity.py \
    --engine-dir "$ORACLE_SURGE_DIR" --python "$ORACLE_PYTHON" --check
klt artifact verify "$MANIFEST"
klt artifact get --all -o "$FETCHED" "$MANIFEST"
"$ORACLE_PYTHON" oracle/sxt372-effect-tap/capture_effect_tap.py \
    --out "$FETCHED" --check --carrier dexie__seq-notes-coverage-v1
for runner in run_fx_model.py run_chorus_model.py run_reverb2_model.py; do
    "$ORACLE_PYTHON" tools/audit_effect_settle_boundaries.py run \
        --runner "$runner" --tap-bundles "$FETCHED" --out "$FRESH_AUDIT"
done
"$ORACLE_PYTHON" tools/audit_effect_settle_boundaries.py table --out "$FRESH_AUDIT"
python3 reports/SXT-372/artifacts/fixture-v3-recapture/compare_with_original.py \
    --recapture-replay "$FRESH_AUDIT/fx.json" "$FRESH_AUDIT/chorus.json" \
        "$FRESH_AUDIT/reverb2.json" --out "$FRESH_AUDIT/vs-original.json"
```
