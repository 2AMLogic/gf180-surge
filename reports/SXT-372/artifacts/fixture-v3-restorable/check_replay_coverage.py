#!/usr/bin/env python3
"""Fail unless a store replay's audit covers everything the capture recorded.

    python3 check_replay_coverage.py --capture capture-run.json \
        --replay fx.json chorus.json reverb2.json

The audit CLI exits 0 when it refuses a row, so ``restore-and-replay.sh`` runs
this afterwards. Every capture row needs an audit row that measured that row's
bundle with A, B, C and E coverage, with a leg E result for every captured
effect instance and every observation validated. This checks coverage only: it
grades nothing, and a fully observed NO_VERDICT row is covered. Exit 0 when
complete, 1 with each missing case named. Standard library only.
"""

import argparse
import json
import os
import sys


def key(row):
    """(leaf file, carrier, sequence); ``runner`` is what both records share."""
    name = os.path.basename(str(row.get("runner")))
    return "%s|%s|%s" % (name[len("run_"):-len("_model.py")],
                         row.get("carrier"), row.get("sequence"))


def coverage(capture, replays):
    """Return (missing case messages, {unit: [covered, expected]})."""
    audited, without_runner, missing = {}, [], []
    for doc in replays:
        for row in doc["rows"]:
            if "runner" not in row:
                without_runner.append(row)
            elif key(row) in audited:
                missing.append("%s: more than one audit row" % key(row))
            else:
                audited[key(row)] = row
    counts = {unit: [0, 0] for unit in ("rows", "instances", "observations")}
    if not capture["rows"]:
        missing.append("the capture record holds no rows")
    for want in capture["rows"]:
        k = key(want)
        slots = want["instances"]
        observations = sum(len(i["window_digests"]) for i in slots.values())
        counts["rows"][1] += 1
        counts["instances"][1] += len(slots)
        counts["observations"][1] += observations
        row = audited.get(k)
        if row is None:
            why = "".join(
                "; a refused or unrun row for this carrier says: %s" % r.get("reason")
                for r in without_runner if r.get("carrier") == want["carrier"])
            missing.append("%s: no audit row (instances %s, %d observations)%s"
                           % (k, sorted(slots), observations, why))
            continue
        leg_e = row.get("E_effect_input_observation") or {}
        per_instance = (leg_e.get("inference") or {}).get("per_instance") or {}
        seen = leg_e.get("validated_observations", 0)
        bound = leg_e.get("bundle_sha256") == want["bundle_sha256"]
        problems = []
        if not str(row.get("coverage")).startswith("A,B,C, E"):
            problems.append("row coverage is %r (%s)"
                            % (row.get("coverage"),
                               leg_e.get("reason") or row.get("reason")))
        if not bound:
            problems.append("leg E did not read the captured bundle")
        absent = sorted(set(slots) - set(per_instance))
        if absent:
            problems.append("no leg E result for instance(s) %s" % absent)
        if seen != observations:
            problems.append("%s of %d observations validated" % (seen, observations))
        missing.extend("%s: %s" % (k, p) for p in problems)
        counts["rows"][0] += not problems
        if bound:
            counts["instances"][0] += len(set(slots) & set(per_instance))
            counts["observations"][0] += min(seen, observations)
    return missing, counts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--capture", required=True)
    ap.add_argument("--replay", nargs="+", required=True)
    a = ap.parse_args(argv)
    docs = []
    for path in (a.capture, *a.replay):
        with open(path, encoding="utf-8") as f:
            docs.append(json.load(f))
    missing, counts = coverage(docs[0], docs[1:])
    for message in missing:
        print("MISSING %s" % message, file=sys.stderr)
    print("replay coverage: " + ", ".join(
        "%s %d/%d" % (unit, *n) for unit, n in counts.items()))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
