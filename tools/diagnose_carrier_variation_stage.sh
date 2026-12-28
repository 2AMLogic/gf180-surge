#!/usr/bin/env bash
# Submit-side companion of tools/diagnose_carrier_variation_batch.sh (#382):
# cut the repo-script source tarball for the live Novuo diagnostic and print
# the submission command.  Nothing is uploaded or launched here.
#
#   tools/diagnose_carrier_variation_stage.sh <out.tar.gz> [--commit <sha>]
#
# The tarball is the harness subset of one committed tree (the coordinator, the
# two renderers it imports, the SXT-012 fixture harness and sequences, the
# oracle pin/install scripts, the three SXT-028c positive-control sidecars and
# the frozen plan) plus the manifest-pinned prebuilt oracle tarball copied from
# $ORACLE_PREBUILT_URL under the git-ignored path oracle/build/prebuilt/, so
# the batch runner's synthetic commit omits it.  The engine (GPL) stays out of
# the repository: this script only moves the already-pinned artifact into the
# job's private input.  Its sha256 is re-checked on the instance against
# oracle/manifest.json before anything is unpacked.
#
# Environment: ORACLE_PREBUILT_URL (the private store, as for
# oracle/fetch-and-build.sh --prebuilt); --commit overrides the tree to cut.
# The checkout must be clean for the listed paths. The staged plan must equal
# what the coordinator from the selected commit writes.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${1:?usage: diagnose_carrier_variation_stage.sh <out.tar.gz> [--commit <sha>]}"
shift
COMMIT=HEAD
SUBMIT="${REPO_SCRIPT_SUBMIT:-$HOME/GitHub/2am/infra/aws/repo-script-submit.py}"
while [ "$#" -gt 0 ]; do
  case "$1" in
    --commit) COMMIT="$2"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
COMMIT="$(git -C "$REPO" rev-parse --verify --end-of-options "$COMMIT^{commit}")"
OUT_DIR="$(cd "$(dirname "$OUT")" && pwd)"

NOVUO="reports/sxt-012/diagnostics/novuo"
PATHS=(
  .gitignore refusal.py
  tools/diagnose_carrier_variation.py tools/diagnose_carrier_variation_batch.sh
  tools/render_fx_fixtures.py tools/render_reverb2_fixtures.py
  oracle/manifest.json oracle/oracle_common.py oracle/fetch-and-build.sh
  fixtures/render_fixture.py fixtures/sequences
  reports/SXT-028c/fixtures/fmcombo__seq-poly-8-v1.json
  reports/SXT-028c/fixtures/fmtwang2__seq-poly-8-v1.json
  reports/SXT-028c/fixtures/alienappears__seq-poly-8-v1.json
  "$NOVUO/plan.json"
)
# A dirty harness path would ship bytes the recorded commit does not hold.
DIRTY="$(git -C "$REPO" status --porcelain -- "${PATHS[@]}")"
[ -z "$DIRTY" ] || { echo "refusing: harness paths differ from the working tree commit:" >&2; echo "$DIRTY" >&2; exit 2; }
for p in "${PATHS[@]}"; do
  git -C "$REPO" cat-file -e "$COMMIT:$p" 2>/dev/null || { echo "not in $COMMIT: $p" >&2; exit 2; }
done

STAGE="$(mktemp -d "$OUT_DIR/.novuo-stage.XXXXXXXX")"
trap 'rm -rf "$STAGE"' EXIT
TREE="$STAGE/tree"
mkdir "$TREE"
git -C "$REPO" archive --format=tar "$COMMIT" -- "${PATHS[@]}" | tar -x -C "$TREE"

# Check the archived coordinator and plan together, even for a historical commit.
(cd "$TREE" && python3 -B tools/diagnose_carrier_variation.py check-plan >/dev/null)
MANIFEST="$TREE/oracle/manifest.json"
ART="$(jq -er '.prebuilt["linux-x86_64"].artifact | select(test("^[a-zA-Z0-9][a-zA-Z0-9._-]*$"))' "$MANIFEST")"
ART_SHA="$(jq -er '.prebuilt["linux-x86_64"].sha256 | select(test("^[0-9a-f]{64}$"))' "$MANIFEST")"
STORE="${ORACLE_PREBUILT_URL:?ORACLE_PREBUILT_URL is unset: the private store holding $ART}"
mkdir -p "$TREE/oracle/build/prebuilt"
STAGED="$TREE/oracle/build/prebuilt/$ART"
case "$STORE" in
  http://*|https://*) curl -fsSL -o "$STAGED" "${STORE%/}/$ART" ;;
  *)
    src="${STORE#file://}"
    if [ -d "$src" ]; then src="$src/$ART"; fi
    [ -f "$src" ] || { echo "prebuilt oracle not found: $ART" >&2; exit 2; }
    cp -- "$src" "$STAGED"
    ;;
esac
[ "$(sha256sum -- "$STAGED" | cut -d' ' -f1)" = "$ART_SHA" ] \
  || { echo "prebuilt sha256 mismatch against oracle/manifest.json: $ART" >&2; exit 2; }

tar -czf "$STAGE/source.tar.gz" -C "$TREE" .
mv -f -- "$STAGE/source.tar.gz" "$OUT"

echo "commit:            $COMMIT"
echo "tarball:           $OUT  ($(stat -c %s "$OUT") bytes)"
echo "tarball sha256:    $(sha256sum -- "$OUT" | cut -d' ' -f1)"
echo "prebuilt artifact: $ART  ($ART_SHA)"
echo
echo "Submit (from a fleet worker; --wait-for-capacity is mandatory there):"
cat <<EOF
"$SUBMIT" --tarball "$OUT_DIR/$(basename "$OUT")" --commit "$COMMIT" \\
    --repo 2AMLogic/gf180-surge --issue 382 \\
    --script tools/diagnose_carrier_variation_batch.sh \\
    --output $NOVUO/shards --output $NOVUO/original-wet \\
    --output $NOVUO/batch-shard-log.json \\
    --wait-for-capacity 600 --out "$OUT_DIR/run"
EOF
