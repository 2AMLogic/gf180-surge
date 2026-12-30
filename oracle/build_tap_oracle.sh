#!/usr/bin/env bash
#
# Build a DR-0006 / DR-0007 tap-instrumented surgepy oracle (issue #565)
# with the SXT-307 method: Release, Unix Makefiles, at most -j2, a private
# sysroot for JUCE's configure-time X11/ALSA/curl headers, no host-wide
# installs (no apt install, no uv tool, no pip --user).
#
# Usage:
#   oracle/build_tap_oracle.sh <variant>   (sxt028a-tap | sxt028c-tap | sxt372-effect-tap)
#     or through the per-variant wrapper oracle/<variant>/build.sh
#
# For sxt372-effect-tap (DR-0022, #372/#444) the script additionally verifies
# every submodule against oracle/manifest.json on the tap branch and, after
# the smoke import, writes <engine>/BUILDINFO.json through
# oracle/sxt372-effect-tap/build_identity.py: the `effect_tap` identity
# (patch sha256 of the committed diff, generator / header sha256, submodule
# digest, surgepy sha256, engine version string) that
# tools/audit_effect_settle_boundaries.py re-derives live before accepting
# any observation.
#
# Required environment:
#   ORACLE_SURGE_DIR   external engine checkout (GPL-3.0-or-later; never in
#                      this repository), on the variant's tap branch created
#                      by oracle/<variant>/apply_tap_patch.py --commit
#   ORACLE_PYTHON      the CPython 3.11 interpreter the binding is built
#                      against (oracle/manifest.json build.python_version;
#                      on a dispatch worker: the per-user CPython that
#                      oracle/fetch-and-build.sh --prebuilt installs)
# Optional environment:
#   ORACLE_SYSROOT           private dpkg -x sysroot holding the X11/ALSA/curl
#                            -dev headers JUCE's configure step needs
#   ORACLE_JOBS              parallel jobs (default 2; CAPPED at 2)
#   ORACLE_FORCE_CONFIGURE   1 = re-run the configure step even if a cache exists
#
# The script verifies, before building, that the engine is a single commit on
# top of the pinned engine commit, on the expected branch, with a clean
# tree, and that the tap header in the tree is byte-identical to the one the
# committed generator script produces. It then configures, builds only the
# surgepy target, smoke-imports it and checks the engine's own version
# string. It writes nothing into this repository.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
VARIANT="${1:-}"
case "$VARIANT" in
  sxt028a-tap|sxt028c-tap|sxt372-effect-tap|sxt372-effect-replay) ;;
  *) echo "build_tap_oracle: usage: $0 <sxt028a-tap|sxt028c-tap|sxt372-effect-tap|sxt372-effect-replay>" >&2; exit 2 ;;
esac
VARIANT_DIR="$REPO_ROOT/oracle/$VARIANT"
GENERATOR="$VARIANT_DIR/apply_tap_patch.py"
[ -f "$GENERATOR" ] || { echo "build_tap_oracle: REFUSING: no generator at $GENERATOR" >&2; exit 2; }

die() { echo "build_tap_oracle: REFUSING: $*" >&2; exit 2; }
info() { echo "build_tap_oracle: $*"; }

ENGINE="${ORACLE_SURGE_DIR:-}"
[ -n "$ENGINE" ] || die "ORACLE_SURGE_DIR is unset (the external engine checkout on branch $VARIANT)"
PYTHON_BIN="${ORACLE_PYTHON:-}"
[ -n "$PYTHON_BIN" ] && [ -x "$PYTHON_BIN" ] || die "ORACLE_PYTHON is unset or not executable (CPython 3.11 for the surgepy binding)"
JOBS="${ORACLE_JOBS:-2}"
[ "$JOBS" -gt 2 ] && { info "capping ORACLE_JOBS=$JOBS at 2 (shared worker; SXT-307 method)"; JOBS=2; }

PIN="$(python3 - "$REPO_ROOT/oracle/manifest.json" <<'PYEOF'
import json, sys
print(json.load(open(sys.argv[1]))["engine"]["commit"])
PYEOF
)"
BRANCH="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["branch"])' "$VARIANT_DIR/build.json")"
BUILD_DIR_REL="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["build_dir_rel"])' "$VARIANT_DIR/build.json")"
BUILD_DIR="$ENGINE/$BUILD_DIR_REL"
sha256_of() { sha256sum "$1" | awk '{print $1}'; }

# ---- engine identity: single commit on the pin, right branch, clean, header matches
[ -d "$ENGINE/.git" ] || die "$ENGINE is not a git checkout"
HEAD_BRANCH="$(git -C "$ENGINE" rev-parse --abbrev-ref HEAD)"
[ "$HEAD_BRANCH" = "$BRANCH" ] || die "engine is on branch '$HEAD_BRANCH', expected '$BRANCH'"
PARENT="$(git -C "$ENGINE" rev-parse HEAD~1)"
[ "$PARENT" = "$PIN" ] || die "engine HEAD~1 is $PARENT, pin is $PIN (the tap must be ONE commit on top of the pin)"
N_COMMITS="$(git -C "$ENGINE" rev-list --count "$PIN..HEAD")"
[ "$N_COMMITS" = "1" ] || die "engine is $N_COMMITS commits on top of the pin, expected 1"
DIRTY="$(git -C "$ENGINE" status --porcelain --untracked-files=no)"
[ -z "$DIRTY" ] || die "engine tree has modified tracked files:
$DIRTY"
HEADER_REL="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["header_rel"])' "$VARIANT_DIR/build.json")"
WANT_SHA="$(python3 "$GENERATOR" --print-header-sha256)"
GOT_SHA="$(sha256_of "$ENGINE/$HEADER_REL")"
[ "$WANT_SHA" = "$GOT_SHA" ] || die "tap header $HEADER_REL in the tree ($GOT_SHA) is not the one the committed generator produces ($WANT_SHA)"
TAP_COMMIT="$(git -C "$ENGINE" rev-parse HEAD)"
info "engine ok: branch $BRANCH, commit ${TAP_COMMIT:0:12}, one commit on pin ${PIN:0:12}, header ${GOT_SHA:0:12} matches the generator"

# ---- private sysroot (JUCE configure-time headers), never a host path
if [ -n "${ORACLE_SYSROOT:-}" ]; then
  [ -d "$ORACLE_SYSROOT/usr/include" ] || die "ORACLE_SYSROOT=$ORACLE_SYSROOT has no usr/include"
  export C_INCLUDE_PATH="$ORACLE_SYSROOT/usr/include:$ORACLE_SYSROOT/usr/include/x86_64-linux-gnu${C_INCLUDE_PATH:+:$C_INCLUDE_PATH}"
  export CPLUS_INCLUDE_PATH="$ORACLE_SYSROOT/usr/include:$ORACLE_SYSROOT/usr/include/x86_64-linux-gnu${CPLUS_INCLUDE_PATH:+:$CPLUS_INCLUDE_PATH}"
  export PKG_CONFIG_PATH="$ORACLE_SYSROOT/usr/lib/x86_64-linux-gnu/pkgconfig:$ORACLE_SYSROOT/usr/share/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
  info "using private sysroot $ORACLE_SYSROOT for configure-time headers"
fi

# ---- configure (idempotent) and build only the surgepy target
# FindPythonLibsNew (PYBIND11_FINDPYTHON=OFF) resolves the library NAME from
# the interpreter but not its directory for a per-user CPython whose lib dir
# is not on the linker's default path (it then links -lpython3.11 and fails),
# so hand it the interpreter's own libpython explicitly. A relocatable
# CPython (python-build-standalone) reports its build-time LIBDIR
# (/install/lib), which does not exist where it was unpacked, so look next to
# the interpreter's base prefix first.
PYLIB="$(python3 - "$PYTHON_BIN" <<'PYEOF'
import os, subprocess, sys
code = r'''
import os, sys, sysconfig
ld = sysconfig.get_config_var("LDLIBRARY") or "libpython" + "%d.%d" % sys.version_info[:2] + ".so"
for d in (os.path.join(sys.base_prefix, "lib"), os.path.join(sys.base_prefix, "lib64"),
          sysconfig.get_config_var("LIBDIR") or ""):
    if d and os.path.isfile(os.path.join(d, ld)):
        print(os.path.join(d, ld))
        break
'''
out = subprocess.run([sys.argv[1], "-c", code], capture_output=True, text=True)
print(out.stdout.strip())
PYEOF
)"
if [ -n "$PYLIB" ] && [ -f "$PYLIB" ]; then
  PYLIB_CMAKE="-DPYTHON_LIBRARY=$PYLIB"
  info "linking against $PYLIB"
else
  PYLIB_CMAKE=""
  info "no libpython resolved from the interpreter; letting FindPythonLibsNew search"
fi
if [ ! -f "$BUILD_DIR/CMakeCache.txt" ] || [ "${ORACLE_FORCE_CONFIGURE:-0}" = "1" ]; then
  info "configuring $BUILD_DIR_REL (Release, Unix Makefiles, surgepy only)"
  (cd "$ENGINE" && cmake -S . -B "$BUILD_DIR" -G "Unix Makefiles" \
      -DCMAKE_BUILD_TYPE=Release \
      -DSURGE_BUILD_PYTHON_BINDINGS=ON \
      -DSURGE_BUILD_TESTRUNNER=OFF \
      -DPYBIND11_FINDPYTHON=OFF \
      -DPYTHON_EXECUTABLE="$PYTHON_BIN" \
      $PYLIB_CMAKE) || die "cmake configure failed"
else
  info "reusing configure in $BUILD_DIR_REL (set ORACLE_FORCE_CONFIGURE=1 to reconfigure)"
fi

info "building surgepy (-j$JOBS)"
cmake --build "$BUILD_DIR" --target surgepy -j"$JOBS" || die "build failed"

# ---- smoke: import, engine version string must carry the tap branch
SO_DIR="$BUILD_DIR/src/surge-python"
WANT_PREFIX="1.4.$BRANCH."
PYTHONPATH="$SO_DIR:$ENGINE/src/surge-python" "$PYTHON_BIN" - "$WANT_PREFIX" <<'PYEOF' || die "surgepy smoke import failed"
import os, sys
import surgepy
want = sys.argv[1]
v = surgepy.getVersion()
print("engine version:", v)
assert v.startswith(want), f"engine version {v!r} does not start with {want!r}"
s = surgepy.createSurge(48000)
print("sr:", s.getSampleRate(), "block:", s.getBlockSize())
s.allNotesOff()
PYEOF

ARTIFACT="$(ls "$SO_DIR"/surgepy*.so 2>/dev/null | head -1)"
[ -n "$ARTIFACT" ] || die "no surgepy extension under $SO_DIR"

# ---- Effect observation and replay builds share the live identity checker.
BUILDINFO_KIND="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("buildinfo_kind",""))' "$VARIANT_DIR/build.json")"
if [[ "$BUILDINFO_KIND" == effect-tap || "$BUILDINFO_KIND" == effect-replay ]]; then
  python3 "$SCRIPT_DIR/sxt372-effect-tap/build_identity.py" --variant "$VARIANT" --engine-dir "$ENGINE" --python "$PYTHON_BIN" \
      || die "effect-tap build identity refused (no BUILDINFO.json written)"
fi

info "OK: tap oracle built"
echo "export ORACLE_SURGE_DIR=$ENGINE"
echo "export ORACLE_BUILD_DIR_REL=$BUILD_DIR_REL"
echo "export ORACLE_PYTHON=$PYTHON_BIN"
echo "artifact: $ARTIFACT"
echo "artifact_sha256: $(sha256_of "$ARTIFACT")"
