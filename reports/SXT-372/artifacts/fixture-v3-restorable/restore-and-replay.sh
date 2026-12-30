#!/usr/bin/env bash
#
# Restore the #908 effect-tap build and its 15 observation bundles from retained
# inputs into an EMPTY directory, then replay them from this checkout.
#
#   ORACLE_PREBUILT_URL=<private store> restore-and-replay.sh <empty work dir>
#
# Needs $KLT_ARTIFACT_BROKER, git, klt and the host compiler the BUILDINFO
# names. The audit's A0 gate accepts these bundles only where hostname, machine
# and platform equal those in capture-run.json. Restored engine files and
# bundles are GPL-derived: keep the work directory out of git.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../../../.." && pwd)"
WORK="${1:?usage: restore-and-replay.sh <empty work dir>}"
mkdir -p "$WORK"
WORK="$(cd "$WORK" && pwd)"
[ -z "$(ls -A "$WORK")" ] || { echo "REFUSING: $WORK is not empty" >&2; exit 2; }
BUILD_MANIFEST="$REPO/manifests/artifacts/surge-oracle-tap-restore-sxt372-effect-tap-50d6837.manifest.json"
BUNDLE_MANIFEST="$REPO/manifests/artifacts/sxt-372-captures-fixture-v3-restorable.manifest.json"
cd "$REPO"
echo "checkout $(git rev-parse HEAD); tracked changes: $(git status --porcelain --untracked-files=no | wc -l)"

# pinned CPython / NumPy runtime and the vanilla root
export ORACLE_PREBUILT_ROOT="$WORK/oracle-root"
# an inherited ORACLE_MANIFEST must not choose a different runtime
ORACLE_MANIFEST="$REPO/oracle/manifest.json" \
    oracle/fetch-and-build.sh --prebuilt > "$WORK/prebuilt.log" 2>&1
PIN=58914e59c608ed4384ba6002e44c3465c58b2e71
BASE="$ORACLE_PREBUILT_ROOT/$PIN"

klt artifact verify "$BUILD_MANIFEST"
klt artifact get --all -o "$WORK/package" "$BUILD_MANIFEST"
mkdir "$WORK/surge"
tar -C "$WORK/surge" -xzf "$WORK"/package/*.tar.gz

export ORACLE_SURGE_DIR="$WORK/surge"
export ORACLE_BUILD_DIR_REL=build-py311-sxt372-effect-tap
export ORACLE_PYTHON="$BASE/venv/bin/python"
export ORACLE_VANILLA_SURGE_DIR="$BASE/linux-x86_64"
export LD_LIBRARY_PATH="$BASE/cpython-3.11.16/lib"
export XDG_DOCUMENTS_DIR="$WORK/documents"
mkdir "$XDG_DOCUMENTS_DIR"
unset SXT372_TAP_DIR

cmp "$HERE/tap-build-identity.json" "$ORACLE_SURGE_DIR/BUILDINFO.json"
"$ORACLE_PYTHON" oracle/sxt372-effect-tap/build_identity.py \
    --engine-dir "$ORACLE_SURGE_DIR" --python "$ORACLE_PYTHON" --check

klt artifact verify "$BUNDLE_MANIFEST"
klt artifact get --all -o "$WORK/bundles" "$BUNDLE_MANIFEST"

# dexie pilot with a fresh live A0, then every row
"$ORACLE_PYTHON" oracle/sxt372-effect-tap/capture_effect_tap.py \
    --out "$WORK/bundles" --check --carrier dexie__seq-notes-coverage-v1 \
    > "$WORK/pilot-check-dexie.log" 2>&1
"$ORACLE_PYTHON" oracle/sxt372-effect-tap/capture_effect_tap.py \
    --out "$WORK/bundles" --check > "$WORK/leg-e-preview-all-rows.log" 2>&1
for runner in run_fx_model.py run_chorus_model.py run_reverb2_model.py; do
    "$ORACLE_PYTHON" tools/audit_effect_settle_boundaries.py run \
        --runner "$runner" --tap-bundles "$WORK/bundles" --out "$WORK/audit"
done
"$ORACLE_PYTHON" tools/audit_effect_settle_boundaries.py table --out "$WORK/audit"
# the audit exits 0 on a refused row: require every captured case to be covered
python3 "$HERE/check_replay_coverage.py" --capture "$HERE/capture-run.json" \
    --replay "$WORK/audit/fx.json" "$WORK/audit/chorus.json" \
        "$WORK/audit/reverb2.json"
python3 reports/SXT-372/artifacts/fixture-v3-recapture/compare_with_original.py \
    --recapture-capture "$HERE/capture-run.json" \
    --recapture-replay "$WORK/audit/fx.json" "$WORK/audit/chorus.json" \
        "$WORK/audit/reverb2.json" --out "$WORK/vs-original.json"
echo "tracked changes after replay: $(git status --porcelain --untracked-files=no | wc -l)"
