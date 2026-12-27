#!/usr/bin/env python3
"""SXT-028a oracle tap patch GENERATOR (DR-0006 method, rebuilt under #565).

This original script is the only committed form of the DR-0006 Airwindows
tap instrumentation. It refuses unless the external Surge XT checkout
(GPL-3.0-or-later; never part of this repository) sits exactly at the
pinned engine commit with a clean tree, then

  1. writes the original tap sink ``src/common/sxt028a_tap.h`` (text below),
  2. inserts the guarded dump calls into three engine files, each located by
     a short exact anchor that must occur exactly once, and
  3. with ``--commit``, creates the single-commit branch ``sxt028a-tap`` on
     top of the pin and verifies the diff touches exactly those files.

The inserted lines and the header are original (Apache-2.0, this
repository's LICENSE); built into the engine they become part of the GPL
work, which Apache-2.0 permits. The anchors are short functional locators
quoted from the pinned sources, used only to find the insertion points --
the same "short functional snippet as cited data" principle DR-0006 was
ratified under. No other engine code is copied. The patch is
observation-only: it changes no arithmetic, branch, or data path (DR-0005).

Two of the three edited files are the Galactic sources the engine bundles
under ``libs/airwindows`` (MIT per DR-0015); the third is the Surge
Airwindows adapter.

Usage:
    python3 oracle/sxt028a-tap/apply_tap_patch.py [--engine-dir DIR]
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
BRANCH = "sxt028a-tap"
HEADER_REL = "src/common/sxt028a_tap.h"

HEADER = r'''/*
 * sxt028a_tap.h -- SXT-028a oracle tap sink (observation-only)
 *
 * Original to the 2AMLogic gf180-surge repository (Apache-2.0). It is
 * generated into the external Surge XT tree by
 * oracle/sxt028a-tap/apply_tap_patch.py -- the only committed form of the
 * DR-0006 tap instrumentation (decision-records/0006; issue #565) -- and
 * becomes part of that GPL-3.0-or-later work when built, which Apache-2.0
 * permits.
 *
 * Enabled only when the environment variable SXT028A_TAP_DIR names a
 * directory. With it unset, every entry point returns at once and touches
 * no engine state. With it set, three little-endian binary streams are
 * written under that directory:
 *
 *   aw_iostream.bin  one record per AirWindowsEffect::process call:
 *                    i32 tag=1, i32 slot, i32 algid, u32 seq, u32 n,
 *                    then n * { inL, inR, outL, outR } f32
 *                    (slot = FxStorage::fxslot, algid = the streamed
 *                    algorithm id; in = the adapter-boundary input as
 *                    passed in, out = the block after processing)
 *   aw_fpd.bin       one record per Galactic constructor:
 *                    u32 tag=2, u32 fpdL, u32 fpdR
 *   aw_galstate.bin  56 bytes per Galactic sample, end-of-sample state:
 *                    f8 vibM, f8 oldfpd, i32 countM, f8 iirAL, f8 iirBL,
 *                    i32 countI, f8 fbAL, f8 fbAR
 *                    The k>0-th Galactic of a session writes
 *                    aw_galstate.<k>.bin instead, so a second concurrent
 *                    AW-49 slot never corrupts the first one's framing and
 *                    nothing is silently dropped.
 *
 * The tap changes no arithmetic, branch, or data path of the engine; it
 * only copies values out after they are computed. The sink assumes the
 * single-threaded surgepy harness (construct and process on one thread).
 */
#ifndef SXT028A_TAP_H
#define SXT028A_TAP_H

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <unordered_map>

namespace sxt028a
{
constexpr int kMaxBlock = 256;
constexpr int kGalStateBytes = 56;

struct Sink
{
    bool enabled{false};
    std::string dir;
    FILE *iostream{nullptr};
    FILE *fpd{nullptr};
    FILE *galstate{nullptr};
    std::unordered_map<int, FILE *> galstateExtra;
    uint32_t seq{0};
    int instances{0};
    std::unordered_map<const void *, int> instanceOf;
    float stageIn[kMaxBlock][2];
    int stageSlot{0}, stageAlgid{0}, stageN{0};
    bool staged{false}, overflowed{false};

    static Sink &get()
    {
        static Sink s;
        return s;
    }

    FILE *open(const char *leaf) { return std::fopen((dir + "/" + leaf).c_str(), "wb"); }

    void close()
    {
        if (iostream)
            std::fclose(iostream);
        if (fpd)
            std::fclose(fpd);
        if (galstate)
            std::fclose(galstate);
        for (auto &kv : galstateExtra)
            if (kv.second)
                std::fclose(kv.second);
        galstateExtra.clear();
        iostream = fpd = galstate = nullptr;
    }
};

// Re-evaluate SXT028A_TAP_DIR. Called at the first entry point of every
// adapter block and from the Galactic constructor: the harness sets the
// variable before creating an engine instance, so every object of one
// instance shares one session, and a change of directory starts a new
// session (streams reopened, counters reset) even when the next object the
// engine constructs is not a Galactic (a probe that injects another
// Airwindows algorithm first would otherwise append to the previous
// fixture's stream).
inline void session_begin()
{
    const char *d = std::getenv("SXT028A_TAP_DIR");
    Sink &s = Sink::get();
    std::string want = (d && *d) ? std::string(d) : std::string();
    if (want == s.dir)
        return;
    s.close();
    s.dir = want;
    s.enabled = false;
    s.seq = 0;
    s.instances = 0;
    s.instanceOf.clear();
    s.staged = false;
    s.overflowed = false;
    if (want.empty())
        return;
    s.iostream = s.open("aw_iostream.bin");
    s.fpd = s.open("aw_fpd.bin");
    s.galstate = s.open("aw_galstate.bin");
    s.enabled = (s.iostream && s.fpd && s.galstate);
    if (!s.enabled)
        s.close();
}

inline void flush()
{
    Sink &s = Sink::get();
    if (!s.enabled)
        return;
    if (s.iostream)
        std::fflush(s.iostream);
    if (s.fpd)
        std::fflush(s.fpd);
    if (s.galstate)
        std::fflush(s.galstate);
    for (auto &kv : s.galstateExtra)
        if (kv.second)
            std::fflush(kv.second);
}

// AirWindowsEffect::process, adapter boundary: the input as passed in.
inline void stage_input(int slot, int algid, const float *L, const float *R, int n)
{
    session_begin();
    Sink &s = Sink::get();
    if (!s.enabled)
        return;
    if (n > kMaxBlock)
    {
        s.overflowed = true;
        return;
    }
    s.stageSlot = slot;
    s.stageAlgid = algid;
    s.stageN = n;
    for (int i = 0; i < n; ++i)
    {
        s.stageIn[i][0] = L[i];
        s.stageIn[i][1] = R[i];
    }
    s.staged = true;
}

// AirWindowsEffect::process, adapter boundary: the block after processing.
inline void emit_block(const float *L, const float *R, int n)
{
    Sink &s = Sink::get();
    if (!s.enabled)
        return;
    if (s.staged && n == s.stageN && !s.overflowed)
    {
        int32_t head[3] = {1, s.stageSlot, s.stageAlgid};
        uint32_t tail[2] = {s.seq++, static_cast<uint32_t>(n)};
        std::fwrite(head, sizeof(int32_t), 3, s.iostream);
        std::fwrite(tail, sizeof(uint32_t), 2, s.iostream);
        float rec[4];
        for (int i = 0; i < n; ++i)
        {
            rec[0] = s.stageIn[i][0];
            rec[1] = s.stageIn[i][1];
            rec[2] = L[i];
            rec[3] = R[i];
            std::fwrite(rec, sizeof(float), 4, s.iostream);
        }
    }
    s.staged = false;
    flush();
}

// Galactic constructor: the two rand()-drawn seeds.
inline int galactic_created(const void *self, uint32_t fpdL, uint32_t fpdR)
{
    session_begin();
    Sink &s = Sink::get();
    const int k = s.instances++;
    s.instanceOf[self] = k;
    if (s.enabled)
    {
        uint32_t rec[3] = {2u, fpdL, fpdR};
        std::fwrite(rec, sizeof(uint32_t), 3, s.fpd);
        std::fflush(s.fpd);
    }
    return k;
}

// Galactic::processReplacing, once per sample, after the state updates.
inline void galstate_dump(const void *self, double vibM, double oldfpd, int countM,
                          double iirAL, double iirBL, int countI, double fbAL, double fbAR)
{
    Sink &s = Sink::get();
    if (!s.enabled)
        return;
    auto it = s.instanceOf.find(self);
    if (it == s.instanceOf.end())
        return;
    FILE *f;
    if (it->second == 0)
    {
        f = s.galstate;
    }
    else
    {
        // one stream per instance index, so no two Galactic objects
        // interleave their records in one file
        f = s.galstateExtra[it->second];
        if (!f)
        {
            f = s.open(("aw_galstate." + std::to_string(it->second) + ".bin").c_str());
            s.galstateExtra[it->second] = f;
        }
    }
    if (!f)
        return;
    char buf[kGalStateBytes];
    std::memcpy(buf + 0, &vibM, 8);
    std::memcpy(buf + 8, &oldfpd, 8);
    std::memcpy(buf + 16, &countM, 4);
    std::memcpy(buf + 20, &iirAL, 8);
    std::memcpy(buf + 28, &iirBL, 8);
    std::memcpy(buf + 36, &countI, 4);
    std::memcpy(buf + 40, &fbAL, 8);
    std::memcpy(buf + 48, &fbAR, 8);
    std::fwrite(buf, 1, kGalStateBytes, f);
}
} // namespace sxt028a

#endif // SXT028A_TAP_H
'''

AW_ADAPTER = "src/common/dsp/effects/airwindows/AirWindowsEffect.cpp"
GALACTIC_CTOR = "libs/airwindows/src/Galactic.cpp"
GALACTIC_PROC = "libs/airwindows/src/GalacticProc.cpp"

# (file, anchor, insertion, where) -- each anchor must occur exactly once.
EDITS = [
    (AW_ADAPTER,
     '#include "DebugHelpers.h"\n',
     '#include "../../../sxt028a_tap.h"\n',
     "after"),
    (AW_ADAPTER,
     "void AirWindowsEffect::process(float *dataL, float *dataR)\n{\n",
     "    sxt028a::stage_input((int)fxdata->fxslot, fxdata->p[0].val.i, dataL, dataR,\n"
     "                         BLOCK_SIZE);\n",
     "after"),
    (AW_ADAPTER,
     "    mech::copy_from_to<BLOCK_SIZE>(outR, dataR);\n",
     "    sxt028a::emit_block(dataL, dataR, BLOCK_SIZE);\n",
     "after"),
    (GALACTIC_CTOR,
     '#include "Galactic.h"\n#endif\n',
     '#include "../../../src/common/sxt028a_tap.h"\n',
     "after"),
    (GALACTIC_CTOR,
     "\t//this is reset: values being initialized only once. Startup values, whatever they are.\n",
     "\t(void)sxt028a::galactic_created(this, fpdL, fpdR);\n",
     "after"),
    (GALACTIC_PROC,
     '#include "Galactic.h"\n#endif\n',
     '#include "../../../src/common/sxt028a_tap.h"\n',
     "after"),
    (GALACTIC_PROC,
     "\t\t*out1 = inputSampleL;\n\t\t*out2 = inputSampleR;\n",
     "\t\tsxt028a::galstate_dump(this, vibM, oldfpd, countM, iirAL, iirBL, countI,\n"
     "\t\t                       feedbackAL, feedbackAR);\n",
     "before"),
]
EDITED_FILES = (AW_ADAPTER, GALACTIC_CTOR, GALACTIC_PROC)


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
                "DR-0006 method); generated by oracle/sxt028a-tap/apply_tap_patch.py")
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
