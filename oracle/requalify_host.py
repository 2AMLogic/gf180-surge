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

Hash agreement alone does not qualify a build. The identity items required by
reports/sxt-023/reference-contract.md section 3 (engine commit, clean tree,
submodule pins, module sha256, compiler, realised FP flags) and the complete
case set are checked first.

Verdicts:
  PASS  identity complete and pinned, every expected bus rendered, repeatable
        and bit-identical to the recorded one;
  FAIL  as above, but at least one repeatable bus differs (quantified);
  BLOCKED  an identity item is missing or is not the pin;
  NO_VERDICT  the case set is not the expected one, or a bus does not repeat;
  NOT_RUN  no graded bus was rendered.
PASS qualifies this build for these cases only. It does not make the build
the recorded binary, and it says nothing about model fidelity.

Failure control: run the same tool on a build of the same pin configured with
-ffp-contract=off (see --expect FAIL). If that build passes, this check
cannot tell floating-point semantics apart and its PASS is worthless. The
control holds only for a FAIL verdict on a build whose realised flags say
"off" and whose Delay wet buses all differ; any other failure is not it.

--regrade RECORD re-derives the verdict of a committed record with the
current rules. It needs no engine and renders nothing.

The engine (GPL-3.0-or-later) is imported from an external build only.

Usage: ORACLE_SURGE_DIR=<checkout> [ORACLE_BUILD_DIR_REL=build-py311] \\
         <cpython 3.11> oracle/requalify_host.py --out OUT.json [--jobs 4]
       python oracle/requalify_host.py --regrade RECORD.json [--expect FAIL]
Exit 0 = the run establishes --expect (default PASS), 1 = it does not,
2 = refusal.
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
# Graded buses per source. A missing sidecar must not shrink the check.
EXPECTED_BY_SOURCE = {"sxt-012": 40, "sxt-023": 6, "sxt-025": 4}
DELAY_PREFIXES = ("sxt-023/metallic__", "sxt-023/dexie__")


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
           "status": row_status(case["recorded"], hashes)}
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
                                   "--untracked-files=no", "--ignore-submodules=none"]) == "",
        "submodules": submodule_heads(),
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


def submodule_heads():
    """{path: checked-out commit} of the engine's top-level submodules."""
    out = {}
    for line in _run(["git", "-C", oc.engine_dir(), "submodule", "status"]).splitlines():
        m = re.match(r"([-+U ]?)([0-9a-f]{40}) (\S+)", line)
        if m:       # "-" = not initialised: git prints the pin, not a checkout
            out[m.group(3)] = "UNKNOWN (not initialised)" if m.group(1) == "-" else m.group(2)
    return out


def identity_problems(identity, manifest):
    """Required identity items that are missing or differ from the pins."""
    def missing(v):
        return not v or (isinstance(v, str) and v.startswith("UNKNOWN"))

    bad = [f"{k}: missing" for k in ("engine_commit", "surgepy_module_sha256", "clang", "python",
                                     "numpy", "os", "cmake", "delay_effect_tu_flags",
                                     "fp_contract") if missing(identity.get(k))]
    commit = identity.get("engine_commit")
    if not missing(commit) and commit != manifest["engine"]["commit"]:
        bad.append(f"engine_commit: {commit} is not the pin")
    if identity.get("engine_tree_clean") is not True:
        bad.append("engine_tree_clean: not established")
    if identity.get("surgepy_module") != DARWIN_MODULE:
        bad.append(f"surgepy_module: {identity.get('surgepy_module')} is not {DARWIN_MODULE}")
    subs = identity.get("submodules")
    if not subs:
        bad.append("submodules: missing")
    else:
        bad += [f"submodules: {m['path']} is {subs.get(m['path'], 'missing')}, not the pin"
                for m in manifest["submodules"] if subs.get(m["path"]) != m["commit"]]
    return bad


def case_problems(cases, results):
    """Differences between the expected case set and what was rendered."""
    count = dict.fromkeys(EXPECTED_BY_SOURCE, 0)
    for c in cases:
        k = c["id"].split("/")[0]
        count[k] = count.get(k, 0) + 1
    bad = [] if count == EXPECTED_BY_SOURCE else [
        f"committed cases {count} are not the expected {EXPECTED_BY_SOURCE}"]
    want = {c["id"]: c["recorded"] for c in cases}
    got = {r["id"]: r["recorded_sha256"] for r in results}
    if len(got) != len(results):
        bad.append("duplicate result rows")
    bad += [f"{i}: not rendered" for i in sorted(want.keys() - got.keys())]
    bad += [f"{i}: not an expected case" for i in sorted(got.keys() - want.keys())]
    bad += [f"{i}: recorded sha256 is not the committed one"
            for i in sorted(want.keys() & got.keys()) if want[i] != got[i]]
    return bad


def row_status(recorded, hashes):
    if len(hashes) < REPEATS or len(set(hashes)) != 1:
        return "NO_VERDICT"
    return "PASS" if hashes[0] == recorded else "FAIL"


def grade(identity, cases, results, manifest):
    """(verdict, reasons). Row statuses are re-derived from the hashes."""
    bad = identity_problems(identity, manifest)
    if bad:
        return "BLOCKED", bad
    if not results:
        return "NOT_RUN", ["no graded bus was rendered"]
    bad = case_problems(cases, results)
    rows = {r["id"]: row_status(r["recorded_sha256"], r["rendered_sha256"]) for r in results}
    bad += [f"{i}: not repeatable here" for i, st in rows.items() if st == "NO_VERDICT"]
    if bad:
        return "NO_VERDICT", bad
    differ = [f"{i}: differs from the record" for i, st in rows.items() if st == "FAIL"]
    return ("FAIL" if differ else "PASS"), differ


def expectation_problems(expect, verdict, identity, results):
    """Why this run does not establish what --expect asks for."""
    if verdict != expect:
        return [f"verdict {verdict}, expected {expect}"]
    if expect == "PASS":
        return []
    bad = []
    if identity.get("fp_contract") != "off":
        bad.append("the failure control needs a build with -ffp-contract=off")
    delay = [r for r in results if r["id"].startswith(DELAY_PREFIXES) and r["id"].endswith("/wet")]
    same = [r["id"] for r in delay
            if row_status(r["recorded_sha256"], r["rendered_sha256"]) != "FAIL"]
    if not delay or same:
        bad.append(f"the control does not move every Delay wet bus: {same or 'none graded'}")
    return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", help="required unless --regrade")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--expect", choices=("PASS", "FAIL"), default="PASS",
                    help="FAIL for the -ffp-contract=off failure control")
    ap.add_argument("--regrade", metavar="RECORD",
                    help="re-derive the verdict of a committed record; no engine, no renders")
    args = ap.parse_args()
    if not args.out and not args.regrade:
        ap.error("--out is required")
    manifest = load_json("oracle/manifest.json")
    try:
        cases, skipped = collect_cases()
        if args.regrade:
            with open(args.regrade, encoding="utf-8") as f:
                old = json.load(f)
            identity, results = old["build"], old["results"]
        else:
            identity, results = build_identity(), []
            # Nothing is rendered for a build that could not qualify anyway.
            if not identity_problems(identity, manifest) and not [
                    p for p in case_problems(cases, []) if p.startswith("committed cases")]:
                with multiprocessing.get_context("spawn").Pool(args.jobs) as pool:
                    results = pool.map(run_case, cases, chunksize=1)
    except Refuse as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 2
    verdict, reasons = grade(identity, cases, results, manifest)
    unmet = expectation_problems(args.expect, verdict, identity, results)
    by = {}
    for r in results:
        k = by.setdefault(r["id"].split("/")[0], {"graded": 0, "bit_identical": 0})
        k["graded"] += 1
        k["bit_identical"] += row_status(r["recorded_sha256"], r["rendered_sha256"]) == "PASS"
    summary = {"verdict": verdict, "verdict_reasons": reasons, "expected": args.expect,
               "expectation_unmet": unmet, "by_source": by}
    if args.regrade:
        summary["regraded_record"] = os.path.relpath(os.path.abspath(args.regrade), REPO)
        rec = {"schema_version": 1, "kind": "regrade of a committed requalification record "
               "(no engine was run)", **summary}
    else:
        rec = {"schema_version": 2, "kind": "oracle host requalification (reference-vs-reference)",
               "claim_scope": "hash equality with the committed renders of the recorded arm64 macOS "
                              "build, for the listed cases only; not the recorded binary, no "
                              "model-fidelity, support or quality claim",
               **summary, "repeats": REPEATS, "build": identity, "results": results,
               "not_graded": skipped}
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(rec, f, indent=2, sort_keys=True)
            f.write("\n")
    print(json.dumps({**summary, "verdict_reasons": reasons[:5],
                      "not_graded": len(skipped)}, indent=2))
    return 1 if unmet else 0


if __name__ == "__main__":
    sys.exit(main())
