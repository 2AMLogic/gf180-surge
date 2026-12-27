#!/usr/bin/env python3
"""#305 (SXT-305) -- oracle/fetch_tap_prebuilt.sh: the tap-overlay transport refuses what it
should, and a refusal holds.

What this pins, and what it does NOT:

  * PINS, hermetically against a scratch install root: the transport (a) installs an
    overlay of genuine identity and leaves the vanilla install untouched, (b) refuses
    an archive whose sha256 is not the pinned one before unpacking and deletes it,
    (c) refuses an archive with members outside the two-file allow-list before
    unpacking, (d) refuses a module whose sha256 is not the manifest's
    ``surgepy_sha256`` -- a baseline-only or wrong-tap build placed under the tap
    build directory -- before the engine is loaded, and removes it again, (e) refuses
    a BUILDINFO that disagrees with the manifest and removes it again, (f) refuses on
    the engine's own version string or sample rate when the digest pin itself has been
    subverted, and removes it again, (g) refuses to overwrite an existing install.
    A control with the rollback neutered reproduces the pre-#305 behaviour -- a
    refused overlay that stays under the build directory -- and shows the removal
    assertion is what detects it. The committed live record must agree with
    ``oracle/manifest.json`` and keep the re-grade gate.
  * DOES NOT: fetch from the broker, run the real engine, or establish anything about
    a real artifact's identity -- ``reports/SXT-305/`` retains the live transcripts
    taken on a dispatch worker for that. The script digest in that record is a
    historical provenance stamp (which bytes the transcripts were taken against),
    not a live pin. No fidelity, preset-support or licence claim.

The engine is a test double: the "module" in a crafted overlay is a JSON blob naming
the identity it reports, and the scratch venv's ``python`` serves that blob as
``surgepy`` before executing the transport's own stdin check unchanged.
"""

import hashlib
import io
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "oracle", "fetch_tap_prebuilt.sh")
MANIFEST = os.path.join(REPO, "oracle", "manifest.json")
RECORD = os.path.join(REPO, "reports", "SXT-305", "artifacts", "live-verification.json")
VARIANT = "sxt028c-tap"
BUILD_DIR = "build-py311-sxt028c-tap"
SO_REL = f"{BUILD_DIR}/src/surge-python/surgepy.cpython-311-x86_64-linux-gnu.so"
BI_NAME = f"BUILDINFO-{VARIANT}.json"
VANILLA_VERSION = "1.4.HEAD.58914e59c"          # what the #232 vanilla prebuilt reports
WRONG_TAP_VERSION = "1.4.sxt028a-tap.bc7f8695"  # the sibling tap build
LOST_ORIGINAL_COMMIT = "21056f915a214ebca18671abe98f5d3099fe1b38"
ROLLBACK_DEF = ('rollback() { rm -rf -- "${ROOT:?}/${BUILD_DIR_REL:?}" '
                '"${ROOT:?}/BUILDINFO-$VARIANT.json"; }')

pytestmark = pytest.mark.skipif(
    f"{platform.system()}-{platform.machine()}" != "Linux-x86_64",
    reason="the tap prebuilt transport is built and refused for linux-x86_64 only")


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _pins():
    with open(MANIFEST, encoding="utf-8") as f:
        m = json.load(f)
    return (m["engine"]["commit"], m["prebuilt"]["linux-x86_64"]["python"]["version"],
            m["prebuilt_tap"][VARIANT]["linux-x86_64"])


# ------------------------------------------------------------------ test doubles
SHIM = """#!{python}
import json, os, sys, types
sys.argv = sys.argv[1:]                      # '-': the transport's check arrives on stdin
here = os.environ["PYTHONPATH"].split(os.pathsep)[0]
[so] = [f for f in os.listdir(here) if f.startswith("surgepy.") and f.endswith(".so")]
ident = json.load(open(os.path.join(here, so)))   # the "binary" declares its own identity
mod = types.ModuleType("surgepy")
mod.__file__ = os.path.join(here, so)
mod.getVersion = lambda: ident["version"]


class _Instance:
    def getSampleRate(self):
        return float(ident.get("sample_rate", 48000))

    def getBlockSize(self):
        return 32

    def allNotesOff(self):
        pass


mod.createSurge = lambda sr: _Instance()
sys.modules["surgepy"] = mod
exec(sys.stdin.read())
"""

FAKE_KLT = """#!/usr/bin/env bash
# SXT-305 test double: no broker in tests. Serves $FAKE_KLT_SERVE when set; with
# $FAKE_KLT_EMPTY it reports success and produces nothing (a store client that lies); else fails.
echo "fake-klt: $*" >> "$FAKE_KLT_LOG"
[ -z "${FAKE_KLT_EMPTY:-}" ] || exit 0
[ -n "${FAKE_KLT_SERVE:-}" ] || exit 1
while [ "$#" -gt 0 ]; do [ "$1" = "-o" ] && { cp "$FAKE_KLT_SERVE" "$2"; exit 0; }; shift; done
exit 1
"""


@pytest.fixture
def lab(tmp_path):
    """A scratch install root that looks installed (vanilla) plus the doubles' PATH."""
    commit, py_ver, entry = _pins()
    base = tmp_path / "root" / commit
    linux = base / "linux-x86_64"
    vanilla = linux / "build-py311" / "src" / "surge-python"
    vanilla.mkdir(parents=True)
    (linux / ".installed-sha256").write_text("f" * 64 + "\n")
    (vanilla / "sentinel.so").write_bytes(b"vanilla")
    venv = base / "venv" / "bin"
    venv.mkdir(parents=True)
    shim = venv / "python"
    shim.write_text(SHIM.format(python=sys.executable))
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    (base / f"cpython-{py_ver}" / "lib").mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    klt = bindir / "klt"
    klt.write_text(FAKE_KLT)
    klt.chmod(klt.stat().st_mode | stat.S_IXUSR)
    return {"tmp": tmp_path, "base": base, "linux": linux, "overlay": linux / BUILD_DIR,
            "commit": commit, "entry": entry, "klt_log": tmp_path / "klt.log",
            "env": {"PATH": f"{bindir}:{os.environ.get('PATH', '')}",
                    "FAKE_KLT_LOG": str(tmp_path / "klt.log")}}


def module_blob(version, sample_rate=48000):
    return json.dumps({"version": version, "sample_rate": sample_rate}).encode()


def overlay_tar(path, blob, buildinfo=None, extra=()):
    """A two-member overlay (plus optional extra members) whose module is ``blob``."""
    bi = {"control": "SXT-305 hermetic test overlay; not an oracle", "tap_branch": VARIANT,
          "surgepy_module": os.path.basename(SO_REL), "surgepy_sha256": _sha256(blob)}
    bi.update(buildinfo or {})
    members = [(f"./{BI_NAME}", json.dumps(bi).encode()), (f"./{SO_REL}", blob), *extra]
    with tarfile.open(path, "w:gz") as tf:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o644
            tf.addfile(info, io.BytesIO(data))
    return path


def genuine_buildinfo(lab, blob):
    """A BUILDINFO that agrees with the committed manifest on every cross-checked field."""
    e = lab["entry"]
    return {"engine_commit": lab["commit"], "tap_branch_commit": e["tap_branch_commit"],
            "tap_version_string": e["tap_version_string"], "surgepy_sha256": _sha256(blob)}


def stage(lab, tar, artifact="ctl.tar.gz"):
    target = lab["base"] / artifact
    shutil.copyfile(tar, target)
    data = target.read_bytes()
    return {"artifact": artifact, "sha256": _sha256(data), "bytes": len(data),
            "uri": "artifact:evidence/SXT-305-TEST/not-in-any-store"}


def write_manifest(lab, tarball, **overrides):
    """The committed manifest with only this variant's linux-x86_64 entry rewritten."""
    with open(MANIFEST, encoding="utf-8") as f:
        m = json.load(f)
    e = m["prebuilt_tap"][VARIANT]["linux-x86_64"]
    e.update(tarball)
    e.update(overrides)
    path = lab["tmp"] / "manifest.json"
    path.write_text(json.dumps(m))
    return str(path)


def genuine(lab, blob=None, buildinfo=None, extra=()):
    """Stage an overlay whose module reports the committed tap version string, with a BUILDINFO
    that agrees with the manifest, and write the manifest for it (its digest pin describes this
    test-double module, as the committed pin describes the real one)."""
    blob = blob if blob is not None else module_blob(lab["entry"]["tap_version_string"])
    bi = genuine_buildinfo(lab, blob)
    bi.update(buildinfo or {})
    tarball = stage(lab, overlay_tar(lab["tmp"] / "ctl.tar.gz", blob, bi, extra))
    return blob, write_manifest(lab, tarball, surgepy_sha256=_sha256(blob))


def run(lab, manifest, script=SCRIPT, serve=None, store_empty=False):
    env = dict(lab["env"], ORACLE_MANIFEST=manifest, ORACLE_PREBUILT_ROOT=str(lab["tmp"] / "root"))
    env.pop("ORACLE_PREBUILT_URL", None)
    if serve:
        env["FAKE_KLT_SERVE"] = str(serve)
    if store_empty:
        env["FAKE_KLT_EMPTY"] = "1"
    return subprocess.run([script, VARIANT], capture_output=True, text=True, env=env,
                          cwd=str(lab["tmp"]))


# ------------------------------------------------------------------ assertions
def so_path(lab):
    return lab["linux"] / SO_REL


def bi_path(lab):
    return lab["linux"] / BI_NAME


def assert_refused(r, *needles):
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert "REFUSING" in r.stderr
    for n in needles:
        assert n in r.stderr, (n, r.stderr)
    assert "OK: tap oracle overlay installed" not in r.stdout


def assert_not_installed(lab):
    assert not lab["overlay"].exists() and not bi_path(lab).exists(), \
        f"an overlay is installed under {lab['overlay']}"


def assert_vanilla_untouched(lab):
    assert (lab["linux"] / ".installed-sha256").read_text() == "f" * 64 + "\n"
    assert (lab["linux"] / "build-py311" / "src" / "surge-python" / "sentinel.so").read_bytes() == b"vanilla"


def assert_installed(lab, blob):
    assert so_path(lab).read_bytes() == blob and bi_path(lab).exists()


# ------------------------------------------------------------------ the transport
def test_genuine_identity_overlay_installs_and_is_selected_by_nothing_by_default(lab):
    blob, m = genuine(lab)
    r = run(lab, m)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "OK: tap oracle overlay installed" in r.stdout
    assert f"engine version: {lab['entry']['tap_version_string']}" in r.stdout
    assert "sr: 48000" in r.stdout
    assert_installed(lab, blob)
    assert_vanilla_untouched(lab)
    hint = [ln for ln in r.stdout.splitlines() if ln.startswith("#") and "ORACLE_BUILD_DIR_REL=" in ln]
    assert len(hint) == 1 and "render_aw49_reference.py" not in hint[0]
    assert f"no tool selects {BUILD_DIR} by default" in hint[0]
    assert f"export ORACLE_BUILD_DIR_REL={BUILD_DIR}" in hint[0]


def test_incorrect_artifact_hash_is_refused_before_unpacking_and_deleted(lab):
    # the pin is the genuine artifact's; the store hands back different bytes
    pinned = stage(lab, overlay_tar(lab["tmp"] / "pinned.tar.gz",
                                    module_blob(lab["entry"]["tap_version_string"]),
                                    genuine_buildinfo(lab, module_blob(lab["entry"]["tap_version_string"]))),
                   "pinned.tar.gz")
    (lab["base"] / "pinned.tar.gz").unlink()            # nothing cached: the store is asked
    other = overlay_tar(lab["tmp"] / "other.tar.gz", module_blob(VANILLA_VERSION))
    r = run(lab, write_manifest(lab, pinned), serve=other)
    assert_refused(r, "tap prebuilt sha256 mismatch", pinned["sha256"])
    assert not (lab["base"] / "pinned.tar.gz").exists(), "a refused download was kept in the cache"
    assert_not_installed(lab)
    klt_calls = lab["klt_log"].read_text()
    assert "artifact get" in klt_calls and pinned["uri"] in klt_calls
    assert_vanilla_untouched(lab)


def test_store_client_that_produces_nothing_is_refused(lab):
    # the store client exits 0 but writes no file: there is nothing to verify
    _, m = genuine(lab)
    (lab["base"] / "ctl.tar.gz").unlink()
    r = run(lab, m, store_empty=True)
    assert_refused(r, "klt artifact get returned without producing ctl.tar.gz", "not unpacking")
    assert not (lab["base"] / "ctl.tar.gz").exists()
    assert_not_installed(lab)


def test_archive_that_omits_the_module_is_refused_and_removed(lab):
    # the member check is a deny list: an archive of only the BUILDINFO passes it, so the
    # overlay's completeness is checked after unpacking and the stray file is removed
    only_bi = lab["tmp"] / "only-bi.tar.gz"
    with tarfile.open(only_bi, "w:gz") as tf:
        data = json.dumps(genuine_buildinfo(lab, b"x")).encode()
        info = tarfile.TarInfo(f"./{BI_NAME}")
        info.size, info.mode = len(data), 0o644
        tf.addfile(info, io.BytesIO(data))
    tarball = stage(lab, only_bi)
    r = run(lab, write_manifest(lab, tarball))
    assert_refused(r, "is not the two-file overlay", "Overlay removed")
    assert_not_installed(lab)
    assert_vanilla_untouched(lab)


def test_unexpected_member_is_refused_before_unpacking(lab):
    _, m = genuine(lab, extra=[(f"./{BUILD_DIR}/src/surge-python/surgepy.py", b"raise SystemExit('shadowed')\n")])
    r = run(lab, m)
    assert_refused(r, "holds unexpected members", "surge-python/surgepy.py")
    assert_not_installed(lab)
    assert_vanilla_untouched(lab)


@pytest.mark.parametrize("label,version", [("baseline-only", VANILLA_VERSION),
                                           ("wrong-tap", WRONG_TAP_VERSION)])
def test_module_digest_refuses_a_build_that_is_not_the_pinned_one_and_removes_it(lab, label, version):
    # a baseline-only / wrong-tap module under the tap build directory, against the genuine pins
    blob = module_blob(version)
    tarball = stage(lab, overlay_tar(lab["tmp"] / "wrong.tar.gz", blob, genuine_buildinfo(lab, blob)))
    r = run(lab, write_manifest(lab, tarball))
    assert_refused(r, f"unpacked surgepy sha256 is {_sha256(blob)}",
                   f"not the manifest's surgepy_sha256 {lab['entry']['surgepy_sha256']}",
                   "Overlay removed")
    assert "smoke: importing" not in r.stdout, "a wrong build must be refused before the engine loads it"
    assert_not_installed(lab)
    assert_vanilla_untouched(lab)


@pytest.mark.parametrize("label,version", [("baseline-only", VANILLA_VERSION),
                                           ("wrong-tap", WRONG_TAP_VERSION)])
def test_engine_version_string_refuses_when_the_digest_pin_itself_is_subverted(lab, label, version):
    # the manifest's surgepy_sha256 and the BUILDINFO both agree with the wrong module: only
    # the engine's own version string can still tell this build from the tap build
    blob = module_blob(version)
    tarball = stage(lab, overlay_tar(lab["tmp"] / "subverted.tar.gz", blob, genuine_buildinfo(lab, blob)))
    r = run(lab, write_manifest(lab, tarball, surgepy_sha256=_sha256(blob)))
    assert "smoke: importing" in r.stdout
    assert_refused(r, f"engine reports '{version}', manifest records '{lab['entry']['tap_version_string']}'",
                   "tap prebuilt identity check failed", "Overlay removed")
    assert_not_installed(lab)
    assert_vanilla_untouched(lab)


def test_sample_rate_other_than_48k_is_refused_and_removed(lab):
    blob = module_blob(lab["entry"]["tap_version_string"], sample_rate=44100)
    tarball = stage(lab, overlay_tar(lab["tmp"] / "44k.tar.gz", blob, genuine_buildinfo(lab, blob)))
    r = run(lab, write_manifest(lab, tarball, surgepy_sha256=_sha256(blob)))
    assert_refused(r, "engine sample rate is 44100.0, manifest pins 48000", "Overlay removed")
    assert_not_installed(lab)


@pytest.mark.parametrize("field,value", [("tap_branch_commit", "0" * 40),
                                         ("tap_version_string", "1.4.sxt028c-tap.21056f915"),
                                         ("engine_commit", "0" * 40)])
def test_buildinfo_disagreement_is_refused_and_removed(lab, field, value):
    blob, m = genuine(lab, buildinfo={field: value})
    r = run(lab, m)
    assert_refused(r, f"{BI_NAME} disagrees with oracle/manifest.json", field, "Overlay removed")
    assert_not_installed(lab)
    assert_vanilla_untouched(lab)


def test_second_install_refuses_to_overwrite_and_keeps_the_first(lab):
    blob, m = genuine(lab)
    assert run(lab, m).returncode == 0
    assert_installed(lab, blob)
    r = run(lab, m)
    assert_refused(r, f"{lab['overlay']} is already installed")
    assert_installed(lab, blob)
    assert_vanilla_untouched(lab)


def test_control_neutered_rollback_leaves_the_refused_overlay_and_the_test_sees_it(lab, tmp_path):
    """The pre-#305 behaviour, reproduced: with the rollback neutered, a baseline-only module
    that failed its digest check stays under the tap build directory. The removal assertion
    is what detects it, so the control must show the overlay present and that assertion failing."""
    neutered = tmp_path / "oracle" / "fetch_tap_prebuilt.sh"
    neutered.parent.mkdir()
    src = open(SCRIPT, encoding="utf-8").read()
    assert ROLLBACK_DEF in src, "control no longer finds the rollback definition"
    neutered.write_text(src.replace(ROLLBACK_DEF, "rollback() { :; }"))
    neutered.chmod(neutered.stat().st_mode | stat.S_IXUSR)
    blob = module_blob(VANILLA_VERSION)
    tarball = stage(lab, overlay_tar(lab["tmp"] / "wrong.tar.gz", blob, genuine_buildinfo(lab, blob)))
    r = run(lab, write_manifest(lab, tarball), script=str(neutered))
    assert_refused(r, "not the manifest's surgepy_sha256")
    assert so_path(lab).read_bytes() == blob and bi_path(lab).exists(), \
        "control no longer reproduces the defect"
    with pytest.raises(AssertionError):
        assert_not_installed(lab)


# ------------------------------------------------------------------ the record
def test_live_record_agrees_with_the_manifest_and_keeps_the_regrade_gate():
    with open(RECORD, encoding="utf-8") as f:
        rec = json.load(f)
    _, _, entry = _pins()
    ident = rec["identity"]
    for k in ("tap_version_string", "surgepy_sha256", "tap_branch_commit", "artifact", "sha256", "uri"):
        assert ident[k] == entry[k], k
    lost = ident["lost_original"]                       # verbatim from the SXT-565 provenance record
    assert lost["branch_commit"] == LOST_ORIGINAL_COMMIT
    assert lost["branch_commit"] != ident["tap_branch_commit"]
    assert lost["version_string"] != ident["tap_version_string"]
    assert lost["header_sha256"] != ident["tap_header"]["sha256"]
    assert rec["verdict"] == {"availability": "PASS", "re_grade_authorization": "BLOCKED"}
    assert rec["re_grade_authorization"]["blocked_by"] == 888
    assert rec["re_grade_authorization"]["s94_released"] is False
