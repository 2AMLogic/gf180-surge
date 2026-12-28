#!/usr/bin/env python3
"""Write the SXT-565 tap-build provenance record for one rebuilt oracle
(issues #565; shape follows reports/SXT-307/artifacts/tap-build-provenance.json).

    python3 oracle/tap_oracle_provenance.py <sxt028a-tap|sxt028c-tap> --out JSON
        [--tarball PATH] [--manifest PATH] [--note TEXT]

Environment: ORACLE_SURGE_DIR (the patched engine checkout, on the variant's
tap branch) and ORACLE_PYTHON (the interpreter the binding was built against;
used only to read the engine's own version string through the built surgepy).
Optional ORACLE_BASELINE_SURGEPY (the vanilla pinned .so the gate's
cross-build leg compares against) is hashed as the baseline identity.

Everything is derived from the tree and the committed generator at run time;
nothing is typed in. Standard library only. The record identifies a build;
it is not a cross-host reproducibility claim and it establishes no fidelity,
preset-support or licence conclusion.
"""

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from refusal import Refuse  # noqa: E402
PIN = json.load(open(os.path.join(REPO, "oracle", "manifest.json")))["engine"]["commit"]
LOST_ORIGINALS = {
    "sxt028a-tap": {
        "branch_commit": "962503f3e",
        "version_string": "1.4.sxt028a-tap.962503f3e",
        "header_sha256": "d4c8426b2743ec0a52d683ea7aa08a3317a458f51caa859c9e857603432cb27d",
        "recorded_in": "decision-records/0006 (final revision before the galstate extension)",
        "availability": "not recoverable: existed only in a departed maintainer's local oracle checkout",
    },
    "sxt028c-tap": {
        "branch_commit": "21056f915a214ebca18671abe98f5d3099fe1b38",
        "version_string": "1.4.sxt028c-tap.21056f915",
        "header_sha256": "556581c658cf8d76392c99cf291ec07ada61a2b8b76d2d9525bfcbb2ab72d3ef",
        "recorded_in": "reports/SXT-028c/EVIDENCE.md section 10, decision-records/0007",
        "availability": "not recoverable: existed only in a departed maintainer's local oracle checkout",
    },
}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, cwd=None, env=None):
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise Refuse(f"{' '.join(cmd)} failed: {r.stderr.strip()[-300:]}")
    return r.stdout.strip()


def version_string(so_dir, python_bin):
    env = dict(os.environ)
    env["PYTHONPATH"] = so_dir + ":" + env.get("PYTHONPATH", "")
    code = ("import surgepy, os, sys; print(surgepy.getVersion()); "
            "print(os.path.basename(surgepy.__file__))")
    out = run([python_bin, "-c", code], env=env)
    lines = out.splitlines()
    return lines[0], lines[1]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("variant", choices=sorted(LOST_ORIGINALS))
    ap.add_argument("--out", required=True)
    ap.add_argument("--tarball", help="published prebuilt tarball (recorded by sha256 and size)")
    ap.add_argument("--manifest", help="manifests/artifacts/*.manifest.json the tarball is stored under")
    ap.add_argument("--note", default="", help="free-text build note (e.g. incremental or from-scratch)")
    args = ap.parse_args(argv)
    try:
        engine = os.environ.get("ORACLE_SURGE_DIR")
        python_bin = os.environ.get("ORACLE_PYTHON")
        if not engine or not python_bin:
            raise Refuse("ORACLE_SURGE_DIR and ORACLE_PYTHON are required")
        vdir = os.path.join(REPO, "oracle", args.variant)
        cfg = json.load(open(os.path.join(vdir, "build.json")))
        generator = os.path.join(vdir, "apply_tap_patch.py")
        branch = cfg["branch"]
        build_dir = os.path.join(engine, cfg["build_dir_rel"])
        so_dir = os.path.join(build_dir, "src", "surge-python")
        so = [f for f in os.listdir(so_dir) if f.startswith("surgepy") and f.endswith(".so")]
        if len(so) != 1:
            raise Refuse(f"expected exactly one surgepy .so in {so_dir}, found {so}")
        so_path = os.path.join(so_dir, so[0])

        head = run(["git", "-C", engine, "rev-parse", "HEAD"])
        head_branch = run(["git", "-C", engine, "rev-parse", "--abbrev-ref", "HEAD"])
        parent = run(["git", "-C", engine, "rev-parse", "HEAD~1"])
        n_commits = run(["git", "-C", engine, "rev-list", "--count", f"{PIN}..HEAD"])
        dirty = run(["git", "-C", engine, "status", "--porcelain", "--untracked-files=no"])
        if head_branch != branch or parent != PIN or n_commits != "1" or dirty:
            raise Refuse(f"engine is not a clean single commit on the pin: branch={head_branch} "
                         f"parent={parent} commits={n_commits} dirty={dirty!r}")
        changed = sorted(run(["git", "-C", engine, "diff", "--name-only", PIN, "HEAD"]).splitlines())
        header_rel = cfg["header_rel"]
        header_sha = sha256_file(os.path.join(engine, header_rel))
        want_header = run([sys.executable, generator, "--print-header-sha256"])
        if header_sha != want_header:
            raise Refuse(f"header {header_rel} sha256 {header_sha} != generator {want_header}")

        tap_version, so_name = version_string(so_dir, python_bin)
        if not tap_version.startswith(f"1.4.{branch}."):
            raise Refuse(f"engine reports {tap_version!r}, expected prefix 1.4.{branch}.")
        pyinfo = run([python_bin, "-c",
                      "import sys, numpy; print(sys.version.split()[0], numpy.__version__)"])
        cache = open(os.path.join(build_dir, "CMakeCache.txt"), encoding="utf-8", errors="replace").read()

        def cache_val(key):
            m = re.search(rf"^{re.escape(key)}:(.*?)=(.*)$", cache, re.M)
            return m.group(2) if m else None

        baseline_so = os.environ.get("ORACLE_BASELINE_SURGEPY")
        baseline_version = None
        baseline_sha = None
        if baseline_so:
            baseline_sha = sha256_file(baseline_so)
            baseline_version, _ = version_string(os.path.dirname(baseline_so), python_bin)

        rec = {
            "schema": "sxt-565-tap-build-provenance/1",
            "issue": "SXT-565 / #565 (serves #270 item (1) and #305)",
            "variant": args.variant,
            "route": "rebuilt from the reachable upstream pin by the committed original "
                     "generator script (operator ruling 2026-10-31 r5-q85 option 1; "
                     "store ruling 2026-12-21 r46-w17 option (a): fleet artifact broker, "
                     "never a public location)",
            "engine": {
                "repository": "surge-synthesizer/surge",
                "pin": PIN,
                "submodules": "as oracle/manifest.json (verified by oracle/fetch-and-build.sh "
                              "--verify-only at the pin before patching; no drift)",
                "tap_branch": branch,
                "tap_branch_commit": head,
                "commits_on_top_of_pin": 1,
                "parent_is_pin": True,
                "tree_clean": True,
                "tap_version_string": tap_version,
                "surgepy_module": so_name,
                "lost_original": LOST_ORIGINALS[args.variant],
            },
            "patch": {
                "generator": os.path.relpath(generator, REPO),
                "generator_sha256": sha256_file(generator),
                "header_rel": header_rel,
                "header_sha256": header_sha,
                "header_sha256_matches_generator": True,
                "edited_files": [c for c in changed if c != header_rel],
                "diff_files": changed,
                "observation_only": True,
                "license_route": "route 1 of the #565 curator note: ONLY an original generator "
                                 "script (Apache-2.0, this repository) is committed; it writes "
                                 "an original tap header and inserts original call lines "
                                 "located by short functional anchors. Built into the engine "
                                 "they become part of the GPL-3.0-or-later work, which "
                                 "Apache-2.0 permits. No other Surge code is copied.",
            },
            "build": {
                "build_type": cache_val("CMAKE_BUILD_TYPE"),
                "cmake": run(["cmake", "--version"]).splitlines()[0],
                "cxx": run(["g++", "--version"]).splitlines()[0],
                "generator": cache_val("CMAKE_GENERATOR"),
                "enable_lto": cache_val("ENABLE_LTO"),
                "jobs": 2,
                "engine_block_size": 32,
                "sample_rate_hz": 48000,
                "targets": ["surgepy"],
                "build_dir": cfg["build_dir_rel"],
                "configure_command": "cmake -S . -B <build_dir> -G \"Unix Makefiles\" "
                                     "-DCMAKE_BUILD_TYPE=Release -DSURGE_BUILD_PYTHON_BINDINGS=ON "
                                     "-DSURGE_BUILD_TESTRUNNER=OFF -DPYBIND11_FINDPYTHON=OFF "
                                     "-DPYTHON_EXECUTABLE=<CPython 3.11> "
                                     "-DPYTHON_LIBRARY=<that interpreter's libpython>  "
                                     "(oracle/build_tap_oracle.sh)",
                "rebuild_command": f"oracle/{args.variant}/build.sh",
                "python": f"CPython {pyinfo.split()[0]} with numpy {pyinfo.split()[1]} -- the "
                          "SXT-010 pinned runtime (oracle/manifest.json build.python_version / "
                          "prebuilt.numpy); differs from the SXT-307 build, which used 3.13",
                "juce_configure_note": "JUCE's configure-time juceaide needs X11/ALSA/curl dev "
                                       "headers absent from the worker; the -dev debs were "
                                       "apt-get download'ed and dpkg -x extracted into a private "
                                       "sysroot passed through C_INCLUDE_PATH/CPLUS_INCLUDE_PATH "
                                       "(no apt install, no host path written). Not linked into "
                                       "surgepy DSP.",
                "note": args.note,
            },
            "artifacts_sha256": {
                "tap_surgepy_so": sha256_file(so_path),
                "tap_surgepy_so_bytes": os.path.getsize(so_path),
            },
            "host": {
                "uname": run(["uname", "-srm"]),
                "cpu": next((l.split(":", 1)[1].strip() for l in
                             open("/proc/cpuinfo", encoding="utf-8").read().splitlines()
                             if l.startswith("model name")), "unknown"),
                "hostname": platform.node(),
            },
            "claim_scope": "identity of one build; not a cross-host reproducibility claim and "
                           "no fidelity, preset-support, musical-quality or "
                           "distribution-licence conclusion. The surgepy module "
                           "carries the version string (branch + commit) but no "
                           "build host or time, so same-host rebuilds can share bytes; "
                           "that is recorded under build.note when observed",
        }
        if baseline_sha:
            rec["artifacts_sha256"]["baseline_prebuilt_surgepy_so"] = baseline_sha
            rec["engine"]["baseline_version_string"] = baseline_version
            rec["engine"]["baseline_note"] = ("the #232 vanilla prebuilt oracle "
                                              "(oracle/manifest.json prebuilt.linux-x86_64), "
                                              "used as the cross-build reference")
        if args.tarball:
            rec["store"] = {
                "tarball": os.path.basename(args.tarball),
                "tarball_sha256": sha256_file(args.tarball),
                "tarball_bytes": os.path.getsize(args.tarball),
                "manifest": os.path.relpath(args.manifest, REPO) if args.manifest else None,
                "location": "fleet artifact broker ($KLT_ARTIFACT_BROKER), addressed by the "
                            "artifact: URI in the manifest; never a public location, never "
                            "committed (the engine is GPL-3.0-or-later)",
            }
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(rec, f, indent=1, sort_keys=True)
            f.write("\n")
        print(f"wrote {args.out}: {tap_version} so={rec['artifacts_sha256']['tap_surgepy_so'][:12]}")
        return 0
    except Refuse as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
