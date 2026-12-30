# Leg R controlled effect replay

Measured on 2026-12-30 for the settle-boundary audit in #318.

All 16 effect instances selected the **375-block fixture candidate** in
the zero-filled replay under each of their three native donor streams.
Eleven rows qualified for a native production inference and discriminated
the two model candidates. Four rows remain **NO_VERDICT**. Both
`alienappears` sequences passed the comparator at both boundaries. Both
`moire1` sequences had nonzero native pre-roll input that the controlled
drive replaced with zeros.

| Measurement | Run | BLOCKED | NOT_RUN |
|---|---:|---:|---:|
| Rows | 15/15 | 0 | 0 |
| Effect instances | 16/16 | 0 | 0 |
| Own-input native equivalence (instance × settle) | 48/48 | 0 | 0 |
| Matched drives (instance × donor × settle) | 144/144 | 0 | 0 |
| Native-prefix qualification from retained hashes | 15/15 | 0 | 0 |
| NC-C controls | 15/15 | 0 | 0 |

The three settles were 0, 2 and 375. Zero differed from 375 in the audio
or tail output under matched graded input and observed controls. The effect
processed silence during a positive settle. The controlled comparison
tests the two candidates in DR-0023. The minimum settling time is unmeasured.

At slot 7 on both `moire1` sequences, the native prefix differed from the
zero-filled drive at 2 and 375 blocks. On the notes sequence at target 375
with donor 375, the native and own-input audio-output hashes agree
(`6332f28e02c4…`). The zero-filled drive produced `d77cac72daad…` with the
same graded input and observed target controls. The poly sequence's
same-schedule output hashes agreed, leaving the effect of the native
prefix under other donors unmeasured. Both rows retain the controlled
375-block result and the comparator measurements. Production pre-roll
remains open for those rows.

## Row results

Sequence **notes** is `seq-notes-coverage-v1` and **poly** is `seq-poly-8-v1`.
The two C columns show the comparator verdict and mono RMS error in dBFS /
maximum absolute error in LSB. NC-C passes when the declared candidate
passes and the actual wrong-boundary comparator fails. A row PASS also
requires native-prefix agreement. The JSON retains stereo metrics, both
model hashes, the committed baseline check, and separate audio and tail
input, output, control and processing digests.

| Effect | Carrier | Sequence | Slots | R blocks | C at 0 | C at 375 | NC-C | Row |
|---|---|---|---|---:|---|---|---|---|
| delay | `dexie` | notes | 0 | 375 | FAIL (-49.12 / 44777.8) | PASS (-130.29 / 11.1) | PASS | PASS |
| delay | `metallic` | notes | 0, 4 | 375 | FAIL (-33.49 / 203756.3) | PASS (-108.98 / 182.4) | PASS | PASS |
| eq | `fm_bass_1` | notes | 0 | 375 | FAIL (-72.15 / 14262.7) | PASS (-120.04 / 7.8) | PASS | PASS |
| chorus | `alienappears` | notes | 7 | 375 | PASS (-94.44 / 530.4) | PASS (-94.59 / 530.4) | FAIL | NO_VERDICT |
| chorus | `alienappears` | poly | 7 | 375 | PASS (-79.23 / 1241.6) | PASS (-79.65 / 1230.1) | FAIL | NO_VERDICT |
| chorus | `fmcombo` | notes | 1 | 375 | FAIL (-15.50 / 1051694.1) | PASS (-98.42 / 274.9) | PASS | PASS |
| chorus | `fmcombo` | poly | 1 | 375 | FAIL (-19.91 / 573764.0) | PASS (-106.01 / 114.4) | PASS | PASS |
| chorus | `fmtwang2` | notes | 0 | 375 | FAIL (-26.39 / 346572.9) | PASS (-101.42 / 186.4) | PASS | PASS |
| chorus | `fmtwang2` | poly | 0 | 375 | FAIL (-13.45 / 1479919.5) | PASS (-99.58 / 177.2) | PASS | PASS |
| reverb2 | `moire1` | notes | 7 | 375 | FAIL (-55.17 / 11736.8) | PASS (-130.34 / 1.7) | PASS | NO_VERDICT |
| reverb2 | `moire1` | poly | 7 | 375 | FAIL (-45.07 / 33029.1) | PASS (-129.23 / 2.6) | PASS | NO_VERDICT |
| reverb2 | `mystical` | notes | 7 | 375 | FAIL (-50.79 / 16373.8) | PASS (-126.42 / 2.9) | PASS | PASS |
| reverb2 | `mystical` | poly | 7 | 375 | FAIL (-51.26 / 17321.5) | PASS (-126.81 / 4.0) | PASS | PASS |
| reverb2 | `tacobell` | notes | 6 | 375 | FAIL (-51.99 / 20923.3) | PASS (-118.66 / 9.0) | PASS | PASS |
| reverb2 | `tacobell` | poly | 6 | 375 | FAIL (-47.20 / 43532.1) | PASS (-114.32 / 22.0) | PASS | PASS |

The fresh native wet hashes reproduced the retained leg-E capture on all 45
row/settle pairs. At 375 blocks, all four neutrality renders agreed on
15/15 rows and the original fixture wet hash reproduced on 12/15. The three
differences were `dexie`, `metallic` and `fm_bass_1`, the same three recorded
in the earlier capture. C compares the fixed-point model to that committed
fixture. Its production baseline reproduced on 13/15 rows. Both
`alienappears` baselines were STALE on this host.
[Earlier capture](../artifacts/fixture-v3-restorable/capture-run.json).

The qualified rows produced **zero changes to committed PASS records**
for #12. The parent #318 retains the four open rows. Leg E continues to
report INPUT_DIFFERS on its native inputs.

## Build and fixture

Both external Surge builds used commit
`58914e59c608ed4384ba6002e44c3465c58b2e71`, the manifest submodules,
CPython 3.11.16, NumPy 1.26.4 and 48 kHz with 32 frames per block.
The unpatched source build and the replay build used GCC 13.3.0, CMake
Release and Unix Makefiles on Linux x86-64. The replay build added one
generated commit, `5d80c893fe242c893b8ce9793efb58a20674373c`.
The capture records contain the patch, module, generator and submodule
identities. Each row also names its fixture sidecar, loaded preset blob and
sequence. The engine checkouts and raw sample streams lived in private
worker scratch.

The driver recorded the method digest before opening an engine. Its native
gate compared all stereo float32 input and output bytes, processing bits and
observed controls in the settle, audio and tail windows. Each own-input block
also needed a witness that the replay drive supplied it. The pilot ran first
with fresh A0. It refused a changed sample, a one-block shift, a truncated
last block and a changed parameter word. The inventory run also refused
slot 4's Delay drive at slot 0 on `metallic`. See the [method](../../../decision-records/0023-controlled-effect-replay.md),
[pilot](pilot.json) and [full inventory](all-rows.json).

## Reproduction

Run the [leg R build and capture recipe](../../../oracle/README.md#controlled-effect-replay-leg-r-dr-0023)
with a new output path for each invocation. The pilot stops after native
equivalence and its controls. The full run completes all native gates before
comparing matched streams and completes those comparisons before invoking C.

On this worker the unpatched module was built from a clean external source
checkout using the interpreter and NumPy pins in `oracle/manifest.json`.
The interpreter archive matched its manifest SHA-256. Both external checkouts
used sparse checkout to omit MIDI and media files. JUCE's configure-time
headers came from Ubuntu packages unpacked into a private sysroot. The
fixture renderer skipped the call to `processMultiBlock` at settle zero
because surgepy rejects a zero-length buffer. The first event stayed at
block zero.

The recorded source digests identify the producing run. The native-prefix
qualification and updated row verdicts were derived from the retained
capture hashes and comparator metrics. A fresh oracle render for this
qualification was NOT_RUN. The regression in `tests/test_effect_replay.py`
checks inventory coverage and compares the retained native, own-input and
donor window hashes.
