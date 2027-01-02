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
  NO_VERDICT  wrong case set, invalid hashes, or a bus that does not repeat;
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
from collections import Counter
import glob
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
from _census_blob_common import census_blob  # noqa: E402
from compare_fx_reference import read_wav_stereo_f32  # noqa: E402
from model.integration import render_fixtures as integration  # noqa: E402
from refusal import Refuse  # noqa: E402

DARWIN_MODULE = "surgepy.cpython-311-darwin.so"
REPEATS = 3
EXPECTED_BY_SOURCE = {"sxt-012": 40, "sxt-023": 6, "sxt-025": 4}
DELAY_WET = {"sxt-023/metallic__seq-notes-coverage-v1/wet",
             "sxt-023/dexie__seq-notes-coverage-v1/wet"}
DEFAULT_CONTRACT = "not given on the command line (clang default)"


def load_json(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as f:
        return json.load(f)


def valid_sha256(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def expected_cases():
    """Define the graded inputs independently of the repeatability report and sidecars."""
    pilot = load_json("fixtures/manifest.json")
    expected = {}

    def add(source, slug, preset, blob, seq, directory, digest):
        for bus in ("wet", "dry"):
            expected[f"{source}/{slug}__{seq}/{bus}"] = {
                "bus": bus, "kind": "mono" if source == "sxt-012" else "stereo",
                "preset": preset, "blob": blob, "sequence": f"{directory}/{seq}.json",
                "sequence_sha256": digest}

    for slug in ("behemoth", "sub4"):
        preset = pilot["presets"][slug]
        for seq, digest in pilot["sequence_library"].items():
            add("sxt-012", slug, preset["path"], preset["census_blob_sha1"],
                seq, "fixtures/sequences", digest)
    for slug, preset in rfx.PRESETS.items():
        for seq in rfx.SEQUENCES:
            add("sxt-023", slug, preset, census_blob(preset), seq,
                "fixtures/sequences", pilot["sequence_library"][seq])
    blob = census_blob(integration.REL_PATH)
    for seq in integration.SEQUENCES:
        digest = oc.sha256_file(os.path.join(integration.SEQ_DIR, seq + ".json"))
        add("sxt-025", integration.SLUG, integration.REL_PATH, blob, seq,
            os.path.relpath(integration.SEQ_DIR, REPO), digest)
    counts = Counter(i.split("/")[0] for i in expected)
    if counts != EXPECTED_BY_SOURCE or not DELAY_WET <= expected.keys():
        raise Refuse("fixture plans no longer describe the 50 buses of record")
    return expected


def recorded_hash(case_id, hashes):
    if not isinstance(hashes, list) or not hashes or row_status(hashes[0], hashes) != "PASS":
        raise Refuse(f"{case_id}: missing or invalid determinism hashes")
    return hashes[0]


def collect_cases():
    """(graded cases, not-graded list) from the committed records."""
    graded, skipped = [], []
    engine = load_json("fixtures/manifest.json")["engine"]
    rep = load_json("reports/sxt-012/repeatability.json")
    if rep["engine"] != engine:
        raise Refuse("sxt-012 repeatability record is not from the recorded darwin build")
    for fx in rep["fixtures"]:
        for bus in ("wet", "dry"):
            case = {"id": f"sxt-012/{fx['fixture_id']}/{bus}", "kind": "mono", "bus": bus,
                    "preset": "resources/data/patches_factory/" + rf.PILOT_PRESETS[fx["preset"]],
                    "blob": fx["preset_census_blob_sha1"],
                    "sequence": f"fixtures/sequences/{fx['sequence']}.json",
                    "sequence_sha256": fx["sequence_sha256"]}
            if fx[bus]["bit_identical"] is True:
                case["recorded"] = recorded_hash(case["id"], fx[bus]["sha256"])
                graded.append(case)
            else:
                skipped.append({"id": case["id"], "status": "NOT_RUN",
                                "reason": "the recorded build did not repeat this render"})
    for pat in ("reports/sxt-023/fixtures/*.json", "reports/sxt-025/fixtures/*.json"):
        for path in sorted(glob.glob(os.path.join(REPO, pat))):
            sc = load_json(os.path.relpath(path, REPO))
            if sc["engine"] != engine:
                raise Refuse(f"{path}: not rendered by the recorded darwin build")
            if sc["determinism_gate"]["bit_identical"] is not True:
                raise Refuse(f"{path}: no determinism record")
            seq = sc["sequence"]
            if sc["fixture_id"] != f"{sc['preset']['slug']}__{seq['id']}":
                raise Refuse(f"{path}: fixture ID disagrees with preset or sequence")
            for bus in ("wet", "dry"):
                case_id = f"{sc['issue'].lower()}/{sc['fixture_id']}/{bus}"
                hashes = sc["determinism_gate"][f"{bus}_sha256_all"]
                recorded = recorded_hash(case_id, hashes)
                wav = sc[bus]["wav"]
                if (oc.sha256_file(os.path.join(REPO, wav)) != sc[bus]["sha256"]
                        or rfx.sha256_buf(read_f32_wav(wav)) != recorded):
                    raise Refuse(f"{case_id}: committed WAV disagrees with the sidecar")
                graded.append({
                    "id": case_id,
                    "kind": "stereo", "bus": bus, "preset": sc["preset"]["path"],
                    "blob": sc["preset"]["census_blob_sha1"],
                    "sequence": seq.get("path", f"fixtures/sequences/{seq['id']}.json"),
                    "sequence_sha256": seq["sha256"],
                    "recorded": recorded, "wav": wav})
    return graded, skipped


def read_f32_wav(rel):
    buf, sr = read_wav_stereo_f32(os.path.join(REPO, rel))
    if sr != rf.SR or not buf.size or not np.isfinite(buf).all():
        raise Refuse(f"{rel}: wrong rate, empty or non-finite reference audio")
    return buf


def run_case(case, module_sha256):
    surgepy = rf.import_surgepy()
    worker_sha256 = oc.binding_provenance(surgepy)["module_sha256"]
    if not valid_sha256(worker_sha256) or worker_sha256 != module_sha256:
        raise Refuse(f"{case['id']}: worker module sha256 differs from the parent")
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
        else:
            buf, _, _info = rfx.render_bus_stereo(surgepy, preset, seq, fx_off, repeats=1)
        if not buf.size or not np.isfinite(buf).all():
            raise Refuse(f"{case['id']}: empty or non-finite render")
        if not buf.any():
            raise Refuse(f"{case['id']}: silent render on a non-silent fixture")
        hashes.append(rfx.sha256_buf(buf))
    out = {"id": case["id"], "recorded_sha256": case["recorded"], "rendered_sha256": hashes,
           "surgepy_module_sha256": worker_sha256,
           "repeatable_here": len(set(hashes)) == 1,
           "status": row_status(case["recorded"], hashes)}
    if out["status"] == "FAIL" and case["kind"] == "stereo":
        ref = read_f32_wav(case["wav"]).astype(np.float64)
        if buf.shape != ref.shape:
            raise Refuse(f"{case['id']}: stereo render shape differs from the reference")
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


def fp_contract(flags):
    """Read the last explicit setting from the realised DelayEffect arguments."""
    if not isinstance(flags, list) or not flags:
        return None
    mode = DEFAULT_CONTRACT
    for arg in flags:
        if not isinstance(arg, str) or arg.split() != [arg] or arg.startswith("UNKNOWN"):
            return None
        if arg.startswith("-ffp-contract="):
            mode = arg.partition("=")[2]
            if mode not in ("off", "on", "fast", "fast-honor-pragmas"):
                return None
        elif arg in ("-Ofast", "-ffast-math", "-fno-fast-math") or arg.startswith("-ffp-model="):
            # These compound options also control contraction. Do not infer
            # the compiler's effective setting from conflicting switches.
            return None
    return mode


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
        "fp_contract": fp_contract(fp) or "UNKNOWN",
        "clang": _run([cxx, "--version"]).splitlines()[0],
        "xcode": " ".join(_run(["xcodebuild", "-version"]).split("\n")),
        "os": " ".join(x for x in (platform.system(), platform.release(), platform.machine(),
                                   "macOS " + platform.mac_ver()[0]) if x),
        "cmake": _run(["cmake", "--version"]).splitlines()[0],
        "python": platform.python_version(), "numpy": np.__version__,
        "recorded_environment": man["environment"],
    }


def submodule_heads():
    """Checked-out commits, including the five nested pins in the manifest."""
    out = {}
    status = _run(["git", "-C", oc.engine_dir(), "submodule", "status", "--recursive"])
    for line in status.splitlines():
        m = re.match(r"([-+U ]?)([0-9a-f]{40}) (\S+)", line)
        if m:
            # "-" prints the pin even when the checkout is absent.
            out[m.group(3)] = ("UNKNOWN (not initialised or unmerged)"
                               if m.group(1) in ("-", "U") else m.group(2))
    return out


def identity_problems(identity, manifest):
    """Required identity items that are missing or differ from the pins."""
    def missing(v):
        return not isinstance(v, str) or not v.strip() or v.strip().startswith("UNKNOWN")

    bad = [f"{k}: missing" for k in ("engine_commit", "clang", "python", "numpy", "os", "cmake")
           if missing(identity.get(k))]
    commit = identity.get("engine_commit")
    if not missing(commit) and commit != manifest["engine"]["commit"]:
        bad.append(f"engine_commit: {commit} is not the pin")
    if identity.get("engine_tree_clean") is not True:
        bad.append("engine_tree_clean: not established")
    if identity.get("surgepy_module") != DARWIN_MODULE:
        bad.append(f"surgepy_module: {identity.get('surgepy_module')} is not {DARWIN_MODULE}")
    if not valid_sha256(identity.get("surgepy_module_sha256")):
        bad.append("surgepy_module_sha256: missing or malformed")
    engine = load_json("fixtures/manifest.json")["engine"]
    if engine["engine_commit"] != manifest["engine"]["commit"]:
        bad.append("fixtures/manifest.json: engine commit differs from oracle pin")
    if identity.get("engine_version_string") != engine["engine_version_string"]:
        bad.append(f"engine_version_string: expected {engine['engine_version_string']}")
    mode = fp_contract(identity.get("delay_effect_tu_flags"))
    if not mode or mode != identity.get("fp_contract"):
        bad.append("fp_contract: missing, ambiguous or inconsistent with delay_effect_tu_flags")
    subs = identity.get("submodules")
    if not isinstance(subs, dict) or not subs:
        bad.append("submodules: missing")
    else:
        pins = manifest["submodules"] + manifest["nested_submodules_observed"]
        bad += [f"submodules: {m['path']} is {subs.get(m['path'], 'missing')}, not the pin"
                for m in pins if subs.get(m["path"]) != m["commit"]]
    return bad


def case_problems(cases):
    """Check the committed cases against the fixture plans before rendering."""
    expected = expected_cases()
    bad = []
    for c in cases:
        binding = expected.pop(c["id"], None)
        if binding is None:
            bad.append(f"{c['id']}: unexpected or duplicate case")
        else:
            bad += [f"{c['id']}: wrong {key}" for key, value in binding.items()
                    if c.get(key) != value]
    bad += [f"{i}: missing committed case" for i in sorted(expected)]
    return bad


def result_problems(cases, results):
    """Each committed case needs exactly one result against the same reference."""
    want = {c["id"]: c["recorded"] for c in cases}
    got = {r["id"]: r.get("recorded_sha256") for r in results}
    bad = []
    if len(got) != len(results):
        bad.append("duplicate result rows")
    bad += [f"{i}: not rendered" for i in sorted(want.keys() - got.keys())]
    bad += [f"{i}: not an expected case" for i in sorted(got.keys() - want.keys())]
    bad += [f"{i}: recorded sha256 is not the committed one"
            for i in sorted(want.keys() & got.keys()) if want[i] != got[i]]
    return bad


def row_status(recorded, hashes):
    if (not valid_sha256(recorded) or not isinstance(hashes, list) or len(hashes) < REPEATS
            or not all(valid_sha256(h) for h in hashes) or len(set(hashes)) != 1):
        return "NO_VERDICT"
    return "PASS" if hashes[0] == recorded else "FAIL"


def result_status(row):
    return row_status(row.get("recorded_sha256"), row.get("rendered_sha256"))


def grade(identity, cases, results, manifest):
    """(verdict, reasons). Row statuses are re-derived from the hashes."""
    bad = identity_problems(identity, manifest)
    if any(r.get("surgepy_module_sha256") != identity.get("surgepy_module_sha256")
           for r in results):
        bad.append("worker module sha256 missing or different from the parent's")
    if bad:
        return "BLOCKED", bad
    bad = case_problems(cases)
    if bad:
        return "NO_VERDICT", bad
    if not results:
        return "NOT_RUN", ["no graded bus was rendered"]
    bad = result_problems(cases, results)
    rows = {r["id"]: result_status(r) for r in results}
    bad += [f"{i}: invalid hashes or not repeatable here"
            for i, st in rows.items() if st == "NO_VERDICT"]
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
    if (fp_contract(identity.get("delay_effect_tu_flags")) != "off"
            or identity.get("fp_contract") != "off"):
        bad.append("the failure control needs a build with -ffp-contract=off")
    moved = {r["id"] for r in results if result_status(r) == "FAIL"}
    if DELAY_WET - moved:
        bad.append(f"the control does not move every Delay wet bus: {sorted(DELAY_WET - moved)}")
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
            # json.load accepts NaN and infinities, including overflowed exponents.
            json.dumps(old, allow_nan=False)
            if not isinstance(old, dict):
                raise Refuse("expected a requalification record")
            identity, results = old["build"], old["results"]
            if (not isinstance(identity, dict) or not isinstance(results, list)
                    or any(not isinstance(r, dict) or not isinstance(r.get("id"), str)
                           for r in results)):
                raise Refuse("expected a build object and a list of identified result rows")
        else:
            identity, results = build_identity(), []
            # Nothing is rendered for a build that could not qualify anyway.
            if not identity_problems(identity, manifest) and not case_problems(cases):
                with multiprocessing.get_context("spawn").Pool(args.jobs) as pool:
                    jobs = [(case, identity["surgepy_module_sha256"]) for case in cases]
                    results = pool.starmap(run_case, jobs, chunksize=1)
        verdict, reasons = grade(identity, cases, results, manifest)
    except (Refuse, ValueError, OSError, KeyError, oc.OracleBindingError) as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 2
    unmet = expectation_problems(args.expect, verdict, identity, results)
    by = {}
    for r in results:
        k = by.setdefault(r["id"].split("/")[0], {"graded": 0, "bit_identical": 0})
        k["graded"] += 1
        k["bit_identical"] += result_status(r) == "PASS"
    summary = {"verdict": verdict, "verdict_reasons": reasons, "expected": args.expect,
               "expectation_unmet": unmet, "by_source": by}
    if args.regrade:
        summary["regraded_record"] = os.path.relpath(os.path.abspath(args.regrade), REPO)
        rec = {"schema_version": 1, "kind": "regrade of a committed requalification record "
               "(no engine was run)", **summary}
    else:
        rec = {"schema_version": 3, "kind": "oracle host requalification (reference-vs-reference)",
               "claim_scope": "hash equality with the committed renders of the recorded arm64 macOS "
                              "build, for the listed cases only; not the recorded binary, no "
                              "model-fidelity, support or quality claim",
               **summary, "repeats": REPEATS, "build": identity, "results": results,
               "not_graded": skipped}
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(rec, f, indent=2, sort_keys=True, allow_nan=False)
            f.write("\n")
    print(json.dumps({**summary, "verdict_reasons": reasons[:5],
                      "not_graded": len(skipped)}, indent=2, allow_nan=False))
    return 1 if unmet else 0


if __name__ == "__main__":
    sys.exit(main())
