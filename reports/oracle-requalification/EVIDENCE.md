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

| build | SXT-012 | SXT-023 (Delay, EQ) | SXT-025 (Reverb 1) | verdict |
|---|---|---|---|---|
| A | 40/40 identical | 6/6 | 4/4 | **PASS** |
| B | 40/40 | 6/6 | 4/4 | **PASS** |
| control (`-ffp-contract=off`) | 0/40 | 0/6 | 0/4 | **FAIL, as required** |

20 `koala2` buses are NOT_RUN: the record itself does not repeat them.

## 4. #16: the substitute check of `reports/sxt-023/reference-contract.md` section 3

| step | result |
|---|---|
| 1 identity record (module sha256, realised flags) | PASS; section 1.2 items 1 and 2 are now recorded **for build A**, still missing for the original binary |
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

| fixture | max (2^-23 LSB) | rms dBFS | spectral corr | |
|---|---|---|---|---|
| metallic (Delay x2) | 812 | -98.0 | 1.0000 | PASS, budgets proposed |
| dexie (Delay) | 42 | -123.1 | 1.0000 | PASS, budgets proposed |
| fm_bass_1 (EQ) | 8 | -120.0 | 1.0000 | PASS, budgets proposed |

The regenerated model renders equal the committed ones byte for byte. RTL legs
were not re-run.

## 5. #317: why its harness control fails

`reports/SXT-028e-sse/artifacts-arm64-macos/control-attribution*.json`:

| | build A | control build |
|---|---|---|
| vs committed SXT-028c render (Linux x86_64), the control's reference | differs, -23.80 dB | differs, -23.80 dB |
| vs committed SXT-014 render of the same case (recorded arm64 build) | **bit-identical** | differs |
| synthetic `preeq_freq_f` read-back (bound 4 ULP) | 6 ULP, refused | 1 ULP |

- The control compares an arm64 render with a Linux one. This host is not at
  fault: it reproduces the recorded arm64 render exactly.
- FMA does not explain the Linux difference, which is unchanged with it off.
  The cause is **not determined**.
- FMA does explain the 6 ULP read-back.

The bound and the control are unchanged, so the 14 legs stay **NOT_RUN**.

## 6. Decisions this asks for

1. Accept builds that pass section 3 *with* its failing control as equivalent
   arm64 oracles for the listed cases (#16, #317). Nothing here assumes it.
2. #317: point the harness control at the arm64 render of the same case, and
   restate the read-back bound per platform. Both change an acceptance check.

## 7. Not shown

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
python tools/probe_delay_dt_engine.py --slug metallic --depth0-control --out dt.json
python reports/SXT-028e-sse/artifacts-arm64-macos/control-attribution.py out.json
```
