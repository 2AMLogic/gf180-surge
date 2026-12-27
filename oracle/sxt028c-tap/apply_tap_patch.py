#!/usr/bin/env python3
"""SXT-028c oracle tap patch GENERATOR (DR-0005/0006/0007 method, rebuilt #565).

This original script is the only committed form of the SXT-028c Chorus tap
instrumentation whose original (commit ``21056f915``, tap header sha256
``556581c6...``) existed only in a departed maintainer's checkout. It
refuses unless the external Surge XT checkout (GPL-3.0-or-later; never part
of this repository) sits exactly at the pinned engine commit with a clean
tree, then

  1. writes the original tap sink ``src/common/sxt028c_tap.h`` (text below),
  2. inserts the guarded dump calls into ``ChorusEffect.h`` /
     ``ChorusEffectImpl.h``, each located by a short exact anchor that must
     occur exactly once, and
  3. with ``--commit``, creates the single-commit branch ``sxt028c-tap`` on
     top of the pin and verifies the diff touches exactly those files.

What the tap records (the per-voice control-plane trajectories named in
``reports/SXT-028c/EVIDENCE.md`` section 3): per ``setvars(false)`` call and
voice, the LFO phase ``lfophase``, the lag target passed to
``time[i].newValue`` and the ``rate`` / ``lfoout`` it was built from; per
sample and voice, the lagged delay time ``time[j].v``.

The inserted lines and the header are original (Apache-2.0, this
repository's LICENSE); built into the engine they become part of the GPL
work, which Apache-2.0 permits. The anchors are short functional locators
quoted from the pinned sources, used only to find the insertion points --
the "short functional snippet as cited data" principle DR-0006 was ratified
under. No other engine code is copied. The patch is observation-only: every
inserted call only reads values that were already computed (DR-0005).

Usage:
    python3 oracle/sxt028c-tap/apply_tap_patch.py [--engine-dir DIR]
        [--check] [--commit]

Prints a JSON summary (header sha256, this generator's sha256, edited
files, branch commit) that the build provenance record carries.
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
BRANCH = "sxt028c-tap"
HEADER_REL = "src/common/sxt028c_tap.h"

HEADER = r'''/*
 * sxt028c_tap.h -- SXT-028c oracle tap sink (observation-only)
 *
 * Original to the 2AMLogic gf180-surge repository (Apache-2.0). It is
 * generated into the external Surge XT tree by
 * oracle/sxt028c-tap/apply_tap_patch.py -- the only committed form of the
 * SXT-028c Chorus tap instrumentation (decision-records/0005/0006/0007;
 * issue #565) -- and becomes part of that GPL-3.0-or-later work when built,
 * which Apache-2.0 permits.
 *
 * Enabled only when the environment variable SXT028C_TAP_DIR names a
 * directory. With it unset, every entry point returns at once and touches
 * no engine state. With it set, two little-endian binary streams are
 * written under that directory:
 *
 *   chorus_ctrl.bin  one record per ChorusEffect::setvars(false) call and
 *                    voice: i32 tag=3, i32 slot, i32 voice, u32 block,
 *                    f8 lfophase, f4 lag_target, f4 rate, f4 lfoout
 *   chorus_time.bin  one record per sample and voice:
 *                    i32 tag=4, i32 slot, i32 voice, i32 k, f4 time_v
 *                    (time_v = the lagged delay time after time[j].process())
 *
 * The tap changes no arithmetic, branch, or data path of the engine; every
 * inserted call only reads values that were already computed. The sink
 * assumes the single-threaded surgepy harness (construct and process on
 * one thread).
 */
#ifndef SXT028C_TAP_H
#define SXT028C_TAP_H

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>

namespace sxt028c
{
struct Sink
{
    bool enabled{false};
    std::string dir;
    FILE *ctrl{nullptr};
    FILE *time{nullptr};
    uint32_t block{0};

    static Sink &get()
    {
        static Sink s;
        return s;
    }

    FILE *open(const char *leaf) { return std::fopen((dir + "/" + leaf).c_str(), "wb"); }

    void close()
    {
        if (ctrl)
            std::fclose(ctrl);
        if (time)
            std::fclose(time);
        ctrl = time = nullptr;
    }
};

// Re-evaluate SXT028C_TAP_DIR. Called from the constructor and at the first
// control dump of every block: the harness sets the variable before creating
// an engine instance, so every object of one instance shares one session,
// and a change of directory starts a new session (streams reopened, counter
// reset) even when no new ChorusEffect is constructed.
inline void session_begin()
{
    const char *d = std::getenv("SXT028C_TAP_DIR");
    Sink &s = Sink::get();
    std::string want = (d && *d) ? std::string(d) : std::string();
    if (want == s.dir)
        return;
    s.close();
    s.dir = want;
    s.enabled = false;
    s.block = 0;
    if (want.empty())
        return;
    s.ctrl = s.open("chorus_ctrl.bin");
    s.time = s.open("chorus_time.bin");
    s.enabled = (s.ctrl && s.time);
    if (!s.enabled)
        s.close();
}

// ChorusEffect constructor.
inline void chorus_created()
{
    session_begin();
}

// ChorusEffect::setvars(false), once per voice: the LFO phase, the lag
// target and the rate / lfoout it was built from.
inline void control_dump(int slot, int voice, double lfophase, float lagTarget,
                         float rate, float lfoout)
{
    if (voice == 0)
        session_begin();
    Sink &s = Sink::get();
    if (!s.enabled)
        return;
    int32_t head[3] = {3, slot, voice};
    uint32_t blk = s.block;
    float tail[3] = {lagTarget, rate, lfoout};
    std::fwrite(head, sizeof(int32_t), 3, s.ctrl);
    std::fwrite(&blk, sizeof(uint32_t), 1, s.ctrl);
    std::fwrite(&lfophase, sizeof(double), 1, s.ctrl);
    std::fwrite(tail, sizeof(float), 3, s.ctrl);
}

// ChorusEffect::process, once per sample and voice.
inline void time_dump(int slot, int voice, int k, float timeV)
{
    Sink &s = Sink::get();
    if (!s.enabled)
        return;
    int32_t head[4] = {4, slot, voice, k};
    std::fwrite(head, sizeof(int32_t), 4, s.time);
    std::fwrite(&timeV, sizeof(float), 1, s.time);
}

// ChorusEffect::process, end of block.
inline void block_end()
{
    Sink &s = Sink::get();
    if (!s.enabled)
        return;
    s.block++;
    std::fflush(s.ctrl);
    std::fflush(s.time);
}
} // namespace sxt028c

#endif // SXT028C_TAP_H
'''

CHORUS_H = "src/common/dsp/effects/ChorusEffect.h"
CHORUS_IMPL = "src/common/dsp/effects/ChorusEffectImpl.h"

# (file, anchor, insertion, where) -- each anchor must occur exactly once.
EDITS = [
    (CHORUS_H,
     "#include <vembertech/lipol.h>\n",
     '#include "../../sxt028c_tap.h"\n',
     "after"),
    (CHORUS_IMPL,
     "    feedback.set_blocksize(BLOCK_SIZE);\n",
     "    sxt028c::chorus_created();\n",
     "after"),
    (CHORUS_IMPL,
     "            time[i].newValue(storage->samplerate * tm * (1 + lfoout));\n",
     "            sxt028c::control_dump((int)fxdata->fxslot, i, lfophase[i],\n"
     "                                  storage->samplerate * tm * (1 + lfoout), rate, lfoout);\n",
     "after"),
    (CHORUS_IMPL,
     "            float vtime = time[j].v;\n",
     "            sxt028c::time_dump((int)fxdata->fxslot, j, k, vtime);\n",
     "after"),
    (CHORUS_IMPL,
     "    wpos = wpos & (max_delay_length - 1);\n",
     "    sxt028c::block_end();\n",
     "after"),
]
EDITED_FILES = (CHORUS_H, CHORUS_IMPL)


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
    args = ap.parse_args(argv)
    if args.print_header_sha256:
        print(sha256_bytes(HEADER.encode("utf-8")))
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
                f"{BRANCH}: observation-only oracle tap sink (gf180-surge #565, "
                "DR-0005/0006/0007 method); generated by "
                "oracle/sxt028c-tap/apply_tap_patch.py")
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
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0
    except Refuse as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
