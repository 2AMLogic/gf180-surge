# SXT-565 evidence record — rebuilt DR-0006 / DR-0007 tap oracles and the equivalence gate

Issue: #565 · Serves: #270 item (1) and #305 (their unblocking is a follow-up
step, not done here) · Date: 2026-12-27 · Builder host: `loom-crew-10`
(Ubuntu 24.04 dispatch worker, g++ 13.3.0, cmake 3.28.3, CPython 3.11.16 /
numpy 1.26.4 per `oracle/manifest.json`)

Operator rulings carried out: 2026-10-31 (fleet:decide r5-q85, option 1 —
rebuild the tap-patched oracle builds from source under a new recorded
identity) and 2026-12-21 (r46-w17, option (a) — the fleet artifact broker is
the approved private store; never a public location).

**Claim discipline.** This record advances one thing: the identities of two
rebuilt, tap-instrumented builds of the pinned engine and the result of a
pre-defined equivalence gate against the committed tap evidence. It
establishes **no** fidelity, preset-support, musical-quality, complete-wet,
synthesis or hardware claim, and makes **no** distribution-licence
determination. The rebuilt builds are **not** the lost originals (different
generator, different header bytes, different branch commits), and they are
not the oracle of record for any re-grade until the DR-0006 amendment is
ratified. Every committed record rendered on the lost originals stays
exactly as committed; nothing was re-graded here.

## Headline results

| Claim | Status | Evidence |
|---|---|---|
| `sxt028a-tap` rebuilt from pin + committed generator; reports `1.4.sxt028a-tap.bc7f8695` | **PASS** | `artifacts/tap-build-provenance-sxt028a-tap.json`, `oracle/sxt028a-tap/` |
| `sxt028c-tap` rebuilt from pin + committed generator; reports `1.4.sxt028c-tap.dae1aee0` | **PASS** | `artifacts/tap-build-provenance-sxt028c-tap.json`, `oracle/sxt028c-tap/` |
| Prebuilts in the private store, commit-specific identity | **PASS** | `manifests/artifacts/surge-oracle-tap-prebuilt-*.manifest.json`, `oracle/manifest.json` `prebuilt_tap` |
| Gate, `sxt028c-tap` (Chorus): six committed fixtures re-rendered bit-exactly, taps on and off, and on the vanilla prebuilt | **PASS** | `artifacts/gate-chorus.json` |
| Gate, `sxt028a-tap` (AW-49), seed-INDEPENDENT arrays and legs | **PASS** (bit-identical: `countM` over the whole render, `countI` over the committed window, `vibM` through the first wrap, `oldfpd` before it, pre-onset `gal_in`/`gal_out`) | `artifacts/gate-aw49.json` |
| Gate, `sxt028a-tap` (AW-49), seed-DEPENDENT arrays | **FAIL (bit for bit: named difference, seed-dependent class only)** — `gal_in`, `gal_out`, `vibM`, `oldfpd`, `iirAL`, `iirBL`, `fbAL`, `fbAR` differ, as the wall-clock seeding requires; not a match, not a pass | `artifacts/gate-aw49.json` |
| Gate, `sxt028a-tap`, capture invariants on BOTH captures, DSP neutrality, model-conditioned leg | **PASS** | `artifacts/gate-aw49.json`, `artifacts/model-leg-compare-*.json` |
| Negative controls (8 pure, 2 model-conditioned, 2 Chorus) | **PASS** (every control detected; the live ones re-run by `tests/test_sxt565.py`) | `artifacts/gate-*.json`, `tests/test_sxt565.py` |
| DR-0006 amendment appended | **PASS** (appended; PROPOSED until ratified) | `decision-records/0006-…md` |
| #270 item (1) and #305 unblocked | **NOT_RUN** — park records untouched; a follow-up step after review | #565 |

## 1. What was lost and what replaces it

The `sxt028a-tap` build of DR-0006 (branch commit `962503f3e`, tap header
sha256 `d4c8426b…`, version `1.4.sxt028a-tap.962503f3e`) and the `sxt028c-tap`
build of DR-0007 (commit `21056f915…`, header `556581c6…`) existed only in a
departed maintainer's local oracle checkout. Their patch scripts and patched
trees were deliberately off-repo, so neither can be recovered.

Under #565 each tap is **re-derived as an original generator script** that
patches a clean checkout at the pin `58914e59c608ed4384ba6002e44c3465c58b2e71`
on a single-commit branch:

| | `sxt028a-tap` (DR-0006, AW-49 Galactic) | `sxt028c-tap` (DR-0007, Chorus) |
|---|---|---|
| generator (the only committed form) | `oracle/sxt028a-tap/apply_tap_patch.py` sha256 `b2de128a…85c6` | `oracle/sxt028c-tap/apply_tap_patch.py` sha256 `58e68649…26e7` |
| tap header written into the engine tree | `src/common/sxt028a_tap.h` sha256 `5f2586d9…0964` | `src/common/sxt028c_tap.h` sha256 `090be70c…c6e8` |
| instrumented files | `airwindows/AirWindowsEffect.cpp`, `libs/airwindows/src/Galactic.cpp`, `GalacticProc.cpp` (7 inserted calls) | `ChorusEffect.h`, `ChorusEffectImpl.h` (5 inserted calls) |
| branch commit on the pin | `bc7f8695cc28e5a0b1c2c497ddc9e4c30d2b8185` | `dae1aee08e8292bc1f879a75915ce0e379437499` |
| version string the engine reports | `1.4.sxt028a-tap.bc7f8695` | `1.4.sxt028c-tap.dae1aee0` |
| `surgepy…so` sha256 (bytes) | `03426d99…f17c2` (9,336,232) | `bb5ca185…b2ac6` (9,332,200) |
| build directory | `build-py311-aw49` | `build-py311-sxt028c-tap` |
| prebuilt tarball sha256 (bytes) | `c9748f1e…82b2` (3,879,082) | `036704cc…1394` (3,877,036) |

The generator refuses any tree not exactly at the pin with a clean working
tree, requires every anchor to occur exactly once, and verifies that the
resulting branch is one commit whose diff touches only the tap header and
the instrumented files. The taps are observation-only and enabled only when
`SXT028A_TAP_DIR` / `SXT028C_TAP_DIR` names a directory; the binary record
layouts are the ones the committed tools parse (`tools/render_aw49_reference.py`
`parse_iostream` / `parse_fpd` / `parse_galstate`) and the ones named for the
Chorus control plane (`reports/SXT-028c/EVIDENCE.md` section 3).

**Licence route (the PR states it): route 1 of the #565 curation note — only
an original generator script is committed.** The header and the inserted
lines are original (Apache-2.0, `LICENSE`); the anchors are short functional
locators quoted from the pinned sources as cited data, the principle DR-0006
was ratified under. Built into the engine they become part of the
GPL-3.0-or-later work, which Apache-2.0 permits. No Surge-derived hunk,
table or asset is committed, and no binary is.

## 2. Builds (SXT-307 method)

Both were built from scratch on the dispatch worker with
`oracle/<variant>/build.sh` → `oracle/build_tap_oracle.sh`: pin and
submodules verified first by `oracle/fetch-and-build.sh --verify-only`
("engine identity verified: 58914e59c608 with all pinned submodules"),
Release, Unix Makefiles, `make -j2`, the whole build pinned to two CPUs
(`taskset -c 4,5` / `-c 6,7`, 146 % / 138 % of one CPU on average, 9:30 /
10:21 wall), a private `dpkg -x` sysroot for the X11/ALSA/curl `-dev`
headers JUCE's configure step probes, CPython 3.11.16 / numpy 1.26.4 (the
SXT-010 pinned runtime), `-DPYTHON_LIBRARY` passed explicitly because the
relocatable CPython reports a build-time `LIBDIR`. Nothing was installed
host-wide. Full transcripts are in the artifact store
(`manifests/artifacts/sxt-565-gate-2026-12-27.manifest.json`, `build-logs/`).

Superseded within this session, recorded so nobody uses them:

- two builds of tap commit `19a66c5e…` (`sxt028a-tap`, header `64c25e9c…`,
  `surgepy` sha256 `468ec4e2…`, byte-identical to each other on this host)
  whose tap switched output directory only when a `Galactic` was constructed.
  The committed neutrality probe injects another Airwindows algorithm first,
  so one `algid 0` record of that probe was appended to the fixture stream
  (`aw_slot_record_counts` `{'1-0': 1, …}` where the committed capture has
  none). The final tap re-evaluates the directory at the first entry point of
  every adapter block; the final fresh capture reproduces the committed
  counts exactly. The first of the two builds was packaged and stored
  (tarball sha256 `16334d92…0f4e`) before the defect was found: it is
  referenced by no committed manifest, the broker implements no delete
  operation, and it must not be used.
- tap commit `353266b8…` (`sxt028c-tap`) placed the constructor call outside
  the constructor body and did not compile; no artifact exists.

Same-host repeatability, stated for what it is: the two `19a66c5e…` builds
were byte-identical. That is one host, one toolchain, one day; it is not a
cross-host reproducibility claim and it was not re-measured on the final
commits.

## 3. Private store

Both prebuilts were stored through `tools/store_evidence.py` → `klt artifact
put` in the fleet artifact broker (`$KLT_ARTIFACT_BROKER`; the broker
identifies the caller by network identity, no credential is held or written).
The commit-specific cache identity is the artifact name, which carries the
tap branch commit; each is pinned by sha256, size and `artifact:` URI in its
manifest and under `oracle/manifest.json` → `prebuilt_tap.<variant>.linux-x86_64`.
Each tarball holds compiled output only — `BUILDINFO-<variant>.json` and
`<build dir>/src/surge-python/surgepy.cpython-311-x86_64-linux-gnu.so` — and
is an **overlay** for the #232 vanilla prebuilt install root.

Consumer path, verified end to end on this host against a scratch copy of the
vanilla root: `oracle/fetch_tap_prebuilt.sh sxt028a-tap` fetched the object,
checked its sha256 against the manifest, checked the member list against the
two expected files, unpacked, and the engine reported
`1.4.sxt028a-tap.bc7f8695`; a second install refuses to overwrite. A tapped
AW-49 render made through that installed overlay (no source checkout)
passed the render tool's three neutrality checks and the gate's
seed-independent legs with the same named seed-class difference as section 4.
`tools/render_aw49_reference.py` selects `build-py311-aw49` by default; any
other tool needs `ORACLE_BUILD_DIR_REL=build-py311-sxt028c-tap`. The
baseline pin and the drift gate of `oracle/fetch-and-build.sh` are untouched.

## 4. Equivalence gate — `sxt028a-tap` (AW-49)

**Defined before the first rebuilt render existed** (`oracle/sxt565_equivalence_gate.py`;
the knobs are pinned by `tests/test_sxt565.py` and echoed into the record):
one leg for the single committed AW-49 tap case,
`temple__seq-notes-coverage-v1`, comparing the committed
`reports/sxt-028a/fixtures/temple__seq-notes-coverage-v1-aw49-taps.npz`
(sha256 `8607b1c9…`, matches its sidecar) with a fresh render on the rebuilt
oracle through the unchanged `tools/render_aw49_reference.py`. The fresh
capture is committed beside this record (`fixtures/`, sha256 `57eb22d2…`)
and `tests/test_sxt565.py` re-derives the verdicts from the two committed
captures.

Seeds: committed `fpdL = 3743126674`, fresh `fpdL = 3247846913` (not equal).
Render structure equal in every compared field (8,925 tapped blocks, 375
settle blocks, 8,550 render blocks, same preset blob, one `fpd` record each,
`aw_slot_record_counts` `{'4-49': 8925, '7-42': 8925}` on both).

Per array (`artifacts/gate-aw49.json` → `arrays`), seed classes separate:

| array | class | compared | identity | max abs diff |
|---|---|---|---|---|
| `countM` | seed-independent | 285,600 samples (whole render) | **IDENTICAL** | 0 |
| `countI` | seed-independent | first 32,768 samples (the committed window) | **IDENTICAL** | 0 |
| `vibM` | seed-dependent | whole render | DIFFERS (seed-dependent class) | 5.99 |
| `oldfpd` | seed-dependent | first 32,768 | DIFFERS (seed-dependent class) | 3.06e-2 |
| `gal_in` | seed-dependent | 8,925 × 32 × 2 | DIFFERS (seed-dependent class) | 5.12e-1 |
| `gal_out` | seed-dependent | 8,925 × 32 × 2 | DIFFERS (seed-dependent class) | 1.12e-1 |
| `iirAL`, `iirBL`, `fbAL`, `fbAR` | seed-dependent | first 32,768 | DIFFERS (seed-dependent class) | ≤ 1.57e-1 |

Seed-independent legs (all bit-identical, byte-compared): `countM` whole
render; `countI` window; the first vibrato wrap at sample **60** in both
captures; `vibM` through that wrap; `oldfpd` before it (the constructor value);
`gal_in` / `gal_out` over the 375 settle blocks (exactly zero in both).

Capture invariants, evaluated on BOTH captures and holding on both: dtypes
and frame consistency; the `countM` counter schedule; the constructor state
in the first captured sample; every wrap landing on exactly `0.0`; the
post-wrap `oldfpd` equal to `0.4294967295 + fpdL × 6.18e-11` bit for bit for
the capture's own recorded seed (`0.6608219579532` committed,
`0.6302136687234` fresh); the converged vibrato recurrence on samples
30,000–32,000 with one drift (residual `0.0` committed, `1.1e-16` fresh,
bound `1e-12`); that drift within the float32 lag bound of the fixture's
declared modulation parameter (`5.2758946e-5` vs nominal `5.2758846e-5` in
both captures, relative `1.9e-6`, bound `1.5e-4`). The two captures' drift
estimates differ by `3.0e-16` absolute, the quantization of a `3e-5` step on
the `4.4e-16` ulp grid of a phase near 3.1 — not a build difference. The
second wrap is seed-dependent as expected (committed 180,675; fresh 189,428:
the smaller fresh post-wrap `oldfpd` advances the phase more slowly).

**Verdict.** `seed_independent`: **PASS**. `bit_for_bit`: **FAIL (named
difference: seed-dependent class only)**. The named difference is the
wall-clock seeding DR-0006 records: the Galactic seeds come from the
`srand(time(nullptr))` stream and the Temple carrier's voices are themselves
non-repeatable across instances, so no two renders — including two renders of
one build — share those eight arrays. It is recorded as a difference and
never as a match.

Model-conditioned leg (the unchanged frozen model and comparator,
`tools/compare_aw49_reference.run`, driven with the taps): fresh capture
**PASS (PENDING-FREEZE)**, `max_abs 4.1e-7`, `rms_rel −113.007 dB`,
`spectral_corr 0.99999999985`, `countM_agree`; the same comparator on the
committed capture under the same current model (`model_frozen_revision`
`569bff13…`): **PASS**, `max_abs 5.0e-7`, `rms_rel −113.080 dB`. The
committed compare record (`−113.061 dB`, model revision `1901510e…`, stale
per #270) is a reference only and was not rewritten. This comparator run on
the committed capture is a gate input, not a re-grade.

**DSP neutrality** (DR-0005/0006, the render tool's own gate, all true):
probe deterministic taps-off ×2; taps-on == taps-off; cross-build against the
vanilla `build-py311` tree. Independently, the gate's `probe` subcommand
rendered the deterministic injected-AW49 carrier on the rebuilt build with
taps on, with taps off, and on the vanilla prebuilt
(`1.4.HEAD.58914e59c`): all three buffers have sha256 `0a59f071…72eb`.

**Negative controls** (each must fail the check it targets; all detected):
`countM` perturbed; `vibM` shifted one sample late; `vibM` shifted one sample
early (the dump placed before the phase update); post-wrap `oldfpd` tampered;
wrong seed recorded; `countI` perturbed; signal before onset; truncated
capture — and on the model-conditioned leg, `gal_out` perturbed by 0.01
(comparator **FAIL**, `rms_rel −4.7 dB`) and `vibM` one sample early. The
last one is worth stating: the comparator's proposed budgets still **PASS**
that shifted stream (`max_abs 2.2e-5 ≤ 1e-3`, `rms_rel −70.8 dB ≤ −50 dB`); the
gate resolves it only through its 20 dB class window against the clean leg
(`−112.1 dB`), which is why the rule is that window and not the budgets.

## 5. Equivalence gate — `sxt028c-tap` (Chorus)

The committed SXT-028c fixtures are deterministic (3× bit-identical gate), so
the gate is bit-exact: fresh renders of the six fixtures
(`fmcombo`, `fmtwang2`, `alienappears` × `seq-notes-coverage-v1`,
`seq-poly-8-v1`) through the unchanged `tools/render_chorus_fixtures.py`
must reproduce the committed wet and dry WAV sha256 values, recomputed from
the bytes on disk. **PASS, 6/6**, three ways: on the rebuilt `sxt028c-tap`
build with taps on (`SXT028C_TAP_DIR` set), with taps off (variable unset),
and on the vanilla prebuilt (`1.4.HEAD.58914e59c`). The fresh 3× determinism
gate held on every fixture. This closes the gap `reports/SXT-028c/EVIDENCE.md`
section 3 recorded as unverified for the lost build ("a fresh re-render of
the fixtures on the `sxt028c-tap` build") — for the rebuilt build only.

The rebuilt Chorus tap was live during the taps-on renders: the retained
stream of one fixture (`artifacts/chorus-tap-stream-framing.json`) parses
with zero leftover bytes — 71,100 control records (tag 3, 36 bytes: slot 1,
voices 0–3, per voice the LFO phase, the lag target and the `rate`/`lfoout`
it was built from; init phases 0, 1/3, 2/3, 0) over 17,775 blocks, and
2,275,200 per-sample lagged delay-time records (tag 4, 20 bytes: slot, voice,
sample-in-block 0–31, `time[j].v`).

Negative controls (both detected): one bit flipped in a wet WAV with the
sidecar untouched; a sidecar claiming a wrong hash with the right bytes.

## 6. What this record does NOT establish

- Any fidelity, preset-support or musical-quality claim; no human listening;
  no budget is frozen by anything here.
- That the rebuilt oracles are the lost originals, or that they would render
  the other five AW-49 cases identically to them: the five cases have no
  committed taps and were not rendered here.
- Bit-for-bit equivalence of the seed-dependent AW-49 arrays with the
  committed capture — a **named difference**, by mechanism.
- Any distribution-licence determination; the prebuilts are private,
  GPL-3.0-or-later, and stored in the broker only.
- Cross-host reproducibility of either build.
- That #270 item (1) or #305 is unblocked: their park records are untouched.
  The gate result is recorded; the follow-up step decides.

## 7. Reproduce

```sh
# anywhere (identities, store pins, the AW-49 comparison from the two committed captures, live controls)
python3 -m pytest -q tests/test_sxt565.py tests/test_sxt028a.py tests/test_sxt028c.py
python3 tools/check_artifact_manifests.py                 # store pins (existence: klt artifact verify <manifest>)

# oracle host with the pinned checkout (see oracle/README.md, "Rebuilt tap oracles")
python3 oracle/sxt028a-tap/apply_tap_patch.py --commit && oracle/sxt028a-tap/build.sh
python3 oracle/sxt028c-tap/apply_tap_patch.py --commit && oracle/sxt028c-tap/build.sh
python3 oracle/tap_oracle_provenance.py sxt028a-tap --out <json>      # per variant
python3 oracle/sxt565_equivalence_gate.py aw49   --fresh-dir <tapped render dir> --out <json>
python3 oracle/sxt565_equivalence_gate.py chorus --fresh-dir <taps-on> --taps-off-dir <taps-off> \
    --baseline-dir <vanilla renders> --out <json>
```

Stored raw bytes (not committed;
`manifests/artifacts/sxt-565-gate-2026-12-27.manifest.json`, 35 objects,
verified in the broker by `klt artifact verify`): the full build transcripts
including the superseded builds, the fresh AW-49 wet WAV, raw tap streams of
both taps, the three neutrality probe records, the overlay-install render, and
the fresh Chorus sidecars. The Chorus WAVs themselves are **not** stored: they
are byte-identical to the committed `reports/SXT-028c/fixtures/*.wav`, which
is the gate result, and the store never holds committed bytes. (The 12
Chorus WAV byte-streams were uploaded before that rule rejected them; they
are referenced by no committed manifest, the broker has no delete operation,
and they carry nothing that is not already in git.)
