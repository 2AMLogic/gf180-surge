"""The DR-0023 decision and native gate on generated, non-musical blocks."""
import errno
import hashlib
import importlib
import json
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

r = importlib.import_module("oracle.sxt372-effect-replay.streams")
driver = importlib.import_module("oracle.sxt372-effect-replay.run_replay")


def trace():
    length = 6
    blocks = np.zeros(length, dtype=r.OBSERVATION)
    blocks["block"] = np.arange(length)
    blocks["type"] = 1
    for key, value in (("size", r.OBSERVATION.itemsize), ("magic", 0x53333754),
                       ("version", 1), ("frames", 32)):
        blocks[key] = value
    for i in range(length):
        blocks["input"][i] = bytes([i]) * 256
        blocks["output"][i] = bytes([2 * i]) * 256
    context = np.zeros((length, 52), dtype="<u4")
    context[:, 0] = np.arange(length)
    context[:, 2] = 1
    return r.Trace(blocks, context, np.zeros(length, dtype="<u4"))


def own():
    native = trace()
    replay = deepcopy(native)
    replay.applied[:] = 1
    return native, replay


@pytest.mark.parametrize("field", ["input", "shift", "output", "processed", "context", "slot", "applied"])
def test_native_equivalence_refuses_each_difference(field):
    native, replay = own()
    r.compare_drive(native, replay, native.blocks["input"], own=True)
    if field in ("input", "output"):
        # Last byte of the right channel of the final tail block.
        data = bytearray(replay.blocks[field][-1].tobytes())
        data[-1] ^= 1
        replay.blocks[field][-1] = bytes(data)
    elif field == "shift":
        replay.blocks["input"] = np.roll(replay.blocks["input"], 1)
    elif field == "processed":
        replay.blocks[field][0] ^= 1
    elif field == "context":
        replay.context[2, 4] ^= 1
    elif field == "slot":
        replay.context[:, 1] = 4
    else:
        replay.applied[1] = 0
    with pytest.raises(r.ReplayRefused):
        r.compare_drive(native, replay, native.blocks["input"], own=True)


@pytest.mark.parametrize("damage", ["missing tail", "truncated context", "surplus drive",
                                    "shifted blocks", "wrong slot", "capture not driven"])
def test_reader_requires_complete_aligned_applied_stream(tmp_path, damage):
    native, replay = own()
    observer = tmp_path / "effect_tap.bin"
    witness = tmp_path / "context-0.bin"
    drive = tmp_path / "drive-0.bin"
    words = np.zeros(len(native.blocks), dtype=r.WITNESS)
    words["context"] = native.context
    words["applied"] = replay.applied
    native.blocks.tofile(observer)
    words.tofile(witness)
    r.make_drive(native, 0).tofile(drive)
    r.read_traces(tmp_path, {0: 1}, len(words), 0)
    if damage == "missing tail":
        native.blocks[:-1].tofile(observer)
    elif damage == "truncated context":
        witness.write_bytes(witness.read_bytes()[:-1])
    elif damage == "surplus drive":
        drive.write_bytes(drive.read_bytes() + bytes(1))
    elif damage == "shifted blocks":
        np.roll(native.blocks, 1).tofile(observer)
    elif damage == "wrong slot":
        words["context"][:, 1] = 4
        words.tofile(witness)
    else:
        words["applied"] = 0
        words.tofile(witness)
    with pytest.raises(r.ReplayRefused):
        r.read_traces(tmp_path, {0: 1}, len(words), 0)


def test_matched_drive_uses_target_context_silent_prefix_and_complete_donor():
    native = trace()
    donor = np.roll(native.blocks["input"][2:], 1)
    drive = r.make_drive(native, 2, donor)
    assert drive["input"][:2].tobytes() == bytes(512)
    assert np.array_equal(drive["input"][2:], donor)
    assert np.array_equal(drive["context"], native.context)


@pytest.mark.parametrize("has_memory", [True, False])
def test_changed_prefix_leaves_production_open_even_if_same_donor_output_agrees(has_memory):
    native, replay = own()
    settle = 2
    donor = native.blocks["input"][settle:]
    replay.blocks["input"] = r.make_drive(native, settle, donor)["input"]
    for capture in (native, replay):
        state = 0
        for block in capture.blocks:
            state = (state if has_memory else 0) + block["input"].tobytes()[0]
            block["output"] = bytes([state]) * r.STEREO.itemsize
    assert np.array_equal(native.blocks["input"][settle:], replay.blocks["input"][settle:])
    qualified = r.check_native_prefix(
        {settle: {7: native.summary(settle, 2)}},
        {7: {settle: {"targets": {settle: replay.summary(settle, 2)}}}},
    )
    assert qualified["status"] == "NO_VERDICT"
    assert qualified["differences"] == [
        {"slot": 7, "settle_blocks": 2, "input_changed": True,
         "changed_graded_windows": ["audio", "tail"] if has_memory else []},
    ]


def windows():
    return {n: {p: {"input_sha256": "i", "output_sha256": "o", "controls_sha256": "c",
                    "processed_blocks": n if p == "settle" else 2}
                for p in ("settle", "audio", "tail")} for n in r.SETTLES}


def test_boundary_uses_each_window_and_observed_zero():
    cases = windows()
    assert r.infer_donor(cases)["preroll_blocks"] == 0
    cases[0]["tail"]["output_sha256"] = "changed"
    assert r.infer_donor(cases)["preroll_blocks"] == 375
    cases[375]["settle"]["processed_blocks"] = cases[2]["settle"]["processed_blocks"] = 0
    assert r.infer_donor(cases)["status"] == "NO_VERDICT"
    del cases[0]
    assert r.infer_donor(cases)["status"] == "NO_VERDICT"


@pytest.mark.parametrize(("n", "field"), [(375, "input_sha256"), (0, "controls_sha256"),
                                          (2, "output_sha256")])
def test_ambiguous_donor_stays_open(n, field):
    cases = windows()
    cases[n]["tail"][field] = "changed"
    assert r.infer_donor(cases)["status"] == "NO_VERDICT"


def test_every_instance_and_donor_must_resolve_and_agree():
    assert r.consensus({0: r.boundary("x", 0), 4: r.boundary("y", 375)})["status"] == "NO_VERDICT"
    assert r.consensus({2: r.boundary("x", 0), 375: r.boundary("y")})["status"] == "NO_VERDICT"


def test_failed_gate_stops_whole_inventory_before_grading(monkeypatch, tmp_path):
    rows = driver.selected_rows(False)
    monkeypatch.setattr(driver, "build_pair", lambda _: (None, {}, None, "", {}))
    monkeypatch.setattr(driver.Experiment, "acquire", lambda self: None)

    def fail(self):
        raise r.ReplayRefused("missing tail")

    monkeypatch.setattr(driver.Experiment, "own_input_gate", fail)
    monkeypatch.setattr(driver.Experiment, "matched", lambda self: pytest.fail("graded after refusal"))
    monkeypatch.setattr(driver.Experiment, "compare_model", lambda self: pytest.fail("C after refusal"))
    record = {"rows": []}
    assert driver.execute(rows, record, None, tmp_path, False) == 2
    assert len(record["rows"]) == 15
    assert sum(len(row["instances"]) for row in record["rows"]) == 16
    assert record["rows"][0]["native_gate"] == "BLOCKED"
    assert all(row["boundary"]["status"] == "NO_VERDICT" for row in record["rows"])
    assert all(row["nc_c"]["status"] == "NOT_RUN" for row in record["rows"])


def test_missing_metallic_fixture_preserves_required_slots_and_blocks_grading(monkeypatch, tmp_path):
    missing = driver.REPO / "reports/sxt-023/fixtures/metallic__seq-notes-coverage-v1.json"
    read_text = Path.read_text

    def read_fixture(path, *args, **kwargs):
        if path == missing:
            raise FileNotFoundError(errno.ENOENT, "No such file or directory", str(path))
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_fixture)
    monkeypatch.setattr(driver, "build_pair", lambda _: pytest.fail("opened oracle with a missing fixture"))
    monkeypatch.setattr(driver.Experiment, "matched", lambda self: pytest.fail("graded after refusal"))
    monkeypatch.setattr(driver.Experiment, "compare_model", lambda self: pytest.fail("C after refusal"))
    record = {"rows": []}
    assert driver.execute(driver.selected_rows(False), record, None, tmp_path, False) == 2
    assert len(record["rows"]) == 15
    assert sum(len(row["instances"]) for row in record["rows"]) == 16
    metallic = next(row for row in record["rows"] if row["carrier"] == "metallic")
    assert [instance["slot"] for instance in metallic["instances"]] == [0, 4]
    assert metallic["native_gate"] == metallic["coverage"] == metallic["status"] == "BLOCKED"
    assert missing.name in metallic["open_reason"]
    assert metallic["controls"]["slot 4 into 0"] == {
        "status": "NOT_RUN", "reason": metallic["open_reason"]}
    assert missing.name in record["stop"]
    assert all(row["boundary"]["preroll_blocks"] is None for row in record["rows"])
    assert all(row["nc_c"]["status"] == "NOT_RUN" for row in record["rows"])


def test_required_control_must_demonstrate_refusal_before_grading(monkeypatch, tmp_path):
    monkeypatch.setattr(driver, "build_pair", lambda _: (None, {}, None, "", {}))
    for method in ("acquire", "own_input_gate", "failure_controls"):
        monkeypatch.setattr(driver.Experiment, method, lambda self: None)
    monkeypatch.setattr(driver.Experiment, "matched", lambda self: pytest.fail("graded without controls"))
    record = {"rows": []}
    assert driver.execute(driver.selected_rows(False), record, None, tmp_path, False) == 2
    assert "required negative control one sample did not demonstrate refusal" in record["stop"]
    assert all(row["nc_c"]["status"] == "NOT_RUN" for row in record["rows"])


@pytest.mark.parametrize(("wrong_verdict", "declared_verdict", "prefix", "control", "status"), [
    ("FAIL", "PASS", "PASS", "PASS", "PASS"),
    ("PASS", "PASS", "PASS", "FAIL", "NO_VERDICT"),
    ("FAIL", "FAIL", "PASS", "NO_VERDICT", "NO_VERDICT"),
    ("FAIL", "NO_VERDICT", "PASS", "NO_VERDICT", "NO_VERDICT"),
    ("FAIL", "PASS", "NO_VERDICT", "PASS", "NO_VERDICT"),
    ("FAIL", "FAIL", "NO_VERDICT", "NO_VERDICT", "NO_VERDICT"),
])
def test_row_requires_declared_candidate_pass_and_native_prefix(monkeypatch, tmp_path, wrong_verdict,
                                                               declared_verdict, prefix, control, status):
    runner, carrier, path = driver.selected_rows(True)[0]
    row = (runner, carrier, json.loads(path.read_text()), path)
    record = {"boundary": r.boundary("measured", 375), "status": "NO_VERDICT",
              "native_prefix": {"status": prefix, "reason": "matched prefix changes the graded output"}}
    experiment = driver.Experiment(row, record, (None, {}, None, "", {}), tmp_path)
    legs = {str(n): {"silent_preroll_blocks": n, "metrics": {"verdict_class": verdict}}
            for n, verdict in [(0, wrong_verdict), (375, declared_verdict)]}
    monkeypatch.setattr(driver.aud, "offline_c", lambda *args: {
        "model_output_preroll_sensitive": True, "legs": legs})
    committed = {"verdict_class": "PASS"}
    monkeypatch.setattr(driver.aud, "baseline_check", lambda *args: {
        "committed_verdict_class": "PASS", "committed_metrics": committed})
    experiment.compare_model()
    assert record["status"] == status
    assert record["nc_c"]["status"] == control
    assert record["nc_c"]["declared_boundary_verdict"] == declared_verdict
    assert record["nc_c"]["wrong_boundary_verdicts"] == {"0": wrong_verdict}
    assert record["model_comparison"]["legs"] == legs
    assert record["boundary"]["preroll_blocks"] == 375
    if prefix == "PASS" and declared_verdict != "PASS":
        assert record["route_to_12"] == {"old": committed, "new": legs["375"]["metrics"]}
    else:
        assert "route_to_12" not in record


def test_retained_leg_r_joins_native_replay_and_donor_windows():
    """Check the reported comparisons from retained digests, without an oracle."""
    report = json.loads((Path(driver.REPO) / "reports/SXT-372/leg-r/all-rows.json").read_text())
    pilot = json.loads((Path(driver.REPO) / "reports/SXT-372/leg-r/pilot.json").read_text())
    assert pilot["pilot"] and "stop" not in pilot
    for capture in (pilot, report):
        build = capture["build"]
        assert build["generator_sha256"] == capture["sources_sha256"][build["generator"]]
    rows = {(row["carrier"], row["sequence"]): row for row in report["rows"]}
    inventory = driver.selected_rows(False)
    assert not report["pilot"] and "stop" not in report
    assert len(rows) == len(report["rows"]) == len(inventory) == 15
    for runner, carrier, path in inventory:
        row = rows[carrier["slug"], carrier["seq"]]
        sidecar = json.loads(path.read_text())
        instances = driver.expected_instances(runner, carrier)
        assert row["instances"] == instances
        assert row["windows"] == driver.aud.expected_tap_blocks(sidecar)
        assert row["native_gate"] == "PASS" and row["coverage"] == "run"
        assert set(row["neutrality"]) == {"tap_on", "tap_off", "patched_off", "unpatched"}
        assert set(row["neutrality"].values()) == {row["a0"]["375"]["tap_on"]}
        assert set(row["matched"]) == {str(i["slot"]) for i in instances}
        candidates = {}
        for slot, donors in row["matched"].items():
            assert set(donors) == {str(n) for n in r.SETTLES}
            for donor, case in donors.items():
                windows = {int(n): w for n, w in case["targets"].items()}
                assert set(windows) == set(r.SETTLES)
                for n, observed in windows.items():
                    a0 = row["a0"][str(n)]
                    assert a0["wet_sha256"] == [a0["tap_on"]] * driver.aud.LIVE_REPEATS
                    for phase, length in (("settle", n), ("audio", row["windows"]["audio_blocks"]),
                                          ("tail", row["windows"]["tail_blocks"])):
                        native = row["native"][str(n)][slot][phase]
                        own_input = row["equivalence"][str(n)][slot][phase]
                        assert native["blocks"] == length and native["applied_blocks"] == 0
                        assert own_input == dict(native, applied_blocks=length)
                        actual = observed[phase]
                        assert actual["applied_blocks"] == actual["blocks"] == length
                        assert actual["controls_sha256"] == native["controls_sha256"]
                        required = (hashlib.sha256(bytes(length * r.STEREO.itemsize)).hexdigest()
                                    if phase == "settle" else row["native"][donor][slot][phase]["input_sha256"])
                        assert actual["input_sha256"] == (required if length else None)
                assert case["boundary"] == r.infer_donor(windows)
                candidates[f"slot {slot} donor {donor}"] = case["boundary"]
        assert row["boundary"] == r.consensus(candidates)
        prefix = r.check_native_prefix(row["native"], row["matched"])
        assert row["native_prefix"] == prefix
        expected_changes = ["audio"] if carrier["seq"] == driver.NOTES else []
        if carrier["slug"] == "moire1":
            assert prefix["status"] == "NO_VERDICT"
            assert prefix["differences"] == [
                {"slot": 7, "settle_blocks": 2, "input_changed": True, "changed_graded_windows": []},
                {"slot": 7, "settle_blocks": 375, "input_changed": True,
                 "changed_graded_windows": expected_changes},
            ]
        else:
            assert prefix["status"] == "PASS"
        declared = row["boundary"]["preroll_blocks"]
        if declared is None:
            assert row["nc_c"]["status"] == "NOT_RUN" and row["status"] == "NO_VERDICT"
        elif row["model_comparison"]["model_output_preroll_sensitive"]:
            wrong = str(375 if declared == 0 else 0)
            actual = row["model_comparison"]["legs"][wrong]["metrics"]["verdict_class"]
            declared_verdict = row["model_comparison"]["legs"][str(declared)]["metrics"]["verdict_class"]
            assert row["nc_c"]["wrong_boundary_verdicts"] == {wrong: actual}
            assert row["nc_c"]["declared_boundary_verdict"] == declared_verdict
            qualified = actual == "FAIL" and declared_verdict == prefix["status"] == "PASS"
            assert row["status"] == ("PASS" if qualified else "NO_VERDICT")


def test_matched_refusal_is_local_after_native_equivalence(monkeypatch, tmp_path):
    rows = driver.selected_rows(False)
    monkeypatch.setattr(driver, "build_pair", lambda _: (None, {}, None, "", {}))
    for method in ("acquire", "own_input_gate"):
        monkeypatch.setattr(driver.Experiment, method, lambda self: None)
    monkeypatch.setattr(driver.Experiment, "failure_controls", lambda self: self.record["controls"].update(
        {name: {"status": "PASS"} for name in self.record["controls"]}))
    first_sequence = rows[0][1]["seq"]

    def match(self):
        if self.carrier["seq"] == first_sequence:
            raise r.ReplayRefused("graded controls changed")
        self.record.update(coverage="run", boundary=r.boundary("measured", 375))

    monkeypatch.setattr(driver.Experiment, "matched", match)
    monkeypatch.setattr(driver.Experiment, "compare_model", lambda self: self.record.update(status="PASS"))
    record = {"rows": []}
    assert driver.execute(rows, record, None, tmp_path, False) == 2
    refused, completed = record["rows"][:2]
    assert all(row["native_gate"] == "PASS" for row in record["rows"])
    assert refused["coverage"] == "BLOCKED" and refused["nc_c"]["status"] == "NOT_RUN"
    assert "graded controls changed" in refused["boundary"]["reason"]
    assert completed["coverage"] == "run" and completed["status"] == "PASS"
