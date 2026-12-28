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
# oracle/fetch-and-build.sh --prebuilt); COMMIT overrides the tree to cut.
# The tree must be clean at COMMIT for the listed paths (a dirty harness would
# make the submitted bytes differ from the recorded commit), and the frozen
# plan must equal what the committed coordinator writes.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${1:?usage: diagnose_carrier_variation_stage.sh <out.tar.gz> [--commit <sha>]}"
shift
COMMIT="$(git -C "$REPO" rev-parse HEAD)"
SUBMIT="${REPO_SCRIPT_SUBMIT:-$HOME/GitHub/2am/infra/aws/repo-script-submit.py}"
while [ "$#" -gt 0 ]; do
  case "$1" in
    --commit) COMMIT="$2"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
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
ART="$(jq -r '.prebuilt["linux-x86_64"].artifact' "$REPO/oracle/manifest.json")"
ART_SHA="$(jq -r '.prebuilt["linux-x86_64"].sha256' "$REPO/oracle/manifest.json")"
STORE="${ORACLE_PREBUILT_URL:?ORACLE_PREBUILT_URL is unset: the private store holding $ART}"
SRC="$( [ -d "$STORE" ] && echo "$STORE/$ART" || echo "$STORE" )"
[ -f "$SRC" ] || { echo "prebuilt oracle not found: $SRC" >&2; exit 2; }
[ "$(sha256sum -- "$SRC" | cut -d' ' -f1)" = "$ART_SHA" ] \
  || { echo "prebuilt sha256 mismatch against oracle/manifest.json: $SRC" >&2; exit 2; }

# A dirty harness path would ship bytes the recorded commit does not hold.
DIRTY="$(git -C "$REPO" status --porcelain -- "${PATHS[@]}")"
[ -z "$DIRTY" ] || { echo "refusing: harness paths differ from the working tree commit:" >&2; echo "$DIRTY" >&2; exit 2; }
for p in "${PATHS[@]}"; do
  git -C "$REPO" cat-file -e "$COMMIT:$p" 2>/dev/null || { echo "not in $COMMIT: $p" >&2; exit 2; }
done

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
git -C "$REPO" archive --format=tar "$COMMIT" -- "${PATHS[@]}" | tar -x -C "$STAGE"
mkdir -p "$STAGE/oracle/build/prebuilt"
cp -- "$SRC" "$STAGE/oracle/build/prebuilt/$ART"
tar -czf "$OUT" -C "$STAGE" .
tar -tzf "$OUT" | sed 's#^\./##' | grep -qx "oracle/build/prebuilt/$ART" \
  || { echo "staged tarball lacks oracle/build/prebuilt/$ART" >&2; exit 2; }

# The frozen plan must be what the committed coordinator derives (no silent drift).
( cd "$REPO" && python3 - "$NOVUO/plan.json" <<'PY'
import json, sys
sys.path.insert(0, "tools")
import diagnose_carrier_variation as d
committed = json.load(open(sys.argv[1], encoding="utf-8"))
sys.exit(0 if d.plan() == committed else
         sys.exit("committed plan.json differs from plan() of the committed coordinator"))
PY
)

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
