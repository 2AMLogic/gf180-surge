#!/usr/bin/env python3
"""SXT-372 effect-INPUT observation tap GENERATOR (DR-0022, DR-0005 class).

This original script is the only committed form of the #372 per-instance
effect input/output tap. It refuses unless the external Surge XT checkout
(GPL-3.0-or-later; never part of this repository) sits exactly at the pinned
engine commit with a clean tree, then

  1. writes the original tap sink ``src/common/sxt372_effect_tap.h`` (text
     below),
  2. inserts the guarded call lines into ``src/common/dsp/Effect.cpp`` and
     ``src/common/SurgeSynthesizer.cpp``, each located by a short exact anchor
     that must occur exactly once, and
  3. with ``--commit``, creates the single-commit branch
     ``sxt372-effect-tap`` on top of the pin and verifies the diff touches
     exactly those files.

What the tap records (decision-records/0022): for every call of
``Effect::process_ringout`` -- the one per-block entry point every effect at
every chain position (scene insert, send, global insert) goes through -- a
fixed-size binary record holding the engine block index, the FX slot, the
engine's effect type id, whether ``process()`` ran in that call (the ring-out
gate) or only ``process_only_control()``, and the raw little-endian float32
bytes of the block the effect received (L block then R block, ``BLOCK_SIZE``
frames each) and of the block it left. ``oracle/sxt372-effect-tap/
capture_effect_tap.py`` turns the stream into the audited
``sxt372-effect-tap-v2`` records (hashes, phases, silence flag); the engine
side computes nothing but copies.

The inserted lines and the header are original (Apache-2.0, this
repository's LICENSE); built into the engine they become part of the GPL
work, which Apache-2.0 permits. The anchors are short functional locators
quoted from the pinned sources, used only to find the insertion points -- the
"short functional snippet as cited data" principle DR-0006 was ratified
under. No other engine code is copied. The tap is observation-only: every
inserted call only reads buffers that were already computed and never writes
engine state; with ``SXT372_TAP_DIR`` unset every entry point returns at once.

Usage:
    python3 oracle/sxt372-effect-tap/apply_tap_patch.py [--engine-dir DIR]
        [--check] [--commit] [--print-header-sha256] [--print-record-layout]

Prints a JSON summary (header sha256, this generator's sha256, edited files,
branch commit, patch sha256) that the build identity carries.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

from refusal import Refuse  # noqa: E402

PIN = "58914e59c608ed4384ba6002e44c3465c58b2e71"
BRANCH = "sxt372-effect-tap"
HEADER_REL = "src/common/sxt372_effect_tap.h"

HEADER = r'''/*
 * sxt372_effect_tap.h -- SXT-372 effect input/output observation tap
 * (observation-only; DR-0022, DR-0005 class)
 *
 * Original to the 2AMLogic gf180-surge repository (Apache-2.0). It is
 * generated into the external Surge XT tree by
 * oracle/sxt372-effect-tap/apply_tap_patch.py -- the only committed form of
 * this instrumentation -- and becomes part of that GPL-3.0-or-later work when
 * built, which Apache-2.0 permits.
 *
 * Enabled only when the environment variable SXT372_TAP_DIR names a
 * directory. With it unset, every entry point returns at once and touches no
 * engine state. With it set, one little-endian binary stream is written under
 * that directory:
 *
 *   effect_tap.bin   one fixed-size Record per Effect::process_ringout call:
 *                    u32 magic, u16 version, u16 header_bytes, u32 block,
 *                    i32 slot, i32 type, u8 processed, u8 pad[3],
 *                    u32 frames, u32 reserved, then frames float32 in L,
 *                    frames float32 in R, frames float32 out L, frames float32
 *                    out R (frames = BLOCK_SIZE). `block` is the index of the
 *                    engine's SurgeSynthesizer::process() call since the
 *                    session began; `processed` is 1 when process() ran in
 *                    that call and 0 when only process_only_control() did.
 *
 * The tap changes no arithmetic, branch, or data path of the engine; every
 * inserted call only reads values that were already computed. The sink
 * assumes the single-threaded surgepy harness (construct and process on one
 * thread). Every record is flushed when written, so a stream is complete on
 * disk as soon as the harness returns from the render that produced it.
 */
#ifndef SXT372_EFFECT_TAP_H
#define SXT372_EFFECT_TAP_H

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

#include "globals.h"

namespace sxt372
{
constexpr uint32_t record_magic = 0x53333754u; // "S37T"
constexpr uint16_t record_version = 1;

struct Record
{
    uint32_t magic;
    uint16_t version;
    uint16_t header_bytes;
    uint32_t block;
    int32_t slot;
    int32_t type;
    uint8_t processed;
    uint8_t pad[3];
    uint32_t frames;
    uint32_t reserved;
    float inL[BLOCK_SIZE];
    float inR[BLOCK_SIZE];
    float outL[BLOCK_SIZE];
    float outR[BLOCK_SIZE];
};

struct Sink
{
    bool enabled{false};
    std::string dir;
    FILE *file{nullptr};
    uint32_t block{0}; // number of process() calls since the session began
    Record staging{};

    static Sink &get()
    {
        static Sink s;
        return s;
    }
};

// Re-evaluate SXT372_TAP_DIR. Called at the start of every engine block: the
// harness sets the variable before creating an engine instance, so every
// object of one instance shares one session, and a change of directory starts
// a new session (stream reopened, block counter reset) even when no new
// effect is constructed.
inline void session_begin()
{
    const char *d = std::getenv("SXT372_TAP_DIR");
    Sink &s = Sink::get();
    std::string want = (d && *d) ? std::string(d) : std::string();
    if (want == s.dir)
        return;
    if (s.file)
        std::fclose(s.file);
    s.file = nullptr;
    s.dir = want;
    s.enabled = false;
    s.block = 0;
    if (want.empty())
        return;
    s.file = std::fopen((want + "/effect_tap.bin").c_str(), "wb");
    s.enabled = (s.file != nullptr);
    if (!s.enabled)
        s.file = nullptr;
}

// SurgeSynthesizer::process(), first statement of every engine block.
inline void block_begin()
{
    session_begin();
    Sink &s = Sink::get();
    if (s.enabled)
        s.block++;
}

// Effect::process_ringout, before the ring-out gate: the block the effect
// received.
inline void tap_input(int slot, int type, const float *L, const float *R)
{
    Sink &s = Sink::get();
    if (!s.enabled)
        return;
    Record &r = s.staging;
    std::memset(&r, 0, sizeof(r));
    r.magic = record_magic;
    r.version = record_version;
    r.header_bytes = sizeof(Record);
    r.block = s.block - 1;
    r.slot = slot;
    r.type = type;
    r.frames = BLOCK_SIZE;
    std::memcpy(r.inL, L, BLOCK_SIZE * sizeof(float));
    std::memcpy(r.inR, R, BLOCK_SIZE * sizeof(float));
}

// Effect::process_ringout, after the gate: the block the effect left and
// whether process() ran.
inline void tap_output(bool processed, const float *L, const float *R)
{
    Sink &s = Sink::get();
    if (!s.enabled)
        return;
    Record &r = s.staging;
    r.processed = processed ? 1 : 0;
    std::memcpy(r.outL, L, BLOCK_SIZE * sizeof(float));
    std::memcpy(r.outR, R, BLOCK_SIZE * sizeof(float));
    if (std::fwrite(&r, sizeof(Record), 1, s.file) == 1)
        std::fflush(s.file);
}
} // namespace sxt372

#endif // SXT372_EFFECT_TAP_H
'''

EFFECT_CPP = "src/common/dsp/Effect.cpp"
SYNTH_CPP = "src/common/SurgeSynthesizer.cpp"

# (file, anchor, insertion, where) -- each anchor must occur exactly once.
EDITS = [
    (EFFECT_CPP,
     '#include "BonsaiEffect.h"\n',
     '#include "../../sxt372_effect_tap.h"\n',
     "after"),
    (SYNTH_CPP,
     '#include "SurgeSynthesizer.h"\n',
     '#include "sxt372_effect_tap.h"\n',
     "after"),
    (SYNTH_CPP,
     "void SurgeSynthesizer::process()\n{\n",
     "    sxt372::block_begin();\n",
     "after"),
    (EFFECT_CPP,
     "    int d = get_ringout_decay();\n",
     "    sxt372::tap_input(fxdata->fxslot, fxdata->type.val.i, dataL, dataR);\n",
     "after"),
    (EFFECT_CPP,
     "        process(dataL, dataR);\n",
     "        sxt372::tap_output(true, dataL, dataR);\n",
     "after"),
    (EFFECT_CPP,
     "        process_only_control();\n",
     "        sxt372::tap_output(false, dataL, dataR);\n",
     "after"),
]
EDITED_FILES = (EFFECT_CPP, SYNTH_CPP)
RECORD_LAYOUT = {
    "magic_u32": "0x53333754",
    "version_u16": 1,
    "record_bytes_field": "u16 = sizeof(Record) = 544 (the whole record)",
    "fields": ["magic u32", "version u16", "record_bytes u16", "block u32",
               "slot i32", "type i32", "processed u8", "pad u8[3]",
               "frames u32", "reserved u32", "inL f32[frames]",
               "inR f32[frames]", "outL f32[frames]", "outR f32[frames]"],
    "frames": 32,
    "header_bytes": 32,
    "record_bytes": 32 + 4 * 32 * 4,
    "byte_order": "little-endian IEEE-754 float32",
}


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def git(engine, *args):
    return subprocess.run(["git", "-C", engine, *args], capture_output=True,
                          text=True, check=True).stdout.strip()


def verify_pinned_clean(engine):
    head = git(engine, "rev-parse", "HEAD")
    if head != PIN:
        raise Refuse(f"engine HEAD is {head}, pin is {PIN}; refusing to patch a "
                     "different commit")
    dirty = git(engine, "status", "--porcelain", "--untracked-files=no")
    if dirty:
        raise Refuse(f"engine tree has modified tracked files:\n{dirty}")
    return head


def apply_edits(engine):
    touched = []
    for rel, anchor, insertion, where in EDITS:
        path = os.path.join(engine, rel)
        with open(path, "r", encoding="utf-8", newline="") as f:
            text = f.read()
        n = text.count(anchor)
        if n != 1:
            raise Refuse(f"{rel}: anchor occurs {n} times (expected exactly 1): "
                         f"{anchor!r}")
        text = text.replace(anchor, anchor + insertion if where == "after"
                            else insertion + anchor, 1)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        touched.append(rel)
    return touched


def patch_sha256(engine):
    """sha256 of the exact committed diff pin..HEAD (the patch identity)."""
    diff = subprocess.run(["git", "-C", engine, "diff", "--no-color", "--no-ext-diff",
                           PIN, "HEAD"], capture_output=True, check=True).stdout
    return hashlib.sha256(diff).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--engine-dir", default=os.environ.get("ORACLE_SURGE_DIR"))
    ap.add_argument("--check", action="store_true",
                    help="verify pin + clean tree only; write nothing")
    ap.add_argument("--commit", action="store_true",
                    help=f"create the single-commit branch {BRANCH} on top of the pin")
    ap.add_argument("--print-header-sha256", action="store_true",
                    help="print the sha256 of the header this script generates; "
                         "touch nothing (the build script compares it with the "
                         "engine tree's header)")
    ap.add_argument("--print-record-layout", action="store_true",
                    help="print the binary record layout the capture tool parses")
    args = ap.parse_args(argv)
    if args.print_header_sha256:
        print(sha256_bytes(HEADER.encode("utf-8")))
        return 0
    if args.print_record_layout:
        print(json.dumps(RECORD_LAYOUT, indent=2, sort_keys=True))
        return 0
    if not args.engine_dir:
        print("REFUSING: --engine-dir or ORACLE_SURGE_DIR is required", file=sys.stderr)
        return 2
    engine = os.path.abspath(args.engine_dir)
    try:
        verify_pinned_clean(engine)
        if args.check:
            print(f"OK: {engine} is at {PIN} with a clean tree")
            return 0
        if os.path.exists(os.path.join(engine, HEADER_REL)):
            raise Refuse(f"{HEADER_REL} already exists; tree already patched")
        touched = apply_edits(engine)
        with open(os.path.join(engine, HEADER_REL), "w", encoding="utf-8", newline="") as f:
            f.write(HEADER)
        summary = {
            "variant": BRANCH,
            "engine_pin": PIN,
            "header_rel": HEADER_REL,
            "header_sha256": sha256_bytes(HEADER.encode("utf-8")),
            "generator_sha256": sha256_bytes(open(os.path.abspath(__file__), "rb").read()),
            "edited_files": sorted(set(touched)),
            "inserted_calls": len(EDITS),
        }
        if args.commit:
            branches = git(engine, "branch", "--list", BRANCH)
            if branches:
                raise Refuse(f"branch {BRANCH} already exists: {branches}")
            git(engine, "checkout", "-q", "-b", BRANCH)
            git(engine, "add", "--", HEADER_REL, *EDITED_FILES)
            git(engine, "commit", "-q", "-m",
                f"{BRANCH}: observation-only effect input/output tap "
                "(gf180-surge #372/#444, DR-0022); generated by "
                "oracle/sxt372-effect-tap/apply_tap_patch.py")
            head = git(engine, "rev-parse", "HEAD")
            n_commits = git(engine, "rev-list", "--count", f"{PIN}..HEAD")
            changed = sorted(git(engine, "diff", "--name-only", PIN, "HEAD").splitlines())
            expected = sorted([HEADER_REL, *EDITED_FILES])
            if n_commits != "1":
                raise Refuse(f"branch is {n_commits} commits on top of the pin, expected 1")
            if changed != expected:
                raise Refuse(f"diff touches {changed}, expected {expected}")
            summary["branch"] = BRANCH
            summary["branch_commit"] = head
            summary["version_string_prefix"] = f"1.4.{BRANCH}."
            summary["patch_sha256"] = patch_sha256(engine)
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0
    except Refuse as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
