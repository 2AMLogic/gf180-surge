#!/usr/bin/env python3
"""One bounded P&R trial for a group, kept out of the committed dirs (#804).

    python3 signoff/t1-physical/trial.py <group> <slug> --set key=value [...]

--resume-pnr publishes a finished place-and-route that an earlier run of this
trial saved in scratch but could not store, without routing again. It refuses
unless the request on disk is byte-identical to the --set rebuild and the
saved record names its producer and matches the driver outputs.

Builds the group's request exactly as regen.py writes it (regen.build_request),
applies the --set overlays (dotted path, one request setting per trial by
contract), and runs, inside signoff/t1-physical/trials/<group>/<slug>/:
place-and-route, DRC, LVS (reference = the trial's own as-built netlist),
the connectivity probe and the geometry probe. Nothing in the committed
group directories is read except the baseline request/netlist, and nothing
there is written.

Router diagnostics are retained under openroad-logs/<invocation-id>/
before klt scratch is removed. Every command, exit
code and wall time lands in run.json together with the baseline-relative
request diff and the outcome summary. Sequential, single run at a time;
place-and-route alone is ~40 minutes for ext_mem_instr.
"""
import gzip
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import open_pin_probe  # noqa: E402
import regen  # noqa: E402

BASE = ROOT / "signoff" / "t1-physical"
PDK = regen.PDK


def launch_geometry_probe(group, tdir):
    """The one geometry-probe launch both trial paths use (#881): the packed
    trial stream, its output record and the connectivity record as bare
    names under the trial directory, mirroring the connectivity probe's
    `regen.klt(..., cwd=tdir)` launch: the probe records argv as given, so
    relative argv keeps host paths out of the retained record. Returns the
    completed subprocess result."""
    return subprocess.run(
        [sys.executable, str(HERE / "pin_geometry_probe.py"), group,
         "--stream", f"{group}.gds.gz", "--out",
         "pin_geometry_probe.json", "--conn", "open_pin_probe.json"],
        cwd=tdir, capture_output=True, text=True, env=os.environ)


def write_json(path, obj):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(obj, indent=2) + "\n")
    pending.replace(path)


def set_path(obj, dotted, value):
    keys = dotted.split(".")
    cur = obj
    for k in keys[:-1]:
        cur = cur[int(k)] if isinstance(cur, list) else cur[k]
    last = keys[-1]
    if isinstance(cur, list):
        cur[int(last)] = value
    else:
        cur[last] = value


def deep_diff(a, b, path=""):
    """(path, baseline_value, trial_value) for every leaf that differs,
    added or removed between the baseline request and the trial request.
    Lists diff element by element ([i] path segments, len changes as
    additions/removals) so a one-leaf overlay stays a one-leaf diff."""
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            p = f"{path}.{k}" if path else k
            if k not in a:
                out.append((p, None, b[k]))
            elif k not in b:
                out.append((p, a[k], None))
            else:
                out += deep_diff(a[k], b[k], p)
    elif isinstance(a, list) and isinstance(b, list):
        for i in range(max(len(a), len(b))):
            p = f"{path}[{i}]"
            if i >= len(a):
                out.append((p, None, b[i]))
            elif i >= len(b):
                out.append((p, a[i], None))
            else:
                out += deep_diff(a[i], b[i], p)
    elif a != b:
        out.append((path or "<root>", a, b))
    return out


def archive_driver_outputs(out, tdir):
    # The generated stage scripts are the proof a request leaf reached the
    # flow (the placebo trial's density leaf never did); keep them out of
    # the scratch that is deleted below. m4-strap-offset-0p0's own scripts
    # were archived by hand mid-run the same way before this line existed.
    scripts = sorted(out.glob("pnr_*.tcl"))
    if scripts:
        (tdir / "pnr-scripts").mkdir(exist_ok=True)
        for s in scripts:
            shutil.copy(s, tdir / "pnr-scripts" / s.name)
    logs = out / "openroad-logs"
    if logs.is_dir():
        retained_logs = tdir / "openroad-logs"
        if retained_logs.exists():
            shutil.rmtree(retained_logs)
        logs.rename(retained_logs)


def qualifies(steps):
    """The four #804 acceptance observations, all on the trial stream."""
    probe = steps["open-pin-probe"]
    lvs = steps["lvs"]
    return (probe["exit"] == 0 and probe["input_pins_examined"] > 0
            and not probe["open_input_pins"]
            and lvs["exit"] == 0 and lvs["status"] == "match"
            and lvs["power_connectivity"] not in (None, "mismatch")
            and steps["drc"]["exit"] == 0 and steps["drc"]["status"] == "clean")


def main():
    args = sys.argv[1:]
    sets = []
    group = slug = None
    resume_pnr = False
    rerun_geometry = False
    it = iter(args)
    for a in it:
        if a == "--set":
            sets.append(next(it))
        elif a == "--resume-pnr":
            resume_pnr = True
        elif a == "--rerun-geometry":
            rerun_geometry = True
        elif group is None:
            group = a
        elif slug is None:
            slug = a
    if group is None or slug is None or not sets:
        raise SystemExit(__doc__)
    if group not in regen.DIE_UM:
        raise SystemExit(f"unknown group {group}")
    if not os.environ.get("PDK_ROOT"):
        raise SystemExit("PDK_ROOT must be set (the probes resolve the "
                         "pinned liberty/LEF under it; it is never recorded)")

    tdir = BASE / "trials" / group / slug
    stream = regen.layout(tdir, group)
    tdir.mkdir(parents=True, exist_ok=True)
    run = {"schema": "gf180-surge.pnr-trial/1", "group": group, "slug": slug,
           "sets": sets, "commands": [], "steps": {},
           "argv": ["python3", str((HERE / "trial.py").relative_to(ROOT)), *args]}

    if rerun_geometry:
        # Repair path for the first m4-strap-offset-0p0 run: the
        # connectivity probe's scratch cleanup deleted the trial's
        # unpacked <group>.gds before the geometry probe opened it
        # (same filename, fixed in the same change: the geometry probe
        # now reads the packed .gds.gz). Re-executes only the geometry
        # step against the same stream and rewrites its run.json entry;
        # the failed attempt stays in commands.
        run_path = tdir / "run.json"
        if not run_path.is_file():
            raise SystemExit("--rerun-geometry: no run.json to repair")
        run = json.loads(run_path.read_text())
        if not ((stream.stored or stream.archive.is_file())
                and (tdir / "open_pin_probe.json").is_file()):
            raise SystemExit("--rerun-geometry: layout or connectivity record missing")
        t0 = time.monotonic()
        gp = launch_geometry_probe(group, tdir)
        dt = round(time.monotonic() - t0, 1)
        print(f"[trial] pin-geometry-probe (rerun): exit {gp.returncode} "
              f"in {dt}s", flush=True)
        if gp.returncode != 0:
            print(gp.stdout[-2000:], gp.stderr[-2000:], flush=True)
            raise SystemExit("--rerun-geometry: probe still failing")
        first = next((c for c in run["commands"] if c["step"] == "pin-geometry-probe"), None)
        error = first.get("error") if first else None
        run["commands"].append({
            "step": "pin-geometry-probe", "exit": gp.returncode,
            "seconds": dt,
            "note": f"re-execution after {error}" if error else "geometry re-execution",
        })
        geo = json.loads((tdir / "pin_geometry_probe.json").read_text())
        result = {"exit": gp.returncode, "isolated_input_masters":
                  geo["summary"]["masters_with_isolated_inputs"]}
        if first:
            detail = f" ({error}; see commands)" if error else ""
            result["first_attempt"] = f"exit {first['exit']}{detail}"
        run["steps"]["pin-geometry-probe"] = result
        write_json(run_path, run)
        print(f"[trial] pin-geometry-probe summary: "
              f"{run['steps']['pin-geometry-probe']}", flush=True)
        return
    request = regen.build_request(group)
    # The trial request lives two levels deeper than the group request, so
    # the netlist path must be recomputed; recorded separately so the
    # request_diff stays exactly the one setting the trial changes.
    synth = ROOT / "signoff" / "t1-item1" / group / f"{group}_synth.v"
    request["netlist"] = os.path.relpath(synth, tdir)
    netlist_rewrite = {
        "group_request": regen.build_request(group)["netlist"],
        "trial_request": request["netlist"],
        "reason": "trial requests live at trials/<group>/<slug>/; the "
                  "referenced bytes are the same committed netlist",
    }
    for s in sets:
        key, _, raw = s.partition("=")
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            value = raw
        set_path(request, key, value)
    # A resume adopts outputs of the saved request: validate it before any
    # write, and never rewrite it (it may predate the current defaults).
    if resume_pnr:
        saved = tdir / "request.json"
        if (not saved.is_file()
                or saved.read_text() != json.dumps(request, indent=2) + "\n"):
            raise SystemExit(
                "--resume-pnr: request.json on disk is missing or differs "
                "from the --set rebuild; refusing to adopt artifacts of a "
                "different trial")
    else:
        regen.refuse_unpublished(tdir / ".klt")
        write_json(tdir / "request.json", request)
    baseline = json.loads((BASE / group / "request.json").read_text())
    diff = [d for d in deep_diff(baseline, request)
            if d[0] != "netlist"]
    run["request_diff"] = [
        {"path": p, "baseline": a, "trial": b} for p, a, b in diff]
    run["netlist_path_rewrite"] = netlist_rewrite
    print(f"[trial] request diff: {run['request_diff']}", flush=True)

    def step(name, fn):
        t0 = time.monotonic()
        p = fn()
        dt = round(time.monotonic() - t0, 1)
        run["commands"].append({"step": name, "exit": p.returncode,
                                "seconds": dt, "argv": list(map(str, p.args))})
        print(f"[trial] {name}: exit {p.returncode} in {dt}s", flush=True)
        return p

    req_rel = (tdir / "request.json").relative_to(ROOT)
    scratch = tdir / ".klt"
    out = scratch / "place-and-route"
    if resume_pnr:
        # The command, exit, time and report are the saved ones, measured by
        # the run that routed. Nothing here is rebuilt from current defaults.
        p, saved = regen.load_route(scratch, out, tdir / "request.json", group)
        run["steps"]["place-and-route"] = {
            "exit": p.returncode, "status": "adopted_saved_route",
            "adoption": {k: saved[k] for k in ("argv", "revision", "request_sha256", "outputs")},
        }
        run["commands"].append({
            "step": "place-and-route", "exit": p.returncode,
            "seconds": saved["seconds"], "argv": p.args,
            "note": "run by an earlier invocation, adopted from its saved record",
        })
        print("[trial] resuming after saved place-and-route", flush=True)
    else:
        revision = regen.layout_stream.design_revision(ROOT)
        p = step("place-and-route",
                 lambda: regen.klt("place-and-route", req_rel, "--pdk", PDK,
                                   "--format", "json"))
        run["steps"]["place-and-route"] = {"exit": p.returncode}
        if p.returncode != 0:
            (tdir / "pnr.report.json").write_text(p.stdout)
            (tdir / "pnr.failure.txt").write_text(
                regen.neutral_paths(p.stdout + "\n" + p.stderr))
            archive_driver_outputs(out, tdir)
            for name in ("drc", "lvs", "open-pin-probe", "pin-geometry-probe"):
                run["steps"][name] = {"status": "NOT_RUN", "exit": None}
            write_json(tdir / "run.json", run)
            print("[trial] place-and-route FAILED; downstream steps NOT_RUN",
                  flush=True)
            return
        saved = regen.save_route(scratch, out, group, tdir / "request.json", p, revision,
                                 seconds=run["commands"][-1]["seconds"])

    run_path = tdir / "run.json"
    run["route_id"] = saved["id"]
    run["check_pin"] = regen.PIN
    for name in ("drc", "lvs", "open-pin-probe", "pin-geometry-probe"):
        run["steps"][name] = {"exit": None, "status": "NOT_RUN"}
    if resume_pnr and run_path.exists():
        previous = json.loads(run_path.read_text())
        if previous.get("route_id") == saved["id"]:
            if previous.get("check_pin", regen.PIN) != regen.PIN:
                raise SystemExit(f"--resume-pnr: check pin changed to {regen.PIN}. "
                                 f"Resume with {previous['check_pin']} to reuse these checks.")
            run = previous

    def check(name, *args):
        # Reuse only a completed measurement from this launch, bound to
        # the staged stream. A rejected report never marks a step complete.
        result = run["steps"][name]
        if "report_sha256" in result:
            raw = tdir / f"{name}.report.json"
            text = (raw.read_bytes() if raw.exists() else
                    gzip.decompress(raw.with_suffix(".json.gz").read_bytes()))
            if hashlib.sha256(text).hexdigest() != result["report_sha256"]:
                raise SystemExit(f"{name}: saved trial report changed")
            regen.require_input(name, json.loads(text), stream.expected())
            return
        measured = step(name, lambda: regen.klt(name, *args, "--format", "json"))
        run["steps"][name] = {"exit": measured.returncode}
        write_json(run_path, run)
        regen.write_report(stream, name, measured.stdout)
        report = json.loads(measured.stdout)
        result = {"exit": measured.returncode, "status": report.get("status")}
        if name == "drc":
            result["violations"] = report.get("violation_count")
        else:
            result.update(errors=report.get("error_count"), power_connectivity=(
                report.get("power_connectivity") or {}).get("status"))
        if stream.stored:
            result["report_sha256"] = hashlib.sha256(measured.stdout.encode()).hexdigest()
        run["steps"][name] = result
        write_json(run_path, run)

    with regen.pack_layout(tdir, out / f"{group}.gds", saved):
        write_json(run_path, run)
        (tdir / "pnr.report.json").write_text(p.stdout)
        shutil.copy(out / f"{group}.v", tdir / f"{group}.v")
        archive_driver_outputs(out, tdir)
        check("drc", stream.raw.relative_to(ROOT), "--deck", "gf180mcu", "--pdk", PDK)
        write_json(tdir / "lvs.request.json",
                   regen.lvs_request(group, f"{group}.gds", f"{group}.v"))
        check("lvs", (tdir / "lvs.request.json").relative_to(ROOT))

    regen.pack_reports(tdir)

    def record_extraction(result):
        # A failed download never reaches this point. Even a zero exit
        # gives no verdict until the probe has parsed the extracted SPICE.
        run["commands"].append({
            "step": "open-pin-probe", "exit": result.returncode,
            "seconds": round(time.monotonic() - t0, 1), "argv": list(map(str, result.args))})
        run["steps"]["open-pin-probe"] = {
            "exit": result.returncode, "status": "FAIL" if result.returncode else "NO_VERDICT"}
        write_json(run_path, run)

    t0 = time.monotonic()
    # A failed fetch or extraction must never pick up a prior probe record.
    open_pin_probe.probe(group, d=tdir, stream_gz=f"{group}.gds.gz",
                         on_extract=record_extraction)
    conn = json.loads((tdir / "open_pin_probe.json").read_text())
    inputs = [f for f in conn["findings"] if f["direction"] == "input"]
    run["steps"]["open-pin-probe"] = {
        "exit": 0,
        "single_pin_nets": conn["summary"]["single_pin_nets"],
        "open_input_pins": [f["instance"] for f in inputs],
        "input_pins_examined": conn["pins_examined"].get("input", 0),
    }

    write_json(run_path, run)
    t0 = time.monotonic()
    gp = launch_geometry_probe(group, tdir)
    run["commands"].append({"step": "pin-geometry-probe", "exit":
                            gp.returncode,
                            "seconds": round(time.monotonic() - t0, 1)})
    print(f"[trial] pin-geometry-probe: exit {gp.returncode}", flush=True)
    if gp.returncode != 0:
        if stream.stored:
            run["steps"]["pin-geometry-probe"] = {"exit": gp.returncode}
        else:
            run["steps"].pop("pin-geometry-probe")
        if "FileNotFoundError" in gp.stderr:
            run["commands"][-1]["error"] = "FileNotFoundError"
        print(gp.stdout[-2000:], gp.stderr[-2000:], flush=True)
    else:
        geo = json.loads((tdir / "pin_geometry_probe.json").read_text())
        run["steps"]["pin-geometry-probe"] = {
            "exit": gp.returncode,
            "isolated_input_masters":
                geo["summary"]["masters_with_isolated_inputs"],
        }

    run["erc"] = {"status": "NOT_RUN",
                  "reason": "ERC is outside this placement trial's acceptance."}
    ok = qualifies(run["steps"])
    run["qualifies"] = ok
    write_json(tdir / "run.json", run)
    shutil.rmtree(scratch, ignore_errors=True)
    print(f"[trial] {group}/{slug}: "
          f"inputs={run['steps']['open-pin-probe']['open_input_pins']} "
          f"lvs={run['steps']['lvs']['status']} "
          f"drc={run['steps']['drc']['status']} "
          f"qualifying={ok}", flush=True)


if __name__ == "__main__":
    main()
