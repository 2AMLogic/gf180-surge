#!/usr/bin/env python3
"""Issue #94: committed-vs-re-rendered sha256 pairs for the SXT-028c fixtures.

Drives the unchanged tools/render_chorus_fixtures.render_fixture into scratch
directories (never over the committed fixtures) on the build selected by
ORACLE_BUILD_DIR_REL, and compares every wet/dry WAV sha256 with the committed
file. Refuses unless the engine reports the manifest's rebuilt sxt028c-tap
version and the generator emits the recorded tap header.

Legs: taps off (the pair of record); taps on (SXT028C_TAP_DIR set; the dumps
must be non-empty). Controls, each of which must FAIL the pair check: one note
event delayed by one engine block (mutated input), the re-render shifted by one
frame (tap offset by one sample), one flipped bit in a copy of a committed WAV.

Usage (with the exports oracle/fetch_tap_prebuilt.sh prints):
    ORACLE_BUILD_DIR_REL=build-py311-sxt028c-tap \\
        "$ORACLE_PYTHON" reports/SXT-028c/rerender-94/rerender_pairs.py
"""

import contextlib
import glob
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(REPO, "oracle"))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, REPO)

import render_chorus_fixtures as rcf  # noqa: E402

oc, rfx = rcf.oc, rcf.rfx

CARRIERS = ["fmcombo", "fmtwang2", "alienappears"]
FIXTURES = os.path.join(REPO, "reports", "SXT-028c", "fixtures")
HEADER_SHA = "090be70c3527baf04340be1b6cc34eb9dd6bcfd3e28f497b4589f8cd3846c6e8"


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def git(*args):
    return subprocess.run(["git", "-C", REPO, *args], capture_output=True,
                          text=True, check=True).stdout.strip()


def check(label, committed, fresh):
    ok = committed == fresh
    print(f"  {'EQUAL ' if ok else 'DIFFER'} {label}\n"
          f"         committed {committed}\n         re-render {fresh}")
    return ok


def render(surgepy, slug, seq_id, out_dir):
    with contextlib.redirect_stdout(io.StringIO()):
        return rcf.render_fixture(surgepy, slug, rcf.PRESETS[slug], seq_id, out_dir)


def load_nc1_sequence(seq_id, path):
    """Delay MIDI note 43 and validate the exact scratch input used for NC1."""
    seq, _, _ = rfx.rf.load_sequence(seq_id)
    events = seq["events"]
    note = next(e for e in events if e["type"] == "note_on" and e["note"] == 43)
    note["t"] += 32
    events.sort(key=lambda e: e["t"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(seq, f)
    return rfx.rf.load_sequence(path)


def main():
    surgepy = oc.import_surgepy()
    oc.apply_engine_env()
    with open(os.path.join(REPO, "oracle", "manifest.json")) as f:
        want = json.load(f)["prebuilt_tap"]["sxt028c-tap"]["linux-x86_64"]
    header = subprocess.run(
        [sys.executable, os.path.join(REPO, want["generator"]),
         "--print-header-sha256"], capture_output=True, text=True,
        check=True).stdout.strip()
    version, so_sha = surgepy.getVersion(), sha(surgepy.__file__)
    print(f"repo rev            {git('rev-parse', 'HEAD')}")
    print(f"engine version      {version}")
    print(f"tap branch commit   {want['tap_branch_commit']}")
    print(f"surgepy sha256      {so_sha}")
    print(f"tap header sha256   {header} (from {want['generator']})")
    if (version != want["tap_version_string"] or so_sha != want["surgepy_sha256"]
            or header != HEADER_SHA):
        print("REFUSING: not the recorded rebuilt sxt028c-tap identity")
        return 2

    committed = sorted(glob.glob(os.path.join(FIXTURES, "*.wav")))
    expected = [f"{s}__{q}-{b}.f32.wav" for s in CARRIERS
                for q in rcf.SEQUENCES for b in ("dry", "wet")]
    if sorted(os.path.basename(p) for p in committed) != sorted(expected):
        print("REFUSING: committed fixture set differs from the 12 expected WAVs")
        return 2

    scratch = tempfile.mkdtemp(prefix="sxt94-")
    failures = []

    for leg, taps in (("taps off (pair of record)", False), ("taps on", True)):
        print(f"\n== {leg}")
        out = os.path.join(scratch, "on" if taps else "off")
        os.environ.pop("SXT028C_TAP_DIR", None)
        for slug in CARRIERS:
            for seq_id in rcf.SEQUENCES:
                if taps:
                    tap_dir = os.path.join(out, "taps", f"{slug}__{seq_id}")
                    os.makedirs(tap_dir)
                    os.environ["SXT028C_TAP_DIR"] = tap_dir
                render(surgepy, slug, seq_id, out)
                if taps:
                    sizes = {n: os.path.getsize(os.path.join(tap_dir, n))
                             for n in ("chorus_ctrl.bin", "chorus_time.bin")}
                    print(f"  tap dumps {slug}__{seq_id}: {sizes}")
                    if not all(sizes.values()):
                        failures.append(f"empty tap dump {slug}__{seq_id}")
        os.environ.pop("SXT028C_TAP_DIR", None)
        for p in committed:
            name = os.path.basename(p)
            if not check(name, sha(p), sha(os.path.join(out, name))):
                failures.append(f"{leg}: {name}")

    print("\n== controls (each must DIFFER)")
    slug, seq_id = "fmcombo", "seq-poly-8-v1"
    wet_name = f"{slug}__{seq_id}-wet.f32.wav"
    wet = os.path.join(FIXTURES, wet_name)
    controls = {}

    seq, _, seq_sha = load_nc1_sequence(seq_id, os.path.join(scratch, "nc1.json"))
    print(f"-- NC1 mutated input: MIDI note 43 delayed 32 samples, sequence sha256 {seq_sha}")
    preset = os.path.join(oc.engine_dir(), rcf.PRESETS[slug])
    audio, _, _ = rfx.render_bus_stereo(surgepy, preset, seq, fx_off=False)
    nc1_wav = os.path.join(scratch, "nc1-wet.f32.wav")
    rfx.write_wav_stereo_f32(nc1_wav, audio)
    controls["NC1"] = not check(wet_name, sha(wet), sha(nc1_wav))

    with open(os.path.join(scratch, "off", wet_name), "rb") as f:
        raw = f.read()
    at = raw.index(b"data") + 8
    frame = 8  # stereo float32
    shifted = os.path.join(scratch, "shifted.wav")
    with open(shifted, "wb") as f:
        f.write(raw[:at] + b"\0" * frame + raw[at:-frame])
    print("-- NC2 re-render offset by one sample (frame)")
    controls["NC2"] = not check(wet_name, sha(wet), sha(shifted))

    altered = os.path.join(scratch, "altered.wav")
    shutil.copyfile(wet, altered)
    with open(altered, "r+b") as f:
        f.seek(-frame, os.SEEK_END)
        byte = f.read(1)
        f.seek(-frame, os.SEEK_END)
        f.write(bytes([byte[0] ^ 1]))
    print("-- NC3 committed fixture copy with one flipped bit")
    controls["NC3"] = not check(wet_name, sha(altered),
                                sha(os.path.join(scratch, "off", wet_name)))

    print()
    for name, ok in controls.items():
        print(f"{name}: {'CONTROL-OK' if ok else 'CONTROL-BROKEN'}")
        if not ok:
            failures.append(f"control {name}")
    dirty = git("status", "--porcelain", "--", "reports/SXT-028c/fixtures")
    print(f"committed fixtures modified: {'YES' if dirty else 'no'}")
    if dirty:
        failures.append("committed fixtures modified")
    shutil.rmtree(scratch)
    print(f"RESULT: {'FAIL ' + str(failures) if failures else 'PASS (12/12 WAVs equal in both legs, 3/3 controls detected)'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
