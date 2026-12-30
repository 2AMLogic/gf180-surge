# Native oracle (SXT-010)

This directory pins and drives the **external** native Surge XT oracle — the
executable sound reference for the whole project. The engine (GPL-3.0-or-later)
is *not* part of this repository; only pins, harness scripts, and evidence are.

## Layout

| File | Role |
|---|---|
| `manifest.json` | Machine-readable pin: engine commit, all submodule SHAs, toolchain, 48 kHz runtime, scheduling/reset/tuning/randomness semantics, environment identity. |
| `fetch-and-build.sh` | Drift gate: refuses engine HEAD drift, any submodule SHA drift, dirty engine trees, then configures and builds `surgepy` + `surge-testrunner` and smoke-imports the binding. |
| `oracle_common.py` | Shared harness helpers (pinned-python re-exec, engine env, blob SHA-1 verification, WAV writer). |
| `run_load_report.py` | Loads all 3,561 census entries into the pinned engine at 48 kHz; writes `reports/sxt-010/load-report.csv` and `load-summary.json`. |
| `capture_first_note.py` | Renders one note of a simple factory preset through the real engine; writes `reports/sxt-010/first-capture/`. |
| `sxt028a-tap/`, `sxt028c-tap/` | The DR-0006 / DR-0007 tap instrumentation as **original generator scripts** (rebuilt under #565): `apply_tap_patch.py` patches a clean pinned checkout on a single-commit branch; `build.sh` / `build.json` rebuild it. |
| `sxt372-effect-tap/` | The DR-0022 effect-input observation tap (leg E of the settle-boundary audit, #372/#444): `apply_tap_patch.py` (generator), `build_identity.py` (writes the checkout's `BUILDINFO.json`), `capture_effect_tap.py` (renders the audited `sxt372-effect-tap-v3` bundles and the neutrality record), `build.sh` / `build.json`. |
| `build_tap_oracle.sh` | Builds one tap oracle from pin + generator (SXT-307 method: Release, `-j2`, private sysroot, nothing host-wide). |
| `tap_oracle_provenance.py`, `package_tap_prebuilt.py`, `fetch_tap_prebuilt.sh` | Record a tap build's identity, package its compiled output as a private prebuilt overlay, and install that overlay from the fleet artifact broker. |
| `sxt565_equivalence_gate.py` | The #565 equivalence gate: a rebuilt tap oracle against the committed tap evidence, with its negative controls. |

## Reproduce

```sh
# 1. Engine checkout (external, GPL — kept out of this repo)
# (default location: oracle/build/surge, git-ignored; override with ORACLE_SURGE_DIR)
git clone --recurse-submodules https://github.com/surge-synthesizer/surge \
    oracle/build/surge
git -C oracle/build/surge checkout 58914e59c608ed4384ba6002e44c3465c58b2e71
git -C oracle/build/surge submodule update --init --recursive

# 2. Verify pins and build (any drift aborts with a clear error)
oracle/fetch-and-build.sh            # add --verify-only to stop after verification

# 3. Load report over the whole census (3,561 entries, 48 kHz)
oracle/run_load_report.py

# 4. First-note capture (own render, mono 16-bit, ~2 s)
oracle/capture_first_note.py
```

Environment overrides: `ORACLE_SURGE_DIR`, `ORACLE_MANIFEST`,
`ORACLE_PYTHON`, `ORACLE_BUILD_DIR`, `ORACLE_JOBS` (see `fetch-and-build.sh`).

### Binding resolution and provenance (#436)

`oracle_common.import_surgepy()` no longer relies on `sys.path`. It loads the
native extension explicitly from `$ORACLE_SURGE_DIR/$ORACLE_BUILD_DIR_REL/src/surge-python/`
(source build, manifest-declared Linux prebuilt, or an explicitly selected tap
build such as `build-py311-aw49`; any platform-supported extension suffix).
It raises `OracleBindingError` (an `ImportError`) before any engine exists if
the directory has no native candidate, more than one, a `surgepy.py` stub, a
candidate whose real path escapes the directory, or a candidate that fails to
load. An already-imported `surgepy` is reused only if it was loaded by the
extension loader from that same canonical file; a module of any other origin,
or a changed build selection, refuses (no in-process native reload).
This does not replace the provisioning checks in `fetch-and-build.sh`, and
independent loaders (e.g. `tools/render_aw49_reference.py`) are not covered.

`oracle_common.binding_provenance(module)` returns `module_path`,
`module_sha256` and `build_dir` for a validated module. Only
`capture_first_note.py` records it, as an additive top-level `oracle_binding`
object in newly emitted `first-note.json`; older records without it stay valid
and are never backfilled. The digest identifies the loaded binary only and is
not proof of the engine source commit. Other metadata writers are unchanged.

### Prebuilt oracle (dispatch workers, #232)

Where building is impractical (a dispatch worker, or a Builder turn), install
the private prebuilt artifact pinned in `oracle/manifest.json` under
`prebuilt.<platform>` instead. It is an internal build of the same pinned
engine, stored privately and never committed (the engine is GPL).

```sh
ORACLE_PREBUILT_URL=<private store> oracle/fetch-and-build.sh --prebuilt   # or ORACLE_PREBUILT=1
# prints the three exports to use it:
#   ORACLE_SURGE_DIR=~/.cache/gf180-surge-oracle/<commit>/<platform>
#   ORACLE_PYTHON=~/.cache/gf180-surge-oracle/<commit>/venv/bin/python
#   LD_LIBRARY_PATH=~/.cache/gf180-surge-oracle/<commit>/cpython-3.11.16/lib
"$ORACLE_PYTHON" fixtures/render_mw_fixture.py --sequence seq-modwheel-v1 --out-dir /tmp/check
```

- The artifact's sha256 is checked against the manifest **before** it is
  unpacked; a mismatch refuses (exit 2) and nothing is installed.
- Everything installs per user: CPython 3.11.16 from python-build-standalone
  (itself sha256-pinned) and numpy 1.26.4. No system packages and no host-wide
  Python changes.
- With no `prebuilt` entry for the platform, the script falls back to the
  from-source build above.
- `ORACLE_PREBUILT_URL` may be a directory, a file path, or an `https://`
  base. `ORACLE_PREBUILT_ROOT` overrides the install root.
- Verified 2026-10-01 on both dispatch workers: SXT-035's
  `reference-seq-modwheel-v1` re-renders byte-identically to the committed
  WAV (sha256 `cdc6dd7b…d2002`).

### LP 24 dB full-engine tap (#307, DR-0020)

A separate, **externally** patched build of the same pin observes the LP24 filter
unit (`decision-records/0020-lp24-full-engine-tap.md`). It is not the prebuilt
above (that one is vanilla and compiled-only) and is never committed or
distributed; the patch and tree live on the oracle host and only hashes are
recorded (`reports/SXT-307/artifacts/tap-build-provenance.json`).
`tools/render_lp24_tap_reference.py` needs `ORACLE_TAP_SURGEPY_DIR`,
`ORACLE_BASE_SURGEPY_DIR` and `ORACLE_SURGE_DIR` and refuses (exit 3) without them.

### Rebuilt tap oracles: `sxt028a-tap` and `sxt028c-tap` (#565, DR-0006)

The original DR-0006 (AW-49 Galactic) and DR-0007 (Chorus) tap builds existed
only in a departed maintainer's checkout. Under #565 they are re-derived from
the reachable pin as **original generator scripts** and rebuilt; the evidence
record is `reports/SXT-565/EVIDENCE.md`. Licence route: only an original
script (Apache-2.0) is committed. It writes an original tap header and
inserts original call lines located by short functional anchors; built into
the engine they become part of the GPL-3.0-or-later work, which Apache-2.0
permits. No other Surge code is committed.

```sh
# 1. Rebuild from pin + generator (external checkout; GPL; never in this repo)
git clone --recurse-submodules https://github.com/surge-synthesizer/surge oracle/build/surge
git -C oracle/build/surge checkout 58914e59c608ed4384ba6002e44c3465c58b2e71
git -C oracle/build/surge submodule update --init --recursive
oracle/fetch-and-build.sh --verify-only                 # pin + submodule gate
python3 oracle/sxt028a-tap/apply_tap_patch.py --commit  # --engine-dir / $ORACLE_SURGE_DIR
export ORACLE_SURGE_DIR="$PWD/oracle/build/surge" ORACLE_PYTHON=<CPython 3.11 with numpy 1.26.4>
export ORACLE_SYSROOT=<private dpkg -x sysroot with the X11/ALSA/curl -dev headers>
oracle/sxt028a-tap/build.sh        # -> <engine>/build-py311-aw49, version 1.4.sxt028a-tap.<commit>
# (the same with oracle/sxt028c-tap/; -> build-py311-sxt028c-tap)

# 2. Use the private prebuilt overlay instead of building (broker, never public)
ORACLE_PREBUILT_URL=<private store> oracle/fetch-and-build.sh --prebuilt   # vanilla root first
oracle/fetch_tap_prebuilt.sh sxt028a-tap            # -> build-py311-aw49
oracle/fetch_tap_prebuilt.sh sxt028c-tap            # -> build-py311-sxt028c-tap (the #94 Chorus re-render build)
# both verified by archive sha256, member list, unpacked module digest, BUILDINFO, the
# engine's own version string and 48 kHz; a refused overlay is removed again (#305)

# 3. The equivalence gate and its negative controls
python3 oracle/sxt565_equivalence_gate.py aw49   --fresh-dir <tapped render dir> --out <json>
python3 oracle/sxt565_equivalence_gate.py chorus --fresh-dir <taps-on> --taps-off-dir <taps-off> --out <json>
```

- The generator refuses any tree that is not exactly at the pin with a clean
  working tree, requires every anchor to occur exactly once, and verifies
  that the resulting branch is one commit whose diff touches only the tap
  header and the instrumented files. The tap is enabled only when
  `SXT028A_TAP_DIR` / `SXT028C_TAP_DIR` names a directory.
- The prebuilts are pinned in `oracle/manifest.json` under
  `prebuilt_tap.<variant>.linux-x86_64`: artifact name (the tap commit),
  sha256, size and the broker `artifact:` URI held in
  `manifests/artifacts/surge-oracle-tap-prebuilt-<variant>.manifest.json`.
  The overlay adds the tap build directory to the vanilla install root; it
  never replaces the vanilla `build-py311/` or `resources/`, and the baseline
  pin and drift gate of `fetch-and-build.sh` are untouched. Selection is
  explicit by variant (`tools/render_aw49_reference.py` selects
  `build-py311-aw49` by default; nothing selects `build-py311-sxt028c-tap`
  by default — `tools/render_chorus_fixtures.py` and every other tool take
  `ORACLE_BUILD_DIR_REL=build-py311-sxt028c-tap`).
- `fetch_tap_prebuilt.sh` fails closed, exit 2, and a refusal holds: before
  unpacking it checks the archive sha256 against the manifest (a mismatch
  deletes the download) and the member list against exactly the two files;
  before the engine is loaded it checks the unpacked module's sha256 against
  the manifest's `surgepy_sha256` and the shipped `BUILDINFO-<variant>.json`
  against the manifest's `engine_commit` / `tap_branch_commit` /
  `tap_version_string` / `surgepy_sha256`; through the engine it checks the
  version string, the load origin and 48 kHz. Any refusal after unpacking
  has begun removes the overlay, so a baseline-only or wrong-tap build is
  never left under the build directory a later `ORACLE_BUILD_DIR_REL` would
  load; a second install refuses to overwrite. The refusals are exercised
  hermetically by `tests/test_sxt305.py` and were demonstrated live on a
  fresh dispatch worker (`reports/SXT-305/EVIDENCE.md`, which also records
  the pre-#305 behaviour this replaced).
- A rebuilt oracle is not the oracle of record for any re-grade until
  DR-0006's amendment is ratified (#888); see `reports/SXT-565/EVIDENCE.md`
  for the gate result and what it does not establish. Availability of the
  `sxt028c-tap` overlay to a fresh worker is recorded separately in
  `reports/SXT-305/EVIDENCE.md`; that record establishes availability only.

### Effect-input observation tap: `sxt372-effect-tap` (#372/#444, DR-0022)

The leg-E observation build of the settle-boundary audit: the pin plus ONE
observation-only commit that records, per effect instance and per block, the
block the effect received and left and whether its `process()` ran
(`Effect::process_ringout`, the ring-out gate). Same licence route as the
rebuilt tap oracles: only an original generator is committed.

```sh
# 1. Build from the public pin (external checkout; GPL; never in this repo)
git clone --recurse-submodules https://github.com/surge-synthesizer/surge <engine>
git -C <engine> checkout 58914e59c608ed4384ba6002e44c3465c58b2e71
git -C <engine> submodule update --init --recursive
ORACLE_SURGE_DIR=<engine> oracle/fetch-and-build.sh --verify-only   # pin + submodule gate
ORACLE_SURGE_DIR=<engine> python3 oracle/sxt372-effect-tap/apply_tap_patch.py --commit
ORACLE_PREBUILT_URL=<private store> oracle/fetch-and-build.sh --prebuilt  # CPython 3.11 + vanilla root
export ORACLE_SURGE_DIR=<engine> ORACLE_BUILD_DIR_REL=build-py311-sxt372-effect-tap
export ORACLE_PYTHON=~/.cache/gf180-surge-oracle/<pin>/venv/bin/python
export ORACLE_SYSROOT=<private dpkg -x sysroot with the X11/ALSA/curl -dev headers>
oracle/sxt372-effect-tap/build.sh   # -> <engine>/BUILDINFO.json (kind effect-tap), version 1.4.sxt372-effect-tap.<commit>

# 2. Capture. The unpatched leg uses the vanilla prebuilt by default.
# --vanilla-dir also accepts a clean source checkout with a build-py311 on the same pin.
"$ORACLE_PYTHON" oracle/sxt372-effect-tap/capture_effect_tap.py --out <dir> [--carrier slug__seq]   # pilot first
"$ORACLE_PYTHON" oracle/sxt372-effect-tap/capture_effect_tap.py --out <dir> --check               # audit's leg-E preview

# 3. The audit (tap OFF: SXT372_TAP_DIR unset) with the bundles as leg-E input
unset SXT372_TAP_DIR
"$ORACLE_PYTHON" tools/audit_effect_settle_boundaries.py run --out <distinct dir> --tap-bundles <dir>
```

- `apply_tap_patch.py` refuses any tree not exactly at the pin with a clean
  tree, requires each anchor to occur exactly once, and verifies the branch
  is one commit whose diff touches only the header and the two edited files;
  `--commit` prints the patch sha256 of `git diff <pin> HEAD`.
- `build_identity.py` (called by the build script; `--check` re-verifies)
  refuses unless the checkout is one clean commit on the pin whose diff is
  exactly the tap, whose header is the generator's, whose submodules are at
  the manifest pins, and whose engine names its own HEAD; it writes
  `BUILDINFO.json` with the `effect_tap` identity.
- `tools/audit_effect_settle_boundaries.py` re-derives that identity live
  (`oracle_identity` / `oracle_status`: the version string must name the tap
  commit, the loaded module the recorded sha256) before `tap_availability`
  reports AVAILABLE. The tap is enabled only when `SXT372_TAP_DIR` names a
  directory. Evidence of the first application: `reports/SXT-372/`.

### Controlled effect replay (leg R, DR-0023)

Leg R uses a separate generated build. It needs a clean external checkout at
the manifest pin with all submodules initialized, the CPython 3.11.16 /
NumPy 1.26.4 runtime and an unpatched comparison build. The vanilla build
can be the verified prebuilt or a clean source build at the same pin with
its module under `build-py311/src/surge-python`. Build the latter with Release,
Unix Makefiles, `SURGE_BUILD_PYTHON_BINDINGS=ON`, `PYBIND11_FINDPYTHON=OFF`
and `PYTHON_EXECUTABLE` and `PYTHON_LIBRARY` pointing to the pinned runtime.

```sh
# ORACLE_SURGE_DIR is a separate clean external checkout for replay.
# ORACLE_PYTHON is the pinned interpreter, ORACLE_SYSROOT the JUCE header sysroot.
# VANILLA is the unpatched root, WORK a private directory outside this repository.
export ORACLE_BUILD_DIR_REL=build-py311-sxt372-effect-replay
oracle/fetch-and-build.sh --verify-only
python3 oracle/sxt372-effect-replay/apply_tap_patch.py --engine-dir "$ORACLE_SURGE_DIR"
oracle/build_tap_oracle.sh sxt372-effect-replay

"$ORACLE_PYTHON" oracle/sxt372-effect-replay/run_replay.py --pilot \
    --vanilla-dir "$VANILLA" --scratch "$WORK/raw" --out "$WORK/pilot.json" &&
"$ORACLE_PYTHON" oracle/sxt372-effect-replay/run_replay.py \
    --vanilla-dir "$VANILLA" --scratch "$WORK/raw" --out "$WORK/all-rows.json"
```

The pilot measures fresh A0, neutrality, own-input equivalence and four
failure controls on `dexie`. The inventory run repeats these gates, adds the
cross-slot control on `metallic`, then applies each donor and runs NC-C for
resolved rows. A refused gate exits 2 and records where comparison stopped.
Read each row's coverage, controlled boundary, native-prefix check and NC-C.
The prefix check compares each zero-filled same-schedule replay with native
input and output hashes. A changed prefix leaves production open. A
discriminating NC-C requires a comparator PASS at the inferred candidate
and FAIL at the wrong candidate. The engine consumes private float32
streams during each child render. The summary retains their window hashes.
See [DR-0023](../decision-records/0023-controlled-effect-replay.md)
and the [leg R results](../reports/SXT-372/leg-r/README.md).

## Semantics pinned by this oracle

- Sample rate 48 kHz; compiled block size 32 (`SURGE_COMPILE_BLOCK_SIZE`
  default); tempo 120; `SURGE_DATA_HOME` points at the pinned tree's
  `resources/data`, so assets resolve inside the pinned checkout only.
- Tuning: engine default 12-TET, no SCL/KBM/MTS override. MPE off.
- Randomness: the harness never seeds or alters engine RNG; repeatability of
  the note capture is measured and reported, not assumed.
- Load semantics: `SurgeSynthesizer.loadPatch()` (the native loader with all
  migrations) is authoritative for normalized state; `.fxp` files are never
  repaired. Failures are recorded, never silently dropped.

## Licensing

Harness scripts are original to this repository (Apache-2.0 per `LICENSE`).
They import the external GPL-3.0-or-later engine at runtime and copy no Surge
source, tables, assets, or preset payloads into this repository. The WAV in
`reports/sxt-010/first-capture/` is this project's own render of a loaded
preset (small, mono 16-bit), not redistributed upstream content. See
`manifest.json` → `licensing_note`.
