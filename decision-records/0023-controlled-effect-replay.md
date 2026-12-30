# 0023 — Controlled effect-input replay at the settle boundary

- **Status:** RECORDED — diagnostic method for #372
- **Date:** 2026-12-30
- **Scope:** Leg R of #318. The production budget decision belongs to #12.

## Question and intervention

Leg E found different audio inputs at different settles in all 16 effect
instances. Leg R asks whether changing the number of silent blocks before
the first event changes the **observed stereo output of one slot**, given the
same subsequent stereo input. Each trial starts a fresh pinned Surge engine,
loads the native preset, and uses the fixture scheduler at 48 kHz / block 32.
The treatment is 0, 2 or 375 engine blocks before the same events. Each slot
keeps its own native initialization, ring-out dispatch, parameter updates and
DSP history. In `metallic` slots 0 and 4 are separate experiments.

The replay build injects both float32 input channels immediately before the
existing DR-0022 observer at the selected instance. The engine computes its own
output and processing decision. Other instances run natively. A witness at
the injection site records the block, slot, effect type, native input-present
flag, modulated parameter words, stored parameter values, tempo-sync, absolute,
deactivation and range flags, deform types, and whether input was supplied.
A drive carries the **target** schedule's native context. A context mismatch
refuses the drive before processing. Control parameters are observed, never
restored from a donor. Hidden DSP state can evolve throughout the silent blocks.

## Prerequisites and native equivalence

Use the manifest engine and submodule pins, runtime, clean generated patch,
build/module identities and one host. Bind each capture to its preset blob,
fixture sidecar, sequence bytes, instance, block grid and fresh subprocess.
Check repeatability of the wet bus with the independent fixture renderer at
each settle and compare it with the native capture. With replay disabled
compare tap-on, tap-off, a second patched-off render and unpatched on the
same fixture schedule. Retained leg-E hashes cannot supply replay samples.

First drive every block of each target's **own native input** back into that
target at the same settle. Require an applied-drive witness on every block,
complete ordered stereo inputs, outputs and processed bits identical to
native from block zero through the last tail block, and identical context.
A one-sample error, shift, truncation, cross-instance stream or changed
control must be refused. Each required row and instance is declared before
reading its fixture. Missing fixture rows and their unrun controls remain
in the coverage record. Before matched comparison, the full inventory must
pass native equivalence and demonstrate all five refusals, including
`metallic` slots 4 into 0. The pilot demonstrates the four `dexie` refusals.

## Predeclared inference

For each target, use each of the three fresh native audio-plus-tail streams
in turn as donor. At each of the three target settles, drive exactly that
donor's graded input after a prefix of that many all-zero stereo blocks.
Check the observed input against the drive byte for byte, including the
prefix, and retain separate audio and tail input hashes. The graded native
control words and input-present flag must also match across the three
schedules. Differences there leave the result open.

For a given donor compare the complete audio and tail output blocks:

- Equality at all three settles gives zero blocks, scoped to the measured
  output windows.
- If zero differs from 375 and the effect processed silent input during a
  positive settle, select the fixture's 375-block candidate. This comparison
  does not identify a minimum settling time.
- Other patterns, including zero matching 375 while 2 differs, give
  NO_VERDICT with the observed reason.

A row resolves only when every donor and every target instance gives the same
controlled candidate. These rules read no model output, comparator score or
budget.

## Native qualification and model verdict

PR #932 review added the native-prefix check below. The producing run used
the controlled inference above. The updated qualification uses its retained
window hashes and comparator metrics.

To qualify that candidate for a native production inference, compare the
zero-filled replay with the native capture at each target schedule using its
own graded input as donor. Check the settle input hashes and the audio and
tail output hashes. The same-schedule drive holds the graded input and
observed target controls fixed, so a changed graded output exposes sensitivity
to prefix replacement. Any changed prefix leaves production open even if
its own-donor output agrees. A broader claim would require repeating the
matched-donor comparisons with the target's captured native prefix. Keep
the controlled measurement for those rows.

After controlled resolution run both model candidates through the existing
leaf comparator. Measure sensitivity by model WAV equality and retain both
comparisons. For a sensitive row, discrimination requires the declared
candidate to PASS and the wrong candidate to FAIL. A failed or inconclusive
declared candidate leaves the row open even if the wrong candidate FAILs.
If the model is invariant, record the hashes and require a comparator PASS
at the declared candidate. A row PASS additionally requires native-prefix
agreement. With that agreement, route a potential change to a committed
PASS to #12 with the old and new metrics before changing any publication.

Leg R measures a controlled intervention. Its verdict covers only the tested
preset, instance, schedules, donors, observed controls and output windows.
Native leg E, A0/A/A_early/B/C, fidelity, musical quality, preset support and
hardware qualification each have their own evidence.

## Source policy

The original Apache-2.0 generator in `oracle/sxt372-effect-replay/` composes
the frozen DR-0022 observer with an optional drive in the external GPL engine
at `58914e59c608ed4384ba6002e44c3465c58b2e71`. It uses the effect entry
point and parameter interface of that pin. The driver calls the external
binding. Engine sources, generated diffs, compiled modules, parameter streams
and raw audio stay outside git. The repository retains the recipe, identities,
hashes, comparisons and coverage.
