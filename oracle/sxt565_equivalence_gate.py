#!/usr/bin/env python3
"""SXT-565 equivalence gate (issue #565): does the rebuilt DR-0006 / DR-0007
tap oracle reproduce the committed tap evidence?

The gate is defined here, before any rebuilt-oracle render was compared, so
it cannot be tuned afterwards (issue #565, deliverable 4). Two legs:

  aw49    ``compare_aw49_taps`` -- the one committed AW-49 tap case
          (``reports/sxt-028a/fixtures/temple__seq-notes-coverage-v1-aw49-taps.npz``)
          against a fresh render on the rebuilt ``sxt028a-tap`` oracle, array by
          array, with the seed-dependent and seed-independent arrays reported
          SEPARATELY. DR-0006 records that the Galactic ``fpdL/fpdR`` seeds are
          drawn from the wall-clock-seeded ``rand()`` stream and the Temple
          carrier's own dry bus is non-repeatable across instances, so:

          seed-INDEPENDENT (must be bit-identical between the committed and
          the fresh capture, or the gate FAILS with a named difference):
            * ``countM`` over the whole render -- the pure counter schedule
              (starts at 2 in the capture, +1 per sample, wraps at 256);
            * ``countI`` over the common window -- a pure counter whose wrap
              points come from the lagged, seed-free size parameter;
            * ``vibM`` through the first wrap (inclusive) and ``oldfpd``
              before it -- constructor state advanced by the seed-free
              parameter lag; the first-wrap index itself must be equal;
            * ``gal_in`` / ``gal_out`` before the onset block (the settle
              window carries no seeded voice).
          seed-DEPENDENT (a difference is reported as
          ``DIFFERS (seed-dependent class)`` -- never as a match and never as
          a pass; an identity is reported only when the seeds are equal):
            * ``gal_in``, ``gal_out``, ``vibM`` after the first wrap,
              ``oldfpd`` from the first wrap on, ``iirAL``, ``iirBL``,
              ``fbAL``, ``fbAR`` over the common window.
          INVARIANTS that hold for every seed are checked on BOTH captures
          (dtypes, frame consistency, the counter schedule, every wrap lands
          on exactly 0.0, the post-wrap ``oldfpd`` equals
          ``0.4294967295 + fpdL * 6.18e-11`` bit for bit for the capture's own
          recorded seed, the converged vibrato recurrence and its drift against
          the fixture's declared modulation parameter), so the capture-point
          convention is proven identical, not assumed.
          MODEL-CONDITIONED leg: the unchanged frozen model and comparator
          (``tools/compare_aw49_reference.run``) are driven with the FRESH
          taps; the comparator's own verdict must be PASS with ``countM``
          agreement, and the achieved ``rms_rel_db`` must be within 20 dB of
          the same comparator run on the committed capture under the same
          (current) model. A tap that captured the wrong sample of ``vibM``
          or the wrong side of the adapter fails it regardless of seed. The
          committed compare record is never rewritten by this leg.

  chorus  ``compare_chorus_fixtures`` -- the committed SXT-028c fixtures are
          deterministic (3x bit-identical gate), so the gate is bit-exact:
          a fresh render of the six fixtures on the rebuilt ``sxt028c-tap``
          oracle must reproduce the committed wet/dry WAV sha256 values, taps
          on and taps off. Hashes are recomputed from the bytes on disk; a
          sidecar's own claim is never trusted.

Every leg carries its negative controls: a perturbed copy of the evidence
MUST be reported as a mismatch by the same function that reported the real
evidence (``aw49_negative_controls``, ``chorus_negative_controls``).

This module writes only where it is told to; it never regenerates a
committed record. Original to this repository (Apache-2.0).
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from refusal import Refuse  # noqa: E402
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "model", "effects", "aw-49"))

AW49_CASE = ("temple", "seq-notes-coverage-v1")
AW49_COMMITTED_DIR = os.path.join(REPO, "reports", "sxt-028a", "fixtures")
AW49_COMMITTED_COMPARE = os.path.join(REPO, "reports", "sxt-028a", "artifacts",
                                      "compare-temple__seq-notes-coverage-v1.json")
CHORUS_COMMITTED_DIR = os.path.join(REPO, "reports", "SXT-028c", "fixtures")
CHORUS_SLUGS = ("fmcombo", "fmtwang2", "alienappears")
CHORUS_SEQS = ("seq-notes-coverage-v1", "seq-poly-8-v1")

# Array classes of the AW-49 tap capture (DR-0006 section (b)). The class is
# by MECHANISM: a seed-dependent array is one whose values change with the
# wall-clock-seeded Galactic fpdL/fpdR or with the carrier's non-repeatable
# voices; everything else is seed-independent.
SEED_INDEPENDENT = ("countM", "countI")
SEED_DEPENDENT = ("gal_in", "gal_out", "vibM", "oldfpd", "iirAL", "iirBL",
                  "fbAL", "fbAR")
DIAGNOSTIC = ("oldfpd", "countI", "iirAL", "iirBL", "fbAL", "fbAR")
EXPECTED_DTYPES = {
    "gal_in": "float32", "gal_out": "float32", "vibM": "float64",
    "oldfpd": "float64", "countM": "int32", "countI": "int32",
    "iirAL": "float64", "iirBL": "float64", "fbAL": "float64", "fbAR": "float64",
}
TAP_ARRAYS = SEED_INDEPENDENT + SEED_DEPENDENT

# Galactic (libs/airwindows in the engine tree; constants cited by DR-0006 / the model)
GALACTIC_CTOR_VIBM = 3.0
GALACTIC_CTOR_OLDFPD = 429496.7295
GALACTIC_OLDFPD_BASE = 0.4294967295
GALACTIC_OLDFPD_SEED_SCALE = 0.0000000000618
DELAY_M = 256
BLOCK = 32
# A converged, wrap-free window of this many samples, at or after this start
# (the adapter's float32 parameter lag has a 4-sample update and a 0.001
# rate: ~4000 samples to settle; the committed capture is constant there).
RECURRENCE_START = 30000
RECURRENCE_LEN = 2000
# fl(v[n] + fl(o[n]*drift)) vs v[n+1]: two double roundings of values of
# order |vibM| <= 2*pi, i.e. < 1e-14; 1e-12 leaves a factor 100.
RECURRENCE_TOL = 1e-12
# The float32 lag settles within ulp(C) / (2 * 0.001) of its target (the
# increment rounds away below half an ulp of v), i.e. a relative C error of
# at most ulp(C)/(0.002*C) ~ 4e-5 for C in [0.25, 0.5); the drift is C^3, so
# three times that: 1.2e-4. 1.5e-4 is that bound rounded up, not a fit.
DRIFT_REL_TOL = 1.5e-4
# The model-conditioned leg must land within this many dB of the same
# comparator on the committed capture under the same model (both sit at the
# fixed-vs-float quantization floor, ~ -100 dB; 20 dB above is a class
# change, e.g. a one-sample capture-point error).
MODEL_LEG_DB_WINDOW = 20.0


def _shown(path):
    """A path as recorded: repo-relative when inside the repository."""
    path = os.path.abspath(path)
    return os.path.relpath(path, REPO) if path.startswith(REPO + os.sep) else path


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------ bit identity
def bit_identical(x, y):
    """Same dtype, same shape and the same bytes (-0.0 is not 0.0)."""
    if x.dtype != y.dtype or x.shape != y.shape:
        return False
    return bool(np.array_equal(np.ascontiguousarray(x).view(np.uint8),
                               np.ascontiguousarray(y).view(np.uint8)))


def diff_stats(x, y):
    """Residual statistics over the common leading part of two arrays (a
    shape mismatch is itself reported by bit_identical; the statistics then
    cover the part both hold)."""
    shape = tuple(min(a, b) for a, b in zip(x.shape, y.shape))
    x = x[tuple(slice(0, s) for s in shape)]
    y = y[tuple(slice(0, s) for s in shape)]
    xf = x.astype(np.float64)
    yf = y.astype(np.float64)
    d = np.abs(xf - yf)
    return {
        "max_abs_diff": float(d.max()) if d.size else 0.0,
        "rms_committed": float(np.sqrt((xf ** 2).mean())) if xf.size else 0.0,
        "rms_fresh": float(np.sqrt((yf ** 2).mean())) if yf.size else 0.0,
        "rms_diff": float(np.sqrt((d ** 2).mean())) if d.size else 0.0,
        "mismatched_elements": int(np.count_nonzero(d)),
        "elements": int(d.size),
    }


def common_prefix(x, y):
    return x[: min(len(x), len(y))], y[: min(len(x), len(y))]


# ---------------------------------------------------------------- invariants
def countM_schedule(n):
    """Captured counter schedule: post-increment from 1, so 2, 3, ... wraps to 0."""
    return (np.arange(n, dtype=np.int64) + 2) % (DELAY_M + 1)


def wrap_indices(vibM):
    """Indices where the vibrato phase wrapped to 0 (the phase only decreases there)."""
    return (np.nonzero(vibM[1:] < vibM[:-1])[0] + 1) if len(vibM) > 1 else np.zeros(0, int)


def recurrence_window(vibM, wraps):
    """A wrap-free [w0, w0 + RECURRENCE_LEN] window at or after RECURRENCE_START."""
    w0 = RECURRENCE_START
    while w0 + RECURRENCE_LEN < len(vibM) and \
            any(w0 < int(w) <= w0 + RECURRENCE_LEN for w in wraps):
        w0 += 1
    return w0, min(w0 + RECURRENCE_LEN, len(vibM) - 1)


def nominal_drift(c_modulation_f):
    """pow(C,3)*0.001 for the fixture's declared float32 modulation parameter."""
    return float(np.float32(c_modulation_f)) ** 3 * 0.001


def capture_invariants(npz, fpdL, c_modulation_f):
    """Checks that hold for EVERY seed; they pin what was captured, not the values."""
    checks, detail = {}, {}
    for name in TAP_ARRAYS:
        checks[f"present:{name}"] = name in npz.files
    if not all(checks.values()):
        return {"checks": checks, "detail": detail}
    for name in TAP_ARRAYS:
        checks[f"dtype:{name}"] = str(npz[name].dtype) == EXPECTED_DTYPES[name]
    vibM, oldfpd = npz["vibM"], npz["oldfpd"]
    n = len(vibM)
    blocks = npz["gal_in"].shape[0]
    checks["frames_consistent"] = bool(
        len(npz["countM"]) == n
        and npz["gal_in"].shape == (blocks, BLOCK, 2)
        and npz["gal_out"].shape == npz["gal_in"].shape
        and n == blocks * BLOCK)
    diag = min(len(npz[k]) for k in DIAGNOSTIC)
    checks["diagnostic_window_consistent"] = bool(
        all(len(npz[k]) == diag for k in DIAGNOSTIC)
        and 0 < diag <= n and diag % BLOCK == 0)
    detail["frames"] = int(n)
    detail["blocks"] = int(blocks)
    detail["diagnostic_frames"] = int(diag)
    for name in ("vibM", "oldfpd", "iirAL", "iirBL", "fbAL", "fbAR", "gal_in", "gal_out"):
        checks[f"finite:{name}"] = bool(np.all(np.isfinite(npz[name])))
    checks["countM_is_counter_schedule"] = bool(
        np.array_equal(npz["countM"], countM_schedule(n).astype(npz["countM"].dtype)))
    checks["ctor_state_first_sample"] = bool(
        vibM[0] == GALACTIC_CTOR_VIBM and oldfpd[0] == GALACTIC_CTOR_OLDFPD)
    wraps = wrap_indices(vibM)
    detail["wrap_indices"] = [int(w) for w in wraps]
    first = int(wraps[0]) if len(wraps) else None
    detail["first_wrap_index"] = first
    checks["first_wrap_present"] = first is not None
    checks["wraps_land_on_exactly_zero"] = bool(len(wraps) >= 1 and np.all(vibM[wraps] == 0.0))
    # oldfpd: the committed capture keeps only the first 1024 blocks of the
    # diagnostic arrays, so a wrap beyond that window is not evaluable there.
    seed_value = GALACTIC_OLDFPD_BASE + int(fpdL) * GALACTIC_OLDFPD_SEED_SCALE
    detail["expected_post_wrap_oldfpd"] = seed_value
    checks["pre_wrap_oldfpd_is_ctor_value"] = (
        bool(np.all(oldfpd[:first] == GALACTIC_CTOR_OLDFPD)) if first is not None else False)
    if first is None or first >= diag:
        checks["post_wrap_oldfpd_from_seed"] = None   # NOT_EVALUABLE in this window
    else:
        end = int(wraps[1]) if len(wraps) > 1 else diag
        end = min(end, diag)
        checks["post_wrap_oldfpd_from_seed"] = bool(
            np.all(oldfpd[first:end] == seed_value))
    w0, w1 = recurrence_window(vibM, wraps)
    evaluable = w1 - w0 == RECURRENCE_LEN and w1 < diag
    if not evaluable:
        checks["vibrato_recurrence_single_drift"] = None
        checks["drift_within_patch_bound"] = None
        detail["recurrence_window_samples"] = [w0, w1]
    else:
        step = vibM[w0 + 1:w1 + 1] - vibM[w0:w1]
        o = oldfpd[w0:w1]
        drift = float(np.median(step / o))
        resid = float(np.abs(step - o * drift).max())
        nom = nominal_drift(c_modulation_f)
        rel = abs(drift - nom) / nom
        detail["recurrence_window_samples"] = [w0, w1]
        detail["drift_est"] = drift
        detail["recurrence_max_residual"] = resid
        detail["drift_nominal"] = nom
        detail["drift_rel_to_patch"] = rel
        checks["vibrato_recurrence_single_drift"] = bool(resid < RECURRENCE_TOL)
        checks["drift_within_patch_bound"] = bool(rel < DRIFT_REL_TOL)
    return {"checks": checks, "detail": detail}


def _invariant_summary(inv):
    vals = [v for v in inv["checks"].values() if v is not None]
    return {
        "pass": bool(vals) and all(vals),
        "failed": sorted(k for k, v in inv["checks"].items() if v is False),
        "not_evaluable": sorted(k for k, v in inv["checks"].items() if v is None),
    }


# ------------------------------------------------------------- aw49 compare
def compare_aw49_taps(committed_npz, fresh_npz, committed_fpdL, fresh_fpdL,
                      c_modulation_f, onset_blocks):
    """Per-array comparison, seed classes reported separately. Pure function.

    ``onset_blocks`` is the fixture's settle block count (the first block that
    can carry a seeded voice); blocks before it are compared as seed-free.
    """
    a = np.load(committed_npz)
    b = np.load(fresh_npz)
    res = {
        "schema_version": 2,
        "leg": "aw49",
        "case": f"{AW49_CASE[0]}__{AW49_CASE[1]}",
        "seed_classes": {"seed_independent": list(SEED_INDEPENDENT),
                         "seed_dependent": list(SEED_DEPENDENT),
                         "why": "DR-0006: Galactic fpdL/fpdR come from the "
                                "srand(time(nullptr)) stream and the Temple "
                                "carrier's voices are themselves "
                                "non-repeatable across instances; countM and "
                                "countI are pure counters, and the vibrato "
                                "before its first wrap runs on constructor "
                                "state and the seed-free parameter lag"},
        "fpd_seeds": {"committed_fpdL": int(committed_fpdL),
                      "fresh_fpdL": int(fresh_fpdL),
                      "identical": int(committed_fpdL) == int(fresh_fpdL)},
        "capture_invariants": {"committed": capture_invariants(a, committed_fpdL, c_modulation_f),
                               "fresh": capture_invariants(b, fresh_fpdL, c_modulation_f)},
        "arrays": {},
    }
    for side in ("committed", "fresh"):
        res["capture_invariants"][side]["summary"] = _invariant_summary(
            res["capture_invariants"][side])
    # ---- every array, over the window both captures hold
    for name in TAP_ARRAYS:
        row = {"seed_class": ("seed_independent" if name in SEED_INDEPENDENT
                              else "seed_dependent")}
        res["arrays"][name] = row
        if name not in a.files or name not in b.files:
            row.update(identity="MISSING", bit_identical=False)
            continue
        x, y = a[name], b[name]
        row["committed_dtype"], row["fresh_dtype"] = str(x.dtype), str(y.dtype)
        row["committed_shape"], row["fresh_shape"] = list(x.shape), list(y.shape)
        if name in DIAGNOSTIC:
            cx, cy = common_prefix(x, y)
            row["window"] = (f"first {len(cx)} samples (the committed capture keeps "
                             f"{len(x)} diagnostic samples; the fresh capture keeps {len(y)})")
        else:
            cx, cy = x, y
            row["window"] = "whole array"
        same = bit_identical(cx, cy)
        row["compared_shape"] = list(cx.shape)
        row["bit_identical"] = same
        row.update(diff_stats(cx, cy))
        if row["seed_class"] == "seed_independent":
            row["identity"] = "IDENTICAL" if same else "DIFFERS"
        else:
            row["identity"] = ("IDENTICAL" if same else "DIFFERS (seed-dependent class)")
    # ---- seed-independent legs that are only equal by convention
    if all(n in a.files and n in b.files for n in TAP_ARRAYS):
        va, vb = a["vibM"], b["vibM"]
        wa, wb = wrap_indices(va), wrap_indices(vb)
        fa = int(wa[0]) if len(wa) else None
        fb = int(wb[0]) if len(wb) else None
        legs = {
            "countM_whole_render": bit_identical(a["countM"], b["countM"]),
            "countI_common_window": bit_identical(*common_prefix(a["countI"], b["countI"])),
            "first_wrap_index_equal": fa is not None and fa == fb,
            "vibM_through_first_wrap": (
                fa is not None and fa == fb and bit_identical(va[:fa + 1], vb[:fa + 1])),
            "oldfpd_before_first_wrap": (
                fa is not None and fa == fb and bit_identical(a["oldfpd"][:fa], b["oldfpd"][:fa])),
            "gal_in_before_onset": bit_identical(a["gal_in"][:onset_blocks], b["gal_in"][:onset_blocks]),
            "gal_out_before_onset": bit_identical(a["gal_out"][:onset_blocks], b["gal_out"][:onset_blocks]),
        }
        detail = {"committed_first_wrap_index": fa, "fresh_first_wrap_index": fb,
                  "onset_block": int(onset_blocks),
                  "gal_in_before_onset_max_abs": [float(np.abs(a["gal_in"][:onset_blocks]).max()),
                                                  float(np.abs(b["gal_in"][:onset_blocks]).max())]}
    else:
        legs, detail = {}, {}
    inv_c = res["capture_invariants"]["committed"]["summary"]["pass"]
    inv_f = res["capture_invariants"]["fresh"]["summary"]["pass"]
    si_arrays = [res["arrays"][k]["bit_identical"] for k in SEED_INDEPENDENT]
    si_ok = bool(all(legs.values()) and all(si_arrays))
    sd_rows = {k: res["arrays"][k] for k in SEED_DEPENDENT}
    sd_same = [r["bit_identical"] for r in sd_rows.values()]
    res["seed_independent_legs"] = legs
    res["seed_independent_detail"] = detail
    res["summary"] = {
        "seed_independent_legs_all_identical": si_ok,
        "seed_independent_arrays_identical": f"{sum(si_arrays)}/{len(si_arrays)}",
        "capture_invariants_hold": {"committed": bool(inv_c), "fresh": bool(inv_f)},
        "seed_dependent_bit_identical": f"{sum(sd_same)}/{len(sd_same)}",
        "seeds_identical": int(committed_fpdL) == int(fresh_fpdL),
    }
    res["seed_dependent_comparison"] = (
        "IDENTICAL (the two captures share their seeds)" if all(sd_same) else
        "DIFFERS (seed-dependent class) -- a named difference; not a match, not a pass")
    # Six-status vocabulary (CLAUDE.md): the seed-independent leg and the
    # bit-for-bit question are verdicts; the seed-dependent class is reported
    # as a measurement above, never folded into a pass.
    res["verdict"] = {
        "seed_independent": "PASS" if (si_ok and inv_c and inv_f) else "FAIL",
        "capture_invariants": "PASS" if (inv_c and inv_f) else "FAIL",
    }
    if not (si_ok and inv_c and inv_f):
        res["verdict"]["bit_for_bit"] = ("FAIL (named difference: a seed-INDEPENDENT array, leg or "
                                         "capture invariant differs; not explainable by the wall-clock seed)")
        res["named_difference"] = {
            "class": "seed-independent",
            "legs_failed": sorted(k for k, v in legs.items() if not v),
            "arrays_differing": sorted(k for k in SEED_INDEPENDENT if not res["arrays"][k]["bit_identical"]),
            "invariants_failed": {
                s: res["capture_invariants"][s]["summary"]["failed"] for s in ("committed", "fresh")},
        }
    elif all(sd_same):
        res["verdict"]["bit_for_bit"] = "PASS (bit for bit over every array)"
        res["named_difference"] = None
    else:
        res["verdict"]["bit_for_bit"] = ("FAIL (named difference: seed-dependent class only -- wall-clock "
                                         "seeding; every seed-independent leg is bit-identical)")
        res["named_difference"] = {"class": "seed-dependent",
                                   "arrays_differing": sorted(k for k, r in sd_rows.items() if not r["bit_identical"])}
    res["difference_confined_to_seed_dependent_class"] = bool(si_ok and inv_c and inv_f and not all(sd_same))
    return res


def committed_fpdL_of(committed_dir=AW49_COMMITTED_DIR):
    sidecar = os.path.join(committed_dir, f"{AW49_CASE[0]}__{AW49_CASE[1]}.json")
    return json.load(open(sidecar))["taps"]["fpd_records"][0][0]


def committed_c_modulation_of(slug=AW49_CASE[0]):
    fxin = json.load(open(os.path.join(REPO, "model", "effects", "fx_inputs", f"aw-49-{slug}.json")))
    return next(e for e in fxin["chain"] if e["type"] == 14 and e["aw"] == 49)["galactic"]["C_modulation_f"]


# ------------------------------------------------------- model-conditioned
def truncated_copy(fixtures_dir, slug, seq_id, max_blocks, mutate=None):
    """A scratch copy of one fixture truncated to its first ``max_blocks``
    blocks (per-sample arrays and diagnostic windows to ``max_blocks * 32``
    samples), optionally perturbed by ``mutate(arrays)``. Returns its dir."""
    tmp = tempfile.mkdtemp(prefix="sxt565-model-leg-")
    try:
        npz = np.load(os.path.join(fixtures_dir, f"{slug}__{seq_id}-aw49-taps.npz"))
        n_blocks = npz["gal_in"].shape[0]
        cut = {}
        for k in npz.files:
            if k == "__trimmed__":
                continue
            arr = npz[k]
            if (arr.ndim == 1 and arr.shape[0] == n_blocks * BLOCK) or k in DIAGNOSTIC:
                cut[k] = arr[: max_blocks * BLOCK].copy()
            else:
                cut[k] = arr[:max_blocks].copy()
        if mutate:
            mutate(cut)
        np.savez_compressed(os.path.join(tmp, f"{slug}__{seq_id}-aw49-taps.npz"), **cut)
        shutil.copyfile(os.path.join(fixtures_dir, f"{slug}__{seq_id}.json"),
                        os.path.join(tmp, f"{slug}__{seq_id}.json"))
        return tmp
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def model_leg(fixtures_dir, out_json, slug=AW49_CASE[0], seq_id=AW49_CASE[1],
              max_blocks=None, work_dir=None):
    """Drive the unchanged frozen model with the taps of ``fixtures_dir``.

    Wraps tools/compare_aw49_reference.run; with ``max_blocks`` a truncated
    copy (npz + sidecar) is compared instead of the full render (used by the
    fast negative controls). Writes only ``out_json``.
    """
    import compare_aw49_reference as car

    onset = int(float(json.load(open(os.path.join(fixtures_dir, f"{slug}__{seq_id}.json")))
                      ["render"]["settle_s"]) * 48000) // 32
    tmp = truncated_copy(fixtures_dir, slug, seq_id, max_blocks) if max_blocks else None
    try:
        res = car.run(slug, seq_id, tmp or fixtures_dir, out_json, onset_block=onset)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    return {
        "verdict": res["verdict"],
        "achieved": res["achieved"],
        "state_diagnostics": res["state_diagnostics"],
        "blocks_compared": res["blocks_compared"],
        "model_frozen_revision": res["model_frozen_revision"],
        "max_blocks": max_blocks,
        "record": os.path.relpath(out_json, REPO),
    }


def model_leg_verdict(fresh_leg, committed_rerun_leg, committed_record_path=AW49_COMMITTED_COMPARE):
    """PASS iff the fresh comparator verdict is PASS with countM agreement and
    its rms_rel_db is within MODEL_LEG_DB_WINDOW of the SAME comparator on the
    committed capture under the SAME model."""
    committed_record = json.load(open(committed_record_path))
    ok = (fresh_leg["verdict"].startswith("PASS")
          and fresh_leg["state_diagnostics"]["countM_agree"])
    fresh_rms = fresh_leg["achieved"]["rms_rel_db"]
    ref_rms = committed_rerun_leg["achieved"]["rms_rel_db"]
    same_model = fresh_leg["model_frozen_revision"] == committed_rerun_leg["model_frozen_revision"]
    return {
        "pass": bool(ok and same_model and fresh_rms <= ref_rms + MODEL_LEG_DB_WINDOW
                     and fresh_rms >= ref_rms - MODEL_LEG_DB_WINDOW),
        "fresh_rms_rel_db": fresh_rms,
        "committed_capture_same_model_rms_rel_db": ref_rms,
        "committed_record_rms_rel_db": committed_record["achieved"]["rms_rel_db"],
        "committed_record_model_frozen_revision": committed_record["model_frozen_revision"],
        "committed_record": os.path.relpath(committed_record_path, REPO),
        "rule": f"fresh verdict PASS with countM_agree, same model frozen revision as the "
                f"committed-capture run, and |fresh - committed-capture| rms_rel_db <= "
                f"{MODEL_LEG_DB_WINDOW} dB; the committed compare record is stale against "
                f"the live frozen model per #270 and is a reference only, never rewritten",
    }


# -------------------------------------------------------------- chorus leg
def _bus_rows(committed_sidecar, fresh_dir, slug, seq_id):
    fresh_sidecar = json.load(open(os.path.join(fresh_dir, f"{slug}__{seq_id}.json")))
    rows = {}
    for bus in ("wet", "dry"):
        wav = os.path.join(fresh_dir, f"{slug}__{seq_id}-{bus}.f32.wav")
        on_disk = sha256_file(wav) if os.path.exists(wav) else None
        rows[bus] = {
            "committed_sha256": committed_sidecar[bus]["sha256"],
            "fresh_sidecar_sha256": fresh_sidecar[bus]["sha256"],
            "fresh_on_disk_sha256": on_disk,
            "sidecar_matches_committed": fresh_sidecar[bus]["sha256"] == committed_sidecar[bus]["sha256"],
            "bytes_match_committed": on_disk == committed_sidecar[bus]["sha256"],
        }
    return rows, fresh_sidecar


def compare_chorus_fixtures(fresh_dir, taps_off_dir=None,
                             committed_dir=CHORUS_COMMITTED_DIR):
    """Bit-exact leg: fresh chorus renders must reproduce the committed WAV hashes."""
    res = {"schema_version": 2, "leg": "chorus", "fixtures": {}}
    all_ok = True
    for slug in CHORUS_SLUGS:
        for seq_id in CHORUS_SEQS:
            committed = json.load(open(os.path.join(committed_dir, f"{slug}__{seq_id}.json")))
            row = {}
            on_rows, on_sidecar = _bus_rows(committed, fresh_dir, slug, seq_id)
            row["taps_on"] = on_rows
            row["engine_version_string"] = on_sidecar["engine"]["engine_version_string"]
            row["determinism_gate_fresh"] = bool(on_sidecar["determinism_gate"]["bit_identical"])
            ok = all(v["bytes_match_committed"] for v in on_rows.values()) and row["determinism_gate_fresh"]
            if taps_off_dir:
                off_rows, _ = _bus_rows(committed, taps_off_dir, slug, seq_id)
                row["taps_off"] = off_rows
                ok = ok and all(v["bytes_match_committed"] for v in off_rows.values())
            row["match"] = bool(ok)
            all_ok = all_ok and ok
            res["fixtures"][f"{slug}__{seq_id}"] = row
    res["verdict"] = "PASS" if all_ok else "FAIL"
    res["matched"] = f"{sum(1 for r in res['fixtures'].values() if r['match'])}/{len(res['fixtures'])}"
    res["mismatched"] = sorted(k for k, r in res["fixtures"].items() if not r["match"])
    return res


# ------------------------------------------------------- negative controls
def _perturbed(base_arrays, work_root, **changes):
    arrays = {k: v.copy() for k, v in base_arrays.items()}
    arrays.update(changes)
    tmp = tempfile.mkdtemp(prefix="sxt565-nc-", dir=work_root)
    p = os.path.join(tmp, "perturbed.npz")
    np.savez(p, **arrays)
    return p, tmp


def aw49_negative_controls(committed_npz, fresh_npz, fresh_fpdL, c_modulation_f,
                           fixtures_dir=None, work_root=None, onset_blocks=375):
    """Each perturbed copy of the fresh evidence MUST be flagged by the pure
    comparison; with ``fixtures_dir`` the model-conditioned leg is probed too."""
    controls = []
    committed_fpdL = committed_fpdL_of()
    base = np.load(fresh_npz)
    arrays = {k: base[k].copy() for k in base.files}

    def run_with(arrays_, fpdL):
        p, tmp = _perturbed(arrays_, work_root)
        try:
            return compare_aw49_taps(committed_npz, p, committed_fpdL, fpdL,
                                     c_modulation_f, onset_blocks)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def add(cid, targets, expected, detected, **extra):
        controls.append({"id": cid, "targets": targets, "expected": expected,
                         "detected": bool(detected), **extra})

    # NC-1 seed-independent counter perturbed at one sample
    a1 = {k: v.copy() for k, v in arrays.items()}
    a1["countM"][1000] += 1
    r = run_with(a1, fresh_fpdL)
    add("NC-1-countM-perturbed", "seed-independent bit identity (countM)",
        "countM DIFFERS, the seed-independent verdict FAIL, the counter-schedule invariant fails",
        r["arrays"]["countM"]["identity"] == "DIFFERS"
        and r["verdict"]["seed_independent"] == "FAIL"
        and r["capture_invariants"]["fresh"]["checks"]["countM_is_counter_schedule"] is False)
    # NC-2 vibrato phase one sample late (np.roll)
    a2 = {k: v.copy() for k, v in arrays.items()}
    a2["vibM"] = np.roll(a2["vibM"], 1)
    r = run_with(a2, fresh_fpdL)
    add("NC-2-vibM-shifted-late-one-sample", "capture-point convention (vibrato prefix / ctor state)",
        "the vibrato prefix leg and the ctor-state invariant fail",
        not r["seed_independent_legs"]["vibM_through_first_wrap"]
        and r["capture_invariants"]["fresh"]["checks"]["ctor_state_first_sample"] is False)
    # NC-3 vibrato phase one sample early (the value before the update was dumped)
    a3 = {k: v.copy() for k, v in arrays.items()}
    a3["vibM"] = np.concatenate([a3["vibM"][1:], a3["vibM"][-1:]])
    r = run_with(a3, fresh_fpdL)
    add("NC-3-vibM-shifted-early-one-sample", "capture-point convention (the dump placed before the phase update)",
        "the first-wrap index differs, the prefix leg fails and the post-wrap oldfpd relation breaks",
        not r["seed_independent_legs"]["first_wrap_index_equal"]
        and not r["seed_independent_legs"]["vibM_through_first_wrap"]
        and r["capture_invariants"]["fresh"]["checks"]["post_wrap_oldfpd_from_seed"] is False)
    # NC-4 post-wrap oldfpd tampered (seed relation broken)
    a4 = {k: v.copy() for k, v in arrays.items()}
    a4["oldfpd"][100] *= (1.0 + 1e-9)
    r = run_with(a4, fresh_fpdL)
    add("NC-4-post-wrap-oldfpd-tampered", "seed-derived oldfpd invariant",
        "the fresh-capture post-wrap oldfpd check fails",
        r["capture_invariants"]["fresh"]["checks"]["post_wrap_oldfpd_from_seed"] is False)
    # NC-5 wrong seed recorded for the capture
    r = run_with(arrays, fresh_fpdL + 1)
    add("NC-5-wrong-seed-recorded", "seed-derived oldfpd invariant",
        "the fresh-capture post-wrap oldfpd check fails",
        r["capture_invariants"]["fresh"]["checks"]["post_wrap_oldfpd_from_seed"] is False)
    # NC-6 the second counter perturbed
    a6 = {k: v.copy() for k, v in arrays.items()}
    a6["countI"][5000] += 1
    r = run_with(a6, fresh_fpdL)
    add("NC-6-countI-perturbed", "seed-independent bit identity (countI window)",
        "countI DIFFERS and the seed-independent verdict FAIL",
        r["arrays"]["countI"]["identity"] == "DIFFERS" and r["verdict"]["seed_independent"] == "FAIL")
    # NC-7 seeded audio leaking into the settle window
    a7 = {k: v.copy() for k, v in arrays.items()}
    a7["gal_in"][onset_blocks - 1, 0, 0] = 1.0
    r = run_with(a7, fresh_fpdL)
    add("NC-7-signal-before-onset", "seed-free settle window",
        "the pre-onset gal_in leg fails and the seed-independent verdict FAIL",
        not r["seed_independent_legs"]["gal_in_before_onset"] and r["verdict"]["seed_independent"] == "FAIL")
    # NC-8 a truncation of the fresh capture
    a8 = {k: v[: len(v) // 2].copy() for k, v in arrays.items()}
    r = run_with(a8, fresh_fpdL)
    add("NC-8-fresh-capture-truncated", "whole-array identity (countM) and frame consistency",
        "countM DIFFERS (shape) and the fresh frames-consistent / window invariants fail",
        r["arrays"]["countM"]["identity"] == "DIFFERS"
        and (r["capture_invariants"]["fresh"]["checks"]["frames_consistent"] is False
             or r["capture_invariants"]["fresh"]["checks"]["diagnostic_window_consistent"] is False))
    # model-conditioned leg: the comparator must reject perturbed fresh taps
    if fixtures_dir:
        scratch = work_root or tempfile.mkdtemp(prefix="sxt565-nc-model-")
        clean_out = os.path.join(scratch, "sxt565-nc-model-clean-compare.json")
        clean = model_leg(fixtures_dir, clean_out, max_blocks=1024, work_dir=work_root)
        controls.append({
            "id": "NC-M0-clean-model-leg-baseline", "targets": "model-conditioned leg (positive control)",
            "expected": "the unchanged comparator PASSes the unperturbed truncated fresh taps",
            "detected": bool(clean["verdict"].startswith("PASS")),
            "detail": {"verdict": clean["verdict"], "rms_rel_db": clean["achieved"]["rms_rel_db"],
                       "max_abs": clean["achieved"]["max_abs_diff"], "max_blocks": 1024},
        })
        for cid, mutate, why, rule in (
            ("NC-M1-gal-out-perturbed",
             lambda s: s.__setitem__("gal_out", s["gal_out"] + np.float32(0.01)),
             "the unchanged comparator FAILs the perturbed engine output",
             "budget"),
            ("NC-M2-vibm-one-sample-early",
             lambda s: s.__setitem__("vibM", np.concatenate([s["vibM"][1:], s["vibM"][-1:]])),
             "the unchanged comparator's residual is at least MODEL_LEG_DB_WINDOW dB worse "
             "than the clean leg (a one-sample capture-point error is resolved)",
             "window"),
        ):
            tmp = tempfile.mkdtemp(prefix="sxt565-nc-model-", dir=work_root)
            try:
                src = truncated_copy(fixtures_dir, AW49_CASE[0], AW49_CASE[1], 1024, mutate=mutate)
                try:
                    leg = model_leg(src, os.path.join(tmp, "compare.json"), work_dir=work_root)
                finally:
                    shutil.rmtree(src, ignore_errors=True)
                if rule == "budget":
                    detected = not leg["verdict"].startswith("PASS")
                else:
                    detected = leg["achieved"]["rms_rel_db"] >= clean["achieved"]["rms_rel_db"] + MODEL_LEG_DB_WINDOW
                controls.append({"id": cid, "targets": "model-conditioned leg", "expected": why,
                                 "detected": bool(detected),
                                 "detail": {"verdict": leg["verdict"], "rms_rel_db": leg["achieved"]["rms_rel_db"],
                                            "max_abs": leg["achieved"]["max_abs_diff"],
                                            "clean_rms_rel_db": clean["achieved"]["rms_rel_db"]}})
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    return controls


def chorus_negative_controls(fresh_dir, work_root=None):
    """A wrong-hash fixture and a sidecar that lies MUST be flagged."""
    controls = []
    slug, seq_id = CHORUS_SLUGS[0], CHORUS_SEQS[0]
    committed = json.load(open(os.path.join(CHORUS_COMMITTED_DIR, f"{slug}__{seq_id}.json")))
    tmp = tempfile.mkdtemp(prefix="sxt565-nc-chorus-", dir=work_root)
    try:
        # NC-C1: one bit flipped in the wet WAV bytes, sidecar untouched
        rows_dir = os.path.join(tmp, "c1")
        os.makedirs(rows_dir)
        for bus in ("wet", "dry"):
            shutil.copyfile(os.path.join(fresh_dir, f"{slug}__{seq_id}-{bus}.f32.wav"),
                            os.path.join(rows_dir, f"{slug}__{seq_id}-{bus}.f32.wav"))
        shutil.copyfile(os.path.join(fresh_dir, f"{slug}__{seq_id}.json"),
                        os.path.join(rows_dir, f"{slug}__{seq_id}.json"))
        p = os.path.join(rows_dir, f"{slug}__{seq_id}-wet.f32.wav")
        raw = bytearray(open(p, "rb").read())
        raw[-1] ^= 0x01
        open(p, "wb").write(raw)
        rows, _ = _bus_rows(committed, rows_dir, slug, seq_id)
        controls.append({
            "id": "NC-C1-wet-wav-one-bit-flipped",
            "expected": "wet bytes no longer match the committed sha256 although the sidecar still claims it",
            "detected": bool(rows["wet"]["sidecar_matches_committed"] and not rows["wet"]["bytes_match_committed"]),
        })
        # NC-C2: a sidecar that claims a different (wrong) hash with the right bytes
        rows_dir = os.path.join(tmp, "c2")
        os.makedirs(rows_dir)
        for bus in ("wet", "dry"):
            shutil.copyfile(os.path.join(fresh_dir, f"{slug}__{seq_id}-{bus}.f32.wav"),
                            os.path.join(rows_dir, f"{slug}__{seq_id}-{bus}.f32.wav"))
        sc = json.load(open(os.path.join(fresh_dir, f"{slug}__{seq_id}.json")))
        sc["wet"]["sha256"] = "0" * 64
        json.dump(sc, open(os.path.join(rows_dir, f"{slug}__{seq_id}.json"), "w"))
        rows, _ = _bus_rows(committed, rows_dir, slug, seq_id)
        controls.append({
            "id": "NC-C2-sidecar-wrong-hash-right-bytes",
            "expected": "the sidecar claim disagrees with the committed hash and is reported so (bytes still match)",
            "detected": bool(not rows["wet"]["sidecar_matches_committed"] and rows["wet"]["bytes_match_committed"]),
        })
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return controls


# ------------------------------------------------- cross-build probe (DSP neutrality)
def cmd_probe(args):
    """Render the deterministic injected-AW49 probe (the DR-0006 neutrality
    carrier: drift forced to 0, Modulation 0 -> frozen vibrato) on whatever
    build ORACLE_SURGE_DIR / ORACLE_BUILD_DIR_REL select, taps on or off, and
    print the buffer sha256. Run once per build in its own process (pybind11
    allows one module registration per process); the caller compares.
    """
    sys.path.insert(0, os.path.join(REPO, "oracle"))
    sys.path.insert(0, os.path.join(REPO, "fixtures"))
    import oracle_common as oc
    import render_aw49_reference as raw
    import render_fixture as rf
    surgepy = raw.import_surgepy_from(raw.TAP_LIB)
    oc.apply_engine_env()
    os.environ.pop("SXT028A_TAP_DIR", None)
    if args.tap_dir:
        os.makedirs(args.tap_dir, exist_ok=True)
        os.environ["SXT028A_TAP_DIR"] = os.path.abspath(args.tap_dir)
    seq, _, _ = rf.load_sequence(args.seq)
    buf = raw.probe_render(surgepy, None, seq, None)
    out = {
        "engine_version_string": surgepy.getVersion(),
        "surgepy_module": os.path.basename(getattr(surgepy, "__file__", "") or ""),
        "taps": "on" if args.tap_dir else "off",
        "seq": args.seq,
        "buffer_sha256": hashlib.sha256(np.ascontiguousarray(buf).tobytes()).hexdigest(),
        "frames": int(buf.shape[1]) if buf.ndim == 2 else int(buf.size // 2),
    }
    print(json.dumps(out, sort_keys=True))
    return 0


# --------------------------------------------------------------------- CLI
def _tap_stream_rows(tap_dir):
    rows = {}
    if tap_dir and os.path.isdir(tap_dir):
        for fn in sorted(os.listdir(tap_dir)):
            p = os.path.join(tap_dir, fn)
            if os.path.isfile(p):
                rows[fn] = {"bytes": os.path.getsize(p), "sha256": sha256_file(p)}
    return rows


def _sidecar_meta_equal(committed_sidecar, fresh_sidecar):
    """Render-structure facts that must agree for the two captures to be comparable."""
    rows = {}
    for key in ("blocks", "settle_blocks", "tapped_blocks", "frames", "tail_s", "settle_s"):
        rows[f"render.{key}"] = [committed_sidecar["render"][key], fresh_sidecar["render"][key],
                                 committed_sidecar["render"][key] == fresh_sidecar["render"][key]]
    for key in ("path", "census_blob_sha1", "aw49_slot"):
        rows[f"preset.{key}"] = [committed_sidecar["preset"][key], fresh_sidecar["preset"][key],
                                 committed_sidecar["preset"][key] == fresh_sidecar["preset"][key]]
    rows["sequence.id"] = [committed_sidecar["sequence"]["id"], fresh_sidecar["sequence"]["id"],
                           committed_sidecar["sequence"]["id"] == fresh_sidecar["sequence"]["id"]]
    rows["taps.aw_slot_record_counts"] = [committed_sidecar["taps"]["aw_slot_record_counts"],
                                          fresh_sidecar["taps"]["aw_slot_record_counts"],
                                          committed_sidecar["taps"]["aw_slot_record_counts"] == fresh_sidecar["taps"]["aw_slot_record_counts"]]
    rows["taps.fpd_record_count"] = [len(committed_sidecar["taps"]["fpd_records"]),
                                     len(fresh_sidecar["taps"]["fpd_records"]),
                                     len(committed_sidecar["taps"]["fpd_records"]) == len(fresh_sidecar["taps"]["fpd_records"])]
    rows["tap_build"] = [committed_sidecar.get("tap_build"), fresh_sidecar.get("tap_build"),
                         committed_sidecar.get("tap_build") == fresh_sidecar.get("tap_build")]
    rows["all_equal"] = all(v[2] for k, v in rows.items() if k != "all_equal")
    return rows


def cmd_aw49(args):
    fresh_dir = os.path.abspath(args.fresh_dir)
    stem = f"{AW49_CASE[0]}__{AW49_CASE[1]}"
    committed_npz = os.path.join(AW49_COMMITTED_DIR, f"{stem}-aw49-taps.npz")
    committed_sidecar_path = os.path.join(AW49_COMMITTED_DIR, f"{stem}.json")
    fresh_npz = os.path.join(fresh_dir, f"{stem}-aw49-taps.npz")
    fresh_sidecar_path = os.path.join(fresh_dir, f"{stem}.json")
    committed_sidecar = json.load(open(committed_sidecar_path))
    fresh_sidecar = json.load(open(fresh_sidecar_path))
    c_fpdL = committed_sidecar["taps"]["fpd_records"][0][0]
    f_fpds = fresh_sidecar["taps"]["fpd_records"]
    if len(f_fpds) != 1:
        raise Refuse(f"fresh render has {len(f_fpds)} fpd records, expected 1 (committed has 1)")
    f_fpdL = f_fpds[0][0]
    c_mod = committed_c_modulation_of()
    onset_blocks = int(committed_sidecar["render"]["settle_blocks"])
    res = compare_aw49_taps(committed_npz, fresh_npz, c_fpdL, f_fpdL, c_mod, onset_blocks)
    res["gate_definition"] = {
        "file": os.path.relpath(os.path.abspath(__file__), REPO),
        "sha256": sha256_file(os.path.abspath(__file__)),
        "seed_independent_arrays": list(SEED_INDEPENDENT),
        "seed_dependent_arrays": list(SEED_DEPENDENT),
        "recurrence_tol": RECURRENCE_TOL, "drift_rel_tol": DRIFT_REL_TOL,
        "model_leg_db_window": MODEL_LEG_DB_WINDOW,
        "recurrence_window": [RECURRENCE_START, RECURRENCE_START + RECURRENCE_LEN],
    }
    res["inputs"] = {
        "committed_npz": os.path.relpath(committed_npz, REPO),
        "committed_npz_sha256": sha256_file(committed_npz),
        "committed_npz_sha256_matches_sidecar": sha256_file(committed_npz) == committed_sidecar["taps"]["npz_sha256"],
        "fresh_npz": _shown(fresh_npz),
        "fresh_npz_sha256": sha256_file(fresh_npz),
        "fresh_sidecar_sha256": sha256_file(fresh_sidecar_path),
        "committed_sidecar_sha256": sha256_file(committed_sidecar_path),
    }
    res["sidecar_meta"] = _sidecar_meta_equal(committed_sidecar, fresh_sidecar)
    res["fresh_render"] = {
        "engine": fresh_sidecar["engine"],
        "tap_build": fresh_sidecar.get("tap_build"),
        "render": fresh_sidecar["render"],
        "fpd_records": f_fpds,
        "aw_slot_record_counts": fresh_sidecar["taps"]["aw_slot_record_counts"],
        "neutrality_gate_in_tool": fresh_sidecar["neutrality_gate"],
        "wet_sha256": fresh_sidecar["wet"]["sha256"],
    }
    res["committed_render"] = {
        "engine": committed_sidecar["engine"],
        "tap_build": committed_sidecar.get("tap_build"),
        "fpd_records": committed_sidecar["taps"]["fpd_records"],
        "aw_slot_record_counts": committed_sidecar["taps"]["aw_slot_record_counts"],
        "wet_sha256": committed_sidecar["wet"]["sha256"],
    }
    neutrality = fresh_sidecar["neutrality_gate"]
    res["dsp_neutrality_in_tool"] = {
        "probe_deterministic_taps_off_x2": neutrality["probe_deterministic_taps_off_x2"],
        "probe_taps_on_eq_taps_off": neutrality["probe_taps_on_eq_taps_off"],
        "cross_build_baseline_eq": neutrality["cross_build_baseline_eq"],
        "cross_build_baseline_build": neutrality["baseline_build"],
    }
    if not args.skip_model:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        committed_rerun_out = os.path.join(out_dir, "model-leg-compare-committed-capture.json")
        fresh_out = os.path.join(out_dir, "model-leg-compare-fresh.json")
        committed_rerun = model_leg(AW49_COMMITTED_DIR, committed_rerun_out, work_dir=args.work_root)
        committed_rerun["record"] = os.path.relpath(committed_rerun_out, REPO)
        committed_rerun["note"] = ("diagnostic input to the gate: the unchanged comparator on the "
                                   "COMMITTED capture under the current model; it is not a re-grade "
                                   "and rewrites no committed record")
        leg = model_leg(fresh_dir, fresh_out, work_dir=args.work_root)
        res["model_conditioned_leg"] = leg
        res["model_conditioned_committed_capture_leg"] = committed_rerun
        res["model_conditioned_verdict"] = model_leg_verdict(leg, committed_rerun)
    if not args.skip_controls:
        res["negative_controls"] = aw49_negative_controls(
            committed_npz, fresh_npz, f_fpdL, c_mod, fixtures_dir=fresh_dir,
            work_root=args.work_root, onset_blocks=onset_blocks)
        res["negative_controls_all_detected"] = all(c["detected"] for c in res["negative_controls"])
    if args.tap_streams:
        res["tap_streams"] = _tap_stream_rows(args.tap_streams)
    neutrality_pass = bool(all(
        v is True for k, v in res["dsp_neutrality_in_tool"].items() if k != "cross_build_baseline_build"))
    independent_ok = (res["verdict"]["seed_independent"] == "PASS"
                      and res["sidecar_meta"]["all_equal"] and neutrality_pass)
    if "model_conditioned_verdict" in res:
        model_status = "PASS" if res["model_conditioned_verdict"]["pass"] else "FAIL"
    else:
        model_status = "NOT_RUN (--skip-model)"
    if "negative_controls_all_detected" in res:
        controls_status = ("PASS (every control detected)" if res["negative_controls_all_detected"]
                           else "FAIL (an undetected control)")
    else:
        controls_status = "NOT_RUN (--skip-controls)"
    if not independent_ok:
        leg_status = "FAIL (seed-independent identity, sidecar structure or DSP neutrality)"
    elif model_status.startswith("FAIL") or controls_status.startswith("FAIL"):
        leg_status = "FAIL (model-conditioned leg or negative controls)"
    elif model_status.startswith("NOT_RUN") or controls_status.startswith("NOT_RUN"):
        leg_status = "NOT_RUN (a leg of the gate was skipped)"
    else:
        leg_status = ("PASS (seed-independent arrays bit-identical, capture invariants hold on both "
                      "captures, DSP-neutral, model-conditioned leg and negative controls pass); the "
                      "bit-for-bit comparison itself is recorded under bit_for_bit")
    res["leg_verdict"] = {
        "leg": leg_status,
        "seed_independent": res["verdict"]["seed_independent"],
        "capture_invariants": res["verdict"]["capture_invariants"],
        "bit_for_bit": res["verdict"]["bit_for_bit"],
        "dsp_neutrality_in_tool": "PASS" if neutrality_pass else "FAIL",
        "sidecar_meta": "PASS" if res["sidecar_meta"]["all_equal"] else "FAIL",
        "model_conditioned_leg": model_status,
        "negative_controls": controls_status,
        "named_difference": res.get("named_difference"),
        "difference_confined_to_seed_dependent_class": res["difference_confined_to_seed_dependent_class"],
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2, sort_keys=True)
        f.write("\n")
    s = res["summary"]
    print(f"aw49: seed-independent {res['verdict']['seed_independent']} "
          f"(arrays {s['seed_independent_arrays_identical']}, invariants {s['capture_invariants_hold']}); "
          f"seed-dependent {s['seed_dependent_bit_identical']} bit-identical -> "
          f"{res['seed_dependent_comparison']}; bit-for-bit {res['verdict']['bit_for_bit']}")
    if "model_conditioned_verdict" in res:
        print(f"aw49: model-conditioned leg pass={res['model_conditioned_verdict']['pass']}")
    if "negative_controls_all_detected" in res:
        print(f"aw49: negative controls all detected={res['negative_controls_all_detected']}")
    return 0 if independent_ok else 1


def cmd_chorus(args):
    fresh_dir = os.path.abspath(args.fresh_dir)
    res = compare_chorus_fixtures(fresh_dir, args.taps_off_dir and os.path.abspath(args.taps_off_dir))
    res["inputs"] = {"fresh_dir": _shown(fresh_dir),
                     "taps_off_dir": args.taps_off_dir and _shown(args.taps_off_dir),
                     "committed_dir": os.path.relpath(CHORUS_COMMITTED_DIR, REPO)}
    engines = sorted({r["engine_version_string"] for r in res["fixtures"].values()})
    res["engine_version_strings"] = engines
    if args.baseline_dir:
        # cross-build: the vanilla #232 prebuilt rendering the same fixtures
        base = compare_chorus_fixtures(os.path.abspath(args.baseline_dir))
        res["cross_build_baseline"] = {
            "dir": _shown(args.baseline_dir),
            "verdict": base["verdict"], "matched": base["matched"],
            "engine_version_strings": sorted({r["engine_version_string"] for r in base["fixtures"].values()}),
            "fixtures": {k: {b: v["bytes_match_committed"] for b, v in r["taps_on"].items()}
                         for k, r in base["fixtures"].items()},
        }
    if args.tap_streams:
        res["tap_streams"] = _tap_stream_rows(args.tap_streams)
    if not args.skip_controls:
        res["negative_controls"] = chorus_negative_controls(fresh_dir, work_root=args.work_root)
        res["negative_controls_all_detected"] = all(c["detected"] for c in res["negative_controls"])
    res["gate_definition"] = {
        "file": os.path.relpath(os.path.abspath(__file__), REPO),
        "sha256": sha256_file(os.path.abspath(__file__)),
        "rule": "taps-on and taps-off fresh renders must reproduce the committed wet and dry "
                "WAV sha256 values recomputed from the bytes on disk; the fresh 3x determinism "
                "gate must hold; with --baseline-dir the vanilla prebuilt must reproduce them too",
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2, sort_keys=True)
        f.write("\n")
    print(f"chorus: {res['verdict']} ({res['matched']} fixtures) engines={engines}")
    if "cross_build_baseline" in res:
        print(f"chorus: cross-build baseline {res['cross_build_baseline']['verdict']} "
              f"({res['cross_build_baseline']['matched']})")
    if "negative_controls_all_detected" in res:
        print(f"chorus: negative controls all detected={res['negative_controls_all_detected']}")
    ok = res["verdict"] == "PASS" and res.get("cross_build_baseline", {}).get("verdict", "PASS") == "PASS"
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("aw49", help="compare a fresh AW-49 tap render with the committed npz")
    a.add_argument("--fresh-dir", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--tap-streams", help="directory of the raw binary tap streams (recorded by hash)")
    a.add_argument("--work-root", help="directory for scratch copies (default: system temp)")
    a.add_argument("--skip-model", action="store_true")
    a.add_argument("--skip-controls", action="store_true")
    a.set_defaults(fn=cmd_aw49)
    c = sub.add_parser("chorus", help="compare fresh chorus renders with the committed hashes")
    c.add_argument("--fresh-dir", required=True, help="taps-on renders")
    c.add_argument("--taps-off-dir", help="taps-off renders (env unset)")
    c.add_argument("--baseline-dir", help="vanilla-prebuilt renders (cross-build leg)")
    c.add_argument("--out", required=True)
    c.add_argument("--tap-streams", help="directory of the raw binary tap streams (recorded by hash)")
    c.add_argument("--work-root")
    c.add_argument("--skip-controls", action="store_true")
    c.set_defaults(fn=cmd_chorus)
    p = sub.add_parser("probe", help="deterministic injected-AW49 probe render; prints a JSON line "
                                     "with the buffer sha256 (one build per process)")
    p.add_argument("--tap-dir", help="write taps here (omitted: SXT028A_TAP_DIR unset)")
    p.add_argument("--seq", default=AW49_CASE[1])
    p.set_defaults(fn=cmd_probe)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except Refuse as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
