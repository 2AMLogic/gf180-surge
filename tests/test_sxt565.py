#!/usr/bin/env python3
"""#565 (SXT-565) -- rebuilt DR-0006 / DR-0007 tap oracles: pinned identities and a gate that can fail.

What this pins, and what it does NOT:

  * PINS: for each rebuilt tap oracle (``sxt028a-tap``, ``sxt028c-tap``) the
    committed provenance record names exactly the committed generator
    script's bytes (sha256), the header that script emits, the
    ``build.json`` branch and build directory, and a stored tarball whose
    sha256, size and ``artifact:`` URI the record, the artifact manifest and
    ``oracle/manifest.json`` agree on; and the rebuilt identity is never the
    lost original's. It re-derives the AW-49 gate comparison from the two
    committed captures (the committed fixture and the committed fresh
    capture) and requires the recorded verdicts, legs and per-array
    identities to reproduce. It runs the gate's failure controls live, on
    temporary copies, and requires every one to be detected.
  * DOES NOT: run the oracle, rebuild anything, fetch from the store, or
    establish that any rebuild reproduces another host's build byte for
    byte. It makes no fidelity, preset-support or licence claim, and the
    recorded gate outcome is evidence about one rebuild, not about Surge.
"""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORD = os.path.join(REPO, "reports", "SXT-565")
ARTIFACTS = os.path.join(RECORD, "artifacts")
VARIANTS = ("sxt028a-tap", "sxt028c-tap")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _json(*rel):
    with open(os.path.join(REPO, *rel), encoding="utf-8") as f:
        return json.load(f)


def _gate():
    spec = importlib.util.spec_from_file_location(
        "sxt565_equivalence_gate", os.path.join(REPO, "oracle", "sxt565_equivalence_gate.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------- identities
@pytest.mark.parametrize("variant", VARIANTS)
def test_provenance_pins_the_committed_generator_bytes(variant):
    rec = _json("reports", "SXT-565", "artifacts", f"tap-build-provenance-{variant}.json")
    assert rec["patch"]["generator"] == f"oracle/{variant}/apply_tap_patch.py"
    assert _sha256(os.path.join(REPO, rec["patch"]["generator"])) == rec["patch"]["generator_sha256"]
    emitted = subprocess.run(
        [sys.executable, os.path.join(REPO, rec["patch"]["generator"]), "--print-header-sha256"],
        capture_output=True, text=True, check=True).stdout.strip()
    assert emitted == rec["patch"]["header_sha256"]
    cfg = _json("oracle", variant, "build.json")
    assert cfg["branch"] == rec["engine"]["tap_branch"]
    assert cfg["build_dir_rel"] == rec["build"]["build_dir"]
    assert cfg["header_rel"] == rec["patch"]["header_rel"]
    assert rec["engine"]["pin"] == _json("oracle", "manifest.json")["engine"]["commit"]
    assert rec["engine"]["parent_is_pin"] is True and rec["engine"]["commits_on_top_of_pin"] == 1
    assert rec["engine"]["tree_clean"] is True
    assert rec["patch"]["observation_only"] is True
    short = rec["engine"]["tap_version_string"].rsplit(".", 1)[1]
    assert rec["engine"]["tap_version_string"] == f"1.4.{cfg['branch']}.{short}"
    assert rec["engine"]["tap_branch_commit"].startswith(short)
    assert rec["patch"]["diff_files"] == sorted([cfg["header_rel"], *rec["patch"]["edited_files"]])


@pytest.mark.parametrize("variant", VARIANTS)
def test_rebuilt_identity_is_not_the_lost_original(variant):
    rec = _json("reports", "SXT-565", "artifacts", f"tap-build-provenance-{variant}.json")
    lost = rec["engine"]["lost_original"]
    assert lost["header_sha256"] != rec["patch"]["header_sha256"]
    assert lost["version_string"] != rec["engine"]["tap_version_string"]
    assert not rec["engine"]["tap_branch_commit"].startswith(lost["branch_commit"])
    assert lost["recorded_in"].startswith(("decision-records/", "reports/"))


@pytest.mark.parametrize("variant", VARIANTS)
def test_prebuilt_is_pinned_in_the_private_store(variant):
    rec = _json("reports", "SXT-565", "artifacts", f"tap-build-provenance-{variant}.json")
    store = rec["store"]
    assert "http" not in json.dumps(store).lower(), "the broker URL never enters the repository"
    manifest = _json(store["manifest"])
    hits = [e for e in manifest["entries"] if e["sha256"] == store["tarball_sha256"]]
    assert len(hits) == 1
    entry = hits[0]
    assert entry["size"] == store["tarball_bytes"] and entry["name"] == store["tarball"]
    assert entry["uri"].startswith("artifact:")
    sel = _json("oracle", "manifest.json")["prebuilt_tap"][variant]["linux-x86_64"]
    assert sel["sha256"] == entry["sha256"] and sel["uri"] == entry["uri"]
    assert sel["artifact"] == entry["name"] and sel["bytes"] == entry["size"]
    assert sel["tap_version_string"] == rec["engine"]["tap_version_string"]
    assert sel["tap_branch_commit"] == rec["engine"]["tap_branch_commit"]
    assert sel["build_dir_rel"] == rec["build"]["build_dir"]
    assert sel["provenance"] == f"reports/SXT-565/artifacts/tap-build-provenance-{variant}.json"


# --------------------------------------------------------------- the AW-49 leg
def _aw49_inputs(gate):
    rec = _json("reports", "SXT-565", "artifacts", "gate-aw49.json")
    stem = f"{gate.AW49_CASE[0]}__{gate.AW49_CASE[1]}"
    committed = os.path.join(gate.AW49_COMMITTED_DIR, f"{stem}-aw49-taps.npz")
    fresh = os.path.join(RECORD, "fixtures", f"{stem}-aw49-taps.npz")
    seeds = rec["fpd_seeds"]
    return rec, committed, fresh, seeds["committed_fpdL"], seeds["fresh_fpdL"], \
        gate.committed_c_modulation_of(), rec["seed_independent_detail"]["onset_block"]


def test_gate_aw49_record_reproduces_from_the_committed_captures():
    gate = _gate()
    rec, committed, fresh, c_fpdL, f_fpdL, c_mod, onset = _aw49_inputs(gate)
    sidecar = _json("reports", "SXT-565", "fixtures", f"{gate.AW49_CASE[0]}__{gate.AW49_CASE[1]}.json")
    assert sidecar["taps"]["fpd_records"][0][0] == f_fpdL
    res = gate.compare_aw49_taps(committed, fresh, c_fpdL, f_fpdL, c_mod, onset)
    assert res["verdict"] == rec["verdict"]
    assert res["seed_independent_legs"] == rec["seed_independent_legs"]
    assert res["summary"] == rec["summary"]
    assert res["seed_dependent_comparison"] == rec["seed_dependent_comparison"]
    assert res["named_difference"] == rec["named_difference"]
    assert {k: v["identity"] for k, v in res["arrays"].items()} == \
        {k: v["identity"] for k, v in rec["arrays"].items()}
    for side in ("committed", "fresh"):
        assert res["capture_invariants"][side]["summary"] == \
            rec["capture_invariants"][side]["summary"]
    # a difference is only ever reported in the seed-dependent class
    assert rec["verdict"]["seed_independent"] == "PASS"
    assert rec["difference_confined_to_seed_dependent_class"] is True
    assert set(rec["named_difference"]["arrays_differing"]) <= set(gate.SEED_DEPENDENT)


def test_gate_aw49_negative_controls_are_detected_live(tmp_path):
    gate = _gate()
    _, committed, fresh, _, f_fpdL, c_mod, onset = _aw49_inputs(gate)
    controls = gate.aw49_negative_controls(committed, fresh, f_fpdL, c_mod,
                                           fixtures_dir=None, work_root=str(tmp_path),
                                           onset_blocks=onset)
    ids = [c["id"] for c in controls]
    assert {"NC-1-countM-perturbed", "NC-3-vibM-shifted-early-one-sample",
            "NC-5-wrong-seed-recorded", "NC-8-fresh-capture-truncated"} <= set(ids)
    assert all(c["detected"] for c in controls), [c["id"] for c in controls if not c["detected"]]


def test_gate_aw49_record_carries_detected_controls_and_legs():
    rec = _json("reports", "SXT-565", "artifacts", "gate-aw49.json")
    assert rec["negative_controls_all_detected"] is True
    assert all(c["detected"] for c in rec["negative_controls"])
    assert {"NC-M1-gal-out-perturbed", "NC-M2-vibm-one-sample-early"} <= \
        {c["id"] for c in rec["negative_controls"]}
    leg = rec["leg_verdict"]
    for key in ("seed_independent", "capture_invariants", "dsp_neutrality_in_tool",
                "sidecar_meta", "model_conditioned_leg", "negative_controls"):
        assert leg[key].startswith("PASS"), (key, leg[key])
    assert leg["named_difference"] == rec["named_difference"]
    assert rec["dsp_neutrality_in_tool"] == {
        "probe_deterministic_taps_off_x2": True, "probe_taps_on_eq_taps_off": True,
        "cross_build_baseline_eq": True,
        "cross_build_baseline_build": rec["dsp_neutrality_in_tool"]["cross_build_baseline_build"]}
    model = _json("reports", "SXT-565", "artifacts", "model-leg-compare-fresh.json")
    assert model["verdict"].startswith("PASS") and model["state_diagnostics"]["countM_agree"]


# --------------------------------------------------------------- the Chorus leg
def test_gate_chorus_controls_are_detected_live(tmp_path):
    gate = _gate()
    controls = gate.chorus_negative_controls(gate.CHORUS_COMMITTED_DIR, work_root=str(tmp_path))
    assert {c["id"] for c in controls} == {"NC-C1-wet-wav-one-bit-flipped",
                                           "NC-C2-sidecar-wrong-hash-right-bytes"}
    assert all(c["detected"] for c in controls)


def test_gate_chorus_record_is_bit_exact_taps_on_off_and_cross_build():
    rec = _json("reports", "SXT-565", "artifacts", "gate-chorus.json")
    assert rec["verdict"] == "PASS" and rec["matched"] == "6/6" and rec["mismatched"] == []
    for row in rec["fixtures"].values():
        for leg in ("taps_on", "taps_off"):
            assert all(v["bytes_match_committed"] and v["fresh_on_disk_sha256"] == v["committed_sha256"]
                       for v in row[leg].values()), leg
        assert row["determinism_gate_fresh"] is True
    assert rec["cross_build_baseline"]["verdict"] == "PASS"
    assert rec["negative_controls_all_detected"] is True
    assert all(r.startswith("1.4.sxt028c-tap.") for r in rec["engine_version_strings"])


# --------------------------------------------------------------- definition pins
def test_gate_definition_knobs_match_the_record():
    gate = _gate()
    rec = _json("reports", "SXT-565", "artifacts", "gate-aw49.json")
    d = rec["gate_definition"]
    assert d["seed_independent_arrays"] == list(gate.SEED_INDEPENDENT) == ["countM", "countI"]
    assert d["seed_dependent_arrays"] == list(gate.SEED_DEPENDENT)
    assert d["recurrence_tol"] == gate.RECURRENCE_TOL == 1e-12
    assert d["drift_rel_tol"] == gate.DRIFT_REL_TOL == 1.5e-4
    assert d["model_leg_db_window"] == gate.MODEL_LEG_DB_WINDOW == 20.0
    assert d["recurrence_window"] == [gate.RECURRENCE_START, gate.RECURRENCE_START + gate.RECURRENCE_LEN]
    chorus = _json("reports", "SXT-565", "artifacts", "gate-chorus.json")
    assert chorus["gate_definition"]["sha256"] == d["sha256"], "both legs were graded by one gate definition"


def test_status_vocabulary_in_the_new_records():
    """Verdict-position strings in the new reports use the six statuses."""
    canonical = ("PASS", "FAIL", "NOT_RUN", "BLOCKED", "NO_VERDICT", "STALE")
    problems = []

    def walk(node, where):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("status", "verdict", "comparison", "result") and isinstance(v, str):
                    tok = v.split(" ", 1)[0].split("(", 1)[0].rstrip(":")
                    if tok not in canonical:
                        problems.append((where, k, v))
                walk(v, where + "/" + k)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{where}[{i}]")

    for name in sorted(os.listdir(ARTIFACTS)):
        if name.endswith(".json"):
            walk(_json("reports", "SXT-565", "artifacts", name), name)
    assert not problems, problems


def test_fetch_tap_prebuilt_refuses_without_a_manifest_entry(tmp_path):
    script = os.path.join(REPO, "oracle", "fetch_tap_prebuilt.sh")
    manifest = _json("oracle", "manifest.json")
    assert set(manifest["prebuilt_tap"]) == set(VARIANTS)
    bad = tmp_path / "manifest.json"
    stripped = dict(manifest)
    stripped.pop("prebuilt_tap")
    bad.write_text(json.dumps(stripped))
    env = dict(os.environ, ORACLE_MANIFEST=str(bad), ORACLE_PREBUILT_ROOT=str(tmp_path / "root"))
    r = subprocess.run([script, "sxt028a-tap"], capture_output=True, text=True, env=env)
    assert r.returncode == 2 and "REFUSING" in r.stderr and "no prebuilt_tap" in r.stderr
    r = subprocess.run([script, "sxt037-tap"], capture_output=True, text=True, env=env)
    assert r.returncode == 2 and "usage" in r.stderr
    r = subprocess.run([script, "sxt028c-tap"], capture_output=True, text=True,
                       env=dict(os.environ, ORACLE_PREBUILT_ROOT=str(tmp_path / "empty")))
    assert r.returncode == 2 and "vanilla prebuilt is not installed" in r.stderr
