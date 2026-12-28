#!/usr/bin/env python3
"""SXT-372 leg-E capture: per-instance effect input/output observations
(decision-records/0022; DR-0005 class; issues #372 / #444).

Runs the externally built effect-tap oracle (``oracle/sxt372-effect-tap/
build.sh``: the pinned engine plus ONE observation-only commit) and turns its
binary stream into the audited ``sxt372-effect-tap-v3`` records that
``tools/audit_effect_settle_boundaries.py run --tap-bundles`` validates.

For every inventory row (``audit_effect_settle_boundaries.inventory()``, the
same table the audit grades) this tool produces one bundle::

    {"neutrality": {...}, "instances": {slot: {settle_blocks: record}}}

* ``instances`` -- one record per inventory effect instance (every slot of
  the leaf's effect in the carrier chain, e.g. BOTH Delay slots of
  ``metallic``) at settle lengths 0, 2 and 375 blocks, each rendered in a
  FRESH surgepy instance in a fresh subprocess with ``SXT372_TAP_DIR`` set.
  The first processed block is the initialization observation. It belongs to
  the settle window at positive pre-roll and to the audio window at zero.
  The note scheduler starts after exactly 0, 2 or 375 processed blocks.
* ``neutrality`` -- four renders of the settle-375 schedule on this host:
  tap build with the tap on (the observation render itself), tap off, tap off
  in a second fresh instance ("patched off"), and the vanilla pinned oracle
  ("unpatched"). Both pairs must be bit-identical or the audit refuses every
  observation of the row. The vanilla render also supplies the fixture-schedule diagnostic.

The expected instance identity (slot, scene, chain position, effect type) and
the audio/tail block counts are derived by the audit module from its own
inventory and the committed fixture sidecar -- never from the tap. Every
capture names the carrier, the sequence and the sha256 of the exact sidecar
bytes. The engine's effect type id is mapped to the audit's name and must
equal the inventory's, or the capture refuses.

Nothing here grades anything: the audit's ``run`` re-derives the identity,
validates and infers. ``--check`` runs the audit's leg-E adapter on bundles
that already exist (the pilot inspection) and reports what the audit would
say with a fresh live A0 -- a preview only, never the recorded verdict.

Usage (ORACLE_SURGE_DIR = the tap checkout, ORACLE_BUILD_DIR_REL =
build-py311-sxt372-effect-tap, ORACLE_PYTHON = the pinned CPython):

    "$ORACLE_PYTHON" oracle/sxt372-effect-tap/capture_effect_tap.py --out DIR
        [--carrier slug__seq ...] [--vanilla-dir DIR] [--check]
"""

import argparse
import hashlib
import json
import os
import platform
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (os.path.join(REPO, "tools"), os.path.join(REPO, "oracle"),
           os.path.join(REPO, "fixtures"), REPO):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import oracle_common as oc  # noqa: E402
import audit_effect_settle_boundaries as aud  # noqa: E402
from refusal import Refuse  # noqa: E402

VARIANT = "sxt372-effect-tap"
TAP_ENV = "SXT372_TAP_DIR"
TAP_STREAM = "effect_tap.bin"
SR = 48000
FX_SLOTS = 16
SETTLES = (0,) + aud.E_REQUIRED_SETTLES
# The tap's fixed-size record: see apply_tap_patch.py RECORD_LAYOUT.
RECORD_HEAD = struct.Struct("<IHHIiiB3xII")
MAGIC = 0x53333754
# Audit effect-type names keyed by the surgepy.constants attribute of the
# engine's FxType; the render subprocess reads the ids from the engine's own
# binding (never from a table typed here) and the parent maps with them.
EFFECT_TYPE_CONSTS = {"delay": "fxt_delay", "eq": "fxt_eq",
                      "chorus": "fxt_chorus4", "reverb2": "fxt_reverb2",
                      "phaser": "fxt_phaser", "distortion": "fxt_distortion"}
RUNNERS = ("run_fx_model.py", "run_chorus_model.py", "run_reverb2_model.py")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_buf(a):
    import numpy as np
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


# --------------------------------------------------------------------------
# One render, in a fresh subprocess (fresh surgepy module, fresh engine
# instance, fresh tap session)
# --------------------------------------------------------------------------

def render_main(argv):
    """Internal: ONE render of ONE preset and sequence. Prints a JSON line."""
    ap = argparse.ArgumentParser(prog="capture_effect_tap _render")
    ap.add_argument("--preset", required=True)
    ap.add_argument("--seq", required=True)
    ap.add_argument("--pre-blocks", type=int, required=True,
                    help="silent blocks before t=0 (fixture settle)")
    ap.add_argument("--tap-dir", default="")
    ap.add_argument("--census-blob", default="")
    a = ap.parse_args(argv)
    import numpy as np
    import render_fx_fixtures as rfx  # noqa: F401  (SXT-012 harness policies)
    rf = rfx.rf
    oc.apply_engine_env()
    surgepy = oc.import_surgepy()
    prov = oc.binding_provenance(surgepy)
    import surgepy.constants as C
    type_ids = {name: int(getattr(C, const)) for name, const in
                EFFECT_TYPE_CONSTS.items()}
    preset_abs = os.path.join(oc.engine_dir(), a.preset)
    if a.census_blob and oc.git_blob_sha1(preset_abs) != a.census_blob:
        raise Refuse("preset blob differs from the committed sidecar's census blob")
    seq, _path, _sha = rf.load_sequence(a.seq)
    os.environ[TAP_ENV] = a.tap_dir
    try:
        s = surgepy.createSurge(float(SR))
        try:
            if not s.loadPatch(preset_abs):
                raise Refuse(f"loadPatch failed: {preset_abs}")
            s.pitchBend(0, 0)
            s.channelController(0, 64, 0)
            s.channelController(0, 1, 0)
            s.channelController(0, 11, 0)
            s.channelAftertouch(0, 0)
            s.allNotesOff()
            bs = int(s.getBlockSize())
            if a.pre_blocks > 0:
                sbuf = s.createMultiBlock(a.pre_blocks)
                s.processMultiBlock(sbuf)
            events = seq["events"]
            notes = [e for e in events if e["type"] in ("note_on", "note_off")]
            last_t = max(e["t"] for e in notes) if notes else 0
            tail_s = float(seq.get("tail_s", 2.5))
            total_samples = last_t + int(tail_s * SR)
            total_blocks = -(-total_samples // bs)
            buf = s.createMultiBlock(total_blocks)
            quant = lambda t: -(-t // bs)  # noqa: E731  ceil to block index
            dispatched = 0
            b = 0
            while b < total_blocks:
                nxt = rf.dispatch(s, events[dispatched:], b, quant) + dispatched
                if nxt < len(events) and quant(events[nxt]["t"]) <= b:
                    raise Refuse("scheduler failed to advance")
                seg = (total_blocks if nxt >= len(events)
                       else max(quant(events[nxt]["t"]), b + 1))
                s.processMultiBlock(buf, b, seg - b)
                b = seg
                dispatched = nxt
            stereo = np.asarray(buf, dtype=np.float32).copy()
            blocks = total_blocks
        finally:
            del s
    finally:
        os.environ.pop(TAP_ENV, None)
    print(json.dumps({
        "wet_sha256": sha256_buf(stereo), "frames": int(stereo.shape[1]),
        "blocks": blocks, "pre_blocks": a.pre_blocks,
        "engine_version": surgepy.getVersion(),
        "surgepy_module": os.path.basename(prov["module_path"]),
        "surgepy_sha256": prov["module_sha256"],
        "sequence_sha256": _sha,
        "preset_sha256": sha256_file(preset_abs),
        "effect_type_ids": type_ids,
        "tap_records": (os.path.getsize(os.path.join(a.tap_dir, TAP_STREAM))
                        if a.tap_dir and os.path.exists(
                            os.path.join(a.tap_dir, TAP_STREAM)) else 0),
    }))
    return 0


def run_render(preset_rel, seq_id, pre_blocks, tap_dir, census_blob, env):
    """Run one render in a fresh interpreter; return its JSON report."""
    cmd = [sys.executable, os.path.abspath(__file__), "_render",
           "--preset", preset_rel, "--seq", seq_id,
           "--pre-blocks", str(pre_blocks), "--tap-dir", tap_dir or "",
           "--census-blob", census_blob or ""]
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, env=env)
    if p.returncode != 0:
        raise Refuse("render %s %s pre=%d failed (exit %d): %s"
                     % (preset_rel, seq_id, pre_blocks, p.returncode,
                        p.stderr.strip()[-500:]))
    return json.loads(p.stdout.strip().splitlines()[-1])


# --------------------------------------------------------------------------
# The tap stream -> audited block records
# --------------------------------------------------------------------------

def parse_tap_stream(path):
    """{slot: [(engine block index, type id, processed, in_sha256, out_sha256)]}

    Each block hash is the sha256 of the block's frames as the engine handed
    them to the effect: little-endian float32, channel-major (L block then R
    block) -- the audit's schema definition.
    """
    data = open(path, "rb").read()
    hsz, frames = RECORD_HEAD.size, aud.BLOCK
    rsz = hsz + 4 * frames * 4
    if not data or len(data) % rsz:
        raise Refuse("tap stream %s is %d bytes: not whole %d-byte records"
                     % (path, len(data), rsz))
    out = {}
    for off in range(0, len(data), rsz):
        magic, ver, rbytes, block, slot, typ, processed, nframes, _res = \
            RECORD_HEAD.unpack_from(data, off)
        if magic != MAGIC or ver != 1 or rbytes != rsz or nframes != frames:
            raise Refuse("tap record at byte %d is not a version-1 %d-frame "
                         "record (magic %x, version %d, record bytes %d, "
                         "frames %d)" % (off, frames, magic, ver, rbytes,
                                         nframes))
        if processed not in (0, 1):
            raise Refuse("tap record at byte %d has process flag %d; the "
                         "writer emits only 0 or 1" % (off, processed))
        n = frames * 4
        i = off + hsz
        in_sha = hashlib.sha256(data[i:i + n] + data[i + n:i + 2 * n]).hexdigest()
        out_sha = hashlib.sha256(data[i + 2 * n:i + 3 * n]
                                 + data[i + 3 * n:i + 4 * n]).hexdigest()
        out.setdefault(slot, []).append((block, typ, bool(processed), in_sha,
                                         out_sha))
    return out


def label_records(recs, settle_blocks, audio_blocks, tail_blocks):
    """Audited block records of ONE instance at ONE settle length.

    Block 0 also observes initialization. The windows are settle, audio, tail. Every
    engine block must have exactly one record (a gap would mean the effect's
    entry point was not called in that block, which this schema cannot carry).
    """
    want = settle_blocks + audio_blocks + tail_blocks
    if len(recs) != want or [r[0] for r in recs] != list(range(want)):
        raise Refuse("tap stream has %d records for this instance, expected "
                     "one per engine block 0..%d (gap or truncation)"
                     % (len(recs), want - 1))
    sil = aud.TAP_SILENT_BLOCK_SHA256
    blocks = []
    for i, (_b, _t, processed, in_sha, out_sha) in enumerate(recs):
        phase = ("settle" if i < settle_blocks else
                 "audio" if i < settle_blocks + audio_blocks
                 else "tail")
        blocks.append({"block": i, "phase": phase, "in_sha256": in_sha,
                       "out_sha256": out_sha, "processed": processed,
                       "in_silent": in_sha == sil})
    return blocks


def window_digest(blocks):
    """Compact per-window digests for the evidence record (not graded)."""
    out = {}
    for ph in aud.TAP_PHASES:
        rs = [r for r in blocks if r["phase"] == ph]
        # an empty window (settle at 0 blocks) has no digest: the digest of
        # an empty byte string is not a statement about any block
        dig = lambda k: (hashlib.sha256("".join(r[k] for r in rs).encode())  # noqa: E731
                         .hexdigest()) if rs else None
        out[ph] = {
            "blocks": len(rs),
            "processed_blocks": sum(1 for r in rs if r["processed"]),
            "input_sha256": dig("in_sha256"),
            "output_sha256": dig("out_sha256"),
            "distinct_inputs": len({r["in_sha256"] for r in rs}),
            "distinct_outputs": len({r["out_sha256"] for r in rs}),
            "all_inputs_bit_silent": all(r["in_silent"] for r in rs) if rs else None,
        }
    return out


# --------------------------------------------------------------------------
# One row
# --------------------------------------------------------------------------

def inventory_rows():
    """[(runner, carrier, sidecar, sidecar_path)] for every fixture row the
    audit grades with leg E."""
    rows = []
    for r in aud.inventory()["runners"]:
        name = os.path.basename(r["runner"])
        if name not in RUNNERS:
            continue
        for c in r["carriers"]:
            if c.get("fixture_sidecar"):
                path = os.path.join(REPO, c["fixture_sidecar"])
                rows.append((name, c, json.load(open(path)), path))
    return rows


def selected_rows(selected):
    rows = inventory_rows()
    if not selected:
        return rows
    by_id = {f"{c['slug']}__{c['seq']}": (r, c, sc, path) for r, c, sc, path in rows}
    missing = set(selected) - by_id.keys()
    if missing:
        raise Refuse(f"unknown inventory rows: {sorted(missing)}")
    return [row for key, row in by_id.items() if key in selected]


def vanilla_dir(explicit=None):
    d = explicit or os.environ.get("ORACLE_VANILLA_SURGE_DIR") or os.path.join(
        os.path.expanduser("~"), ".cache", "gf180-surge-oracle",
        aud.ENGINE_PIN, "%s-%s" % (platform.system().lower(),
                                   platform.machine()))
    idn = aud.oracle_identity(d)
    if idn["kind"].startswith("source build") and explicit:
        # A source comparison uses the same manifest pin, with the same
        # pre-build drift gate. Refuse dirty or absent source checkouts.
        p = subprocess.run([os.path.join(REPO, "oracle", "fetch-and-build.sh"), "--verify-only"],
                           env=dict(os.environ, ORACLE_SURGE_DIR=d, ORACLE_PREBUILT="0",
                                    ORACLE_MANIFEST=os.path.join(REPO, "oracle", "manifest.json")),
                           capture_output=True, text=True)
        if p.returncode or subprocess.check_output(
                ["git", "-C", d, "status", "--porcelain", "--untracked-files=no",
                 "--ignore-submodules=none"], text=True).strip():
            raise Refuse(f"vanilla source checkout failed pin/clean-tree verification: {p.stderr}")
    elif not idn["matches_manifest"] or not idn["kind"].startswith("prebuilt"):
        raise Refuse(f"no manifest-verified vanilla oracle at {d}: {idn['mismatches']}")
    return d


def tap_identity(oracle):
    avail = aud.tap_availability(oracle)
    if avail["status"] != "AVAILABLE":
        raise Refuse("tap-capable oracle unavailable: %s" % avail["reason"])
    tap = avail["effect_tap"]
    return tap


def verify_render_identity(render, tap, vanilla_sha=None):
    version = render["engine_version"]
    if vanilla_sha is None:
        valid = version == tap["version_string"] and render["surgepy_sha256"] == tap["surgepy_sha256"]
    else:
        short = version.rsplit(".", 1)[-1]
        valid = (len(short) >= 7 and aud.ENGINE_PIN.startswith(short)
                 and render["surgepy_sha256"] == vanilla_sha)
    if not valid:
        raise Refuse(f"render used a different binary than its assigned build: {version}")


def capture_row(runner, carrier, sidecar, sc_path, oracle, out_dir, vdir,
                env, environment, run_rec):
    slug, seq_id = carrier["slug"], carrier["seq"]
    try:
        aud.check_runtime(environment, "capture")
        sequence = aud.check_fixture_sequence(sidecar, seq_id)
    except aud.AuditRefused as e:
        raise Refuse(str(e))
    tap = tap_identity(oracle)
    tap_build = {"engine_commit": aud.ENGINE_PIN, "submodules_sha256": tap["submodules_sha256"],
                 "patch_sha256": tap["patch_sha256"], "tap_commit": tap["tap_commit"],
                 "surgepy_sha256": tap["surgepy_sha256"], "engine_version_string": tap["version_string"]}
    capture = {"carrier": slug, "sequence": seq_id,
               "sidecar_sha256": sha256_file(sc_path)}
    preset = sidecar["preset"]["path"]
    blob = sidecar["preset"]["census_blob_sha1"]
    insts = aud.expected_tap_instances(runner, carrier, sidecar)
    counts = aud.expected_tap_blocks(sidecar)
    settle_fix = aud.engine_settle_blocks(sidecar["render"])
    if settle_fix != aud.SETTLE_BLOCKS_FIXTURE:
        raise Refuse("%s: fixture settle is %d blocks, the audit's fixture "
                     "settle is %d" % (slug, settle_fix,
                                       aud.SETTLE_BLOCKS_FIXTURE))
    venv = dict(env, ORACLE_SURGE_DIR=vdir, ORACLE_BUILD_DIR_REL="build-py311")
    vanilla_modules = list(Path(vdir, "build-py311/src/surge-python").glob("surgepy*.so"))
    if len(vanilla_modules) != 1:
        raise Refuse(f"expected one vanilla surgepy module, found {vanilla_modules}")
    vanilla_sha = sha256_file(vanilla_modules[0])
    row_dir = os.path.join(out_dir, aud.leaf_file(runner))
    os.makedirs(row_dir, exist_ok=True)
    reports = {}

    def render(pre, tap_dir, which, vanilla=False):
        rr = run_render(preset, seq_id, pre, tap_dir, blob, venv if vanilla else env)
        reports[which] = rr
        if rr["sequence_sha256"] != sequence["sha256"]:
            raise Refuse("sequence %s rendered from other bytes than the "
                         "fixture sidecar declares" % seq_id)
        if rr["frames"] != int(sidecar["render"]["frames"]):
            raise Refuse("%s: live render is %d frames, the committed fixture "
                         "declares %s" % (which, rr["frames"],
                                          sidecar["render"]["frames"]))
        verify_render_identity(rr, tap, vanilla_sha if vanilla else None)
        if rr["pre_blocks"] != pre:
            raise Refuse(f"{which}: first event scheduled after the wrong pre-roll")
        return rr

    # ---- observations: every instance, every settle length, tap ON ---------
    instances, digests = {}, {}
    for n in SETTLES:
        with tempfile.TemporaryDirectory(prefix="sxt372-tap-") as td:
            rr = render(n, td, "settle-%d" % n)
            stream = parse_tap_stream(os.path.join(td, TAP_STREAM))
        for inst in insts:
            s = inst["slot"]
            if s not in stream:
                raise Refuse("settle %d: slot %d (%s) produced no tap record: "
                             "the effect's entry point never ran"
                             % (n, s, inst["effect_type"]))
            recs = stream[s]
            names = {i: nm for nm, i in rr["effect_type_ids"].items()}
            got = names.get(recs[0][1], "fxt_%d" % recs[0][1])
            if got != inst["effect_type"] or any(r[1] != recs[0][1] for r in recs):
                raise Refuse("settle %d: slot %d is %s in the engine, the "
                             "inventory expects %s"
                             % (n, s, got, inst["effect_type"]))
            blocks = label_records(recs, n, counts["audio_blocks"],
                                   counts["tail_blocks"])
            rec = {"schema": aud.TAP_SCHEMA, "capture": dict(capture),
                   "build": dict(tap_build, sample_rate=SR, tap_enabled=True,
                                 engine_version_string=rr["engine_version"],
                                 surgepy_sha256=rr["surgepy_sha256"]),
                   "environment": dict(environment),
                   "instance": dict(inst),
                   "init_block": 0, "settle_blocks": n, "blocks": blocks,
                   "wet_sha256": rr["wet_sha256"]}
            instances.setdefault(str(s), {})[str(n)] = rec
            digests.setdefault(str(s), {})[str(n)] = window_digest(blocks)
    tap_on = reports["settle-%d" % settle_fix]["wet_sha256"]

    # ---- neutrality: the same schedule, tap off / patched off / unpatched --
    pre = settle_fix
    off1 = render(pre, "", "tap_off")
    off2 = render(pre, "", "patched_off")
    unpatched = render(pre, "", "unpatched", vanilla=True)
    neutrality = {
        "tap_on_sha256": tap_on, "tap_off_sha256": off1["wet_sha256"],
        "patched_off_sha256": off2["wet_sha256"],
        "unpatched_sha256": unpatched["wet_sha256"],
        "environment": dict(environment), "build": dict(tap_build),
        "capture": dict(capture),
        "definitions": {
            "schedule": "%d settle blocks + audio + tail (the "
                        "settle-%d observation schedule)" % (settle_fix, settle_fix),
            "tap_on": "tap build, %s set (the settle-%d observation render)"
                      % (TAP_ENV, settle_fix),
            "tap_off": "tap build, %s unset, fresh instance" % TAP_ENV,
            "patched_off": "tap build, %s unset, a second fresh instance"
                           % TAP_ENV,
            "unpatched": "vanilla pinned oracle (%s), same schedule"
                         % unpatched["engine_version"],
        },
        "diagnostics": {
            "unpatched_build": {"engine_version": unpatched["engine_version"],
                                "surgepy_sha256": unpatched["surgepy_sha256"]},
            "tap_build": {"engine_version": off1["engine_version"],
                          "surgepy_sha256": off1["surgepy_sha256"]},
        },
    }
    # fixture-schedule diagnostic: the vanilla oracle on this host must still
    # reproduce the committed fixture bytes (not graded by the audit)
    gate = (sidecar.get("determinism_gate") or {})
    committed = ((gate.get("wet_sha256_all") or [None])[0]
                 or (sidecar.get("wet") or {}).get("determinism_sha256_all",
                                                   [None])[0])
    neutrality["diagnostics"]["fixture_schedule"] = {
        "unpatched_sha256": unpatched["wet_sha256"],
        "committed_wet_sha256": committed,
        "unpatched_reproduces_committed_fixture":
            (unpatched["wet_sha256"] == committed) if committed else None,
    }
    bundle = {"schema": aud.TAP_SCHEMA, "capture": dict(capture),
              "settles": list(SETTLES),
              "neutrality": neutrality, "instances": instances}
    path = os.path.join(row_dir, "%s__%s.json" % (slug, seq_id))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(bundle, f, indent=1, sort_keys=True)
        f.write("\n")
    every = sorted(stream)
    row_rec = {
        "runner": "model/effects/" + runner, "leaf": carrier["leaf"],
        "carrier": slug, "sequence": seq_id, "chain": carrier.get("chain"),
        "bundle": os.path.relpath(path, out_dir),
        "bundle_sha256": sha256_file(path), "bundle_bytes": os.path.getsize(path),
        "capture": capture, "instances": {
            str(i["slot"]): dict(i, window_digests=digests[str(i["slot"])])
            for i in insts},
        "engine_fx_slots_seen": every,
        "renders": reports,
        "neutrality": {k: v for k, v in neutrality.items()
                       if k in ("tap_on_sha256", "tap_off_sha256",
                                "patched_off_sha256", "unpatched_sha256",
                                "diagnostics")},
    }
    run_rec["rows"].append(row_rec)
    print("%s %s__%s: %d instances, settles %s, tap_on %s tap_off %s "
          "patched_off %s unpatched %s" % (
              runner, slug, seq_id, len(insts), list(SETTLES),
              tap_on[:8], off1["wet_sha256"][:8], off2["wet_sha256"][:8],
              unpatched["wet_sha256"][:8]), flush=True)
    return path


def check_row(runner, carrier, sidecar, sc_path, oracle, bundle_dir):
    """Validate a saved bundle against fresh live A0 on the assigned tap build."""
    oc.apply_engine_env()
    engine = oc.import_surgepy()
    identity = aud.version_identity_mismatches(engine.getVersion(), oracle["identity"],
                                               oc.binding_provenance(engine)["module_sha256"])
    if identity:
        raise Refuse(f"A0 used a different binary: {identity}")
    with tempfile.TemporaryDirectory() as work:
        ab = aud.live_ab_factory(engine, sidecar, carrier["seq"], work,
                                 bypass_slots=sidecar.get("reverb2_slots") or ())
    path = os.path.join(bundle_dir, aud.leaf_file(runner),
                        f"{carrier['slug']}__{carrier['seq']}.json")
    observation = aud.observe_effect_input(
        carrier, oracle, runner=runner, sidecar=sidecar, bundle_path=path,
        sidecar_sha256=sha256_file(sc_path), a0=ab["A0_repeatability"])
    return ab, observation


def cmd_check(args, oracle):
    """Inspect the selected inventory rows, including missing or refused bundles."""
    tap_identity(oracle)
    rows = selected_rows(args.carrier)
    accepted = True
    for runner, carrier, sidecar, sc_path in rows:
        ab, result = check_row(runner, carrier, sidecar, sc_path, oracle, args.out)
        print(f"{runner} {carrier['slug']}__{carrier['seq']} -> "
              f"{result['status']} {result.get('reason', '')}")
        for slot, verdict in result.get("inference", {}).get("per_instance", {}).items():
            print(f"    slot {slot}: {verdict['status']} {verdict.get('boundary', '')} "
                  f"{verdict.get('reason', '')}")
        # pilot acceptance needs a repeatable A0 (without it the adapter
        # checks neither the host nor the wet buses) and every instance at
        # every collector settle; an explicitly partial bundle is readable
        # but not accepted
        accepted &= aud.a0_repeatable(ab["A0_repeatability"])
        want = len(aud.expected_tap_instances(runner, carrier, sidecar)) * len(SETTLES)
        accepted &= result.get("validated_observations") == want
    return 0 if accepted else 2


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "_render":
        try:
            return render_main(argv[1:])
        except Refuse as e:
            print("REFUSING: %s" % e, file=sys.stderr)
            return 2
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--carrier", action="append", help="slug__seq (repeatable)")
    ap.add_argument("--vanilla-dir", help="verified vanilla prebuilt root or clean source build on the manifest pin")
    ap.add_argument("--check", action="store_true",
                    help="run the audit's leg-E adapter on existing bundles")
    args = ap.parse_args(argv)
    try:
        import numpy as np
        try:
            aud.check_runtime({"python": platform.python_version(),
                               "numpy": np.__version__}, "this interpreter's")
        except aud.AuditRefused as e:
            raise Refuse(str(e))
        oracle = aud.oracle_status()
        if args.check:
            return cmd_check(args, oracle)
        if not oracle.get("available"):
            raise Refuse("tap oracle unavailable: %s" % oracle.get("reason"))
        tap = tap_identity(oracle)
        vdir = vanilla_dir(args.vanilla_dir)
        environment = {
            "platform": platform.platform(), "machine": platform.machine(),
            "python": platform.python_version(), "numpy": np.__version__,
            "hostname": platform.node(),
        }
        env = dict(os.environ)
        rows = selected_rows(args.carrier)
        os.makedirs(args.out, exist_ok=True)
        run_rec = {
            "schema": "sxt-372-capture-run/2", "issue": "#372 / #444",
            "claim_scope": "observations and a neutrality measurement only; no "
                           "boundary, fidelity, support or quality claim is "
                           "made here (the audit's run grades them)",
            "tool": os.path.relpath(os.path.abspath(__file__), REPO),
            "capture_tool_git_blob_sha1": aud.git_blob_sha1(
                os.path.abspath(__file__)),
            "generator_sha256": sha256_file(os.path.join(
                REPO, "oracle", VARIANT, "apply_tap_patch.py")),
            "audit_tool_git_blob_sha1": aud.git_blob_sha1(
                os.path.abspath(aud.__file__)),
            "environment": environment,
            "tap_build": tap,
            "oracle_status": {k: oracle.get(k) for k in (
                "available", "reason", "kind", "surgepy_module_sha256")},
            "vanilla_dir": aud._home(vdir),
            "vanilla_identity": aud.oracle_identity(vdir),
            "unpatched_engine_commit": aud.ENGINE_PIN,
            "schedule": {"init_block": 0, "settles": list(SETTLES),
                         "note": "block 0 observes initialization within the first scheduled window"},
            "rows": [],
        }
        for runner, carrier, sidecar, sc_path in rows:
            capture_row(runner, carrier, sidecar, sc_path, oracle, args.out,
                        vdir, env, environment, run_rec)
        path = os.path.join(args.out, "capture-run.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(run_rec, f, indent=1, sort_keys=True)
            f.write("\n")
        print("wrote %s" % path)
        return 0
    except Refuse as e:
        print("REFUSING: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
