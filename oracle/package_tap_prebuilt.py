#!/usr/bin/env python3
"""Package a rebuilt tap oracle as a private prebuilt overlay (issue #565).

    python3 oracle/package_tap_prebuilt.py <sxt028a-tap|sxt028c-tap> --out TARBALL

Environment: ORACLE_SURGE_DIR (the patched engine checkout, on the variant's
tap branch) and ORACLE_PYTHON (the interpreter the binding was built against).

Verifies the tree the way oracle/build_tap_oracle.sh does (clean single
commit on the pin, right branch, header byte-identical to the committed
generator), then writes a tar.gz holding ONLY compiled output:

    ./BUILDINFO-<variant>.json
    ./<build_dir_rel>/src/surge-python/surgepy.cpython-311-x86_64-linux-gnu.so

The archive is an OVERLAY for the #232 vanilla prebuilt install root
(oracle/fetch-and-build.sh --prebuilt): it adds the tap build directory next to
the vanilla root's resources/ and never replaces the vanilla BUILDINFO.json or
build-py311/. No engine source, patch or preset asset is in it. The engine is
GPL-3.0-or-later: the archive is stored in the fleet artifact broker
($KLT_ARTIFACT_BROKER) through the committed manifests/artifacts manifest and
is never committed to this repository. Standard library only. It identifies
one build; it establishes no fidelity, preset-support or licence conclusion.
"""

import argparse
import gzip
import hashlib
import json
import os
import platform
import subprocess
import sys
import tarfile
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from refusal import Refuse  # noqa: E402
PIN = json.load(open(os.path.join(REPO, "oracle", "manifest.json")))["engine"]["commit"]
VARIANTS = ("sxt028a-tap", "sxt028c-tap")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, cwd=None, env=None):
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise Refuse(f"{' '.join(cmd[:3])}... failed: {(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout.strip()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("variant", choices=VARIANTS)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        engine = os.environ.get("ORACLE_SURGE_DIR")
        python_bin = os.environ.get("ORACLE_PYTHON")
        if not engine or not python_bin:
            raise Refuse("ORACLE_SURGE_DIR and ORACLE_PYTHON are required")
        vdir = os.path.join(REPO, "oracle", args.variant)
        cfg = json.load(open(os.path.join(vdir, "build.json")))
        generator = os.path.join(vdir, "apply_tap_patch.py")
        branch, build_rel, header_rel = cfg["branch"], cfg["build_dir_rel"], cfg["header_rel"]

        head = run(["git", "-C", engine, "rev-parse", "HEAD"])
        head_branch = run(["git", "-C", engine, "rev-parse", "--abbrev-ref", "HEAD"])
        parent = run(["git", "-C", engine, "rev-parse", "HEAD~1"])
        n_commits = run(["git", "-C", engine, "rev-list", "--count", f"{PIN}..HEAD"])
        dirty = run(["git", "-C", engine, "status", "--porcelain", "--untracked-files=no"])
        if head_branch != branch or parent != PIN or n_commits != "1" or dirty:
            raise Refuse(f"engine is not a clean single commit on the pin: branch={head_branch} "
                         f"parent={parent} commits={n_commits} dirty={dirty!r}")
        changed = sorted(run(["git", "-C", engine, "diff", "--name-only", PIN, "HEAD"]).splitlines())
        header_sha = sha256_file(os.path.join(engine, header_rel))
        want_header = run([sys.executable, generator, "--print-header-sha256"])
        if header_sha != want_header:
            raise Refuse(f"header {header_rel} sha256 {header_sha} != generator {want_header}")

        so_dir = os.path.join(engine, build_rel, "src", "surge-python")
        so = [f for f in os.listdir(so_dir) if f.startswith("surgepy") and f.endswith(".so")]
        if len(so) != 1:
            raise Refuse(f"expected exactly one surgepy .so in {so_dir}, found {so}")
        env = dict(os.environ)
        env["PYTHONPATH"] = so_dir + ":" + env.get("PYTHONPATH", "")
        out = run([python_bin, "-c", "import surgepy, os; print(surgepy.getVersion()); "
                   "print(os.path.basename(surgepy.__file__))"], env=env)
        version, so_name = out.splitlines()[0], out.splitlines()[1]
        if not version.startswith(f"1.4.{branch}.") or so_name != so[0]:
            raise Refuse(f"engine reports {version!r} / {so_name!r}; expected prefix 1.4.{branch}. / {so[0]!r}")
        pyinfo = run([python_bin, "-c", "import sys, numpy; print(sys.version.split()[0], numpy.__version__)"],
                     env=env).split()
        commit_time = run(["git", "-C", engine, "show", "-s", "--format=%ct", "HEAD"])
        try:
            glibc = platform.libc_ver()[1]
        except Exception:  # pragma: no cover
            glibc = "unknown"

        out_path = os.path.abspath(args.out)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        info_name = f"BUILDINFO-{args.variant}.json"
        info = {
            "artifact": os.path.basename(out_path),
            "engine_commit": PIN,
            "tap_branch": branch,
            "tap_branch_commit": head,
            "tap_version_string": version,
            "surgepy_module": so_name,
            "surgepy_sha256": sha256_file(os.path.join(so_dir, so[0])),
            "generator": os.path.relpath(generator, REPO),
            "generator_sha256": sha256_file(generator),
            "header_rel": header_rel,
            "header_sha256": header_sha,
            "diff_files": changed,
            "python": pyinfo[0],
            "numpy": pyinfo[1],
            "platform": "linux-x86_64",
            "glibc_min": glibc,
            "built_in": f"{platform.system()} {platform.release()} dispatch worker (host toolchain, no container)",
            "build_date": time.strftime("%Y-%m-%d", time.gmtime()),
            "cmake_configure": "cmake -S . -B " + build_rel + ' -G "Unix Makefiles" -DCMAKE_BUILD_TYPE=Release '
                               "-DSURGE_BUILD_PYTHON_BINDINGS=ON -DSURGE_BUILD_TESTRUNNER=OFF "
                               "-DPYBIND11_FINDPYTHON=OFF -DPYTHON_EXECUTABLE=<CPython 3.11> "
                               "-DPYTHON_LIBRARY=<that interpreter's libpython> (oracle/build_tap_oracle.sh)",
            "layout": ("overlay for the #232 vanilla prebuilt install root: adds "
                       f"{build_rel}/src/surge-python/{so_name} next to its resources/ and build-py311/; "
                       "install with oracle/fetch_tap_prebuilt.sh " + args.variant),
            "license": "GPL-3.0-or-later (Surge XT engine plus an observation-only tap); private prebuilt, "
                       "stored in the fleet artifact broker, never committed or published",
        }
        with tempfile.TemporaryDirectory(prefix="sxt565-package-") as stage:
            with open(os.path.join(stage, info_name), "w", encoding="utf-8") as f:
                json.dump(info, f, indent=1, sort_keys=True)
                f.write("\n")
            leaf_dir = os.path.join(stage, build_rel, "src", "surge-python")
            os.makedirs(leaf_dir)
            os.link(os.path.join(so_dir, so[0]), os.path.join(leaf_dir, so[0]))
            with open(out_path, "wb") as fout:
                with gzip.GzipFile(fileobj=fout, mode="wb", compresslevel=6, mtime=0, filename="") as gz:
                    with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tar:
                        for rel in sorted((info_name, os.path.join(build_rel, "src", "surge-python", so[0]))):
                            ti = tar.gettarinfo(os.path.join(stage, rel), arcname="./" + rel)
                            ti.uid = ti.gid = 0
                            ti.uname = ti.gname = ""
                            ti.mtime = int(commit_time)
                            with open(os.path.join(stage, rel), "rb") as fh:
                                tar.addfile(ti, fh)
        print(json.dumps({
            "variant": args.variant, "tarball": out_path, "tarball_sha256": sha256_file(out_path),
            "tarball_bytes": os.path.getsize(out_path), "tap_version_string": version,
            "surgepy_sha256": info["surgepy_sha256"], "members": ["./" + info_name,
                              "./" + os.path.join(build_rel, "src", "surge-python", so[0])],
        }, indent=1, sort_keys=True))
        return 0
    except Refuse as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
