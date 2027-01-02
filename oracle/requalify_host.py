#!/usr/bin/env python3
"""Requalify a rebuilt pinned oracle against the committed renders of record.

`oracle/manifest.json` records one build environment (OS, Xcode, Apple clang).
A later host has the same engine pin but another compiler and libc++, so its
identity is NOT the recorded one. This tool measures whether that matters: it
re-renders every committed fixture that (1) the recorded arm64 macOS build
produced and (2) has a committed 3x bit-identical determinism record, and
compares hashes. Nothing is aligned, normalized or given a tolerance: a bus
either hashes the same or it does not.

Case sources (all committed, all rendered by surgepy.cpython-311-darwin.so):
  sxt-012  reports/sxt-012/repeatability.json   raw float mono, 20 fixtures
  sxt-023  reports/sxt-023/fixtures/*.json      raw float stereo (Delay, EQ)
  sxt-025  reports/sxt-025/fixtures/*.json      raw float stereo (Reverb 1)
Fixtures the record itself calls non-repeatable (koala2) cannot identify an
engine and are listed as NOT_RUN.

Verdicts:
  PASS  every graded bus is bit-identical to the recorded one;
  FAIL  at least one differs (each difference is quantified);
  NOT_RUN  no graded bus was rendered.
PASS qualifies this build for these cases only. It does not make the build
the recorded binary, and it says nothing about model fidelity.

Failure control: run the same tool on a build of the same pin configured with
-ffp-contract=off (see --expect FAIL). If that build passes, this check
cannot tell floating-point semantics apart and its PASS is worthless.

The engine (GPL-3.0-or-later) is imported from an external build only.

Usage: ORACLE_SURGE_DIR=<checkout> [ORACLE_BUILD_DIR_REL=build-py311] \\
         <cpython 3.11> oracle/requalify_host.py --out OUT.json [--jobs 4]
Exit 0 = verdict equals --expect (default PASS), 1 = it does not, 2 = refusal.
"""

import argparse
import glob
import hashlib
import json
import multiprocessing
import os
import platform
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in ("", "fixtures", "tools", "oracle"):
    sys.path.insert(0, os.path.join(REPO, p))

import oracle_common as oc  # noqa: E402

# The harness modules re-exec under the manifest's Homebrew path at import.
# The interpreter here is the caller's explicit choice and is recorded below;
# a wrong ABI still refuses inside oc.import_surgepy().
oc.reexec_under_pinned_python = lambda _root: None

import numpy as np  # noqa: E402
import render_fixture as rf  # noqa: E402
import render_fx_fixtures as rfx  # noqa: E402
from refusal import Refuse  # noqa: E402

DARWIN_MODULE = "surgepy.cpython-311-darwin.so"
REPEATS = 3


def load_json(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as f:
        return json.load(f)


def sha256_bytes(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def collect_cases():
    """(graded cases, not-graded list) from the committed records."""
    graded, skipped = [], []
    rep = load_json("reports/sxt-012/repeatability.json")
    if rep["engine"]["surgepy_module"] != DARWIN_MODULE:
        raise Refuse("sxt-012 repeatability record is not from the recorded darwin build")
    for fx in rep["fixtures"]:
        for bus in ("wet", "dry"):
            case = {"id": f"sxt-012/{fx['fixture_id']}/{bus}", "kind": "mono", "bus": bus,
                    "preset": "resources/data/patches_factory/" + rf.PILOT_PRESETS[fx["preset"]],
                    "blob": fx["preset_census_blob_sha1"],
                    "sequence": f"fixtures/sequences/{fx['sequence']}.json",
                    "sequence_sha256": fx["sequence_sha256"],
                    "recorded": fx[bus]["sha256"][0]}
            if fx[bus]["bit_identical"]:
                graded.append(case)
            else:
                skipped.append({"id": case["id"], "status": "NOT_RUN",
                                "reason": "the recorded build did not repeat this render"})
    for pat in ("reports/sxt-023/fixtures/*.json", "reports/sxt-025/fixtures/*.json"):
        for path in sorted(glob.glob(os.path.join(REPO, pat))):
            sc = load_json(os.path.relpath(path, REPO))
            if sc["engine"]["surgepy_module"] != DARWIN_MODULE:
                raise Refuse(f"{path}: not rendered by the recorded darwin build")
            if not sc["determinism_gate"]["bit_identical"]:
                raise Refuse(f"{path}: no determinism record")
            seq = sc["sequence"]
            for bus in ("wet", "dry"):
                graded.append({
                    "id": f"{sc['issue'].lower()}/{sc['fixture_id']}/{bus}",
                    "kind": "stereo", "bus": bus, "preset": sc["preset"]["path"],
                    "blob": sc["preset"]["census_blob_sha1"],
                    "sequence": seq.get("path", f"fixtures/sequences/{seq['id']}.json"),
                    "sequence_sha256": seq["sha256"],
                    "recorded": sc["determinism_gate"][f"{bus}_sha256_all"][0],
                    "wav": sc[bus]["wav"], "wav_sha256": sc[bus]["sha256"]})
    return graded, skipped


def read_f32_wav(rel):
    with open(os.path.join(REPO, rel), "rb") as f:
        raw = f.read()
    i = raw.index(b"data") + 8
    return np.frombuffer(raw[i:], dtype="<f4").reshape(-1, 2).T


def run_case(case):
    surgepy = rf.import_surgepy()
    preset = os.path.join(oc.engine_dir(), case["preset"])
    if oc.git_blob_sha1(preset) != case["blob"]:
        raise Refuse(f"{case['id']}: preset blob differs from the record")
    seq, _path, seq_sha = rf.load_sequence(os.path.join(REPO, case["sequence"]))
    if seq_sha != case["sequence_sha256"]:
        raise Refuse(f"{case['id']}: sequence sha256 differs from the record")
    fx_off = case["bus"] == "dry"
    hashes, buf = [], None
    for _ in range(REPEATS):
        if case["kind"] == "mono":
            buf, _info = rf.render_bus(surgepy, preset, seq, fx_off=fx_off)
            hashes.append(sha256_bytes(buf))
        else:
            buf, h, _info = rfx.render_bus_stereo(surgepy, preset, seq, fx_off, repeats=1)
            hashes.append(h[0])
    out = {"id": case["id"], "recorded_sha256": case["recorded"], "rendered_sha256": hashes,
           "repeatable_here": len(set(hashes)) == 1,
           "status": "PASS" if set(hashes) == {case["recorded"]} else "FAIL"}
    if out["status"] == "FAIL" and case["kind"] == "stereo":
        ref = read_f32_wav(case["wav"]).astype(np.float64)
        d = np.asarray(buf, dtype=np.float64) - ref
        rms = float(np.sqrt(np.mean(d ** 2)))
        ref_rms = float(np.sqrt(np.mean(ref ** 2)))
        out["difference"] = {
            "max_abs": float(np.abs(d).max()), "rms": rms,
            "rms_rel_db": 20 * float(np.log10(rms / ref_rms)) if rms and ref_rms else None,
            "fraction_samples_differing": float(np.mean(d != 0))}
    return out


def _run(argv):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, check=True)
        return r.stdout.strip()
    except (OSError, subprocess.CalledProcessError) as e:
        return f"UNKNOWN ({type(e).__name__})"


def build_identity():
    """What the contract asks for: module digest and the realised FP flags."""
    surgepy = rf.import_surgepy()
    prov = oc.binding_provenance(surgepy)
    cache = {}
    with open(os.path.join(oc.build_dir(), "CMakeCache.txt"), encoding="utf-8") as f:
        for line in f:
            m = re.match(r"(CMAKE_BUILD_TYPE|CMAKE_CXX_FLAGS(?:_RELEASE)?|CMAKE_C_FLAGS(?:_RELEASE)?|"
                         r"CMAKE_OSX_(?:DEPLOYMENT_TARGET|SYSROOT|ARCHITECTURES)|CMAKE_CXX_COMPILER)"
                         r":\w+=(.*)", line)
            if m:
                cache[m.group(1)] = m.group(2).strip()
    cxx = cache.get("CMAKE_CXX_COMPILER") or "c++"
    # Realised flags of one engine translation unit, from the generated build.
    tu_flags = None
    ninja = os.path.join(oc.build_dir(), "build.ninja")
    if os.path.exists(ninja):
        with open(ninja, encoding="utf-8") as f:
            m = re.search(r"^build [^\n]*DelayEffect[^\n]*\n(?:  [^\n]*\n)*?  FLAGS = ([^\n]*)",
                          f.read(), re.M)
            tu_flags = m.group(1).strip() if m else None
    # Everything except include paths, defines and warnings. With no explicit
    # -ffp-contract, clang's own default (on, for C++) is in force.
    fp = re.sub(r"(?:^|\s)-(?:I|D|W|isystem\s+|isysroot\s+)\S+", "", tu_flags or "").split()
    man = load_json("oracle/manifest.json")
    return {
        "engine_commit": _run(["git", "-C", oc.engine_dir(), "rev-parse", "HEAD"]),
        "engine_tree_clean": _run(["git", "-C", oc.engine_dir(), "status", "--porcelain",
                                   "--untracked-files=no"]) == "",
        "engine_version_string": surgepy.getVersion(),
        "surgepy_module": os.path.basename(prov["module_path"]),
        "surgepy_module_sha256": prov["module_sha256"],
        "cmake_cache": cache,
        "delay_effect_tu_flags": fp or None,
        "fp_contract": next((t.split("=")[1] for t in reversed(fp) if t.startswith("-ffp-contract=")),
                            "not given on the command line (clang default)") if fp else "UNKNOWN",
        "clang": _run([cxx, "--version"]).splitlines()[0],
        "xcode": " ".join(_run(["xcodebuild", "-version"]).split("\n")),
        "os": " ".join(x for x in (platform.system(), platform.release(), platform.machine(),
                                   "macOS " + platform.mac_ver()[0]) if x),
        "cmake": _run(["cmake", "--version"]).splitlines()[0],
        "python": platform.python_version(), "numpy": np.__version__,
        "recorded_environment": man["environment"],
    }


def verdict_of(results):
    if not results:
        return "NOT_RUN"
    return "PASS" if all(r["status"] == "PASS" for r in results) else "FAIL"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--expect", choices=("PASS", "FAIL"), default="PASS",
                    help="FAIL for the -ffp-contract=off failure control")
    args = ap.parse_args()
    try:
        cases, skipped = collect_cases()
        identity = build_identity()
        with multiprocessing.get_context("spawn").Pool(args.jobs) as pool:
            results = pool.map(run_case, cases, chunksize=1)
    except Refuse as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 2
    verdict = verdict_of(results)
    by = {}
    for r in results:
        k = by.setdefault(r["id"].split("/")[0], {"graded": 0, "bit_identical": 0})
        k["graded"] += 1
        k["bit_identical"] += r["status"] == "PASS"
    rec = {"schema_version": 1, "kind": "oracle host requalification (reference-vs-reference)",
           "claim_scope": "hash equality with the committed renders of the recorded arm64 macOS "
                          "build, for the listed cases only; not the recorded binary, no "
                          "model-fidelity, support or quality claim",
           "verdict": verdict, "expected": args.expect, "repeats": REPEATS, "by_source": by,
           "build": identity, "results": results, "not_graded": skipped}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2, sort_keys=True)
        f.write("\n")
    print(json.dumps({"verdict": verdict, "expected": args.expect, "by_source": by,
                      "not_graded": len(skipped)}, indent=2))
    return 0 if verdict == args.expect else 1


if __name__ == "__main__":
    sys.exit(main())
