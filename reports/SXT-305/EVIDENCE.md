# SXT-305 evidence record — the rebuilt `sxt028c-tap` oracle reaches a fresh dispatch worker

Issue: #305 · Serves: #94 (its re-render hash pair; that re-grade stays
BLOCKED on #888) · Date: 2026-12-27 · Builder host: `loom-crew-8` (Ubuntu
24.04.5 dispatch worker, Linux 7.0.0-44, x86_64; the oracle runtime is the
SXT-010 pin: CPython 3.11.16 / numpy 1.26.4 per `oracle/manifest.json`)

Operator decisions carried out: 2026-10-08 (owner vote, option (a) — a
private prebuilt tap artifact in the private store) and 2026-11-04 (r5-q85
option 1 — the exact `21056f91…` build cannot be recovered; the oracle leg
waits on the source rebuild under a new recorded identity, gated on
equivalence: #565, PR #883). This record verifies **that rebuilt identity**
through the owner-selected route.

**Claim discipline.** This record advances one thing: *availability*. A
fresh dispatch worker with no oracle installed can, through
`oracle/fetch_tap_prebuilt.sh sxt028c-tap`, acquire the rebuilt
`sxt028c-tap` overlay from the fleet artifact broker, verify its identity
several independent ways, import it at 48 kHz, and start #94's unchanged
render procedure against it; and the transport refuses — with the refusal
holding — an incorrect hash, a baseline-only build and a wrong-tap build. It
establishes **no** re-grade: nothing under `reports/SXT-028c/` is edited, no
`leaf-verification.json` pin moves, and the rebuilt build is not the oracle
of record for any re-grade until the owner ratifies the DR-0006 amendment
(#888). It makes no fidelity, preset-support, musical-quality or
distribution-licence claim, and the rebuilt build is **not** the lost
original.

## Headline results

| Claim | Status | Evidence |
|---|---|---|
| Fresh worker (no `~/.cache/gf180-surge-oracle/`) installs the #232 vanilla root | **PASS** | `artifacts/transcripts/01-vanilla-install.txt` |
| `oracle/fetch_tap_prebuilt.sh sxt028c-tap` fetches from the broker and installs the overlay; engine reports `1.4.sxt028c-tap.dae1aee0` at 48 kHz | **PASS** | `artifacts/transcripts/02-tap-overlay-install.txt` |
| Installed identity agrees with `oracle/manifest.json` independently of the transport: tarball sha256 and size, module sha256 `bb5ca185…`, BUILDINFO | **PASS** | `artifacts/transcripts/03-identity.txt`, `artifacts/live-verification.json` |
| Checkable source/header provenance alongside the binary: committed generator `5c19a981…` emits header `090be70c…` = BUILDINFO = provenance record; parent is the pin; one commit on top | **PASS** (the BUILDINFO's generator digest `50fc6f03…` is the pre-rename one, reconciled in the provenance record's `build.note`) | `artifacts/transcripts/03-identity.txt`, `reports/SXT-565/artifacts/tap-build-provenance-sxt028c-tap.json` |
| #94's unchanged `tools/render_chorus_fixtures.py` runs against the overlay; every sidecar names the rebuilt build; 3× bit-identical | **PASS** | `artifacts/transcripts/05-render-smoke.txt` |
| Smoke output reproduces the committed SXT-028c WAV sha256s (12/12) — an observation, not a re-grade | **PASS** (observation on this host only) | `artifacts/transcripts/05-render-smoke.txt` |
| Transport refuses an incorrect artifact hash, before unpacking | **PASS** | `artifacts/negative-controls.json` `NC-T1` |
| Transport refuses a baseline-only build and a wrong-tap build, and the refusal holds (nothing loadable left) | **PASS** — after this change; **FAIL** on origin/main's transport, which left the refused module loadable | `artifacts/negative-controls.json` `NC-T2`, `NC-T3`, `NC-T2b`, `NC-T3b`, `PRE-FIX NC-T2`, `PRE-FIX NC-T3` |
| Baseline oracle path and its drift gate untouched | **PASS** | `artifacts/transcripts/06-baseline-preserved.txt` |
| Hermetic transport tests (15) and the #565 suite (14) | **PASS** | `tests/test_sxt305.py`, `tests/test_sxt565.py` |
| #94's re-render hash pair of record (the re-grade) | **BLOCKED** — on #888 (DR-0006 amendment ratification); #94's hold re-tracked from #305 to #888, not released | #888, #94 |

## 1. The gap, and what now fills it

#305 was filed when the `sxt028c-tap` commit `21056f915a214…` (header
`556581c6…`, version `1.4.sxt028c-tap.21056f915`) was reachable from
nowhere a dispatch worker could fetch. The operator ruled on 2026-11-04 that
this exact build cannot be met — it existed only in a checkout that was not
recovered — and replaced the requirement with the source rebuild under a new
recorded identity (#565). PR #883 landed that rebuild, its private prebuilt,
and `oracle/fetch_tap_prebuilt.sh`; its PR body records the consumer path as
verified for `sxt028a-tap` on a scratch copy of the vanilla root, not for
`sxt028c-tap` on a fresh worker, and the transport's refusal paths beyond
"no manifest entry" were untested.

The identity this record verifies is therefore the rebuilt one, and it is
pinned — not described — by `oracle/manifest.json` →
`prebuilt_tap.sxt028c-tap.linux-x86_64`: artifact
`surge-oracle-tap-sxt028c-tap-dae1aee08e8292bc1f879a75915ce0e379437499-linux-x86_64.tar.gz`
(sha256 `036704cc…`, 3 877 036 bytes), tap commit `dae1aee0…` (single commit
on the pin `58914e59…`), version string `1.4.sxt028c-tap.dae1aee0`, module
sha256 `bb5ca185…`. The lost original's identity is kept in
`artifacts/live-verification.json` → `identity.lost_original` and asserted
different from the rebuilt one by `tests/test_sxt305.py`.

## 2. The route as executed on a fresh worker

Every step below ran on `loom-crew-8`, which had no
`~/.cache/gf180-surge-oracle/` before step 01. The environment variables the
worker already carries are `ORACLE_PREBUILT_URL` (local private store
directory) and `KLT_ARTIFACT_BROKER`; neither value enters this repository.

| Step | Command | Outcome | Transcript |
|---|---|---|---|
| 01 | `oracle/fetch-and-build.sh --prebuilt` | sha256 `d2cc7029…` matches; per-user CPython 3.11.16 + venv; vanilla engine reports `1.4.HEAD.58914e59c`, sr 48000, block 32; exit 0 | `artifacts/transcripts/01-vanilla-install.txt` |
| 02 | `oracle/fetch_tap_prebuilt.sh sxt028c-tap` | `klt artifact get` from the broker; archive sha256 matches; member list is the two files; module digest and BUILDINFO agree with the manifest; engine reports `1.4.sxt028c-tap.dae1aee0`, sr 48000, block 32; exit 0 | `artifacts/transcripts/02-tap-overlay-install.txt` |
| 03 | `tar -tzf`, `sha256sum`, `cat BUILDINFO`, generator `--print-header-sha256` | every value equals the manifest or the provenance record; vanilla module `55c216e6…` untouched | `artifacts/transcripts/03-identity.txt` |
| 05 | `ORACLE_BUILD_DIR_REL=build-py311-sxt028c-tap $ORACLE_PYTHON tools/render_chorus_fixtures.py --out-dir <scratch> --presets fmcombo,fmtwang2,alienappears` | runs to completion in 3 s; six fixtures × wet/dry; one distinct engine identity in all sidecars; 12/12 sha256 equal the committed fixtures; exit 0 | `artifacts/transcripts/05-render-smoke.txt` |
| 06 | `git diff --quiet origin/main` on the baseline files; `fetch-and-build.sh --prebuilt` re-run; `oracle_common.import_surgepy()` with and without `ORACLE_BUILD_DIR_REL` | baseline files byte-identical; installer idempotent; default selection loads the vanilla engine `55c216e6…`, explicit selection the tap engine `bb5ca185…` | `artifacts/transcripts/06-baseline-preserved.txt` |

Step 05 is #94's procedure, unchanged (`tools/render_chorus_fixtures.py`,
`oracle/oracle_common.py`, `tools/render_fx_fixtures.py` byte-identical to
`origin/main`), with its output directed outside the repository. It shows the
procedure starts and completes with the right identity. The sha256
agreement it happens to produce is recorded as an **observation** on one
host — the build host was `loom-crew-10`, this render host `loom-crew-8`,
same OS class, same binary — and is not a repeatability measurement, not a
cross-platform statement, and not #94's hash pair.

## 3. What the transport refuses, and the defect this found

`artifacts/negative-controls.json` holds thirteen controls; each ran in an
isolated `ORACLE_PREBUILT_ROOT` (venv and CPython symlinked from the real
per-user install; the vanilla `build-py311/` and `resources/` deliberately
not linked, so whatever the transport leaves behind is exactly the overlay's
own files) with a control manifest and a crafted overlay whose pinned sha256
is the crafted archive's own, so that each control reaches exactly the check
it targets. "Left loadable" is what a later
`ORACLE_BUILD_DIR_REL=build-py311-sxt028c-tap` would then load.

| Control | Archive contents vs. its pin | Transport (this change) refuses at | Left loadable |
|---|---|---|---|
| `NC-P1` genuine | the real artifact | — (installs; `dae1aee0`, `bb5ca185…`) | n/a |
| `NC-T1` incorrect hash | pin perturbed; the real broker serves the genuine artifact | archive sha256, before unpacking; download deleted | no |
| `NC-T2` baseline-only | vanilla module under the tap build dir; genuine pins | unpacked module digest, before the import | no |
| `NC-T3` wrong tap | `sxt028a-tap` module under the `sxt028c-tap` build dir | unpacked module digest | no |
| `NC-T2b` baseline-only, digest pin subverted | as T2, with the manifest's `surgepy_sha256` and the BUILDINFO made to agree with the wrong module | the engine's own version string: `engine reports '1.4.HEAD.58914e59c'` | no |
| `NC-T3b` wrong tap, digest pin subverted | as T3, likewise | `engine reports '1.4.sxt028a-tap.bc7f8695'` | no |
| `NC-T6` BUILDINFO disagrees | genuine module; BUILDINFO names another tap commit | BUILDINFO ↔ manifest | no |
| `NC-T4` unexpected member | genuine module plus a shadowing `surgepy.py` | member allow-list, before unpacking | no |
| `NC-T5` second install | the real artifact, again | already-installed guard; first install's bytes unchanged | n/a |

**The defect.** The same controls against `origin/main`'s transport bytes
(`PRE-FIX NC-T2`, `PRE-FIX NC-T3`, `artifacts/transcripts/controls/pre-fix-transport/`)
were refused — the version-string check did fire — but the refused module
stayed installed and **loadable** under `build-py311-sxt028c-tap`, while
the message read "(not installed as the oracle)". The two cases #305 names
("a baseline-only or wrong-tap build") are exactly the ones where the
refusal did not hold. `oracle/fetch_tap_prebuilt.sh` now removes the overlay
on every refusal after unpacking begins, and adds two independent checks
before the engine is loaded at all (the unpacked module's digest against the
manifest's `surgepy_sha256`, and the shipped BUILDINFO against the
manifest's identity fields), a 48 kHz assert, a refusal when the store
client returns without the artifact, and a closing hint that no longer
credits `tools/render_aw49_reference.py` with selecting the `sxt028c-tap`
build. `oracle/` is neither byte-frozen nor item-9 inventoried;
`oracle/fetch-and-build.sh`, `oracle/manifest.json` and
`oracle/oracle_common.py` are untouched.

`tests/test_sxt305.py` reproduces all of this hermetically — the engine is a
test double whose "module" is a JSON blob naming the identity it reports —
including a control with the rollback neutered, which shows the pre-#305
behaviour and that the removal assertion is what detects it.

## 4. What this does not establish, and the gate that remains

- **#94's re-grade is BLOCKED on #888.** The DR-0006 amendment (2026-12-27)
  is PROPOSED: until the owner ratifies it, no re-grade uses the rebuilt
  oracle. #94's hold is re-tracked from #305 to #888 — availability is no
  longer what blocks it; authorization is. #94 stays open and owns its hash
  pair, its corrupted-render control transcript and the surgical re-pin of
  `reports/coverage-v1/leaf-verification.json`.
- The lost original's identity is not recovered and never will be by this
  route; the rebuilt build is a different generator, header and commit.
- Nothing about cross-host or cross-platform repeatability, or about the
  `sxt028a-tap` consumer path on this host (verified by the #565 builder on
  a scratch root; not re-run here).
- Nothing about fidelity, preset support, musical quality or the
  distribution licence.

## 5. Reproduce

```sh
ORACLE_PREBUILT_URL=<private store> oracle/fetch-and-build.sh --prebuilt    # 01
oracle/fetch_tap_prebuilt.sh sxt028c-tap                                    # 02  (needs $KLT_ARTIFACT_BROKER)
export ORACLE_SURGE_DIR=~/.cache/gf180-surge-oracle/58914e59c608ed4384ba6002e44c3465c58b2e71/linux-x86_64
export ORACLE_PYTHON=~/.cache/gf180-surge-oracle/58914e59c608ed4384ba6002e44c3465c58b2e71/venv/bin/python
export LD_LIBRARY_PATH=~/.cache/gf180-surge-oracle/58914e59c608ed4384ba6002e44c3465c58b2e71/cpython-3.11.16/lib
export ORACLE_BUILD_DIR_REL=build-py311-sxt028c-tap
"$ORACLE_PYTHON" tools/render_chorus_fixtures.py --out-dir <scratch> --presets fmcombo,fmtwang2,alienappears   # 05
python3 -m pytest -q tests/test_sxt305.py tests/test_sxt565.py               # hermetic transport + #565 pins
```

The control driver is not committed (it is a scratch script); the committed
transcripts record the control manifest pins, the crafted archive's sha256,
the transport's output, the exit status and exactly what was left on disk
for each control, and `tests/test_sxt305.py` re-derives every refusal
hermetically.

## 6. Bookkeeping

- `tests/test_sxt305.py` is a new item-9 inventory path: the envelope was
  re-attested by the documented surgical count-moving procedure
  (`docs/byte-frozen-sources.md`), reproduced under the pinned
  `klayout-tools==0.8.0` with `klt signoff --attest 9 --inventory
  signoff/t1-item9-inventory.json --check signoff/t1-item9-attestation.json`.
- `docs/numpy-stamp-inventory.md` gains one row (the runtime stamp in this
  file and the quoted BUILDINFO in transcript 03): historical provenance,
  never re-checked.
- No live pin is added: `oracle/fetch_tap_prebuilt.sh` is pinned by
  behaviour in `tests/test_sxt305.py`, and the script digest in
  `artifacts/live-verification.json` → `transport.script_sha256_at_transcript`
  is a historical provenance stamp, not a live one.
- `docs/byte-frozen-sources.json` is unchanged: no pinned file was edited
  (`tests/test_byte_frozen_sources.py` passes).
