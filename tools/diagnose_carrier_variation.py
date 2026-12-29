#!/usr/bin/env python3
"""#382 (follow-up of #310 / F-028f-3): one-factor voice-path diagnostic for the
Novuo Reverb 2 carrier on the ALL-OFF dry bus.

CLAIM SCOPE.  Reference-vs-reference repeatability of the pinned engine under
the recorded environment only.  A stable dry variant identifies a CONTRIBUTING
factor for the tested sequences; it is not a determinism claim, not a unique
engine root cause, not original-preset support, and not a model or RTL claim.
Variants are diagnostic/adapted input only (decision record 0019 invariant 4):
nothing here promotes a variant to a fixture or to original-preset coverage,
widens the 3x gate, or applies a seed/drift control (options B/C are routed to
the owner / SXT-017, not applied).  The original wet reference is never
overwritten.

STRUCTURE.  Everything that decides a status (variant matrix, isolation,
read-back accounting, controls, classification) is Python with no oracle
dependency, so it is unit-testable.  Oracle work (``render-shard``) imports the
pinned engine lazily and refuses (BLOCKED) when it is unavailable.  This tool
never launches render grids itself: ``render-shard`` renders exactly one
(variant, sequence) shard in one process; fan-out is the authorized batch
route's job, and ``assemble`` classifies the returned shard files.

Subcommands:
  plan          write the frozen manifest (variants, reps, job ids, outputs)
  check-plan    verify the frozen plan and list selected jobs in order
  check-shard   require a record's observations and print its SHA-256
  probe         check oracle availability; exit 3 + BLOCKED record if absent
  render-shard  ORACLE HOST ONLY: one shard (variant x sequence | control)
  assemble      classify shard files into the transcript (never PASS on gaps)

Original tool, Apache-2.0.  No Surge source, tables or presets are copied;
the engine stays external and is reached only through its Python binding.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ISSUE = 382
SR = 48000
BLOCK = 32
FX_SLOTS = 16
REPS = 20          # per bus, frozen (matches the SXT-028f baseline)
GATE_REPS = 3      # the 3x gate, recorded separately from the stress run

CARRIER_SLUG = "novuo"
CARRIER = "resources/data/patches_3rdparty/A.Liv/Leads/Novuo.fxp"
CONTROL_SLUG = "lapharp"
CONTROL = "resources/data/patches_3rdparty/Luna/MPE/Lap Harp.fxp"
PERTURBER = "resources/data/patches_3rdparty/A.Liv/Keys/Grant Me....fxp"
SEQUENCES = ["seq-notes-coverage-v1", "seq-poly-8-v1"]
POSITIVE_CONTROLS = ["fmcombo", "fmtwang2", "alienappears"]
POSITIVE_CONTROL_SEQ = "seq-poly-8-v1"

DEFAULT_OUT = os.path.join(REPO, "reports", "sxt-012", "diagnostics", "novuo")

STATUSES = ("PASS", "FAIL", "NOT_RUN", "BLOCKED", "NO_VERDICT", "STALE")

# Candidate factors.  `kind` selects how the parameter is resolved from the
# loaded patch dict; resolution against the real binding is itself part of
# the recorded read-back (an unresolvable one is `not_exposed`, a limit, not
# a silent skip).  Names are declared here and verified by the live run only
# (NOT_RUN until then).
SCENES = (0, 1)
OSCS = (0, 1, 2)

# Factors are resolved through the ENGINE'S OWN parameter metadata at run
# time (surgepy getParamInfo / getParamDisplay), never through a slot index
# or a constant name assumed here: surgepy.constants at the pin carries no
# LFO-shape names, and an oscillator's p-slots differ by oscillator type.
UNISON_NAME = "Unison Voices"
LFO_REPLACEMENT = "Sine"
RANDOM_LFO_SHAPES = ("Noise", "Sample & Hold", "S&H", "Sample and Hold")


def _factors():
    out = []
    for sc in SCENES:
        for o in OSCS:
            out.append({"id": f"osc_type_s{sc}_o{o}", "kind": "osc_type",
                        "scene": sc, "osc": o, "target": "ot_sine",
                        "note": "oscillator REPLACEMENT; the loader may reset "
                                "the oscillator's dependent params, which is "
                                "recorded, so the cause is not isolated to a "
                                "scalar"})
        for o in OSCS:
            out.append({"id": f"unison_voices_s{sc}_o{o}", "kind": "unison",
                        "scene": sc, "osc": o, "target": 1})
        out.append({"id": f"noise_level_s{sc}", "kind": "noise_level",
                    "scene": sc, "target": 0.0})
        out.append({"id": f"noise_colour_s{sc}", "kind": "noise_colour",
                    "scene": sc, "target": 0.0,
                    "note": "colour has no effect if level is nonzero-free; "
                            "recorded as tried"})
    # Keep the historical job id so the prior observations remain addressable.
    out.append({"id": "drift_all_osc", "kind": "drift", "target": 0.0,
                "note": "read both native scene drift controls before setting "
                        "both to zero as one factor"})
    for sc in SCENES:
        out.append({"id": f"lfo_random_s{sc}", "kind": "lfo_random",
                    "scene": sc, "target": LFO_REPLACEMENT,
                    "random_sources": list(RANDOM_LFO_SHAPES),
                    "note": "every LFO of the scene whose shape displays as a "
                            "random source (engine display value) is replaced "
                            "by the shape displaying as " + LFO_REPLACEMENT})
    return out


FACTORS = _factors()


class Blocked(Exception):
    """Oracle or batch route unavailable (status BLOCKED)."""


# --------------------------------------------------------------------------
# Pure logic: matrix, isolation, classification.
# --------------------------------------------------------------------------

def build_variants(factors=None):
    """Original plus exactly one variant per factor.

    Every variant is defined relative to the fresh native-loaded ORIGINAL and
    carries exactly one declared factor; nothing accumulates.
    """
    factors = FACTORS if factors is None else factors
    variants = [{"id": "original", "start_from": "original", "factors": []}]
    for f in factors:
        variants.append({"id": f["id"], "start_from": "original",
                         "factors": [f]})
    return variants


def validate_matrix(variants):
    """Return a list of isolation violations (empty == isolated)."""
    bad = []
    ids = [v["id"] for v in variants]
    if len(set(ids)) != len(ids):
        bad.append("duplicate variant ids")
    if not variants or variants[0]["id"] != "original" or variants[0]["factors"]:
        bad.append("first variant must be the unmodified original")
    for v in variants:
        if v.get("start_from") != "original":
            bad.append(f"{v['id']}: does not start from the original")
        if v["id"] != "original" and len(v["factors"]) != 1:
            bad.append(f"{v['id']}: {len(v['factors'])} factors (need exactly 1)")
    return bad


def wet_filenames():
    """Plan order is the separate gate followed by the interleaved stress run."""
    return [f"{phase}-{i + 1:02d}.f32le"
            for phase, count in (("gate", GATE_REPS), ("stress", REPS))
            for i in range(count)]


def plan(variants=None, reps=REPS, out_dir=None):
    if reps != REPS:
        raise ValueError(f"the stress run requires {REPS} repetitions per bus")
    variants = build_variants() if variants is None else variants
    bad = validate_matrix(variants)
    if bad:
        raise ValueError("; ".join(bad))
    out_dir = out_dir or os.path.relpath(DEFAULT_OUT, REPO)
    shards = [{"job_id": "positive-controls", "kind": "positive_control",
               "output": f"{out_dir}/shards/positive-controls.json"}]
    for v in variants:
        for seq in SEQUENCES:
            shards.append({"job_id": f"{CARRIER_SLUG}:{v['id']}:{seq}",
                           "kind": "variant", "variant": v["id"],
                           "sequence": seq,
                           "output": f"{out_dir}/shards/{v['id']}__{seq}.json"})
            if v["id"] == "original":
                directory = f"{out_dir}/original-wet/{seq}"
                shards[-1].update(original_wet_dir=directory, output=f"{directory}/shard.json")
    for seq in SEQUENCES:
        shards.append({"job_id": f"{CONTROL_SLUG}:original:{seq}",
                       "kind": "flake_control", "variant": "original",
                       "sequence": seq,
                       "output": f"{out_dir}/shards/{CONTROL_SLUG}__{seq}.json"})
    return {"schema_version": 2, "issue": ISSUE, "carrier": CARRIER,
            "carrier_slug": CARRIER_SLUG, "control": CONTROL,
            "sequences": SEQUENCES, "reps_per_bus": REPS,
            "original_wet_files": wet_filenames(),
            "original_wet_format": "planar stereo float32 little-endian, left then right",
            "gate_reps": GATE_REPS, "sample_rate": SR, "block_size": BLOCK,
            "perturbing_preset": PERTURBER, "variants": variants,
            "shards": shards,
            "interleaved_control": "lapharp is stress-rendered in the same "
                                   "process/shard family as the carrier",
            "status": "NOT_RUN"}


def bus_summary(hashes):
    counts = {}
    for h in hashes:
        counts[h] = counts.get(h, 0) + 1
    return {"repeats": len(hashes), "distinct_buffers": len(counts),
            "buffer_counts": dict(sorted(counts.items()))}


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def valid_hashes(values, count):
    return isinstance(values, list) and len(values) == count and all(map(valid_hash, values))


def valid_stress(obs):
    if not isinstance(obs, dict) or not valid_hashes(obs.get("hashes_in_order"), REPS):
        return False
    expected = bus_summary(obs["hashes_in_order"])
    counts = obs.get("buffer_counts")
    return (type(obs.get("repeats")) is int and type(obs.get("distinct_buffers")) is int
            and isinstance(counts, dict) and all(type(n) is int for n in counts.values())
            and all(obs.get(k) == v for k, v in expected.items()))


def valid_gate(gate):
    if not isinstance(gate, dict) or not valid_hashes(gate.get("hashes"), GATE_REPS):
        return False
    return gate.get("bit_identical") is (len(set(gate["hashes"])) == 1)


def observation_error(row):
    if not isinstance(row, dict):
        return "missing shard"
    if row.get("status") != "PASS":
        return row.get("reason") or f"shard status: {row.get('status', 'missing')}"
    gates = row.get("gate_3x")
    for bus in ("dry", "wet"):
        if not valid_stress(row.get(bus)):
            return f"incomplete or inconsistent {bus} stress observations"
        if not isinstance(gates, dict) or not valid_gate(gates.get(bus)):
            return f"incomplete or inconsistent {bus} gate"
    return None


def bus_stable(obs):
    return valid_stress(obs) and obs["distinct_buffers"] == 1


def window_distinct(row):
    """Distinct-hash count per bus, separately for the gate and stress windows.

    Only meaningful for a row that passed ``observation_error``.
    """
    return {"gate": {bus: len(set(row["gate_3x"][bus]["hashes"])) for bus in ("dry", "wet")},
            "stress": {bus: len(set(row[bus]["hashes_in_order"])) for bus in ("dry", "wet")}}


def windows_stable(windows):
    """True when no window holds more than one distinct hash within a bus.

    The two windows are never pooled: internally stable windows that disagree
    with each other are still stable.
    """
    return all(n == 1 for buses in windows.values() for n in buses.values())


def classify_control(rows, classify=windows_stable):
    """The Lap Harp control: every sequence must show variation within a window.

    Prospective rule for the #382 run after job 3 (fleet decision of
    2026-12-29).  A sequence passes if either its 3x gate or its stress run
    holds more than one distinct hash within a bus.  ``classify`` is injectable
    so a deliberately broken always-stable classifier can be shown to fail.
    """
    if (len(rows) != len(SEQUENCES) or any(observation_error(r) for r in rows)
            or {r.get("sequence") for r in rows} != set(SEQUENCES)):
        return {"status": "NO_VERDICT", "reason": "incomplete Lap Harp observations"}
    sequences = {}
    for row in rows:
        windows = window_distinct(row)
        sequences[row["sequence"]] = {"distinct_hashes": windows,
                                      "status": "FAIL" if classify(windows) else "PASS"}
    stable = [seq for seq, result in sequences.items() if result["status"] == "FAIL"]
    if stable:
        return {"status": "FAIL", "sequences": sequences,
                "reason": f"Lap Harp classified stable on {stable}"}
    return {"status": "PASS", "sequences": sequences,
            "reason": "Lap Harp varied within a window on every tested sequence"}


def classify_positive_controls(rows):
    if (not isinstance(rows, list) or len(rows) != len(POSITIVE_CONTROLS)
            or not all(isinstance(r, dict) and isinstance(r.get("slug"), str) for r in rows)
            or {r["slug"] for r in rows} != set(POSITIVE_CONTROLS)):
        return {"status": "NO_VERDICT", "reason": "missing or duplicate re-derivations"}
    for r in rows:
        slug = r["slug"]
        sidecar = Path(REPO, "reports", "SXT-028c", "fixtures",
                       f"{slug}__{POSITIVE_CONTROL_SEQ}.json")
        expected = json.loads(sidecar.read_text())["wet"]["sha256"]
        if (r.get("status", "PASS") != "PASS"
                or r.get("gate_3x") != "PASS" or r.get("byte_identical") is not True
                or r.get("sequence") != POSITIVE_CONTROL_SEQ
                or r.get("committed_wet_sha256") != expected
                or r.get("rederived_wet_sha256") != expected):
            return {"status": "NO_VERDICT", "reason": f"failed re-derivation: {slug}"}
    return {"status": "PASS", "reason": "all three wet sha256 re-derived", "rows": rows}


def changed_candidates(before, after):
    """Watched parameters whose value or presence changed."""
    return (before.keys() ^ after.keys()) | {
        key for key in before.keys() & after.keys() if before[key] != after[key]}


def isolation_audit(readback, settled_original=None, factor=None):
    """Distinguish the requested changes from changes to other watched controls."""
    targeted = {k for k, pair in readback["declared"].items() if "skipped" not in pair}
    before, after = readback["candidates_before"], readback["candidates_after"]
    immediate = changed_candidates(before, after)
    # Direct apply_factor callers can inspect the setter alone. Attribution
    # separately requires an actual post-settle snapshot for every render.
    settled = readback.get("candidates_after_settle", after)
    final = changed_candidates(before if settled_original is None else settled_original, settled)
    failure = target_error(factor, readback) if factor is not None else None
    return {"effective": failure is None and bool(final & targeted),
            "target_error": failure, "not_exposed": not readback["declared"],
            "loader_dependent_changes": sorted((immediate | final) - targeted)}


def intended_handles(factor, before, declared):
    kind = factor["kind"]
    if kind == "drift":
        return {f"s{sc}.drift" for sc in SCENES}
    scene = f"s{factor['scene']}"
    if kind == "lfo_random":
        return {k for k in before if re.fullmatch(rf"{scene}\.lfo[0-9]+\.shape", k)}
    if kind == "osc_type":
        return {f"{scene}.o{factor['osc']}.type"}
    if kind == "unison":
        # The slot varies by oscillator. Require a single native name at
        # the planned oscillator, as recorded during handle resolution.
        scope = f"{scene}.o{factor['osc']}."
        if len(declared) == 1:
            name, pair = next(iter(declared.items()))
            if name.startswith(scope) and is_unison_name(pair.get("parameter_name")):
                return {name}
        return set()
    key = "level_noise" if kind == "noise_level" else "noise_colour"
    return {f"{scene}.{key}"}


def target_error(factor, rb):
    """Check the planned handles and their targets against the state used for playback."""
    kind, declared = factor["kind"], rb["declared"]
    before, settled = rb["candidates_before"], rb["candidates_after_settle"]
    if not declared and kind != "drift":
        # A recorded unexposed parameter is ineligible (effective is false).
        return None
    expected = intended_handles(factor, before, declared)
    if not expected or expected != declared.keys():
        return f"expected handles {sorted(expected)}, got {sorted(declared)}"

    # Numeric targets come from the frozen plan. Symbolic targets also
    # retain the numeric value resolved by the pinned binding before any set.
    target = rb.get("target_value")
    if type(target) not in (int, float):
        return f"missing numeric target for {factor['target']}"
    if not isinstance(factor["target"], str) and target != factor["target"]:
        return f"recorded target {target} differs from planned value {factor['target']}"
    failures = []
    for name, pair in declared.items():
        wanted = target
        if kind == "lfo_random":
            display = pair.get("display_before")
            if not isinstance(display, str) or not display:
                failures.append(f"{name} has no initial shape display")
                continue
            random_source = display in factor["random_sources"]
            if ("skipped" not in pair) != random_source:
                failures.append(f"{name} selection disagrees with the initial shape {display!r}")
            wanted_display = factor["target"] if random_source else display
            observed_display = pair.get("display_after_settle")
            if observed_display != wanted_display:
                failures.append(f"{name} displayed {observed_display!r}, expected {wanted_display!r}")
            if not random_source:
                wanted = before[name]
        if settled.get(name) != wanted:
            failures.append(f"{name} read {settled.get(name)!r}, expected {wanted}")
    return ", ".join(failures) or None


def valid_readback(rb, original=False):
    if not isinstance(rb, dict):
        return False
    declared, before, after = (rb.get(k) for k in
                               ("declared", "candidates_before", "candidates_after"))
    if not all(isinstance(d, dict) for d in (declared, before, after)):
        return False
    if original:
        return rb.get("applied") is False and not declared and bool(before) and before == after
    if not declared:
        return rb.get("applied") is False and bool(rb.get("limit"))
    return rb.get("applied") is True and all(
        isinstance(pair, dict) and name in before and name in after
        and type(pair.get("before")) in (float, int) and pair["before"] == before[name]
        and type(pair.get("after")) in (float, int) and pair["after"] == after[name]
        for name, pair in declared.items())


def render_ids():
    """(phase, bus, repetition) of every render a shard's observations rest on."""
    return [(phase, bus, i + 1)
            for phase, count in (("gate", GATE_REPS), ("stress", REPS))
            for bus in ("wet", "dry") for i in range(count)]


def readback_groups(row, original):
    """Every render must have a located read-back taken through settle."""
    last = row.get("readback")
    invalid = "missing or modified original read-back" if original else "invalid read-back"
    if not valid_readback(last, original):
        raise ValueError(invalid)
    if "readbacks" not in row:
        raise ValueError("missing per-render read-backs" if "candidates_after_settle" in last else
                         "only the final pre-settle read-back was retained")

    planned = render_ids()
    remaining = set(planned)
    groups = []
    entries = row["readbacks"]
    if not isinstance(entries, list) or not entries:
        raise ValueError("missing per-render read-backs")
    for entry in entries:
        if (not isinstance(entry, dict) or not isinstance(entry.get("renders"), list)
                or not entry["renders"]):
            raise ValueError("malformed per-render read-backs")
        rb = entry.get("readback")
        for render in entry["renders"]:
            if not isinstance(render, dict):
                raise ValueError("malformed render identity")
            phase, bus, number = (render.get(k) for k in ("phase", "bus", "rep"))
            key = (phase, bus, number)
            if (not isinstance(phase, str) or not isinstance(bus, str) or type(number) is not int
                    or key not in remaining):
                raise ValueError("duplicate or invalid render identity")
            remaining.remove(key)
            if key == planned[-1] and rb != last:
                raise ValueError("last read-back differs from the final render")
        first = entry["renders"][0]
        where = f" ({first['bus']} bus, {first['phase']} repetition {first['rep']})"
        if not valid_readback(rb, original):
            raise ValueError(invalid + where)
        settled = rb.get("candidates_after_settle")
        if not isinstance(settled, dict) or not settled:
            raise ValueError("missing post-settle read-back" + where)
        groups.append((rb, where))
    if remaining:
        raise ValueError("per-render read-backs do not cover every render exactly once")
    return groups


def audit_readbacks(row, *, original=False, baseline=None, factor=None):
    """Audit each distinct state before allowing its renders to support attribution."""
    try:
        groups = readback_groups(row, original)
    except ValueError as exc:
        return None, str(exc)
    last = row["readback"]
    if original:
        baseline = last
    settled_original = baseline["candidates_after_settle"] if baseline is not None else None
    audits = [isolation_audit(rb, settled_original, factor) for rb, _ in groups]
    isolation = {
        "effective": all(a["effective"] for a in audits),
        "not_exposed": all(a["not_exposed"] for a in audits),
        "loader_dependent_changes": sorted({key for a in audits
                                            for key in a["loader_dependent_changes"]}),
    }
    if isolation["loader_dependent_changes"]:
        isolation["dependent_changes_by_group"] = [
            {"first_render": group["renders"][0], "parameters": audit["loader_dependent_changes"]}
            for group, audit in zip(row["readbacks"], audits) if audit["loader_dependent_changes"]]
    for (rb, where), audit in zip(groups, audits):
        for side in ("candidates_before", "candidates_after", "candidates_after_settle"):
            unreadable = [name for name, value in rb[side].items() if type(value) not in (int, float)]
            if unreadable:
                return isolation, f"unreadable watched parameters in {side}: {unreadable}{where}"
        if baseline is not None and rb["candidates_before"] != baseline["candidates_before"]:
            changed = sorted(changed_candidates(baseline["candidates_before"], rb["candidates_before"]))
            return isolation, f"watched baseline differs from the original for {changed}{where}"
        if original and rb["candidates_after_settle"] != settled_original:
            changed = sorted(changed_candidates(settled_original, rb["candidates_after_settle"]))
            return isolation, f"settled original differs between renders for {changed}{where}"
        if settled_original is not None:
            missing = rb["declared"].keys() - settled_original.keys()
            if missing:
                return isolation, f"no settled original value for {sorted(missing)}{where}"
        if audit["target_error"]:
            return isolation, audit["target_error"] + where
        if rb.get("target_value") != last.get("target_value"):
            return isolation, "resolved target differs between renders" + where
        if rb["declared"] != last["declared"]:
            return isolation, "declared read-back differs between renders" + where
    return isolation, None


def reference_error(row, directory, base):
    hashes = row["gate_3x"]["wet"]["hashes"] + row["wet"]["hashes_in_order"]
    refs = row.get("original_wet_references")
    if not isinstance(directory, str) or not isinstance(refs, list) or len(refs) != len(hashes):
        return "missing planned original wet references"
    for name, digest, ref in zip(wet_filenames(), hashes, refs):
        path = os.path.join(directory, name)
        if not isinstance(ref, dict) or ref.get("path") != path or ref.get("sha256") != digest:
            return f"incorrect original wet reference record for {path}"
        artifact = Path(base, path)
        frames = ref.get("frames")
        try:
            if (type(frames) is not int or frames <= 0 or artifact.stat().st_size != 8 * frames
                    or sha256_file(artifact) != digest):
                return f"original wet reference differs: {path}"
        except OSError as e:
            return f"original wet reference unavailable: {e}"
    return None


def evaluate_variant_sequence(entry, baseline, original_error, factor):
    # Return the observations even when the comparison cannot identify a cause.
    if not isinstance(entry, dict):
        return {"status": "NOT_RUN", "reason": "missing shard"}
    result = {k: entry[k] for k in ("readback", "readbacks", "gate_3x", "dry", "wet") if k in entry}
    error = observation_error(entry)
    if error:
        return dict(result, status="NO_VERDICT" if entry else "NOT_RUN", reason=error)
    gate = entry["gate_3x"]["dry"]
    stable = bus_stable(entry["dry"])
    result["dry_stable"] = stable
    result["repeatable_dry"] = (stable and gate["bit_identical"]
                                and gate["hashes"][0] in entry["dry"]["buffer_counts"])
    isolation, error = audit_readbacks(entry, baseline=baseline, factor=factor)
    if isolation:
        result["isolation"] = isolation
    if error or original_error:
        return dict(result, status="NO_VERDICT", reason=error or original_error)
    return dict(result, status="PASS")


def evaluate(shards, plan_doc=None, base=REPO):
    """Classify returned observations and verify original wet bytes against the plan."""
    pd = plan() if plan_doc is None else plan_doc
    variants = pd["variants"]
    pc = classify_positive_controls(shards.get("positive_control"))
    out = {"positive_control": pc, "factors": [], "limits": []}

    def no_verdict(reason):
        return dict(out, status="NO_VERDICT", conclusion=None, reason=reason)

    if (pd.get("reps_per_bus") != REPS or pd.get("gate_reps") != GATE_REPS
            or pd.get("sequences") != SEQUENCES or pd.get("original_wet_files") != wet_filenames()
            or variants != build_variants()):
        return no_verdict("plan differs from the frozen diagnostic")
    if pc["status"] != "PASS":
        return no_verdict("positive-control: " + pc["reason"])

    controls = shards.get("flake_control") or {}
    ctl = classify_control([controls.get(seq) for seq in SEQUENCES])
    out["lap_harp_control"] = dict(ctl, observations=controls)
    if ctl["status"] != "PASS":
        return no_verdict("Lap Harp control: " + ctl["reason"])

    vres = shards.get("variants") or {}
    orig = vres.get("original", {})
    out["original"] = orig
    dirs = {sh["sequence"]: sh.get("original_wet_dir") for sh in pd["shards"]
            if sh["kind"] == "variant" and sh["variant"] == "original"}
    baselines, original_errors = {}, {}
    for seq in SEQUENCES:
        row = orig.get(seq)
        error = observation_error(row)
        if error:
            return no_verdict(f"original:{seq}: {error}")
        _, error = audit_readbacks(row, original=True)
        original_errors[seq] = f"original:{seq}: {error}" if error else None
        if error:
            out["limits"].append(original_errors[seq])
        baselines[seq] = None if error else row["readback"]
        error = reference_error(row, dirs.get(seq), base)
        if error:
            return no_verdict(f"original:{seq}: {error}")
        if bus_stable(row["dry"]):
            return no_verdict(f"original ALL-OFF dry bus stable on {seq}: "
                              "environment does not reproduce F-028f-3")

    tried, identified, incomplete = [], [], []
    for v in variants[1:]:
        fid = v["id"]
        per = vres.get(fid, {})
        results = {s: evaluate_variant_sequence(per.get(s), baselines[s], original_errors[s],
                                                v["factors"][0]) for s in SEQUENCES}
        row = {"factor": fid, "sequences": results}
        dependent = sorted({name for r in results.values()
                            for name in r.get("isolation", {}).get("loader_dependent_changes", [])})
        if dependent:
            out["limits"].append(f"{fid}: loader-dependent changes to {', '.join(dependent)}, "
                                 "cause not isolated to a scalar")
        # Coverage counts recorded setter attempts even when a later check
        # rules out attribution (including legacy pre-settle-only records).
        if any("dry_stable" in r and valid_readback(r.get("readback"))
               and any("skipped" not in pair for pair in r["readback"]["declared"].values())
               for r in results.values()):
            tried.append(fid)
        if any(r["status"] != "PASS" for r in results.values()):
            incomplete.append(fid)
            row["verdict"] = "NO_VERDICT"
        else:
            ok = all(r["repeatable_dry"] and r["isolation"]["effective"]
                     for r in results.values())
            row["verdict"] = "REPEATABLE_DRY" if ok else "STILL_UNSTABLE_OR_INEFFECTIVE"
            if ok and dependent:
                row.update(verdict="NO_VERDICT", reason="watched parameters also changed")
            elif ok:
                identified.append(fid)
        out["factors"].append(row)

    out["factors_tried"] = tried
    out["incomplete_factors"] = incomplete
    if incomplete:
        out.update(status="NO_VERDICT", conclusion=None,
                   reason=f"partial results; incomplete observation for {incomplete}")
        return out
    if identified:
        out.update(status="PASS", contributing_factors=identified,
                   reason="removal of the named factor alone makes the dry "
                          "bus repeatable under the recorded environment on "
                          "the tested sequences",
                   conclusion="repeatable under the recorded environment "
                              "(not a determinism claim): " + ", ".join(identified))
    else:
        out.update(status="NO_VERDICT", conclusion=None,
                   reason="no isolated intervention established dry-bus repeatability; "
                          "factors tried: " + ", ".join(tried))
    return out


# --------------------------------------------------------------------------
# Oracle-facing helpers (lazy imports; used only on the oracle host).
# --------------------------------------------------------------------------

def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def repo_commit():
    try:
        return subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"],
                              capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception as e:  # noqa: BLE001
        return f"unavailable: {e}"


PROVENANCE_NOTE = (
    "engine_commit, submodules, runtime and environment are copied verbatim "
    "from oracle/manifest.json: they describe the pinned oracle build, not "
    "the host that wrote this file, and were not re-derived here. They are "
    "run evidence only when the transcript also carries returned shard "
    "results; a BLOCKED or NOT_RUN transcript used no oracle build at all. "
    "script_sha256 is a one-shot historical provenance stamp of this tool's "
    "bytes at write time (docs/byte-frozen-sources.md), not a live pin.")


def provenance():
    with open(os.path.join(REPO, "oracle", "manifest.json"),
              encoding="utf-8") as f:
        m = json.load(f)
    return {"engine_commit": m["engine"]["commit"],
            "submodules": m.get("submodules"),
            "runtime": m.get("runtime"),
            "environment": m.get("environment"),
            "provenance_note": PROVENANCE_NOTE,
            "script": "tools/diagnose_carrier_variation.py",
            "script_sha256": sha256_file(os.path.abspath(__file__)),
            "repo_commit": repo_commit(),
            "sample_rate": SR, "block_size": BLOCK}


def probe_oracle():
    """Return (ok, error).  Does not render anything."""
    sys.path.insert(0, os.path.join(REPO, "oracle"))
    try:
        import oracle_common as oc
        eng = oc.engine_dir()
        if not os.path.isdir(eng):
            location = Path(eng)
            if location.is_relative_to(REPO):
                location = location.relative_to(REPO)
            return False, f"engine checkout not found: {location}"
        oc.import_surgepy()
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"
    return True, None


def _param_name(s, h):
    """The engine's own parameter name for a handle, or None."""
    try:
        m = re.search(r"Parameter name: (.*)", s.getParamInfo(h) or "")
    except Exception:  # noqa: BLE001  binding without metadata
        return None
    return m.group(1).strip() if m else None


def _param_display(s, h):
    """The engine's own display value for a handle (e.g. 'Noise'), or None."""
    try:
        return (s.getParamDisplay(h) or "").strip() or None
    except Exception:  # noqa: BLE001
        return None


def is_unison_name(name):
    return isinstance(name, str) and (name == UNISON_NAME or name.endswith(" " + UNISON_NAME))


def _unison_slot(s, osc, sc, o):
    """The p-slot or top-level key the engine names Unison Voices.

    Returns (key, handle) with the key read_candidates() uses, or None.
    """
    slots = [(f"s{sc}.o{o}.p{i}", h) for i, h in enumerate(osc.get("p", []))]
    slots += [(f"s{sc}.o{o}.{k}", osc[k]) for k in osc if k != "p"]
    for key, h in slots:
        name = _param_name(s, h)
        if is_unison_name(name):
            return key, h
    return None


def _resolve(s, patch, f):
    """Return {name: param-handle} for the factor's parameters (may be empty)."""
    kind = f["kind"]
    handles = {}
    try:
        if kind == "drift":
            return {f"s{sc}.drift": patch["scene"][sc]["drift"] for sc in SCENES
                    if "drift" in patch["scene"][sc]}
        sc = f["scene"]
        scene = patch["scene"][sc]
        if kind in ("osc_type", "unison"):
            o = f["osc"]
            osc = scene["osc"][o]
            if kind == "osc_type":
                handles[f"s{sc}.o{o}.type"] = osc["type"]
            else:
                found = _unison_slot(s, osc, sc, o)
                if found is not None:
                    handles[found[0]] = found[1]
        elif kind in ("noise_level", "noise_colour"):
            key = "level_noise" if kind == "noise_level" else "noise_colour"
            handles[f"s{sc}.{key}"] = scene[key]
        elif kind == "lfo_random":
            return {f"s{sc}.lfo{i}.shape": lfo["shape"]
                    for i, lfo in enumerate(scene["lfo"])}
    except (KeyError, IndexError, TypeError):
        return {}
    return handles


def _exposed_names(s, patch, f):
    """Describe the available controls at the factor's scope."""
    out = []
    for sc in SCENES if f["kind"] == "drift" else (f["scene"],):
        try:
            scene = patch["scene"][sc]
            if "osc" in f:
                o = f["osc"]
                osc = scene["osc"][o]
                names = [_param_name(s, h) or "?" for h in osc.get("p", [])]
                out.append(f"s{sc}.o{o}: " + ", ".join(names))
            else:
                out.append(f"s{sc}: " + ", ".join(sorted(scene)))
        except (KeyError, IndexError, TypeError):
            continue
    return out


def _target_value(surgepy_constants, f):
    t = f["target"]
    if isinstance(t, str):
        return float(getattr(surgepy_constants, t))
    return float(t)


def _replacement_value(s, patch, f):
    """Value of the shape the engine displays as f['target'] (any scene's
    LFO), else the minimum of the first targeted handle."""
    for sc in SCENES:
        for lfo in patch["scene"][sc].get("lfo", []):
            if "shape" in lfo and _param_display(s, lfo["shape"]) == f["target"]:
                return float(s.getParamVal(lfo["shape"]))
    h = _resolve(s, patch, f)
    if not h:
        raise KeyError("no LFO shape handle")
    return float(s.getParamMin(next(iter(h.values()))))


def read_candidates(s):
    """Normalized native read-back of every candidate factor."""
    patch = s.getPatch()
    out = {}
    for f in FACTORS:
        for name, h in _resolve(s, patch, f).items():
            out[name] = _read(s, h)
    # dependents watched so loader-induced side effects are visible: every
    # parameter slot of every oscillator, and every LFO parameter of both
    # scenes (an LFO shape change may reset the LFO's other parameters)
    for sc in SCENES:
        for o in OSCS:
            try:
                osc = patch["scene"][sc]["osc"][o]
            except (KeyError, IndexError, TypeError):
                continue
            for i, h in enumerate(osc.get("p", [])):
                out.setdefault(f"s{sc}.o{o}.p{i}", _read(s, h))
        for i, lfo in enumerate(patch["scene"][sc].get("lfo", [])):
            for k, h in lfo.items():
                out.setdefault(f"s{sc}.lfo{i}.{k}", _read(s, h))
    return out


def _read(s, h):
    try:
        return float(s.getParamVal(h))
    except Exception as e:  # noqa: BLE001
        return f"unreadable: {type(e).__name__}: {e}"


def apply_factor(s, constants, f):
    """Apply ONE factor to a fresh instance; return the read-back record."""
    before = read_candidates(s)
    if f is None:
        return {"declared": {}, "candidates_before": before,
                "candidates_after": before, "applied": False}
    patch = s.getPatch()
    handles = _resolve(s, patch, f)
    incomplete_drift = f["kind"] == "drift" and (
        len(handles) != len(SCENES) or
        any(type(before.get(name)) not in (int, float) for name in handles))
    if not handles or incomplete_drift:
        if f["kind"] == "unison":
            limit = f"no parameter the engine names '{UNISON_NAME}' on the targeted oscillator(s)"
        elif f["kind"] == "drift":
            limit = "drift requires a readable handle in both scenes"
        else:
            limit = f"{f['kind']} not exposed by the binding in scene {f['scene']}"
        return {"declared": {}, "candidates_before": before,
                "candidates_after": before, "applied": False,
                "limit": limit, "exposed": _exposed_names(s, patch, f)}
    # Determine the full intervention on the untouched patch. A setter may
    # change the displayed shape of a handle later in iteration order.
    declared = {name: {"before": before.get(name)} for name in handles}
    if f["kind"] == "lfo_random":
        tv = _replacement_value(s, patch, f)
        for name, h in handles.items():
            display = _param_display(s, h)
            declared[name]["display_before"] = display
            if display not in f["random_sources"]:
                declared[name]["skipped"] = "not a random source"
    else:
        tv = _target_value(constants, f)
        if f["kind"] == "unison":
            for name, h in handles.items():
                declared[name]["parameter_name"] = _param_name(s, h)
    for name, h in handles.items():
        if "skipped" not in declared[name]:
            s.setParamVal(h, tv)
    after = read_candidates(s)
    for name, pair in declared.items():
        pair["after"] = after.get(name)
    return {"declared": declared, "candidates_before": before,
            "candidates_after": after, "target_value": tv, "applied": True}


def _render_once(surgepy, rfx, preset_abs, seq, fx_off, factor):
    import numpy as np
    import surgepy.constants as C

    s = surgepy.createSurge(float(SR))
    try:
        if not s.loadPatch(preset_abs):
            raise rfx.Refuse(f"loadPatch failed: {preset_abs}")
        s.pitchBend(0, 0)
        s.channelController(0, 64, 0)
        s.channelController(0, 1, 0)
        s.channelController(0, 11, 0)
        s.channelAftertouch(0, 0)
        s.allNotesOff()
        rb = apply_factor(s, C, factor)
        if fx_off:
            for i in range(FX_SLOTS):
                s.setParamVal(s.getPatch()["fx"][i]["type"], C.fxt_off)
        bs = int(s.getBlockSize())
        sbuf = s.createMultiBlock(int(seq.get("settle_s", 0.25) * SR) // bs)
        s.processMultiBlock(sbuf)
        # Type setters can queue a reload. Observe the state after processing
        # it, before the scheduler delivers the first event, on both buses.
        settled = read_candidates(s)
        rb["candidates_after_settle"] = settled
        rb["changes_during_settle"] = sorted(changed_candidates(rb["candidates_after"], settled))
        if factor and factor["kind"] == "lfo_random":
            handles = _resolve(s, s.getPatch(), factor)
            for name, pair in rb["declared"].items():
                pair["display_after_settle"] = (
                    _param_display(s, handles[name]) if name in handles else None)
        if fx_off:
            types = [int(s.getParamVal(s.getPatch()["fx"][i]["type"]))
                     for i in range(FX_SLOTS)]
            if any(t != C.fxt_off for t in types):
                raise rfx.Refuse(f"dry bus: FX types not Off: {types}")
        events = seq["events"]
        notes = [e for e in events if e["type"] in ("note_on", "note_off")]
        last_t = max(e["t"] for e in notes) if notes else 0
        total_blocks = -(-(last_t + int(float(seq.get("tail_s", 2.5)) * SR)) // bs)
        buf = s.createMultiBlock(total_blocks)
        quant = lambda t: -(-t // bs)  # noqa: E731
        done = b = 0
        while b < total_blocks:
            nxt = rfx.rf.dispatch(s, events[done:], b, quant) + done
            if nxt < len(events) and quant(events[nxt]["t"]) <= b:
                raise rfx.Refuse("scheduler failed to advance")
            seg = (total_blocks if nxt >= len(events)
                   else max(quant(events[nxt]["t"]), b + 1))
            s.processMultiBlock(buf, b, seg - b)
            b, done = seg, nxt
        return np.array(buf, dtype="<f4", order="C", copy=True), rb
    finally:
        del s


def render_observations(rec, render, perturb, destination=None, planned_dir=None):
    """Keep both gates and both stress runs even when a gate sees variation."""
    rec["gate_3x"] = {}
    readbacks = []
    references = []
    names = iter(wet_filenames())
    for phase, count in (("gate", GATE_REPS), ("stress", REPS)):
        for bus in ("wet", "dry"):
            hashes = []
            for number in range(1, count + 1):
                if phase == "stress":
                    perturb()
                samples, rb = render(bus == "dry")
                if (samples.ndim != 2 or samples.shape[0] != 2 or samples.shape[1] == 0
                        or samples.dtype.str != "<f4"):
                    raise ValueError("expected planar stereo float32 samples")
                data = samples.tobytes(order="C")
                digest = hashlib.sha256(data).hexdigest()
                hashes.append(digest)
                if bus == "wet" and destination is not None:
                    name = next(names)
                    with (destination / name).open("xb") as f:
                        f.write(data)
                    references.append({"path": os.path.join(planned_dir, name),
                                       "sha256": digest, "frames": samples.shape[1]})
                rec["readback"] = rb
                which = {"phase": phase, "bus": bus, "rep": number}
                for entry in readbacks:
                    if entry["readback"] == rb:
                        entry["renders"].append(which)
                        break
                else:
                    readbacks.append({"readback": rb, "renders": [which]})
            if phase == "gate":
                rec["gate_3x"][bus] = {"hashes": hashes, "bit_identical": len(set(hashes)) == 1}
            else:
                rec[bus] = dict(bus_summary(hashes), hashes_in_order=hashes)
    rec["readbacks"] = readbacks
    if references:
        rec["original_wet_references"] = references
    rec["status"] = "PASS"  # the shard completed; the gates have their own outcomes


def write_original_shard(rec, shard, out_path, render, perturb):
    """Publish the shard and its original buffers together, exactly once."""
    directory = Path(out_path).parent
    if directory.exists():
        raise FileExistsError(f"original wet reference destination exists: {directory}")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as temp:
        staging = Path(temp) / "original"
        staging.mkdir()
        render_observations(rec, render, perturb, staging, shard["original_wet_dir"])
        _write(staging / Path(out_path).name, rec)
        # A concurrent winner has a nonempty directory. rename refuses to replace it.
        staging.rename(directory)


def render_shard(shard, plan_doc, out_path):
    """ORACLE HOST: render one shard. Raises Blocked when unavailable."""
    ok, err = probe_oracle()
    if not ok:
        raise Blocked(err)
    sys.path.insert(0, os.path.join(REPO, "oracle"))
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import oracle_common as oc
    oc.reexec_under_pinned_python(REPO)
    import render_fx_fixtures as rfx
    surgepy = oc.import_surgepy()
    oc.apply_engine_env()
    if (plan_doc.get("reps_per_bus") != REPS or plan_doc.get("gate_reps") != GATE_REPS
            or plan_doc.get("original_wet_files") != wet_filenames()):
        raise ValueError("render-shard requires the frozen repeat counts and original wet destinations")
    rec = {"job_id": shard["job_id"], "kind": shard["kind"],
           "provenance": provenance()}
    if shard["kind"] == "positive_control":
        import render_reverb2_fixtures as rr2
        rec["rows"] = rr2.positive_control(surgepy)
        rec["status"] = classify_positive_controls(rec["rows"])["status"]
    else:
        seq, _p, seq_sha = rfx.rf.load_sequence(shard["sequence"])
        path = CARRIER if shard["kind"] == "variant" else CONTROL
        abs_path = os.path.join(oc.engine_dir(), path)
        perturb = os.path.join(oc.engine_dir(), PERTURBER)
        var = next(v for v in plan_doc["variants"] if v["id"] == shard["variant"])
        factor = var["factors"][0] if var["factors"] else None
        rec.update(sequence=shard["sequence"], sequence_sha256=seq_sha,
                   preset=path, variant=shard["variant"])

        def render(off):
            return _render_once(surgepy, rfx, abs_path, seq, off, factor)

        def perturb_once():
            _render_once(surgepy, rfx, perturb, seq, False, None)

        if shard["kind"] == "variant" and shard["variant"] == "original":
            write_original_shard(rec, shard, out_path, render, perturb_once)
            return rec
        render_observations(rec, render, perturb_once)
    _write(out_path, rec)
    return rec


def read_shard(shard, base=REPO):
    """Validate the identity and hash the exact bytes that were parsed."""
    data = Path(base, shard["output"]).read_bytes()
    record = json.loads(data)
    identity = ("kind", "job_id") if shard["kind"] == "positive_control" else (
        "kind", "job_id", "sequence", "variant")
    if not isinstance(record, dict) or any(record.get(k) != shard[k] for k in identity):
        raise ValueError(f"invalid or mismatched shard: {shard['job_id']}")
    return record, hashlib.sha256(data).hexdigest()


def completion_error(shard, record, base=REPO):
    """Why a record does not count as completed work (None == it does).

    An unstable bus is a valid observation; a self-reported PASS with no
    observations is not.
    """
    if record.get("status") != "PASS":
        return f"shard status {record.get('status')}"
    if shard["kind"] == "positive_control":
        control = classify_positive_controls(record.get("rows"))
        return None if control["status"] == "PASS" else control["reason"]
    error = observation_error(record)
    if not error and shard.get("original_wet_dir"):
        error = reference_error(record, shard["original_wet_dir"], base)
    return error


def read_batch_log(plan_doc, base=REPO):
    """The one batch run's logged output digests, and whether it ran this plan.

    Returns (digests, error): digests is {job_id: (output, sha256)}, or None
    when there is no readable log; error says why the run cannot support a
    contributing-factor claim.
    """
    control = next(sh for sh in plan_doc["shards"] if sh["kind"] == "positive_control")
    directory = Path(base, control["output"]).parent.parent
    try:
        log = json.loads((directory / "batch-shard-log.json").read_bytes())
        order = [e["job_id"] for e in log["shards"]]
        digests = {e["job_id"]: (e["output"], e["output_sha256"])
                   for e in log["shards"] if e["exit_code"] == 0}
        plan_sha = log["inputs"]["plan_sha256"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, f"batch shard log unavailable: {type(exc).__name__}: {exc}"
    try:
        data = (directory / "plan.json").read_bytes()
        same = (hashlib.sha256(data).hexdigest() == plan_sha
                and json.loads(data) == plan_doc)
    except (OSError, ValueError):
        same = False
    planned = [sh["job_id"] for sh in plan_doc["shards"]]
    frozen = [sh["job_id"] for sh in plan()["shards"]]
    errors = []
    if not same:
        errors.append("the batch run did not execute this plan")
    if order != planned or planned != frozen:
        errors.append("logged execution must match the frozen shard order with positive controls first")
    if len(digests) != len(planned):
        errors.append("missing successful shard entries")
    return digests, "; ".join(errors) or None


def load_shards(plan_doc, base=REPO, digests=None, rejected=None):
    """Read shard files named by the plan; absent files stay absent.

    With ``digests``, a file that is not the one the batch run logged is
    rejected and its job id appended to ``rejected``.
    """
    res = {"positive_control": None, "variants": {}, "flake_control": {}}
    for sh in plan_doc["shards"]:
        p = os.path.join(base, sh["output"])
        if not os.path.exists(p):
            continue
        try:
            r, digest = read_shard(sh, base)
            if digests is not None and digests.get(sh["job_id"]) != (sh["output"], digest):
                if rejected is not None:
                    rejected.append(sh["job_id"])
                raise ValueError(f"not the batch run's logged output: {sh['job_id']}")
        except (OSError, ValueError) as exc:
            r = {"status": "NO_VERDICT", "reason": str(exc)}
        if sh["kind"] == "positive_control":
            res["positive_control"] = r.get("rows", []) if r.get("status") == "PASS" else []
        elif sh["kind"] == "flake_control":
            res["flake_control"][sh["sequence"]] = r
        else:
            res["variants"].setdefault(sh["variant"], {})[sh["sequence"]] = r
    return res


def assemble(plan_doc, base=REPO, probe=None):
    """Transcript from shard files.  Oracle unavailable AND no shards ->
    BLOCKED with the actual error (never PASS, never a local fallback)."""
    digests, log_error = read_batch_log(plan_doc, base)
    rejected = []
    shards = load_shards(plan_doc, base, digests, rejected)
    have_any = shards["positive_control"] is not None or shards["variants"] \
        or shards["flake_control"]
    if not have_any:
        ok, err = (probe or probe_oracle)()
        res = {"status": "BLOCKED" if not ok else "NOT_RUN",
               "conclusion": None,
               "reason": (f"oracle/batch route unavailable: {err}" if not ok
                          else "no shard results returned yet"),
               "positive_control": {"status": "NOT_RUN"}, "factors": [],
               "limits": []}
    else:
        res = evaluate(shards, plan_doc, base)
        if rejected:
            log_error = f"files differ from the batch run's logged outputs: {rejected}"
        res["batch_binding"] = {"status": "NO_VERDICT" if log_error else "PASS",
                                "reason": log_error or "plan and returned files "
                                "match one batch run's log"}
        if log_error and (rejected or res["status"] == "PASS"):
            res.pop("contributing_factors", None)
            res.update(status="NO_VERDICT", conclusion=None,
                       reason="no same-run conclusion: " + log_error)
    res["plan_ref"] = {"issue": ISSUE, "reps_per_bus": plan_doc["reps_per_bus"],
                       "sequences": plan_doc["sequences"]}
    res["claim_scope"] = ("reference-vs-reference repeatability under the "
                          "recorded environment; not a determinism claim, not "
                          "original-preset support; variants are adapted "
                          "diagnostic input only")
    assert res["status"] in STATUSES
    return res


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, sort_keys=True)
        f.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("plan", "probe", "assemble", "render-shard", "check-plan", "check-shard"):
        p = sub.add_parser(n)
        p.add_argument("--out-dir", default=DEFAULT_OUT)
        if n == "check-plan":
            p.add_argument("jobs", nargs="*")
        if n in ("render-shard", "check-shard"):
            p.add_argument("--job-id", required=True)
    a = ap.parse_args(argv)
    plan_path = os.path.join(a.out_dir, "plan.json")
    if a.cmd == "plan":
        _write(plan_path, plan(out_dir=os.path.relpath(a.out_dir, REPO)))
        print(f"wrote {plan_path}")
        return 0
    if a.cmd == "probe":
        ok, err = probe_oracle()
        print("oracle available" if ok else f"BLOCKED: {err}")
        return 0 if ok else 3
    try:
        with open(plan_path, encoding="utf-8") as f:
            pd = json.load(f)
    except (OSError, ValueError) as exc:
        ap.error(f"cannot read {plan_path}: {exc}")
    if a.cmd == "check-plan":
        if pd != plan(out_dir=os.path.relpath(a.out_dir, REPO)):
            ap.error("committed plan.json differs from plan() of the committed coordinator")
        jobs = [s for s in pd["shards"] if not a.jobs or s["job_id"] in a.jobs]
        if not jobs or (a.jobs and len(jobs) != len(a.jobs)):
            ap.error("empty, duplicate or unknown job id selection")
        for sh in jobs:
            print(sh["job_id"], sh["output"], sep="\t")
        return 0
    if a.cmd in ("render-shard", "check-shard"):
        sh = next((s for s in pd["shards"] if s["job_id"] == a.job_id), None)
        if sh is None:
            ap.error(f"unknown job id: {a.job_id}")
        if a.cmd == "check-shard":
            try:
                record, digest = read_shard(sh)
            except (OSError, ValueError) as exc:
                ap.error(str(exc))
            error = completion_error(sh, record)
            if error:
                ap.error(f"{a.job_id}: {error}")
            print(digest)
            return 0
        try:
            render_shard(sh, pd, os.path.join(REPO, sh["output"]))
        except Blocked as e:
            print(f"BLOCKED: {e}", file=sys.stderr)
            return 3
        return 0
    res = assemble(pd, base=REPO)
    res["provenance"] = provenance()
    _write(os.path.join(a.out_dir, "transcript.json"), res)
    print(f"{res['status']}: {res.get('reason')}")
    return 0 if res["status"] == "PASS" else (3 if res["status"] == "BLOCKED" else 1)


if __name__ == "__main__":
    sys.exit(main())
