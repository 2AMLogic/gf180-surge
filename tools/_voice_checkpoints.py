"""Coverage checks shared by the voice and Sine exactness harnesses."""

import re
from pathlib import Path

from _rtl_compile_common import LeafInputError

UNISON_FIELDS = {"oscstate", "state", "last_level", "pwidth", "pwidth2", "dc_uni"}
BLOCK = 32                 # 48 kHz samples per block
CHECKPOINT_EVERY = 64      # blocks
MW_FORMAT = "sxt-035-mw-voice-trace/1"
SCALAR_FORMATS = ("sxt-032-lfo-voice-trace/1", MW_FORMAT, "sxt-041-slfo-voice-trace/1")
COUNT_WORD = {"voice": 22, "sine": 69}   # init.hex word holding the block count
HEX_WORD = re.compile(rb"[0-9a-fA-F]{1,8}")


def trace_rows(path, widths):
    """Check the complete wire row before a parser can zip or merge it."""
    with open(path) as trace:
        for line_no, line in enumerate(trace, 1):
            parts = line.split()
            if not parts:
                continue
            tag = parts[0]
            if tag not in widths:
                raise LeafInputError("rtl_trace", str(path),
                                     f"line {line_no}: unknown row {tag!r}")
            values = list(map(int, parts[1:]))
            width = widths[tag]
            if callable(width):  # Sine T has legacy and modern layouts.
                width = width(values)
            if len(values) != width:
                raise LeafInputError("rtl_trace", str(path),
                                     f"line {line_no}: {tag} width {len(values)}, expected {width}")
            yield tag, values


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
    """{slot: (flags, gate)} of one block, decoded as tb_voice or tb_sine reads it."""
    if leaf == "voice":
        # Four header words and eight fixed-size records. Bit 0 means active.
        data = [next(words) for _ in range(4 + 8 * 40)]
        flags = {}
        for slot in range(8):
            bits, _key, gate = data[4 + 40 * slot:7 + 40 * slot]
            if bits & 1:
                flags[slot] = bits, gate
            elif bits & 2:
                raise LeafInputError("stimulus", str(path),
                                     f"checkpoint on inactive slot {(b, slot)}")
    else:
        # Sine streams only occupied slots in ascending order. Bit 0 is the gate.
        data = [next(words) for _ in range(10)]
        mask = data[1]
        if mask >= 1 << 16:
            raise LeafInputError("stimulus", str(path), f"invalid block {b} slot mask")
        flags = {}
        for slot in range(16):
            if mask & (1 << slot):
                record = [next(words) for _ in range(7)]
                flags[slot] = record[1], record[1] & 1
                if record[1] & 4:  # new voice: 16 extra omega words
                    for _ in range(16):
                        next(words)
    if data[0] != b:
        raise LeafInputError("stimulus", str(path), f"invalid block {b} header")
    return flags


def check_controls(path, leaf, blocks, *, interval=CHECKPOINT_EVERY):
    """Match the model's active slots and checkpoints to ctrl.hex independently of RTL.

    The runner derives the request bit and the model record from one
    predicate, so the two can go missing together. The cadence is therefore
    restated here: blocks 0 and 1, every 64th block (or the SXT-035
    diagnostic interval), and every block of a released voice.
    A voice's gate is followed from its create and release
    events, not taken from the stream's own gate word.
    """
    path = Path(path)
    words = hex_words(path)
    model = str(path.parent.parent / "model_trace.json")
    held = {}
    for b, block in enumerate(blocks):
        try:
            flags = _slot_flags(words, leaf, b, path)
        except StopIteration:
            raise LeafInputError("stimulus", str(path), f"short stream at block {b}") from None
        for slot, (bits, gate) in flags.items():
            held[slot] = bool(bits & 4 or held.get(slot)) and not bits & 8
            if bool(gate) != held[slot]:
                raise LeafInputError("stimulus", str(path),
                                     f"gate {(b, slot)} disagrees with its note events")
            if bool(bits & 2) != (b < 2 or b % interval == 0 or not held[slot]):
                raise LeafInputError("stimulus", str(path),
                                     f"checkpoint {(b, slot)} is off the declared cadence")
        if block["b"] != b:
            raise LeafInputError("model", model, f"expected block {b}, got {block['b']}")
        for rec in block["voices"]:
            slot = rec["slot"]
            if type(slot) is not int:
                raise LeafInputError("model", model, f"invalid slot at block {b}")
            # SXT-036 records velocity-only data even after a voice retires.
            if slot not in flags and not (leaf == "voice" and "vel_words" in rec):
                raise LeafInputError("model", model, f"unexpected or duplicate slot {(b, slot)}")
            requested = bool(flags.pop(slot, (0, 0))[0] & 2)
            if requested != ("after" in rec) or requested != ("oscout_block" in rec):
                raise LeafInputError("model", model,
                                     f"checkpoint {(b, slot)} disagrees with ctrl.hex")
        if flags:
            raise LeafInputError("model", model, f"missing slots {sorted(flags)} at block {b}")
    if next(words, None) is not None:
        raise LeafInputError("stimulus", str(path), f"extra words after {len(blocks)} blocks")


def check_inputs(run, leaf, model):
    """Require the whole declared run: init.hex's block count, 32 model
    samples per block, complete tables and a consistent control stream."""
    run = Path(run)
    init = run / "rtl/init.hex"
    cfg = list(hex_words(init))
    index = COUNT_WORD[leaf]
    if len(cfg) <= index or not cfg[index]:
        raise LeafInputError("stimulus", str(init), "missing or zero block count")
    # tb_voice's Classic appendix ends after the last 16-word draw set.
    # Its Sine appendix and the SXT-040 layout have fixed sizes.
    if leaf == "voice":
        if len(cfg) < 129 or cfg[128] > 64:
            raise LeafInputError("stimulus", str(init), "invalid draw table")
        expected = 1161 if cfg[40] else 129 + 16 * cfg[128]
    else:
        expected = 76
    if len(cfg) != expected:
        raise LeafInputError("stimulus", str(init), f"expected {expected} words")
    count = cfg[index]
    path = str(run / "model_trace.json")
    blocks = model["blocks"]
    if len(blocks) != count:
        raise LeafInputError("model", path, f"{len(blocks)} blocks, init.hex declares {count}")
    for b, block in enumerate(blocks):
        mono = block.get("mono_block")
        if not isinstance(mono, list) or len(mono) != BLOCK or not all(
                type(x) is int for x in mono):
            raise LeafInputError("model", path, f"block {b} needs {BLOCK} integer samples")
    if leaf == "voice":
        for name, length in (("sinc_main.hex", 257 * 12), ("sinc_deriv.hex", 256 * 12)):
            rom = run / "rtl" / name
            if sum(1 for _ in hex_words(rom)) != length:
                raise LeafInputError("stimulus", str(rom), f"expected {length} words")
    # Only the modwheel runner has a configurable diagnostic cadence. A
    # changed declaration must never relax the canonical voice or Sine check.
    diagnostic = leaf == "voice" and model.get("format") == MW_FORMAT
    interval = model.get("checkpoint_every", None if diagnostic else CHECKPOINT_EVERY)
    if (type(interval) is not int or interval < 1
            or (not diagnostic and interval != CHECKPOINT_EVERY)):
        raise LeafInputError("model", path, f"invalid checkpoint_every: {interval!r}")
    check_controls(run / "rtl/ctrl.hex", leaf, blocks, interval=interval)


def grade(compare, run, model, trace):
    """Run a leaf's `compare`; a malformed model record is a refusal."""
    try:
        return compare(model, trace)
    except (KeyError, IndexError, TypeError) as exc:
        raise LeafInputError("model", str(Path(run) / "model_trace.json"),
                             f"malformed checkpoint: {exc}") from exc


def validate_traces(model, trace, *, sine=False):
    """Require every mono sample and a one-to-one checkpoint mapping before
    grading even the first sample."""
    states, osc, mono = trace
    count = len(model["blocks"])
    if list(mono) != list(range(count)) or any(len(v) != BLOCK for v in mono.values()):
        raise LeafInputError("rtl_trace", "tb_trace.txt",
                             f"expected {count} consecutive blocks of {BLOCK} samples")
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
            if sine:
                if key in states and states[key].get("legacy") != model["legacy"]:
                    raise LeafInputError("rtl_trace", "tb_trace.txt",
                                         f"Sine T layout differs at {key}")
            else:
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
                state = states.get(key, {})
                rows = state.get("uni", {})
                # These single-oscillator runners declare only scalar state.
                # The current bench also prints it as U 0. Require the echo
                # to agree, without counting those same six fields twice.
                if model.get("format") in SCALAR_FORMATS and "uni" not in rec["after"]:
                    n = 1
                    if 0 in rows and any(
                            rows[0]["u_" + fld] != state.get("osc_state" if fld == "state" else fld)
                            for fld in UNISON_FIELDS):
                        raise LeafInputError("rtl_trace", "tb_trace.txt",
                                             f"unison echo differs at {key}")
                if rows.keys() != set(range(n)):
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
