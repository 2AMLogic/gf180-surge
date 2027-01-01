#!/usr/bin/env python3
"""Regenerate the T1 physical-flow evidence (#544), one group at a time.

For each synthesized product group (netlist from signoff/t1-item1/): runs
`klt place-and-route`, then `klt drc`, `klt lvs` and `klt erc` on the routed
stream, with the pinned `klayout-tools` (signoff/requirements.txt) through
`uvx`, except ERC which runs under the per-check `ERC_KLT` override (0.9.2,
the first release with the gf180mcu antenna table; #803). Sequential and
single-threaded. Keeps only the commit-safe artifacts
(requests, reports, the routed stream and as-built netlist) and removes the
`.klt/` scratch directory.

`reverb1_core` alone has its place-and-route submitted to the Spot batch
fleet's heavy profile as one job (operator ruling on #554, 2026-12-21: a 4 h
wall-clock cap per group and no retry; a run that hits the cap is NO_VERDICT).
DRC, LVS and ERC then run on the returned stream exactly as for the other
groups. Because such a job outlives any session, its P&R is split:
`regen.py reverb1_core --submit-only` stages and launches, `regen.py
reverb1_core --attach` collects and continues.

Per-block physical-flow evidence only: no timing closure, no corners, no
"gf180mcu implementation" claim. DRC/LVS/ERC outcomes are recorded as the
tools report them, never waived.
"""
import gzip
import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = ROOT / "signoff" / "t1-physical"
sys.path.insert(0, str(BASE))
import layout_stream  # noqa: E402

CELL_LIBRARY = "gf180mcu_fd_sc_mcu9t5v0"
SITE = "GF018hv5v_green_sc9"
PDK = "gf180mcuD"
PIN = (ROOT / "signoff" / "requirements.txt").read_text().strip()
# ERC uses the #803 producer with the gf180mcu antenna table
# (2AMLogic/klayout-tools#4003).
ERC_KLT = "klayout-tools==0.9.2"
# Square die edge (um): sized for the top-level pin count (PPL-0024) and a
# routable utilization. Block-level, pin-limited; not a floorplan proposal.
# reverb1_core: 36290 instances (4.1x ext_mem_instr) and 4872 pin bits; 2250
# scales ext_mem_instr's edge by sqrt(4.1) and leaves 1.6x the 1.12 um
# Metal2/Metal3 pin pitch around the core (the tool reported 20.6 % cell
# utilization on it).
DIE_UM = {"wavetable_core": 500, "control_top": 1000, "ext_mem_instr": 1100,
          "reverb1_core": 2250}
LVS_POWER = {"VDD": "VDD", "VNW": "VDD", "VPW": "VSS", "VSS": "VSS"}
# Place-and-route on the Spot batch fleet's heavy profile (#554, operator
# ruling 2026-12-21: one run per group, 4 h wall-clock cap, no retry; a run
# that hits the cap is NO_VERDICT). reverb1_core's route did not finish on a
# shared single-threaded host in ~2h20m (builder note, 2026-11-06). The batch
# backend uploads the request's own directory and refuses a netlist outside it
# (`batch_input_outside_tree`), so the request is staged under `.klt/` with
# the committed netlist copied beside it: the committed `request.json` and the
# staged one differ only in the `netlist` path, never in the netlist's bytes.
# The Phase A pin (0.8.0) refused a single-unit batch request ("needs at least two
# corners"; the single-unit form is klayout-tools #5799), so this P&R alone
# was submitted by a 0.10.x klt. The submitting klt is 2am's
# `batch-image-pins.env` PIN_KLAYOUT_TOOLS_VERSION; the report is the runner's
# own and records the klt the deployed heavy image actually ran
# (`provenance.klt_version`, `environment.remote.runner_klt_version`).
# `threads: max` hands OpenROAD the worker's vCPUs. The heavy profile's own
# job ceiling (2am `batch-fleet.env` BATCH_HEAVY_MAX_JOB_SECONDS, 7200 s)
# clamps below `job_timeout_s`.
BATCH_GROUPS = ("reverb1_core",)
PNR_BATCH_KLT = "klayout-tools==0.10.9"
BATCH_REQUEST = {"batch": {"job_timeout_s": 4 * 3600, "capacity_wait_s": 600},
                 "threads": "max"}
MANIFEST = ".klt/place-and-route/par-submit.json"
# Power delivery: the ORFS `gf180mcu_9t_6M` strap geometry, written out so two
# flow settings can differ from the preset (#544 triage; measured on
# wavetable_core, DRC 19850 -> 0 with both changes, 19096 with the tapcell
# change alone, 19096 with `split_cuts` alone):
#  - `tapcell.distance_um` 30 (preset: 100). The curated deck's
#    comp.tap_distance.{nwell,psub}.mv.1 rules cap tap distance at 15 um;
#    a 100 um pitch cannot meet them.
#  - no `split_cuts` on the Metal1-Metal4 connect (preset: Metal3 0.128).
#    pdngen's 0.128 um cuts are what produce every metal2/3/4.ongrid.1,
#    via2/3.ongrid.1 and via2/3.width.1 hit (VIA_via2_3_* cells). `ongrid`
#    is kept as in the preset.
POWER = {
    "straps": [
        {"layer": "Metal1", "width_um": 0.9, "pitch_um": 5.04,
         "offset_um": 0.0, "followpins": True},
        {"layer": "Metal4", "width_um": 4.48, "pitch_um": 44.8,
         "offset_um": 22.4, "spacing_um": 0.56},
        {"layer": "Metal5", "width_um": 4.48, "pitch_um": 89.6,
         "offset_um": 44.8},
    ],
    "connects": [
        {"layers": ["Metal1", "Metal4"], "max_columns": 5,
         "ongrid": ["Metal2", "Metal3", "Metal4"]},
        {"layers": ["Metal4", "Metal5"]},
    ],
    "tapcell": {"distance_um": 30},
}


def klt(*args, version=None, cwd=ROOT):
    """The one pinned-klt launch (#907), shared by the group regeneration,
    the bounded trials (trial.py) and the connectivity probe
    (open_pin_probe.py): the pin, the per-check `version` override
    (`ERC_KLT`, `PNR_BATCH_KLT`), the `PDK` override, the text capture and
    the working directory are defined here alone. `cwd` defaults to the
    repository root, where the checks name their inputs relative to it; the
    extraction passes its group or trial directory so its relative stream
    and SPICE names resolve there."""
    cmd = ["uvx", "--from", version or PIN, "klt", *map(str, args)]
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                       env={**os.environ, "PDK": PDK})
    return p


def run_erc(gds, spec, top):
    """The one ERC invocation (#803): `ERC_KLT` with `--pdk gf180mcu`, shared
    by the full flow, `--checks-only`, `--erc-only` and the control, so no
    path can fall back to the flow pin and lose the antenna table. Returns
    (returncode, stdout) only for a usable tool report -- a parseable JSON
    report written by `ERC_KLT` -- and exits nonzero on an infrastructure
    failure (no report, wrong version) so a caller never replaces committed
    evidence with it. Valid nonzero ERC findings (exit 4) are returned."""
    p = klt("erc", gds, spec, "--top", top, "--pdk", "gf180mcu",
            "--format", "json", version=ERC_KLT)
    try:
        rep = json.loads(p.stdout)
        ok = (rep["provenance"]["klt_version"] == ERC_KLT.split("==")[1]
              and "coverage" in rep)
    except (ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        sys.exit(f"{top}: ERC under {ERC_KLT} produced no usable report "
                 f"(exit {p.returncode}); nothing written.\n{p.stderr[-2000:]}")
    return p.returncode, p.stdout


def layout(d, top):
    return layout_stream.Layout(ROOT, d / f"{top}.gds")


def producer(text):
    """The (klt, OpenROAD) versions a P&R report names. Exits when either is
    missing: a stored layout's summary is append-only, so it never guesses."""
    try:
        report = json.loads(text)
        versions = report["provenance"]["klt_version"], report["engine_version"]
    except (ValueError, KeyError, TypeError):
        versions = (None, None)
    if not all(versions):
        sys.exit("route producer unknown: the P&R report names no klt or "
                 "OpenROAD version; nothing published")
    return versions


def save_route(scratch, out, top, request, p, seconds=None):
    """Keep a finished route's own command and report beside its outputs
    until it is published, so a failed upload costs no second route."""
    outputs = {}
    for name in (f"{top}.gds", f"{top}.v"):
        artifact = out / name
        if not artifact.is_file() or not artifact.stat().st_size:
            sys.exit(f"{top}: missing or empty {name}; staging retained")
        outputs[name] = layout_stream.digest(artifact)
    pending = scratch / "route.tmp"
    write_json(pending, {
        "argv": list(map(str, p.args)), "exit": p.returncode, "seconds": seconds,
        "request_sha256": layout_stream.digest(request), "outputs": outputs,
        "report": p.stdout})
    pending.replace(scratch / "route.json")


def load_route(scratch, out, request):
    """The saved route for --resume-pnr, as (process, record). Refuses an
    unknown producer, another request and changed outputs."""
    saved = scratch / "route.json"
    if not saved.is_file():
        sys.exit(f"--resume-pnr: no saved route at {saved}; producer unknown")
    try:
        record = json.loads(saved.read_text())
        p = subprocess.CompletedProcess(record["argv"], record["exit"],
                                        record["report"], "")
        ok = (p.args and p.returncode == 0 and record["outputs"]
              and record["request_sha256"] == layout_stream.digest(request)
              and all(layout_stream.digest(out / name) == sha
                      for name, sha in record["outputs"].items()))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        ok = False
    if not ok:
        sys.exit(f"--resume-pnr: {saved} does not match the request and outputs on disk")
    producer(p.stdout)
    return p, record


def refuse_unpublished(scratch):
    """Never route over a finished route that was not published."""
    if (scratch / "route.json").exists():
        sys.exit(f"{scratch}: holds a finished, unpublished route. Publish it with "
                 "--resume-pnr, or delete that directory to discard it")


def pack_layout(d, source, route=None, resumed=False):
    """One writer for group, trial and --pack. Keep raw driver outputs in
    scratch until storage succeeds. A failed upload never publishes a route.
    `route` is the P&R process, fresh or saved. A `resumed` route that was
    already uploaded and selected is not uploaded again."""
    stream = layout(d, source.stem)
    if source.stat().st_size > layout_stream.LIMIT:
        if route is not None:
            text = route.stdout
        elif (d / "pnr.report.json").is_file():
            text = (d / "pnr.report.json").read_text()
        elif (d / "pnr.report.json.gz").is_file():
            text = gzip.decompress((d / "pnr.report.json.gz").read_bytes())
        else:
            text = ""
        klt_version, engine_version = producer(text)
        made_by = f"Reported klt `{klt_version}`, OpenROAD `{engine_version}`.\n\n"
        if route is not None:
            made_by = f"Route command `{shlex.join(map(str, route.args))}`. " + made_by
        if resumed and stream.stored and stream.expected() == layout_stream.digest(source):
            manifest = stream.selected()[0].name
            described = stream.directory / manifest.replace(
                layout_stream.manifests.MANIFEST_SUFFIX, layout_stream.manifests.SUMMARY_SUFFIX)
            if made_by in described.read_text():
                return stream

    def summary(entry):
        revision = entry["producer"].get("commit")
        if not revision:
            sys.exit("missing design revision in layout manifest")
        pdk = json.loads((ROOT / "signoff/t1-item1/pdk-pin.json").read_text())["pdk"]
        trial = d.parent.parent == BASE / "trials"
        batch = not trial and source.stem in BATCH_GROUPS
        reproduce = ""
        if route is None:
            pin = PNR_BATCH_KLT if batch else PIN
            request = d / (".klt/batch/request.json" if batch else "request.json")
            reproduce = (f"Route reproduction command `uvx --from {pin} klt place-and-route "
                         f"{request.relative_to(ROOT)} --pdk {PDK}"
                         + (" --backend batch" if batch else "") + " --format json`. ")
        checks = ("DRC, LVS, connectivity and geometry probe commands and exits in `run.json`"
                  if trial else f"DRC, LVS and ERC ({ERC_KLT}) exits in `exit_status.json`")
        return (f"# Routed layout for `{entry['name']}`\n\n"
                f"Design revision `{revision}` with {pdk['name']} `{pdk['revision']}`.\n\n"
                f"{reproduce}{made_by}"
                f"Raw GDS has {entry['size']} bytes of type `{entry['media_type']}` "
                f"and SHA-256 `{entry['sha256']}`.\n\n"
                f"Check pin `{PIN}`. See {checks} beside the layout. "
                "A null exit means NOT_RUN.\n\n"
                f"Use `python3 signoff/t1-physical/regen.py --verify-stream {entry['name']}` "
                "to verify custody and fetch the selected revision.\n")

    stream.pack(source, klt, summary)
    return stream


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2) + "\n")


def neutral_paths(text):
    """Machine-neutral form of a payload: ROOT -> <repo>, then home -> <home>.

    ROOT is substituted first: it sits under home, so the home replacement
    only fires on a path elsewhere under home. Same tokens and ordering as
    signoff/t1-item1/regen.py's neutral_paths (#714), so a pnr.failure.txt
    record committed from any worktree or host carries no machine-local
    path and later re-runs reproduce it byte for byte.
    """
    return text.replace(str(ROOT), "<repo>").replace(str(pathlib.Path.home()), "<home>")


PACKED = ("drc.report.json", "erc.report.json", "lvs.report.json",
          "pnr.report.json")


def pack(d):
    """Pack pending raw outputs, leaving already packed evidence alone."""
    for source in d.glob("*.gds"):
        pack_layout(d, source)
        source.unlink()
    pack_reports(d)


def pack_reports(d):
    for pat in PACKED:
        for f in d.glob(pat):
            f.with_name(f.name + ".gz").write_bytes(
                gzip.compress(f.read_bytes(), 9, mtime=0))
            f.unlink()


def build_request(top):
    """The group's place-and-route request exactly as run_group writes it
    (#804: factored out so bounded trials build from the same baseline)."""
    edge = DIE_UM[top]
    return {
        "schema": "klt.place-and-route.request/1",
        "engine": "openroad",
        "netlist": f"../../t1-item1/{top}/{top}_synth.v",
        "hdl_toplevel": top,
        "pdk": {"cell_library": CELL_LIBRARY, "corner": "tt_025C_1v80"},
        "floorplan": {"method": "explicit", "die_area_um": [0, 0, edge, edge],
                      "core_area_um": [10, 10, edge - 10, edge - 10],
                      "site": SITE},
        "io": {"layer_h": "Metal3", "layer_v": "Metal2"},
        "power": POWER,
        "constraints": {"clock_port": "clk", "clock_period_ns": 20.0},
        "seed": 1,
        "target_stage": "route",
        "portable_paths": True,
        **({"batch": BATCH_REQUEST["batch"], "threads": BATCH_REQUEST["threads"]}
           if top in BATCH_GROUPS else {}),
        **({"placement_density": 0.45} if top == "ext_mem_instr" else {}),
    }


def lvs_request(top, layout, netlist):
    """The LVS request every physical-flow path writes (#911): the group flow
    (`check_group`), the bounded trials (trial.py) and the tie-cell control
    (negative-control/regen.py) all build it here, so the deck, the
    abstract-cell pattern, the reference library, the supply aliases and the
    portable-path setting have one definition. `layout` and `netlist` are
    paths relative to the request file's own directory; each caller names
    its own routed stream and reference netlist."""
    return {
        "schema": "klt.lvs.request/1",
        "engine": "klayout",
        "layout": {"file": layout, "deck": "gf180mcu", "top": top,
                   "abstract_cells": [f"{CELL_LIBRARY}__*"]},
        "reference": {"netlist": netlist, "form": "gate-level-verilog",
                      "library": CELL_LIBRARY, "top": top},
        "options": {"power_connectivity": {"expected_nets": dict(LVS_POWER)}},
        "portable_paths": True,
    }


def stage_batch(d, top, pnr_req):
    """The self-contained tree the batch backend uploads: the request with
    its `netlist` path pointing at a copy of the committed netlist beside it."""
    stage = d / ".klt" / "batch"
    netlist = ROOT / "signoff" / "t1-item1" / top / f"{top}_synth.v"
    stage.mkdir(parents=True)
    shutil.copy(netlist, stage / netlist.name)
    write_json(stage / "request.json", {**pnr_req, "netlist": netlist.name})
    return stage


def batch_error(p, message):
    """Report the backend diagnostics without turning a client error into evidence."""
    print(message, p.stdout, p.stderr, sep="\n", file=sys.stderr)
    sys.exit(p.returncode or 1)


def submit_batch(d, top, pnr_req):
    receipt = d / "batch-submit.json"
    stage = d / ".klt" / "batch"
    if stage.exists() or receipt.exists():
        sys.exit(f"{top}: batch staging or receipt already exists; inspect the "
                 "existing job before submitting again")
    stage = stage_batch(d, top, pnr_req)
    write_json(d / "request.json", pnr_req)
    p = batch_command(stage, "--submit-only")
    if p.returncode:
        batch_error(p, f"{top}: submit failed; staging retained")
    try:
        submitted = json.loads(p.stdout)
        manifest = json.loads((stage / MANIFEST).read_text())
        if (submitted["status"] != "submitted" or not manifest["job_id"]
                or submitted["job_id"] != manifest["job_id"]
                or submitted["request_sha256"] != manifest["request_sha256"]):
            raise ValueError("submit response differs from manifest")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        batch_error(p, f"{top}: no verified submit receipt ({exc}); staging retained")
    pending = stage / "batch-submit.tmp"
    pending.write_text(neutral_paths(p.stdout))
    pending.replace(receipt)
    print(top, submitted["job_id"], "submitted; collect with --attach", flush=True)


def batch_command(stage, *args):
    return klt("place-and-route", (stage / "request.json").relative_to(ROOT),
               "--pdk", PDK, "--backend", "batch", "--format", "json",
               *args, version=PNR_BATCH_KLT)


def collect_batch(d, top):
    stage = d / ".klt" / "batch"
    manifest = stage / MANIFEST
    if not manifest.is_file():
        sys.exit(f"{top}: --attach requires the original staged manifest at {manifest}")
    job_id = json.loads(manifest.read_text())["job_id"]
    receipt = d / "batch-submit.json"
    if receipt.exists() and json.loads(receipt.read_text())["job_id"] != job_id:
        sys.exit(f"{top}: submit receipt and staged manifest name different jobs")
    p = batch_command(stage, "--attach", manifest.relative_to(ROOT))
    if p.returncode:
        # klt also exits nonzero for a poll timeout or a failed download. Its
        # exit alone cannot tell us what happened to the runner.
        query = batch_command(stage, "--job-status", job_id)
        try:
            state = json.loads(query.stdout)
            terminal_failure = (
                query.returncode == 0 and state["job_id"] == job_id
                and state["terminal"] is True
                and (state["state"] in ("failed", "timeout", "cancelled")
                     or (state["state"] == "done" and int(state["exit_code"]) != 0))
            )
        except (ValueError, KeyError, TypeError):
            terminal_failure = False
        if terminal_failure:
            (d / "pnr.failure.txt").write_text(neutral_paths(
                p.stdout + "\n" + p.stderr + "\n" + query.stdout))
            record(d, {"place-and-route": p.returncode})
        batch_error(p, f"{top}: --attach failed for {job_id}; staging retained")
    try:
        report = json.loads(p.stdout)
        remote = report["environment"]["remote"]
        if (report["status"] != "ok" or report["stage_reached"] != "route"
                or remote["job_id"] != job_id or remote["state"] != "done"
                or str(remote["exit_code"]) != "0"):
            raise ValueError("report does not confirm the staged job's route")
    except (ValueError, KeyError, TypeError) as exc:
        batch_error(p, f"{top}: unusable collection ({exc}); staging retained")
    return p


def run_group(top, submit_only=False, attach=False, resume=False):
    """Place-and-route one group, then DRC/LVS/ERC. A blocking batch run
    persists the same receipt as a split submit/attach. `resume` publishes
    the finished route a failed upload left in scratch, without routing."""
    d = BASE / top
    d.mkdir(parents=True, exist_ok=True)
    pnr_req = build_request(top)
    scratch = d / ".klt"
    stage = scratch / "batch" if top in BATCH_GROUPS else d
    out = stage / ".klt" / "place-and-route"
    status = {}
    if not (attach or resume):
        refuse_unpublished(scratch)
    if resume:
        p, _ = load_route(scratch, out, stage / "request.json")
    elif top in BATCH_GROUPS:
        if not attach:
            submit_batch(d, top, pnr_req)
        if submit_only:
            return
        p = collect_batch(d, top)
    else:
        write_json(d / "request.json", pnr_req)
        shutil.rmtree(scratch, ignore_errors=True)
        p = klt("place-and-route", (d / "request.json").relative_to(ROOT),
                "--pdk", PDK, "--format", "json")
    status["place-and-route"] = p.returncode
    if p.returncode != 0:
        (d / "pnr.report.json").write_text(p.stdout)
        (d / "pnr.failure.txt").write_text(
            neutral_paths(p.stdout + "\n" + p.stderr))
        # the checks that needed the stream did not run: recorded as such
        write_json(d / "exit_status.json",
                   {**status, "drc": None, "lvs": None, "erc": None})
        shutil.rmtree(scratch, ignore_errors=True)
        print(top, "place-and-route FAILED", status, flush=True)
        return
    if not resume:
        save_route(scratch, out, top, stage / "request.json", p)
    stream = pack_layout(d, out / f"{top}.gds", route=p, resumed=resume)
    with stream.staged(klt):
        shutil.copy(out / f"{top}.v", d / f"{top}.v")
        (d / "pnr.report.json").write_text(p.stdout)
        record(d, status)
        # Keep the original job record on attach if submission was interrupted.
        if top not in BATCH_GROUPS or (d / "batch-submit.json").is_file():
            shutil.rmtree(scratch, ignore_errors=True)
        else:
            (scratch / "route.json").unlink()
        check_group(top, status)
    pack_reports(d)


CHECKS = ("drc", "lvs", "erc")


def record(d, status):
    """`exit_status.json` after each check, so an interrupted run leaves the
    checks that did not run recorded as null, never as a missing or passing
    one."""
    write_json(d / "exit_status.json",
               {**status, **{k: status.get(k) for k in CHECKS}})


def require_input(check, report, sha):
    if check == "lvs":
        actual = "sha256:" + report["environment"]["layout_sha256"]
    else:
        actual = report["provenance"]["input"]["content_hash"]
    if actual != "sha256:" + sha:
        sys.exit(f"{check.upper()} report belongs to a different stream")


def check_drc(d, top):
    report = d / "drc.report.json"
    if report.exists():
        rep = json.loads(report.read_bytes())
    else:
        with gzip.open(d / "drc.report.json.gz", "rt") as packed:
            rep = json.load(packed)
    require_input("drc", rep, layout_stream.digest(d / f"{top}.gds"))


def write_report(stream, check, text, status=None):
    """Reject a stale tool result before replacing a stored layout's record.
    A tool that failed without a usable report still ran: keep its exit."""
    if stream.stored:
        try:
            require_input(check, json.loads(text), stream.expected())
        except (ValueError, KeyError, TypeError):
            if status is not None:
                record(stream.raw.parent, status)
            sys.exit(f"{stream.name}: {check.upper()} gave no usable report; "
                     "any prior report was left in place")
    (stream.raw.parent / f"{check}.report.json").write_text(text)


def check_group(top, status, reuse_drc=False):
    """DRC, LVS and ERC on the routed stream already in the group directory."""
    d = BASE / top
    stream = layout(d, top)
    gds = stream.raw.relative_to(ROOT)
    if reuse_drc:
        check_drc(d, top)
        if type(status.get("drc")) is not int:
            sys.exit(f"{top}: DRC has no recorded process exit to reuse")
    else:
        p = klt("drc", gds, "--deck", "gf180mcu", "--pdk", PDK, "--format", "json")
        status.update(drc=p.returncode, lvs=None, erc=None)
        write_report(stream, "drc", p.stdout, status)
    status.update(lvs=None, erc=None)
    record(d, status)

    write_json(d / "lvs.request.json",
               lvs_request(top, f"{top}.gds", f"{top}.v"))
    p = klt("lvs", (d / "lvs.request.json").relative_to(ROOT), "--format", "json")
    status["lvs"] = p.returncode
    write_report(stream, "lvs", p.stdout, status)
    record(d, status)

    spec = (BASE / "erc-supply-spec.json").relative_to(ROOT)
    status["erc"], out = run_erc(gds, spec, top)
    write_report(stream, "erc", out)
    record(d, status)
    print(top, status, flush=True)


def resume_checks(top, reuse_drc):
    d = BASE / top
    status = json.loads((d / "exit_status.json").read_text())
    if status["place-and-route"] != 0:
        sys.exit(f"{top}: checks require a recorded successful route")
    stream = layout(d, top)
    if not stream.stored and stream.raw.is_file():
        # An interrupted route may still have its raw output. Check reusable
        # evidence before publishing anything, and store before writing exits.
        if reuse_drc:
            check_drc(d, top)
        pack_layout(d, stream.raw)
        stream.raw.unlink()
    with stream.staged(klt):
        check_group(top, status, reuse_drc)
    pack_reports(d)


def erc_only(top):
    """ERC refresh under `ERC_KLT` on the *committed* stream (#803).

    Stages the selected layout (the reports bind the uncompressed stream) to
    `<top>.gds`, runs `run_erc` against `erc-supply-spec.json`, and only after
    a usable report rewrites `erc.report.json.gz` and the `erc` field of
    `exit_status.json`. Every other committed artifact stays byte-identical,
    and a pre-existing unpacked stream is restored, not removed.
    """
    d = BASE / top
    spec = (BASE / "erc-supply-spec.json").relative_to(ROOT)
    stream = layout(d, top)
    with stream.staged(klt) as (gds, _):
        if (d / "drc.report.json").exists() or (d / "drc.report.json.gz").exists():
            check_drc(d, top)
        rc, out = run_erc(gds.relative_to(ROOT), spec, top)
    status = json.loads((d / "exit_status.json").read_text())
    status["erc"] = rc
    write_report(stream, "erc", out)
    write_json(d / "exit_status.json", status)
    pack_erc(d)
    print(top, "erc", rc, flush=True)


def pack_erc(d):
    (d / "erc.report.json.gz").write_bytes(
        gzip.compress((d / "erc.report.json").read_bytes(), 9, mtime=0))
    (d / "erc.report.json").unlink()


def erc_control():
    """The lowercase supply-spec control (#803): same wavetable_core stream,
    same klt version as `erc_only`, but the retained pre-mapping spec whose
    role names miss the gf180mcu table keys. The committed report must show
    every intended metal level skipped with `missing_antenna_limit` -- the
    coverage check in tests/test_t1_physical_flow.py rejects it. Only the
    `erc` field of the control's exit record is touched."""
    top = "wavetable_core"
    nc = BASE / "negative-control"
    spec = (nc / "erc-supply-spec-lowercase.json").relative_to(ROOT)
    with layout(BASE / top, top).staged(klt) as (gds, _):
        rc, out = run_erc(gds.relative_to(ROOT), spec, top)
    (nc / "erc.report.json").write_text(out)
    pack_erc(nc)
    status = json.loads((nc / "exit_status.json").read_text())
    status["erc"] = rc
    write_json(nc / "exit_status.json", status)
    print("negative-control erc", rc, flush=True)


if __name__ == "__main__":
    # --checks-only resumes from packed or unpacked evidence. --reuse-drc
    # carries the measured exit after binding the saved DRC to this stream.
    # --resume-pnr publishes a finished route whose upload failed.
    # --pack stores new streams and compresses reports. --erc-only and --erc-control refresh
    # ERC under its separate pin on the committed streams.
    args = sys.argv[1:]
    if args and args[0] in ("--compare-stream", "--verify-stream"):
        compare = args[0] == "--compare-stream"
        if len(args) != (3 if compare else 2):
            sys.exit("use --compare-stream PATH.gds REGENERATED or --verify-stream PATH.gds")
        raw = (ROOT / args[1]).resolve()
        if raw.suffix != ".gds" or not raw.is_relative_to(BASE):
            sys.exit("expected a raw .gds path under signoff/t1-physical")
        stream = layout_stream.Layout(ROOT, raw)
        if compare:
            stream.compare(pathlib.Path(args[2]))
        else:
            with stream.staged(klt) as (_, sha):
                print("stored" if stream.stored else "tracked", stream.name, sha)
        sys.exit(0)
    if "--erc-control" in args:
        erc_control()
        sys.exit(0)
    checks_only = "--checks-only" in args
    erc_only_mode = "--erc-only" in args
    submit_only = "--submit-only" in args
    attach = "--attach" in args
    resume = "--resume-pnr" in args
    pack_only_mode = "--pack" in args
    only = {a for a in args if not a.startswith("--")}
    if submit_only and attach:
        sys.exit("choose either --submit-only or --attach")
    if resume and (submit_only or attach or not only):
        sys.exit("--resume-pnr takes a group and neither --submit-only nor --attach")
    if (submit_only or attach) and (not only or not only <= set(BATCH_GROUPS)):
        sys.exit("--submit-only/--attach apply to a batch group only: "
                 f"{', '.join(BATCH_GROUPS)}")
    for top in DIE_UM:
        if only and top not in only:
            continue
        if erc_only_mode:
            erc_only(top)
        elif pack_only_mode:
            pack(BASE / top)
        elif checks_only:
            resume_checks(top, reuse_drc="--reuse-drc" in args)
        else:
            run_group(top, submit_only=submit_only, attach=attach, resume=resume)
