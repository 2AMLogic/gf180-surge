# Work Log Archive — 2026-10

Sections moved byte-for-byte from [WORK_LOG.md](../WORK_LOG.md) by `loom-daemon work-docs archive`.

### 2026-10-27

- **PR #541**: feat: attest T1 item 10 repo hygiene with klt signoff --attest and bump klt pin
- **Issue #539** (closed): T1 item 10 (repo hygiene): hygiene inventory over README, license and CI, attested with klt signoff --attest 10
- **PR #540**: feat: add partial gf180mcu synthesis record for T1 item 1

### 2026-10-23

- **PR #515**: fix(rtl): promote rf_send34_core cfg and block inputs to ports
- **Issue #479** (closed): RTL: rf_send34_core has 19 non-port signals read but undriven in standalone elaboration (Verilator UNDRIVEN)
- **PR #533**: feat: fail-closed evidence writer and manifest checker for the artifact store
- **Issue #532** (closed): Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)

### 2026-10-22

- **PR #530**: test: pin NC-B RTL mip-mutant control to the -hi-v1 fixture and correct its evidence
- **Issue #529** (closed): wavetable RTL negative control --mutant (WAVETABLE_MUTANT_MIP) does not fail on seq-wt-base-v1 / seq-wt-pitch-extremes-v1
- **PR #519**: fix(rtl): load wavetable_core sinc ROM through a write port
- **Issue #471** (closed): RTL: wavetable_core has 2 non-port signals read but undriven in standalone elaboration (Verilator UNDRIVEN)
- **PR #516**: refactor(rtl): make rf_bins12_core config and block inputs module ports
- **Issue #476** (closed): RTL: rf_bins12_core has 11 non-port signals read but undriven in standalone elaboration (Verilator UNDRIVEN)
- **PR #518**: refactor(rtl): expose reverb1_core coefficient plane and block inputs as ports
- **Issue #472** (closed): RTL: reverb1_core has 17 non-port signals read but undriven in standalone elaboration (Verilator UNDRIVEN)
- **PR #512**: fix(rtl): drive rf_global34_core config and block inputs through ports
- **Issue #478** (closed): RTL: rf_global34_core has 11 non-port signals read but undriven in standalone elaboration (Verilator UNDRIVEN)

### 2026-10-21

- **PR #525**: fix: default Surge oracle paths to repo-local oracle/build/surge
- **PR #523**: fix(rtl): remove initial drive of logical4_core block_done and its MULTIDRIVEN waiver
- **PR #522**: fix(rtl-lint): refresh waivers and keep latch control live without a LATCH waiver
- **PR #521**: Bump Repo Skills 0.24.3 -> 0.24.7
- **PR #513**: fix(rtl): make rf_global2_core config and block inputs real ports
- **PR #511**: fix(rtl): promote galactic_core coefficient and block inputs to ports
- **Issue #524** (closed): Remove hard-coded user-home paths: build or resolve the Surge XT oracle engine in-repo
- **Issue #520** (closed): rtl-lint: negative controls report CONTROL-BROKEN (baseline did not PASS) on main since #437
- **Issue #477** (closed): RTL: rf_global2_core has 9 non-port signals read but undriven in standalone elaboration (Verilator UNDRIVEN)
- **Issue #474** (closed): RTL: galactic_core has 11 non-port signals read but undriven in standalone elaboration (Verilator UNDRIVEN)
- **Issue #470** (closed): RTL: logical4_core `block_done` driven from both an initial block and always_ff (Verilator MULTIDRIVEN, logical4_core.sv:226)

### 2026-10-20

- **PR #499**: ci: gate committed klt signoff T1 verdict with byte-compare workflow
- **Issue #498** (closed): T1: commit a klt signoff block manifest and gate its verdict in CI
- **PR #437**: Add static Verilator RTL lint gate and RTL classification manifest (#434)
- **Issue #434** (closed): Add static RTL lint gate (Verilator) and classify product vs sim-only/mutant RTL
- **PR #508**: docs(sxt-023): Delay reference contract and substitute-build qualification report
- **Issue #507** (closed): Define and qualify the canonical Delay reference contract (#16 / #12)

### 2026-10-18

- **PR #503**: SXT-028j: run oracle legs on prebuilt oracle, confirm declared contracts, record carriers REFUSED

### 2026-10-17

- **PR #414**: CI hardening: job timeouts, PR-only concurrency cancel, SHA-pinned actions
- **Issue #410** (closed): CI hardening: job timeouts, PR-run concurrency cancel, and SHA-pinned actions

### 2026-10-16

- **PR #480**: fix(rtl): assign dp_tmp by default in reverb1_core request block
- **Issue #469** (closed): RTL: reverb1_core infers a latch for dp_tmp (Verilator LATCH, reverb1_core.sv:130)
- **PR #491**: test(SXT-043): record native fixture-revision-2 results for Digibass
- **Issue #329** (closed): SXT-043 fixture: clear osc-1 p[] modulation routings before Sine override so Digibass reference is valid (follow-up to #311)
- **PR #487**: docs(evidence): record NC-2 artifacts as not reproducible (#484)
- **PR #482**: Bump Repo Skills 0.19.5 -> 0.24.3
- **Issue #484** (closed): SXT-034: record NC-2 spectral_corr artifacts as not reproducible (missing mutant input)
- **PR #431**: Add GPL-boundary register and register cross-check (#370)
- **PR #481**: fix(rtl): promote logical4 cfg/in_l/in_r to core ports
- **Issue #370** (closed): GPL-boundary register: list every GPL-derived constant table with its source and provenance

### 2026-10-13

- **PR #368**: LP24 full-engine observation tap, external host route (#307)
- **PR #397**: SXT-020: reject contradictory/unsupported patch-image versions (#391)
- **PR #467**: SXT-028g: Phaser same-shape carrier drift screen (live run NOT_RUN) (#426)
- **PR #442**: Refuse non-finite float audio in wet comparator (#439)
- **PR #422**: SXT-028: re-run effect RTL-vs-model comparators against committed rtl-exactness verdicts
- **PR #441**: ablation_delta: validate WAV pair before BIT-IDENTICAL shortcut (#438)
- **PR #403**: fix(#401): honest package.json test/check/lint scripts
- **PR #466**: SXT-028h: screen same-shape drift-zero rf-bins12 carriers
- **PR #465**: SXT-028d: screen same-shape drift-zero rf-global2 carriers (#425)
- **Issue #391** (closed): SXT-020: reject contradictory binary and JSON patch-image versions
- **Issue #439** (closed): SXT-023: refuse non-finite wet audio and emit strict comparison JSON
- **Issue #416** (closed): Triage RTL-vs-model comparators with no CI execution and re-run the effect comparators against their committed rtl-exactness verdicts
- **Issue #438** (closed): SXT-014: validate live WAV identity and 48 kHz format before ablation diagnostics
- **Issue #401** (closed): package.json test/check:ci/check:all scripts exit 0 with no checks run (NOT_RUN reads as PASS)
- **Issue #424** (closed): SXT-028h: screen same-shape drift-zero rf-bins12 carriers
- **Issue #425** (closed): SXT-028d: screen same-shape drift-zero rf-global2 carriers

### 2026-10-12

- **PR #464**: fix: gate slow-controls JUnit on full (classname, name) identity
- **PR #461**: fix(tools): report-status audit fails on unreadable JSON, refuses empty coverage (#460)
- **PR #427**: SXT-023: state Delay ext-mem traffic on one basis (#367)
- **PR #458**: SXT-024: require decay-sweep coverage before successful comparison exit (#456)
- **PR #459**: SXT-331 prerequisite: reusable shape-preserving carrier drift screen (#423)
- **PR #453**: Reject shortened voice checkpoint records before RTL exactness PASS
- **PR #457**: Reject duplicate and unowned LFO checkpoint keys before RTL exactness PASS
- **Issue #463** (closed): Slow-controls JUnit gate: reject duplicate and wrong-class required testcases
- **Issue #460** (closed): Report vocabulary audit: fail on unreadable JSON and refuse empty input coverage
- **Issue #462** (closed): Champion: Merge-Risk Hold Digest
- **Issue #367** (closed): SXT-023: correct Delay ext-mem traffic basis (EVIDENCE.md A6, ext_mem_if.md) and frames_rendered 8550 vs 8790 blocks
- **Issue #456** (closed): SXT-024: require decay-sweep coverage before successful comparison exit
- **Issue #423** (closed): SXT-331 prerequisite: reusable shape-preserving carrier drift screen
- **Issue #451** (closed): Reject shortened voice checkpoint records before RTL exactness PASS
- **Issue #455** (closed): Reject duplicate and unowned LFO checkpoint keys before RTL exactness PASS

### 2026-10-11

- **PR #454**: SXT-023: refuse invalid comparison windows and empty exactness coverage
- **PR #450**: feat: gate SXT-013 acceptance ratings on recorded audition (#447)
- **PR #449**: Declare velocity live-control simulator dependency and report missing tools
- **PR #448**: Pin CI numpy/pytest via requirements-ci.txt (#354)
- **PR #443**: docs: classify every committed NumPy version stamp for the #354 CI pin decision
- **PR #440**: Reject ambient and cached surgepy bindings before reference rendering
- **PR #435**: Add review packets for the 15 pending decision records (#371)
- **Issue #452** (closed): SXT-023: refuse invalid comparison windows and empty exactness coverage
- **Issue #447** (closed): SXT-013: gate acceptance ratings on recorded audition after playback failures
- **Issue #400** (closed): Declare velocity live-control simulator dependency and report missing tools
- **Issue #430** (closed): tests/test_report_status_tokens.py: 4 failures on main (unlisted status tokens in reports/)
- **Issue #411** (closed): main: tests/test_report_status_tokens.py fails on sxt-013 listening-cache sample report tokens
- **Issue #354** (closed): Pin Python test dependencies (numpy/pytest) so CI numerics are reproducible
- **Issue #373** (closed): Classify the four NumPy versions stamped in committed evidence records (live vs historical) before #354 pins CI
- **Issue #436** (closed): Reject ambient and cached surgepy bindings before reference rendering
- **Issue #371** (closed): Prepare review packets for the 15 pending decision records ahead of the two-key ceremony

### 2026-10-10

- **PR #421**: SXT-025: run integrated wet-path negative controls through the live registry
- **PR #433**: SXT-029: require evidence-backed readiness for every coverage leaf (#432)
- **PR #429**: Census bookkeeping: reconcile every CSV preset identity with the manifest
- **PR #420**: SXT-029: refuse coverage control overrides at the publication destination
- **PR #417**: CI: slow-controls workflow runs NC_LIVE_SLOW negative controls (#415)
- **Issue #419** (closed): SXT-025: execute integrated wet-path negative controls through the live registry
- **Issue #432** (closed): SXT-029: require evidence-backed readiness for every coverage leaf
- **Issue #428** (closed): Census bookkeeping: reconcile every CSV preset identity with the manifest
- **Issue #418** (closed): SXT-029: refuse coverage control overrides at the publication destination
- **Issue #415** (closed): CI: run the NC_LIVE_SLOW negative controls (Chorus, Reverb, velocity, budget no-op) on a schedule so they stop being permanently NOT_RUN

### 2026-10-09

- **PR #412**: Use oc.sha256_file instead of local copies in 8 reference scripts
- **PR #413**: DAG check: waivers for PASS nodes with non-PASS prerequisites (#409)
- **PR #407**: SXT-028f: reject unknown/empty reference-control selections (#405)
- **Issue #375** (closed): Auditor Capability Request: refresh origin/main when SSH host verification fails
- **Issue #272** (closed): Remove duplicated sha256_file(path) reimplementation: 7 copies already have a canonical oracle_common.sha256_file
- **Issue #409** (closed): DAG check: PASS nodes with BLOCKED prerequisites need an explicit waiver (7 today)
- **Issue #405** (closed): SXT-028f: reject unknown and empty standalone reference-control selections
- **PR #406**: SXT-013: bind listening-cache audio to preset and render identities
- **PR #399**: feat(#392): verify allocation offsets, overlap and slot ownership
- **PR #398**: test: enumerate profile_budget and reverb2 reference controls (#387)
- **PR #396**: SXT-023: Delay matches pinned-engine fixtures within budgets (d(t) probe + model revision)
- **PR #395**: SXT-029: require preset-scoped complete-wet integration evidence before supported (#384)
- **PR #394**: Deduplicate stereo WAV reader and channel metrics in Chorus comparator (#376)
- **PR #393**: Audit committed report verdict tokens against the six-status vocabulary (#365)
- **PR #389**: Publish current NOT_RUN refusal verdicts for shared RTL comparison input errors
- **PR #388**: test: AGENTS.md/CLAUDE.md parity outside marker blocks (#364)
- **PR #386**: SXT-028e-sse: arm64 macOS reference-leg attempt (control FAIL, rest NOT_RUN) (#317)
- **PR #385**: Reject stale trace outputs in shared RTL simulator runs (#360)
- **PR #383**: SXT-028e-sse: FuzzTable<1> libc++ observation on alternate arm64 host - MISMATCH at default flags; pinned-host leg NOT_RUN (#135)
- **PR #380**: docs(policy): option A for source-nonrepeatable carriers + census spec (#310)
- **Issue #404** (closed): SXT-013: bind listening-cache audio to preset and render identities
- **Issue #392** (closed): SXT-020: verify allocation intervals cannot alias per-instance effect state
- **Issue #387** (closed): Extend the negative-control enumerator to cover profile_budget_controls.py and reverb2_reference_controls.py (outside the *_negative_controls.py glob)
- **Issue #384** (closed): SXT-029: require preset-scoped complete-wet integration evidence before supported
- **Issue #376** (closed): Deduplicate stereo WAV reader and channel metrics in wet effect comparators
- **Issue #365** (closed): Audit committed report verdict tokens against the six-status vocabulary (REFUSED/VERIFIED/OK undeclared)
- **Issue #364** (closed): Enforce AGENTS.md/CLAUDE.md parity outside Loom marker blocks with a test
- **Issue #361** (closed): Write current refusal verdicts for shared RTL comparison input errors
- **Issue #360** (closed): Reject stale trace outputs in shared RTL simulator runs
- **Issue #265** (closed): Remove duplicated sha256(path) helper: 5 copies in tools/ instead of one shared module
- **Issue #261** (closed): Remove duplicated main()/revision_pin_ok() skeleton across rf_* RTL-model harnesses

### 2026-10-08

- **Issue #351** (closed): Auditor Capability Request: Python runtime for gf180-surge validation
- **PR #366**: docs(sxt-023): Delay word-length record; d(t) probe BLOCKED (no oracle) -- Part of #16
- **PR #362**: test: enumerate tools/*_negative_controls.py so no control goes unrun
- **Issue #355** (closed): Add a test that enumerates tools/*_negative_controls.py so no control goes unrun (14 of 25 unreferenced)
- **PR #363**: ci: require an explicit simulator-case inventory in the rtl-sim gate (#356)
- **Issue #356** (closed): Require an explicit simulator-case inventory in the RTL CI report gate
- **PR #358**: SXT-029: reconcile voice-scope ledger with landed SXT-026a evidence
- **Issue #353** (closed): SXT-029: reconcile the voice-scope coverage ledger with landed SXT-026a evidence
- **PR #357**: docs: README Status points to generated DAG (#346)
- **PR #350**: ci: widen python-compile gate to all repository python
- **PR #349**: CI: add rtl-sim job with Icarus Verilog and simulator-skip gate
- **Issue #347** (closed): CI python-compile gate covers only tools and census; compiler, probes, fixtures, oracle, model, tests are uncompiled
- **Issue #346** (closed): README Status says Planning/only SXT-000 done while the generated board shows 14 PASS nodes
- **Issue #345** (closed): CI: iverilog-gated tests are silently skipped on the PR runner, so RTL-vs-model harness tests never run in CI

### 2026-10-07

- **PR #344**: audit(#318): live A/B/C settle-boundary measurements on the pinned oracle
- **PR #343**: Remove duplicate flat rtl/*.hex copies in reports/sxt-025
- **Issue #342** (closed): Remove duplicate flat rtl/*.hex copies in reports/sxt-025 (~15.5 MB)
- **PR #341**: SXT-028e-sse: live parity test for census static-screen mirror (#336)
- **PR #340**: docs(SXT-036): document O10, ten oracle-status controls
- **PR #339**: SXT-030: simulation-verified external-memory stall instrumentation (#316)
- **PR #338**: #318: cross-runner settle-boundary audit (A/B BLOCKED off-oracle; C measured; SXT-023 240-block pre-roll finding)
- **PR #337**: SXT-043 fixture revision 2: clear osc-1 p[] routes before the Sine type switch (#329)
- **Issue #336** (closed): SXT-028e-sse: live parity test between the census static-screen mirror and the oracle render_screens (#314 follow-up)
- **Issue #327** (closed): SXT-036 EVIDENCE.md says nine oracle-status controls; tool and artifact have ten (O10 undocumented)
- **Issue #316** (closed): SXT-030: Implement and simulation-verify the external-memory service/stall instrumentation (hardware-independent)

### 2026-10-05

- **PR #335**: SXT-028e-sse: per-slot corpus census; no admissible Distortion SSE carrier (#314)
- **PR #334**: docs(byte-frozen): fix registry count, SLFO cost caveat, ninth-entry note (#326)
- **Issue #326** (closed): byte-frozen registry: correct three bookkeeping defects introduced by PR #321's conflict resolution
- **Issue #314** (closed): SXT-028e-sse follow-up (F-028e-sse-8): find an admissible CORPUS carrier for the Distortion SSE branch, or establish that none exists

### 2026-10-04

- **PR #333**: test(SXT-028l): pin carrier/live-record agreement with mutation controls (#325)
- **Issue #325** (closed): SXT-028l: a non-oracle re-run of extract_rf_send34_inputs.py silently downgrades the seven carrier records' live-oracle blocks, and no test detects the contradiction

### 2026-10-03

- **PR #332**: feat(SXT-028l): restore a drift-0 same-class dual-instance render carrier; Strynth finding retained (#322)
- **Issue #322** (closed): SXT-028l: the same-class dual-instance carrier (Strynth.fxp) fails the engine-side drift determinism gate — restore render coverage for that shape or record a bounded gap

### 2026-10-02

- **PR #330**: docs(SXT-043): root cause of Digibass silent Sine reference render (#311)
- **PR #328**: chore: remove unused list_files and records_containing_word helpers
- **Issue #324** (closed): Remove two unused helper functions: list_files and records_containing_word
- **PR #323**: SXT-028l item 1a: run the live oracle extraction leg + the engine-side drift gate on linux-x86_64
- **PR #321**: SXT-041: freeze scene-LFO (slfo) scheduling, exact RTL control plane, live negative controls
- **PR #320**: SXT-028e-sse (#136): model-vs-pinned-engine reference leg, measured on the prebuilt oracle
- **PR #319**: refactor: share the report-assembly skeleton across 5 RTL-vs-model leaves
- **PR #315**: docs(SXT-030): FPGA board-selection record + capture/calibration procedure (hardware-independent)
- **PR #313**: Implement playmode submode pm_mono_st_fp voice leaf (SXT-043)
- **PR #312**: feat(SXT-028f): run the Reverb 2 class reference leg on the pinned oracle
- **Issue #311** (closed): Digibass.fxp renders silent in pinned oracle when osc1 forced to Sine (found while building SXT-043 / #77)
- **PR #309**: SXT-036: accept prebuilt oracle provisioning; run blob-verify-carriers
- **PR #306**: SXT-028l (#155): record pinned-source re-read of declared send-routing contracts; oracle legs NOT_RUN
- **Issue #303** (closed): Remove duplicated main() skeleton across 5 compare_*_rtl_model.py harnesses
- **PR #302**: ci: gate pull requests on per-commit provenance declaration
- **PR #301**: SXT-019: audit the set a clone carries — the commits a branch publishes (#25 increment 17)
- **Issue #300** (closed): SXT-019 follow-up: decide whether CI gates PR branches on per-commit provenance declaration (--commits)
- **PR #299**: oracle: install a prebuilt pinned Surge oracle per user (--prebuilt, #232)
- **PR #289**: SXT-019: correct increment 8's record (word-filter revert, control counts) and make the unwrap budget global
- **Issue #283** (closed): SXT-019: correct increment 8's evidence record (word-filter revert, control counts) and make the unwrap budget global
- **Issue #232** (closed): Prebuilt pinned Surge oracle for dispatch workers (fetch-and-build.sh --prebuilt, sha256-verified, per-user install)
- **Issue #136** (closed): SXT-028e-sse follow-up (F-028e-sse-1/3/4/5): oracle-host reference leg for the Distortion SSE quad-waveshaper branch
- **Issue #126** (closed): SXT-028f follow-up (F-028f-1): oracle-host reference leg for the Reverb 2 leaf
- **Issue #77** (closed): SXT-043: voice leaf — playmode submode: Mono (Single Trigger & Fingered Portamento)
- **Issue #75** (closed): SXT-041: voice leaf — modulation behavior: slfo
- **Issue #23** (closed): SXT-030: Select FPGA board and define capture/calibration procedure (hardware-independent)

### 2026-10-01

- **PR #298**: SXT-019: read a bookkeeping judgement's evidence from the bytes a commit publishes (#25 increment 16)
- **PR #297**: SXT-019: answer a carriage finding from the bytes a commit publishes — close the answer-set mask (#25 increment 15)
- **PR #296**: docs(#269): record the lint disposition for the eight self-stamping provenance scripts
- **PR #295**: chore(sxt-022): delete unimported rtl/voice/voice_pkg.sv
- **Issue #294** (closed): Remove unused rtl/voice/voice_pkg.sv: dead package, never imported
- **PR #293**: SXT-019: judge the bytes a commit publishes — close the staged-content mask (#25 increment 14)
- **PR #292**: SXT-019/#25: make a by-reference provenance row describe the reference it answers (R1-R4)
- **PR #291**: feat(sxt-019): read the FNAME of every member of a concatenated gzip
- **PR #290**: feat(sxt-019): disclose the git-index boundary in the provenance audit
- **PR #288**: SXT-019/#25: read the payload in a wide encoding — close the UTF-16/32 notice mask
- **PR #287**: Remove duplicated sh(cmd, cwd=None) helper in vel tools
- **Issue #286** (closed): SXT-019/#25: wrapper member names are read for only the FIRST member of a concatenated multi-member gzip
- **PR #285**: SXT-019/#25: judge the names inside the wrapper the last increment opened
- **Issue #284** (closed): Remove duplicated sh(cmd, cwd=None) helper: 3 copies, one already importable
- **PR #282**: SXT-019/#25: unwrap the payload — close the wrapper and embedded-notice masks
- **Issue #281** (closed): Remove dead code: unused imports/locals in three historical-provenance scripts
- **PR #280**: docs: declare six superseded-basis artifacts frozen, with a live audit
- **Issue #279** (closed): SXT-019/#25: four residuals in the discovery-layer provenance rules (optional pinned_commit, environment-dependent symlink corroboration, gitlink under an exclusion, class not tied to rule)
- **PR #278**: SXT-019/#25: judge the entry, not just its bytes — close the discovery-layer mask
- **PR #276**: SXT-015/#247: currency check keeps reports/sxt-015/ byte-current
- **PR #275**: fix(sxt-019): a named exemption occurrence must match exactly once
- **PR #274**: Migrate or rename the six per-leaf native-unit spectral_corr copies
- **PR #273**: SXT-019: read the file before reading the line — close the decode-layer mask on the non-exemptible rule
- **PR #271**: Refresh pinned EVIDENCE prose and leaf-verification notes quoting pre-#110 spectral_corr values (re-pin)
- **Issue #269** (closed): Decide the disposition of the lint findings in the eight self-stamping provenance scripts
- **PR #268**: test: gate SXT-028a record freshness and register the byte-frozen sources
- **PR #267**: SXT-019/#25: close the same-line holder-list mask on the license tripwire
- **PR #266**: SXT-019/#25: eight more masks off the non-exemptible license tripwire
- **Issue #260** (closed): provenance audit: an occurrences-scoped exemption also passes a foreign quote with identical wording; EVIDENCE count off by one
- **Issue #254** (closed): Make the byte-frozen source files machine-discoverable, and add the missing SXT-028a revision-freshness test
- **Issue #247** (closed): No currency check keeps reports/sxt-015/ fresh: two known-stale deltas rode into the #239 re-export undetected
- **Issue #246** (closed): Three committed image snapshots record the superseded SXT-015 accounting basis after the #239 shape decision
- **Issue #241** (closed): Remove 8 unused functions across tools/ and model/: zero in-repo references
- **Issue #165** (closed): Migrate or rename remaining per-leaf native-unit spectral_corr copies (aw-49, distortion/reverb2 NCs, L2 filter legs) after #110
- **Issue #164** (closed): Refresh pinned EVIDENCE prose and leaf-verification notes quoting pre-#110 spectral_corr values (re-pin)

