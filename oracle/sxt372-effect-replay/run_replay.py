#!/usr/bin/env python3
"""Leg R (DR-0023). Use the external replay build and the pinned oracle runtime.

Run --pilot for dexie's native gate, then run without --pilot for all rows.
Only hashes and results leave private scratch. Exit 2 on a refused gate.
"""
import argparse
import importlib
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
capture = importlib.import_module("oracle.sxt372-effect-tap.capture_effect_tap")
identity = importlib.import_module("oracle.sxt372-effect-tap.build_identity")
streams = importlib.import_module("oracle.sxt372-effect-replay.streams")
aud = capture.aud
oc = capture.oc
Refused = streams.ReplayRefused
SETTLES = streams.SETTLES
VARIANT = "sxt372-effect-replay"
REFUSALS = (capture.Refuse, aud.AuditRefused, ValueError, OSError, ImportError, subprocess.CalledProcessError)
NOTES = "seq-notes-coverage-v1"
PILOT_ROW = ("dexie", NOTES)
CROSS_SLOT_ROW = ("metallic", NOTES)
REQUIRED_CONTROLS = {
    PILOT_ROW: ("one sample", "one block", "truncated tail", "parameter word"),
    CROSS_SLOT_ROW: ("slot 4 into 0",),
}
# Reverb 2's audit chain descriptions do not include slot numbers. Keep the
# required instances available even when their fixture sidecars are missing.
REVERB2_SLOTS = {"moire1": 7, "mystical": 7, "tacobell": 6}


def selected_rows(pilot):
    """Declare the leg R inventory before reading any fixture bytes."""
    rows = []
    for runner in sorted(capture.RUNNERS):
        spec = aud.RUNNERS[runner]
        for carrier in spec["carriers"]:
            key = (carrier["slug"], carrier["seq"])
            if not pilot or key == PILOT_ROW:
                path = REPO / spec["report"] / "fixtures" / f"{key[0]}__{key[1]}.json"
                rows.append((runner, carrier, path))
    return rows


def expected_instances(runner, carrier):
    slots = ([REVERB2_SLOTS[carrier["slug"]]] if runner == "run_reverb2_model.py" else None)
    return aud.expected_tap_instances(runner, carrier, {"reverb2_slots": slots})


def grade_model(record):
    """Qualify C against the independently inferred controlled boundary."""
    declared = record["boundary"]["preroll_blocks"]
    measured = record["model_comparison"]
    declared_metrics = measured["legs"][str(declared)]["metrics"]
    verdict = declared_metrics["verdict_class"]
    reasons = []
    if verdict != "PASS":
        reasons.append(f"model comparator at the declared {declared}-block candidate returned {verdict}")
    if measured["model_output_preroll_sensitive"]:
        control = aud._wrong_boundary_control(declared, measured)
        control["declared_boundary_verdict"] = verdict
        if control["status"] != "PASS":
            reasons.append("NC-C non-discriminating: wrong-boundary comparator did not FAIL")
        elif verdict != "PASS":
            control.update(status="NO_VERDICT", reason=reasons[0])
        record["nc_c"] = control
    else:
        record["nc_c"] = {"status": "NOT_RUN", "reason": "model WAV hashes identical across candidates"}

    prefix = record["native_prefix"]
    if prefix["status"] != "PASS":
        reasons.append(prefix["reason"])
    record["status"] = "NO_VERDICT" if reasons else "PASS"
    if reasons:
        record["open_reason"] = ". ".join(reasons)
    baseline = record["baseline"]
    if (prefix["status"] == "PASS" and baseline.get("committed_verdict_class") == "PASS"
            and verdict != "PASS"):
        record["route_to_12"] = {"old": baseline["committed_metrics"], "new": declared_metrics}


def build_pair(vanilla):
    env = dict(aud.host_environment(), python=platform.python_version(), numpy=np.__version__)
    aud.check_runtime(env, "leg R")
    if (platform.system(), platform.machine(), sys.byteorder) != ("Linux", "x86_64", "little"):
        raise Refused("wire format and runtime require the manifest linux-x86_64 platform")
    engine = Path(oc.engine_dir()).resolve()
    cfg = json.loads((Path(__file__).with_name("build.json")).read_text())
    if Path(oc.build_dir()).resolve() != engine / cfg["build_dir_rel"]:
        raise Refused("select the DR-0023 replay build with ORACLE_BUILD_DIR_REL")
    if identity.main(["--variant", VARIANT, "--engine-dir", str(engine),
                      "--python", sys.executable, "--check"]):
        raise Refused("replay BUILDINFO failed live source/module/runtime check")
    info = json.loads((engine / "BUILDINFO.json").read_text())["effect_replay"]
    nested = identity.MANIFEST["nested_submodules_observed"]
    for sub in nested:
        root = engine / sub["path"]
        if not (root / ".git").exists() or identity.git(root, "rev-parse", "HEAD") != sub["commit"]:
            raise Refused(f"missing or drifted nested submodule {sub['path']}")
    info["nested_submodules"] = nested
    vdir = Path(capture.vanilla_dir(vanilla)).resolve()
    modules = list((vdir / "build-py311/src/surge-python").glob("surgepy*.so"))
    if len(modules) != 1:
        raise Refused("expected one verified vanilla module")
    oc.apply_engine_env()
    module = oc.import_surgepy()
    if (module.getVersion() != info["version_string"] or
            oc.binding_provenance(module)["module_sha256"] != info["surgepy_sha256"]):
        raise Refused("A0 loaded a different replay module")
    return module, info, vdir, capture.sha256_file(modules[0]), env


class Experiment:
    def __init__(self, row, record, builds, scratch):
        self.runner, self.carrier, self.sidecar, path = row
        self.module, self.info, self.vdir, self.vanilla_sha, _ = builds
        self.scratch = scratch
        self.record = record
        self.instances = aud.expected_tap_instances(self.runner, self.carrier, self.sidecar)
        self.seq = aud.check_fixture_sequence(self.sidecar, self.carrier["seq"])
        counts = aud.expected_tap_blocks(self.sidecar)
        self.audio = counts["audio_blocks"]
        self.total = self.audio + counts["tail_blocks"]
        if aud.engine_settle_blocks(self.sidecar["render"]) != SETTLES[-1]:
            raise Refused("sidecar fixture settle differs from the registered schedule")
        self.preset = self.sidecar["preset"]
        self.native = {}
        record.update(sidecar=aud.rel(path), sidecar_sha256=capture.sha256_file(path),
                      sequence_sha256=self.seq["sha256"], preset_blob=self.preset["census_blob_sha1"],
                      windows=counts, a0={}, neutrality={}, native={}, equivalence={},
                      matched={})

    def render(self, settle, directory="", vanilla=False):
        env = dict(os.environ)
        if vanilla:
            env.update(ORACLE_SURGE_DIR=str(self.vdir), ORACLE_BUILD_DIR_REL="build-py311")
        result = capture.run_render(self.preset["path"], self.seq["id"], settle, str(directory),
                                    self.preset["census_blob_sha1"], env)
        capture.verify_render_identity(result, self.info, self.vanilla_sha if vanilla else None)
        if (result["sequence_sha256"] != self.seq["sha256"] or
                result["frames"] != self.total * aud.BLOCK or result["pre_blocks"] != settle):
            raise Refused("render differs from fixture identity, frames or pre-roll")
        return result

    def observed(self, settle, slot=None, drive=None):
        with tempfile.TemporaryDirectory(dir=self.scratch) as directory:
            if slot is not None:
                (Path(directory) / f"drive-{slot}.bin").write_bytes(drive)
            result = self.render(settle, directory)
            types = {i["slot"]: result["effect_type_ids"][i["effect_type"]] for i in self.instances}
            traces = streams.read_traces(directory, types, settle + self.total, slot)
        return result, traces

    def acquire(self):
        import render_fx_fixtures as rfx
        sequence = rfx.rf.load_sequence(self.seq["id"])[0]
        for n in SETTLES:
            native, traces = self.observed(n)
            self.native[n] = traces
            self.record["native"][n] = {slot: trace.summary(n, self.audio)
                                        for slot, trace in traces.items()}
            wet = aud.live_bus(self.module, os.path.join(oc.engine_dir(), self.preset["path"]),
                               sequence, aud.settle_s_for(n))
            self.record["a0"][n] = {"wet_sha256": wet.hashes, "tap_on": native["wet_sha256"]}
            if not wet.repeatable or wet.sha != native["wet_sha256"]:
                raise Refused(f"settle {n}: fresh fixture A0 differs from native capture")

        n = SETTLES[-1]
        neutral = self.record["neutrality"]
        neutral["tap_on"] = self.record["a0"][n]["tap_on"]
        neutral["tap_off"] = self.render(n)["wet_sha256"]
        neutral["patched_off"] = self.render(n)["wet_sha256"]
        unpatched = self.render(n, vanilla=True)
        neutral["unpatched"] = unpatched["wet_sha256"]
        self.record["vanilla_version"] = unpatched["engine_version"]
        self.record["preset_sha256"] = unpatched["preset_sha256"]
        self.record["fixture_wet_sha256"] = aud.reference_buffer_sha(self.runner, self.sidecar)
        if len(set(neutral.values())) != 1:
            raise Refused("tap-on/off or patched-off/unpatched wet output differs")

    def own_input_gate(self):
        for n, traces in self.native.items():
            for slot, native in traces.items():
                drive = streams.make_drive(native, n)
                _, replay = self.observed(n, slot, drive.tobytes())
                self.record["equivalence"].setdefault(n, {})[slot] = replay[slot].summary(n, self.audio)
                streams.compare_drive(native, replay[slot], native.blocks["input"], own=True)

    def failure_controls(self):
        n = SETTLES[-1]
        traces = self.native[n]
        slot = next(iter(traces))
        native = traces[slot]
        drive = streams.make_drive(native, n)

        def must_refuse(name, candidate, expected):
            try:
                _, replay = self.observed(n, slot, candidate)
                streams.compare_drive(native, replay[slot], native.blocks["input"], own=True)
            except (capture.Refuse, Refused) as exc:
                if expected not in str(exc):
                    raise Refused(f"{name} failed for another reason: {exc}") from exc
                self.record["controls"][name] = {"status": "PASS", "refusal": expected}
                return
            raise Refused(f"negative control {name} was accepted")

        row = (self.carrier["slug"], self.carrier["seq"])
        if row == PILOT_ROW:
            perturbed = drive.copy()
            first_sample = np.frombuffer(perturbed["input"][n].tobytes(), dtype="u1").copy()
            first_sample[0] ^= 1
            perturbed["input"][n] = first_sample.tobytes()
            must_refuse("one sample", perturbed.tobytes(), "observed stereo input differs")
            shifted = drive.copy()
            shifted["input"] = np.roll(drive["input"], 1)
            must_refuse("one block", shifted.tobytes(), "observed stereo input differs")
            must_refuse("truncated tail", drive.tobytes()[:-1], "truncated stereo input")
            changed = drive.copy()
            changed["context"][n, 4] ^= 1
            must_refuse("parameter word", changed.tobytes(), "native controls differ")
        if row == CROSS_SLOT_ROW:
            other = next(s for s in traces if s != slot)
            must_refuse(f"slot {other} into {slot}", streams.make_drive(traces[other], n).tobytes(),
                        "drive block, instance or native controls differ")

    def matched(self):
        candidates = {}
        for instance in self.instances:
            slot = instance["slot"]
            donors = self.record["matched"][slot] = {}
            for source in SETTLES:
                donor = self.native[source][slot].blocks["input"][source:]
                windows = {}
                for n in SETTLES:
                    target = self.native[n][slot]
                    drive = streams.make_drive(target, n, donor)
                    _, replay = self.observed(n, slot, drive.tobytes())
                    streams.compare_drive(target, replay[slot], drive["input"], own=False)
                    windows[n] = replay[slot].summary(n, self.audio)
                decision = streams.infer_donor(windows)
                candidates[f"slot {slot} donor {source}"] = decision
                donors[source] = {"targets": windows, "boundary": decision}
        self.record["boundary"] = streams.consensus(candidates)
        self.record["native_prefix"] = streams.check_native_prefix(self.record["native"],
                                                                  self.record["matched"])
        self.record["coverage"] = "run"
        self.record["status"] = "NO_VERDICT"

    def compare_model(self):
        if self.record["boundary"]["preroll_blocks"] is None:
            return
        # The only C entry point is after independent inference.
        measured = aud.offline_c(self.runner, self.carrier, str(self.scratch))
        self.record["model_comparison"] = measured
        self.record["baseline"] = aud.baseline_check(self.runner, self.carrier, measured)
        grade_model(self.record)


def execute(rows, record, vanilla, scratch, pilot):
    cases = record["rows"]
    required = {PILOT_ROW: REQUIRED_CONTROLS[PILOT_ROW]} if pilot else REQUIRED_CONTROLS
    fixtures = []
    missing_controls = set(required)
    for runner, carrier, path in rows:
        key = (carrier["slug"], carrier["seq"])
        missing_controls.discard(key)
        controls = {name: {"status": "NOT_RUN", "reason": "native gate pending"}
                    for name in required.get(key, ())}
        instances = expected_instances(runner, carrier)
        cases.append({"carrier": carrier["slug"], "sequence": carrier["seq"], "leaf": carrier["leaf"],
                      "instances": instances, "controls": controls,
                      "coverage": "NOT_RUN", "status": "NOT_RUN", "native_gate": "NOT_RUN",
                      "boundary": streams.boundary("native gate pending"),
                      "nc_c": {"status": "NOT_RUN", "reason": "no qualified replay boundary"}})
        try:
            sidecar = json.loads(path.read_text())
            if not isinstance(sidecar, dict):
                raise Refused("expected a sidecar object")
            if aud.expected_tap_instances(runner, carrier, sidecar) != instances:
                raise Refused("sidecar instances differ from required inventory")
        except REFUSALS as exc:
            reason = f"fixture {aud.rel(path)}: {exc.strerror if isinstance(exc, OSError) else exc}"
            cases[-1].update(native_gate="BLOCKED", coverage="BLOCKED", status="BLOCKED",
                             open_reason=reason)
            for name in controls:
                controls[name]["reason"] = reason
        else:
            fixtures.append((runner, carrier, sidecar, path))

    current = None
    stage = "fixture inventory"
    try:
        if missing_controls:
            raise Refused(f"required failure-control rows absent: {sorted(missing_controls)}")
        blocked = [case["open_reason"] for case in cases if case["status"] == "BLOCKED"]
        if blocked:
            raise Refused(". ".join(blocked))
        stage = "build identity"
        builds = build_pair(vanilla)
        record.update(build=builds[1], vanilla_module_sha256=builds[3], environment=builds[4])
        experiments = []
        for row, current in zip(fixtures, cases):
            print(f"native gate: {current['carrier']} {current['sequence']}", flush=True)
            stage = "fixture identity"
            exp = Experiment(row, current, builds, scratch)
            stage = "A0 and neutrality"
            exp.acquire()
            stage = "own-input equivalence"
            exp.own_input_gate()
            stage = "failure controls"
            exp.failure_controls()
            key = (current["carrier"], current["sequence"])
            for name in required.get(key, ()):
                if current["controls"].get(name, {}).get("status") != "PASS":
                    raise Refused(f"required negative control {name} did not demonstrate refusal")
            current["native_gate"] = "PASS"
            current["boundary"] = streams.boundary("matched comparison pending")
            experiments.append(exp)
    except REFUSALS as exc:
        reason = f"{stage}: {exc}"
        record["stop"] = reason
        if current is not None:
            current.update(native_gate="BLOCKED", coverage="BLOCKED", status="BLOCKED")
        for case in cases:
            case["boundary"] = streams.boundary(f"stopped before matched comparison: {reason}")
        print(reason, file=sys.stderr)
        return 2
    if pilot:
        return 0

    # Once the native gate has passed, a refusal in a matched drive or a
    # comparator is local to its row. Finish every independent comparison.
    rc = 0
    for exp in experiments:
        row = exp.record
        print(f"matched: {row['carrier']} {row['sequence']}", flush=True)
        try:
            exp.matched()
        except REFUSALS as exc:
            row.update(coverage="BLOCKED", status="BLOCKED",
                       boundary=streams.boundary(f"matched drive refused: {exc}"))
            rc = 2
    for exp in experiments:
        row = exp.record
        if row["boundary"]["preroll_blocks"] is None:
            continue
        print(f"NC-C: {row['carrier']} {row['sequence']}", flush=True)
        try:
            exp.compare_model()
        except REFUSALS as exc:
            row.update(status="BLOCKED", nc_c={"status": "BLOCKED", "reason": str(exc)})
            rc = 2
    return rc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vanilla-dir", help="verified unpatched checkout or prebuilt")
    parser.add_argument("--out", type=Path, required=True, help="new summary JSON path")
    parser.add_argument("--scratch", type=Path, required=True, help="private directory outside git")
    parser.add_argument("--pilot", action="store_true", help="dexie gates only")
    args = parser.parse_args()
    if args.scratch.resolve().is_relative_to(REPO):
        parser.error("raw scratch must be outside the repo")
    if args.out.exists():
        parser.error("choose a new output path")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.scratch.mkdir(parents=True, exist_ok=True)
    rows = selected_rows(args.pilot)
    record = {"leg": "R", "schema": "sxt372-controlled-replay-v1", "pilot": args.pilot,
              "engine_pin": aud.ENGINE_PIN, "rows": []}
    files = [Path(__file__), Path(__file__).with_name("apply_tap_patch.py"),
             Path(streams.__file__), Path(capture.__file__), Path(aud.__file__),
             REPO / "tools/render_reverb2_fixtures.py",
             REPO / "oracle/manifest.json", REPO / "decision-records/0023-controlled-effect-replay.md"]
    record["sources_sha256"] = {aud.rel(path): capture.sha256_file(path) for path in files}
    os.environ.pop(capture.TAP_ENV, None)
    with tempfile.TemporaryDirectory(dir=args.scratch) as scratch:
        # The engine resolves its documents directory through the XDG config
        # file. Keep user settings and writes private to this experiment.
        documents = Path(scratch, "documents")
        documents.mkdir()
        Path(scratch, "user-dirs.dirs").write_text(f'XDG_DOCUMENTS_DIR="{documents}"\n')
        os.environ["XDG_CONFIG_HOME"] = scratch
        rc = execute(rows, record, args.vanilla_dir, Path(scratch), args.pilot)
    with args.out.open("x") as out:
        json.dump(record, out, indent=2)
        out.write("\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
