#!/usr/bin/env bash
#
# Install a private TAP-ORACLE prebuilt overlay from the fleet artifact broker
# (issue #565; store ruling 2026-12-21 r46-w17 option (a): the broker, never a
# public location).
#
#   oracle/fetch_tap_prebuilt.sh <sxt028a-tap|sxt028c-tap>
#
# The overlay is one rebuilt DR-0006 / DR-0007 tap build (compiled output
# only; the engine is GPL-3.0-or-later and nothing of it is committed here).
# It is selected EXPLICITLY by variant, never by relaxing the baseline pin or
# the drift gate of oracle/fetch-and-build.sh, and it is laid over the #232
# vanilla prebuilt install root, which must already be installed
# (ORACLE_PREBUILT_URL=<private store> oracle/fetch-and-build.sh --prebuilt).
#
# Identity is checked before anything is imported, and again through the
# engine itself: the archive sha256 against oracle/manifest.json and the
# archive's member list against the two files the overlay consists of (both
# before unpacking); the unpacked module's sha256 against the manifest's
# surgepy_sha256 and the shipped BUILDINFO against the manifest's identity
# fields (after unpacking, before the import); then the engine's own version
# string, load origin and 48 kHz runtime (after the import). A refusal at any
# step after unpacking removes the overlay again (#305): a build that failed
# its identity check is never left under the build directory a later
# ORACLE_BUILD_DIR_REL would load.
#
# Environment: ORACLE_PREBUILT_ROOT (install root; default
# ~/.cache/gf180-surge-oracle), ORACLE_MANIFEST, $KLT_ARTIFACT_BROKER (read by
# klt; never written into this repository). No system package is installed.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
MANIFEST="${ORACLE_MANIFEST:-${REPO_ROOT}/oracle/manifest.json}"
VARIANT="${1:-}"
ROOT_OVERRIDE="${ORACLE_PREBUILT_ROOT:-$HOME/.cache/gf180-surge-oracle}"

die() { echo "fetch_tap_prebuilt: REFUSING: $*" >&2; exit 2; }
info() { echo "fetch_tap_prebuilt: $*"; }
sha256_of() { sha256sum "$1" | awk '{print $1}'; }

case "$VARIANT" in
  sxt028a-tap|sxt028c-tap) ;;
  *) echo "fetch_tap_prebuilt: usage: $0 <sxt028a-tap|sxt028c-tap>" >&2; exit 2 ;;
esac
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64) PLATFORM=linux-x86_64 ;;
  *) die "no tap prebuilt for $(uname -s)-$(uname -m); only linux-x86_64 is built" ;;
esac
command -v python3 >/dev/null 2>&1 || die "python3 not found (needed to read the manifest)"

# ---- pins --------------------------------------------------------------------
ENTRY="$(python3 - "$MANIFEST" "$VARIANT" "$PLATFORM" <<'PYEOF'
import json, sys
m = json.load(open(sys.argv[1]))
e = (m.get("prebuilt_tap") or {}).get(sys.argv[2], {}).get(sys.argv[3])
if e:
    print("\t".join([m["engine"]["commit"], m["prebuilt"][sys.argv[3]]["python"]["version"], e["artifact"],
                     e["sha256"], e["uri"], e["build_dir_rel"], e["tap_branch"], e["tap_version_string"],
                     e["surgepy_sha256"], e["tap_branch_commit"]]))
PYEOF
)" || die "cannot read oracle/manifest.json"
[ -n "$ENTRY" ] || die "oracle/manifest.json has no prebuilt_tap.$VARIANT.$PLATFORM entry"
IFS=$'\t' read -r ENGINE_COMMIT PY_VER PB_ART PB_SHA PB_URI BUILD_DIR_REL TAP_BRANCH TAP_VERSION PB_SO_SHA PB_TAP_COMMIT <<< "$ENTRY"

BASE="$ROOT_OVERRIDE/$ENGINE_COMMIT"
ROOT="$BASE/$PLATFORM"
PYROOT="$BASE/cpython-$PY_VER"
VENV="$BASE/venv"
[ -f "$ROOT/.installed-sha256" ] || die "the vanilla prebuilt is not installed at $ROOT; run: ORACLE_PREBUILT_URL=<private store> oracle/fetch-and-build.sh --prebuilt"
[ -x "$VENV/bin/python" ] || die "no venv at $VENV (installed by oracle/fetch-and-build.sh --prebuilt)"

# ---- fetch + verify BEFORE unpacking -------------------------------------------
DL="$BASE/$PB_ART"
if [ ! -f "$DL" ] || [ "$(sha256_of "$DL")" != "$PB_SHA" ]; then
  command -v klt >/dev/null 2>&1 || die "klt not found on PATH (klt artifact get fetches from the broker)"
  info "fetching $PB_ART from the fleet artifact broker"
  klt artifact get "$PB_URI" -o "$DL" --force || die "klt artifact get failed (is \$KLT_ARTIFACT_BROKER set on this worker?)"
  [ -f "$DL" ] || die "klt artifact get returned without producing $PB_ART. Nothing to verify; not unpacking."
fi
GOT="$(sha256_of "$DL")"
if [ "$GOT" != "$PB_SHA" ]; then
  rm -f -- "$DL"
  die "tap prebuilt sha256 mismatch: manifest pins $PB_SHA, artifact is $GOT. Not unpacking."
fi
info "ok  tap prebuilt sha256 ${PB_SHA:0:12} matches the manifest"

# ---- member allow-list (the overlay is exactly two files) ----------------------
PYTAG="${PY_VER%.*}"   # 3.11 -> 311: the ABI tag of surgepy.cpython-311-x86_64-linux-gnu.so has no dot
PYTAG="${PYTAG//./}"
UNEXPECTED="$(tar -tzf "$DL" | grep -v -E "^\./(BUILDINFO-${VARIANT}\.json|${BUILD_DIR_REL}/src/surge-python/surgepy\.cpython-${PYTAG}-x86_64-linux-gnu\.so)$" || true)"
[ -z "$UNEXPECTED" ] || die "$PB_ART holds unexpected members; not unpacking:
$UNEXPECTED"
# both members are created by this run's unpack, so a refusal may remove them
[ ! -e "$ROOT/$BUILD_DIR_REL" ] && [ ! -e "$ROOT/BUILDINFO-$VARIANT.json" ] \
  || die "$ROOT/$BUILD_DIR_REL is already installed; remove it (and BUILDINFO-$VARIANT.json) to reinstall"
SO_REL="$BUILD_DIR_REL/src/surge-python/surgepy.cpython-${PYTAG}-x86_64-linux-gnu.so"
rollback() { rm -rf -- "${ROOT:?}/${BUILD_DIR_REL:?}" "${ROOT:?}/BUILDINFO-$VARIANT.json"; }

# ---- unpack, then verify the unpacked bytes before anything is imported -------
tar -C "$ROOT" -xzf "$DL" || { rollback; die "unpack failed. Overlay removed; nothing is installed under $BUILD_DIR_REL"; }
[ -f "$ROOT/$SO_REL" ] && [ -f "$ROOT/BUILDINFO-$VARIANT.json" ] \
  || { rollback; die "$PB_ART is not the two-file overlay (missing $SO_REL or BUILDINFO-$VARIANT.json). Overlay removed; nothing is installed under $BUILD_DIR_REL"; }
GOT_SO="$(sha256_of "$ROOT/$SO_REL")"
if [ "$GOT_SO" != "$PB_SO_SHA" ]; then
  rollback
  die "unpacked surgepy sha256 is $GOT_SO, not the manifest's surgepy_sha256 $PB_SO_SHA. Overlay removed; nothing is installed under $BUILD_DIR_REL."
fi
BI_MISMATCH="$(python3 - "$ROOT/BUILDINFO-$VARIANT.json" "$ENGINE_COMMIT" "$PB_TAP_COMMIT" "$TAP_VERSION" "$PB_SO_SHA" <<'PYEOF'
import json, sys
bi = json.load(open(sys.argv[1]))
want = {"engine_commit": sys.argv[2], "tap_branch_commit": sys.argv[3],
        "tap_version_string": sys.argv[4], "surgepy_sha256": sys.argv[5]}
for k, v in want.items():
    if bi.get(k) != v:
        print(f"  {k}: BUILDINFO says {bi.get(k)!r}, manifest says {v!r}")
PYEOF
)"
if [ -n "$BI_MISMATCH" ]; then
  rollback
  die "BUILDINFO-$VARIANT.json disagrees with oracle/manifest.json. Overlay removed; nothing is installed under $BUILD_DIR_REL:
$BI_MISMATCH"
fi

# ---- identity through the engine's own version string, load origin and rate ----
info "smoke: importing the tap surgepy with $VENV/bin/python"
PYTHONPATH="$ROOT/$BUILD_DIR_REL/src/surge-python" LD_LIBRARY_PATH="$PYROOT/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
  "$VENV/bin/python" - "$TAP_VERSION" "$BUILD_DIR_REL" "$ROOT" <<'PYEOF' || { rollback; die "tap prebuilt identity check failed. Overlay removed; nothing is installed under $BUILD_DIR_REL"; }
import os, sys
import surgepy
want, rel, root = sys.argv[1], sys.argv[2], sys.argv[3]
v = surgepy.getVersion()
origin = os.path.realpath(surgepy.__file__)
expect_dir = os.path.realpath(os.path.join(root, rel, "src", "surge-python"))
assert v == want, f"engine reports {v!r}, manifest records {want!r}"
assert origin.startswith(expect_dir + os.sep), f"surgepy loaded from {origin}, expected under {expect_dir}"
s = surgepy.createSurge(48000)
sr = s.getSampleRate()
assert sr == 48000, f"engine sample rate is {sr!r}, manifest pins 48000"
print("engine version:", v)
print("sr:", sr, "block:", s.getBlockSize())
s.allNotesOff()
PYEOF

info "OK: tap oracle overlay installed over the vanilla prebuilt root. Export these to use it:"
echo "export ORACLE_SURGE_DIR=$ROOT"
echo "export ORACLE_PYTHON=$VENV/bin/python"
echo "export LD_LIBRARY_PATH=$PYROOT/lib\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
echo "# resources/ and the vanilla build-py311/ cross-build baseline come from the same root (same pin)."
if [ "$VARIANT" = sxt028a-tap ]; then
  echo "# tools/render_aw49_reference.py selects $BUILD_DIR_REL by default; every other tool needs: export ORACLE_BUILD_DIR_REL=$BUILD_DIR_REL"
else
  echo "# no tool selects $BUILD_DIR_REL by default; select it explicitly: export ORACLE_BUILD_DIR_REL=$BUILD_DIR_REL"
fi
