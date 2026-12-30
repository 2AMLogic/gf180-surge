# SXT-270 evidence record — re-grade of the six SXT-028a compare records

Issue #270, item (1). Date: 2026-12-30. Host: `loom-crew-10` (Linux x86_64,
glibc 2.39, g++ 13.3.0; renders and comparisons under CPython 3.11.16 /
numpy 1.26.4).

**Claim scope.** Model-vs-pinned-engine at the AW-49 slot boundary, against
[PROPOSED] budgets (PENDING-FREEZE). No complete-wet, preset-support,
listening, RTL, synthesis or hardware claim.

## Oracle

`1.4.sxt028a-tap.bc7f8695`, the rebuilt tap oracle of #565, authorized for
this re-grade by the DR-0006 amendment ratified in #888. It is not the lost
`962503f3e` build. It was installed with `oracle/fetch_tap_prebuilt.sh
sxt028a-tap` (archive, member-list, module sha256 and version-string checks
passed) over a RAM-backed private root symlinked to the #232 vanilla prebuilt.
The shared oracle cache was not written.

## Captures

`tools/render_aw49_reference.py`, unchanged, all six cases. Each comparison
uses that render's own taps. Sidecars: `renders/`. All six report
`probe_deterministic_taps_off_x2`, `probe_taps_on_eq_taps_off` and
`cross_build_baseline_eq` true. The sidecar's `baseline_build` label is fixed
text in the tool; the baseline module actually loaded here is the vanilla
prebuilt's `build-py311`.

The tap `.npz` and wet WAV bytes are not committed. They are in the private
artifact store:
`manifests/artifacts/sxt-270-aw49-captures-2026-12-30.manifest.json`
(12 objects, `klt artifact verify`: 0 of 12 failed). The `npz` / `wav` paths
in the sidecars are where the render wrote them, not committed files.

To recompute a comparison: fetch the twelve objects into `renders/`, then run

```sh
python3 tools/compare_aw49_reference.py --fixtures-dir reports/SXT-270/renders
```

The comparator hashes each NPZ and refuses, writing nothing, unless it is the
one its sidecar declares. The retained failure control
(`tests/test_sxt028a.py`) offers the historical Temple notes-coverage NPZ to
the fresh sidecar of the same case.

The tool's default `--fixtures-dir` is still the historical
`reports/sxt-028a/fixtures/`. Running it there would grade the old Temple
capture and overwrite that case's record.

## Result: 6/6 PASS, no verdict or check flips

Before = the committed record (lost oracle, model `1901510e…`, pre-#110
`spectral_corr`). After = the new record (fresh capture, model `ae49a453…`,
`fs-log-floor-v2`). Full values: `artifacts/before-after.json`.

| case | `spectral_corr` before | new capture, legacy definition | new capture, adopted (after) | `rms_rel_db` before → after |
|---|---|---|---|---|
| fmod09 notes-coverage | 0.999999999994 | 0.999999999994 | 0.999999999968 | −110.47 → −110.27 |
| fmod09 poly-8 | 0.999999999998 | 0.999999999998 | 0.999999999983 | −111.30 → −111.49 |
| temple notes-coverage | 0.999999999992 | 0.999999999971 | 0.999999999845 | −113.06 → −111.39 |
| temple poly-8 | 0.999999999988 | 0.999999999988 | 0.999999999797 | −113.32 → −113.49 |
| unity notes-coverage | 0.999999998154 | 0.999999997753 | 0.999999996038 | −83.68 → −82.84 |
| unity poly-8 | 0.999999999850 | 0.999999999958 | 0.999999999613 | −99.17 → −102.82 |

Three things changed between before and after: the capture, the model revision
and the metric definition. The middle `spectral_corr` column isolates the
metric (same capture, same model, legacy function). The before → legacy
difference is capture and model revision together and is not separated further.
The AW-49 vibrato seeds are wall-clock, so these captures cannot be repeated
bit for bit.

The `model_frozen_revision` staleness is resolved: all six records carry the
live `ae49a453…`, are listed in the registry's `recorded_in`, and
`tests/test_sxt028a.py` compares each against `frozen_revision()`.

## Regrade ledger

`artifacts/regrade-ledger.{txt,json}`, reproduced by

```sh
python3 tools/regrade_spectral_corr.py --base-rev 48121624 \
    --out-dir reports/SXT-270/artifacts
```

The ledger had no class for a record graded from a new capture, so this change
adds two:

- `RE-CAPTURE-#270`: the six compare records only and a fixed list of measured
  leaves. The new `sidecar_sha256` must be that of the sidecar in `renders/`,
  and each leaf must hold a valid value both before and after, so a removed
  value stays UNEXPLAINED. Budget, check, verdict, `countM_agree` and
  `tail_present` leaves are not in the list.
- `RE-PIN-#270`: the coverage-v1 digests and the AW-49 pin revision that follow
  from the `reports/sxt-028a/EVIDENCE.md` edit. Digests must equal the live
  files; the revision text must retain its predecessor's.

## Not covered here

Item (2) (SXT-028e-sse) landed separately as #564 and was not re-run.

Ledger result, against base `48121624`: 8 regenerated (the six records and two
coverage-v1 files), 0 verdict flips, 0 UNEXPLAINED. Its "carry spectral_corr but
not regenerated" list is every other record this change does not touch; it is
not a statement about them.
