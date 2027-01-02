"""Coverage checks shared by the voice and Sine exactness harnesses."""

import re
from pathlib import Path

from _rtl_compile_common import LeafInputError

UNISON_FIELDS = {"oscstate", "state", "last_level", "pwidth", "pwidth2", "dc_uni"}
HEX_WORD = re.compile(rb"[0-9a-fA-F]{1,8}")


def hex_words(path):
    """Stream the runner's 32-bit words without materialising millions of controls."""
    try:
        with path.open("rb") as f:
            for line in f:
                for word in line.split():
                    if not HEX_WORD.fullmatch(word):
                        raise LeafInputError("stimulus", str(path), "invalid hex word")
                    yield int(word, 16)
    except OSError as exc:
        raise LeafInputError("stimulus", str(path), str(exc)) from exc


def _slot_flags(words, leaf, b, path):
    """Decode one block exactly as tb_voice or tb_sine reads it."""
    if leaf == "voice":
        # Four header words and eight fixed-size records. Bit 0 means active.
        data = [next(words) for _ in range(4 + 8 * 40)]
        flags = {}
        for slot, bits in enumerate(data[4::40]):
            if bits & 1:
                flags[slot] = bits
            elif bits & 2:
                raise LeafInputError("stimulus", str(path),
                                     f"checkpoint on inactive slot {(b, slot)}")
    else:
        # Sine streams only occupied slots in ascending order.
        data = [next(words) for _ in range(10)]
        mask = data[1]
        if mask >= 1 << 16:
            raise LeafInputError("stimulus", str(path), f"invalid block {b} slot mask")
        flags = {}
        for slot in range(16):
            if mask & (1 << slot):
                record = [next(words) for _ in range(7)]
                flags[slot] = record[1]
                if record[1] & 4:  # new voice: 16 extra omega words
                    for _ in range(16):
                        next(words)
    if data[0] != b:
        raise LeafInputError("stimulus", str(path), f"invalid block {b} header")
    return flags


def check_controls(path, leaf, blocks):
    """Match the model's active slots and checkpoints to ctrl.hex independently of RTL."""
    path = Path(path)
    words = hex_words(path)
    model = str(path.parent.parent / "model_trace.json")
    for b, block in enumerate(blocks):
        try:
            flags = _slot_flags(words, leaf, b, path)
        except StopIteration:
            raise LeafInputError("stimulus", str(path), f"short stream at block {b}") from None
        if block["b"] != b:
            raise LeafInputError("model", model, f"expected block {b}, got {block['b']}")
        for rec in block["voices"]:
            slot = rec["slot"]
            if type(slot) is not int:
                raise LeafInputError("model", model, f"invalid slot at block {b}")
            # SXT-036 records velocity-only data even after a voice retires.
            if slot not in flags and not (leaf == "voice" and "vel_words" in rec):
                raise LeafInputError("model", model, f"unexpected or duplicate slot {(b, slot)}")
            requested = bool(flags.pop(slot, 0) & 2)
            if requested != ("after" in rec) or requested != ("oscout_block" in rec):
                raise LeafInputError("model", model,
                                     f"checkpoint {(b, slot)} disagrees with ctrl.hex")
        if flags:
            raise LeafInputError("model", model, f"missing slots {sorted(flags)} at block {b}")
    if next(words, None) is not None:
        raise LeafInputError("stimulus", str(path), f"extra words after {len(blocks)} blocks")


def validate_checkpoints(model, trace, *, sine=False):
    """Require a one-to-one mapping before grading even the first sample."""
    states, osc, _ = trace
    expected = set()
    required = ("b", "fb_v", "gain_end") if sine else ("b",)
    for block in model["blocks"]:
        seen = set()
        for rec in block["voices"]:
            slot = rec["slot"]
            key = (block["b"], slot)
            if type(slot) is not int or slot in seen:
                raise LeafInputError("model", "model_trace.json", f"invalid or duplicate slot {key}")
            seen.add(slot)
            if "after" not in rec and "oscout_block" not in rec:
                continue
            samples = rec.get("oscout_block")
            if (not isinstance(rec.get("after"), dict) or not rec["after"]
                    or not isinstance(samples, list) or len(samples) != 64
                    or not all(type(x) is int for x in samples)):
                raise LeafInputError("model", "model_trace.json",
                                     f"checkpoint {key} needs state and 64 integer samples")
            if not sine:
                # Older SXT-022 checkpoints have no unison appendix.
                uni = rec["after"].get("uni", [])
                meta = model.get("unison", {})
                if not isinstance(uni, list) or not isinstance(meta, dict):
                    raise LeafInputError("model", "model_trace.json", f"invalid unison at {key}")
                n = meta.get("voices", len(uni))
                if type(n) is not int or len(uni) != n or any(
                        not isinstance(u, dict) or u.keys() != UNISON_FIELDS for u in uni):
                    raise LeafInputError("model", "model_trace.json",
                                         f"incomplete unison state at {key}")
                if states.get(key, {}).get("uni", {}).keys() != set(range(n)):
                    raise LeafInputError("rtl_trace", "tb_trace.txt",
                                         f"unison keys differ at {key}")
            expected.add(key)
    for tag, rows in (("T", states), ("O", osc)):
        if rows.keys() != expected:
            raise LeafInputError("rtl_trace", "tb_trace.txt",
                                 f"{tag} checkpoint keys differ at {min(expected ^ rows.keys())}")
    for key in expected:
        # Parsers merge U (voice) or S/G (Sine) into T. Those rows alone
        # cannot stand in for the state record.
        if any(field not in states[key] for field in required) or len(osc[key]) != 64:
            raise LeafInputError("rtl_trace", "tb_trace.txt",
                                 f"checkpoint {key} needs state and 64 oscillator samples")
