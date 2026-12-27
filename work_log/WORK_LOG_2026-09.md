# Work Log Archive — 2026-09

Sections moved byte-for-byte from [WORK_LOG.md](../WORK_LOG.md) by `loom-daemon work-docs archive`.

### 2026-09-30

- **PR #264**: SXT-019/#25: read the notice, not the line — four more masks off the non-exemptible provenance rule
- **PR #263**: SXT: consolidate 56 duplicate `Refuse` definitions into one shared class
- **PR #262**: SXT-019/#25: close an own-attribution mask on the non-exemptible license tripwire
- **PR #259**: SXT-028e-sse: delete the dead sse_tables helper and declare what the negative-control metrics are exact under (#243)
- **Issue #258** (closed): Consolidate 58 duplicate 'class Refuse(Exception)' definitions into one shared exception
- **PR #257**: Remove 2 unused functions in probes/
- **PR #256**: SXT-015: params_digest stays override-blind; every override records itself explicitly
- **PR #255**: chore: drop shadowed instantize() duplicates and three unused names
- **Issue #253** (closed): Remove 2 unused functions in probes/: zero in-repo references
- **Issue #252** (closed): Remove dead code confirmed by ruff: duplicate instantize() methods, unused imports, unused locals
- **PR #250**: Deduplicate render_classic_reference.py and render_sine_reference.py
- **PR #249**: SXT-015: charge modulation rows once per live voice, not once per frame
- **Issue #248** (closed): SXT-015 params_digest is blind to declared REG.override() experiments, contrary to the mechanism's own docstring
- **Issue #245** (closed): Deduplicate render_classic_reference.py and render_sine_reference.py
- **PR #244**: Remove 7 unused functions across tools/ and model/: zero in-repo references
- **Issue #243** (closed): Deleting unused _u32_of_f32 in sse_tables.py invalidates the SXT-028e-sse frozen-model revision pin
- **PR #242**: SXT-036: measure the oracle gate and freeze the backfill plan (oracle-independent)
- **PR #240**: SXT-036: record the SXT-015 half of the cost accounting (oracle-independent)
- **Issue #239** (closed): SXT-015 cost model: modulation rows are charged once per frame, but voice-list rows are evaluated once per live voice (measured in SXT-036)
- **PR #238**: SXT-036: freeze the per-instance state rules with live controls (oracle-independent)
- **PR #237**: Remove six unused functions in model/: dead code with zero in-repo references
- **PR #236**: SXT-036: freeze the declared parameter corners (oracle-independent)
- **Issue #234** (closed): Remove unused functions in model/: dead code with zero in-repo references
- **PR #166**: #110: shared full-scale log-floor spectral_corr (-100 dBFS/bin) with full regrade — SXT-017 freeze input
- **PR #114**: SXT-019/#25: provenance audit (acceptance item 4) + complete decision-record index
- **Issue #110** (closed): Pilot freeze input: spectral_corr is unit-dependent (native-unit log1p knee); recommend a full-scale log floor
### 2026-09-29

- **PR #235**: SXT-036: account for #70's declared inputs (sequences + carriers) — declared-sequence exactness, precondition-aware controls, carrier audit
- **PR #233**: SXT-036: velocity/release-velocity modulation - frozen model, RTL==model exactness, controls (items 2 and 5 NOT_RUN)
- **Issue #96** (closed): Builder infra gap: pinned Surge oracle (surgepy) unavailable on Loom dispatch workers

### 2026-09-28

- **PR #231**: ci: move short and scheduled jobs off Blacksmith to GitHub-hosted
- **PR #230**: docs: re-measure and stamp the full-suite row in WT-harness EVIDENCE.md
- **PR #228**: docs: re-measure the wavetable-harness control counts in the #194 evidence record
- **PR #227**: chore: stop tracking local .env; ignore .env files
- **PR #226**: fix: make the wavetable harness exit status agree with its FAIL verdict
- **PR #222**: Migrate compare_classic_rtl_model.py, compare_sine_rtl_model.py to report_sim_fails
- **PR #224**: Carry stimulus_lengths status into the SXT-026 exactness transcripts
- **PR #225**: feat(halfband): generate the F-176-2 failure-control transcript and re-derive it in CI
- **PR #223**: fix: report the crashed case-D pre-migration run as NO_VERDICT, not a stale FAIL
- **PR #213**: measure the shared HalfbandD2 zero-input limit cycle and declare its bound (F-176-2)
- **PR #220**: fix(sxt-026): name an unparseable tb_traffic.txt / traffic.json instead of discarding the comparison by traceback
- **PR #219**: fix(tooling): report stimulus-load failures in the kt/mw/lfo RTL harnesses (#207)
- **PR #217**: chore: remove stray committed tb_traffic.txt from repo root
- **PR #212**: SXT-017 revision #180: move the wavetable decimator to a per-scene stage and extend RTL exactness to the 48 kHz output
- **PR #214**: fix(tooling): stimulus-load reporting for the lowpass RTL harnesses (lp12/lp24/lpmoog) — #209
- **PR #204**: fix(sxt-026): detect a truncated RTL stimulus file before the simulator runs
- **PR #210**: refactor: consolidate 17 duplicate sha256_file copies on oracle_common
- **PR #202**: fix(tooling): opt-in stimulus-load reporting in _rtl_compile_common; migrate voice+control harnesses (#193)
- **PR #200**: fix(sxt-026): a present-but-unreadable model_trace.json is a named sim failure, not a traceback
- **Issue #229** (closed): EVIDENCE.md's "Full repository suite" row is stale (799 passed claimed, 966 measured)
- **Issue #215** (closed): EVIDENCE.md and PR #204 body understate tests/test_sxt026_wt_rtl_harness.py's pass count (16 claimed, 20 actual)
- **Issue #201** (closed): Migrate the remaining 8 RTL-vs-model harnesses to _rtl_compile_common's report_sim_fails mode (#193 follow-up)
- **Issue #218** (closed): compare_wt_rtl_model.py: a FAIL verdict whose only reason is a traffic failure still exits 0
- **Issue #208** (closed): Migrate compare_classic_rtl_model.py, compare_sine_rtl_model.py (oscillator family) to _rtl_compile_common's report_sim_fails mode (#201 decomposition)
- **Issue #203** (closed): rtl-exactness.txt does not record the stimulus-length status the verdict JSON now carries (a PASS transcript still cannot state its stimulus was complete)
- **Issue #221** (closed): make the F-176-2 failure-control transcript generated and re-derived, like the splice provenance
- **Issue #216** (closed): Evidence artifact: PART 1 case-D reports a stale-read verdict for a pre-migration run that crashed (NO_VERDICT) — reports/tooling-lowpass-harness-stimulus-load
- **Issue #181** (closed): F-176-2: the shared fixed-point HalfbandD2 holds a non-decaying zero-input limit cycle (~26 Q10.21 LSB at Nyquist)
- **Issue #205** (closed): compare_wt_rtl_model.py: an unparseable tb_traffic.txt or traffic.json still exits by traceback, discarding an already-computed comparison
- **Issue #207** (closed): Migrate compare_kt_rtl_model.py, compare_mw_rtl_model.py, compare_lfo_rtl_model.py (voice family) to _rtl_compile_common's report_sim_fails mode (#201 decomposition)
- **Issue #211** (closed): Remove stray committed tb_traffic.txt from repo root
- **Issue #180** (closed): SXT-017 proposal: move the wavetable slice's decimator to a per-scene stage and extend RTL coverage to the 48 kHz output
- **Issue #209** (closed): Migrate compare_rtl_model_lp12.py, compare_rtl_model_lp24.py, compare_rtl_model_lpmoog.py (lowpass family) to _rtl_compile_common's report_sim_fails mode (#201 decomposition)
- **Issue #194** (closed): compare_wt_rtl_model.py: a TRUNCATED stimulus file is still reported as a model disagreement (needs a healthy-run warning baseline first)
- **Issue #206** (closed): Remove duplicate sha256_file implementations: consolidate on oracle_common.sha256_file
- **Issue #193** (closed): _rtl_compile_common.compile_and_run: the exit-0 $readmemh blind spot #188 fixed for the wavetable harness is shared by 11 importers
- **Issue #197** (closed): compare_wt_rtl_model.py: a malformed or unreadable model_trace.json still exits by traceback with no verdict JSON

### 2026-09-27

- **PR #198**: Re-grade rms-leg polarity residuals in sxt-026a/EVIDENCE.md (#189)
- **PR #199**: chore: gitignore Repo Skills guard-hook logs (#191)
- **PR #195**: fix(sxt-026): report a stimulus that never loaded as a simulator failure, not a model disagreement
- **PR #196**: decide(#187): int16 wet tail-shape leg grades on a designated fixture clear of the quantization band (0016 F-E, fixture-side arm)
- **PR #183**: SXT-026/#176: declare the wavetable leaf's oscillator-only RTL boundary and measure per-slice vs per-scene decimation
- **PR #190**: fix: report a vvp failure as the wavetable harness's own FAIL verdict
- **PR #186**: #160: pilot-freeze decision — one declared tail-shape floor (-100.0 dBFS) for every bus, int16 quantization band declared
- **PR #185**: #177: verify + record the sxt-032 rms-polarity re-grade (already landed via #145)
- **PR #184**: fix: republish leaf renders, budget JSONs and coverage-v1 invalidated by the #123 halfband fix
- **PR #179**: SXT-032/SXT-035: fix run_lfo_model.py/run_mw_model.py stimulus, re-run voice-datapath pairing
- **PR #178**: Re-grade coverage-v1 ledger notes for the #95/#97 rms-polarity fix
- **PR #173**: SXT-028g/#140: correct the phaser carrier verdicts and re-select the queued carriers
- **PR #174**: SXT-035/#163: control-plane discriminator for the C2 smoothing-bypass negative control
- **PR #170**: SXT-024/#112: pin send_gain to explicit float32; regenerate the STALE comparison/negative-control records once (verdicts unchanged)
- **PR #171**: #127 (F-028f-2): SXT-015 Reverb 2 traffic row — declared conservative hold, 29/17 correction routed to #12
- **PR #169**: #154: census-vs-graphs FX type cross-check compares content (type id), not spelling
- **PR #168**: SXT-028b/#119: derive the Conditioner tail gate from the schedule, not a constant
- **PR #161**: feat: add windowed decay-curve tail-shape leg to the wet-path tail gate
- **Issue #189** (closed): Re-grade the rms-leg polarity flips in sxt-026/, SXT-033/, and sxt-026a/ EVIDENCE.md (untracked gap from #157/#177)
- **Issue #191** (closed): gitignore: add .claude/skills/repo/logs/ so guard-hook logs don't block fleet resync (2am#1184)
- **Issue #188** (closed): compare_wt_rtl_model.py: an Icarus $readmemh open failure is invisible (vvp exits 0, ERROR on discarded stdout)
- **Issue #187** (closed): int16 wet tail-shape grading is fixture-limited: the shape leg's sensitivity and its quantization noise overlap (#160 option F-E, NOT_RUN)
- **Issue #176** (closed): SXT-026 follow-up: wavetable post-oscillator path has no RTL, and the model decimates per voice slice instead of per scene
- **Issue #182** (closed): compare_wt_rtl_model.py: a vvp failure raises NameError instead of reporting FAIL, and its message is discarded
- **Issue #160** (closed): Pilot-freeze input: tail-shape leg floor sits in the int16 quantization-dominated region (0.79 dB of 1.0 dB on a +-1 LSB control)
- **Issue #177** (closed): Re-grade reports/sxt-032/EVIDENCE.md rms-leg prose for the #95 polarity fix (mod:lfo, same class as #97)
- **Issue #145** (closed): SXT-022 follow-up: republish the leaf renders and budget JSONs invalidated by the #123 halfband branch-order fix
- **Issue #175** (closed): SXT-032/SXT-035 follow-up: LFO/modwheel runners emit pre-SXT-034 tb_voice stimulus, so the voice-datapath RTL pairing is BLOCKED at HEAD
- **Issue #157** (closed): Coverage ledger follow-up: re-grade leaf-verification.json notes that depend on the seq-notes-repeated-v1 / uni1 rms-polarity PASS (from #97)
- **Issue #140** (closed): SXT-028g: two of three queued phaser carriers are refused by the repaired FX-modulation screen
- **Issue #163** (closed): SXT-035 C2 smoothing-bypass negative control is not live under the #110 spectral_corr definition
- **Issue #112** (closed): SXT-024: committed click/preset comparison records are STALE vs the current tool (NumPy-2 float32 send_gain; fields added after commit)
- **Issue #127** (closed): SXT-028f finding (F-028f-2): SXT-015 Reverb 2 per-sample traffic row over-estimates (40/18 vs measured 29/17)
- **Issue #154** (closed): Tooling: census-vs-graphs FX type cross-check refuses on NAME SPELLING, not content (FrequencyShifter/Freq Shift, RingModulator/Ring Mod)
- **Issue #119** (closed): SXT-028b evidence precision: derive tail-gate span from schedule; NC-3 coverage gate is a local predicate
- **Issue #111** (closed): Tooling: wet-path tail gate misses late-tail truncation (whole-region relative RMS); add a tail-shape leg

### 2026-09-26

- **PR #158**: Re-grade seq-notes-repeated-v1 rms leg to FAIL in SXT-022/034/035 evidence (#97)
- **PR #159**: SXT-037 amendment (F-038-3/F-038-4): correct LP12 coefficient-maker rate and clipscale dB conversion
- **PR #153**: SXT-028l/#64: Routing-form leaf: Send buses 3-4 (send3/send4, extended rack half) -- frozen model, exact RTL, per-instance state + gain plane, 4 live RTL mutants, SXT-011 send-level gap routed to #12
- **PR #156**: SXT-028k/#63: Airwindows "Logical" (id 4) algorithm leaf — frozen fixed model, exact RTL, per-instance state, reference leg NOT_RUN
- **PR #51**: .github/workflows: Migrate workflows to Blacksmith runners
- **PR #152**: chore: remove unused imports and dead local variables (pyflakes-confirmed)
- **PR #151**: SXT-028i/#61: Routing-form leaf: Scene-A insert FX slots 3-4 (ains3/ains4, extended rack half) — frozen model, exact RTL, per-instance state, 3 live RTL mutants
- **PR #149**: SXT-028j: extended-rack global FX slots 3-4 routing form — frozen model, exact RTL, live negative controls, oracle legs NOT_RUN
- **PR #142**: SXT tooling: extract shared iverilog compile/run helper from the 10 RTL-vs-model exactness harnesses
- **PR #148**: SXT-028h/#60: Routing-form leaf: Scene-B insert FX bus, slots 1-2 (bins1/bins2) — frozen model, exact RTL, per-instance state + lifecycle, live RTL mutants
- **PR #146**: fix: halfband D2 samples the B branch at the even index, per the pinned kernel
- **PR #137**: SXT-028e-sse: Distortion SSE quad-waveshaper branch (FX models 3..7) — frozen fixed model, exact RTL, per-instance QuadWaveshaperState
- **PR #143**: #122: FX modulation RNG streams are not pinnable — exclusion recorded as a contract revision (DR-0013), coverage reduction published
- **PR #139**: SXT-029/#22: re-pin 3 drifted leaf evidence records, republish coverage-v1, and assert republishability
- **PR #138**: SXT-028b: regenerate stale artifact + rewrite hardcoded finding text
- **PR #141**: fix: phaser extractor FX-modulation screen walks md.g/md.s[*].s/md.s[*].v
- **PR #133**: SXT-015/017: Conditioner state = SXT-028b measured 2,444 B, not the shared 8,192 B placeholder
- **Issue #97** (closed): SXT-022/SXT-034/SXT-035: re-grade seq-notes-repeated-v1 baseline PASS -> FAIL under corrected rms_diff_dbfs polarity
- **Issue #102** (closed): SXT-037 follow-up (F-038-3/F-038-4): landed LP 12 dB model deviates from the pin in coefficient-maker sample rate and clipscale dB conversion
- **Issue #64** (closed): SXT-028l: Routing-form leaf: Send buses 3-4 (send3/send4, extended rack half)
- **Issue #63** (closed): SXT-028k: Airwindows algorithm leaf: Logical (id 4)
- **Issue #147** (closed): Remove unused imports and dead local variables (pyflakes-confirmed)
- **Issue #61** (closed): SXT-028i: Routing-form leaf: Scene-A insert FX slots 3-4 (ains3/ains4, extended rack half)
- **Issue #62** (closed): SXT-028j: Routing-form leaf: Global FX slots 3-4 (global3/global4, extended rack half)
- **Issue #130** (closed): Extract shared iverilog build/run helper from RTL-vs-model comparison scripts
- **Issue #60** (closed): SXT-028h: Routing-form leaf: Scene-B insert FX bus, slots 1-2 (bins1/bins2)
- **Issue #123** (closed): SXT-022: voice HalfbandD2 polyphase A/B branch assignment disagrees with the pinned HalfRateFilter
- **Issue #121** (closed): SXT-028e-sse: Distortion SSE quad-waveshaper branch (FX models 3..7)
- **Issue #122** (closed): FX modulation RNG waveforms (Noise / Sample & Hold): pin the stream or record the exclusion as a contract revision
- **Issue #144** (closed): SXT-029 tooling integrity: six stale evidence pins in reports/coverage-v1/leaf-verification.json silently disabled the coverage negative controls
- **Issue #125** (closed): SXT-029/#22 apparatus: reports/coverage-v1/ is no longer republishable from its committed inputs (4 stale evidence pins)
- **Issue #134** (closed): SXT-028b artifact no longer byte-reproducible by its own generator (sxt015_reconciliation snapshot + stale justification_text_finding)
- **Issue #132** (closed): Tooling: extract_phaser_inputs.py modulation screen is the same silent no-op (iterates md dict keys)
- **Issue #117** (closed): SXT-015/017 accounting: replace Conditioner no_long_buffer placeholder with SXT-028b measured state; fix 'no delay line' and 'gate/LFO' labels

### 2026-09-25

- **PR #131**: #116: chorus extractor FX-modulation screen walks the real md structure (was a silent no-op)
- **PR #129**: SXT-028e/#57: Distortion effect leaf — frozen fixed model, exact RTL, per-instance state, reference leg NOT_RUN
- **PR #118**: SXT-028b (#54): Conditioner effect leaf - frozen model, exact RTL, live negative controls
- **PR #128**: SXT-028f/#58: Reverb 2 tank reverb — frozen fixed-point model, exact RTL, per-instance state, oracle leg named
- **PR #124**: SXT-028g/#59: Phaser effect leaf — frozen model, exact RTL, per-instance state, oracle gap named
- **PR #120**: SXT-028d/#56: Global FX slot 2 routing form — fixed model, exact RTL, per-instance state, oracle gap named
- **PR #115**: SXT-024/#108: keep the bespoke reverb tail window; NO_VERDICT refusal + model_tail_present transparency; regeneration sequenced behind #112
- **PR #113**: #100: wet-path tail gate on the stereo effect-slice comparators; rms_diff_dbfs floor; spectral_corr characterization
- **PR #109**: SXT-017 stage 2: gate candidate bundles on SXT-016 cost closure and escalate the profile-v1 freeze
- **PR #106**: feat: SXT-042/#76 keytrack modsource — frozen model, exact RTL
- **PR #103**: SXT-038/#72: LP 24 dB filter leaf — frozen model, exact RTL, pinned-kernel reference
- **PR #105**: SXT-039/#73: LP Legacy Ladder filter — frozen model, exact RTL, pinned-kernel reference (oracle-free)
- **PR #99**: #93: gate the tail region in the shared audio comparator (verdict, not advisory)
- **PR #98**: SXT-095: audit pre-fix shared-comparator rms_diff_dbfs polarity
- **Issue #116** (closed): Tooling: extract_chorus_inputs.py modulation screen is a silent no-op (iterates md dict keys)
- **Issue #57** (closed): SXT-028e: Distortion effect leaf (multiband + waveshaper drive)
- **Issue #54** (closed): SXT-028b: Conditioner effect leaf (gate/compressor/LFO)
- **Issue #58** (closed): SXT-028f: Reverb 2 effect leaf (sst-effects tank reverb)
- **Issue #59** (closed): SXT-028g: Phaser effect leaf (sst-effects Phaser)
- **Issue #56** (closed): SXT-028d: Routing-form leaf: Global FX slot 2 (second concurrent global FX instance)
- **Issue #108** (closed): Tooling: unify compare_reverb_model.py's tail check onto the shared declared_tail_region()/tail_check() shape
- **Issue #100** (closed): Tooling: extend the #93 wet-path tail gate to the stereo effect-slice comparators; decide the -Infinity / spectral_corr metric findings
- **Issue #76** (closed): SXT-042: voice leaf — modulation behavior: keytrack
- **Issue #73** (closed): SXT-039: voice leaf — filter algorithm: LP Legacy Ladder
- **Issue #93** (closed): SXT-028c follow-up: gate tail-region check in the shared audio comparator (verdict, not advisory)
- **Issue #95** (closed): Tooling: audit pre-fix shared-comparator outputs for inverted rms_diff_dbfs flags

### 2026-09-24

- **PR #92**: SXT-040/#74: Sine oscillator — fixed model, exact RTL, reference fixtures
- **PR #91**: SXT-028c/#55: Chorus — fixed model, exact RTL, per-instance state, shared-delay-semantics dependency noted
- **Issue #74** (closed): SXT-040: voice leaf — oscillator family: Sine
- **Issue #55** (closed): SXT-028c: Chorus effect leaf (sst-effects Chorus, delay-line class)

### 2026-09-23

- **PR #88**: SXT-034/#68: unison stack — fixed model, exact RTL, declared max unison
- **PR #90**: SXT-028a/#53: Airwindows Galactic — fixed model, exact RTL, reference fixtures
- **PR #89**: SXT-035/#69: modwheel — control-path leaf, exact RTL, reference fixtures
- **Issue #68** (closed): SXT-034: voice leaf — unison stack topology (>1 voice)
- **Issue #53** (closed): SXT-028a: Airwindows algorithm leaf: Galactic (id 49)
- **Issue #69** (closed): SXT-035: voice leaf — modulation behavior: modwheel

### 2026-09-22

- **PR #87**: SXT-033/#67: Classic oscillator class — parameter coverage extension
- **PR #85**: SXT-037/#71: LP 12 dB filter — parameterized leaf, exact RTL, stability corners
- **PR #86**: SXT-026a/#48: voice-slice generality — parameterized class, 2 presets verified
- **PR #84**: SXT-032/#66: LFO modulation — fixed model, exact RTL, reference fixtures
- **PR #83**: DAG: mark SXT-021/SXT-024 PASS (bookkeeping catch-up)
- **PR #82**: DAG: final board refresh after waves 5-9
- **PR #81**: SXT-029: coverage v1 — per-preset statuses over committed evidence, honest denominators
- **PR #65**: SXT-028: effects leaf generator + first recovery-ordered leaves filed
- **PR #78**: SXT-027: voice-feature leaf generator + first recovery-ordered leaves filed
- **PR #80**: SXT-025: recompile integration image at format 1.1.0 (fixes #79)
- **PR #52**: SXT-026: wavetable assets + playback — compiler manifest, fixed model, exact RTL, external-residency traffic
- **PR #49**: SXT-025: one complete wet preset through the integrated model+RTL path
- **Issue #67** (closed): SXT-033: voice leaf — oscillator family: Classic
- **Issue #71** (closed): SXT-037: voice leaf — filter algorithm: LP 12 dB
- **Issue #48** (closed): SXT-026a: voice-leaf scope extension — second voice slice (blocks #18's supported-status row)
- **Issue #66** (closed): SXT-032: voice leaf — modulation behavior: lfo
- **Issue #22** (closed): SXT-029: Run full qualification and publish coverage
- **Issue #21** (closed): SXT-028: Expand effects by measured recovery
- **Issue #20** (closed): SXT-027: Generate remaining voice-feature leaf issues
- **Issue #79** (closed): SXT-020: pre-existing CI red on main — tests/test_sxt025_integration.py image-format mismatch (1.0.0 vs 1.1.0)
- **Issue #19** (closed): SXT-026: Add Wavetable asset and playback support
- **Issue #18** (closed): SXT-025: Pass one complete wet preset

### 2026-09-21

- **PR #47**: SXT-019: decision record 0003 — Reverb1 DELAY_TIME_TABLES constants
- **PR #46**: SXT-023 follow-up: delay tb exactness, budget diagnosis for SXT-017, NC-b provenance
- **PR #43**: SXT-024: Reverb1 — fixed model, exact RTL, measured buffers, tail + stability controls
- **PR #44**: SXT-023: Delay + EQ — fixed models, exact RTL, per-instance state, ext-mem interface
- **PR #42**: SXT-021: timed control + scheduling — event queues, voice alloc, worst-case accounting, RTL schedule equality
- **Issue #17** (closed): SXT-024: Implement Reverb1
- **Issue #14** (closed): SXT-021: Implement timed control and scheduling

### 2026-09-20

- **PR #41**: DAG: board refresh after waves 4-5
- **PR #40**: SXT-022: first dry voice slice — frozen fixed model, exact RTL equality, reference error report
- **PR #39**: SXT-020: patch-image compiler v1 — versioned IR, explicit rejections, golden suite, corpus scan
- **PR #38**: SXT-016: kernel cost probes — cycles/RAM/bandwidth under named assumptions
- **PR #37**: SXT-017 DRAFT: bundle comparison + per-preset predictions (freeze blocked on listening + probes)
- **PR #36**: DAG: board refresh after waves 2-3
- **PR #35**: SXT-014 apparatus: one-effect-at-a-time ablation renders + diagnostic deltas (labels blocked on listening)
- **PR #34**: SXT-015: resource accounting model — per-instance FX/voice state, memory transactions, budget closure
- **PR #33**: SXT-013 apparatus: candidate slates, listening harness, DRAFT fidelity policy (freeze blocked on human listening)
- **PR #32**: SXT-012: versioned render fixtures — sequences, wet/dry renders, repeatability evidence
- **PR #31**: SXT-011: normalized patch graphs — all 3,561 presets via native loader
- **PR #30**: SXT-018: backlog DAG + evidence-derived status board
- **PR #28**: SXT-010: pinned native oracle — manifest, drift-gated build, 3,561-preset load report, first note capture
- **PR #27**: Infra: CI — census consistency check, python compile gate
- **PR #26**: SXT-019: decision record 0001 — oracle automation source policy
- **Issue #15** (closed): SXT-022: Qualify a first dry voice slice
- **Issue #13** (closed): SXT-020: Compile patch images
- **Issue #11** (closed): SXT-016: Run representative cost probes
- **Issue #9** (closed): SXT-014: Measure effects' contribution
- **Issue #10** (closed): SXT-015: Create resource accounting
- **Issue #8** (closed): SXT-013: Freeze favorite selection and fidelity policy
- **Issue #7** (closed): SXT-012: Create render fixtures
- **Issue #6** (closed): SXT-011: Export normalized patch graphs
- **Issue #29** (closed): SXT-018: Backlog DAG + evidence-derived status board (README marker block)
- **Issue #5** (closed): SXT-010: Build the native oracle
- **Issue #4** (closed): SXT-000: Preliminary static census (DONE)

