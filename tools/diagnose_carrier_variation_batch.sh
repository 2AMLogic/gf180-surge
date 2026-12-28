#!/usr/bin/env bash
# repo-script job script for the #382 live diagnostic: the Spot batch fleet's
# half of tools/diagnose_carrier_variation.py.  It installs the pinned prebuilt
# oracle from the tarball staged inside the job and renders every shard of the
# frozen plan, ONE PROCESS PER SHARD, sequentially.  Fan-out is the batch
# route's; this script never runs on a dispatch worker (2am#6381).
#
# Inputs staged by tools/diagnose_carrier_variation_stage.sh:
#   oracle/build/prebuilt/<artifact>   the manifest-pinned prebuilt oracle
#                                      tarball (GPL engine; git-ignored path,
#                                      so the runner's synthetic commit omits it)
#   reports/sxt-012/diagnostics/novuo/plan.json   the frozen plan
# Declared outputs (collected by the runner):
#   reports/sxt-012/diagnostics/novuo/shards/
#   reports/sxt-012/diagnostics/novuo/original-wet/
#   reports/sxt-012/diagnostics/novuo/batch-shard-log.json
#
# The oracle install is oracle/fetch-and-build.sh --prebuilt: the artifact's
# sha256 is checked against oracle/manifest.json before anything is unpacked,
# CPython 3.11.16 and numpy 1.26.4 come at the manifest's pinned versions, and
# the install root is the job's private work directory, never $HOME.
#
# A failed shard does not stop the others: partial results are retained and
# reported, and the job exits non-zero.  The unmodified-original shard
# publishes its wet references exactly once (the tool refuses an existing
# directory), so a rerun must start from a fresh tree, as a Spot relaunch does.
#
# Arguments (optional): restrict the run to these plan job ids, in plan order.
# Intended for a reduced local dry run of the staged job; the live run passes none.
#
# Original script, Apache-2.0.  No Surge source, tables or presets are copied.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NOVUO="reports/sxt-012/diagnostics/novuo"
PLAN="$ROOT/$NOVUO/plan.json"
LOG_REL="$NOVUO/batch-shard-log.json"
LOG="$ROOT/$LOG_REL"
TOOL="tools/diagnose_carrier_variation.py"
WORK="${EDA_JOB_DIR:-/var/tmp/repo-script-job}"
ORACLE_ROOT="$WORK/oracle-root"
STAGED="$ROOT/oracle/build/prebuilt"

sha() { sha256sum -- "$1" | cut -d' ' -f1; }
now() { date -u +%Y-%m-%dT%H:%M:%SZ; }
fail() {
  echo "diagnose-carrier-variation-batch: $*" >&2
  jq --arg reason "$*" --arg at "$(now)" \
     '. + {status:"BLOCKED", reason:$reason, finished_at:$at}' "$LOG" > "$LOG.tmp" \
     && mv -f "$LOG.tmp" "$LOG"
  exit 3
}

cd "$ROOT" || exit 2
command -v jq >/dev/null || { echo "jq not found" >&2; exit 2; }

MANIFEST="oracle/manifest.json"
PB="$(jq -r '.prebuilt["linux-x86_64"] | .artifact + " " + .sha256' "$MANIFEST")" \
  || { echo "cannot read manifest.prebuilt.linux-x86_64" >&2; exit 2; }
read -r PB_ART PB_SHA <<< "$PB"
[ -f "$STAGED/$PB_ART" ] || { echo "staged prebuilt oracle missing: $STAGED/$PB_ART" >&2; exit 2; }

START="$(now)"
initial_log="$(mktemp "$LOG.XXXXXXXX")"
trap 'rm -f -- "$initial_log"' EXIT
jq -n \
  --arg kind "sxt-012-novuo-batch-shard-log" --arg issue "382" \
  --arg started "$START" --arg host "$(hostname)" --arg uname "$(uname -srm)" \
  --arg rs_commit "${RS_COMMIT:-}" --arg rs_src "${RS_SRC_SHA256:-}" \
  --arg synthetic "${RS_SYNTHETIC_HEAD:-}" \
  --arg head "$(git rev-parse HEAD 2>/dev/null || echo unavailable)" \
  --arg artifact "$PB_ART" --arg artifact_sha "$PB_SHA" \
  --arg staged_sha "$(sha "$STAGED/$PB_ART")" \
  --arg plan_sha "$(sha "$PLAN")" --arg tool_sha "$(sha "$TOOL")" \
  --arg script_sha "$(sha "${BASH_SOURCE[0]}")" \
  --arg install_script_sha "$(sha oracle/fetch-and-build.sh)" \
  '{kind:$kind, issue:$issue, status:"NOT_RUN", started_at:$started, finished_at:null,
    host:$host, uname:$uname,
    source:{repo_commit:$rs_commit, source_tarball_sha256:$rs_src,
            synthetic_head:($synthetic == "1"), job_tree_head:$head,
            note:"repo_commit is the submitted commit (RS_COMMIT). job_tree_head is the runner'"'"'s synthetic local commit (RS_SYNTHETIC_HEAD=1), which is what git rev-parse HEAD returns inside the job and therefore what each shard record'"'"'s provenance.repo_commit carries."},
    prebuilt:{artifact:$artifact, manifest_sha256:$artifact_sha, staged_sha256:$staged_sha},
    inputs:{plan_sha256:$plan_sha, tool_sha256:$tool_sha, script_sha256:$script_sha,
            install_script_sha256:$install_script_sha},
    oracle_install:null, shards:[], summary:null}' > "$initial_log" || exit 2
# Publish the first complete log exclusively. A retry (including a concurrent
# launch) leaves the winning run's log and every output it identifies intact.
ln -T -- "$initial_log" "$LOG" || { echo "cannot reserve fresh batch log: $LOG" >&2; exit 2; }
[ "$PB_SHA" = "$(sha "$STAGED/$PB_ART")" ] \
  || fail "staged prebuilt sha256 differs from the manifest"

# Check the entire frozen plan and the selection before installing or rendering.
# Capture the producer's exit status before reading any job ids.
selected="$(python3 "$TOOL" check-plan -- "$@")" || fail "invalid plan or job selection"
[ -n "$selected" ] || fail "empty job selection"
mapfile -t JOBS <<< "$selected"

mkdir -p "$ORACLE_ROOT"
INSTALL_LOG="$WORK/oracle-install.log"
if ORACLE_PREBUILT_URL="$STAGED" ORACLE_PREBUILT_ROOT="$ORACLE_ROOT" \
  oracle/fetch-and-build.sh --prebuilt > "$INSTALL_LOG" 2>&1; then
  :
else
  INSTALL_RC=$?
  jq --arg rc "$INSTALL_RC" --arg log "$(tail -c 4000 "$INSTALL_LOG")" \
     '.oracle_install={status:"BLOCKED", exit_code:($rc|tonumber), log_tail:$log}' \
     "$LOG" > "$LOG.tmp"
  mv -f "$LOG.tmp" "$LOG"
  fail "oracle/fetch-and-build.sh --prebuilt failed (exit $INSTALL_RC); see oracle_install.log_tail"
fi
# The three exports the installer prints are the only way to address the install.
EXPORTS="$(grep -E '^export (ORACLE_SURGE_DIR|ORACLE_PYTHON|LD_LIBRARY_PATH)=' "$INSTALL_LOG" || true)"
[ "$(printf '%s\n' "$EXPORTS" | grep -c .)" -eq 3 ] || fail "installer printed no ORACLE_* exports"
eval "$EXPORTS"
# Identity through the project's own binding loader (oracle_common.import_surgepy),
# the one the coordinator uses: no sys.path/PYTHONPATH fallback.
"$ORACLE_PYTHON" -c 'import sys, numpy
sys.path.insert(0, "oracle")
import oracle_common as oc
m = oc.import_surgepy()
print(sys.version.split()[0], numpy.__version__, m.getVersion())' \
  > "$WORK/oracle-identity.txt" 2>&1 \
  || fail "installed oracle does not import: $(tail -c 600 "$WORK/oracle-identity.txt")"
read -r PY_VER NUMPY_VER ENGINE_VER < "$WORK/oracle-identity.txt"
SO_SHA="$(sha "$ORACLE_SURGE_DIR"/build-py311/src/surge-python/surgepy*.so)"
jq --arg dir "$ORACLE_SURGE_DIR" --arg so "$SO_SHA" --arg py "$PY_VER" \
   --arg numpy "$NUMPY_VER" --arg engine "$ENGINE_VER" \
   --arg exports "$EXPORTS" \
   '.oracle_install={status:"PASS", install_root:$dir, surgepy_sha256:$so,
                     python:$py, numpy:$numpy, engine_version:$engine, exports:$exports}' \
   "$LOG" > "$LOG.tmp"
mv -f "$LOG.tmp" "$LOG"

FAILED=0
for item in "${JOBS[@]}"; do
  IFS=$'\t' read -r job out <<< "$item"
  t0=$(date +%s.%N)
  rc=0
  out_sha=null
  if [ -e "$out" ] || [ -L "$out" ]; then
    echo "refusing pre-existing shard: $out" > "$WORK/shard.log"
    rc=1
  else
    "$ORACLE_PYTHON" "$TOOL" render-shard --job-id "$job" > "$WORK/shard.log" 2>&1 || rc=$?
    if [ "$rc" -eq 0 ]; then
      if digest="$(python3 "$TOOL" check-shard --job-id "$job" 2>> "$WORK/shard.log")" \
        && [[ "$digest" =~ ^[0-9a-f]{64}$ ]]; then
        out_sha="$digest"
      else
        echo "missing or invalid shard record: $out" >> "$WORK/shard.log"
        rc=1
      fi
    fi
  fi
  wall="$(awk -v a="$t0" -v b="$(date +%s.%N)" 'BEGIN{printf "%.2f", b-a}')"
  jq --arg job "$job" --argjson rc "$rc" --argjson wall "$wall" \
     --arg out "$out" --arg out_sha "$out_sha" --arg log "$(tail -c 4000 "$WORK/shard.log")" \
     --arg at "$(now)" \
     '.shards += [{job_id:$job, exit_code:$rc, wall_seconds:$wall,
                   output:$out, output_sha256:(if $out_sha=="null" then null else $out_sha end),
                   finished_at:$at, log_tail:$log}]' \
     "$LOG" > "$LOG.tmp"
  mv -f "$LOG.tmp" "$LOG"
  [ "$rc" -eq 0 ] || FAILED=$((FAILED + 1))
done

jq --argjson failed "$FAILED" --argjson total "${#JOBS[@]}" --arg at "$(now)" \
   '.finished_at=$at
    | .summary={shards_attempted:$total, shards_failed:$failed,
                status:(if $failed==0 then "PASS" else "FAIL" end)}
    | .status=.summary.status' \
   "$LOG" > "$LOG.tmp"
mv -f "$LOG.tmp" "$LOG"
[ "$FAILED" -eq 0 ] || { echo "diagnose-carrier-variation-batch: $FAILED of ${#JOBS[@]} shard(s) failed" >&2; exit 1; }
echo "diagnose-carrier-variation-batch: ${#JOBS[@]} shard(s) rendered"
