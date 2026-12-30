"""DR-0023 little-endian wire format, exact comparisons and inference."""
import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np


class ReplayRefused(ValueError):
    """An incomplete or contradictory observation cannot establish a boundary."""


SETTLES = (0, 2, 375)
STEREO = np.dtype("V256")  # 32 raw float32 samples per channel, L then R
OBSERVATION = np.dtype([
    ("magic", "<u4"), ("version", "<u2"), ("size", "<u2"), ("block", "<u4"),
    ("slot", "<i4"), ("type", "<i4"), ("processed", "u1"), ("pad", "V3"),
    ("frames", "<u4"), ("reserved", "<u4"), ("input", STEREO), ("output", STEREO),
])
# Block, slot, type, native input-present, then 4 words for each of 12 FX parameters.
CONTEXT = ("<u4", 52)
WITNESS = np.dtype([("context", CONTEXT), ("applied", "<u4")])
DRIVE = np.dtype([("context", CONTEXT), ("input", STEREO)])


def digest(array):
    # There is no observed buffer at zero settle. Follow the DR-0022
    # convention for empty windows rather than recording a data digest.
    return hashlib.sha256(array.tobytes()).hexdigest() if array.size else None


def records(path, dtype):
    size = path.stat().st_size
    if not size or size % dtype.itemsize:
        raise ReplayRefused(f"{path.name}: truncated or empty stream ({size} bytes)")
    return np.fromfile(path, dtype=dtype)


@dataclass
class Trace:
    blocks: np.ndarray
    context: np.ndarray
    applied: np.ndarray

    def summary(self, settle, audio):
        result = {}
        for name, span in (("settle", slice(0, settle)), ("audio", slice(settle, settle + audio)),
                           ("tail", slice(settle + audio, None))):
            blocks = self.blocks[span]
            result[name] = {
                "blocks": len(blocks),
                "applied_blocks": int(self.applied[span].sum()),
                "processed_blocks": int(blocks["processed"].sum()),
                "input_sha256": digest(blocks["input"]),
                "output_sha256": digest(blocks["output"]),
                "processed_sha256": digest(blocks["processed"]),
                "controls_sha256": digest(self.context[span, 3:]),
            }
        return result


def read_traces(directory, slots, length, driven=None):
    """Join the observer and injection witness on the independently expected grid."""
    directory = Path(directory)
    raw = records(directory / "effect_tap.bin", OBSERVATION)
    for key, expected in (("magic", 0x53333754), ("version", 1), ("size", OBSERVATION.itemsize),
                          ("frames", 32), ("reserved", 0)):
        if np.any(raw[key] != expected):
            raise ReplayRefused(f"invalid native observer {key}")
    if np.any(raw["processed"] > 1):
        raise ReplayRefused("invalid native processed bit")
    traces = {}
    for slot, typ in slots.items():
        blocks = raw[raw["slot"] == slot]
        witness = records(directory / f"context-{slot}.bin", WITNESS)
        ctx = witness["context"]
        if len(blocks) != length or len(witness) != length:
            raise ReplayRefused(f"slot {slot}: expected {length} complete blocks and witnesses")
        if (not np.array_equal(blocks["block"], np.arange(length)) or
                not np.array_equal(ctx[:, 0], blocks["block"]) or np.any(blocks["type"] != typ) or
                np.any(ctx[:, 1] != slot) or np.any(ctx[:, 2] != typ) or np.any(ctx[:, 3] > 1)):
            raise ReplayRefused(f"slot {slot}: wrong instance, block order or native context")
        if np.any(witness["applied"] != int(slot == driven)):
            raise ReplayRefused(f"slot {slot}: drive application witness differs")
        if slot == driven and (directory / f"drive-{slot}.bin").stat().st_size != length * DRIVE.itemsize:
            raise ReplayRefused(f"slot {slot}: drive length differs from consumption")
        traces[slot] = Trace(blocks, ctx, witness["applied"])
    return traces


def make_drive(native, settle, donor=None):
    """Own-input drive, or native target context + silent prefix + donor audio/tail."""
    drive = np.zeros(len(native.blocks), dtype=DRIVE)
    drive["context"] = native.context
    if donor is None:
        drive["input"] = native.blocks["input"]
    else:
        drive["input"][settle:] = donor
    return drive


def compare_drive(native, replay, expected_input, *, own):
    if not np.all(replay.applied == 1):
        raise ReplayRefused("missing applied drive")
    if not np.array_equal(native.context, replay.context):
        raise ReplayRefused("native block/slot/control context differs")
    if not np.array_equal(replay.blocks["input"], expected_input):
        raise ReplayRefused("observed stereo input differs from required input")
    if own:
        for field in ("output", "processed"):
            if not np.array_equal(native.blocks[field], replay.blocks[field]):
                raise ReplayRefused(f"own-input {field} differs from native")


def boundary(reason, blocks=None):
    return {"status": "PASS" if blocks is not None else "NO_VERDICT",
            "preroll_blocks": blocks, "reason": reason}


def infer_donor(windows):
    """The three observed target schedules of one donor and one slot. No C input."""
    if set(windows) != set(SETTLES):
        return boundary("missing target settle")
    for phase in ("audio", "tail"):
        for field in ("input_sha256", "controls_sha256"):
            if len({w[phase][field] for w in windows.values()}) != 1:
                return boundary(f"graded {phase} {field} differs across settles")
    outputs = {n: tuple(w[p]["output_sha256"] for p in ("audio", "tail"))
               for n, w in windows.items()}
    if len(set(outputs.values())) == 1:
        return boundary("audio and tail invariant at 0, 2 and 375", 0)
    if outputs[0] == outputs[375]:
        return boundary("zero and fixture agree but early settle differs")
    if any(w["settle"]["processed_blocks"] for w in windows.values()):
        return boundary("zero differs from fixture after processed silence", 375)
    return boundary("output differs without observed processing during settle")


def consensus(cases):
    """Propagate exact ambiguous donor/instance reasons to the row."""
    if not cases:
        return boundary("no observations")
    for key, case in cases.items():
        if case["preroll_blocks"] is None:
            return boundary(f"{key}: {case['reason']}")
    candidates = {case["preroll_blocks"] for case in cases.values()}
    if len(candidates) != 1:
        return boundary("boundary depends on donor or instance")
    return boundary("all compared candidates agree", candidates.pop())


def check_native_prefix(native, matched):
    """Check the zero-filled experiment against each target's native prefix.

    The same-settle donor also gives an output witness for changing only the
    prefix. An equal witness cannot qualify a changed prefix for other donors.
    """
    differences = []
    for slot, donors in matched.items():
        for settle, donor in donors.items():
            observed = donor["targets"][settle]
            reference = native[settle][slot]
            changed_prefix = observed["settle"]["input_sha256"] != reference["settle"]["input_sha256"]
            changed_output = [phase for phase in ("audio", "tail")
                              if observed[phase]["output_sha256"] != reference[phase]["output_sha256"]]
            if changed_prefix or changed_output:
                differences.append({"slot": int(slot), "settle_blocks": int(settle),
                                    "input_changed": changed_prefix, "changed_graded_windows": changed_output})
    if differences:
        return {"status": "NO_VERDICT",
                "reason": "zero-filled pre-roll or graded output differs from native at the same schedule",
                "differences": differences}
    return {"status": "PASS", "reason": "zero-filled prefixes and same-schedule outputs match native",
            "differences": []}
