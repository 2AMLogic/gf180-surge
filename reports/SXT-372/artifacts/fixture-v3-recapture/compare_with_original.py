#!/usr/bin/env python3
"""Compare the fixture-v3 recapture (#908) with the original fixture-v3 records.

    python3 reports/SXT-372/artifacts/fixture-v3-recapture/compare_with_original.py \
        --out reports/SXT-372/artifacts/fixture-v3-recapture/vs-original.json

Reads four committed record groups and writes one JSON record of what is
equal and what differs between the original fixture-schedule capture (host
``c5e7cd5eaa53``, never published) and the recapture on another host whose
bundles are in the artifact store:

* capture records: ``artifacts/fixture-v3/capture-run.json`` against
  ``artifacts/fixture-v3-recapture/capture-run.json`` (bundle digests, the
  four neutrality hashes, per-instance window digests of every observation);
* audit records: ``artifacts/fixture-v3/audit.json`` (the focused rerun) against
  the recapture's replay ``artifacts/fixture-v3-recapture/replay/{fx,chorus,
  reverb2}.json`` (per-instance leg E, boundary, runner, NC-C, comparator
  verdicts by pre-roll, escalation).

It compares committed summaries only: it re-derives nothing from raw bundles
and grades nothing. Coverage (rows, instances and observations compared) is
reported separately from agreement. A field that an agreement count reads must
be recorded on each side: a missing or malformed one stops the comparison,
naming the side, row and field, because two absent values compare equal.
Keys named ``status``/``verdict`` are
never written here; agreement is stated as ``same``/``equal`` booleans so the
record cannot be mistaken for a graded result.

Standard library only.
"""

import argparse
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT = os.path.dirname(os.path.dirname(HERE))
ORIGINAL_CAPTURE = os.path.join(REPORT, "artifacts/fixture-v3/capture-run.json")
ORIGINAL_AUDIT = os.path.join(REPORT, "artifacts/fixture-v3/audit.json")
RECAPTURE = HERE
NEUTRALITY_KEYS = ("tap_on_sha256", "tap_off_sha256", "patched_off_sha256",
                   "unpatched_sha256")
# the invariance legs' row keys in the focused rerun and in the audit CLI
AB_KEYS = {"focused": {"A": "A", "A_early": "A_early", "B": "B",
                       "A0": "A0_repeatability"},
           "cli": {"A": "A_settle_length_invariance",
                   "A_early": "A_early_settle_invariance",
                   "B": "B_construction_invariance",
                   "A0": "A0_repeatability"}}
# the audit emits the A/B-leg runner decision and the leg-E one separately
STATUSES = ("boundary", "runner_boundary_verdict", "leg_e_runner_verdict",
            "nc_c_control")
WINDOW_PHASES = ("settle", "audio", "tail")
WINDOW_DIGESTS = ("input_sha256", "output_sha256")
SETTLES = ("0", "2", "375")
# the candidate pre-rolls leg C gives a comparator verdict for
PREROLLS = ("0", "375")
INSTANCE_IDENTITY = {"slot": int, "scene": str, "chain_position": int,
                     "effect_type": str, "channels": int}


def require_sha256(digest, field):
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise SystemExit(f"{field}: expected a SHA-256 digest")
    return digest


def require(record, field, kind, context):
    """``record[field]`` as a recorded, non-blank value of type ``kind``."""
    value = record.get(field) if isinstance(record, dict) else None
    if type(value) is not kind or (kind in (str, dict) and not value):
        raise SystemExit(f"{context}.{field}: expected a recorded {kind.__name__}")
    return value


def leaf_file(runner):
    """The audit's leaf-file name (fx, chorus, reverb2) of a row's runner.

    The focused rerun writes that name under ``leaf`` and the audit CLI the
    leaf title (``SXT-023 (fx:Delay)``), so rows are joined on the runner.
    """
    name = os.path.basename(str(runner))
    if not (name.startswith("run_") and name.endswith("_model.py")):
        raise SystemExit("not an audited runner: %r" % runner)
    return name[len("run_"):-len("_model.py")]


def row_key(runner, carrier, sequence):
    return "%s|%s|%s" % (leaf_file(runner), carrier, sequence)


def add_unique(out, key, row, what):
    """Index ``row`` under ``key``; a second row would hide the first."""
    if key in out:
        raise SystemExit("duplicate %s %s" % (what, key))
    out[key] = row


def audit_rows_focused(doc):
    out = {}
    for r in doc["rows"]:
        add_unique(out, row_key(r["runner"], r["carrier"], r["sequence"]), r,
                   "original audit row")
    return out


def audit_rows_cli(replays):
    out, not_compared = {}, []
    for path, doc in replays:
        for r in doc["rows"]:
            if "runner" not in r:
                not_compared.append({"leaf": r.get("leaf"),
                                     "carrier": r.get("carrier"),
                                     "status": r.get("status"),
                                     "reason": r.get("reason")})
                continue
            k = row_key(r["runner"], r.get("carrier"), r.get("sequence"))
            add_unique(out, k, r, "recapture audit row (%s)" % path)
    return out, not_compared


def capture_rows(doc):
    out = {}
    for r in doc["rows"]:
        add_unique(out, row_key(r["runner"], r["carrier"], r["sequence"]), r,
                   "capture row")
    return out


def window_observations(row, context):
    """Index observations only after checking all three windows' digests."""
    out = {}
    instances = require(row, "instances", dict, context)
    for slot, inst in instances.items():
        for field, kind in INSTANCE_IDENTITY.items():
            require(inst, field, kind, f"{context} slot {slot}")
        windows = require(inst, "window_digests", dict, f"{context} slot {slot}")
        for settle in SETTLES:
            require(windows, settle, dict, f"{context} slot {slot} window_digests")
        for settle, digests in windows.items():
            for phase in WINDOW_PHASES:
                where = f"{context} slot {slot} settle {settle} {phase} window"
                window = digests.get(phase) if isinstance(digests, dict) else None
                blocks = window.get("blocks") if isinstance(window, dict) else None
                empty = phase == "settle" and settle == "0"
                if type(blocks) is not int or blocks < 0 or (blocks == 0) != empty:
                    raise SystemExit(f"{where}: invalid or missing block count")
                for field in WINDOW_DIGESTS:
                    if empty:
                        if field not in window or window[field] is not None:
                            raise SystemExit(f"{where}.{field}: expected explicit null")
                    else:
                        require_sha256(window.get(field), f"{where}.{field}")
            out[slot, settle] = digests
    return out


def instance_reasons(audit_row, context):
    record = audit_row
    for field in ("E_effect_input_observation", "inference", "per_instance"):
        record = require(record, field, dict, context)
        context = f"{context} {field}"
    return {str(s): {"state": require(v, "status", str, f"{context} {s}"),
                     "reason": require(v, "reason", str, f"{context} {s}")}
            for s, v in record.items()}


def comparator_verdicts(audit_row, context):
    name = "C_model_boundary_vs_engine"
    c = require(audit_row, name, dict, context)
    by_preroll = require(c, "comparator_verdict_by_preroll", dict,
                         f"{context} {name}")
    for preroll in PREROLLS:
        require(by_preroll, preroll, str,
                f"{context} {name}.comparator_verdict_by_preroll")
    return {"by_preroll": by_preroll,
            "model_output_preroll_sensitive": require(
                c, "model_output_preroll_sensitive", bool, f"{context} {name}")}


def escalation_decision(audit_row, context):
    """An explicit null means routing was evaluated; a missing key does not."""
    if "escalation" not in audit_row:
        raise SystemExit(f"{context} escalation: expected a recorded decision")
    decision = audit_row["escalation"]
    if decision is not None and not decision:
        raise SystemExit(f"{context} escalation: expected null or a routing record")
    return decision


def ab_facts(audit_row, focused, context):
    out = {}
    for short, key in AB_KEYS["focused" if focused else "cli"].items():
        ab = require(audit_row, key, dict, context)
        result = "all_buses_repeatable" if short == "A0" else "byte_identical"
        require(ab, result, bool, f"{context} {key}")
        out[short] = {
            "state": require(ab, "status", str, f"{context} {key}"),
            "byte_identical": ab.get("byte_identical"),
            "all_buses_repeatable": ab.get("all_buses_repeatable"),
        }
    return out


def baseline_facts(audit_row, context):
    b = require(audit_row, "baseline", dict, context)
    return {"state": require(b, "status", str, f"{context} baseline"),
            "committed_verdict_class": require(
                b, "committed_verdict_class", str, f"{context} baseline")}


def require_bound_audit_row(key, audit_row, capture_row, source):
    """Refuse an audit row that did not measure this side's capture bundle.

    Rows are joined on runner, carrier and sequence, which a different
    capture of the same case shares.
    """
    measured = (audit_row.get("E_effect_input_observation") or {}).get(
        "bundle_sha256")
    captured = (capture_row or {}).get("bundle_sha256")
    if not measured or measured != captured:
        raise SystemExit(f"{source} {key}: audit row bundle_sha256 {measured} "
                         f"does not match the capture's {captured}")


def decision_status(row, decision, context):
    record = row.get(decision)
    status = record.get("status") if isinstance(record, dict) else None
    if not isinstance(status, str) or not status.strip():
        raise SystemExit(f"{context} {decision}.status: expected a recorded status")
    return status


def compare_audit_row(key, old, new):
    old_context, new_context = f"original {key}", f"recapture {key}"
    focused_old = ab_facts(old, True, old_context)
    focused_new = ab_facts(new, False, new_context)
    # the focused rerun has no row-level status; the CLI row status is
    # recorded for the recapture alone and is not a compared field
    out = {"row_status_recapture": new.get("status"),
           "coverage": {"original": old.get("coverage"),
                        "recapture": new.get("coverage")}}
    e_old = instance_reasons(old, old_context)
    e_new = instance_reasons(new, new_context)
    out["leg_e"] = {
        "instances_original": len(e_old), "instances_recapture": len(e_new),
        "same_slots": sorted(e_old) == sorted(e_new),
        "per_instance": {s: {"original": e_old.get(s), "recapture": e_new.get(s),
                             "same": e_old.get(s) == e_new.get(s),
                             "reason_same": (e_old.get(s) or {}).get("reason")
                             == (e_new.get(s) or {}).get("reason")}
                         for s in sorted(set(e_old) | set(e_new), key=int)},
    }
    out["leg_e"]["instances_same"] = sum(
        1 for v in out["leg_e"]["per_instance"].values() if v["same"])
    out["leg_e"]["reasons_same"] = sum(
        1 for v in out["leg_e"]["per_instance"].values() if v["reason_same"])
    out["statuses"] = {}
    for decision in STATUSES:
        old_status = decision_status(old, decision, f"original {key}")
        new_status = decision_status(new, decision, f"recapture {key}")
        out["statuses"][decision] = {"original": old_status, "recapture": new_status,
                                     "same": old_status == new_status}
    esc_old = escalation_decision(old, old_context)
    esc_new = escalation_decision(new, new_context)
    out["escalation"] = {"original": esc_old, "recapture": esc_new,
                         "same": esc_old == esc_new,
                         "routed_to_12": bool(esc_new)}
    cv_old = comparator_verdicts(old, old_context)
    cv_new = comparator_verdicts(new, new_context)
    out["comparator"] = {"original": cv_old, "recapture": cv_new,
                         "same": cv_old == cv_new}
    out["invariance"] = {"original": focused_old, "recapture": focused_new,
                         "same": focused_old == focused_new}
    b_old = baseline_facts(old, old_context)
    b_new = baseline_facts(new, new_context)
    out["baseline"] = {"original": b_old, "recapture": b_new, "same": b_old == b_new}
    out["all_compared_fields_same"] = all((
        out["leg_e"]["same_slots"],
        out["leg_e"]["instances_same"] == len(out["leg_e"]["per_instance"]),
        all(v["same"] for v in out["statuses"].values()),
        out["escalation"]["same"], out["comparator"]["same"],
        out["invariance"]["same"], out["baseline"]["same"]))
    return out


def neutrality_hashes(row, context):
    neutrality = row.get("neutrality")
    if not isinstance(neutrality, dict):
        neutrality = {}
    return {key: require_sha256(neutrality.get(key), f"{context} neutrality.{key}")
            for key in NEUTRALITY_KEYS}


def capture_facts(row, context):
    """The row-level capture fields that the agreement counts read."""
    require_sha256(row.get("bundle_sha256"), f"{context} bundle_sha256")
    capture = require(row, "capture", dict, context)
    require_sha256(capture.get("sidecar_sha256"),
                   f"{context} capture.sidecar_sha256")
    record = row
    for field in ("neutrality", "diagnostics", "fixture_schedule"):
        record = require(record, field, dict, context)
        context = f"{context} {field}"
    for field in ("committed_wet_sha256", "unpatched_sha256"):
        require_sha256(record.get(field), f"{context}.{field}")
    require(record, "unpatched_reproduces_committed_fixture", bool, context)
    return record


def compare_capture_row(key, old, new):
    old_context, new_context = f"original {key}", f"recapture {key}"
    n_old = neutrality_hashes(old, old_context)
    n_new = neutrality_hashes(new, new_context)
    w_old = window_observations(old, old_context)
    w_new = window_observations(new, new_context)
    diff_obs = sorted("%s@%s" % k for k in set(w_old) | set(w_new)
                      if w_old.get(k) != w_new.get(k))
    inst_meta_same = all(
        {k: v for k, v in old["instances"][s].items() if k != "window_digests"}
        == {k: v for k, v in new["instances"][s].items() if k != "window_digests"}
        for s in set(old["instances"]) & set(new["instances"]))
    fs_old = capture_facts(old, old_context)
    fs_new = capture_facts(new, new_context)
    return {
        "bundle": {"original": {"sha256": old["bundle_sha256"],
                                "bytes": old["bundle_bytes"]},
                   "recapture": {"sha256": new["bundle_sha256"],
                                 "bytes": new["bundle_bytes"]},
                   "sha256_same": old["bundle_sha256"] == new["bundle_sha256"]},
        "sidecar_sha256": {"original": old["capture"]["sidecar_sha256"],
                           "recapture": new["capture"]["sidecar_sha256"],
                           "same": old["capture"]["sidecar_sha256"]
                           == new["capture"]["sidecar_sha256"]},
        "neutrality": {"original": n_old, "recapture": n_new,
                       "same": n_old == n_new,
                       "four_way_equal_original": len(set(n_old.values())) == 1,
                       "four_way_equal_recapture": len(set(n_new.values())) == 1},
        "observations": {
            "original": len(w_old), "recapture": len(w_new),
            "same": sum(1 for k in w_old if k in w_new and w_old[k] == w_new[k]),
            "differing": diff_obs},
        "instance_identity_same": inst_meta_same and
        sorted(old["instances"]) == sorted(new["instances"]),
        "engine_fx_slots_seen": {"original": old.get("engine_fx_slots_seen"),
                                 "recapture": new.get("engine_fx_slots_seen")},
        "fixture_schedule_diagnostic": {
            "original": fs_old, "recapture": fs_new, "same": fs_old == fs_new},
    }


def build_identity(facts):
    tap = facts.get("tap_build") or {}
    if not tap:
        tap = ((facts.get("oracle") or {}).get("identity") or {}).get(
            "buildinfo", {}).get("effect_tap") or {}
    keys = ("tap_commit", "parent_commit", "patch_sha256", "header_sha256",
            "generator_sha256", "submodules_sha256", "surgepy_sha256",
            "surgepy_bytes", "version_string", "build_type", "cmake_generator",
            "compiler", "python_version", "numpy_version", "engine_sample_rate",
            "engine_block_size", "built")
    return {k: tap.get(k) for k in keys}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--original-capture", default=ORIGINAL_CAPTURE)
    ap.add_argument("--original-audit", default=ORIGINAL_AUDIT)
    ap.add_argument("--recapture-capture", default=os.path.join(
        RECAPTURE, "capture-run.json"))
    ap.add_argument("--recapture-replay", nargs="+", default=[
        os.path.join(RECAPTURE, "replay", "%s.json" % leaf)
        for leaf in ("fx", "chorus", "reverb2")])
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    input_paths = (a.original_capture, a.original_audit, a.recapture_capture,
                   *a.recapture_replay)
    original_capture, original_audit, recapture_capture, *replay_paths = map(
        os.path.abspath, input_paths)
    inputs, docs = {}, {}
    for path in dict.fromkeys((original_capture, original_audit, recapture_capture,
                              *replay_paths)):
        with open(path, "rb") as f:
            data = f.read()
        inputs[os.path.relpath(path, REPORT)] = hashlib.sha256(data).hexdigest()
        docs[path] = json.loads(data.decode("utf-8"))
    oc, oa, nc = docs[original_capture], docs[original_audit], docs[recapture_capture]
    o_rows, n_rows = capture_rows(oc), capture_rows(nc)
    oa_rows = audit_rows_focused(oa)
    na_rows, na_not_compared = audit_rows_cli((path, docs[path]) for path in replay_paths)

    rows = {}
    for k in sorted(set(o_rows) | set(n_rows) | set(oa_rows) | set(na_rows)):
        r = {"present": {"original_capture": k in o_rows, "recapture_capture": k in n_rows,
                         "original_audit": k in oa_rows, "recapture_audit": k in na_rows}}
        if k in o_rows and k in n_rows:
            r["capture"] = compare_capture_row(k, o_rows[k], n_rows[k])
        if k in oa_rows:
            require_bound_audit_row(k, oa_rows[k], o_rows.get(k), "original")
        if k in na_rows:
            require_bound_audit_row(k, na_rows[k], n_rows.get(k), "recapture")
        if k in oa_rows and k in na_rows:
            r["audit"] = compare_audit_row(k, oa_rows[k], na_rows[k])
        rows[k] = r
    cap = [r["capture"] for r in rows.values() if "capture" in r]
    aud = [r["audit"] for r in rows.values() if "audit" in r]
    summary = {
        "rows": {"original_capture": len(o_rows), "recapture_capture": len(n_rows),
                 "original_audit": len(oa_rows), "recapture_audit": len(na_rows),
                 "capture_compared": len(cap), "audit_compared": len(aud)},
        "capture": {
            "bundle_sha256_same": sum(r["bundle"]["sha256_same"] for r in cap),
            "sidecar_same": sum(r["sidecar_sha256"]["same"] for r in cap),
            "neutrality_same": sum(r["neutrality"]["same"] for r in cap),
            "four_way_equal_original": sum(r["neutrality"]["four_way_equal_original"] for r in cap),
            "four_way_equal_recapture": sum(r["neutrality"]["four_way_equal_recapture"] for r in cap),
            "observations_original": sum(r["observations"]["original"] for r in cap),
            "observations_recapture": sum(r["observations"]["recapture"] for r in cap),
            "observations_same": sum(r["observations"]["same"] for r in cap),
            "instance_identity_same": sum(r["instance_identity_same"] for r in cap),
            "fixture_schedule_diagnostic_same": sum(
                r["fixture_schedule_diagnostic"]["same"] for r in cap)},
        "audit": {
            "rows_compared": len(aud),
            "row_status_recapture": sorted({str(r["row_status_recapture"]) for r in aud}),
            "leg_e_instances": sum(r["leg_e"]["instances_recapture"] for r in aud),
            "leg_e_instances_same": sum(r["leg_e"]["instances_same"] for r in aud),
            "leg_e_reasons_same": sum(r["leg_e"]["reasons_same"] for r in aud),
            "statuses_same": {k: sum(r["statuses"][k]["same"] for r in aud) for k in STATUSES},
            "escalation_same": sum(r["escalation"]["same"] for r in aud),
            "escalations_routed_to_12": sum(r["escalation"]["routed_to_12"] for r in aud),
            "comparator_same": sum(r["comparator"]["same"] for r in aud),
            "invariance_same": sum(r["invariance"]["same"] for r in aud),
            "baseline_same": sum(r["baseline"]["same"] for r in aud),
            "all_compared_fields_same": sum(r["all_compared_fields_same"] for r in aud),
            "replay_rows_without_runner_not_compared": len(na_not_compared)},
    }
    doc = {
        "schema": "sxt372-recapture-vs-original/1",
        "issue": "#908 (retaining and replaying the fixture-v3 effect-tap capture)",
        "scope": "comparison of committed summaries only: the original "
                 "fixture-v3 capture record and focused audit against the "
                 "recapture record and its store replay. No raw bundle is "
                 "read and nothing is graded. Coverage is reported separately "
                 "from agreement.",
        "inputs_sha256": inputs,
        "environment": {"original": oc.get("environment"),
                        "recapture": nc.get("environment")},
        "tap_build": {"original": build_identity(oc),
                      "recapture": build_identity(nc)},
        "vanilla": {
            "original": {"dir": oc.get("vanilla_dir"),
                         "kind": (oc.get("vanilla_identity") or {}).get("kind"),
                         "module_sha256": next(
                             (r["renders"]["unpatched"]["surgepy_sha256"]
                              for r in oc["rows"]), None)},
            "recapture": {"dir": nc.get("vanilla_dir"),
                          "kind": (nc.get("vanilla_identity") or {}).get("kind"),
                          "module_sha256": next(
                              (r["renders"]["unpatched"]["surgepy_sha256"]
                               for r in nc["rows"]), None)}},
        "rows": rows,
        "replay_rows_not_compared": na_not_compared,
        "summary": summary,
    }
    tb = doc["tap_build"]
    tb["same_fields"] = sorted(k for k in tb["original"] if tb["original"][k] is not None
                               and tb["original"][k] == tb["recapture"].get(k))
    tb["differing_fields"] = sorted(k for k in tb["original"] if tb["original"][k] != tb["recapture"].get(k))
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
        f.write("\n")
    print(json.dumps(summary, indent=1, sort_keys=True))
    print("wrote", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
