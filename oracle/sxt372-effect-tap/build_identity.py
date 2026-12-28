#!/usr/bin/env python3
"""Write the BUILDINFO.json of a built SXT-372 effect-tap oracle (#372/#444).

    python3 oracle/sxt372-effect-tap/build_identity.py --engine-dir DIR
        --python PY [--build-dir-rel REL] [--note TEXT]

Called by oracle/build_tap_oracle.sh after the surgepy target built and
smoke-imported. Everything is derived from the patched checkout, the
committed generator and oracle/manifest.json at run time; nothing is typed
in. It refuses (exit 2, writes nothing) unless the checkout is ONE clean
commit on top of the pinned engine commit, on the variant's branch, whose
diff is exactly the tap header plus the two edited engine files, whose header
is the one the committed generator produces, and whose every submodule sits
at the manifest pin. The written record is the `effect_tap` identity that
tools/audit_effect_settle_boundaries.py (`oracle_identity`, `tap_availability`)
re-derives live before any observation is accepted.

Standard library only. The record identifies one build; it is not a
cross-host reproducibility claim and establishes no fidelity, preset-support
or licence conclusion.
"""

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import datetime

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
from refusal import Refuse  # noqa: E402

VARIANT = "sxt372-effect-tap"
VDIR = os.path.join(REPO, "oracle", VARIANT)
MANIFEST = json.load(open(os.path.join(REPO, "oracle", "manifest.json")))
PIN = MANIFEST["engine"]["commit"]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, cwd=None, env=None):
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise Refuse(f"{' '.join(cmd[:3])}... failed: {r.stderr.strip()[-300:]}")
    return r.stdout


def git(engine, *args):
    return run(["git", "-C", engine, *args]).strip()


def submodules_sha256(engine):
    """The manifest's `submodules` list with each commit replaced by the
    checkout's actual HEAD, hashed exactly as the audit's
    `manifest_submodules_sha256()` hashes the manifest list."""
    live = [{"path": s["path"], "commit": git(os.path.join(engine, s["path"]),
                                              "rev-parse", "HEAD")}
            for s in MANIFEST["submodules"]]
    return hashlib.sha256(json.dumps(live, sort_keys=True).encode()).hexdigest(), live


def engine_version(so_dir, python_bin):
    env = dict(os.environ)
    env["PYTHONPATH"] = so_dir + ":" + env.get("PYTHONPATH", "")
    out = run([python_bin, "-c",
               "import surgepy, os; s = surgepy.createSurge(48000); "
               "print(surgepy.getVersion()); print(os.path.basename(surgepy.__file__)); "
               "print(s.getSampleRate()); print(s.getBlockSize()); s.allNotesOff()"], env=env)
    lines = out.splitlines()
    return lines[0], lines[1], float(lines[2]), int(lines[3])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--engine-dir", required=True)
    ap.add_argument("--python", required=True,
                    help="the interpreter the binding was built against")
    ap.add_argument("--build-dir-rel", default=None)
    ap.add_argument("--note", default="")
    ap.add_argument("--check", action="store_true",
                    help="verify an existing BUILDINFO.json against the tree; write nothing")
    args = ap.parse_args(argv)
    try:
        engine = os.path.abspath(args.engine_dir)
        cfg = json.load(open(os.path.join(VDIR, "build.json")))
        generator = os.path.join(VDIR, "apply_tap_patch.py")
        build_dir_rel = args.build_dir_rel or cfg["build_dir_rel"]
        build_dir = os.path.join(engine, build_dir_rel)
        so_dir = os.path.join(build_dir, "src", "surge-python")

        # ---- the patch: one clean commit on the pin, right branch, right files
        head = git(engine, "rev-parse", "HEAD")
        branch = git(engine, "rev-parse", "--abbrev-ref", "HEAD")
        parent = git(engine, "rev-parse", "HEAD~1")
        n_commits = git(engine, "rev-list", "--count", f"{PIN}..HEAD")
        dirty = git(engine, "status", "--porcelain", "--untracked-files=no")
        if branch != cfg["branch"] or parent != PIN or n_commits != "1" or dirty:
            raise Refuse(f"engine is not a clean single commit on the pin: branch={branch} "
                         f"parent={parent} commits={n_commits} dirty={dirty!r}")
        changed = sorted(git(engine, "diff", "--name-only", PIN, "HEAD").splitlines())
        header_rel = cfg["header_rel"]
        allowed = {header_rel, "src/common/dsp/Effect.cpp", "src/common/SurgeSynthesizer.cpp"}
        if set(changed) != allowed:
            raise Refuse(f"the tap commit touches {changed}, expected exactly {sorted(allowed)}")
        header_sha = sha256_file(os.path.join(engine, header_rel))
        want_header = run([sys.executable, generator, "--print-header-sha256"]).strip()
        if header_sha != want_header:
            raise Refuse(f"header {header_rel} sha256 {header_sha} != generator {want_header}")
        diff = subprocess.run(["git", "-C", engine, "diff", "--no-color", "--no-ext-diff",
                               PIN, "HEAD"], capture_output=True, check=True).stdout
        patch_sha = hashlib.sha256(diff).hexdigest()

        # ---- submodules at the manifest pins (the drift gate cannot run on the
        # tap branch: it requires HEAD == pin, which the recipe checked before
        # patching; this is the same pin set, re-derived from the live tree)
        subm_sha, subm_live = submodules_sha256(engine)
        want_subm = hashlib.sha256(json.dumps(MANIFEST["submodules"],
                                              sort_keys=True).encode()).hexdigest()
        if subm_sha != want_subm:
            bad = [(a["path"], a["commit"], b["commit"])
                   for a, b in zip(MANIFEST["submodules"], subm_live) if a != b]
            raise Refuse(f"submodule drift against oracle/manifest.json: {bad}")

        # ---- the built module and the engine's own version string
        so = [f for f in os.listdir(so_dir) if f.startswith("surgepy") and f.endswith(".so")] \
            if os.path.isdir(so_dir) else []
        if len(so) != 1:
            raise Refuse(f"expected exactly one surgepy .so in {so_dir}, found {so}")
        so_path = os.path.join(so_dir, so[0])
        version, so_name, sample_rate, block_size = engine_version(so_dir, args.python)
        want_prefix = f"1.4.{cfg['branch']}."
        if not version.startswith(want_prefix):
            raise Refuse(f"engine reports {version!r}, expected prefix {want_prefix!r}")
        if not head.startswith(version.rsplit(".", 1)[-1]):
            raise Refuse(f"engine version {version!r} names a commit that is not HEAD {head}")
        if sample_rate != 48000 or block_size != 32:
            raise Refuse(f"engine runtime is {sample_rate} Hz / block {block_size}, "
                         "pinned 48000 / 32")

        cache = open(os.path.join(build_dir, "CMakeCache.txt"), encoding="utf-8",
                     errors="replace").read()

        def cache_val(key):
            m = re.search(rf"^{re.escape(key)}:(.*?)=(.*)$", cache, re.M)
            return m.group(2) if m else None

        plat = f"{platform.system()}-{platform.machine()}".lower()
        bi = {
            "kind": cfg["buildinfo_kind"],
            "engine_commit": PIN,
            "platform": plat,
            "effect_tap": {
                "schema": cfg["record_schema"],
                "tap_branch": cfg["branch"],
                "tap_commit": head,
                "parent_commit": parent,
                "commits_on_top_of_pin": 1,
                "tree_clean": True,
                "patch_sha256": patch_sha,
                "patch_files": changed,
                "generator": os.path.relpath(generator, REPO),
                "generator_sha256": sha256_file(generator),
                "header_rel": header_rel,
                "header_sha256": header_sha,
                "submodules_sha256": subm_sha,
                "submodules": subm_live,
                "surgepy_module": so_name,
                "surgepy_sha256": sha256_file(so_path),
                "surgepy_bytes": os.path.getsize(so_path),
                "version_string": version,
                "build_dir_rel": build_dir_rel,
                "tap_env_var": cfg["tap_env_var"],
                "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "build_type": cache_val("CMAKE_BUILD_TYPE"),
                "cmake_generator": cache_val("CMAKE_GENERATOR"),
                "engine_sample_rate": sample_rate,
                "engine_block_size": block_size,
                "note": args.note,
            },
            "license_route": "DR-0022: ONLY an original generator script (Apache-2.0, this "
                             "repository) is committed; it writes an original tap header and "
                             "inserts original call lines located by short functional anchors "
                             "into the external GPL-3.0-or-later engine checkout. Built into "
                             "the engine they become part of that work, which Apache-2.0 "
                             "permits. No Surge source, patch text or binary is committed.",
        }
        path = os.path.join(engine, "BUILDINFO.json")
        if args.check:
            got = json.load(open(path))
            if got.get("effect_tap") != bi["effect_tap"] or got.get("engine_commit") != PIN:
                raise Refuse(f"{path} does not match the live tree and build")
            print(f"OK: {path} matches the live tree, build and engine version")
            return 0
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bi, f, indent=2, sort_keys=True)
            f.write("\n")
        print(f"wrote {path}: {version} patch={patch_sha[:12]} so={bi['effect_tap']['surgepy_sha256'][:12]}")
        return 0
    except Refuse as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
