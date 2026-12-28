# SXT-372 acceptance reconciliation of the #444 retained artifacts

This record reconciles the artifacts that [#444](https://github.com/2AMLogic/gf180-surge/issues/444)
retained for the effect-input settle audit against the acceptance criteria of
[#372](https://github.com/2AMLogic/gf180-surge/issues/372). It establishes
which criteria the retained evidence satisfies, which remain open, and why.
It makes no boundary, preset-fidelity, musical-quality, RTL-agreement or
hardware claim. It re-measures nothing on the engine: every number below is
read from the committed records or re-derived from committed bytes.

Reconciled revision: `origin/main` at `d86a65581cfde11b84eb6dd40b6e3524f4985c73`
(PR [#902](https://github.com/2AMLogic/gf180-surge/pull/902), the #444 close).
The capture and audit summaries were produced by the tool revision `9f682f6f`
and were not regenerated. Reconciled on 2026-12-28 on host `host-92a9aa64`
(Linux x86_64), which is not the capture host.

## Cross-record consistency

Status: **PASS** for internal consistency of the committed summaries. This
says the records agree with each other and with committed bytes. It does not
replay the raw observations.

| Check | Result |
|---|---:|
| `audit.json` records the sha256 of `capture-run.json` and `tap-build-identity.json`; both re-derived | 2/2 |
| Per-row leg-E bundle sha256 equals the capture record's bundle sha256 | 15/15 |
| Per-row fixture sidecar sha256 equals the capture record's, and re-derives from the committed fixture bytes | 15/15 |
| Tap-on, tap-off, patched-off and unpatched hashes equal on each row and equal the audit's neutrality hash | 15/15 |
| One neutrality environment on all rows (`c5e7cd5eaa53`, x86_64, CPython 3.11.16, NumPy 1.26.4) | 1 |
| A0 wet-bus repeatability on all buses, all rows | 15/15 |
| Raw bundle bytes summed over the capture record (103,149,404) equal the published total | equal |
| Tap build: one clean commit `fb8b20e77518` on parent `58914e59c608`, tree clean, 48 kHz, block 32; patch sha256 `7ebe0f251cb73e93c4ef6a9de7317e47d1225527d0933962f9d541ff1cfc2ec6` equal in capture record and audit; generator sha256 re-derives from the committed `oracle/sxt372-effect-tap/apply_tap_patch.py` | equal |
| v3 bundle hashes are disjoint from the v2 (shifted) manifest hashes | 15 vs 15, 0 shared |

The committed tap `BUILDINFO` carries no compiler or NumPy field. It predates
those fields, so the live identity gate and `--check` refuse it, as
[EVIDENCE.md](EVIDENCE.md) states.

## Per-row verdict and measurement coverage

Boundary status and coverage are reported separately. Leg E is the
DR-0022 inference on the effect input. "C mono" is the model-vs-engine
comparator at pre-roll 0 then 375 (rms dBFS / max abs LSB); both pre-roll
sets are retained in [audit.json](artifacts/fixture-v3/audit.json).

| Leaf | Carrier / sequence | Pre-roll | Instances | Observations | Neutrality | A0 | B | Leg E | Instance verdicts | Boundary | C mono at 0 ; at 375 | C comparator by pre-roll | Committed PASS on capture host | NC-C | Routed to #12 |
|---|---|---:|---:|---:|---|---|---|---|---|---|---|---|---|---|---|
| SXT-023 Delay | `dexie` / `seq-notes-coverage-v1` | 375 | 1 | 3 | PASS | PASS | DIFFERS | NO_VERDICT | slot 0: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -49.12 / 44777.8 ; -130.29 / 11.1 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-023 Delay | `metallic` / `seq-notes-coverage-v1` | 375 | 2 | 6 | PASS | PASS | identical | NO_VERDICT | slots 0, 4: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -33.49 / 203756.3 ; -108.98 / 182.4 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-023 EQ | `fm_bass_1` / `seq-notes-coverage-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 0: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -72.15 / 14262.7 ; -120.04 / 7.8 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-028c Chorus | `alienappears` / `seq-notes-coverage-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 7: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -94.44 / 530.4 ; -94.59 / 530.4 | 0: PASS; 375: PASS | STALE | NOT_RUN | none |
| SXT-028c Chorus | `alienappears` / `seq-poly-8-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 7: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -79.23 / 1241.6 ; -79.65 / 1230.1 | 0: PASS; 375: PASS | STALE | NOT_RUN | none |
| SXT-028c Chorus | `fmcombo` / `seq-notes-coverage-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 1: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -15.50 / 1051694.1 ; -98.42 / 274.9 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-028c Chorus | `fmcombo` / `seq-poly-8-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 1: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -19.91 / 573764.0 ; -106.01 / 114.4 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-028c Chorus | `fmtwang2` / `seq-notes-coverage-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 0: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -26.39 / 346572.9 ; -101.42 / 186.4 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-028c Chorus | `fmtwang2` / `seq-poly-8-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 0: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -13.45 / 1479919.5 ; -99.58 / 177.2 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-028f Reverb 2 | `moire1` / `seq-notes-coverage-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 7: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -55.17 / 11736.8 ; -130.34 / 1.7 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-028f Reverb 2 | `moire1` / `seq-poly-8-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 7: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -45.07 / 33029.1 ; -129.23 / 2.6 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-028f Reverb 2 | `mystical` / `seq-notes-coverage-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 7: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -50.79 / 16373.8 ; -126.42 / 2.9 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-028f Reverb 2 | `mystical` / `seq-poly-8-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 7: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -51.26 / 17321.5 ; -126.81 / 4.0 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-028f Reverb 2 | `tacobell` / `seq-notes-coverage-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 6: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -51.99 / 20923.3 ; -118.66 / 9.0 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |
| SXT-028f Reverb 2 | `tacobell` / `seq-poly-8-v1` | 375 | 1 | 3 | PASS | PASS | identical | NO_VERDICT | slot 6: NO_VERDICT INPUT_DIFFERS | UNRESOLVED | -47.20 / 43532.1 ; -114.32 / 22.0 | 0: FAIL; 375: PASS | PASS (reproduced) | NOT_RUN | none |

Coverage: 15/15 rows, 16/16 instances, 48/48 scheduled observations (0, 2 and
375 silent blocks). Boundary status: 15/15 **NO_VERDICT**. On every instance
the effect input in the audio window differs between 0 and 375 silent blocks,
so the synth confound survives and DR-0022 withholds the boundary. B (native
load vs save-and-reload) is byte-identical on 14 rows and differs on `dexie`.
Wet-bus invariance A (375 vs 3750) differs on 14 rows and is byte-identical on
`fm_bass_1`; A_early (2 vs 375) differs on all 15 rows.

All 15 rows have different model WAV hashes at pre-roll 0 and 375
(`C_model_boundary_vs_engine.model_output_preroll_sensitive` is true).
The comparator verdict changes on 13 rows (0: FAIL, 375: PASS). Both
`alienappears` sequences have different model WAV hashes yet both candidates
pass the comparator. The [capture record](artifacts/fixture-v3/capture-run.json)
also records different slot-7 audio-window `input_sha256` values at 0 and
375 for both sequences. The measured input difference leaves their effect
boundaries unresolved (`INPUT_DIFFERS`), and the comparator cannot
discriminate between the two candidate boundaries.

Joining the fixture-v3 audit and `artifacts/shifted-v2/audit/{chorus,fx,reverb2}.json`
by carrier, sequence and pre-roll (0 and 375), 14/15 rows agree on both
`metrics.channels.mono.rms_diff_dbfs` and `max_abs_diff_lsb` at the table's
precision (two decimal places in dBFS, one decimal place in LSB) at both
pre-rolls. Only 12/15 agree exactly on those two unrounded metrics at both
pre-rolls. The exact differences occur on both `alienappears` sequences
and `fm_bass_1`. For example, `alienappears` / notes at pre-roll 0 has a
mono RMS of -94.44379355633502 dBFS in v2 and -94.44386661146254 dBFS in v3.
The sole rounded mismatch is `alienappears` / poly-8 at pre-roll 0, differing
by 0.5 LSB in displayed max-abs (1241.6 here, 1242.1 there). Both
`alienappears` rows have STALE committed PASSes on the capture host.

## Acceptance reconciliation

Statuses use the six-token vocabulary. "Open" means the criterion is not met
and stays open under the existing rules; it is not a completion.

| #372 criterion | Status | Finding |
|---|---|---|
| Tap or method documented, with a neutrality check showing the tap does not change the output | PASS | DR-0022 and EVIDENCE.md document the method, build identity and inference rule. Four-way neutrality holds on 15/15 rows. Recorded on the capture host. |
| Invariance A measured with the input-only method; each #318 table row moves to a verdict or to NOT_RUN with a stated reason | **Open: NO_VERDICT** | Applied to 15/15 rows. All 15 are NO_VERDICT (`INPUT_DIFFERS`), not a verdict and not NOT_RUN: the measurement ran and the method cannot resolve the boundary. |
| Each leaf whose numbers depend on the boundary gets an NC-C-shape negative control (the wrong boundary must FAIL) | **Open: NOT_RUN** | 15/15 NOT_RUN: all 15 rows have pre-roll-sensitive model output. No boundary resolved, so no wrong boundary is designated. The comparator verdict changes on 13/15. Both candidates pass on the other two. |
| Any committed PASS that moves is routed to #12 with both numbers | NOT_RUN (nothing to route) | Zero committed PASSes moved under a RESOLVED leg-E verdict. See "#12 routing". |
| Live verification establishes the paired method and both neutrality comparisons; missing inputs give NOT_RUN or BLOCKED | PASS (recorded) / BLOCKED (independent replay) | Tap-on vs tap-off and patched-off vs unpatched are bit-identical on 15/15 rows in one environment from the same public pin. The raw v3 bundles are not published, and this host holds neither them nor the tap build, so the observation could not be replayed here. |
| Apply the method to every listed row; report boundary status and coverage separately; ambiguity gives NO_VERDICT and a bounded finding | PASS | 15/15 rows applied; boundary status and coverage reported separately above; the bounded finding is `INPUT_DIFFERS` on 16/16 instances. |
| Refuse missing/truncated/reordered taps, wrong slot/build/hash/sample rate, failed neutrality, nonrepeatable A0, incompatible metric definitions; a lower C error must not override | PASS (synthetic) | 249 regressions in `tests/test_effect_settle_boundaries.py` pass on this host. The shifted v2 capture (1, 3, 376 blocks) is a retained live refusal. No live refusal was re-run here. |
| Wrong-boundary NC-C executed for each independently resolved, boundary-sensitive row; insensitive rows need measured invariance and an explanation | **Open: NOT_RUN** | No row is independently resolved. Both `alienappears` rows have different model WAV hashes and measured differing slot-7 audio inputs at 0 and 375 (`INPUT_DIFFERS`). Their boundary remains NO_VERDICT. Both candidates pass the comparator, so the wrong-boundary control cannot discriminate between them. NC-C execution remains NOT_RUN. A claimed discriminating control would remain NO_VERDICT. |
| Retain both old/new numbers for any moved PASS; route to #12 before corrective publication; preserve #318's rule and all budgets | PASS | No committed number was overwritten. The historical #318 table and the shifted-v2 record are preserved; new records live in `artifacts/fixture-v3/`. No budget changed. |

## Bounded gaps kept open

1. **No boundary verdict.** The input-only tap cannot resolve the boundary on
   these 15 rows: the synth output feeding each effect differs at 0 and 375
   silent blocks. DR-0022 forbids altering the native signal path to force
   equal inputs. A controlled replay would be a separately identified
   diagnostic with its own equivalence check to the native path. Whether to
   author that method is a decision for #318 and #12, not taken here.
2. **No wrong-boundary NC-C.** 15 NOT_RUN for the reason above.
3. **Raw v3 bundles BLOCKED.** 103,149,404 bytes in 15 files are retained in
   private worker scratch and were never published: the writer refused an
   unset artifact broker on the capture host, and the configured broker on the
   later host does not hold the bytes. There is no v3 store manifest.
4. **Replay under the tightened gates NOT_RUN.** The records predate the
   tightened replay acceptance and the `BUILDINFO` compiler/runtime fields. A
   replay needs the original bytes on the capture build, or a new identified
   capture.
5. **Side findings for #318, independent of the boundary.** The committed
   PASS of both `alienappears` rows is STALE on the capture host: the
   production leg did not reproduce the committed model render there. `dexie`
   differs on B (construction vs reload). Neither is a boundary-induced move
   and neither is routed to #12.
6. **Unavailable carriers stay NOT_RUN.** `melon`, `grant_me`, `harp` and
   `novuo` remain unavailable-carrier rows with their recorded reasons. #372
   does not resolve them.

## #12 routing

Zero committed PASSes moved, so nothing was routed to #12. The exposure is
contingent and recorded here so it is not lost: a resolved zero-block boundary
would move the committed PASSes of the 13 rows with pre-roll-dependent
comparator verdicts, because their comparator verdict at pre-roll 0 is FAIL.
A resolved 375-block boundary would retain their comparator PASSes. Neither
is resolved. Both C sets per row are retained above and in
`artifacts/fixture-v3/audit.json`, so a future resolution can quote old and new
numbers without re-measuring C.

## Handoff to #318

#318 owns the open verdict and NC-C rows. This record, DR-0022 and
EVIDENCE.md together are the evidence handed to it: the method and its
neutrality are established on the capture host, the application covered every
listed row, and the input-only method yields NO_VERDICT on all of them. The
historical #318 table in `reports/effect-settle-boundary-audit/audit-table.md`
is unchanged and remains the baseline; this record does not revise it.

## Verification of this change

Run on 2026-12-28 in an isolated worktree on `d86a6558` with throwaway
venvs inside the worktree (CI pins from `requirements-ci.txt`); no host-wide
tool was changed.

| Check | Result |
|---|---|
| `tests/test_effect_settle_boundaries.py` (CPython 3.12.3 and 3.11.17) | PASS, 249 passed |
| `tests/test_byte_frozen_sources.py` (CPython 3.12.3, the CI interpreter) | PASS, 37 passed |
| `tests/test_report_status_tokens.py` | PASS, 18 passed |
| `tools/audit_report_status_tokens.py` | PASS, vocabulary only; coverage 1064/1064 JSON reports parsed |
| `klt signoff --attest 10 … --check` with the pinned klayout-tools 0.8.0 | match, fresh pass |
| `klt signoff --attest 9 … --check` with the pinned klayout-tools 0.8.0 | match, fresh pass |
| Leg-E replay of the raw v3 bundles on this host | NOT_RUN: bundles and tap build are not on this host |
| Tap build and neutrality re-verification on this host | NOT_RUN: no tap oracle here; out of this reconciliation's scope |

Under CPython 3.11 the registry test reports 6 failures that trace to
`tools/slfo_negative_controls.py:317`, an f-string that only parses on
CPython 3.12+. That file is untouched by this change and is in the item-9
envelope. The host-wide `klt` (0.10.15) reports item 9 as drifted against the
committed envelope; the pinned 0.8.0 reports a match, and `signoff.yml` on
main at `d86a6558` is green. No envelope was re-attested.

This change adds this file and a pointer in EVIDENCE.md. It edits no source,
test, tool, fixture, manifest or attested file.

### Review correction verification (2026-12-28)

The retained JSON records were checked again using Python's standard library.
For each carrier and sequence, comparing the two leg-C `model_wav_sha256`
values and `metrics.verdict_class` values independently established 15/15
model-output changes and 13/15 comparator verdict changes. Comparing the
capture's `instances.<slot>.window_digests.{0,375}.audio.input_sha256`
values established differences for 16/16 instances. The two mono metrics
were compared at both pre-rolls against the shifted-v2 audit, using exact
numeric equality and then the table's displayed precision. The counts were
12/15 and 14/15 respectively. The full patch digest agreed across the
capture and all 15 audit neutrality records.

The report check compared all 15 table rows against the fixture-v3 metrics,
comparator verdicts, leg-E and NC-C statuses. It also checked the sensitivity
and precision statements and full patch digest. The reviewed report at
`a4ea594aa747ca5bac750c97530433b999fa9697` failed the digest, sensitivity
and agreement-qualification checks as expected. The corrected report passes.
Independent raw-bundle replay remains NOT_RUN.
