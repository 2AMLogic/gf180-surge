#!/usr/bin/env python3
"""Write the BUILDINFO.json of a built SXT-372 effect-tap oracle (#372/#444).

    python3 oracle/sxt372-effect-tap/build_identity.py --engine-dir DIR
        --python PY [--build-dir-rel REL] [--note TEXT]

Called by oracle/build_tap_oracle.sh after the surgepy target built and
smoke-imported. Everything is derived from the patched checkout, the
committed generator and oracle/manifest.json at run time; nothing is typed
in. It refuses (exit 2, writes nothing) unless the checkout is one clean
commit on the pin, on the variant's branch, with the exact edits and header
produced by the committed generator. Each manifest submodule must be
initialized at its pinned HEAD. The written record is the `effect_tap` identity that
tools/audit_effect_settle_boundaries.py (`oracle_identity`, `tap_availability`)
re-derives live before any observation is accepted.

Standard library only. The record identifies one build; it is not a
cross-host reproducibility claim and establishes no fidelity, preset-support
or licence conclusion.
"""

import argparse
import hashlib
import importlib
import json
import os
import platform
import re
import subprocess
import sys
import datetime
import tempfile
from pathlib import Path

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
        raise Refuse(f"{' '.join(map(str, cmd[:3]))}... failed: {r.stderr.strip()[-300:]}")
    return r.stdout


def git(engine, *args):
    return run(["git", "-C", engine, *args]).strip()


def source_identity(engine, variant=VARIANT):
    """Reproduce the generator's edits from the pinned blobs. Both the writer
    and the live audit use this evidence, independently of BUILDINFO."""
    gen = importlib.import_module(f"oracle.{variant}.apply_tap_patch")
    head = git(engine, "rev-parse", "HEAD")
    parent = git(engine, "rev-parse", "HEAD^")
    branch = git(engine, "branch", "--show-current")
    count = git(engine, "rev-list", "--count", f"{PIN}..HEAD")
    if parent != PIN or count != "1" or branch != gen.BRANCH:
        raise Refuse(f"expected {gen.BRANCH} with one commit on the pin; "
                     f"branch={branch}, parent={parent}, {count} commits on top of the pin")
    if git(engine, "status", "--porcelain", "--untracked-files=no", "--ignore-submodules=none"):
        raise Refuse("engine tree has modified tracked files")
    changed = sorted(git(engine, "diff", "--name-only", PIN, "HEAD").splitlines())
    if changed != sorted([gen.HEADER_REL, *gen.EDITED_FILES]):
        raise Refuse(f"unexpected tap patch files: {changed}")

    def blob(rev, rel):
        return subprocess.run(["git", "-C", engine, "show", f"{rev}:{rel}"],
                              capture_output=True, check=True).stdout

    with tempfile.TemporaryDirectory(prefix="sxt372-verify-") as scratch:
        for rel in gen.EDITED_FILES:
            path = Path(scratch, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob(PIN, rel))
        gen.apply_edits(scratch)
        Path(scratch, gen.HEADER_REL).write_bytes(gen.HEADER.encode())
        for rel in changed:
            if not git(engine, "ls-tree", "HEAD", "--", rel).startswith("100644 blob ") or (
                Path(scratch, rel).read_bytes() != blob("HEAD", rel)
            ):
                raise Refuse(f"{rel} differs from the patch generated on the pin")

    live = []
    for sub in MANIFEST["submodules"]:
        path = Path(engine, sub["path"]).resolve()
        if not (path / ".git").exists() or Path(git(path, "rev-parse", "--show-toplevel")).resolve() != path:
            raise Refuse(f"submodule {sub['path']} is not initialized")
        commit = git(path, "rev-parse", "HEAD")
        if commit != sub["commit"]:
            raise Refuse(f"submodule {sub['path']} is at {commit}, expected {sub['commit']}")
        live.append({"path": sub["path"], "commit": commit})
    diff = subprocess.run(["git", "-C", engine, "diff", "--no-color", "--no-ext-diff",
                           PIN, "HEAD"], capture_output=True, check=True).stdout
    return {
        "tap_branch": branch, "tap_commit": head, "parent_commit": parent,
        "commits_on_top_of_pin": int(count), "tree_clean": True,
        "patch_sha256": hashlib.sha256(diff).hexdigest(), "patch_files": changed,
        "generator": os.path.relpath(gen.__file__, REPO),
        "generator_sha256": sha256_file(gen.__file__),
        "header_rel": gen.HEADER_REL,
        "header_sha256": hashlib.sha256(gen.HEADER.encode()).hexdigest(),
        "submodules": live,
        "submodules_sha256": hashlib.sha256(json.dumps(live, sort_keys=True).encode()).hexdigest(),
    }


def check_build_metadata(tap):
    """Required BUILDINFO build fields; shared by this writer and the live
    audit gate, so neither accepts a record the other refuses."""
    compiler = tap.get("compiler")
    if not isinstance(compiler, str) or not compiler.strip():
        raise Refuse("BUILDINFO effect_tap records no compiler")
    pin = MANIFEST["prebuilt"]["linux-x86_64"]
    got = (tap.get("python_version"), tap.get("numpy_version"))
    if got != (pin["python"]["version"], pin["numpy"]):
        raise Refuse(f"runtime is CPython {got[0]} / NumPy {got[1]}, "
                     "not the oracle/manifest.json pin")
    rate = (tap.get("engine_sample_rate"), tap.get("engine_block_size"))
    if rate != (48000, 32):
        raise Refuse(f"engine runtime is {rate[0]} Hz / block {rate[1]}, "
                     "pinned 48000 / 32")


def engine_version(so_dir, python_bin):
    env = dict(os.environ)
    env["PYTHONPATH"] = so_dir + ":" + env.get("PYTHONPATH", "")
    out = run([python_bin, "-c",
               "import json, os, surgepy; s = surgepy.createSurge(48000); "
               "s.allNotesOff(); import platform, numpy; "
               "print('SXT372_ID=' + json.dumps([surgepy.getVersion(), "
               "os.path.realpath(surgepy.__file__), s.getSampleRate(), s.getBlockSize(), "
               "platform.python_version(), numpy.__version__]))"], env=env)
    records = [line.removeprefix("SXT372_ID=") for line in out.splitlines()
               if line.startswith("SXT372_ID=")]
    if len(records) != 1:
        raise Refuse("engine probe did not return exactly one identity")
    return json.loads(records[0])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--variant", choices=(VARIANT, "sxt372-effect-replay"), default=VARIANT)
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
        cfg = json.load(open(os.path.join(REPO, "oracle", args.variant, "build.json")))
        build_dir_rel = args.build_dir_rel or cfg["build_dir_rel"]
        build_dir = os.path.join(engine, build_dir_rel)
        so_dir = os.path.join(build_dir, "src", "surge-python")

        source = source_identity(engine, args.variant)
        head = source["tap_commit"]

        # ---- the built module and the engine's own version string
        so = [f for f in os.listdir(so_dir) if f.startswith("surgepy") and f.endswith(".so")] \
            if os.path.isdir(so_dir) else []
        if len(so) != 1:
            raise Refuse(f"expected exactly one surgepy .so in {so_dir}, found {so}")
        so_path = os.path.join(so_dir, so[0])
        version, loaded_path, sample_rate, block_size, py_version, np_version = \
            engine_version(so_dir, args.python)
        if loaded_path != os.path.realpath(so_path):
            raise Refuse(f"engine probe loaded {loaded_path}, expected {so_path}")
        want_prefix = f"1.4.{cfg['branch']}."
        if not version.startswith(want_prefix):
            raise Refuse(f"engine reports {version!r}, expected prefix {want_prefix!r}")
        short = version.rsplit(".", 1)[-1]
        if len(short) < 7 or not head.startswith(short):
            raise Refuse(f"engine version {version!r} names a commit that is not HEAD {head}")
        cache = open(os.path.join(build_dir, "CMakeCache.txt"), encoding="utf-8",
                     errors="replace").read()

        def cache_val(key):
            m = re.search(rf"^{re.escape(key)}:(.*?)=(.*)$", cache, re.M)
            return m.group(2) if m else None

        cxx = cache_val("CMAKE_CXX_COMPILER")
        if not cxx:
            raise Refuse("CMakeCache.txt names no CMAKE_CXX_COMPILER")
        compiler = (run([cxx, "--version"]).strip().splitlines() or [""])[0]
        if not compiler:
            raise Refuse(f"{cxx} --version reported nothing")

        plat = f"{platform.system()}-{platform.machine()}".lower()
        key = cfg["buildinfo_kind"].replace("-", "_")
        bi = {
            "kind": cfg["buildinfo_kind"],
            "engine_commit": PIN,
            "platform": plat,
            key: {
                "schema": cfg["record_schema"],
                **source,
                "surgepy_module": so[0],
                "surgepy_sha256": sha256_file(so_path),
                "surgepy_bytes": os.path.getsize(so_path),
                "version_string": version,
                "build_dir_rel": build_dir_rel,
                "tap_env_var": cfg["tap_env_var"],
                "build_type": cache_val("CMAKE_BUILD_TYPE"),
                "cmake_generator": cache_val("CMAKE_GENERATOR"),
                "compiler": compiler,
                "python_version": py_version,
                "numpy_version": np_version,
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
        if key == "effect_replay":
            bi[key]["observer_generator_sha256"] = sha256_file(os.path.join(VDIR, "apply_tap_patch.py"))
            bi["license_route"] = "DR-0023: original replay generator, external GPL engine build."
        check_build_metadata(bi[key])
        path = os.path.join(engine, "BUILDINFO.json")
        if args.check:
            got = json.load(open(path))
            recorded = got[key]
            datetime.datetime.strptime(recorded.pop("built"), "%Y-%m-%dT%H:%M:%SZ")
            if not args.note:
                bi[key]["note"] = recorded.get("note")
            if got != bi:
                raise Refuse(f"{path} does not match the live tree and build")
            print(f"OK: {path} matches the live tree, build and engine version")
            return 0
        bi[key]["built"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bi, f, indent=2, sort_keys=True)
            f.write("\n")
        print(f"wrote {path}: {version} patch={source['patch_sha256'][:12]} so={bi[key]['surgepy_sha256'][:12]}")
        return 0
    except (Refuse, OSError, KeyError, ValueError, TypeError, subprocess.CalledProcessError) as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
