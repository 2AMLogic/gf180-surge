#!/usr/bin/env python3
"""#544/#554 -- T1 physical-flow evidence (items 2/3/4/11), Phases A and B.

PINS: for each synthesized product group, the committed routed stream is
bound by content hash to its DRC, LVS and ERC reports; a recorded tool failure
is never silently dropped; reports carry no absolute host paths; the
supply-spec declares ties[]; and `signoff/block-manifest.json` cites items
2/3/4/11 only once all `product` groups have passing physical-flow evidence
(live negative control included). reverb1_core's place-and-route ran as one
Spot batch fleet job under the batch image's klt (operator ruling on #554,
2026-12-21), and its report is bound to that job and to the committed
netlist; the Phase A group reports retain their measured tool versions.
The open-pin probe records
(`<g>/open_pin_probe.json`) are bound by content hash to the committed routed
stream and carry the pinned tool identity; their input findings are asserted
only on (instance, pin) identity, never on `$N` net names (klt issue #1063).
The LVS request the group flow, the bounded trials and the tie-cell control
hand to `klt lvs` is one definition (`regen.lvs_request`), checked against the
committed `lvs.request.json` artifacts (#911).
The pinned-klt launch -- the `uvx --from <pin> klt` command, the `PDK`
override, the text capture and the working directory -- is likewise one
definition (`regen.klt`) for the group regeneration, the bounded trials and the
connectivity probe (#907): each entry point runs from a scratch tree with
`subprocess.run` stubbed, and its launches and retained records are compared
to the ones stated here and to the committed probe records.
DOES NOT: establish that DRC/LVS/ERC are clean (outcomes are recorded as the
tools reported them), timing, corners, "gf180mcu implementation", or fidelity;
explain why the open pins are open or attribute them to the router.
Coverage (groups with a stream / all product groups) is reported separately.
"""
import ast
import copy
import gzip
import hashlib
import json
import os
import pathlib
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import contextmanager
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = ROOT / "signoff" / "t1-physical"
with patch.object(sys, "path", [str(BASE), *sys.path]):
    import layout_stream

ITEMS = ("2", "3", "4", "11")
# Producer of the retained local group reports and open-pin/geometry probes.
PHASE_A_KLT = "0.8.0"
DENSITY_KLT = "0.10.14"
PHASE_A_EXT = BASE / "baselines" / "ext_mem_instr" / "klt-0.8.0"


def local_producer(group):
    return DENSITY_KLT if group == "ext_mem_instr" else PHASE_A_KLT


# The retained local DRC/LVS reports that predate the flow pin. Any other
# group/check pair (e.g. reverb1_core's first LVS, resumed with --reuse-drc)
# comes from the current pin.
HISTORICAL_CHECKS = {
    ("control_top", "drc.report.json"), ("control_top", "lvs.report.json"),
    ("wavetable_core", "drc.report.json"),
    ("wavetable_core", "lvs.report.json"),
    ("reverb1_core", "drc.report.json"),
}


def check_producer(group, name):
    return PHASE_A_KLT if (group, name) in HISTORICAL_CHECKS else DENSITY_KLT


def place_binding_violations(report, invocation, script):
    """The router report's own place stage must be the archived invocation of
    the archived script, and must report the adopted density."""
    v = []
    stage = [e for e in report["engine_logs"]
             if e["script_name"] == invocation["script_name"]]
    if len(stage) != 1:
        return ["report does not log exactly one place invocation"]
    if stage[0]["invocation_id"] != invocation["invocation_id"]:
        v.append("report place invocation ID differs from the archive")
    if not stage[0]["script_sha256"] == invocation["script_sha256"] == sha(script):
        v.append("report place script hash differs from the archive")
    if report["applied"]["placement_density"] != 0.45:
        v.append("report applied density is not 0.45")
    return v


def sha(b):
    return hashlib.sha256(b).hexdigest()


def product_groups():
    return [g["id"] for g in json.loads(
        (ROOT / "rtl" / "lint_manifest.json").read_text())["groups"]]


def physical_groups():
    """Every group directory with a recorded `exit_status.json`."""
    return sorted(p.parent.name for p in BASE.glob("*/exit_status.json")
                  if p.parent.name != "negative-control")


def routed_groups():
    """Groups whose place-and-route exited 0 and left a stream. A group whose
    place-and-route failed keeps its record (`pnr.failure.txt`, nonzero exit)
    and is not covered."""
    return [g for g in physical_groups()
            if load(g, "exit_status.json")["place-and-route"] == 0]


def read(group, name):
    """Bytes of a committed artifact; large ones are stored as `<name>.gz`."""
    f = BASE / group / name
    if f.exists():
        return f.read_bytes()
    return gzip.decompress((BASE / group / (name + ".gz")).read_bytes())


def load(group, name):
    return json.loads(read(group, name))


def has_report(group, name):
    """True when a group holds a committed `<name>` report; a check that did
    not run leaves no report and a null exit."""
    names = [name, name + ".gz"]
    if name.endswith(".gds"):
        names.append(name + ".ref.json")
    return any((BASE / group / n).exists() for n in names)


def checked_groups(name):
    return [g for g in routed_groups() if has_report(g, name)]


def stream_hash(group, top=None):
    """Offline binding only. The live custody check runs on a broker worker."""
    raw = BASE / group / f"{top or group}.gds"
    return "sha256:" + layout_stream.Layout(ROOT, raw).expected()


def copy_stream_fixture(group, dest):
    """Use committed archives where available. A stored layout's bytes are
    unnecessary for launch tests. Bind a scratch DRC to the fixture instead."""
    raw = BASE / group / f"{group}.gds"
    stream = layout_stream.Layout(ROOT, raw)
    if stream.stored:
        data = b"offline launch fixture"
        (dest / stream.archive.name).write_bytes(gzip.compress(data, mtime=0))
        drc = dest / "drc.report.json.gz"
        if drc.exists():
            report = json.loads(gzip.decompress(drc.read_bytes()))
            report["provenance"]["input"]["content_hash"] = "sha256:" + sha(data)
            drc.write_bytes(gzip.compress(json.dumps(report).encode(), mtime=0))
    else:
        shutil.copy(stream.archive, dest)



def binding_problems(group):
    """Names every report the group holds whose recorded stream hash differs
    from the stream."""
    want = stream_hash(group)
    problems = []
    if has_report(group, "drc.report.json"):
        drc = load(group, "drc.report.json")
        if drc["provenance"]["input"]["content_hash"] != want:
            problems.append("drc")
    if has_report(group, "lvs.report.json"):
        lvs = load(group, "lvs.report.json")
        if "sha256:" + lvs["environment"]["layout_sha256"] != want:
            problems.append("lvs")
    if has_report(group, "erc.report.json"):
        erc = load(group, "erc.report.json")
        if erc["provenance"]["input"]["content_hash"] != want:
            problems.append("erc")
    return problems


def citation_ok(manifest, covered, all_groups):
    """Items 2/3/4/11 may be cited only when every product group is covered
    with passing evidence."""
    cited = [i for i in ITEMS if i in manifest.get("evidence", {})]
    if not cited:
        return True
    return set(covered) >= set(all_groups)


class T1Physical(unittest.TestCase):
    def test_four_groups_have_recorded_outcomes(self):
        # Phase A: control_top, ext_mem_instr, wavetable_core (local P&R).
        # Phase B (#554): reverb1_core, place-and-routed as one fleet job.
        self.assertEqual(physical_groups(), [
            "control_top", "ext_mem_instr", "reverb1_core", "wavetable_core"])
        for g in physical_groups():
            st = load(g, "exit_status.json")
            self.assertIn("place-and-route", st, g)
            if st["place-and-route"] != 0:
                # a failed P&R is a recorded finding with the tool's own
                # output: never a dropped group, never a stream, never waived;
                # the checks that needed the stream are recorded not-run
                self.assertEqual(
                    {k: st[k] for k in ("drc", "lvs", "erc")},
                    {"drc": None, "lvs": None, "erc": None}, g)
                self.assertTrue(read(g, "pnr.failure.txt").strip(), g)
                self.assertFalse(has_report(g, f"{g}.gds"), g)
                continue
            for k in ("drc", "lvs", "erc"):
                self.assertIn(k, st, g)
                # a check that did not run is recorded null with no report;
                # one that ran keeps its report, whatever it found
                self.assertEqual(st[k] is None, not has_report(g, k + ".report.json"), (g, k))
                if st[k] is not None:
                    self.assertTrue(read(g, k + ".report.json").strip(), (g, k))

    def test_reports_bound_by_hash_to_stream(self):
        for g in routed_groups():
            self.assertEqual(binding_problems(g), [], g)

    def test_streams_come_from_committed_netlists(self):
        for g in routed_groups():
            rep = load(g, "pnr.report.json")
            if g == "ext_mem_instr":
                self.assertEqual(rep["status"], "ok_partial")
                skips = rep["lef_rule_coverage"]["skipped_rules"]
                self.assertCountEqual(
                    [(r["layer"], r["property"], r["code"]) for r in skips],
                    [(f"Via{i}", "LEF58_EOLENCLOSURE", "ODB-0388") for i in range(1, 5)])
            else:
                self.assertEqual(rep["status"], "ok", g)
            self.assertEqual(rep["stage_reached"], "route", g)
            # the routed stream's P&R consumed signoff/t1-item1's netlist bytes
            netlist = (ROOT / "signoff" / "t1-item1" / g / f"{g}_synth.v")
            self.assertEqual(
                rep["provenance"]["input"]["content_hash"],
                "sha256:" + sha(netlist.read_bytes()), g)

    def test_reports_have_no_absolute_host_paths(self):
        for g in physical_groups():
            for p in (BASE / g).glob("*.json*"):
                text = read(g, p.name.removesuffix(".gz")).decode()
                self.assertNotIn("/home/", text, str(p))

    def test_supply_spec_declares_ties(self):
        spec = json.loads((BASE / "erc-supply-spec.json").read_text())
        self.assertTrue(spec["ties"])
        self.assertTrue(all(n["kind"] == "supply" for n in spec["nets"]))
        for g in checked_groups("erc.report.json"):
            erc = load(g, "erc.report.json")
            self.assertEqual(erc["spec"], "signoff/t1-physical/erc-supply-spec.json")

    def test_negative_control_stale_stream_breaks_binding(self):
        g = "wavetable_core"
        want = "sha256:" + sha(read(g, f"{g}.gds") + b"\0")
        self.assertNotEqual(
            load(g, "drc.report.json")["provenance"]["input"]["content_hash"], want)

    def test_negative_control_recorded_failures_are_not_clean(self):
        # The recorded DRC/LVS/ERC outcomes are findings, not waivers: a
        # nonzero tool exit must stay visible in exit_status.json, and a
        # group with one cannot count as passing evidence for the rule.
        records = [*routed_groups(), PHASE_A_EXT]
        failing = [g for g in records if any(
            load(g, "exit_status.json")[k] != 0 for k in ("drc", "lvs", "erc"))]
        self.assertIn(PHASE_A_EXT, failing, "the historical LVS failure must stay visible")
        for g in failing:
            fake = {"evidence": {"3": {"file": "x"}}}
            self.assertFalse(citation_ok(fake, [g], product_groups()))

    def test_manifest_cites_items_only_when_all_groups_covered(self):
        manifest = json.loads(
            (ROOT / "signoff" / "block-manifest.json").read_text())
        covered, allg = routed_groups(), product_groups()
        self.assertLess(len(covered), len(allg))  # Phase B: 4 of 11
        for i in ITEMS:
            self.assertNotIn(i, manifest["evidence"], f"item {i} cited early")
        self.assertTrue(citation_ok(manifest, covered, allg))

    def test_negative_control_early_citation_fails_the_rule(self):
        manifest = {"evidence": {"3": {"file": "x"}}}
        self.assertFalse(
            citation_ok(manifest, physical_groups(), product_groups()))


BATCH_GROUP = "reverb1_core"


def flow_pin():
    return (ROOT / "signoff" / "requirements.txt").read_text().strip().split("==")[1]


def batch_pnr_problems(rep, submit, netlist_sha):
    """Every way a batch place-and-route record falls short of the #554
    ruling's contract (one heavy-profile fleet job, 4 h wall-clock cap, on
    the committed netlist), as strings -- so the live negative controls can
    re-audit a mutated copy with the code the positive test runs."""
    v = []
    if rep.get("status") != "ok" or rep.get("stage_reached") != "route":
        v.append("route did not complete")
    if rep["provenance"]["input"]["content_hash"] != netlist_sha:
        v.append("netlist hash is not the committed netlist")
    if submit.get("status") != "submitted" or not submit.get("launched_at"):
        v.append("submit record is not a launched job")
    env = rep.get("environment") or {}
    if env.get("backend") != "batch":
        v.append("report is not a batch run")
    remote = env.get("remote") or {}
    if remote.get("job_id") != submit.get("job_id"):
        v.append("job id differs from the submit record")
    if remote.get("image_profile") != "heavy":
        v.append("not the heavy image profile")
    if remote.get("state") != "done" or str(remote.get("exit_code")) != "0":
        v.append("job did not finish cleanly")
    if not isinstance(remote.get("elapsed_seconds"), int) \
            or remote["elapsed_seconds"] > 4 * 3600:
        v.append("elapsed not recorded or above the 4 h cap")
    if not isinstance(env.get("threads"), int) or env["threads"] < 1:
        v.append("effective thread count not recorded")
    return v


class T1PhysicalPhaseB(unittest.TestCase):
    """#554 Phase B: reverb1_core, place-and-routed as one fleet job under
    the 2026-12-21 operator ruling, with the subsequent local checks
    recorded under their original producer versions."""

    def test_request_declares_the_ruling(self):
        req = json.loads((BASE / BATCH_GROUP / "request.json").read_text())
        self.assertEqual(req["batch"],
                         {"job_timeout_s": 4 * 3600, "capacity_wait_s": 600})
        self.assertEqual(req["threads"], "max")
        self.assertEqual(req["netlist"],
                         f"../../t1-item1/{BATCH_GROUP}/{BATCH_GROUP}_synth.v")
        # the flow itself is the Phase A flow: same deck, io, power, clock
        base = json.loads((BASE / "wavetable_core" / "request.json").read_text())
        for k in ("schema", "engine", "pdk", "io", "power",
                  "constraints", "seed", "target_stage", "portable_paths"):
            self.assertEqual(req[k], base[k], k)
        self.assertEqual(req["floorplan"]["die_area_um"], [0, 0, 2250, 2250])

    def test_pnr_report_is_bound_to_the_fleet_job_and_netlist(self):
        rep = load(BATCH_GROUP, "pnr.report.json")
        submit = json.loads((BASE / BATCH_GROUP / "batch-submit.json").read_text())
        netlist_sha = "sha256:" + sha(
            (ROOT / "signoff" / "t1-item1" / BATCH_GROUP
             / f"{BATCH_GROUP}_synth.v").read_bytes())
        self.assertEqual(batch_pnr_problems(rep, submit, netlist_sha), [])
        # the report is the runner's own: it names the klt the deployed heavy
        # image ran, which is not the flow pin
        self.assertEqual(rep["environment"]["remote"]["runner_klt_version"],
                         rep["provenance"]["klt_version"])
        self.assertEqual(rep["provenance"]["klt_version"], "0.10.0")
        self.assertEqual(rep["provenance"]["deck"]["content_hash"],
                         load("wavetable_core", "pnr.report.json")
                         ["provenance"]["deck"]["content_hash"])
        self.assertEqual(load(BATCH_GROUP, "exit_status.json")["place-and-route"], 0)

    def test_local_pnr_reports_retain_their_producer(self):
        for g in ("control_top", "ext_mem_instr", "wavetable_core"):
            rep = load(g, "pnr.report.json")
            self.assertEqual(rep["provenance"]["klt_version"], local_producer(g), g)
            self.assertNotEqual(
                (rep.get("environment") or {}).get("backend"), "batch", g)

    def test_local_drc_and_lvs_reports_retain_their_producer(self):
        for name in ("drc.report.json", "lvs.report.json"):
            for group in checked_groups(name):
                self.assertEqual(load(group, name)["provenance"]["klt_version"],
                                 check_producer(group, name), (group, name))

    def test_resumed_first_lvs_is_expected_from_the_flow_pin(self):
        # regen.py reverb1_core --checks-only --reuse-drc: DRC is retained,
        # LVS runs for the first time.
        self.assertEqual(check_producer(BATCH_GROUP, "drc.report.json"),
                         PHASE_A_KLT)
        self.assertEqual(check_producer(BATCH_GROUP, "lvs.report.json"),
                         DENSITY_KLT)

    def test_not_run_checks_cannot_count_as_coverage(self):
        # A check the session could not finish is recorded null with no
        # report; the group then has a stream but is not passing evidence.
        st = load(BATCH_GROUP, "exit_status.json")
        for k in ("drc", "lvs", "erc"):
            self.assertEqual(st[k] is None,
                             not has_report(BATCH_GROUP, k + ".report.json"), k)
        passing = [g for g in routed_groups()
                   if all(load(g, "exit_status.json")[k] == 0
                          for k in ("drc", "lvs", "erc"))]
        if any(st[k] is None for k in ("drc", "lvs", "erc")):
            self.assertNotIn(BATCH_GROUP, passing)
            self.assertIn(BATCH_GROUP, routed_groups())
        self.assertFalse(
            citation_ok({"evidence": {"3": {"file": "x"}}}, passing,
                         product_groups()))

    def test_negative_control_local_shaped_report_fails_the_batch_contract(self):
        # A Phase A shaped (local) report, or any of the ruling's bounds
        # broken, must fail the same audit the positive test runs.
        submit = json.loads((BASE / BATCH_GROUP / "batch-submit.json").read_text())
        netlist_sha = "sha256:" + sha(
            (ROOT / "signoff" / "t1-item1" / BATCH_GROUP
             / f"{BATCH_GROUP}_synth.v").read_bytes())
        good = load(BATCH_GROUP, "pnr.report.json")
        local = copy.deepcopy(good)
        local["environment"] = None
        self.assertIn("report is not a batch run",
                      batch_pnr_problems(local, submit, netlist_sha))
        for mutate, want in (
            (lambda r: r["environment"]["remote"].__setitem__("job_id", "klt-par-0"),
             "job id differs"),
            (lambda r: r["environment"]["remote"].__setitem__(
                "elapsed_seconds", 4 * 3600 + 1), "above the 4 h cap"),
            (lambda r: r["environment"]["remote"].__setitem__("state", "running"),
             "did not finish cleanly"),
            (lambda r: r["environment"].__setitem__("remote", {}),
             "job id differs"),
            (lambda r: r["provenance"]["input"].__setitem__(
                "content_hash", "sha256:" + "0" * 64), "netlist hash"),
            (lambda r: r.__setitem__("stage_reached", "cts"), "did not complete"),
        ):
            bad = copy.deepcopy(good)
            mutate(bad)
            problems = batch_pnr_problems(bad, submit, netlist_sha)
            self.assertTrue(any(want in p for p in problems), (want, problems))
        other = {**submit, "job_id": "klt-par-someone-elses"}
        self.assertTrue(batch_pnr_problems(good, other, netlist_sha))


class T1PhysicalRecovery(unittest.TestCase):
    """Exercise the user-facing regen flags on temporary files with klt stubbed."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        self.d = self.root / "signoff" / "t1-physical" / BATCH_GROUP
        self.d.mkdir(parents=True)
        self.script = self.d.parent / "regen.py"
        shutil.copyfile(BASE / "regen.py", self.script)
        shutil.copyfile(ROOT / "signoff/requirements.txt",
                        self.root / "signoff/requirements.txt")
        self.status = self.d / "exit_status.json"
        self.receipt = self.d / "batch-submit.json"
        self.stage = self.d / ".klt/batch"
        self.manifest = self.stage / ".klt/place-and-route/par-submit.json"

    def invoke(self, *flags, backend=None, group=BATCH_GROUP):
        def unexpected(cmd, **kwargs):
            self.fail(f"unexpected tool call: {cmd}")
        with patch.object(sys, "argv", [str(self.script), group, *flags]), \
                patch("subprocess.run", side_effect=backend or unexpected):
            runpy.run_path(str(self.script), run_name="__main__")

    def test_pack_preserves_partial_and_mixed_records_on_repeat(self):
        for group in (BATCH_GROUP, "wavetable_core"):
            d = self.d.parent / group
            d.mkdir(exist_ok=True)
            status = read(group, "exit_status.json")
            (d / "exit_status.json").write_bytes(status)
            shutil.copy(BASE / group / "drc.report.json.gz", d)
            if group == "wavetable_core":
                (d / "lvs.report.json").write_bytes(read(group, "lvs.report.json"))
            self.invoke("--pack", group=group)
            self.assertEqual((d / "exit_status.json").read_bytes(), status)
            packed = {f.name: f.read_bytes() for f in d.iterdir()}
            if group == "wavetable_core":
                self.assertNotIn("lvs.report.json", packed)
                self.assertEqual(gzip.decompress(packed["lvs.report.json.gz"]),
                                 read(group, "lvs.report.json"))
            self.invoke("--pack", group=group)
            self.assertEqual({f.name: f.read_bytes() for f in d.iterdir()}, packed)
        self.status.write_text('{"place-and-route":42,"drc":null,"lvs":null,"erc":null}')
        prior = self.status.read_bytes()
        self.invoke("--pack")
        self.assertEqual(self.status.read_bytes(), prior)

    def test_resume_packed_record_runs_only_lvs_and_erc(self):
        for name in ("drc.report.json.gz", "exit_status.json"):
            shutil.copy(BASE / BATCH_GROUP / name, self.d)
        copy_stream_fixture(BATCH_GROUP, self.d)
        original = (self.d / "drc.report.json.gz").read_bytes()
        commands = []

        def checks(cmd, **kwargs):
            verb = cmd[4]
            commands.append(verb)
            self.assertTrue((self.d / f"{BATCH_GROUP}.gds").is_file())
            if verb == "lvs":
                return subprocess.CompletedProcess(cmd, 1, '{"status":"mismatch"}', "")
            self.assertEqual(verb, "erc")
            return subprocess.CompletedProcess(cmd, 4, json.dumps({
                "provenance": {"klt_version": "0.9.2"}, "coverage": {}}), "")

        self.invoke("--checks-only", "--reuse-drc", backend=checks)
        self.assertEqual(commands, ["lvs", "erc"])
        self.assertEqual(json.loads(self.status.read_bytes()),
                         {"place-and-route": 0, "drc": 0, "lvs": 1, "erc": 4})
        self.assertFalse((self.d / f"{BATCH_GROUP}.gds").exists())
        self.assertEqual((self.d / "drc.report.json.gz").read_bytes(), original)

    def test_reuse_refuses_foreign_stream_before_any_check_or_status_write(self):
        status = read(BATCH_GROUP, "exit_status.json")
        self.status.write_bytes(status)
        (self.d / f"{BATCH_GROUP}.gds").write_bytes(b"different stream")
        (self.d / "drc.report.json").write_bytes(read(BATCH_GROUP, "drc.report.json"))
        with self.assertRaisesRegex(SystemExit, "different stream"):
            self.invoke("--checks-only", "--reuse-drc")
        self.assertEqual(self.status.read_bytes(), status)

    def stage_input_netlist(self):
        netlist = self.root / "signoff" / "t1-item1" / BATCH_GROUP / f"{BATCH_GROUP}_synth.v"
        netlist.parent.mkdir(parents=True)
        netlist.write_text("module reverb1_core(); endmodule\n")

    def test_failed_submit_propagates_exit_and_preserves_staging(self):
        self.stage_input_netlist()
        with self.assertRaises(SystemExit) as exit_:
            self.invoke("--submit-only", backend=lambda cmd, **kw:
                        subprocess.CompletedProcess(cmd, 42, "", "submit error"))
        self.assertEqual(exit_.exception.code, 42)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.status.exists())
        self.assertTrue((self.stage / "request.json").is_file())
        with self.assertRaisesRegex(SystemExit, "staging or receipt already exists"):
            self.invoke("--submit-only")

    def test_empty_successful_submit_cannot_publish_a_receipt(self):
        self.stage_input_netlist()
        with self.assertRaises(SystemExit) as exit_:
            self.invoke("--submit-only", backend=lambda cmd, **kw:
                        subprocess.CompletedProcess(cmd, 0, "", ""))
        self.assertEqual(exit_.exception.code, 1)
        self.assertFalse(self.receipt.exists())
        self.assertTrue(self.stage.is_dir())

    def test_collection_errors_retain_one_submission_for_reattachment(self):
        self.stage_input_netlist()
        submitted = load(BATCH_GROUP, "batch-submit.json")
        job_id = submitted["job_id"]

        def submit(cmd, **kwargs):
            self.assertIn("--submit-only", cmd)
            self.manifest.parent.mkdir(parents=True)
            self.manifest.write_text(json.dumps({"job_id": job_id,
                                                "request_sha256": submitted["request_sha256"]}))
            return subprocess.CompletedProcess(cmd, 0, json.dumps(submitted), "")

        self.invoke("--submit-only", backend=submit)
        receipt = self.receipt.read_bytes()
        manifest = self.manifest.read_bytes()
        self.assertEqual(json.loads(receipt), submitted)

        def collect(cmd, **kwargs):
            if "--attach" in cmd:
                self.assertEqual(self.root / cmd[-1], self.manifest)
                return subprocess.CompletedProcess(cmd, 42, "", "collect error")
            self.assertEqual(cmd[-2:], ["--job-status", job_id])
            return subprocess.CompletedProcess(cmd, query_rc, json.dumps(state), "")

        for query_rc, state in (
                (42, {}),
                (0, {"job_id": job_id, "state": "running", "terminal": False}),
                (0, {"job_id": "foreign", "state": "failed", "terminal": True}),
                (0, {"job_id": job_id, "state": "done", "terminal": True,
                     "exit_code": "0"}),
                (0, {"job_id": job_id, "state": "failed", "terminal": True,
                     "exit_code": "17"})):
            with self.subTest(state=state):
                with self.assertRaises(SystemExit) as exit_:
                    self.invoke("--attach", backend=collect)
                self.assertEqual(exit_.exception.code, 42)
                self.assertEqual(self.receipt.read_bytes(), receipt)
                self.assertEqual(self.manifest.read_bytes(), manifest)
                self.assertTrue((self.stage / "request.json").is_file())
                confirmed = state.get("job_id") == job_id and state.get("state") == "failed"
                self.assertEqual(self.status.exists(), confirmed)
                failure = self.d / "pnr.failure.txt"
                self.assertEqual(failure.exists(), confirmed)
                if confirmed:
                    self.assertEqual(json.loads(self.status.read_bytes()),
                                     {"place-and-route": 42, "drc": None,
                                      "lvs": None, "erc": None})
                    self.assertIn(json.dumps(state), failure.read_text())

    def test_blocking_batch_keeps_receipt_and_resumes_at_checks(self):
        self.stage_input_netlist()
        submitted = load(BATCH_GROUP, "batch-submit.json")
        observed = []

        def backend(cmd, **kwargs):
            if "--submit-only" in cmd:
                observed.append("submit")
                self.manifest.parent.mkdir(parents=True)
                self.manifest.write_text(json.dumps(submitted))
                return subprocess.CompletedProcess(cmd, 0, json.dumps(submitted), "")
            if "--attach" in cmd:
                observed.append("attach")
                self.assertEqual(json.loads(self.receipt.read_bytes()), submitted)
                for suffix in (".gds", ".v"):
                    (self.manifest.parent / (BATCH_GROUP + suffix)).write_bytes(b"fixture")
                return subprocess.CompletedProcess(cmd, 0,
                        read(BATCH_GROUP, "pnr.report.json").decode(), "")
            self.assertEqual(cmd[4], "drc")
            observed.append("drc")
            raise InterruptedError("fixture interrupted before first check finished")

        with self.assertRaisesRegex(InterruptedError, "before first check"):
            self.invoke(backend=backend)
        self.assertEqual(observed, ["submit", "attach", "drc"])
        self.assertEqual(json.loads(self.receipt.read_bytes()), submitted)
        self.assertEqual(json.loads(self.status.read_bytes()),
                         {"place-and-route": 0, "drc": None, "lvs": None, "erc": None})
        self.assertEqual((self.d / "pnr.report.json").read_bytes(),
                         read(BATCH_GROUP, "pnr.report.json"))


NC = BASE / "negative-control"


def nc_json(name):
    f = NC / name
    if f.exists():
        return json.loads(f.read_bytes())
    return json.loads(gzip.decompress((NC / (name + ".gz")).read_bytes()))


def mutated_netlist():
    m = json.loads((NC / "mutation.json").read_text())
    lines = (ROOT / m["base_netlist"]).read_text().split("\n")
    assert lines[m["line"] - 1] == m["from"], "base netlist drifted"
    lines[m["line"] - 1] = m["to"]
    return "\n".join(lines)


ERC_KLT = "0.9.2"
ERC_METALS = ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5")


def erc_antenna_problems(erc):
    """(#803) every way a committed ERC report's antenna coverage falls
    short, as a list of strings -- so the live negative controls can re-audit
    a mutated copy with the same code the positive tests run. Full coverage
    = a nonzero gate count and exactly one level for each of Metal1..Metal5
    on every gate, each with a table limit, a rule source and a pass or
    violate verdict, with `coverage.checked` reconciling to exactly those
    gate/metal pairs. The gate role `poly` is inapplicable (klt never grades
    stackup[0]) and must stay ungraded. Any skip -- `missing_antenna_pdk`
    (the 0.8.0 shape) or `missing_antenna_limit` (the lowercase-spec shape)
    -- is a problem, never a pass; a `violate` verdict is not."""
    v = []
    gates = erc.get("gates") or []
    if not gates or not erc.get("gate_count"):
        return ["no gates: antenna coverage would pass vacuously"]
    if len(gates) != erc["gate_count"]:
        v.append(f"gates listed {len(gates)} != gate_count {erc['gate_count']}")
    pairs = set()
    ids = [g["gate_id"] for g in gates]
    if len(set(ids)) != len(ids):
        v.append(f"gate ids not unique: {len(ids)} gates, {len(set(ids))} "
                 "distinct (a gate is missing or duplicated)")
    for gate in gates:
        metals = [l for l in gate["levels"] if l["layer"] in ERC_METALS]
        names = [l["layer"] for l in metals]
        for metal in ERC_METALS:
            if names.count(metal) != 1:
                v.append(f"{gate['gate_id']}: {names.count(metal)} levels "
                         f"for {metal}, want exactly one")
        for l in metals:
            pairs.add((gate["gate_id"], l["layer"]))
            if l.get("antenna_ratio_max") is None:
                v.append(f"{gate['gate_id']}/{l['layer']}: no table limit")
            if not l.get("antenna_ratio_source"):
                v.append(f"{gate['gate_id']}/{l['layer']}: no rule source")
            if l.get("verdict") not in ("pass", "violate"):
                v.append(f"{gate['gate_id']}/{l['layer']}: verdict "
                         f"{l.get('verdict')!r} is not a checked verdict")
        poly = [l for l in gate["levels"] if l["layer"] == "poly"]
        if len(poly) != 1:
            v.append(f"{gate['gate_id']}: gate role 'poly' level missing")
        elif poly[0].get("antenna_ratio_max") is not None \
                or poly[0].get("verdict") != "unchecked":
            v.append(f"{gate['gate_id']}: gate role 'poly' must stay ungraded")
    cov = erc.get("coverage", {})
    if not cov.get("checked"):
        v.append("no checked antenna levels")
    checked = []
    for c in cov.get("checked", []):
        cid = c["id"] if isinstance(c, dict) else c
        checked.append(tuple(json.loads(cid.split(":", 1)[1])))
    if len(checked) != len(set(checked)):
        v.append(f"coverage.checked holds duplicate gate/metal records "
                 f"({len(checked)} records, {len(set(checked))} distinct)")
    if len(checked) != len(gates) * len(ERC_METALS):
        v.append(f"coverage.checked holds {len(checked)} records, want "
                 f"exactly {len(gates) * len(ERC_METALS)} (one per "
                 "expected gate/metal pair)")
    checked = set(checked)
    if checked != pairs:
        v.append(f"coverage.checked holds {len(checked)} gate/metal pairs, "
                 f"the gates' levels hold {len(pairs)}")
    for s in cov.get("skipped", []):
        v.append(f"skipped {s['id']}: {s['reason']}")
    return v


class T1PhysicalTriage(unittest.TestCase):
    """#544 Phase A2: triage pins. Recorded, not waived."""

    def test_flow_config_matches_triage(self):
        # DRC triage: tap pitch 30 um (rule cap 15 um) and no pdngen
        # split_cuts (source of every ongrid / via width hit).
        for g in physical_groups():
            power = json.loads((BASE / g / "request.json").read_text())["power"]
            self.assertEqual(power["tapcell"], {"distance_um": 30}, g)
            for c in power["connects"]:
                self.assertNotIn("split_cuts", c, g)

    def test_drc_exit_matches_report(self):
        for g in checked_groups("drc.report.json"):
            drc = load(g, "drc.report.json")
            self.assertEqual(drc["violation_count"], sum(drc["rule_counts"].values()), g)
            self.assertEqual(
                load(g, "exit_status.json")["drc"] == 0, drc["status"] == "clean", g)
            self.assertFalse(drc["coverage"]["nothing_checked"], g)

    def test_drc_clean_after_flow_triage(self):
        # Result of the triage config above: the three Phase A streams are
        # DRC-clean under the curated gf180mcu deck (was 94045 / 107856 /
        # 19850). reverb1_core's DRC outcome is recorded by the test named
        # for it, not assumed here.
        for g in ("control_top", "ext_mem_instr", "wavetable_core"):
            self.assertEqual(load(g, "drc.report.json")["status"], "clean", g)

    def test_historical_ext_mem_instr_lvs_mismatch_names_the_four_instances(self):
        # Undiagnosed physical cause; the failing check stays recorded, not
        # waived. Four instances (clkload1/2/3 and _10285_) and six net splits.
        lvs = load(PHASE_A_EXT, "lvs.report.json")
        self.assertEqual(lvs["status"], "mismatch")
        errs = [m for m in lvs["mismatches"] if m["severity"] == "error"]
        self.assertEqual(len(errs), lvs["error_count"])
        self.assertEqual(lvs["category_error_counts"], {"net.split": 6, "topology": 8})
        ref = {m["instance"]["reference"] for m in errs
               if m["instance"] and m["instance"]["reference"]}
        self.assertEqual(ref, {"CLKLOAD1", "CLKLOAD2", "CLKLOAD3", "_10285_"})
        self.assertEqual(load(PHASE_A_EXT, "exit_status.json")["lvs"], 3)
        for g in ("control_top", "wavetable_core"):
            self.assertEqual(load(g, "lvs.report.json")["status"], "match", g)

    def test_erc_full_antenna_coverage_under_klt_092(self):
        # #803: ERC re-run under klt 0.9.2 (`--pdk gf180mcu`) through the
        # case-matched Metal1..Metal5 role names. Recorded outcome for the
        # three Phase A groups: every gate has one graded level per metal with
        # a table limit and rule source, zero skipped pairs, status clean,
        # exit 0, no electrical findings. Nothing here waives a finding: a
        # future `violate` stays a checked level and a nonzero exit.
        # Any further group with an ERC report (#554) is covered by the same
        # audit, with its own status and exit recorded as the tool reported them.
        for g in checked_groups("erc.report.json"):
            erc = load(g, "erc.report.json")
            self.assertEqual(erc["provenance"]["klt_version"], ERC_KLT, g)
            self.assertEqual(erc["pdk"], "gf180mcu", g)
            self.assertEqual(erc_antenna_problems(erc), [], g)
            self.assertEqual(erc["erc_finding_count"],
                             len(erc["erc_findings"]), g)
            clean = erc["status"] == "clean" and not erc["erc_findings"]
            self.assertEqual(load(g, "exit_status.json")["erc"] == 0, clean, g)
        for g in ("control_top", "ext_mem_instr", "wavetable_core"):
            erc = load(g, "erc.report.json")
            self.assertEqual(erc["status"], "clean", g)
            self.assertEqual(erc["erc_status"], "clean", g)
            self.assertEqual(load(g, "exit_status.json")["erc"], 0, g)

    def test_erc_bound_to_mapped_spec_and_092_version(self):
        # Each ERC report is bound to the mapped supply spec (content hash)
        # and states the klt that produced it.
        spec = BASE / "erc-supply-spec.json"
        want = "sha256:" + sha(spec.read_bytes())
        names = [e["name"] for e in json.loads(spec.read_text())["stackup"]]
        self.assertEqual(names, ["poly", *ERC_METALS])
        for g in checked_groups("erc.report.json"):
            erc = load(g, "erc.report.json")
            self.assertEqual(
                erc["spec"], "signoff/t1-physical/erc-supply-spec.json", g)
            self.assertEqual(erc["provenance"]["spec"]["content_hash"], want, g)


class T1PhysicalNegativeControl(unittest.TestCase):
    """The DRC and LVS checks must demonstrably fail on violated inputs."""

    def test_drc_sliver_fails_named_rule(self):
        drc = nc_json("drc.report.json")
        self.assertEqual(drc["status"], "violations")
        self.assertEqual(drc["rule_counts"], {"metal2.width.1": 1})
        self.assertEqual(
            drc["provenance"]["input"]["content_hash"],
            "sha256:" + sha((NC / "drc-sliver.gds").read_bytes()))
        self.assertEqual(nc_json("exit_status.json")["drc"], 3)

    def test_lvs_mutation_fails_against_committed_stream(self):
        lvs = nc_json("lvs.report.json")
        self.assertEqual(lvs["status"], "mismatch")
        self.assertGreater(lvs["error_count"], 0)
        env = lvs["environment"]
        self.assertEqual(
            env["layout_sha256"], sha(read("wavetable_core", "wavetable_core.gds")))
        self.assertEqual(env["reference_sha256"], sha(mutated_netlist().encode()))
        self.assertNotEqual(
            sha(mutated_netlist().encode()),
            sha(read("wavetable_core", "wavetable_core.v")))
        self.assertEqual(nc_json("exit_status.json")["lvs"], 3)

    def test_clean_group_stays_clean_where_control_fails(self):
        # The same checks pass on the unmutated wavetable_core, so the control
        # failure is attributable to the injected defect.
        self.assertEqual(load("wavetable_core", "lvs.report.json")["status"], "match")
        self.assertEqual(load("wavetable_core", "drc.report.json")["status"], "clean")

    def test_erc_lowercase_spec_control_fails_antenna_coverage(self):
        # #803 failure control: the retained pre-mapping spec (lowercase role
        # names) on the SAME wavetable_core stream and the SAME klt 0.9.2
        # misses every gf180mcu table key -- zero checked, every intended
        # metal level skipped `missing_antenna_limit`, exit 4. The positive
        # coverage check must reject this report.
        erc = nc_json("erc.report.json")
        lc = NC / "erc-supply-spec-lowercase.json"
        self.assertEqual(erc["provenance"]["klt_version"], ERC_KLT)
        self.assertEqual(
            erc["provenance"]["input"]["content_hash"],
            stream_hash("wavetable_core"))
        self.assertEqual(
            erc["provenance"]["spec"]["content_hash"], "sha256:" + sha(lc.read_bytes()))
        names = [e["name"] for e in json.loads(lc.read_text())["stackup"]]
        self.assertEqual(
            names, ["poly", "metal1", "metal2", "metal3", "metal4", "metal5"])
        self.assertEqual(erc["coverage"]["checked"], [])
        self.assertEqual(
            {s["reason"] for s in erc["coverage"]["skipped"]},
            {"missing_antenna_limit"})
        bad = erc_antenna_problems(erc)
        self.assertTrue(any("no checked antenna levels" in x for x in bad), bad)
        self.assertTrue(any("missing_antenna_limit" in x for x in bad), bad)
        self.assertEqual(nc_json("exit_status.json")["erc"], 4)

    def test_erc_control_stale_0080_report_fails_the_positive_checks(self):
        # Regress a copy of the committed report to the recorded 0.8.0 shape
        # (klt 0.8.0, pdk null, every level unchecked with
        # missing_antenna_pdk): the coverage check must reject it, so a
        # committed PASS record cannot silently go stale.
        erc = copy.deepcopy(load("wavetable_core", "erc.report.json"))
        erc["provenance"]["klt_version"] = "0.8.0"
        erc["pdk"] = None
        erc["coverage"]["checked"] = []
        erc["coverage"]["skipped"] = [
            {"id": 'antenna:["gate0","metal1"]', "reason": "missing_antenna_pdk"}]
        for gate in erc["gates"]:
            for lv in gate["levels"]:
                lv["antenna_ratio_max"] = None
                lv["antenna_ratio_source"] = None
                lv["verdict"] = "unchecked"
        self.assertNotEqual(erc["provenance"]["klt_version"], ERC_KLT)
        bad = erc_antenna_problems(erc)
        self.assertTrue(any("no checked antenna levels" in x for x in bad), bad)
        self.assertTrue(any("missing_antenna_pdk" in x for x in bad), bad)
        self.assertTrue(any("not a checked verdict" in x for x in bad), bad)

    def test_erc_control_missing_gate_duplicate_id_fails_coverage(self):
        # Review of #806: with 513 declared gates, the last gate replaced by
        # a copy of the first (512 distinct ids) and its five checked
        # entries removed (2560 pairs) used to pass, because the check
        # compared sets. Duplicate ids and a record count off the expected
        # gate x metal total must each be rejected.
        erc = copy.deepcopy(load("wavetable_core", "erc.report.json"))
        self.assertEqual(erc_antenna_problems(erc), [])
        last = erc["gates"][-1]["gate_id"]
        erc["gates"][-1] = copy.deepcopy(erc["gates"][0])
        erc["coverage"]["checked"] = [
            c for c in erc["coverage"]["checked"]
            if not (c["id"] if isinstance(c, dict) else c).startswith(
                f'antenna:["{last}",')]
        self.assertEqual(len(erc["gates"]), erc["gate_count"])
        bad = erc_antenna_problems(erc)
        self.assertTrue(any("not unique" in x for x in bad), bad)
        self.assertTrue(any("want exactly" in x for x in bad), bad)

    def test_regen_every_erc_path_uses_the_shared_092_invocation(self):
        # Review of #806: `check_group` (full flow and --checks-only) ran
        # `klt erc` under the 0.8.0 flow pin without --pdk, losing every
        # antenna level. All four ERC paths must go through `run_erc`.
        import ast
        src = (BASE / "regen.py").read_text()
        tree = ast.parse(src)
        fns = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        for name in ("check_group", "erc_only", "erc_control"):
            calls = {c.func.id for c in ast.walk(fns[name])
                     if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
            self.assertIn("run_erc", calls, name)
        for name, fn in fns.items():
            if name == "run_erc":
                continue
            for c in ast.walk(fn):
                if (isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                        and c.func.id == "klt" and c.args
                        and getattr(c.args[0], "value", None) == "erc"):
                    self.fail(f"{name} calls klt erc directly")
        run = ast.get_source_segment(src, fns["run_erc"])
        self.assertIn('"--pdk", "gf180mcu"', run)
        self.assertIn("version=ERC_KLT", run)

    def test_erc_control_duplicate_checked_record_fails_coverage(self):
        # One gate/metal record replaced by a duplicate of another keeps the
        # set and the length-per-gate view plausible; it must still fail.
        erc = copy.deepcopy(load("wavetable_core", "erc.report.json"))
        erc["coverage"]["checked"][-1] = copy.deepcopy(
            erc["coverage"]["checked"][0])
        bad = erc_antenna_problems(erc)
        self.assertTrue(any("duplicate" in x for x in bad), bad)


# #679 -- committed open-pin probe records: `signoff/t1-physical/<g>/
# open_pin_probe.json`, produced by `signoff/t1-physical/open_pin_probe.py`
# (not a pytest-time run). The records are the artifact; these tests only
# re-bind them: stream hash, pinned tool identity, and the input findings on
# (instance, pin) identity. Net names stay unasserted (klt issue #1063).
PROBE_GROUPS = ("control_top", "ext_mem_instr")
EXPECT_OPEN_INPUTS = {
    ("gf180mcu_fd_sc_mcu9t5v0__clkinv_12_0", "I"),
    ("gf180mcu_fd_sc_mcu9t5v0__clkinv_12_1", "I"),
    ("gf180mcu_fd_sc_mcu9t5v0__clkinv_16_0", "I"),
    ("gf180mcu_fd_sc_mcu9t5v0__inv_8_0", "I"),
}
# #747: measured tie-cell decomposition of the findings. The writer computes
# the tally from the record's own findings; this pins the measured numbers so
# a re-extraction that shifts them cannot pass silently. Measured on the
# committed records: pnr_single_pin_markers equals exactly the unused
# tie-cell output subset (tiel/ZN, tieh/Z), not summary.single_pin_nets.
TIE_OUTPUT_PINS = {"tiel": "ZN", "tieh": "Z"}
EXPECT_TIE_TALLY = {
    "ext_mem_instr": {
        ("gf180mcu_fd_sc_mcu9t5v0__tiel", "ZN"): 44,
        ("gf180mcu_fd_sc_mcu9t5v0__tieh", "Z"): 2,
    },
    "control_top": {
        ("gf180mcu_fd_sc_mcu9t5v0__tiel", "ZN"): 37,
        ("gf180mcu_fd_sc_mcu9t5v0__tieh", "Z"): 1,
    },
}


def tie_output_tally(findings):
    """{(master, pin): count} of the unused tie-cell output findings,
    recomputed here independently of whatever the record carries."""
    t = {}
    for f in findings:
        stem = f["master"].rsplit("__", 1)[-1]
        if TIE_OUTPUT_PINS.get(stem) == f["pin"]:
            t[(f["master"], f["pin"])] = t.get((f["master"], f["pin"]), 0) + 1
    return t


def probe_record(group):
    return load(group, "open_pin_probe.json")


def geometry_record(group):
    return load(group, "pin_geometry_probe.json")


def geometry_violations(rec, g):
    """Everything wrong with one pin-geometry record, as a list of strings,
    so the live negative controls can mutate a copy and re-audit with the
    same code the positive tests run. Anti-vacuity: zero inverter instances
    examined fails loudly (the control group's "no isolated masters" would
    otherwise pass vacuously). No check here reads a trace-stop layer as an
    openness verdict: openness is the connectivity record's to say."""
    v = []
    prov = rec["provenance"]
    if prov["pin"] != f"klayout-tools=={local_producer(g)}":
        v.append(f"{g}: recorded pin differs from the recorded producer")
    if prov["stream_content_hash"] != stream_hash(g):
        v.append(f"{g}: stream hash differs from the selected layout")
    pin = json.loads((ROOT / "signoff" / "t1-item1" / "pdk-pin.json").read_text())
    if prov["lef"]["pdk_revision"] != pin["pdk"]["revision"]:
        v.append(f"{g}: LEF pdk revision differs from "
                 f"signoff/t1-item1/pdk-pin.json")
    masters = rec.get("masters", [])
    if sum(mm.get("instances_total", 0) for mm in masters) <= 0:
        v.append(f"NO_VERDICT: {g}: zero inverter instances examined -- the "
                 f"zero-isolated-masters check would pass vacuously")
    for mm in masters:
        if not mm.get("lef_irects_um"):
            v.append(f"{g}: master {mm.get('master')} resolved no LEF I-pin "
                     f"rects (the named pin did not resolve)")
        if mm.get("instances_total", 0) != mm.get("connectivity_instance_count"):
            v.append(f"{g}: master {mm.get('master')} instance count "
                     f"{mm.get('instances_total')} != connectivity record's "
                     f"{mm.get('connectivity_instance_count')}")
    # The isolated-input summary must be exactly what the same stream's
    # committed connectivity record reports, master by master.
    conn = probe_record(g)
    conn_masters = {f["master"].rsplit("__", 1)[-1] for f in conn["findings"]
                    if f["direction"] == "input"}
    geo_isolated = {mm["master"] for mm in masters
                    if mm.get("isolated_inputs_from_connectivity")}
    summary = set(rec["summary"]["masters_with_isolated_inputs"])
    if geo_isolated != summary:
        v.append(f"{g}: per-master isolated inputs differ from the summary")
    if geo_isolated != conn_masters:
        v.append(f"{g}: isolated inputs differ from the committed open-pin "
                 f"findings' masters {sorted(conn_masters)}")
    if not any("different sets" in n for n in rec.get("notes", [])):
        v.append(f"{g}: LEF/GDS note (the two pin-rect sets differ for the "
                 f"wide inverters) is missing from the record")
    return v


def probe_violations(rec):
    """Everything wrong with one open-pin probe record, as a list of strings,
    so the live negative controls can mutate a copy and re-audit with the
    same code the positive tests run. An unresolved liberty is NO_VERDICT and
    an examined-input-pin tally of 0 is the anti-vacuity leg: both fail
    loudly instead of letting "zero input findings" pass vacuously."""
    v = []
    g = rec["group"]
    prov = rec["provenance"]
    if prov["pin"] != f"klayout-tools=={local_producer(g)}":
        v.append(f"{g}: recorded pin differs from the recorded producer")
    if prov["stream_content_hash"] != stream_hash(g):
        v.append(f"{g}: stream hash differs from the selected layout")
    pin = json.loads((ROOT / "signoff" / "t1-item1" / "pdk-pin.json").read_text())
    lib = prov["liberty"]
    if lib["content_hash"] != pin["liberty"]["content_hash"] \
            or lib["revision"] != pin["pdk"]["revision"]:
        v.append(f"{g}: liberty identity differs from signoff/t1-item1/pdk-pin.json")
    if prov["klt_version"] != local_producer(g):
        v.append(f"{g}: extraction version differs from the recorded producer")
    if not lib["resolved"]:
        v.append(f"NO_VERDICT: {g}: liberty unresolved, directions are null "
                 f"({lib['reason']})")
    if rec["pins_examined"].get("input", 0) <= 0:
        v.append(f"NO_VERDICT: {g}: zero input pins examined -- the "
                 f"zero-input-findings check would pass vacuously")
    inputs = sorted((f["instance"], f["pin"]) for f in rec["findings"]
                    if f["direction"] == "input")
    if g == "ext_mem_instr" and inputs:
        v.append(f"{g}: adopted stream has open input pins {inputs}")
    if g == "control_top" and inputs:
        v.append(f"{g}: negative control has open input pins {inputs}")
    # #747: the corroboration block must carry the tie-cell subset tally,
    # computed from this record's own findings, agreeing exactly with the
    # pnr marker count. An absent or hand-typed tally fails here.
    cor = rec.get("corroboration", {})
    if rec.get("schema") != "gf180-surge.open-pin-probe/2":
        v.append(f"{g}: schema {rec.get('schema')!r} != the /2 shape with the "
                 f"tie-subset corroboration")
    tally = tie_output_tally(rec["findings"])
    tie_total = sum(tally.values())
    want_tally = {f"{m}/{p}": n for (m, p), n in tally.items()}
    if cor.get("tie_cell_output_tally") != want_tally:
        v.append(f"{g}: recorded tie tally {cor.get('tie_cell_output_tally')} "
                 f"!= {want_tally} recomputed from the findings")
    if cor.get("tie_cell_output_findings") != tie_total:
        v.append(f"{g}: recorded tie total "
                 f"{cor.get('tie_cell_output_findings')} != {tie_total} "
                 f"recomputed from the findings")
    if cor.get("tie_cell_output_findings") != cor.get("pnr_single_pin_markers"):
        v.append(f"{g}: tie subset {cor.get('tie_cell_output_findings')} != "
                 f"pnr markers {cor.get('pnr_single_pin_markers')} -- the "
                 f"exact-agreement annotation no longer holds")
    if cor.get("non_tie_single_pin_findings") != len(rec["findings"]) - tie_total:
        v.append(f"{g}: non-tie count != findings minus the tie subset")
    if cor.get("tie_cell_output_findings", 0) \
            + cor.get("non_tie_single_pin_findings", 0) \
            != rec["summary"]["single_pin_nets"]:
        v.append(f"{g}: tie + non-tie != summary.single_pin_nets")
    if cor.get("open_input_findings_not_in_markers") \
            != rec["summary"]["findings_by_direction"].get("input", 0):
        v.append(f"{g}: open-input count != findings_by_direction.input")
    if tally != EXPECT_TIE_TALLY[g]:
        v.append(f"{g}: measured tie tally {tally} != the committed "
                 f"measurement {EXPECT_TIE_TALLY[g]}")
    return v


class T1PhysicalOpenPinProbe(unittest.TestCase):
    """#679: the committed open-pin probe records re-bind to their streams.

    Pins the record's binding to the stream and its input findings on
    (instance, pin) identity. DOES NOT: explain the opens, attribute them to
    the router, or establish anything about fidelity, synthesis or hardware.
    """

    def test_records_rebind_to_streams_and_pins(self):
        for g in PROBE_GROUPS:
            rec = probe_record(g)
            self.assertEqual(rec["group"], g)
            self.assertEqual(probe_violations(rec), [], g)

    def test_negative_control_zero_input_tally_fails_the_anti_vacuity_leg(self):
        rec = copy.deepcopy(probe_record("control_top"))
        rec["pins_examined"]["input"] = 0
        bad = probe_violations(rec)
        self.assertTrue(any("vacuously" in x for x in bad), bad)

    def test_negative_control_flipped_direction_fails_control_top(self):
        rec = copy.deepcopy(probe_record("control_top"))
        self.assertTrue(rec["findings"])
        rec["findings"][0]["direction"] = "input"
        bad = probe_violations(rec)
        self.assertTrue(any("negative control has open input pins" in x
                            for x in bad), bad)

    def test_negative_control_perturbed_tie_master_breaks_the_tally(self):
        # If a re-extraction moved one net out of the tie subset, a stale or
        # hand-typed recorded tally must stop matching the findings (#747).
        rec = copy.deepcopy(probe_record("ext_mem_instr"))
        tie = next(f for f in rec["findings"]
                   if f["master"].endswith("__tiel") and f["pin"] == "ZN")
        tie["master"] = tie["master"].replace("__tiel", "__inv_3")
        bad = probe_violations(rec)
        self.assertTrue(any("tie tally" in x for x in bad), bad)
        self.assertTrue(any("committed measurement" in x for x in bad), bad)

    def test_negative_control_consistent_recount_still_breaks_exact_agreement(self):
        # The stronger control (#747): recompute the block honestly from the
        # perturbed findings (as a re-run writer would), so every recorded
        # number is internally consistent again -- the exact agreement with
        # the pnr markers must be the leg that now fails.
        rec = copy.deepcopy(probe_record("ext_mem_instr"))
        tie = next(f for f in rec["findings"]
                   if f["master"].endswith("__tiel") and f["pin"] == "ZN")
        tie["master"] = tie["master"].replace("__tiel", "__inv_3")
        t = tie_output_tally(rec["findings"])
        tie_total = sum(t.values())
        cor = rec["corroboration"]
        cor["tie_cell_output_tally"] = {f"{m}/{p}": n
                                        for (m, p), n in t.items()}
        cor["tie_cell_output_findings"] = tie_total
        cor["non_tie_single_pin_findings"] = len(rec["findings"]) - tie_total
        bad = probe_violations(rec)
        self.assertTrue(any("exact-agreement" in x for x in bad), bad)
        self.assertTrue(any("committed measurement" in x for x in bad), bad)

    def test_negative_control_perturbed_pnr_markers_breaks_exact_agreement(self):
        rec = copy.deepcopy(probe_record("control_top"))
        rec["corroboration"]["pnr_single_pin_markers"] += 1
        bad = probe_violations(rec)
        self.assertTrue(any("exact-agreement" in x for x in bad), bad)

    def test_negative_control_mutated_stream_hash_fails_the_binding(self):
        rec = copy.deepcopy(probe_record("ext_mem_instr"))
        rec["provenance"]["stream_content_hash"] = \
            "sha256:" + "0" * 64
        bad = probe_violations(rec)
        self.assertTrue(any("stream hash differs" in x for x in bad), bad)

    def test_records_carry_the_non_contractual_net_name_caveat(self):
        # The observed `$N` values are explicitly non-contractual (klt issue
        # #1063): the records must say so, and no assertion in this file reads
        # a finding's net (probe_violations keys on instance/pin only).
        for g in PROBE_GROUPS:
            rec = probe_record(g)
            self.assertTrue(any("#1063" in n for n in rec["notes"]), g)


class T1PhysicalPinGeometryProbe(unittest.TestCase):
    """#804 step 1: the committed pin-geometry records re-bind to their
    streams and to the connectivity record they annotate.

    Binds each record's stream hash and tool pin, requires every inverter
    master's LEF I-pin rects to have resolved, and re-derives the
    masters-with-isolated-inputs summary from the same stream's committed
    open_pin_probe.json findings -- the geometry record may never disagree
    with the connectivity record it annotates. DOES NOT: read a trace-stop
    layer as an openness verdict, make a cause or fix claim, or establish
    anything about fidelity or hardware.
    """

    def test_records_rebind_to_streams_masters_and_connectivity(self):
        for g in PROBE_GROUPS:
            rec = geometry_record(g)
            self.assertEqual(rec["group"], g)
            self.assertEqual(geometry_violations(rec, g), [], g)

    def test_negative_control_mutated_stream_hash_fails_the_binding(self):
        rec = copy.deepcopy(geometry_record("ext_mem_instr"))
        rec["provenance"]["stream_content_hash"] = "sha256:" + "0" * 64
        bad = geometry_violations(rec, "ext_mem_instr")
        self.assertTrue(any("stream hash differs" in x for x in bad), bad)

    def test_negative_control_empty_pin_selection_fails_the_control(self):
        # A geometry pass that resolved no inverter instances at all would
        # make control_top's "zero isolated masters" pass vacuously.
        rec = copy.deepcopy(geometry_record("control_top"))
        for mm in rec["masters"]:
            mm["instances_total"] = 0
        bad = geometry_violations(rec, "control_top")
        self.assertTrue(any("vacuously" in x for x in bad), bad)

    def test_negative_control_unresolved_lef_pin_fails_the_named_pins(self):
        rec = copy.deepcopy(geometry_record("ext_mem_instr"))
        next(mm for mm in rec["masters"]
             if mm["master"] == "clkinv_12")["lef_irects_um"] = []
        bad = geometry_violations(rec, "ext_mem_instr")
        self.assertTrue(any("resolved no LEF I-pin rects" in x for x in bad),
                        bad)

    def test_negative_control_stale_isolated_masters_break_the_cross_check(self):
        # Simulate a geometry record re-run against a different stream
        # without refreshing the connectivity binding: the summary must
        # stop agreeing with the committed open-pin findings.
        rec = copy.deepcopy(geometry_record("ext_mem_instr"))
        rec["masters"][0]["isolated_inputs_from_connectivity"] = [
            "gf180mcu_fd_sc_mcu9t5v0__clkinv_1_0"]
        bad = geometry_violations(rec, "ext_mem_instr")
        self.assertTrue(any("isolated inputs differ" in x for x in bad), bad)

    def test_negative_control_dropped_lef_gds_note_hides_the_measurement(self):
        rec = copy.deepcopy(geometry_record("ext_mem_instr"))
        rec["notes"] = [n for n in rec["notes"] if "different sets" not in n]
        bad = geometry_violations(rec, "ext_mem_instr")
        self.assertTrue(any("LEF/GDS note" in x for x in bad), bad)

    def test_baseline_expectation_pins_the_four_open_instances(self):
        rec = geometry_record(PHASE_A_EXT)
        self.assertEqual(
            set(rec["summary"]["masters_with_isolated_inputs"]),
            {"clkinv_12", "clkinv_16", "inv_8"})
        ctl = geometry_record("control_top")
        self.assertEqual(ctl["summary"]["masters_with_isolated_inputs"], [])
        # control_top places inv_8 and it is NOT isolated there: the master
        # identity alone does not decide the open, and the record says so
        # by carrying it with an empty isolated list.
        inv8 = next(mm for mm in ctl["masters"] if mm["master"] == "inv_8")
        self.assertEqual(inv8["isolated_inputs_from_connectivity"], [])


# --------------------------------------------------------------------------
# #804 steps 2/3: the bounded P&R trials under trials/<group>/<slug>/
# --------------------------------------------------------------------------
TRIALS = BASE / "trials"
DENSITY_TRIAL = "placement-density-0p45-klt-0p10p14"


def trial_run(slug, group="ext_mem_instr"):
    return json.loads((TRIALS / group / slug / "run.json").read_text())


def trial_dirs(group="ext_mem_instr"):
    """Every recorded trial directory. Anti-vacuity: the named #804 trials
    must exist, and any directory without a parseable run.json fails the
    iteration, so a future trial cannot land silently unbound."""
    dirs = sorted(p.name for p in (TRIALS / group).iterdir() if p.is_dir())
    if not dirs:
        raise AssertionError("no trial directories under trials/" + group)
    return dirs


def _set_leaf(obj, dotted, value):
    """Apply one deep_diff leaf path (`key.key[i].key`) to obj."""
    tokens = dotted.split(".")
    for i, tok in enumerate(tokens):
        last = i == len(tokens) - 1
        m = re.fullmatch(r"(\w+)\[(\d+)\]", tok)
        if m:
            k, idx = m.group(1), int(m.group(2))
            if last:
                obj[k][idx] = value
            else:
                obj = obj[k][idx]
        else:
            if last:
                obj[tok] = value
            else:
                obj = obj[tok]


def placement_density_violations(tcl, expected):
    """Require a single global_placement command with one literal density."""
    commands = [line.split() for line in tcl.splitlines()
                if line.split()[:1] == ["global_placement"]]
    if len(commands) == 1 and commands[0].count("-density") == 1:
        words = commands[0]
        index = words.index("-density") + 1
        density = words[index] if index < len(words) else ""
        if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", density) and float(density) == expected:
            return []
    return [f"generated global_placement TCL does not select density {expected}"]


def trial_violations(slug, group="ext_mem_instr", run=None, floorplan_tcl=None,
                     records=None, netlist=None, place_tcl=None):
    """Everything wrong with one recorded trial, as a list of strings.
    A completed trial re-binds to its own bytes: the recorded request diff
    must be exactly one leaf, must reproduce the on-disk trial request from
    the committed baseline, that leaf must be visible in the archived
    generated stage TCL (the placebo's density leaf never was), the
    trial stream hash must bind its probe and signoff reports, and the recorded
    outcome summary must equal what those records actually say. An
    interrupted trial must claim no stream and no downstream verdict.
    Negative controls can override the run, floorplan TCL, individual
    records (by filename), or the trial's netlist bytes (`netlist=`; the
    baseline side is always read from disk) in memory.
    DOES NOT: read a trial as a fix claim -- a bounded finding is a valid
    recorded outcome."""
    d = TRIALS / group / slug
    if run is None:
        run = json.loads((d / "run.json").read_text())
    v = []
    if run.get("schema") != "gf180-surge.pnr-trial/1":
        v.append(f"{slug}: run schema is not gf180-surge.pnr-trial/1")
    if run.get("group") != group:
        v.append(f"{slug}: run group is {run.get('group')!r}, not {group}")
    if run.get("status") == "interrupted":
        if has_report(d, f"{group}.gds"):
            v.append(f"{slug}: interrupted trial claims a stream")
        for step in ("drc", "lvs", "open-pin-probe", "pin-geometry-probe"):
            st = run.get("steps", {}).get(step, {})
            if st.get("status") != "NOT_RUN":
                v.append(f"{slug}: interrupted trial records {step} as "
                         f"{st.get('status')!r}, not NOT_RUN")
        return v
    baseline_dir = PHASE_A_EXT if group == "ext_mem_instr" else BASE / group
    base = load(baseline_dir, "request.json")
    diff = run.get("request_diff", [])
    if len(diff) != 1:
        v.append(f"{slug}: {len(diff)} request leaves changed; the #804 "
                 f"contract is one setting per trial")
    want = copy.deepcopy(base)
    for leaf in diff:
        _set_leaf(want, leaf["path"], leaf["trial"])
    rewrite = run.get("netlist_path_rewrite", {})
    if rewrite.get("trial_request"):
        want["netlist"] = rewrite["trial_request"]
    else:
        v.append(f"{slug}: netlist path rewrite not recorded")
    got = json.loads((d / "request.json").read_text())
    if got != want:
        v.append(f"{slug}: on-disk request.json is not the baseline plus the "
                 f"recorded diff leaves")
    source = (BASE / group / base["netlist"]).resolve()
    if (d / got["netlist"]).resolve() != source:
        v.append(f"{slug}: trial request does not reference the baseline synthesis netlist")
    # Verify the setting in the stage that consumes it.
    if diff and diff[0]["path"] == "placement_density":
        if place_tcl is None:
            path = d / "pnr-scripts" / f"pnr_{group}_place.tcl"
            place_tcl = path.read_text() if path.is_file() else ""
        v.extend(placement_density_violations(place_tcl, diff[0]["trial"]))
    elif diff:
        path = d / "pnr-scripts" / f"pnr_{group}_floorplan.tcl"
        if floorplan_tcl is None:
            floorplan_tcl = path.read_text() if path.is_file() else ""
        leaf = diff[0]
        m = re.fullmatch(r"power\.straps\[(\d+)\]\.offset_um", leaf["path"])
        if m:
            strap = got["power"]["straps"][int(m.group(1))]
            line = next((l for l in floorplan_tcl.splitlines()
                         if "add_pdn_stripe" in l
                         and f"-layer {{{strap['layer']}}}" in l), "")
            mo = re.search(r"-offset \{([-0-9.]+)\}", line)
            if not mo or float(mo.group(1)) != float(leaf["trial"]):
                v.append(f"{slug}: {strap['layer']} stripe offset in the "
                         f"generated TCL is "
                         f"{mo.group(1) if mo else None}, not the trial's "
                         f"{leaf['trial']}")
        else:
            v.append(f"{slug}: no reached-the-flow check covers leaf "
                     f"{leaf['path']} -- extend trial_violations first")

    steps = run["steps"]
    if steps["place-and-route"]["exit"] not in (0, None):
        if has_report(d, f"{group}.gds") or not (d / "pnr.failure.txt").is_file():
            v.append(f"{slug}: failed place-and-route lacks a no-stream failure record")
        for step, report in (("drc", "drc.report.json"), ("lvs", "lvs.report.json"),
                             ("open-pin-probe", "open_pin_probe.json"),
                             ("pin-geometry-probe", "pin_geometry_probe.json")):
            if steps[step] != {"status": "NOT_RUN", "exit": None} or has_report(d, report):
                v.append(f"{slug}: failed place-and-route claims downstream {step}")
        return v

    def record(name, opener=open):
        if records is not None and name in records:
            return records[name]
        with opener(d / name, "rb") as source:
            return json.load(source)

    stream = stream_hash(d, group)
    geo = record("pin_geometry_probe.json")
    if geo["provenance"]["stream_content_hash"] != stream:
        v.append(f"{slug}: geometry record hash differs from trial stream")
    conn = record("open_pin_probe.json")
    if conn["provenance"]["stream_content_hash"] != stream:
        v.append(f"{slug}: connectivity record hash differs from trial stream")
    lvs = record("lvs.report.json.gz", gzip.open)
    if "sha256:" + lvs["environment"]["layout_sha256"] != stream:
        v.append(f"{slug}: LVS layout hash differs from trial stream")
    # LVS compares against this run's as-built netlist. The strap-offset
    # runs preserved the baseline as-built bytes. A new placement can
    # resize or insert cells even with the same synthesized input.
    netlist = sha((d / f"{group}.v").read_bytes() if netlist is None
                  else netlist)
    if lvs["environment"]["reference_sha256"] != netlist:
        v.append(f"{slug}: LVS reference netlist hash differs from the "
                 f"trial's committed netlist")
    if slug in ("m4-strap-offset-0p0", "m5-strap-offset-0p0") and (
            netlist != sha(read(baseline_dir, f"{group}.v"))):
        v.append(f"{slug}: trial netlist differs from the baseline netlist")
    drc = record("drc.report.json.gz", gzip.open)
    if drc["provenance"]["input"]["content_hash"] != stream:
        v.append(f"{slug}: DRC input hash differs from trial stream")

    probe = steps["open-pin-probe"]
    inputs = sorted(f["instance"] for f in conn["findings"]
                    if f["direction"] == "input")
    if conn["pins_examined"].get("input", 0) <= 0:
        v.append(f"{slug}: zero input pins examined")
    if slug == DENSITY_TRIAL:
        pnr = record("pnr.report.json.gz", gzip.open)
        if pnr["provenance"]["input"]["content_hash"] != "sha256:" + sha(source.read_bytes()):
            v.append(f"{slug}: place-and-route consumed a different synthesis netlist")
        versions = {rep["provenance"]["klt_version"] for rep in (pnr, lvs, drc, conn)}
        if versions != {"0.10.14"} or geo["provenance"]["pin"] != "klayout-tools==0.10.14":
            v.append(f"{slug}: density evidence has the wrong producer")
        if steps["lvs"]["power_connectivity"] != lvs["power_connectivity"]["status"]:
            v.append(f"{slug}: power connectivity differs from lvs.report")
    if sorted(probe["open_input_pins"]) != inputs:
        v.append(f"{slug}: run.json open inputs differ from the trial "
                 f"connectivity findings")
    if probe["input_pins_examined"] != conn["pins_examined"]["input"]:
        v.append(f"{slug}: run.json input coverage differs from connectivity probe")
    if probe["single_pin_nets"] != conn["summary"]["single_pin_nets"]:
        v.append(f"{slug}: run.json single-pin count differs from connectivity probe")
    if (steps["pin-geometry-probe"]["isolated_input_masters"]
            != geo["summary"]["masters_with_isolated_inputs"]):
        v.append(f"{slug}: run.json isolated masters differ from geometry probe")
    if steps["lvs"]["status"] != lvs["status"]:
        v.append(f"{slug}: run.json lvs status differs from lvs.report")
    if steps["lvs"]["errors"] != lvs["error_count"]:
        v.append(f"{slug}: run.json error count differs from lvs.report")
    if steps["drc"]["status"] != drc["status"]:
        v.append(f"{slug}: run.json drc status differs from drc.report")
    if steps["drc"]["violations"] != drc["violation_count"]:
        v.append(f"{slug}: run.json violation count differs from drc.report")
    return v


class T1PhysicalPNRTrials(unittest.TestCase):
    """#804 steps 2/3: every recorded P&R trial is bound to its own bytes.

    Each trial's run.json must re-derive from its request.json, its archived
    generated TCL, its stream and its probe/LVS/DRC records -- and the
    placebo (a knob the pinned 0.8.0 tool does not read) must keep saying
    so, so the interrupted-baseline history cannot be rewritten into a
    trial that tested something. DOES NOT: treat a qualifying trial as an
    adopted flow (adoption is regen.py + the committed groups, separate),
    or make any fidelity/hardware claim.
    """

    def test_default_density_reroute_stopped_before_stream_export(self):
        group = "ext_mem_instr"
        d = BASE / "baselines" / group / "klt-0.10.14"
        run = load(d, "run.json")
        self.assertEqual((ROOT / run["archived_request"]), PHASE_A_EXT / "request.json")
        self.assertEqual(run["request_sha256"], sha(read(PHASE_A_EXT, "request.json")))
        self.assertEqual(run["request_diff"], [])
        pnr = run["place-and-route"]
        self.assertEqual((pnr["exit"], pnr["klt_version"], pnr["engine_version"]),
                         (1, "0.10.14", "26Q4-5064-g53b84b1bfd"))
        for stage, exit_code in (("place", 0), ("route_corners", 1)):
            stem = f"pnr_{group}_{stage}"
            invocation = load(d, stem + ".invocation.json")
            self.assertEqual(invocation["returncode"], exit_code)
            self.assertEqual(invocation["script_sha256"], sha(read(d, stem + ".tcl")))
        place = read(d, f"pnr_{group}_place.tcl").decode()
        self.assertEqual(placement_density_violations(place, 0.6), [])
        self.assertIn('invalid command name "define_corners"',
                      load(d, "pnr.failure.txt")["error"]["message"])
        self.assertFalse(run["stream_produced"])
        self.assertFalse(has_report(d, group + ".gds"))
        for step in ("drc", "lvs", "open-pin-probe", "pin-geometry-probe"):
            self.assertEqual(run[step], {"status": "NOT_RUN", "exit": None}, step)

    def test_every_recorded_trial_rebinds_to_its_own_bytes(self):
        seen = trial_dirs()
        self.assertIn("placement-density-0p45", seen)
        self.assertIn("m4-strap-offset-0p0", seen)
        self.assertIn("m5-strap-offset-0p0", seen)
        self.assertIn(DENSITY_TRIAL, seen)
        for slug in seen:
            self.assertEqual(trial_violations(slug), [], slug)

    def test_placebo_keeps_its_no_knob_finding(self):
        run = trial_run("placement-density-0p45")
        self.assertEqual(run["status"], "interrupted")
        finding = run.get("finding", {})
        self.assertFalse(finding.get("setting_exposed_by_pinned_tool"))
        self.assertTrue(any("#4716" in p for p in finding.get("proof", [])),
                        finding)
        self.assertIn("Does not consume", run.get("cap_accounting", ""))
        # And the generated place TCL really is the baseline density.
        tcl = (TRIALS / "ext_mem_instr" / "placement-density-0p45"
               / ".klt" / "place-and-route" / "pnr_ext_mem_instr_place.tcl")
        self.assertIn("global_placement -density 0.6", tcl.read_text())

    def test_trial_qualification_requires_input_coverage_and_power_agreement(self):
        with patch.object(sys, "path", list(sys.path)), patch.dict(sys.modules):
            qualifies = runpy.run_path(str(BASE / "trial.py"))["qualifies"]
        steps = {"drc": {"exit": 0, "status": "clean"},
                 "lvs": {"exit": 0, "status": "match", "power_connectivity": "match"},
                 "open-pin-probe": {"exit": 0, "open_input_pins": [],
                                    "input_pins_examined": 1}}
        self.assertTrue(qualifies(steps))
        for step, field, value in (("open-pin-probe", "input_pins_examined", 0),
                                   ("open-pin-probe", "open_input_pins", ["I"]),
                                   ("lvs", "power_connectivity", "mismatch"),
                                   ("lvs", "status", "mismatch"),
                                   ("drc", "status", "violations")):
            with self.subTest(field=field, value=value):
                changed = {**steps, step: {**steps[step], field: value}}
                self.assertFalse(qualifies(changed))

    def test_density_trial_is_the_adopted_ext_mem_instr_flow(self):
        group = "ext_mem_instr"
        d = TRIALS / group / DENSITY_TRIAL
        run = trial_run(DENSITY_TRIAL)
        self.assertIs(run["qualifies"], True)
        self.assertTrue(all(step["exit"] == 0 for step in run["steps"].values()))
        request = load(group, "request.json")
        self.assertEqual(request, {**load(PHASE_A_EXT, "request.json"),
                                   "placement_density": 0.45})
        self.assertEqual(load(d, "request.json"),
                         {**request, "netlist": run["netlist_path_rewrite"]["trial_request"]})
        for other in set(routed_groups()) - {group}:
            self.assertNotIn("placement_density", load(other, "request.json"), other)
        self.assertEqual(stream_hash(d, group), stream_hash(group))
        for name in (f"{group}.v", "pnr.report.json"):
            self.assertEqual(sha(read(d, name)), sha(read(group, name)), name)
        self.assertEqual(load(group, "pnr.report.json")["engine_version"],
                         "26Q3-1510-g6cb3f2b704")
        self.assertEqual(run["steps"]["open-pin-probe"]["input_pins_examined"], 21133)
        self.assertEqual(run["steps"]["open-pin-probe"]["open_input_pins"], [])
        self.assertEqual(run["steps"]["pin-geometry-probe"]["isolated_input_masters"], [])
        self.assertEqual(probe_record(group)["pins_examined"]["input"], 21133)
        self.assertEqual(geometry_record(group)["summary"]["masters_with_isolated_inputs"], [])
        lvs = load(group, "lvs.report.json")
        self.assertEqual((lvs["status"], lvs["power_connectivity"]["status"],
                          lvs["error_count"]), ("match", "match", 0))
        self.assertEqual(lvs["environment"]["reference_sha256"], sha(read(group, f"{group}.v")))
        self.assertEqual(load(group, "drc.report.json")["violation_count"], 0)
        for name in ("drc", "lvs", "place-and-route"):
            self.assertEqual(load(group, "exit_status.json")[name], 0)

    def test_archived_four_open_inputs_and_reports_bind_the_original_stream(self):
        group = "ext_mem_instr"
        digest = stream_hash(PHASE_A_EXT, group).removeprefix("sha256:")
        conn = probe_record(PHASE_A_EXT)
        self.assertEqual(conn["provenance"]["klt_version"], PHASE_A_KLT)
        self.assertEqual(conn["provenance"]["stream_content_hash"], "sha256:" + digest)
        self.assertEqual(conn["pins_examined"]["input"], 21090)
        self.assertEqual({(f["instance"], f["pin"]) for f in conn["findings"]
                          if f["direction"] == "input"}, EXPECT_OPEN_INPUTS)
        self.assertEqual(geometry_record(PHASE_A_EXT)["provenance"]["stream_content_hash"],
                         "sha256:" + digest)
        for name in ("pnr", "drc", "lvs"):
            self.assertEqual(load(PHASE_A_EXT, name + ".report.json")["provenance"]["klt_version"],
                             PHASE_A_KLT)
        for name in ("drc", "erc"):
            self.assertEqual(load(PHASE_A_EXT, name + ".report.json")["provenance"]["input"]["content_hash"],
                             "sha256:" + digest)
        self.assertEqual(load(PHASE_A_EXT, "lvs.report.json")["environment"]["layout_sha256"], digest)

    def place_records(self):
        group = "ext_mem_instr"
        d = TRIALS / group / DENSITY_TRIAL
        name = f"pnr_{group}_place.tcl"
        script = read(d / "pnr-scripts", name)
        invocations = [json.loads(p.read_bytes())
                       for p in (d / "openroad-logs").glob("*/invocation.json")]
        place = [inv for inv in invocations if inv["script_name"] == name]
        self.assertEqual(len(place), 1, place)
        return d, place[0], script

    def test_executed_place_script_sets_the_trial_density(self):
        d, invocation, script = self.place_records()
        self.assertEqual(invocation["returncode"], 0)
        for where in (d, "ext_mem_instr"):
            self.assertEqual(place_binding_violations(
                load(where, "pnr.report.json"), invocation, script), [], where)
        self.assertEqual(trial_run(DENSITY_TRIAL)["request_diff"], [
            {"path": "placement_density", "baseline": None, "trial": 0.45}])
        self.assertEqual(placement_density_violations(script.decode(), 0.45), [])

    def test_negative_control_default_density_report_is_not_adoptable(self):
        # A default-run router report beside the intact 0.45 invocation/TCL.
        d, invocation, script = self.place_records()
        default = load(BASE / "baselines" / "ext_mem_instr" / "klt-0.10.14",
                       "pnr_ext_mem_instr_place.invocation.json")
        report = load(d, "pnr.report.json")
        for entry in report["engine_logs"]:
            if entry["script_name"] == invocation["script_name"]:
                entry["invocation_id"] = default["invocation_id"]
                entry["script_sha256"] = default["script_sha256"]
        report["applied"]["placement_density"] = 0.6
        self.assertEqual(place_binding_violations(report, invocation, script), [
            "report place invocation ID differs from the archive",
            "report place script hash differs from the archive",
            "report applied density is not 0.45"])

    def test_wrong_generated_density_fails_the_flow_check(self):
        baseline = BASE / "baselines" / "ext_mem_instr" / "klt-0.10.14"
        tcl = read(baseline, "pnr_ext_mem_instr_place.tcl").decode()
        self.assertEqual(placement_density_violations(tcl, 0.6), [])
        bad = trial_violations(DENSITY_TRIAL, place_tcl=tcl)
        self.assertIn("generated global_placement TCL does not select density 0.45", bad)

    def test_negative_control_mutated_stream_hash_fails_the_binding(self):
        d = TRIALS / "ext_mem_instr" / "m4-strap-offset-0p0"
        geo = json.loads((d / "pin_geometry_probe.json").read_text())
        geo["provenance"]["stream_content_hash"] = "sha256:" + "0" * 64
        bad = trial_violations("m4-strap-offset-0p0",
                               records={"pin_geometry_probe.json": geo})
        self.assertTrue(any("geometry record hash differs" in x
                            for x in bad), bad)

    def test_negative_control_m4_reports_rejected_for_m5(self):
        m4 = TRIALS / "ext_mem_instr" / "m4-strap-offset-0p0"
        slug = "m5-strap-offset-0p0"
        for name, problem in (("drc.report.json", "DRC input hash"),
                              ("lvs.report.json", "LVS layout hash")):
            with self.subTest(report=name):
                bad = trial_violations(slug, records={name + ".gz": load(m4, name)})
                self.assertIn(f"{slug}: {problem} differs from trial stream", bad)

    def test_negative_control_trial_netlist_must_equal_baseline(self):
        slug = "m5-strap-offset-0p0"
        bad = trial_violations(slug, netlist=mutated_netlist().encode())
        self.assertIn(f"{slug}: trial netlist differs from the baseline "
                      f"netlist", bad)

    def test_negative_control_lvs_reference_netlist_must_be_trial_netlist(self):
        slug = "m5-strap-offset-0p0"
        lvs = load(TRIALS / "ext_mem_instr" / slug, "lvs.report.json")
        lvs["environment"]["reference_sha256"] = sha(mutated_netlist().encode())
        bad = trial_violations(slug, records={"lvs.report.json.gz": lvs})
        self.assertIn(f"{slug}: LVS reference netlist hash differs from the "
                      f"trial's committed netlist", bad)

    def test_negative_control_stale_connectivity_coverage(self):
        slug = "m5-strap-offset-0p0"
        conn = probe_record(TRIALS / "ext_mem_instr" / slug)
        conn["pins_examined"]["input"] = 0
        bad = trial_violations(slug, records={"open_pin_probe.json": conn})
        self.assertIn(f"{slug}: run.json input coverage differs from connectivity probe",
                      bad)

    def test_negative_control_stale_signoff_counts(self):
        slug = "m5-strap-offset-0p0"
        for step, field, problem in (("drc", "violations", "violation count"),
                                     ("lvs", "errors", "error count")):
            with self.subTest(step=step):
                run = trial_run(slug)
                run["steps"][step][field] += 1
                bad = trial_violations(slug, run=run)
                self.assertIn(f"{slug}: run.json {problem} differs from {step}.report",
                              bad)

    def test_negative_control_second_leaf_fails_the_one_setting_rule(self):
        run = trial_run("m4-strap-offset-0p0")
        run["request_diff"].append({"path": "floorplan.die_area_um",
                                    "baseline": [0, 0, 1100, 1100],
                                    "trial": [0, 0, 1200, 1200]})
        bad = trial_violations("m4-strap-offset-0p0", run=run)
        self.assertTrue(any("one setting" in x for x in bad), bad)

    def test_negative_control_baseline_tcl_fails_the_knob_leg(self):
        d = TRIALS / "ext_mem_instr" / "m4-strap-offset-0p0"
        real = (d / "pnr-scripts" / "pnr_ext_mem_instr_floorplan.tcl"
                ).read_text()
        patched = real.replace(
            "-layer {Metal4} -width {4.48} -spacing {0.56} -pitch {44.8} "
            "-offset {0.0}",
            "-layer {Metal4} -width {4.48} -spacing {0.56} -pitch {44.8} "
            "-offset {22.4}")
        self.assertNotEqual(patched, real)  # the control must mutate
        bad = trial_violations("m4-strap-offset-0p0",
                               floorplan_tcl=patched)
        self.assertTrue(any("stripe offset" in x for x in bad), bad)

    def assert_recorded_outcome(self, slug, open_instances, lvs_errors,
                                isolated_masters):
        run = trial_run(slug)
        self.assertEqual(trial_violations(slug, run=run), [])
        steps = run["steps"]
        probe = steps["open-pin-probe"]
        self.assertEqual(sorted(probe["open_input_pins"]), sorted(open_instances))
        self.assertEqual(probe["input_pins_examined"], 21090)
        self.assertEqual(steps["lvs"]["status"], "mismatch")
        self.assertEqual(steps["lvs"]["errors"], lvs_errors)
        self.assertEqual(steps["drc"]["status"], "clean")
        self.assertEqual(steps["drc"]["violations"], 0)
        self.assertEqual(steps["pin-geometry-probe"]["isolated_input_masters"],
                         isolated_masters)

    def test_m4_outcome_is_the_recorded_bounded_finding(self):
        # Two baseline opens cleared and inv_12_0 opened. Three inputs were
        # open in the trial and LVS reported 31 errors (baseline 14).
        self.assert_recorded_outcome("m4-strap-offset-0p0", [
            "gf180mcu_fd_sc_mcu9t5v0__clkinv_12_0",
            "gf180mcu_fd_sc_mcu9t5v0__inv_12_0",
            "gf180mcu_fd_sc_mcu9t5v0__inv_8_0",
        ], 31, ["clkinv_12", "inv_12", "inv_8"])

    def test_m5_outcome_is_the_recorded_bounded_finding(self):
        # This setting reproduced the baseline opens, LVS count and clean
        # DRC. The four locations retained the same local M5 strap geometry.
        self.assert_recorded_outcome("m5-strap-offset-0p0",
                                     [name for name, _ in EXPECT_OPEN_INPUTS],
                                     14, ["clkinv_12", "clkinv_16", "inv_8"])

    def test_m5_preserved_local_strap_geometry_at_the_open_inputs(self):
        baseline = geometry_record(PHASE_A_EXT)
        trial = geometry_record(TRIALS / "ext_mem_instr" / "m5-strap-offset-0p0")
        centers = baseline["provenance"]["pdn_strap_centers_um"]["M5"]
        self.assertEqual(len(centers), 24)
        self.assertEqual(trial["provenance"]["pdn_strap_centers_um"]["M5"],
                         [10.08, *centers])

        def measurements(record):
            # Match the four physical sites by master and placed origin.
            return {
                (master["master"], tuple(inst["origin_um"])):
                    (inst["over"]["nearest_m5_strap_center_um"],
                     inst["over"]["m5_strap_overlap"])
                for master in record["masters"]
                if master["isolated_inputs_from_connectivity"]
                for inst in master["instances"]
            }

        base_sites = measurements(baseline)
        self.assertEqual(len(base_sites), 4)
        self.assertEqual(measurements(trial), base_sites)


# #827 -- the relative-argv convention #826 established for the
# `pin_geometry_probe.py` launch in `trial.py`: the probe records its argv as
# given, so running from the trial directory (`cwd=tdir`) under bare names
# keeps absolute host paths out of a produced record's `provenance.argv`.
# #881 -- the full flow and --rerun-geometry share one launcher, so the
# launch is stated once (PROBE_CALL_SITES) and both paths are checked
# through it with `subprocess.run` mocked (T1PhysicalTrialProbeLaunch).
TRIAL_PY = BASE / "trial.py"
PROBE_SCRIPT = "pin_geometry_probe.py"
PROBE_PATH_FLAGS = ("--stream", "--out", "--conn")
PROBE_CALL_SITES = 1  # the launcher the full flow and --rerun-geometry share
# The launcher as of 32e7c566, before #826 made it relative: cwd=ROOT and
# str(tdir / ...) values, applied to the shared launch by the control below.
PRE_826_LAUNCH_REWRITES = (
    ("cwd=tdir, capture_output=True", "cwd=ROOT, capture_output=True"),
    ('f"{group}.gds.gz"', 'str(tdir / f"{group}.gds.gz")'),
    ('"pin_geometry_probe.json"', 'str(tdir / "pin_geometry_probe.json")'),
    ('"open_pin_probe.json"', 'str(tdir / "open_pin_probe.json")'),
)
TRIAL_GROUP = "ext_mem_instr"  # the group the #804 trials run on


def _argv_list(call):
    """The call's argv when it is a list literal (positional or `args=`)."""
    if call.args and isinstance(call.args[0], ast.List):
        return call.args[0]
    return next((k.value for k in call.keywords
                 if k.arg == "args" and isinstance(k.value, ast.List)), None)


def probe_calls(tree):
    """Every call in `tree`, in source order, whose argv list literal names
    the probe script."""
    found = [c for c in ast.walk(tree) if isinstance(c, ast.Call)
             and _argv_list(c) is not None and any(
                 PROBE_SCRIPT in ast.unparse(e) for e in _argv_list(c).elts)]
    return sorted(found, key=lambda c: (c.lineno, c.col_offset))


def _name_problem(node):
    """Why `node` is not a bare relative file name, or None when it is one:
    a string constant or an f-string of constants and bare names, neither
    rooted at `/`."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return "is an absolute path" if node.value.startswith("/") else None
    if isinstance(node, ast.JoinedStr):
        first = node.values[0]
        if isinstance(first, ast.Constant) and first.value.startswith("/"):
            return "is an absolute path"
        for part in node.values:
            if (isinstance(part, ast.FormattedValue)
                    and not isinstance(part.value, ast.Name)):
                return "is an f-string of something other than a bare name"
        return None
    if isinstance(node, ast.Call) and ast.unparse(node.func) == "str":
        return "is a str(...) path expression"
    return "is not a string constant or f-string"


def probe_argv_problems(source):
    """(#827) Every way the `pin_geometry_probe.py` calls in
    `signoff/t1-physical/trial.py` depart from the relative-argv convention
    (#826), as a list of strings -- so the live negative controls re-audit the
    pre-#826 shape with the same code the positive test runs. Exactly
    PROBE_CALL_SITES calls whose argv list names the probe; each runs with
    `cwd=tdir`, and the value after each of --stream, --out and --conn is a
    bare relative name. A call whose argv is not a list literal is invisible
    here and shows only if it displaces a visible one (the count drops).
    Proves the invocation shape only, never that a produced record is
    host-neutral."""
    v = []
    sites = probe_calls(ast.parse(source))
    if len(sites) != PROBE_CALL_SITES:
        v.append(f"found {len(sites)} {PROBE_SCRIPT} call sites, want "
                 f"{PROBE_CALL_SITES}")
    for call in sites:
        where = f"line {call.lineno}"
        cwd = {k.arg: k.value for k in call.keywords if k.arg}.get("cwd")
        if not isinstance(cwd, ast.Name) or cwd.id != "tdir":
            shown = "absent" if cwd is None else ast.unparse(cwd)
            v.append(f"{where}: cwd={shown}, want cwd=tdir")
        elts = _argv_list(call).elts
        for flag in PROBE_PATH_FLAGS:
            hits = [i for i, e in enumerate(elts)
                    if isinstance(e, ast.Constant) and e.value == flag]
            if not hits:
                v.append(f"{where}: no {flag} argument")
            for i in hits:
                if i + 1 == len(elts):
                    v.append(f"{where}: {flag} has no value")
                    continue
                problem = _name_problem(elts[i + 1])
                if problem:
                    v.append(f"{where}: {flag} value "
                             f"{ast.unparse(elts[i + 1])} {problem}")
    return v


def launch_segment(source):
    """The source text of `source`'s single probe launch."""
    return ast.get_source_segment(source, probe_calls(ast.parse(source))[0])


def rewrite_launch(source, *rewrites):
    """`source` with each (old, new) pair applied once inside its probe
    launch and nowhere else; a pair not matching exactly once there is an
    error, never a silent no-op."""
    segment = launch_segment(source)
    for old, new in rewrites:
        if segment.count(old) != 1:
            raise AssertionError(f"{old!r} found {segment.count(old)} times "
                                 f"in the probe launch, want once")
        segment = segment.replace(old, new)
    return source.replace(launch_segment(source), segment, 1)


class T1PhysicalTrialProbeArgv(unittest.TestCase):
    """#827: `trial.py` invokes `pin_geometry_probe.py` under relative
    argv from the trial directory (#826), through one launcher shared by
    both trial paths (#881), checked live at the source level."""

    def test_probe_calls_run_from_trial_dir_under_relative_names(self):
        """Proves only the *invocation shape* of the one
        `pin_geometry_probe.py` launch in `signoff/t1-physical/trial.py`
        (#815 AC1, promoted from a one-shot grep): `cwd=tdir` and bare
        `--stream` / `--out` / `--conn` names. It proves only that shape --
        never that a produced record is host-neutral, which needs a real
        trial. Static: no OpenROAD, PDK, klt or network."""
        self.assertEqual(probe_argv_problems(TRIAL_PY.read_text()), [])

    def test_negative_control_pre826_absolute_argv_is_rejected(self):
        # The shared launch rewritten as the 32e7c566 call site, before
        # #826: cwd=ROOT and str(tdir / ...) values. The checker must name
        # the working-directory defect and all three path defects.
        bad = probe_argv_problems(
            rewrite_launch(TRIAL_PY.read_text(), *PRE_826_LAUNCH_REWRITES))
        self.assertEqual(len(bad), 4, bad)
        self.assertEqual(sum("cwd=ROOT, want cwd=tdir" in x for x in bad), 1)
        for flag in PROBE_PATH_FLAGS:
            self.assertEqual(
                sum(f"{flag} value str(tdir / " in x for x in bad), 1, bad)

    def test_negative_control_added_call_site_fails_the_count(self):
        # A second, well-formed launch changes nothing but the count: the
        # pre-#881 shape, one launch copied into each trial path.
        src = TRIAL_PY.read_text()
        self.assertEqual(
            probe_argv_problems(src + "\n" + launch_segment(src) + "\n"),
            [f"found 2 {PROBE_SCRIPT} call sites, want {PROBE_CALL_SITES}"])

    def test_negative_control_each_non_relative_form_is_rejected(self):
        # The known-good launch with one defect introduced at a time: each
        # form is rejected, and only for its own defect.
        for old, new, want in (
                ('f"{group}.gds.gz"', '"/home/ubuntu/trial/x.gds.gz"',
                 "is an absolute path"),
                ('"pin_geometry_probe.json"',
                 'tdir / "pin_geometry_probe.json"',
                 "is not a string constant or f-string"),
                ('f"{group}.gds.gz"', 'f"{tdir / group}.gds.gz"',
                 "is an f-string of something other than a bare name"),
                ('"--conn"', '"--input"', "no --conn argument")):
            bad = probe_argv_problems(
                rewrite_launch(TRIAL_PY.read_text(), (old, new)))
            self.assertEqual(len(bad), 1, (new, bad))
            self.assertIn(want, bad[0])


class T1PhysicalTrialProbeLaunch(unittest.TestCase):
    """#881: both `trial.py` paths (the full flow and --rerun-geometry)
    launch `pin_geometry_probe.py` once, with the same argv, working
    directory and options -- `trial.py` run from a scratch tree with klt,
    the connectivity probe and `subprocess.run` mocked. Proves the launch
    shape only: no probe, klt, PDK or P&R runs, and nothing about a produced
    record."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        self.base = self.root / "signoff" / "t1-physical"
        self.base.mkdir(parents=True)
        for name in ("trial.py", "regen.py", "open_pin_probe.py"):
            shutil.copyfile(BASE / name, self.base / name)
        shutil.copyfile(ROOT / "signoff/requirements.txt",
                        self.root / "signoff/requirements.txt")
        (self.base / TRIAL_GROUP).mkdir()
        shutil.copyfile(BASE / TRIAL_GROUP / "request.json",
                        self.base / TRIAL_GROUP / "request.json")
        self.tdir = self.base / "trials" / TRIAL_GROUP / "probe-launch"
        (self.tdir / ".klt" / "place-and-route").mkdir(parents=True)
        for name in (f"{TRIAL_GROUP}.gds", f"{TRIAL_GROUP}.v"):
            (self.tdir / ".klt" / "place-and-route" / name).write_text("x")
        (self.tdir / "open_pin_probe.json").write_text(json.dumps({
            "findings": [], "summary": {"single_pin_nets": 0},
            "pins_examined": {"input": 1}}))
        self.launches = []
        self.klt_verbs = []

    def fake_run(self, cmd, **kwargs):
        if cmd[0] == "uvx":
            self.klt_verbs.append(cmd[4])
            return subprocess.CompletedProcess(cmd, 0, "{}", "")
        self.assertEqual(cmd[0], sys.executable, cmd)
        self.assertTrue(cmd[1].endswith(PROBE_SCRIPT), cmd)
        self.launches.append((
            cmd, kwargs.get("cwd"),
            {**{k: v for k, v in kwargs.items() if k not in ("cwd", "env")},
             "env is os.environ": kwargs.get("env") is os.environ}))
        (self.tdir / "pin_geometry_probe.json").write_text(json.dumps(
            {"summary": {"masters_with_isolated_inputs": []}}))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def invoke(self, *flags, setting="seed=2"):
        argv = [str(self.base / "trial.py"), TRIAL_GROUP, "probe-launch",
                "--set", setting, *flags]
        fake_probe = types.SimpleNamespace(probe=lambda *a, **k: None)
        with patch.object(sys, "argv", argv), \
                patch.object(sys, "path", list(sys.path)), \
                patch.dict(sys.modules, {"open_pin_probe": fake_probe}), \
                patch.dict(os.environ, {"PDK_ROOT": "/nonexistent"}), \
                patch("subprocess.run", side_effect=self.fake_run):
            runpy.run_path(str(self.base / "trial.py"), run_name="__main__")

    def assert_one_launch(self):
        self.assertEqual(len(self.launches), 1, self.launches)
        self.assertEqual(self.launches[0], (
            [sys.executable, str(self.base / PROBE_SCRIPT), TRIAL_GROUP,
             "--stream", f"{TRIAL_GROUP}.gds.gz", "--out",
             "pin_geometry_probe.json", "--conn", "open_pin_probe.json"],
            self.tdir,
            {"capture_output": True, "text": True,
             "env is os.environ": True}))

    def test_both_paths_launch_the_probe_identically_from_the_trial_dir(self):
        self.invoke()
        self.assert_one_launch()
        self.assertEqual(self.klt_verbs, ["place-and-route", "drc", "lvs"])
        full = self.launches[0]
        self.launches.clear()
        self.invoke("--rerun-geometry")
        self.assertEqual(self.klt_verbs, ["place-and-route", "drc", "lvs"])
        self.assert_one_launch()
        self.assertEqual(self.launches[0], full)
        run = json.loads((self.tdir / "run.json").read_text())
        self.assertEqual([c["step"] for c in run["commands"]].count(
            "pin-geometry-probe"), 2)

    def test_repair_and_resume_preserve_a_pre_adoption_request(self):
        # The archived request predates the adopted placement_density.
        archived = (BASE / "trials" / TRIAL_GROUP / "m4-strap-offset-0p0"
                    / "request.json").read_bytes()
        self.assertNotIn("placement_density", json.loads(archived))
        request = self.tdir / "request.json"
        request.write_bytes(archived)
        (self.tdir / f"{TRIAL_GROUP}.gds.gz").write_bytes(b"x")
        (self.tdir / "run.json").write_text(
            json.dumps({"commands": [], "steps": {}}))
        setting = "power.straps.1.offset_um=0.0"
        self.invoke("--rerun-geometry", setting=setting)
        self.assertEqual(request.read_bytes(), archived)
        self.assert_one_launch()
        self.launches.clear()
        run = (self.tdir / "run.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "differs from the --set"):
            self.invoke("--resume-pnr", setting=setting)
        self.assertEqual(request.read_bytes(), archived)
        self.assertEqual((self.tdir / "run.json").read_bytes(), run)
        self.assertEqual((self.launches, self.klt_verbs), ([], []))

    def test_negative_control_mutated_launch_fails_the_shape_check(self):
        # The shared launch with #826 undone (cwd=ROOT, absolute names) is
        # still one launch the full flow runs; the shape check must
        # reject it.
        (self.base / "trial.py").write_text(rewrite_launch(
            TRIAL_PY.read_text(), *PRE_826_LAUNCH_REWRITES))
        self.invoke()
        self.assertEqual(len(self.launches), 1)
        with self.assertRaises(AssertionError):
            self.assert_one_launch()


# #911 -- the LVS request (schema, engine, deck, abstract-cell pattern,
# reference form and library, supply aliases, portable paths) is one
# definition, `regen.lvs_request`, that the group flow, the bounded trials
# and the tie-cell control all write; each caller names its own stream and
# reference netlist relative to its own request file. The committed
# lvs.request.json artifacts are the expected bytes, and the inputs below
# are what each caller passes -- stated here, never read from the builder.
LVS_REQUEST_INPUTS = {
    "control_top": ("control_top", "control_top.gds", "control_top.v"),
    "ext_mem_instr": ("ext_mem_instr", "ext_mem_instr.gds", "ext_mem_instr.v"),
    "reverb1_core": ("reverb1_core", "reverb1_core.gds", "reverb1_core.v"),
    "wavetable_core": ("wavetable_core", "wavetable_core.gds", "wavetable_core.v"),
    "baselines/ext_mem_instr/klt-0.8.0":
        ("ext_mem_instr", "ext_mem_instr.gds", "ext_mem_instr.v"),
    "trials/ext_mem_instr/m4-strap-offset-0p0":
        ("ext_mem_instr", "ext_mem_instr.gds", "ext_mem_instr.v"),
    f"trials/ext_mem_instr/{DENSITY_TRIAL}":
        ("ext_mem_instr", "ext_mem_instr.gds", "ext_mem_instr.v"),
    "trials/ext_mem_instr/m5-strap-offset-0p0":
        ("ext_mem_instr", "ext_mem_instr.gds", "ext_mem_instr.v"),
    "negative-control":
        ("wavetable_core", ".work/wavetable_core.gds", ".work/wavetable_core.v"),
}
LVS_SCRIPTS = (("regen.py", "check_group", "lvs_request"),
               ("trial.py", "main", "regen.lvs_request"),
               ("negative-control/regen.py", "main", "flow.lvs_request"))
LVS_CONTROL = "negative-control"
LVS_LOCAL_GROUP = "wavetable_core"
LVS_TRIAL_SLUG = "lvs-request"
KLT_PINS = ((ROOT / "signoff" / "requirements.txt").read_text().strip(),
            f"klayout-tools=={ERC_KLT}")


def lvs_request_definition_problems(sources):
    """(#911) Every way the three physical-flow scripts stop building the
    LVS request from the one definition, as strings: the request schema
    literal anywhere but regen.py's `lvs_request`, or one of the three
    callers that no longer calls it. `sources` maps each script's path
    under signoff/t1-physical/ to its text; static, it runs nothing."""
    v = []
    for rel, caller, build in LVS_SCRIPTS:
        tree = ast.parse(sources[rel])
        literals = sum(isinstance(n, ast.Constant)
                       and n.value == "klt.lvs.request/1" for n in ast.walk(tree))
        want = 1 if rel == "regen.py" else 0
        if literals != want:
            v.append(f"{rel}: {literals} klt.lvs.request/1 literals, want {want}")
        fn = next(n for n in tree.body
                  if isinstance(n, ast.FunctionDef) and n.name == caller)
        calls = {ast.unparse(c.func) for c in ast.walk(fn)
                 if isinstance(c, ast.Call)}
        if build not in calls:
            v.append(f"{rel}: {caller} does not build the request with {build}")
    return v


class T1PhysicalLVSRequest(unittest.TestCase):
    """#911: the group flow, the bounded trial and the tie-cell control each
    run from a scratch tree with `subprocess.run` stubbed, and each writes
    the committed `lvs.request.json` bytes and hands that file to `klt lvs`
    naming its own inputs. Proves the request and its invocation only: no
    klt, PDK, P&R, LVS or network runs, nothing about a produced report."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        self.base = self.root / "signoff" / "t1-physical"
        (self.base / LVS_CONTROL).mkdir(parents=True)
        for name in ("regen.py", "trial.py", "open_pin_probe.py",
                     f"{LVS_CONTROL}/regen.py"):
            shutil.copyfile(BASE / name, self.base / name)
        shutil.copyfile(ROOT / "signoff/requirements.txt",
                        self.root / "signoff/requirements.txt")
        for group, names in (
                (LVS_LOCAL_GROUP, ("wavetable_core.gds.gz", "wavetable_core.v")),
                (BATCH_GROUP, ("reverb1_core.v",
                               "drc.report.json.gz", "exit_status.json")),
                (TRIAL_GROUP, ("request.json",))):
            (self.base / group).mkdir()
            for name in names:
                shutil.copyfile(BASE / group / name, self.base / group / name)
        copy_stream_fixture(BATCH_GROUP, self.base / BATCH_GROUP)
        self.calls = []
        self.lvs_inputs = []
        self.lvs_netlists = []

    def fake_run(self, cmd, **kwargs):
        """Every tool call: records argv and working directory; answers with
        the smallest report each caller accepts. `place-and-route` leaves a
        stream and netlist beside its request; `lvs` reads the request it was
        handed and grades the reference netlist it names -- the tie-cell
        mutation is a mismatch (exit 3), anything else a match."""
        cmd = [str(a) for a in cmd]
        cwd = pathlib.Path(kwargs["cwd"])
        self.calls.append((cmd, cwd))
        if cmd[0] == sys.executable:  # trial.py's geometry-probe launch
            (cwd / "pin_geometry_probe.json").write_text(json.dumps(
                {"summary": {"masters_with_isolated_inputs": []}}))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        self.assertEqual(cmd[:2], ["uvx", "--from"], cmd)
        self.assertIn(cmd[2], KLT_PINS, cmd)
        self.assertEqual(kwargs["env"]["PDK"], "gf180mcuD")
        self.assertTrue(kwargs["capture_output"] and kwargs["text"], cmd)
        if cmd[3] == "python":  # the control's sliver builder
            return subprocess.CompletedProcess(cmd, 0, "", "")
        self.assertEqual(cmd[3], "klt")
        verb, arg = cmd[4], cwd / cmd[5]
        report, rc = {}, 0
        if verb == "place-and-route":
            top = json.loads(arg.read_text())["hdl_toplevel"]
            out = arg.parent / ".klt" / "place-and-route"
            out.mkdir(parents=True, exist_ok=True)
            for suffix in (".gds", ".v"):
                (out / (top + suffix)).write_text("x")
        elif verb == "drc":
            report = {"status": "clean", "violation_count": 0}
        elif verb == "lvs":
            request = json.loads(arg.read_text())
            layout = request["layout"]["file"]
            netlist = request["reference"]["netlist"]
            for name in (layout, netlist):
                self.assertTrue((arg.parent / name).is_file(), (arg, name))
            text = (arg.parent / netlist).read_text()
            mutation = json.loads((NC / "mutation.json").read_text())["to"]
            mismatch = mutation in text
            self.lvs_inputs.append((layout, netlist,
                                    "mismatch" if mismatch else "match"))
            self.lvs_netlists.append(text)
            report = {"status": "mismatch" if mismatch else "match"}
            rc = 3 if mismatch else 0
        elif verb == "erc":
            report = {"provenance": {"klt_version": ERC_KLT}, "coverage": {}}
        else:
            self.fail(f"unexpected tool call: {cmd}")
        return subprocess.CompletedProcess(cmd, rc, json.dumps(report), "")

    def invoke(self, script, *args):
        """Run one scratch-tree entry point as `python3 <script> <args>` with
        the tools stubbed and the recordings cleared; the trial's
        connectivity probe is a no-op. The scripts' own `sys.path` inserts
        and `regen` / `open_pin_probe` imports are undone on exit, so every
        run resolves the scratch copies."""
        fake_probe = types.SimpleNamespace(probe=lambda *a, **k: None)
        self.calls, self.lvs_inputs, self.lvs_netlists = [], [], []
        with patch.object(sys, "argv", [str(script), *args]), \
                patch.object(sys, "path", list(sys.path)), \
                patch.dict(sys.modules), \
                patch.dict(os.environ, {"PDK_ROOT": "/nonexistent"}), \
                patch("subprocess.run", side_effect=self.fake_run):
            sys.modules.pop("regen", None)
            sys.modules.pop("open_pin_probe", None)
            sys.modules["open_pin_probe"] = fake_probe
            runpy.run_path(str(script), run_name="__main__")

    def klt_verbs(self):
        return [c[4] for c, _ in self.calls if c[3] == "klt"]

    def request_problems(self, got_rel, want_rel, verdict):
        """Everything wrong with the scratch tree's `<got_rel>/
        lvs.request.json` and the `klt lvs` call that consumed it, as
        strings: not the committed `<want_rel>/lvs.request.json` bytes; not
        handed to klt exactly once, by that path, from the scratch root; or
        it compared a layout / reference / verdict other than the committed
        paths and the expected one."""
        want_bytes = (BASE / want_rel / "lvs.request.json").read_bytes()
        want = json.loads(want_bytes)
        want_inputs = [(want["layout"]["file"], want["reference"]["netlist"],
                        verdict)]
        v = []
        if (self.base / got_rel / "lvs.request.json").read_bytes() != want_bytes:
            v.append(f"{got_rel}: lvs.request.json is not the committed bytes")
        want_calls = [(["uvx", "--from", KLT_PINS[0], "klt", "lvs",
                        f"signoff/t1-physical/{got_rel}/lvs.request.json",
                        "--format", "json"], self.root)]
        lvs_calls = [(c, cwd) for c, cwd in self.calls
                     if c[3:5] == ["klt", "lvs"]]
        if lvs_calls != want_calls:
            v.append(f"{got_rel}: klt lvs was handed {lvs_calls}, want "
                     f"exactly {want_calls}")
        if self.lvs_inputs != want_inputs:
            v.append(f"{got_rel}: klt lvs compared {self.lvs_inputs}, want "
                     f"{want_inputs}")
        return v

    def assert_request(self, got_rel, want_rel, verdict):
        self.assertEqual(self.request_problems(got_rel, want_rel, verdict), [])

    def test_one_builder_reproduces_the_committed_requests(self):
        build = runpy.run_path(str(BASE / "regen.py"))["lvs_request"]
        self.assertEqual(len(LVS_REQUEST_INPUTS), 9)
        for rel, (top, layout, netlist) in LVS_REQUEST_INPUTS.items():
            with self.subTest(rel):
                self.assertEqual(
                    json.dumps(build(top, layout, netlist), indent=2) + "\n",
                    (BASE / rel / "lvs.request.json").read_text())

    def test_the_request_is_built_in_one_place(self):
        sources = {rel: (BASE / rel).read_text() for rel, _, _ in LVS_SCRIPTS}
        self.assertEqual(lvs_request_definition_problems(sources), [])

    def test_negative_control_reinstated_request_literal_is_rejected(self):
        # The pre-#911 shape, trial.py carrying its own copy of the request:
        # the definition check must name the literal and the lost call.
        sources = {rel: (BASE / rel).read_text() for rel, _, _ in LVS_SCRIPTS}
        call = 'regen.lvs_request(group, f"{group}.gds", f"{group}.v")'
        self.assertEqual(sources["trial.py"].count(call), 1)
        sources["trial.py"] = sources["trial.py"].replace(
            call, '{"schema": "klt.lvs.request/1"}')
        self.assertEqual(lvs_request_definition_problems(sources), [
            "trial.py: 1 klt.lvs.request/1 literals, want 0",
            "trial.py: main does not build the request with regen.lvs_request"])

    def test_local_regeneration_writes_the_committed_request(self):
        self.invoke(self.base / "regen.py", LVS_LOCAL_GROUP)
        self.assert_request(LVS_LOCAL_GROUP, LVS_LOCAL_GROUP, "match")
        self.assertEqual(self.klt_verbs(), ["place-and-route", "drc", "lvs", "erc"])

    def test_checks_only_recovery_writes_the_committed_request(self):
        # --checks-only --reuse-drc on the committed reverb1_core stream and
        # DRC record: no P&R and no DRC run; LVS gets the group's request.
        self.invoke(self.base / "regen.py", BATCH_GROUP,
                    "--checks-only", "--reuse-drc")
        self.assert_request(BATCH_GROUP, BATCH_GROUP, "match")
        self.assertEqual(self.klt_verbs(), ["lvs", "erc"])
        self.assertFalse((self.base / BATCH_GROUP / f"{BATCH_GROUP}.gds").exists())

    def test_trial_writes_the_committed_request_from_its_own_directory(self):
        # The trial request lives under trials/<group>/<slug>/ and still
        # names the bare stream and netlist beside it, as the committed
        # ext_mem_instr trials do.
        tdir = self.base / "trials" / TRIAL_GROUP / LVS_TRIAL_SLUG
        tdir.mkdir(parents=True)
        (tdir / "open_pin_probe.json").write_text(json.dumps({
            "findings": [], "summary": {"single_pin_nets": 0},
            "pins_examined": {"input": 1}}))
        self.invoke(self.base / "trial.py", TRIAL_GROUP, LVS_TRIAL_SLUG,
                    "--set", "seed=2")
        self.assert_request(f"trials/{TRIAL_GROUP}/{LVS_TRIAL_SLUG}",
                            "trials/ext_mem_instr/m5-strap-offset-0p0", "match")
        self.assertEqual(self.klt_verbs(), ["place-and-route", "drc", "lvs"])

    def test_control_writes_the_committed_request_on_the_staged_work_paths(self):
        self.invoke(self.base / LVS_CONTROL / "regen.py")
        self.assert_request(LVS_CONTROL, LVS_CONTROL, "mismatch")
        # the reference klt graded is the re-derived tie-cell mutation,
        # staged under .work/ for the call and removed afterwards
        self.assertEqual(self.lvs_netlists, [mutated_netlist()])
        self.assertEqual(json.loads(
            (self.base / LVS_CONTROL / "exit_status.json").read_text()),
            {"drc": 0, "lvs": 3})
        self.assertFalse((self.base / LVS_CONTROL / ".work").exists())

    def test_negative_control_clean_reference_is_rejected(self):
        # Just the control's reference redirected to the unmutated netlist:
        # what klt compared is no longer the staged mutation (a match) and
        # the request is no longer the committed control's -- and nothing
        # else, the request still reaches klt by the same path. Restored,
        # the same check passes.
        script = self.base / LVS_CONTROL / "regen.py"
        src = script.read_text()
        old = '".work/wavetable_core.v"'
        self.assertEqual(src.count(old), 1)
        script.write_text(src.replace(old, '"../wavetable_core/wavetable_core.v"'))
        self.invoke(script)
        bad = self.request_problems(LVS_CONTROL, LVS_CONTROL, "mismatch")
        self.assertEqual(bad, [
            f"{LVS_CONTROL}: lvs.request.json is not the committed bytes",
            f"{LVS_CONTROL}: klt lvs compared [('.work/wavetable_core.gds', "
            "'../wavetable_core/wavetable_core.v', 'match')], want "
            "[('.work/wavetable_core.gds', '.work/wavetable_core.v', "
            "'mismatch')]"])
        self.assertNotEqual(self.lvs_netlists, [mutated_netlist()])
        script.write_text(src)
        self.invoke(script)
        self.assert_request(LVS_CONTROL, LVS_CONTROL, "mismatch")


# #907 -- the pinned-klt launch (the `uvx --from <pin> klt` command, the
# `PDK` override, the text capture and the working directory) is one
# definition, `regen.klt`, that the group regeneration, the bounded trial and
# the connectivity probe all come through. Each launch is stated below as
# (argv after `klt`, klt version, working directory) and every entry point is
# run from a scratch tree with `subprocess.run` stubbed (T1PhysicalKltLaunch).
KLT_LAUNCH_SCRIPTS = ("regen.py", "trial.py", "open_pin_probe.py")
# (script, the function that must launch through regen.klt)
KLT_LAUNCH_CALLERS = (("trial.py", "main"), ("open_pin_probe.py", "probe"))
# The top-level functions of each script that may hold a `subprocess.run`:
# the launcher itself, and trial.py's Python geometry-probe launch (#881),
# which is not a klt one.
KLT_SUBPROCESS_RUNS = {"regen.py": ["klt"],
                       "trial.py": ["launch_geometry_probe"],
                       "open_pin_probe.py": []}
PHYS = "signoff/t1-physical"
FLOW_PDK = "gf180mcuD"
FLOW_KLT = KLT_PINS[0]
ERC_KLT_PIN = KLT_PINS[1]
# regen.PNR_BATCH_KLT: the per-group override the batch P&R runs under
BATCH_KLT = "klayout-tools==0.10.9"
KLT_SLUG = "klt-launch"
KLT_GROUP_DIR = f"{PHYS}/{TRIAL_GROUP}"
KLT_TRIAL_DIR = f"{PHYS}/trials/{TRIAL_GROUP}/{KLT_SLUG}"
ROOT_CWD = "<root>"
EXTRACT_ARGV = [
    "extract", f"{TRIAL_GROUP}.gds", "--deck", "gf180mcu", "--top",
    TRIAL_GROUP, "--abstract-cells", "gf180mcu_fd_sc_mcu9t5v0__*", "-o",
    f"{TRIAL_GROUP}.probe.spice", "--format", "json"]
LOCAL_LAUNCHES = [
    (["place-and-route", f"{KLT_GROUP_DIR}/request.json", "--pdk", FLOW_PDK,
      "--format", "json"], FLOW_KLT, ROOT_CWD),
    (["drc", f"{KLT_GROUP_DIR}/{TRIAL_GROUP}.gds", "--deck", "gf180mcu",
      "--pdk", FLOW_PDK, "--format", "json"], FLOW_KLT, ROOT_CWD),
    (["lvs", f"{KLT_GROUP_DIR}/lvs.request.json", "--format", "json"],
     FLOW_KLT, ROOT_CWD),
    (["erc", f"{KLT_GROUP_DIR}/{TRIAL_GROUP}.gds", f"{PHYS}/erc-supply-spec.json",
      "--top", TRIAL_GROUP, "--pdk", "gf180mcu", "--format", "json"],
     ERC_KLT_PIN, ROOT_CWD),
]
BATCH_REQUEST = f"{PHYS}/{BATCH_GROUP}/.klt/batch/request.json"
BATCH_MANIFEST = (f"{PHYS}/{BATCH_GROUP}/.klt/batch/.klt/place-and-route"
                  "/par-submit.json")
BATCH_SUBMIT = ["place-and-route", BATCH_REQUEST, "--pdk", FLOW_PDK,
                "--backend", "batch", "--format", "json"]
BATCH_LAUNCHES = [
    ([*BATCH_SUBMIT, "--submit-only"], BATCH_KLT, ROOT_CWD),
    ([*BATCH_SUBMIT, "--attach", BATCH_MANIFEST], BATCH_KLT, ROOT_CWD),
    (["drc", f"{PHYS}/{BATCH_GROUP}/{BATCH_GROUP}.gds", "--deck", "gf180mcu",
      "--pdk", FLOW_PDK, "--format", "json"], FLOW_KLT, ROOT_CWD),
    (["lvs", f"{PHYS}/{BATCH_GROUP}/lvs.request.json", "--format", "json"],
     FLOW_KLT, ROOT_CWD),
    (["erc", f"{PHYS}/{BATCH_GROUP}/{BATCH_GROUP}.gds",
      f"{PHYS}/erc-supply-spec.json", "--top", BATCH_GROUP, "--pdk",
      "gf180mcu", "--format", "json"], ERC_KLT_PIN, ROOT_CWD),
]
PROBE_LAUNCHES = [(EXTRACT_ARGV, FLOW_KLT, KLT_GROUP_DIR)]
TRIAL_LAUNCHES = [
    (["place-and-route", f"{KLT_TRIAL_DIR}/request.json", "--pdk", FLOW_PDK,
      "--format", "json"], FLOW_KLT, ROOT_CWD),
    (["drc", f"{KLT_TRIAL_DIR}/{TRIAL_GROUP}.gds", "--deck", "gf180mcu",
      "--pdk", FLOW_PDK, "--format", "json"], FLOW_KLT, ROOT_CWD),
    (["lvs", f"{KLT_TRIAL_DIR}/lvs.request.json", "--format", "json"],
     FLOW_KLT, ROOT_CWD),
    (EXTRACT_ARGV, FLOW_KLT, KLT_TRIAL_DIR),
]
GEOMETRY_ARGV = [TRIAL_GROUP, "--stream", f"{TRIAL_GROUP}.gds.gz", "--out",
                 "pin_geometry_probe.json", "--conn", "open_pin_probe.json"]
# The stubbed `klt extract` output: two masters, one single-pin input net
# (inv_1/I) and one single-pin tie output (tie_0/Z); the top's own ports are
# excluded as the probe excludes them.
STUB_SPICE = f"""* stub klt extract output
.SUBCKT {TRIAL_GROUP} clk rst
Xinv_0 $1 clk gf180mcu_fd_sc_mcu9t5v0__inv_1
Xinv_1 $2 $1 gf180mcu_fd_sc_mcu9t5v0__inv_1
Xtie_0 $3 gf180mcu_fd_sc_mcu9t5v0__tieh
.ENDS {TRIAL_GROUP}
.SUBCKT gf180mcu_fd_sc_mcu9t5v0__inv_1 I ZN
.ENDS gf180mcu_fd_sc_mcu9t5v0__inv_1
.SUBCKT gf180mcu_fd_sc_mcu9t5v0__tieh Z
.ENDS gf180mcu_fd_sc_mcu9t5v0__tieh
"""
STUB_FINDINGS = [
    {"instance": "inv_1", "pin": "I", "net": "$2",
     "master": "gf180mcu_fd_sc_mcu9t5v0__inv_1", "master_instances": 2,
     "direction": None},
    {"instance": "tie_0", "pin": "Z", "net": "$3",
     "master": "gf180mcu_fd_sc_mcu9t5v0__tieh", "master_instances": 1,
     "direction": None},
]
STUB_SPICE_SHA = "sha256:" + sha(STUB_SPICE.encode())
# The scratch group directory starts with the committed request, packed
# stream and P&R report; the P&R report's single-pin markers (46) are what the
# standalone record's corroboration block reads.
GROUP_INPUTS = ["ext_mem_instr.gds.gz", "pnr.report.json.gz", "request.json"]


def klt_launcher_problems(sources):
    """(#907) Every way the three physical-flow scripts stop launching klt
    through the one definition, `regen.klt`, as strings: a `uvx` command
    literal outside regen.py, a `subprocess.run` outside the functions that
    may hold one, a launcher whose `cwd` does not default to the repository
    root, a caller that no longer calls `regen.klt`, or a connectivity probe
    that takes its recorded pin from anywhere but the launcher's module.
    `sources` maps each script's path under signoff/t1-physical/ to its
    text; static, it runs nothing."""
    v = []
    for rel in KLT_LAUNCH_SCRIPTS:
        tree = ast.parse(sources[rel])
        uvx = sum(isinstance(n, ast.Constant) and n.value == "uvx"
                  for n in ast.walk(tree))
        want = 1 if rel == "regen.py" else 0
        if uvx != want:
            v.append(f'{rel}: {uvx} "uvx" literals, want {want}')
        runs = [fn.name for fn in tree.body
                if isinstance(fn, ast.FunctionDef) and any(
                    isinstance(c, ast.Call)
                    and ast.unparse(c.func) == "subprocess.run"
                    for c in ast.walk(fn))]
        if runs != KLT_SUBPROCESS_RUNS[rel]:
            v.append(f"{rel}: subprocess.run in {runs}, want "
                     f"{KLT_SUBPROCESS_RUNS[rel]}")
    tree = ast.parse(sources["regen.py"])
    klt = next(n for n in tree.body
               if isinstance(n, ast.FunctionDef) and n.name == "klt")
    defaults = {x.arg: d for x, d in zip(
        klt.args.args[len(klt.args.args) - len(klt.args.defaults):],
        klt.args.defaults) if d}
    defaults.update({x.arg: d for x, d in
                      zip(klt.args.kwonlyargs, klt.args.kw_defaults) if d})
    cwd = defaults.get("cwd")
    if not isinstance(cwd, ast.Name) or cwd.id != "ROOT":
        shown = ast.unparse(cwd) if cwd is not None else None
        v.append(f"regen.py: klt cwd defaults to {shown}, want ROOT")
    for rel, caller in KLT_LAUNCH_CALLERS:
        fn = next(n for n in ast.parse(sources[rel]).body
                  if isinstance(n, ast.FunctionDef) and n.name == caller)
        calls = {ast.unparse(c.func) for c in ast.walk(fn)
                 if isinstance(c, ast.Call)}
        if "regen.klt" not in calls:
            v.append(f"{rel}: {caller} does not launch through regen.klt")
    pins = [ast.unparse(n.value)
            for n in ast.parse(sources["open_pin_probe.py"]).body
            if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "PIN" for t in n.targets)]
    if pins != ["regen.PIN"]:
        v.append(f"open_pin_probe.py: PIN is {pins}, want regen.PIN")
    return v


def launch_problems(recorded, expected, root, environ):
    """(#907) Every way the recorded klt `subprocess.run` calls depart from
    `expected` -- each launch's (argv after `klt`, klt version, working
    directory) in order, ROOT_CWD standing for the scratch tree's root, the
    launcher's default -- as strings: a different count; an argv, version or
    working directory other than the expected one; or a launch without the
    launcher's subprocess setup (the inherited `environ` with `PDK`
    overridden, text capture, and nothing else)."""
    v = []
    if len(recorded) != len(expected):
        v.append(f"{len(recorded)} launches, want {len(expected)}")
    for i, ((cmd, kw), (argv, version, cwd)) in enumerate(zip(recorded, expected)):
        cwd = root if cwd == ROOT_CWD else root / cwd
        want = ["uvx", "--from", version, "klt", *argv]
        if cmd != want:
            v.append(f"launch {i}: argv {cmd}, want {want}")
        if kw.get("cwd") != cwd:
            v.append(f"launch {i}: cwd {kw.get('cwd')}, want {cwd}")
        if kw.get("env") != {**environ, "PDK": FLOW_PDK}:
            v.append(f"launch {i}: env is not the inherited environment "
                     f"with PDK={FLOW_PDK}")
        setup = {k: kw.get(k) for k in kw if k not in ("env", "cwd")}
        if setup != {"capture_output": True, "text": True}:
            v.append(f"launch {i}: subprocess setup {setup}, want "
                     "capture_output=True and text=True only")
    return v


def files_under(d):
    """Every file below `d`, as paths relative to it."""
    return sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file())


class T1PhysicalKltLauncher(unittest.TestCase):
    """#907: the launcher is defined once and every caller comes through
    it, checked live at the source level."""

    def sources(self):
        return {rel: (BASE / rel).read_text() for rel in KLT_LAUNCH_SCRIPTS}

    def test_the_launcher_is_defined_in_one_place(self):
        self.assertEqual(klt_launcher_problems(self.sources()), [])

    def test_negative_control_reinstated_launcher_copy_is_rejected(self):
        # The pre-#907 shape, trial.py carrying its own launcher again beside
        # the shared calls: the guard must name the uvx literal and the extra
        # subprocess.run, and nothing else.
        sources = self.sources()
        sources["trial.py"] += '''

def klt(*args, cwd=ROOT):
    cmd = ["uvx", "--from", PIN, "klt", *map(str, args)]
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          env={**os.environ, "PDK": PDK})
'''
        self.assertEqual(klt_launcher_problems(sources), [
            'trial.py: 1 "uvx" literals, want 0',
            "trial.py: subprocess.run in ['launch_geometry_probe', 'klt'], "
            "want ['launch_geometry_probe']"])

    def test_negative_control_root_default_and_shared_pin_are_required(self):
        # The launcher without its root default, and the connectivity probe
        # back on its own requirements.txt read (the pre-#907 shape): each is
        # rejected for its own defect alone.
        sources = self.sources()
        old = "def klt(*args, version=None, cwd=ROOT):"
        self.assertEqual(sources["regen.py"].count(old), 1)
        sources["regen.py"] = sources["regen.py"].replace(
            old, "def klt(*args, version=None, cwd=None):")
        self.assertEqual(klt_launcher_problems(sources),
                         ["regen.py: klt cwd defaults to None, want ROOT"])
        sources = self.sources()
        self.assertEqual(sources["open_pin_probe.py"].count("PIN = regen.PIN"), 1)
        sources["open_pin_probe.py"] = sources["open_pin_probe.py"].replace(
            "PIN = regen.PIN",
            'PIN = (ROOT / "signoff" / "requirements.txt").read_text().strip()')
        self.assertEqual(klt_launcher_problems(sources), [
            "open_pin_probe.py: PIN is [\"(ROOT / 'signoff' / "
            "'requirements.txt').read_text().strip()\"], want regen.PIN"])


class T1PhysicalKltLaunch(unittest.TestCase):
    """#907: the real entry points -- regen.py (a local regeneration, the
    batch submit and attach), open_pin_probe.py (standalone, succeeding and
    failing) and trial.py (a full trial and a separate geometry repair) --
    run from a scratch tree holding the committed ext_mem_instr request,
    packed stream and P&R report, the pinned requirements and the PDK identity
    input, with `subprocess.run` stubbed to answer each tool the way it writes its
    outputs: relative to the directory it is started in. Checks every launch's
    argv, klt version, working directory, environment, output capture and
    text mode, and the retained records, against the launches stated above
    and the committed probe record. Proves the launch shape and the records
    only: no klt, PDK, P&R, extraction, DRC, LVS or ERC runs, nothing about a
    produced report."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        self.base = self.root / PHYS
        self.base.mkdir(parents=True)
        for name in KLT_LAUNCH_SCRIPTS:
            shutil.copyfile(BASE / name, self.base / name)
        (self.root / "signoff" / "t1-item1" / BATCH_GROUP).mkdir(parents=True)
        (self.root / "signoff" / "t1-item1" / BATCH_GROUP
         / f"{BATCH_GROUP}_synth.v").write_text(
             f"module {BATCH_GROUP}(); endmodule\n")
        for rel in ("requirements.txt", "t1-item1/pdk-pin.json"):
            shutil.copyfile(ROOT / "signoff" / rel, self.root / "signoff" / rel)
        shutil.copyfile(BASE / "erc-supply-spec.json",
                        self.base / "erc-supply-spec.json")
        (self.base / TRIAL_GROUP).mkdir()
        copy_stream_fixture(TRIAL_GROUP, self.base / TRIAL_GROUP)
        for name in GROUP_INPUTS:
            if not name.endswith(".gds.gz"):
                shutil.copyfile(BASE / TRIAL_GROUP / name,
                                self.base / TRIAL_GROUP / name)
        self.tdir = self.base / "trials" / TRIAL_GROUP / KLT_SLUG
        self.launches = []
        self.environ = None
        self.extract_rc = 0
        self.extract_stderr = ""
        self.archive_to_replace = None
        self.geometry_error = ""
        self.stream = b"new launch fixture"
        self.batch_stream = b"fixture"

    def fake_run(self, cmd, **kwargs):
        """The stubbed tools: records (argv, options) and answers by verb.
        place-and-route leaves a small fixture stream (and a
        placeholder netlist) beside its request, or plays the batch backend's
        submit and attach with the committed receipt and report; drc, lvs and
        erc return the smallest report each caller accepts; extract writes its
        SPICE where it is started, under the `-o` name it was given, unless a
        failure is staged."""
        cmd = [str(a) for a in cmd]
        cwd = pathlib.Path(kwargs["cwd"])
        self.launches.append((cmd, kwargs))
        if cmd[0] == sys.executable:
            self.assertFalse((cwd / f"{TRIAL_GROUP}.gds").exists())
            if self.geometry_error:
                return subprocess.CompletedProcess(cmd, 1, "", self.geometry_error)
            (cwd / "pin_geometry_probe.json").write_text(json.dumps(
                {"summary": {"masters_with_isolated_inputs": []}}))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        self.assertEqual(cmd[:2], ["uvx", "--from"], cmd)
        self.assertEqual(cmd[3], "klt", cmd)
        version, verb, args = cmd[2], cmd[4], cmd[5:]
        report, rc = {}, 0
        if verb == "place-and-route":
            request = cwd / args[0]
            if "--backend" in args:
                stage = request.parent
                out = stage / ".klt" / "place-and-route"
                if "--submit-only" in args:
                    out.mkdir(parents=True)
                    submitted = json.loads(read(BATCH_GROUP, "batch-submit.json"))
                    (out / "par-submit.json").write_text(json.dumps(
                        {k: submitted[k] for k in ("job_id", "request_sha256")}))
                    return subprocess.CompletedProcess(
                        cmd, 0, read(BATCH_GROUP, "batch-submit.json").decode(), "")
                for suffix in (".gds", ".v"):
                    (out / (BATCH_GROUP + suffix)).write_bytes(self.batch_stream)
                return subprocess.CompletedProcess(
                    cmd, 0, read(BATCH_GROUP, "pnr.report.json").decode(), "")
            top = json.loads(request.read_text())["hdl_toplevel"]
            out = request.parent / ".klt" / "place-and-route"
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{top}.gds").write_bytes(self.stream)
            (out / f"{top}.v").write_text("x")
        elif verb == "drc":
            report = {"status": "clean", "violation_count": 0}
        elif verb == "lvs":
            report = {"status": "match"}
        elif verb == "erc":
            self.assertEqual(version, ERC_KLT_PIN, cmd)
            report = {"provenance": {"klt_version": ERC_KLT}, "coverage": {}}
        elif verb == "extract":
            self.assertEqual([verb, *args], EXTRACT_ARGV, cmd)
            if self.archive_to_replace is not None:
                self.extracted_hash = "sha256:" + sha((cwd / args[0]).read_bytes())
                replacement = cwd / "replacement.gz"
                replacement.write_bytes(gzip.compress(b"replacement stream"))
                replacement.replace(self.archive_to_replace)
            if self.extract_rc:
                return subprocess.CompletedProcess(
                    cmd, self.extract_rc, "", self.extract_stderr)
            (cwd / args[args.index("-o") + 1]).write_text(STUB_SPICE)
            report = {"provenance": {"klt_version": FLOW_KLT.split("==")[1]},
                      "netlist_sha256": STUB_SPICE_SHA,
                      "netlist_normalized_sha256": STUB_SPICE_SHA}
        else:
            self.fail(f"unexpected tool call: {cmd}")
        return subprocess.CompletedProcess(cmd, rc, json.dumps(report), "")

    @contextmanager
    def stub_tools(self):
        """Isolate each scratch-tree run's tool launches, imports and environment."""
        self.launches = []
        with patch.object(sys, "path", list(sys.path)), \
                patch.dict(sys.modules), \
                patch.dict(os.environ, {"PDK_ROOT": "/nonexistent"}), \
                patch("subprocess.run", side_effect=self.fake_run):
            self.environ = dict(os.environ)
            sys.modules.pop("regen", None)
            sys.modules.pop("open_pin_probe", None)
            yield

    def invoke(self, script, *args):
        with self.stub_tools(), patch.object(sys, "argv", [str(script), *args]):
            runpy.run_path(str(script), run_name="__main__")

    def klt_launches(self):
        return [x for x in self.launches if x[0][0] == "uvx"]

    def assert_launches(self, expected, python_launches=0):
        """The klt launches are exactly `expected`; `python_launches` other
        launches were made (the trial's geometry probe) and nothing else."""
        self.assertEqual(launch_problems(self.klt_launches(), expected,
                                         self.root, self.environ), [])
        # The recorded kwargs include the inherited environment.
        self.assertEqual(len(self.launches), len(expected) + python_launches)

    def test_extra_geometry_launch_reports_only_counts(self):
        cmd = [sys.executable, str(self.base / PROBE_SCRIPT), *GEOMETRY_ARGV]
        options = {"cwd": self.tdir, "env": {"TEST_SENTINEL": "private-value"}}
        self.launches = [(cmd, options), (cmd, options)]
        with self.assertRaises(AssertionError) as failure:
            self.assert_launches([], python_launches=1)
        self.assertEqual(str(failure.exception), "2 != 1")

    def assert_geometry_launch(self):
        """The one Python launch is the geometry probe under relative names
        from the trial directory (#826/#881)."""
        cmd, kw = self.launches[-1]
        self.assertEqual(cmd, [sys.executable, str(self.base / PROBE_SCRIPT),
                               *GEOMETRY_ARGV])
        self.assertEqual((kw.get("cwd"), kw.get("env") is os.environ,
                          kw.get("capture_output"), kw.get("text")),
                         (self.tdir, True, True, True))

    def assert_probe_record(self, path, cwd, markers, stream_file=None):
        """The scratch record carries the committed ext_mem_instr record's
        provenance -- argv, pin, tool version, stream file and hash, the
        liberty identity -- under its own working directory `cwd`, the
        liberty unresolved (no PDK here), the stub's findings, and `markers`
        as the corroboration the P&R report at hand lends."""
        rec = json.loads(path.read_text())
        committed = probe_record(TRIAL_GROUP)
        self.assertEqual((rec["schema"], rec["group"]),
                         (committed["schema"], TRIAL_GROUP))
        self.assertEqual(rec["provenance"]["pin"], FLOW_KLT)
        self.assertEqual(rec["provenance"]["klt_version"], flow_pin())
        self.assertEqual(rec["provenance"]["argv"], committed["provenance"]["argv"])
        if cwd == KLT_TRIAL_DIR and not stream_file:
            expected_hash = "sha256:" + sha(self.stream)
        elif layout_stream.Layout(ROOT, BASE / TRIAL_GROUP / f"{TRIAL_GROUP}.gds").stored:
            expected_hash = "sha256:" + sha(b"offline launch fixture")
        else:
            expected_hash = committed["provenance"]["stream_content_hash"]
        self.assertEqual(rec["provenance"]["stream_content_hash"], expected_hash)
        self.assertEqual(rec["provenance"]["stream_file"],
                         stream_file or f"{TRIAL_GROUP}.gds.gz")
        self.assertEqual(rec["provenance"]["cwd"], cwd)
        self.assertEqual(rec["provenance"]["netlist_sha256"], STUB_SPICE_SHA)
        liberty = rec["provenance"]["liberty"]
        want = committed["provenance"]["liberty"]
        self.assertEqual((liberty["revision"], liberty["content_hash"],
                          liberty["resolved"], liberty["direction_note"]),
                         (want["revision"], want["content_hash"], False,
                          want["direction_note"]))
        self.assertTrue(liberty["reason"].startswith("PDK_ROOT is set but ")
                        and liberty["reason"].endswith(
                            " is missing under it; pin directions are "
                            "recorded as null"), liberty["reason"])
        self.assertEqual(rec["findings"], STUB_FINDINGS)
        self.assertEqual(rec["summary"], {
            "single_pin_nets": 2, "findings_by_direction": {"null": 2},
            "input_findings": 0})
        self.assertEqual(rec["corroboration"], {
            **{k: v for k, v in committed["corroboration"].items()
               if k in ("marker_scope", "note")},
            "pnr_single_pin_markers": markers, "tie_cell_output_findings": 1,
            "tie_cell_output_tally": {"gf180mcu_fd_sc_mcu9t5v0__tieh/Z": 1},
            "non_tie_single_pin_findings": 1,
            "open_input_findings_not_in_markers": 0})

    def test_local_regeneration_launches_every_check_from_the_root(self):
        d = self.base / TRIAL_GROUP
        self.invoke(self.base / "regen.py", TRIAL_GROUP)
        self.assert_launches(LOCAL_LAUNCHES)
        self.assertEqual(files_under(d), sorted([
            *GROUP_INPUTS, "drc.report.json.gz", "erc.report.json.gz",
            "exit_status.json", "ext_mem_instr.v", "lvs.report.json.gz",
            "lvs.request.json"]))
        for name in ("request.json", "lvs.request.json"):
            self.assertEqual((d / name).read_bytes(),
                             (BASE / TRIAL_GROUP / name).read_bytes(), name)
        self.assertEqual(json.loads((d / "exit_status.json").read_text()),
                         {"place-and-route": 0, "drc": 0, "lvs": 0, "erc": 0})
        self.assertEqual(gzip.decompress(
            (d / f"{TRIAL_GROUP}.gds.gz").read_bytes()), self.stream)
        for name, report in (("drc", {"status": "clean", "violation_count": 0}),
                             ("lvs", {"status": "match"}),
                             ("erc", {"provenance": {"klt_version": ERC_KLT},
                                      "coverage": {}}), ("pnr", {})):
            self.assertEqual(json.loads(gzip.decompress(
                (d / f"{name}.report.json.gz").read_bytes())), report, name)

    def test_batch_submit_and_attach_launch_under_the_batch_pin(self):
        d = self.base / BATCH_GROUP
        self.invoke(self.base / "regen.py", BATCH_GROUP, "--submit-only")
        self.assert_launches(BATCH_LAUNCHES[:1])
        self.assertEqual(files_under(d), [
            ".klt/batch/.klt/place-and-route/par-submit.json",
            ".klt/batch/request.json", ".klt/batch/reverb1_core_synth.v",
            ".klt/submission.json",
            "batch-submit.json", "request.json"])
        self.assertEqual((d / "batch-submit.json").read_bytes(),
                         read(BATCH_GROUP, "batch-submit.json"))
        self.invoke(self.base / "regen.py", BATCH_GROUP, "--attach")
        self.assert_launches(BATCH_LAUNCHES[1:])
        self.assertEqual(files_under(d), sorted([
            "batch-submit.json", "drc.report.json.gz", "erc.report.json.gz",
            "exit_status.json", "lvs.report.json.gz", "lvs.request.json",
            "pnr.report.json.gz", "reverb1_core.gds.gz", "reverb1_core.v",
            "request.json"]))
        self.assertEqual(json.loads((d / "exit_status.json").read_text()),
                         {"place-and-route": 0, "drc": 0, "lvs": 0, "erc": 0})
        self.assertEqual((d / "lvs.request.json").read_bytes(),
                         (BASE / BATCH_GROUP / "lvs.request.json").read_bytes())
        self.assertEqual(gzip.decompress(
            (d / "pnr.report.json.gz").read_bytes()),
            read(BATCH_GROUP, "pnr.report.json"))

    def test_batch_route_resumes_from_its_saved_record(self):
        # Without a broker the upload stops each time. The resumed run must
        # reach it from the saved record, with no submit, attach or route.
        script = self.base / "regen.py"
        self.batch_stream = b"A" * 5_000_001
        with patch.dict(os.environ), patch.object(layout_stream, "design_revision", return_value="b" * 40):
            os.environ.pop("KLT_ARTIFACT_BROKER", None)
            self.invoke(script, BATCH_GROUP, "--submit-only")
            for flag, launches in (("--attach", BATCH_LAUNCHES[1:2]), ("--resume-pnr", [])):
                with self.assertRaisesRegex(SystemExit, "KLT_ARTIFACT_BROKER required"):
                    self.invoke(script, BATCH_GROUP, flag)
                self.assert_launches(launches)
            with self.assertRaisesRegex(SystemExit, "unpublished route"):
                self.invoke(script, BATCH_GROUP)
            for args in ((), (BATCH_GROUP, "--attach")):
                with self.assertRaisesRegex(SystemExit, "--resume-pnr takes a group"):
                    self.invoke(script, *args, "--resume-pnr")

    def test_standalone_extraction_launches_in_the_group_directory(self):
        d = self.base / TRIAL_GROUP
        (d / "open_pin_probe.json").write_text("prior record")
        self.invoke(self.base / "open_pin_probe.py", TRIAL_GROUP)
        self.assert_launches(PROBE_LAUNCHES)
        self.assert_probe_record(d / "open_pin_probe.json", KLT_GROUP_DIR, 46)
        self.assertEqual(files_under(d),
                         sorted([*GROUP_INPUTS, "open_pin_probe.json"]))

    def test_probe_hashes_the_extracted_stream_when_the_archive_is_replaced(self):
        self.tdir.mkdir(parents=True)
        archive = self.tdir / "routed.gds.gz"
        report = self.tdir / "connectivity.json"
        shutil.copyfile(self.base / TRIAL_GROUP / f"{TRIAL_GROUP}.gds.gz", archive)
        self.archive_to_replace = archive
        with self.stub_tools():
            probe = runpy.run_path(str(self.base / "open_pin_probe.py"))["probe"]
            probe(TRIAL_GROUP, d=self.tdir, stream_gz=archive.name, out_name=report.name)

        self.assertEqual(gzip.decompress(archive.read_bytes()), b"replacement stream")
        provenance = json.loads(report.read_text())["provenance"]
        self.assertEqual(provenance["stream_content_hash"], self.extracted_hash)
        self.assert_launches([(EXTRACT_ARGV, FLOW_KLT, KLT_TRIAL_DIR)])
        self.assert_probe_record(report, KLT_TRIAL_DIR, None, stream_file=archive.name)
        self.assertEqual(files_under(self.tdir), sorted([archive.name, report.name]))

    def test_failed_extraction_keeps_the_prior_record_and_cleans_up(self):
        d = self.base / TRIAL_GROUP
        (d / "open_pin_probe.json").write_text("prior record")
        self.extract_rc, self.extract_stderr = 1, "extract: unreadable layout"
        with self.assertRaises(SystemExit) as exit_:
            self.invoke(self.base / "open_pin_probe.py", TRIAL_GROUP)
        self.assertEqual(str(exit_.exception),
                         "klt extract failed (1):\n\nextract: unreadable layout")
        self.assert_launches(PROBE_LAUNCHES)
        self.assertEqual((d / "open_pin_probe.json").read_text(), "prior record")
        self.assertEqual(files_under(d),
                         sorted([*GROUP_INPUTS, "open_pin_probe.json"]))

    def test_full_trial(self):
        d = self.base / TRIAL_GROUP
        self.invoke(self.base / "trial.py", TRIAL_GROUP, KLT_SLUG,
                    "--set", "seed=2")
        self.assert_launches(TRIAL_LAUNCHES, python_launches=1)
        self.assert_geometry_launch()
        self.assert_probe_record(self.tdir / "open_pin_probe.json",
                                 KLT_TRIAL_DIR, None)
        self.assertEqual(files_under(self.tdir), sorted([
            "drc.report.json.gz", "ext_mem_instr.gds.gz", "ext_mem_instr.v",
            "lvs.report.json.gz", "lvs.request.json", "open_pin_probe.json",
            "pin_geometry_probe.json", "pnr.report.json.gz", "request.json",
            "run.json"]))
        self.assertEqual(files_under(d), GROUP_INPUTS)
        run = json.loads((self.tdir / "run.json").read_text())
        self.assertEqual([(c["step"], c["exit"]) for c in run["commands"]], [
            ("place-and-route", 0), ("drc", 0), ("lvs", 0), ("open-pin-probe", 0),
            ("pin-geometry-probe", 0)])
        self.assertEqual(run["steps"], {
            "place-and-route": {"exit": 0},
            "drc": {"exit": 0, "status": "clean", "violations": 0},
            "lvs": {"exit": 0, "status": "match", "errors": None,
                    "power_connectivity": None},
            "open-pin-probe": {"exit": 0, "single_pin_nets": 2,
                               "open_input_pins": [], "input_pins_examined": 0},
            "pin-geometry-probe": {"exit": 0, "isolated_input_masters": []},
        })

    def test_geometry_rerun_preserves_failed_first_attempt(self):
        # Reproduce the missing unpacked stream that prompted --rerun-geometry.
        self.geometry_error = f"FileNotFoundError: {TRIAL_GROUP}.gds"
        self.invoke(self.base / "trial.py", TRIAL_GROUP, KLT_SLUG,
                    "--set", "seed=2")
        self.assert_launches(TRIAL_LAUNCHES, python_launches=1)
        self.assert_geometry_launch()
        run_path = self.tdir / "run.json"
        original = json.loads(run_path.read_text())
        first = original["commands"][-1]
        self.assertEqual((first["step"], first["exit"]), ("pin-geometry-probe", 1))
        self.assertNotIn("pin-geometry-probe", original["steps"])
        self.assertFalse((self.tdir / "pin_geometry_probe.json").exists())

        self.geometry_error = ""
        self.invoke(self.base / "trial.py", TRIAL_GROUP, KLT_SLUG,
                    "--set", "seed=2", "--rerun-geometry")
        self.assert_launches([], python_launches=1)
        self.assert_geometry_launch()
        run = json.loads(run_path.read_text())
        self.assertEqual(run["commands"][:-1], original["commands"])
        repair = run["commands"][-1]
        self.assertEqual((repair["step"], repair["exit"]), ("pin-geometry-probe", 0))
        self.assertIn("FileNotFoundError", repair["note"])
        self.assertEqual(run["steps"]["pin-geometry-probe"], {
            "exit": 0, "isolated_input_masters": [],
            "first_attempt": "exit 1 (FileNotFoundError; see commands)"})

    def test_negative_control_extraction_launched_from_the_root_fails(self):
        # The extraction without its working directory (the launcher's root
        # default): the stubbed klt writes its SPICE where it is started, so
        # both probes fail to find it where they read it, and the launch
        # check names the cwd. Restored, both pass again.
        d = self.base / TRIAL_GROUP
        (d / "open_pin_probe.json").write_text("prior record")
        script = self.base / "open_pin_probe.py"
        src = script.read_text()
        old = "regen.klt(*argv, cwd=d)"
        self.assertEqual(src.count(old), 1)
        script.write_text(src.replace(old, "regen.klt(*argv)"))
        with self.assertRaises(FileNotFoundError) as miss:
            self.invoke(script, TRIAL_GROUP)
        self.assertIn(str(d / f"{TRIAL_GROUP}.probe.spice"), str(miss.exception))
        self.assertEqual(launch_problems(self.klt_launches(), PROBE_LAUNCHES,
                                         self.root, self.environ),
                         [f"launch 0: cwd {self.root}, want {d}"])
        self.assertTrue((self.root / f"{TRIAL_GROUP}.probe.spice").is_file())
        self.assertEqual(files_under(d),
                         sorted([*GROUP_INPUTS, "open_pin_probe.json"]))
        self.assertEqual((d / "open_pin_probe.json").read_text(),
                         "prior record")
        with self.assertRaises(FileNotFoundError) as miss:
            self.invoke(self.base / "trial.py", TRIAL_GROUP, KLT_SLUG,
                        "--set", "seed=2")
        self.assertIn(str(self.tdir / f"{TRIAL_GROUP}.probe.spice"),
                      str(miss.exception))
        self.assertEqual(launch_problems(self.klt_launches(), TRIAL_LAUNCHES,
                                         self.root, self.environ),
                         [f"launch 3: cwd {self.root}, want {self.tdir}"])
        interrupted = load(self.tdir, "run.json")
        # Extraction exited 0, but the missing SPICE prevents a verdict.
        self.assertEqual(interrupted["steps"]["open-pin-probe"],
                         {"exit": 0, "status": "NO_VERDICT"})
        self.assertEqual(interrupted["commands"][-1]["argv"][4:], EXTRACT_ARGV)
        self.assertIsNone(interrupted["steps"]["pin-geometry-probe"]["exit"])
        self.assertNotIn("qualifies", interrupted)
        self.assertFalse((self.tdir / f"{TRIAL_GROUP}.gds").exists())
        script.write_text(src)
        self.invoke(script, TRIAL_GROUP)
        self.assert_launches(PROBE_LAUNCHES)
        self.assert_probe_record(d / "open_pin_probe.json", KLT_GROUP_DIR, 46)
        self.invoke(self.base / "trial.py", TRIAL_GROUP, KLT_SLUG,
                    "--set", "seed=2", "--resume-pnr")
        self.assert_launches(TRIAL_LAUNCHES[1:], python_launches=1)
        self.assert_probe_record(self.tdir / "open_pin_probe.json",
                                 KLT_TRIAL_DIR, None)
        self.assertEqual(load(self.tdir, "run.json")["steps"]["open-pin-probe"]["exit"], 0)


class T1StoredLayouts(unittest.TestCase):
    """#940. Exercise the real writers, selectors, recovery and both probes.
    Artifact and physical commands use scratch doubles. No custody claim."""

    def setUp(self):
        self.root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.base = self.root / PHYS
        self.d = self.base / TRIAL_GROUP
        self.tdir = self.base / "trials" / TRIAL_GROUP / "stored"
        self.d.mkdir(parents=True)
        for name in (*KLT_LAUNCH_SCRIPTS, PROBE_SCRIPT):
            shutil.copy(BASE / name, self.base)
        shutil.copy(BASE / TRIAL_GROUP / "request.json", self.d)
        (self.root / "signoff/t1-item1").mkdir()
        for name in ("requirements.txt", "t1-item1/pdk-pin.json"):
            shutil.copy(ROOT / "signoff" / name, self.root / "signoff" / name)
        self.enterContext(patch.object(sys, "path", [str(self.base), *sys.path]))
        self.enterContext(patch.dict(sys.modules, {"klayout": types.ModuleType("klayout")}))
        for mod in ("regen", "open_pin_probe", "pin_geometry_probe", "trial"):
            sys.modules.pop(mod, None)
        import regen
        import trial
        import pin_geometry_probe
        self.flow, self.trial, self.geo = regen, trial, pin_geometry_probe
        self.enterContext(patch.dict(os.environ, {
            "KLT_ARTIFACT_BROKER": "https://unused.invalid", "PDK_ROOT": "/nonexistent"}))
        self.enterContext(patch.object(regen, "klt", self.command))
        self.enterContext(patch.object(self.geo, "measure", self.measure))
        self.enterContext(patch("subprocess.run", side_effect=self.geometry_launch))
        self.data = b"A" * 5_000_001
        self.objects = {}
        self.calls = []
        self.routes = []
        self.revision = self.enterContext(patch.object(
            layout_stream, "design_revision", return_value="b" * 40))
        self.pnr_report = {
            "engine_version": "test-openroad", "engine": "openroad",
            "hdl_toplevel": TRIAL_GROUP, "status": "ok", "stage_reached": "route",
            "provenance": {"klt_version": flow_pin(), "pdk": {
                "name": FLOW_PDK, "version": "open_pdks original"}}}
        self.fault = None
        self.group = regen.layout(self.d, TRIAL_GROUP)
        self.trial_stream = regen.layout(self.tdir, TRIAL_GROUP)

    def artifact(self, verb, *args):
        self.calls.append(verb)
        self.assertNotIn("--local", args)
        if verb == "put":
            if self.fault == "refused":
                return 1, {}
            raw = args[-1].read_bytes()
            h = sha(raw)
            self.objects[h] = raw
            entry = {"name": args[args.index("--name") + 1],
                     "media_type": args[args.index("--media-type") + 1],
                     "sha256": h, "kind": "evidence", "size": len(raw),
                     "producer": {"tool": "klt", "commit": args[args.index("--commit") + 1]},
                     "uri": f"artifact:evidence/o__r/{h[:2]}/{h}"}
            path = args[args.index("--manifest") + 1]
            self.assertFalse(path.exists())
            path.write_text(json.dumps({"schema_version": 1, "entries": [entry]}))
            return 0, {}
        manifest, _, selector = str(args[0]).partition("#")
        entry, = json.loads(pathlib.Path(manifest).read_text())["entries"]
        if verb == "verify":
            self.assertEqual(args[1:], ("--format", "json"))
            row = {k: entry[k] for k in ("name", "size", "sha256")}
            report = {"schema_version": 1, "manifest": manifest, "status": "ok",
                      "entry_count": 1, "failed_count": 0, "entries": [row]}
            row["status"] = "ok"
            if self.fault == "local":
                report["mode"] = "local"
            if self.fault == "foreign":
                row["name"] = self.trial_stream.name
            if self.fault == "stale":
                row["sha256"] = "0" * 64
            return 0, report
        self.assertEqual(verb, "get")
        self.assertEqual(selector, entry["name"])
        self.assertEqual(args[1], "-o")
        if self.fault == "probe-missing" and self.calls.count("get") == 2:
            return 0, {}
        if self.fault != "missing":
            data = self.objects[entry["sha256"]]
            args[2].write_bytes(data if self.fault != "corrupt" else data[:-1] + b"!")
        return 0, {}

    def command(self, verb, *args, **kwargs):
        rc, report = 0, {}
        if verb == "artifact":
            rc, report = self.artifact(*args)
        elif verb == "place-and-route":
            out = (self.root / args[0]).parent / ".klt/place-and-route"
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{TRIAL_GROUP}.gds").write_bytes(self.data)
            (out / f"{TRIAL_GROUP}.v").write_text("fixture")
            self.routes.append(args)
            report = self.pnr_report
        else:
            self.calls.append(verb)
            path = kwargs.get("cwd", self.root) / args[0]
            if verb == "lvs":
                path = path.parent / json.loads(path.read_text())["layout"]["file"]
            self.assertEqual(path.read_bytes(), self.data)
            if verb == "lvs":
                rc, report = 3, {"status": "mismatch",
                                 "environment": {"layout_sha256": sha(self.data)}}
            elif verb == "extract":
                if self.fault == "extract-failed":
                    rc = 17
                else:
                    (path.parent / args[args.index("-o") + 1]).write_text(STUB_SPICE)
            else:
                self.assertIn(verb, ("drc", "erc"))
                if verb == "erc" and self.fault == "interrupted":
                    raise InterruptedError
                rc = 4 if verb == "erc" else 0
                data = b"foreign" if self.fault == verb + "-hash" else self.data
                report = {"coverage": {}, "provenance": {
                    "klt_version": ERC_KLT, "input": {"content_hash": "sha256:" + sha(data)}}}
        if self.fault == verb + "-no-report":
            rc, report = 1, {}
        return subprocess.CompletedProcess(
            ["uvx", "--from", FLOW_KLT, "klt", verb, *args], rc, json.dumps(report), "")

    def measure(self, group, path, stream_hash, source, out, argv, conn_path):
        self.assertEqual(path.read_bytes(), self.data)
        self.assertEqual(stream_hash, "sha256:" + sha(self.data))
        self.calls.append("geometry")
        out.write_text(json.dumps({"summary": {"masters_with_isolated_inputs": []},
                                   "provenance": {"stream_content_hash": stream_hash,
                                                  "stream_file": source}}))

    def geometry_launch(self, cmd, cwd, **kwargs):
        from contextlib import chdir
        self.assertEqual(cmd[1], str(self.base / PROBE_SCRIPT))
        with chdir(cwd), patch.object(sys, "argv", cmd[1:]):
            self.geo.main()
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def route(self, stream, *args):
        if stream is self.group:
            self.flow.run_group(TRIAL_GROUP, resume="--resume-pnr" in args)
        else:
            with patch.object(sys, "argv", ["trial.py", TRIAL_GROUP, "stored",
                                            "--set", "seed=2", *args]):
                self.trial.main()

    def batch_fixture(self, *, interrupted=False, client=FLOW_KLT):
        """One submitted job. Only attachment downloads its oversized outputs."""
        netlist = self.root / "signoff/t1-item1" / BATCH_GROUP / f"{BATCH_GROUP}_synth.v"
        netlist.parent.mkdir()
        netlist.write_text("fixture")
        manifest = self.root / BATCH_MANIFEST
        submitted = load(BATCH_GROUP, "batch-submit.json")
        report = load(BATCH_GROUP, "pnr.report.json")
        report["environment"]["remote"]["client_klt_version"] = client.split("==")[1]

        def backend(verb, *args, **kwargs):
            if verb != "place-and-route":
                return self.command(verb, *args, **kwargs)
            cmd = ["uvx", "--from", kwargs["version"], "klt", verb, *map(str, args)]
            self.routes.append(cmd)
            if "--submit-only" in cmd:
                manifest.parent.mkdir(parents=True)
                manifest.write_text(json.dumps(submitted))
                if interrupted:
                    raise InterruptedError("after manifest")
                return subprocess.CompletedProcess(cmd, 0, json.dumps(submitted), "")
            self.assertEqual(cmd[-2:], ["--attach", BATCH_MANIFEST])
            (manifest.parent / f"{BATCH_GROUP}.gds").write_bytes(self.data)
            (manifest.parent / f"{BATCH_GROUP}.v").write_text("fixture")
            return subprocess.CompletedProcess(cmd, 0, json.dumps(report), "")

        self.enterContext(patch.object(self.flow, "klt", backend))
        return self.flow.layout(self.base / BATCH_GROUP, BATCH_GROUP)

    def test_batch_publication_distinguishes_submit_collect_and_runner_pins(self):
        stream = self.batch_fixture()
        self.flow.run_group(BATCH_GROUP, submit_only=True)
        self.revision.return_value = "c" * 40
        with patch.object(self.flow, "PNR_BATCH_KLT", FLOW_KLT):
            self.flow.run_group(BATCH_GROUP, attach=True)
        path, entry = stream.selected()
        self.assertEqual((entry["producer"]["commit"], entry["sha256"]),
                         ("b" * 40, sha(self.data)))
        self.assertEqual([cmd[2] for cmd in self.routes], [BATCH_KLT, FLOW_KLT])
        summary = path.with_name(path.name.replace(".manifest.json", ".summary.md")).read_text()
        for cmd in self.routes:
            self.assertIn(" ".join(cmd), summary)
        self.assertIn("Reported klt `0.10.0`", summary)
        self.assertEqual(self.calls, ["put", "verify", "get", "drc", "lvs", "erc"])

    def test_oversized_batch_attaches_after_interrupted_submit(self):
        stream = self.batch_fixture(interrupted=True, client=BATCH_KLT)
        with self.assertRaisesRegex(InterruptedError, "after manifest"):
            self.flow.run_group(BATCH_GROUP, submit_only=True)
        d = stream.raw.parent
        self.assertFalse((d / "batch-submit.json").exists())
        self.revision.return_value = "c" * 40
        self.flow.run_group(BATCH_GROUP, attach=True)
        self.assertEqual(stream.selected()[1]["producer"]["commit"], "b" * 40)
        self.assertEqual(stream.expected(), sha(self.data))
        self.assertEqual(len(self.routes), 2)
        self.assertEqual(load(d, ".klt/submission.json")["argv"], self.routes[0])
        self.assertTrue((self.root / BATCH_MANIFEST).is_file())
        self.assertEqual(self.calls.count("put"), 1)

    def test_batch_rejects_report_naming_submitter_instead_of_collector(self):
        stream = self.batch_fixture(client=BATCH_KLT)
        self.flow.run_group(BATCH_GROUP, submit_only=True)
        with patch.object(self.flow, "PNR_BATCH_KLT", FLOW_KLT), \
                self.assertRaisesRegex(SystemExit, "producer unknown"):
            self.flow.run_group(BATCH_GROUP, attach=True)
        self.assertFalse(stream.stored)
        self.assertEqual(self.calls, [])

    def test_group_and_trial_boundary_and_append_only_revisions(self):
        for stream in (self.group, self.trial_stream):
            self.data = b"A" * 5_000_000
            self.calls.clear()
            self.route(stream)
            self.assertNotIn("put", self.calls)
            self.assertFalse(stream.stored)
            old = stream.archive.read_bytes()
            self.assertEqual(gzip.decompress(old), self.data)
            self.data += b"B"
            self.route(stream)
            self.assertEqual(stream.archive.read_bytes(), old)
            self.assertFalse(stream.raw.exists())
            path, entry = stream.selected()
            original = path.read_bytes()
            self.assertEqual(entry["name"], stream.raw.relative_to(self.root).as_posix())
            self.assertEqual(entry["media_type"], "application/x-gdsii")
            self.assertEqual((entry["sha256"], entry["size"]), (sha(self.data), 5_000_001))
            summary = path.with_name(path.name.replace(".manifest.json", ".summary.md"))
            text = summary.read_text()
            for field in ("b" * 40, sha(self.data), "open_pdks", "place-and-route", FLOW_KLT,
                          "DRC", "LVS", entry["name"]):
                self.assertIn(field, text)
            self.data = b"C" + self.data[1:]
            self.route(stream)
            self.assertNotEqual(stream.selected()[0], path)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(summary.read_text(), text)

    def test_refused_upload_never_publishes_a_success_or_falls_back(self):
        self.fault = "refused"
        for stream in (self.group, self.trial_stream):
            with self.assertRaisesRegex(SystemExit, "upload failed"):
                self.route(stream)
            for name in ("run.json", "exit_status.json", "pnr.report.json",
                         stream.archive.name, stream.raw.name, stream.ref.name):
                self.assertFalse((stream.raw.parent / name).exists(), name)
            self.assertFalse(stream.directory.exists())
        self.assertEqual(self.calls, ["put", "put"])

    def manifests(self, stream):
        return sorted(stream.directory.glob("*.manifest.json")) \
            if stream.directory.exists() else []

    def test_refused_upload_recovers_the_saved_route_without_rerouting(self):
        for stream in (self.group, self.trial_stream):
            d = stream.raw.parent
            self.routes.clear()
            self.fault = "refused"
            with self.assertRaisesRegex(SystemExit, "upload failed"):
                self.route(stream)
            self.fault = None
            scratch = {p: p.read_bytes() for p in d.rglob("*") if p.is_file()}
            with self.assertRaisesRegex(SystemExit, "unpublished route"):
                self.route(stream)
            self.assertEqual({p: p.read_bytes() for p in d.rglob("*") if p.is_file()}, scratch)
            # A later pin must not rewrite which tool produced the route.
            with patch.object(self.flow, "PIN", "klayout-tools==9.9.9"):
                self.route(stream, "--resume-pnr")
            self.assertEqual(len(self.routes), 1)
            path, entry = stream.selected()
            self.assertEqual(entry["sha256"], sha(self.data))
            text = path.with_name(path.name.replace(".manifest.json", ".summary.md")).read_text()
            request = (d / "request.json").relative_to(self.root)
            command = ["uvx", "--from", FLOW_KLT, "klt", "place-and-route", str(request),
                       "--pdk", FLOW_PDK, "--format", "json"]
            self.assertIn(f"Route command `{' '.join(command)}`. Reported klt `{flow_pin()}`, "
                          "OpenROAD `test-openroad`.", text)
            self.assertEqual(load(d, "pnr.report.json"), self.pnr_report)
            self.assertFalse((d / ".klt").exists())
        run = json.loads((self.tdir / "run.json").read_text())
        step, first = run["steps"]["place-and-route"], run["commands"][0]
        self.assertEqual((step["exit"], step["adoption"]["argv"]), (0, command))
        self.assertEqual((first["exit"], first["argv"]), (0, command))
        self.assertIsInstance(first["seconds"], float)

    def test_recovery_refuses_an_unknown_producer_or_changed_scratch(self):
        unknown = json.dumps({**self.pnr_report, "provenance": {}})
        for stream in (self.group, self.trial_stream):
            self.fault = "refused"
            with self.assertRaisesRegex(SystemExit, "upload failed"):
                self.route(stream)
            self.fault = None
            self.calls.clear()
            self.routes.clear()
            scratch = stream.raw.parent / ".klt"
            saved = scratch / "route.json"
            good = saved.read_bytes()
            for change, message in (
                    ({"report": unknown}, "producer unknown"),
                    ({"report": ""}, "producer unknown"),
                    ({"argv": []}, "does not match"),
                    ({"exit": 1}, "does not match"),
                    ({"request_sha256": "0" * 64}, "does not match")):
                saved.write_text(json.dumps({**json.loads(good), **change}))
                with self.subTest(change), self.assertRaisesRegex(SystemExit, message):
                    self.route(stream, "--resume-pnr")
            saved.write_bytes(good)
            for name in (stream.raw.name, f"{TRIAL_GROUP}.v"):
                artifact = scratch / "place-and-route" / name
                data = artifact.read_bytes()
                artifact.write_bytes(data[:-1] + b"!")
                with self.assertRaisesRegex(SystemExit, "does not match"):
                    self.route(stream, "--resume-pnr")
                artifact.write_bytes(data)
            saved.unlink()
            with self.assertRaisesRegex(SystemExit, "no saved route"):
                self.route(stream, "--resume-pnr")
            self.assertEqual((self.calls, self.routes, self.manifests(stream)), ([], [], []))

    def test_recovery_after_a_failed_download_does_not_upload_twice(self):
        for stream in (self.group, self.trial_stream):
            self.calls.clear()
            self.routes.clear()
            self.fault = "missing"
            with self.assertRaisesRegex(SystemExit, "download"):
                self.route(stream)
            before = self.manifests(stream)
            self.assertFalse(stream.stored)
            self.fault = None
            self.route(stream, "--resume-pnr")
            self.assertEqual((self.calls.count("put"), len(self.routes)), (1, 1))
            self.assertEqual(len(self.manifests(stream)), len(before) + 1)
            before = self.manifests(stream)
            self.assertFalse((stream.raw.parent / ".klt").exists())
            # The same bytes from another producer still get their own summary.
            with patch.dict(self.pnr_report, engine_version="other-openroad"):
                self.fault = "refused"
                with self.assertRaisesRegex(SystemExit, "upload failed"):
                    self.route(stream)
                self.fault = None
                self.route(stream, "--resume-pnr")
            self.assertEqual(len(self.manifests(stream)), len(before) + 1)
            summary = stream.selected()[0].name.replace(".manifest.json", ".summary.md")
            self.assertIn("other-openroad", (stream.directory / summary).read_text())

    def test_replacement_waits_for_validated_download(self):
        for stream in (self.group, self.trial_stream):
            self.route(stream)
            d = stream.raw.parent
            previous = {p: p.read_bytes() for p in d.iterdir() if p.is_file()}
            self.data = self.data[:-1] + bytes([self.data[-1] + 1])
            self.calls.clear()
            self.fault = "corrupt"
            with self.assertRaisesRegex(SystemExit, "download"):
                self.route(stream)
            self.assertEqual({p: p.read_bytes() for p in previous}, previous)
            self.assertNotEqual(stream.expected(), sha(self.data))
            self.fault = None
            self.route(stream, "--resume-pnr")
            self.assertEqual(stream.expected(), sha(self.data))
            self.assertEqual(self.calls.count("put"), 1)

    def pending_raw(self):
        self.fault = "refused"
        with self.assertRaisesRegex(SystemExit, "upload failed"):
            self.route(self.group)
        for name in (self.group.raw.name, f"{TRIAL_GROUP}.v"):
            shutil.copy(self.d / ".klt/place-and-route" / name, self.d)
        report = self.d / "pnr.report.json"
        report.write_bytes(read("control_top", "pnr.report.json"))
        with self.assertRaisesRegex(SystemExit, "differs from saved route"):
            self.flow.pack(self.d)
        report.write_text(json.dumps(self.pnr_report))
        self.flow.record(self.d, {"place-and-route": 0})
        self.calls.clear()

    def test_pending_raw_survives_missing_download_and_retries(self):
        self.pending_raw()
        self.fault = "missing"
        with self.assertRaisesRegex(SystemExit, "download"):
            self.flow.resume_checks(TRIAL_GROUP, reuse_drc=False)
        self.assertEqual(self.group.raw.read_bytes(), self.data)
        self.assertFalse(self.group.stored)
        self.fault = None
        self.flow.resume_checks(TRIAL_GROUP, reuse_drc=False)
        self.assertEqual(self.calls.count("put"), 1)
        self.assertEqual(self.group.expected(), sha(self.data))
        self.assertFalse(self.group.raw.exists())
        self.assertFalse((self.d / ".klt/route.json").exists())

    def test_checks_retry_consumes_only_the_published_pending_route(self):
        self.pending_raw()
        self.fault = "lvs-no-report"
        with self.assertRaisesRegex(SystemExit, "no usable report"):
            self.flow.resume_checks(TRIAL_GROUP, reuse_drc=False)
        self.assertTrue(self.group.stored)
        self.fault = None
        # An unrelated file put back at the same path is never consumed.
        self.group.raw.write_bytes(b"prior")
        self.flow.resume_checks(TRIAL_GROUP, reuse_drc=True)
        self.assertEqual(self.group.raw.read_bytes(), b"prior")
        self.assertTrue((self.d / ".klt/route.json").exists())
        self.group.raw.write_bytes(self.data)
        self.flow.resume_checks(TRIAL_GROUP, reuse_drc=True)
        self.assertEqual(self.calls.count("put"), 1)
        self.assertFalse(self.group.raw.exists())
        self.assertFalse((self.d / ".klt/route.json").exists())
        self.flow.refuse_unpublished(self.d / ".klt")

    def test_checks_preserve_another_launch_with_identical_bytes(self):
        self.route(self.group)
        selected = self.group.ref.read_bytes()
        self.pending_raw()
        saved = self.d / ".klt/route.json"
        original = saved.read_bytes()
        self.fault = None
        self.flow.resume_checks(TRIAL_GROUP, reuse_drc=False)
        self.assertEqual(self.group.ref.read_bytes(), selected)
        self.assertEqual(saved.read_bytes(), original)
        self.assertEqual(self.group.raw.read_bytes(), self.data)
        self.assertNotIn("put", self.calls)

    def test_failed_extraction_is_recorded_and_retried(self):
        self.fault = "extract-failed"
        with self.assertRaisesRegex(SystemExit, "klt extract failed"):
            self.route(self.trial_stream)
        run = load(self.tdir, "run.json")
        self.assertEqual(run["steps"]["open-pin-probe"], {"exit": 17, "status": "FAIL"})
        command = run["commands"][-1]
        self.assertEqual((command["step"], command["exit"]), ("open-pin-probe", 17))
        self.assertEqual(command["argv"], ["uvx", "--from", FLOW_KLT, "klt", *EXTRACT_ARGV])
        self.assertIsNone(run["steps"]["pin-geometry-probe"]["exit"])
        self.assertNotIn("qualifies", run)
        self.fault = None
        self.route(self.trial_stream, "--resume-pnr")
        done = load(self.tdir, "run.json")
        self.assertEqual(done["commands"][:4], run["commands"])
        self.assertEqual([c["exit"] for c in done["commands"]], [0, 0, 3, 17, 0, 0])
        self.assertEqual(done["steps"]["open-pin-probe"]["exit"], 0)
        self.assertEqual(len(self.routes), 1)

    def test_trial_resume_explains_changed_check_pin(self):
        self.fault = "probe-missing"
        with self.assertRaisesRegex(SystemExit, "download"):
            self.route(self.trial_stream)
        before = (self.tdir / "run.json").read_bytes()
        self.fault = None
        with patch.object(self.flow, "PIN", "klayout-tools==9.9.9"), \
                self.assertRaisesRegex(SystemExit, "check pin"):
            self.route(self.trial_stream, "--resume-pnr")
        self.assertEqual((self.tdir / "run.json").read_bytes(), before)
        self.assertNotIn("extract", self.calls)

    def test_failed_connectivity_fetch_checkpoints_trial_and_resumes(self):
        self.fault = "probe-missing"
        with self.assertRaisesRegex(SystemExit, "download"):
            self.route(self.trial_stream)
        run = load(self.tdir, "run.json")
        self.assertEqual({k: v["exit"] for k, v in run["steps"].items()},
                         {"place-and-route": 0, "drc": 0, "lvs": 3,
                          "open-pin-probe": None, "pin-geometry-probe": None})
        self.assertNotIn("qualifies", run)
        self.assertTrue((self.tdir / ".klt/route.json").is_file())
        self.fault = None
        self.route(self.trial_stream, "--resume-pnr")
        done = load(self.tdir, "run.json")
        self.assertEqual(done["commands"][:3], run["commands"])
        self.assertEqual([c["exit"] for c in done["commands"]], [0, 0, 3, 0, 0])
        self.assertEqual(len(self.routes), 1)
        for verb in ("put", "drc", "lvs", "extract", "geometry"):
            self.assertEqual(self.calls.count(verb), 1, verb)
        self.assertFalse((self.tdir / ".klt").exists())

    def test_pack_refuses_unrelated_report_and_unknown_launch(self):
        self.group.raw.write_bytes(self.data)
        shutil.copy(BASE / "control_top/pnr.report.json.gz", self.d)
        with self.assertRaisesRegex(SystemExit, "producer unknown"):
            self.flow.pack(self.d)
        self.assertEqual(self.group.raw.read_bytes(), self.data)
        self.assertFalse(self.group.stored)
        self.group.raw.unlink()
        self.pnr_report["hdl_toplevel"] = "control_top"
        with self.assertRaisesRegex(SystemExit, "unrelated"):
            self.route(self.group)
        self.assertEqual(self.calls, [])

    def test_resume_publishes_original_design_and_reported_pdk(self):
        self.fault = "refused"
        with self.assertRaisesRegex(SystemExit, "upload failed"):
            self.route(self.group)
        self.revision.return_value = "c" * 40
        (self.root / "signoff/t1-item1/pdk-pin.json").write_text(json.dumps(
            {"pdk": {"name": FLOW_PDK, "revision": "open_pdks changed"}}))
        self.fault = None
        self.route(self.group, "--resume-pnr")
        path, entry = self.group.selected()
        self.assertEqual(entry["producer"]["commit"], "b" * 40)
        text = path.with_name(path.name.replace(".manifest.json", ".summary.md")).read_text()
        self.assertIn("open_pdks original", text)
        self.assertIn("b" * 40, text)
        self.assertNotIn("open_pdks changed", text)

    def test_failed_check_without_a_report_keeps_its_measured_exit(self):
        self.route(self.group)
        for check, want in (("drc", {"drc": 1, "lvs": None, "erc": None}),
                            ("lvs", {"drc": 0, "lvs": 1, "erc": None})):
            report = (self.d / f"{check}.report.json.gz").read_bytes()
            self.fault = check + "-no-report"
            with self.assertRaisesRegex(SystemExit, "no usable report"):
                self.flow.resume_checks(TRIAL_GROUP, reuse_drc=False)
            self.assertEqual(json.loads((self.d / "exit_status.json").read_text()),
                             {"place-and-route": 0, **want})
            self.assertEqual((self.d / f"{check}.report.json.gz").read_bytes(), report)

    def test_pack_without_broker_preserves_pending_stream_and_prior_selection(self):
        self.route(self.group)
        prior = self.group.ref.read_bytes()
        self.group.raw.write_bytes(b"x" * 5_000_001)
        os.environ.pop("KLT_ARTIFACT_BROKER")
        self.calls.clear()
        with self.assertRaisesRegex(SystemExit, "no gzip fallback"):
            self.flow.pack(self.d)
        with self.assertRaisesRegex(SystemExit, "NOT_RUN"):
            self.flow.erc_only(TRIAL_GROUP)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.group.ref.read_bytes(), prior)
        self.assertEqual(self.group.raw.read_bytes(), b"x" * 5_000_001)
        self.assertFalse(self.group.archive.exists())

    def test_new_foreign_report_cannot_overwrite_prior_evidence(self):
        self.route(self.group)
        for check in ("drc", "erc"):
            self.fault = check + "-hash"
            self.calls.clear()
            old = {p.name: p.read_bytes() for p in self.d.iterdir()}
            with self.assertRaisesRegex(SystemExit, "different stream"):
                if check == "drc":
                    self.flow.resume_checks(TRIAL_GROUP, reuse_drc=False)
                else:
                    self.flow.erc_only(TRIAL_GROUP)
            self.assertEqual(self.calls, ["verify", "get", check])
            self.assertEqual({p.name: p.read_bytes() for p in self.d.iterdir()}, old)

    def test_offline_revision_selection_and_report_binding(self):
        self.route(self.group)
        self.data = b"T" + self.data[1:]
        self.route(self.trial_stream)
        self.calls.clear()
        os.environ.pop("KLT_ARTIFACT_BROKER")
        candidate = self.root / "regenerated.gds"
        with patch.multiple(sys.modules[__name__], ROOT=self.root, BASE=self.base):
            for stream in (self.group, self.trial_stream):
                data = self.objects[stream.expected()]
                candidate.write_bytes(data)
                stream.compare(candidate)
                stream.archive.write_bytes(gzip.compress(b"old"))
                stream.compare(candidate)
                d = stream.raw.parent
                self.assertEqual(stream_hash(d, TRIAL_GROUP), "sha256:" + sha(data))
                candidate.write_bytes(data[:-1] + b"!")
                with self.assertRaisesRegex(SystemExit, "regenerated GDS differs"):
                    stream.compare(candidate)
            self.assertEqual(binding_problems(TRIAL_GROUP), [])
            shutil.copy(self.tdir / "drc.report.json.gz", self.d)
            self.assertEqual(binding_problems(TRIAL_GROUP), ["drc"])
            ref = json.loads(self.group.ref.read_bytes())
            self.group.ref.write_text(json.dumps({**ref, "sha256": "0" * 64}))
            with self.assertRaisesRegex(SystemExit, "wrong layout or revision"):
                stream_hash(TRIAL_GROUP)
            self.group.ref.write_bytes(self.trial_stream.ref.read_bytes())
            with self.assertRaisesRegex(SystemExit, "wrong layout"):
                stream_hash(TRIAL_GROUP)
        self.assertEqual(self.calls, [])
        tracked = layout_stream.Layout(ROOT, BASE / "wavetable_core/wavetable_core.gds")
        candidate.write_bytes(read("wavetable_core", "wavetable_core.gds"))
        self.assertEqual(candidate.stat().st_size, 993602)
        tracked.compare(candidate)
        candidate.write_bytes(candidate.read_bytes()[:-1] + b"!")
        with self.assertRaisesRegex(SystemExit, "regenerated GDS differs"):
            tracked.compare(candidate)

    def test_recovery_erc_and_probes_stage_the_selected_bytes(self):
        self.route(self.group)
        self.group.archive.write_bytes(gzip.compress(b"older"))
        self.group.raw.write_bytes(b"prior")
        self.calls.clear()
        self.flow.resume_checks(TRIAL_GROUP, reuse_drc=True)
        self.flow.erc_only(TRIAL_GROUP)
        self.trial.open_pin_probe.probe(TRIAL_GROUP)
        with patch.object(sys, "argv", [PROBE_SCRIPT, TRIAL_GROUP]):
            self.geo.main()
        get = ["verify", "get"]
        self.assertEqual(self.calls, [*get, "lvs", "erc", *get, "erc",
                                      *get, "extract", *get, "geometry"])
        self.assertEqual(self.group.raw.read_bytes(), b"prior")
        for name in ("pin_geometry_probe.json", "open_pin_probe.json"):
            prov = json.loads((self.d / name).read_text())["provenance"]
            self.assertEqual(prov["stream_content_hash"], "sha256:" + sha(self.data))
            self.assertEqual(prov["stream_file"], self.group.ref.name)
        status = self.d / "exit_status.json"
        self.assertEqual(json.loads(status.read_text()),
                         {"place-and-route": 0, "drc": 0, "lvs": 3, "erc": 4})
        self.fault = "interrupted"
        with self.assertRaises(InterruptedError):
            self.flow.resume_checks(TRIAL_GROUP, reuse_drc=True)
        self.assertEqual(json.loads(status.read_text()),
                         {"place-and-route": 0, "drc": 0, "lvs": 3, "erc": None})
        self.assertEqual(self.group.raw.read_bytes(), b"prior")

    def test_trial_geometry_repair_uses_its_own_manifest(self):
        self.route(self.trial_stream)
        self.calls.clear()
        self.route(self.trial_stream, "--rerun-geometry")
        self.assertEqual(self.calls, ["verify", "get", "geometry"])
        run = json.loads((self.tdir / "run.json").read_text())
        self.assertEqual(run["steps"]["pin-geometry-probe"]["first_attempt"], "exit 0")
        self.assertNotIn("FileNotFoundError", run["commands"][-1]["note"])
        self.assertFalse(self.trial_stream.raw.exists())
        for name in ("run.json", "pin_geometry_probe.json"):
            previous = (self.tdir / name).read_bytes()
            self.fault = "missing"
            with self.assertRaisesRegex(SystemExit, "download"):
                self.route(self.trial_stream, "--rerun-geometry")
            self.assertEqual((self.tdir / name).read_bytes(), previous)

    def test_invalid_custody_download_or_foreign_drc_preserves_evidence(self):
        self.route(self.group)
        self.group.raw.write_bytes(b"prior")
        self.group.archive.write_bytes(gzip.compress(b"old"))
        for fault in ("local", "foreign", "stale", "missing", "corrupt", "drc"):
            self.fault = fault
            if fault == "drc":
                shutil.copy(BASE / "wavetable_core/drc.report.json.gz", self.d)
            old = {p.name: p.read_bytes() for p in self.d.iterdir()}
            for replay in (lambda: self.flow.resume_checks(TRIAL_GROUP, reuse_drc=True),
                           lambda: self.flow.erc_only(TRIAL_GROUP)):
                self.calls.clear()
                with self.assertRaisesRegex(SystemExit, "verification|download|different stream"):
                    replay()
                expected = ["verify"] if fault in ("local", "foreign", "stale") else ["verify", "get"]
                self.assertEqual(self.calls, expected)
                self.assertEqual({p.name: p.read_bytes() for p in self.d.iterdir()}, old)


if __name__ == "__main__":
    unittest.main()
