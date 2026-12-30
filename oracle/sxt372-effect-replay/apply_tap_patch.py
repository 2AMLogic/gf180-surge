#!/usr/bin/env python3
"""Generate the external DR-0023 controlled replay build on the Surge pin.

The frozen DR-0022 generator supplies the native stereo observer. Immediately
before that observer, the optional drive replaces just the selected slot's
input. Each surgepy child runs one schedule in a fresh process.
"""
import argparse
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
tap = importlib.import_module("oracle.sxt372-effect-tap.apply_tap_patch")
BRANCH = "sxt372-effect-replay"
HEADER_REL = tap.HEADER_REL
EDITED_FILES = tap.EDITED_FILES

HEADER = tap.HEADER + r'''
#ifndef SXT372_REPLAY_H
#define SXT372_REPLAY_H
#include <cerrno>

namespace sxt372
{
inline void refuse(const char *why)
{
    std::fprintf(stderr, "effect replay refused: %s\n", why);
    std::exit(3);
}

// One fresh engine per subprocess. The tap directory is private to this
// render. Each slot has its own context witness and optional drive file.
struct ReplaySlot
{
    FILE *context{};
    FILE *drive{};
};

template <class Params>
inline void replay_input(int slot, int type, bool present, const Params &params,
                         float *const *values, float *L, float *R)
{
    Sink &sink = Sink::get();
    if (!sink.enabled)
        return;
    static ReplaySlot slots[16]{};
    if (slot < 0 || slot >= 16)
        refuse("unexpected slot");
    auto &files = slots[slot];
    if (!files.context)
    {
        std::string suffix = "-" + std::to_string(slot) + ".bin";
        files.context = std::fopen((sink.dir + "/context" + suffix).c_str(), "wb");
        if (!files.context)
            refuse("cannot open context witness");
        files.drive = std::fopen((sink.dir + "/drive" + suffix).c_str(), "rb");
        if (!files.drive && errno != ENOENT)
            refuse("cannot open drive");
    }
    // Wire order is little-endian uint32 on the pinned x86_64 runtime.
    // Record each parameter's live modulated word, native value and flags.
    constexpr size_t count = sizeof(params) / sizeof(params[0]);
    uint32_t context[4 + 4 * count] = {sink.block - 1, uint32_t(slot),
                                      uint32_t(type), uint32_t(present)};
    for (size_t i = 0; i < count; ++i)
    {
        const auto &p = params[i];
        auto *word = context + 4 + 4 * i;
        std::memcpy(word, values[i], sizeof(uint32_t));
        std::memcpy(word + 1, &p.val, sizeof(uint32_t));
        word[2] = p.temposync | (p.absolute << 1) | (p.deactivated << 2) | (p.extend_range << 3);
        word[3] = uint32_t(p.deform_type);
    }
    if (files.drive)
    {
        decltype(context) expected{};
        if (std::fread(expected, sizeof(expected), 1, files.drive) != 1)
            refuse("missing drive context");
        if (std::memcmp(expected, context, sizeof(context)) != 0)
            refuse("drive block, instance or native controls differ");
        if (std::fread(L, sizeof(float), BLOCK_SIZE, files.drive) != BLOCK_SIZE ||
            std::fread(R, sizeof(float), BLOCK_SIZE, files.drive) != BLOCK_SIZE)
            refuse("truncated stereo input");
    }
    uint32_t applied = files.drive ? 1 : 0;
    if (std::fwrite(context, sizeof(context), 1, files.context) != 1 ||
        std::fwrite(&applied, sizeof(applied), 1, files.context) != 1)
        refuse("cannot write context witness");
}
} // namespace sxt372
#endif
'''


def apply_edits(engine):
    tap.apply_edits(engine)
    path = Path(engine, tap.EFFECT_CPP)
    source = path.read_bytes()
    anchor = b"    sxt372::tap_input("
    if source.count(anchor) != 1:
        raise tap.Refuse("expected exactly one native effect-input observer")
    call = (b"    sxt372::replay_input(fxdata->fxslot, fxdata->type.val.i, indata_present,\n"
            b"                         fxdata->p, pd_float, dataL, dataR);\n")
    path.write_bytes(source.replace(anchor, call + anchor))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine-dir", type=Path)
    parser.add_argument("--print-header-sha256", action="store_true")
    args = parser.parse_args()
    if args.print_header_sha256:
        print(tap.sha256_bytes(HEADER.encode()))
        return
    if args.engine_dir is None:
        parser.error("--engine-dir is required to create the replay commit")
    engine = args.engine_dir.resolve()
    tap.verify_pinned_clean(engine)
    header = engine / HEADER_REL
    if header.exists() or tap.git(engine, "branch", "--list", BRANCH):
        parser.error("replay header or branch already exists")
    tap.git(engine, "switch", "-c", BRANCH)
    apply_edits(engine)
    header.write_bytes(HEADER.encode())
    tap.git(engine, "add", "--", HEADER_REL, *EDITED_FILES)
    tap.git(engine, "commit", "-m", "Instrument the pinned engine for DR-0023 controlled replay")
    print(tap.git(engine, "rev-parse", "HEAD"))


if __name__ == "__main__":
    main()
