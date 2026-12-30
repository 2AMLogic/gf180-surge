# Work log

Recent merged pull requests and closed issues. Entries record forge events only; acceptance and claim limits remain in each committed evidence record. Initial history window: 2026-09-30 onward.

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)
- [2026-09](work_log/WORK_LOG_2026-09.md)

## Entries

### 2026-12-30

- **PR #934**: Bind open-pin provenance to the GDS used for extraction
- **PR #933**: Remove the unused Classic/Sine fixture patch helper
- **PR #932**: Measure effect settle boundaries with native-equivalent replay
- **PR #930**: SXT-028c: record re-render hash pairs on the rebuilt sxt028c-tap
- **PR #929**: Re-grade the six SXT-028a AW-49 compare records on the rebuilt tap oracle (#270)
- **PR #927**: docs(sxt-372): retain a restorable fixture-v3 capture and replay it from a fresh clone (#908)
- **PR #926**: Record the operator's ratification of the rebuilt tap oracles
- **PR #924**: Adopt the qualified ext_mem_instr route under klayout-tools 0.10.14
- **PR #923**: Share the rf_global2_core multiplier and record the bounded synthesis result
- **Issue #917** (closed): Bind open-pin provenance to the staged GDS and remove the second decompression
- **Issue #928** (closed): Remove the unused _with_patched helper from the Classic/Sine fixture equivalence tests
- **Issue #372** (closed): Settle-boundary audit: input-only effect tap so Delay/EQ, Chorus and Reverb 2 get a verdict (split from #318)
- **Issue #94** (closed): SXT-028c follow-up: pin the tap re-render hash pair for committed reference fixtures
- **Issue #270** (closed): Re-grade sxt-028a (oracle host) and SXT-028e-sse (glibc host) spectral_corr artifacts left pre-#110 by #165
- **Issue #908** (closed): SXT-372: retain and replay the fixture-v3 effect-tap capture bundles
- **Issue #305** (closed): Oracle infra gap: no reachable source/build for sxt028c-tap sibling commit (narrower than #232)
- **Issue #888** (closed): Ratify or reject the DR-0006 rebuilt tap-oracle amendment (blocks #270 item 1)
- **Issue #804** (closed): T1 item 4: close the ext_mem_instr LVS mismatch (four input pins the router left open) with a bounded P&R iteration
- **Issue #580** (closed): T1 item 1: pilot multiplier sharing on rf_global2_core and measure synthesis and cycle cost

### 2026-12-29

- **PR #925**: chore(loom): resync installed Loom to v0.20.203
- **PR #921**: SXT-012 (#382): two-window Lap Harp control and live Novuo run (bounded NO_VERDICT)
- **PR #916**: docs(sxt-372): recapture fixture-v3 effect-tap bundles and replay them from the store (#908)
- **Issue #382** (closed): SXT-012 follow-up (#310): one-factor voice-path diagnostic for the Novuo Reverb 2 carrier (ALL-OFF dry bus)
- **PR #919**: chore(loom): resync installed Loom to v0.20.200

### 2026-12-28

- **PR #918**: chore(loom): resync installed Loom to v0.20.199
- **PR #915**: Reuse the pinned klt launcher in physical-flow trials and extraction (#907)
- **PR #914**: Share the LVS request builder across group runs, trials and the tie-cell control (#911)
- **PR #913**: Record the live Novuo one-factor run: NO_VERDICT, Lap Harp control fired (#382)
- **PR #912**: chore(loom): resync installed Loom to v0.20.196
- **PR #909**: docs(sxt-372): reconcile #444 retained artifacts against the #372 acceptance (#372)
- **PR #910**: refactor: share original-carrier drift eligibility across the carrier screens
- **PR #904**: SXT-012 #382: correct Novuo scene drift and validate batch records
- **PR #902**: Apply #372 effect-input observation: effect-tap oracle recipe, live neutrality, leg E on Delay/EQ/Chorus/Reverb 2 rows, leg-E NC-C (#444)
- **PR #906**: refactor: reuse shared simulator diagnostic helpers in wavetable comparator
- **PR #901**: refactor: remove uncalled profile_budget.markdown_table and qmath.qround
- **PR #899**: tests: share the real subprocess substitution fixture across seven RTL harness modules (#897)
- **PR #880**: chore(loom): resync installed Loom to v0.20.192
- **PR #446**: SXT-012: one-factor Novuo dry-bus variation diagnostic coordinator (live run BLOCKED) (#382)
- **PR #445**: feat(audit): effect-input observation method + adapter (#372, part 1)
- **Issue #907** (closed): Reuse the pinned klt launcher in physical-flow trials and extraction
- **Issue #911** (closed): Share the LVS request builder across group runs, trials and the tie-cell control
- **Issue #905** (closed): Share original carrier drift eligibility reporting across the Phaser and RF Global 2 screens
- **Issue #444** (closed): Apply #372 effect-input observation: external tap build recipe, live neutrality, leg E on Delay/EQ/Chorus/Reverb 2 rows, NC-C
- **Issue #903** (closed): Reuse shared simulator diagnostic helpers in the wavetable comparator
- **Issue #900** (closed): Remove 2 unused functions: profile_budget.markdown_table and qmath.qround
- **Issue #897** (closed): Share the real subprocess substitution fixture across seven RTL harness test modules
- **PR #896**: test(byte-frozen): audit the Live pins count sentence against the registry (#887)
- **PR #895**: tests: kt/mw $readmemh-on-STDOUT controls now require the stdout-scan entry
- **Issue #887** (closed): Live-pins count sentence in docs/byte-frozen-sources.md is not audited against the registry
- **Issue #885** (closed): tests: kt/mw $readmemh-on-STDOUT controls pass without mechanism 2

### 2026-12-27

- **PR #894**: SXT-305 (#305): sxt028c-tap oracle reaches a fresh worker; transport refusals hold
- **PR #893**: docs(t1-physical): record reverb1_core LVS/ERC attempt 2 as NOT_RUN (#554)
- **PR #892**: Share the geometry probe launch between full routing trials and geometry reruns (#881)
- **PR #890**: test(reports): guard against re-duplication under reports/ (#889)
- **Issue #881** (closed): Share the geometry probe launch between full routing trials and geometry reruns
- **Issue #889** (closed): Guard against re-duplication under reports/ with a committed check (follow-up to #172)
- **PR #886**: chore(reports): dedup the 11 pinned report dirs via DEDUP-NOTES.md (#172)
- **PR #884**: Record reverb1_core through the gf180mcu physical flow on the batch fleet (#554)
- **PR #883**: SXT-565 (#565): rebuild the DR-0006/DR-0007 tap oracles, equivalence gate, private prebuilts
- **PR #882**: tests: fold five per-leaf RTL harness-reporting files onto one table battery
- **PR #873**: docs: refresh the roadmap to 2026-12-21
- **PR #843**: test(t1-item1): fail exit-0 netlists missing RTL input ports; record rf_ains34_core NO_VERDICT at 1800 s
- **Issue #694** (closed): rf_ains34_core has no input ports, so its exit-0 T1 item-1 netlist is a constant-folded shell
- **Issue #634** (closed): Remove the five copy-pasted per-leaf RTL harness-reporting test files: fold onto one table-parametrized battery
- **Issue #565** (closed): Rebuild the DR-0006 tap-patched oracle builds (sxt028a-tap, sxt028c-tap) from source with a recorded identity
- **Issue #172** (closed): Deduplicate byte-identical evidence artifacts in reports/ (~61 MiB redundant)

### 2026-12-21

- **PR #870**: chore(loom): resync installed Loom to v0.20.144

### 2026-12-12

- **Issue #107** (closed): Champion: Merge-Risk Hold Digest

### 2026-12-11

- **PR #867**: chore(loom): resync installed Loom to v0.20.112

### 2026-12-07

- **PR #865**: ci: parallelize pytest and rtl-sim jobs with pytest-xdist

### 2026-11-29

- **Issue #475** (closed): RTL: rf_ains34_core has 11 non-port signals read but undriven in standalone elaboration (Verilator UNDRIVEN)
- **PR #514**: fix(rtl): promote rf_ains34_core config and block I/O to ports
- **PR #838**: chore: resync installed Loom surfaces

### 2026-11-25

- **PR #835**: test(t1-physical): add live control for trial-vs-baseline netlist check
- **Issue #834** (closed): Add a live negative control for the trial-vs-baseline netlist equality check
- **PR #833**: test(t1-physical): bind trial LVS reference hash to the trial netlist
- **Issue #831** (closed): Bind each archived P&R trial's committed netlist to its LVS reference hash
- **PR #830**: Record the M5 strap-offset trial that reproduced the four baseline opens

### 2026-11-24

- **PR #828**: test: assert trial.py runs pin_geometry_probe.py under relative argv
- **Issue #827** (closed): Add a source-level regression control for relative probe argv in trial.py
- **PR #826**: fix: run trial geometry probe with cwd=trial dir and relative argv
- **Issue #815** (closed): Trial evidence records carry absolute agent-worktree paths (signoff/t1-physical/trials/)
- **PR #813**: Retain the bounded M4 routing trial with directly auditable OpenROAD logs
- **Issue #819** (closed): Run the SXT-019 provenance self-test once across its ten baseline output checks
- **PR #822**: test: share one baseline --negative-control run across ten SXT-019 consumers

### 2026-11-23

- **Issue #816** (closed): signoff/t1-physical README records klayout-tools#6986 as an open upstream gap; it closed COMPLETED on 2026-11-23
- **PR #817**: docs(t1-physical): record klayout-tools#6986 close in DRC --rerun evidence
- **PR #814**: refactor: remove never-instantiated fx_line_ext.sv, fix bench docs
- **Issue #635** (closed): Remove never-instantiated fx_line_ext.sv: the SXT-023 'external-memory model' is dead and has drifted from the inline arrays the bench uses
- **PR #806**: feat(signoff): check t1-physical antenna ERC under klt 0.9.2 (T1 item 11 ERC re-run)
- **Issue #803** (closed): T1 item 11: re-run ERC for the three routed groups under klt 0.9.2, which has the gf180mcu antenna table (0.8.0 pin reports not_checked)
- **Issue #802** (closed): T1 item 1: re-measure the six NO_VERDICT synthesis groups with the yosys-abc handshake wedge excluded (every log stops at the wedge's signature line; no in-run CPU reading exists)
- **PR #808**: signoff(t1-item1): measure the six NO_VERDICT groups computing in-run; guard regen.py against the yosys-abc wedge

### 2026-11-19

- **Issue #647** (closed): Publish duplicate-checkpoint input refusals in the velocity, play-mode, sine and control harnesses
- **PR #800**: fix(tools): publish duplicate-checkpoint input refusals in the sine and control harnesses
- **PR #797**: ci: retry the pinned Icarus install after apt failures
- **Issue #796** (closed): CI flake: pinned iverilog apt install fails on a mirror connection error, failing the simulator leg before any test runs
- **PR #795**: fix: derive dry tail-gate parity verdict from executed pairs
- **Issue #793** (closed): Derive dry parity from executed pairs in the tail-gate runner
- **Issue #167** (closed): Re-grade the 4 STALE SXT-034 spectral_corr artifacts on the oracle host under the #110 definition
- **Issue #645** (closed): Decide and land compare_pm_rtl_model.py on run_leaf_comparison: its model trace carries blocks[].slots, not the blocks[].voices the shared minimum requires
- **PR #789**: refactor(sxt-043): route the play-mode exactness harness through run_leaf_comparison
- **Issue #791** (closed): Remove unused imports left in compare_reverb2_reference.py by #786
- **PR #792**: refactor: remove unused chorus imports from the Reverb2 comparator
- **PR #790**: refactor: share the grading/report block between the Chorus and Reverb 2 comparators
- **Issue #787** (closed): Share the identical grading and report block in the Chorus and Reverb 2 comparators
- **PR #788**: fix: name the DEVNULL'd compile streams in _rtl_compile_common's quiet_compile fallback
- **Issue #785** (closed): _rtl_compile_common's compile-failure message names a stream DEVNULL'd by quiet_compile=True (3 of 6 adopted leaves)
- **PR #786**: fix(tools): drive the SXT-039 NC-C subtype-change refusal through the real runner
- **Issue #784** (closed): Remove the duplicate subtype-reset guard from the SXT-039 NC-C evidence tool
- **PR #652**: refactor(sxt-036): route the velocity exactness harness through run_leaf_comparison
- **Issue #631** (closed): Remove the private build_and_run/main copies in compare_vel_rtl_model.py and compare_pm_rtl_model.py: last two leaf harnesses off the shared run_leaf_comparison path

### 2026-11-18

- **PR #689**: refactor(tools): delegate the wavetable renderer's render loop to the shared harness
- **Issue #663** (closed): Remove the private render_bus copy in tools/render_wt_reference.py: it is the shared _render_reference_common.render_bus with a different constructor call
- **PR #708**: fix(model): coerce AW-49 input-boundary quantizer to double, restoring numpy-version-invariant stimulus
- **Issue #668** (closed): SXT-028a: AW-49 canonical stimulus quantization is numpy-major-version sensitive (NEP 50) — disposition needed
- **PR #777**: docs: append merged-tree re-derivation addendum to voice mutant evidence record
- **Issue #775** (closed): Append a dated merged-tree addendum to reports/voice-mutant-regeneration/EVIDENCE.md
- **PR #636**: fix(rtl): regenerate the two voice negative controls as single-line mutants
- **Issue #622** (closed): Regenerate the two drifted tb_voice.sv negative controls and re-derive the T1 item 9 attestation
- **PR #774**: ci: run required checks on merge_group and audit the queue's trial merges
- **Issue #772** (closed): Merge queue: add the merge_group trigger and adapt the PR-metadata gates

### 2026-11-17

- **PR #769**: docs(sxt-028): re-render NC-RNG-EXCLUSION gate-control transcript to post-#353 coverage counts
- **Issue #766** (closed): SXT-028-rng gate-control transcript counts drifted from a fresh render (coverage table evolved since #122)
- **PR #767**: docs(tools): describe the per-process scratch root in the coverage negative-controls header
- **Issue #760** (closed): Coverage negative-controls transcript header names a scratch root the runner no longer uses
- **PR #765**: fix(tools): per-run scratch root for rf_* negative controls
- **Issue #762** (closed): Four rf_* negative-control tools share a fixed host-global WORKDIR with deterministic artifact names: concurrent same-tool runs can tear each other's traces
- **PR #764**: ci: cap provenance-audit checkout step at 5 minutes (second stall, #763)
- **Issue #763** (closed): CI: a 15-minute actions/checkout stall burned the provenance-audit job's entire 15-minute budget (PR #752); second occurrence after #728
- **PR #752**: docs(signoff): record surgical-edit path for count-moving item 9 re-attests
- **Issue #750** (closed): klt signoff --attest 9 cannot regenerate the item 9 envelope after a count-moving inventory edit (cold_start audits the stale envelope it is replacing)
- **PR #698**: fix(fixtures): record the live rendering engine in reference sidecars (F-660-1)
- **Issue #671** (closed): Reference sidecars inherit engine identity from the extractor inputs, so it does not identify the rendering engine (F-660-1)
- **PR #761**: test(lpmoog): pin the comparator exit-2 coefficient-length boundary
- **Issue #753** (closed): compare_lpmoog_model.py's exit-2 refusal boundary is not pinned by any test, so it can regress to 1 silently
- **PR #759**: evidence: annotate open-pin corroboration with the measured tie-cell subset
- **Issue #747** (closed): Annotate the open-pin probe's pnr corroboration with the measured tie-cell decomposition
- **PR #756**: gitignore: ignore signoff re-derivation venvs
- **Issue #754** (closed): .gitignore has no venv rule, so the envelope-re-derivation venv a worktree needs is stageable by a stray git add -A
- **PR #755**: fix(tools): per-process scratch root for coverage negative controls
- **Issue #751** (closed): tools/coverage_negative_controls.py rmtree's a fixed /tmp scratch root, so two concurrent runs on one host fail each other
- **PR #748**: test(signoff): assert each committed envelope names the klayout-tools pin
- **Issue #743** (closed): item-10 envelope provenance records a local dev klt build, not the signoff pin, and no check notices
- **PR #703**: fix: refuse silent engine taps and honor the exit-2 refusal contract
- **Issue #681** (closed): compare_lp12_model.py: a present-but-silent engine tap still grades the engine stability leg BOUNDED (and refusals exit 1, not the documented 2)
- **PR #746**: evidence(t1-physical): commit the open-pin extraction probe records and re-bind them in the flow test
- **Issue #679** (closed): Commit a reproducible probe for the four open input pins behind the ext_mem_instr LVS mismatch
- **PR #744**: docs(sxt-024): annotate rtl-exactness digest provenance; refresh DAG evidence hash
- **PR #741**: chore(loom): resync installed Loom to v0.19.1306
- **PR #740**: test(ci-policy): scan *.yaml workflows, accept subpath pins, exempt reusable-call jobs
- **PR #739**: ci: correct the rtl-lint cache-miss figures in the timeout comments
- **PR #738**: docs(sxt-024): measure the iverilog-pin vs 13.0 exactness question; land the environment refutation record (#720)
- **Issue #737** (closed): SXT-024 rtl-exactness.json: annotate digest values with their generation environment; record pinned-env digests (follow-up to #720)
- **Issue #736** (closed): Correct the rtl-lint cache-miss timing figures committed in ci.yml (re-derived during PR #733 review)
- **Issue #735** (closed): Widen workflow policy glob to *.yaml (follow-up from PR #733 review)
- **Issue #720** (closed): SXT-024 Reverb1 txn_log_sha256 digests may be environment-dependent (reported, not re-derived)
- **PR #734**: test(byte-frozen): remove the stored attested_inventories counts; gate one prose statement per item
- **PR #733**: ci: bound the rtl-lint job and SHA-pin every workflow action, with a live policy test
- **PR #658**: test(byte-frozen): derive the attested_inventories counts from the inventories
- **Issue #730** (closed): ci.yml: the rtl-lint job has no timeout-minutes and four unpinned actions/* uses:, both contradicting the file's own header policies
- **Issue #688** (closed): Derive attested_inventories counts at check time so inventory-touching PRs stop re-counting by hand
- **Issue #649** (closed): docs/byte-frozen-sources.json attested_inventories counts are stale and nothing re-derives them

### 2026-11-16

- **PR #716**: chore(loom): resync installed Loom to v0.19.1302
- **PR #729**: ci: cap tests/rtl-sim checkout steps at 5 minutes so a stalled clone fails as setup
- **PR #727**: test: self-test the shared non-vacuity guard's bounds and message
- **PR #712**: trace galactic_core's ABC loop reports to the counts/adv_idx memory mapping and remove them
- **Issue #728** (closed): CI: a 28-minute actions/checkout stall burned the pytest job's 40-minute budget and red-flagged a passing suite (PR #726)
- **Issue #723** (closed): tests/evidence_scan.py is load-bearing for 11 non-vacuity guards but is attested by nothing: weakening it restores every vacuous PASS with no record going STALE
- **Issue #657** (closed): galactic_core: trace the unsortable-cells / ABC combinational-loop obstacle that survived the arithmetic narrowing (still NO_VERDICT)
- **PR #725**: fix: neutralize machine paths in t1-physical pnr.failure.txt payload
- **Issue #718** (closed): signoff/t1-physical/regen.py writes pnr.failure.txt raw — same path churn #714 fixed for t1-item1
- **PR #697**: test: fold committed-evidence scan guards onto one shared non-vacuity helper
- **Issue #683** (closed): Eight committed-evidence scans in tests/ pass vacuously when the directory goes empty: fold the hand-rolled count guards onto one shared helper
- **Issue #715** (closed): Operator decision: strict required-status-checks policy blocks merging any PR whose branch is behind main (blocks #708)
- **PR #693**: fix(tools): run the Reverb1 and AW49 RTL runners in the platform temp dir
- **Issue #677** (closed): Make run_reverb_rtl.py and compare_rtl_model_aw49.py portable: drop the hardcoded per-user macOS temp directory
- **PR #717**: fix: substitute machine-local paths in t1-item1 failure.txt payloads
- **Issue #714** (closed): regen.py commits a machine-local worktree path in failure.txt
- **PR #713**: signoff(t1-item1): attribute the five #580 synthesis timeouts by a pre-ABC operator census
- **Issue #695** (closed): Five T1 item-1 cores reach 0.25M-2.0M cells and die in Yosys ABC at 1800 s: establish the cost driver

### 2026-11-15

- **PR #710**: tools: drop dead extra_summary_fields/model_trace params from _publish_refusal
- **Issue #691** (closed): Remove the 2 dead parameters on _publish_refusal: the RTL refusal path accepts extra_summary_fields and model_trace and reads neither
- **PR #709**: fix(tools): count executed negative-control cases instead of re-calling registries
- **Issue #687** (closed): run_negative_control's exit code and summary line do not detect a dropped control registration
- **PR #705**: docs(evidence): disclose the item 9 envelope's producer klt, correct stale counts
- **Issue #670** (closed): Follow-on: Work identified in PR #659
- **PR #672**: evidence: measure F-640-1 under the pinned oracle — release velocity does not reach audio in either leaf
- **Issue #660** (closed): Measure F-640-1 under the pinned oracle: two committed references cite a release velocity of 100 but were rendered with 0
- **PR #706**: refactor(tools): route the five effect-family parse_tb_trace parsers through CheckpointKeys, re-deriving their byte-frozen records
- **Issue #666** (closed): Extend the #455 duplicate-key refusal to the five live-pinned effect-family parse_tb_trace parsers
- **PR #696**: evidence(t1-item1): re-measure the five #580 groups at 1800 s and record rf_ains34_core's netlist as input-less
- **PR #661**: refactor(rtl): carry galactic_core's arithmetic at integer-exact widths, not 128 bits
- **Issue #641** (closed): galactic_core: narrow the 128-bit arithmetic so klt synthesize reaches a verdict (NO_VERDICT survives a 1800 s Yosys budget)
- **PR #685**: refactor(model): fold the duplicated FX-runner helpers onto run_fx_model and give checkpoint_set an explicit settle
- **Issue #682** (closed): Remove duplicated amp_to_linear_fixed/checkpoint_set/qhex in the FX runners: three re-declare run_fx_model's, the fourth is dead
- **PR #701**: tools: drop 15 dead function parameters in 4 publication/selection tools
- **PR #692**: refactor(model): drop six unreferenced fragments from the FX runners and comparators
- **Issue #684** (closed): Remove 6 provably unreferenced fragments outside the frozen/attested set: dead SEQUENCES dict, 3 never-called methods, 2 unused numpy imports
- **PR #690**: docs(readme): state both cited envelopes and the real met count, pinned by a live audit
- **Issue #678** (closed): README "T1 signoff evidence" says one item is met; the verdict of record says two (items 9 and 10)
- **PR #676**: docs: roadmap as of 2026-11-13
- **PR #700**: refactor(tools): consolidate census_row and slot_entry into _census_blob_common
- **Issue #686** (closed): Remove the 10 private census_row / slot_entry copies from the five RF extractors: the siblings #493 and #633 left behind

### 2026-11-14

- **PR #673**: test(checkpoint keys): audit the CASES parser inventory live instead of asserting it
- **Issue #667** (closed): Add a live completeness control so test_checkpoint_key_uniqueness.py's "all thirteen" claim cannot silently go stale
- **PR #674**: refactor(tools): split the 5,391-line provenance audit into nine layer modules behind a re-export facade
- **Issue #669** (closed): Split tools/check_provenance.py (5,391 lines) into nine sibling modules behind a re-export facade
- **PR #664**: fix(ablation_delta): route the summary and the sidecar walk through --out/--ablations
- **Issue #654** (closed): ablation_delta.py --out <elsewhere> still overwrites the committed reports/sxt-014/ablation-summary.json
- **PR #675**: fix(tools): grade the LP12 stability legs from the engine tap peak and the model monitor verdict
- **Issue #653** (closed): Remove or finish the fake engine stability leg in compare_lp12_model.py: engine_state_peak_lsb is the model peak under another name
- **PR #665**: refactor(tools): route the three live-pinned lowpass trace parsers through CheckpointKeys, re-deriving their byte-frozen records
- **Issue #648** (closed): Extend the #455 duplicate-key refusal to the three live-pinned lowpass harnesses, carrying the byte-frozen re-derivation
- **PR #659**: refactor(oracle): route seven renderers through render_fixture.dispatch
- **Issue #640** (closed): Remove the nine private copies of the oracle event dispatcher: they silently drop event types rf.dispatch forwards, and one rendered a committed SXT-041 reference
- **PR #637**: feat(tools): fold the last three mutant generators onto the shared table
- **Issue #623** (closed): Fold the three remaining mutant generators onto the shared make_rtl_mutants table (two are byte-attested)

### 2026-11-13

- **PR #651**: refactor(tools): share one graphs_entry instead of 14 private copies
- **Issue #633** (closed): Remove the 14 private graphs_entry copies from leaf extractors: one has already drifted from the other 13
- **PR #650**: refactor(tools): share one unique-insert primitive across the leaf trace parsers so the #455 duplicate-key refusal reaches 10 of 13
- **Issue #639** (closed): Fold the keyed-store step of the 13 private parse_tb trace parsers onto one unique-insert helper: the #455 duplicate-row refusal reached only 2 of them
- **PR #646**: fix(ablation_delta): refuse an unread SXT-012 repeatability reference instead of citing it with a null
- **Issue #628** (closed): ablation_delta: remove the blanket except in repeatability_bounds() that turns an unread reference into a cited null
- **PR #643**: refactor(probes): drop the never-driven ext/state half of OpCounter and its two constant-zero ops keys
- **Issue #630** (closed): Remove never-driven ext/state accounting from probes OpCounter: ops.ext_read_words is a constant 0 in all 76 SXT-016 records
- **PR #642**: evidence(t1-item1): re-run galactic_core at a 1800 s Yosys budget; NO_VERDICT stands
- **Issue #579** (closed): T1 item 1: galactic_core synthesis exceeds klt's 300 s Yosys limit (generic abc on ~272k cells)
- **PR #632**: fix(signoff): list the four unlisted item 9 benches and gate inventory completeness mechanically
- **Issue #624** (closed): signoff/t1-item9-inventory.json is missing three tests/test_*.py files it claims to list
- **PR #629**: docs: record that the two signoff attestations pin their whole inventories
- **Issue #627** (closed): docs/byte-frozen-sources omits the tests/ and rtl/ files the signoff attestations also pin live
- **PR #626**: ci: install slow-controls deps from requirements-ci.txt, not floating numpy/pytest
- **Issue #621** (closed): Remove the unpinned numpy/pytest install in slow-controls.yml: route it through requirements-ci.txt like the other CI jobs
- **PR #625**: feat(tools): declare the 16 copy-style RTL mutants in one generator table with a --check drift gate
- **Issue #620** (closed): Consolidate hand-copied RTL negative-control mutants onto the existing generator + --check pattern (two have drifted)
- **Issue #277** (closed): worktree.sh's pre-creation OPEN_PR guard blocks Doctor from creating a worktree for an existing issue-linked PR

### 2026-11-12

- **PR #617**: Bump Repo Skills 0.25.10 -> 0.26.1

### 2026-11-10

- **PR #611**: fix: make SXT-023 smoke driver portable (PATH iverilog, temp workdir)
- **Issue #607** (closed): Make tools/smoke_fx_exactness.py portable: iverilog from PATH, temp workdir
- **PR #609**: refactor: fold 7 more private sha256 file hashers into oracle_common.sha256_file
- **Issue #608** (closed): Fold 7 remaining private sha256 hashers into oracle_common.sha256_file

### 2026-11-08

- **PR #605**: refactor: fold 12 private sha256 hashers into oracle_common.sha256_file
- **Issue #604** (closed): Consolidate 12 duplicated sha256_file helpers in tools/ onto oracle_common.sha256_file
- **PR #603**: refactor: share one write_hex stimulus writer across model runners
- **Issue #602** (closed): Remove duplicated write_hex helper: 10 copies across model run_model*.py scripts

### 2026-11-07

- **PR #598**: Bump Repo Skills 0.25.1 -> 0.25.10

### 2026-11-06

- **PR #594**: refactor: move SXT-019 negative-control scaffolding into its own module
- **Issue #576** (closed): Split check_provenance.py: move ~3,950 lines of negative controls into a sibling module
- **PR #595**: refactor: replace line_zeros.hex readmemh with zero-init loops
- **Issue #369** (closed): Remove rtl/effects/line_zeros.hex: 2.3 MB of identical zero lines replaceable by an init loop
- **PR #593**: refactor: share Classic/Sine fixture override-readback core
- **Issue #495** (closed): Consolidate duplicated fixture_config override/readback code (classic, sine)
- **PR #591**: refactor: share census_blob and git_blob_sha1 across extractor leaves
- **Issue #493** (closed): Consolidate duplicated census_blob / git_blob_sha1 helpers (19 + 13 private copies) into a shared module
- **PR #592**: chore: remove 31 byte-identical report artifacts, keep canonical copies
- **PR #589**: feat: attest T1 item 9 testbenches with klt --attest and re-check in signoff.yml
- **Issue #538** (closed): T1 item 9 (testbenches shipped): testbench inventory over tests/, the RTL benches and the evidence harnesses, attested with klt signoff --attest 9
- **PR #586**: feat(rtl): expose result words as output ports on six T1 cores
- **PR #585**: fix(signoff): re-hash committed netlists in item-1 freshness checks and attest reverb1_core
- **PR #582**: docs: record galactic_core NO_VERDICT and fixed klt Yosys budget
- **Issue #537** (closed): T1 item 1 (design sources): Yosys gate-level netlists for the 11 product-class RTL modules on gf180mcu, with an attested source inventory
- **PR #581**: fix(rtl): guard sim-only $fatal and string ROM init under SYNTHESIS for T1 synthesis
- **Issue #572** (closed): T1 item 1: 8 product groups unsynthesizable after sv2v (assertions, string ROM path, galactic timeout)
- **PR #573**: feat(signoff): record sv2v-route synthesis outcomes for 8 blocked groups

### 2026-11-05

- **PR #571**: evidence: regrade uni2-poly and uni16-smoke on the pinned oracle under #110
- **Issue #485** (closed): SXT-034: re-grade uni2-poly and uni16-smoke spectral_corr on the pinned oracle under the #110 definition

### 2026-11-04

- **PR #567**: SXT-028e-sse: republish negative controls under shared spectral_corr
- **Issue #564** (closed): Re-grade SXT-028e-sse negative controls on a matching-digest glibc host (split from #270 item 2)

### 2026-11-02

- **PR #561**: docs(sxt-023): re-run delay/EQ negative controls and Verilator/EQ RTL legs on current comparator
- **Issue #473** (closed): RTL: logical4_core has 3 non-port signals read but undriven in standalone elaboration (Verilator UNDRIVEN)

### 2026-11-01

- **PR #559**: docs(decision-records): ratify eight GPL-boundary records under the #25 principle (operator, 2026-10-29)
- **Issue #25** (closed): SXT-019: Reuse substrate adoption decision

### 2026-10-31

- **PR #556**: Bump Repo Skills 0.24.7 -> 0.25.1
- **PR #553**: docs: record ext_mem_instr LVS root cause and klt --check reproducibility
- **Issue #544** (closed): T1 items 2/3/4/11: gf180mcu physical flow (P&R, DRC, LVS, ERC) — split from #24, no FPGA dependency

### 2026-10-30

- **PR #551**: fix: triage T1 physical-flow findings and clear DRC via power config
- **PR #549**: feat: add T1 physical-flow evidence for 3 synthesized product groups

