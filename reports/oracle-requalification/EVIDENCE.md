# Arm64 macOS oracle on a newer host: requalification (2027-01-02)

Part of #16 and #317. Engine pin unchanged:
`surge-synthesizer/surge@58914e59c608ed4384ba6002e44c3465c58b2e71`. The engine
(GPL-3.0-or-later) was built and run outside this repository; only hashes,
metrics and our own tools are committed.

## 1. Does the host meet the recorded identity? No.

| item | recorded (`oracle/manifest.json`) | this host |
|---|---|---|
| macOS | 26.5.1 | 27.3 |
| Xcode / Apple clang | 26.6 / clang-2100.1.1.101 | 27.3 / clang-2100.5.3.3 |
| cmake | 4.4.3 | 4.5.2 |
| CPython / numpy | 3.11.16 / 1.26.4 | 3.11.16 / 1.26.4 |
| engine commit, 22 submodules | pinned | same (`oracle/fetch-and-build.sh --verify-only` PASS) |

`oracle/manifest.json` is **not** changed here. What follows measures whether
the difference matters; adopting this build as an accepted equivalent is an
operator decision (section 6).

## 2. Build

`oracle/fetch-and-build.sh` as prescribed: **FAIL** with the default 27.3 SDK.
Its libc++ rejects the 10.15 deployment target (`availability.h`: "The selected
platform is no longer supported by libc++"). Two workarounds, neither touching
the script or the engine:

| build | how | surgepy sha256 |
|---|---|---|
| A (used below) | `SDKROOT=.../MacOSX26.5.sdk`, target stays 10.15 | `ead256dc...` |
| B | SDK 27.3, deployment target 13.0 | `c61d64fd...` |
| control | as A plus `-ffp-contract=off` | `a4bce613...` |

A and B pass no `-ffp-contract`, so clang's default applies. Realised flags are
in the JSON records.

## 3. Identity check: does it render the recorded bytes?

`oracle/requalify_host.py` re-renders every committed fixture of SXT-012,
SXT-023 and SXT-025 that the recorded arm64 build produced with a 3x
determinism record, 3 times each, and compares sha256. No tolerance and no
alignment.

Hash agreement and qualification are separate results:

| build | SXT-012 | SXT-023 (Delay, EQ) | SXT-025 (Reverb 1) | hash agreement | qualification |
|---|---|---|---|---|---|
| A | 40/40 identical | 6/6 | 4/4 | PASS | **BLOCKED** |
| B | 40/40 | 6/6 | 4/4 | PASS | **BLOCKED** |
| control (`-ffp-contract=off`) | 0/40 | 0/6 | 0/4 | FAIL, every bus repeatable | **BLOCKED** |

**Why BLOCKED.** The contract (section 3, step 1) blocks a candidate whose
identity record is incomplete. These records hold the engine commit, a clean
tree, the module sha256, the compiler and the realised flags, but not the
submodule commits. Section 1 reports `--verify-only` as PASS for them; no
transcript was kept. The first version of the tool did not check any of this.
It now checks identity, the 50 expected cases and repeatability before it
gives a verdict, and it records the submodules. `--regrade` applies those rules
to the three records: the missing submodules are the only reason in each.
Running section 8 again on that Mac is what clears it.

The JSON files are the original runs, unedited. Their `verdict` field is the
old hash-only verdict and is **STALE** as a qualification.

20 `koala2` buses are NOT_RUN: the record itself does not repeat them.

## 4. #16: the substitute check of `reports/sxt-023/reference-contract.md` section 3

Steps 2 to 7 are measurements on build A. They do not qualify it while step 1
is BLOCKED.

| step | result |
|---|---|
| 1 identity record | **BLOCKED**: submodule commits not recorded (section 3). Module sha256 and realised flags (section 1.2 items 1 and 2) are recorded **for build A**, still missing for the original binary |
| 2 paired inputs, dry hash equal | PASS, all three fixtures |
| 3 repeats, 3x bit-identical | PASS |
| 4 d(t) trajectory, fused model, metallic `ains1` and `send1`, dexie `ains1`, L and R | PASS, table below |
| 5 wet audio, `--per-channel-budgets` | PASS on proposed budgets. The engine wet bus equals the fixture bit for bit |
| 6 defeating control | FAIL, as required, on metallic |
| 7 scope | these fixtures' parameter sets only |

Worst replay residual per channel in dB (bar: -40), L / R:

| instance | build A, fused model (frozen) | build A, pre-revision model (control) | control build, fused model | control build, x86 semantics |
|---|---|---|---|---|
| metallic ains1 | -51.2 / -49.5 | +3.7 / +3.8 FAIL | -31.2 / -31.4 FAIL | -78.5 / -78.5 |
| metallic send1 (24,000 samples) | -45.1 / -45.0 | +3.7 / +3.7 FAIL | **+3.7 / +3.7 FAIL** (dv 5.93) | -80.9 / -81.7 |
| dexie ains1 | -49.6 / -47.0 | +3.7 / +3.8 FAIL | NOT_RUN | NOT_RUN |
| depth-0 controls, three instances | -65.2 or better | FAIL | NOT_RUN | NOT_RUN |

This is the first direct d(t) probe on an arm64 macOS build (section 1.2
item 3). The control repeats the Linux failure (dv 5.93 samples) on one machine
by changing one compiler flag, so FMA contraction is enough to cause it.
Records: `reports/sxt-023/artifacts-followup/dt-probe-arm64-macos/`.

Model against reference, worst of L/R/mono (`audio-*.json`):

| fixture | max (LSB of 2^-21) | rms dBFS | spectral corr | |
|---|---|---|---|---|
| metallic (Delay x2) | 812 | -98.0 | 1.0000 | PASS, budgets proposed |
| dexie (Delay) | 42 | -123.1 | 1.0000 | PASS, budgets proposed |
| fm_bass_1 (EQ) | 8 | -120.0 | 1.0000 | PASS, budgets proposed |

The regenerated model renders equal the committed ones byte for byte. RTL legs
were not re-run.

## 5. #317: what the harness control compares

`reports/SXT-028e-sse/artifacts-arm64-macos/control-attribution*.json`:

| | build A | control build |
|---|---|---|
| stereo float, vs committed SXT-028c render (Linux x86_64, state-tap build), the control's reference | differs, -23.80 dB | differs, -23.80 dB |
| **mono int16 projection**, vs committed SXT-014 render of the same case (recorded arm64 build) | bit-identical | differs |
| one immediate `preeq_freq_f` write and read-back (bound 4 ULP) | 6 ULP | 1 ULP |

- The harness control compares a macOS arm64 render with one from a Linux
  state-tap build.
- Build A reproduces the recorded arm64 render **in mono int16 only**. That
  projection cannot see a channel swap or a small stereo difference, and no
  stereo float render of this case by the recorded build is committed. The
  stereo difference from the Linux render is therefore **unresolved**: it is
  not shown to be the platform, the tap build, or this host.
- Turning FMA off does not remove the difference.
- In the read-back probe the distance falls from 6 to 1 ULP with FMA off. The
  probe sets one parameter on a fresh engine; it skips the carrier load and the
  settle of `distortion_sse_synthetic.construct`. Whether the real construction
  behaves the same on the two builds is NOT_RUN.

The bound and the control are unchanged, so the 14 legs stay **NOT_RUN**.

## 6. Decisions this asks for

1. Once section 3 is re-run and no longer BLOCKED: accept builds that pass it
   *with* its failing control as equivalent arm64 oracles for the listed cases
   (#16, #317). Nothing here assumes it.
2. #317: whether the harness control should use an arm64 stereo reference of
   the same case, and whether the read-back bound should be per platform. Both
   change an acceptance check, and both first need the missing runs of
   section 5.

## 7. Not shown

- That any build here is a qualified oracle (section 3).
- Equality with the original binary, whose sha256 was never recorded.
- Anything about presets outside the listed cases, or any frozen budget (#12).
- #135: it needs clang-2100.1.1.101, which this host does not have. NOT_RUN.
- #101, #307, #308: NOT_RUN.

## 8. Reproduce

```bash
export ORACLE_SURGE_DIR=<external checkout>     # cpython 3.11, numpy 1.26.4
python oracle/requalify_host.py --out A.json
ORACLE_BUILD_DIR_REL=build-py311-fpcontract-off \
  python oracle/requalify_host.py --expect FAIL --out control.json
# no engine needed; exits 1 on the committed records (BLOCKED, submodules):
python oracle/requalify_host.py --regrade reports/oracle-requalification/arm64-macos27-sdk26.5.json
python tools/probe_delay_dt_engine.py --slug metallic --depth0-control --out dt.json
python reports/SXT-028e-sse/artifacts-arm64-macos/control-attribution.py out.json
```
