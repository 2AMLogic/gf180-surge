"""Why does the SXT-028e-sse harness control fail on arm64 macOS? (issue #317)

Renders the control case (FM Combo, seq-notes-coverage-v1, wet) on the external
engine build selected by ORACLE_BUILD_DIR_REL and compares it with BOTH
committed renders of that case:
  * reports/SXT-028c sidecar: stereo float32, rendered on Linux x86_64 (what
    the harness control compares with);
  * reports/sxt-014 sidecar: mono int16, rendered by the recorded arm64 macOS
    build.
Also writes one synthetic-carrier value and reads it back at once.
Diagnostic only: it changes no control, bound or verdict.

Limits of what it can show:
  * the SXT-014 comparison is of the MONO int16 projection. It is blind to a
    channel swap, or to anything else that keeps 0.5*(L+R) within one LSB.
    No stereo float render of this case by the recorded arm64 build is
    committed, so stereo attribution is unresolved;
  * the SXT-028c render came from a Linux build with the state tap, so that
    difference mixes platform and build;
  * the read-back skips the carrier load and the settle that
    distortion_sse_synthetic.construct performs. It is not that construction.
Usage: ORACLE_SURGE_DIR=... [ORACLE_BUILD_DIR_REL=...] python3.11 control-attribution.py OUT.json
"""
import json
import os
import sys
import tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../.."))
for p in ("", "tools", "oracle", "fixtures"):
    sys.path.insert(0, os.path.join(REPO, p))
import oracle_common as oc  # noqa: E402

oc.reexec_under_pinned_python = lambda _root: None
import numpy as np  # noqa: E402
import distortion_sse_synthetic as syn  # noqa: E402
import render_distortion_sse_fixtures as r  # noqa: E402
from compare_fx_reference import read_wav_stereo_f32  # noqa: E402
from refusal import Refuse  # noqa: E402

DARWIN = "reports/sxt-014/ablations/fmcombo/seq-notes-coverage-v1-original.json"
SEQUENCE = "seq-notes-coverage-v1"


def verified_inputs(linux, darwin):
    """Both comparisons must use the same FM Combo and sequence bytes."""
    preset = os.path.join(oc.engine_dir(), r.CONTROL_PRESET)
    blob = oc.git_blob_sha1(preset)
    seq, path, digest = r.rfx.rf.load_sequence(SEQUENCE)
    for source, sidecar in (("SXT-028c", linux), ("SXT-014", darwin)):
        p, s = sidecar["preset"], sidecar["sequence"]
        if p["path"] != r.CONTROL_PRESET or p["census_blob_sha1"] != blob:
            raise Refuse(f"{source}: FM Combo preset path or blob mismatch")
        if s["id"] != SEQUENCE or s["sha256"] != digest:
            raise Refuse(f"{source}: sequence ID or sha256 mismatch")
    if darwin["kind"] != "original" or darwin["sequence"]["path"] != os.path.relpath(path, REPO):
        raise Refuse("SXT-014: expected the original wet leg and sequence")
    for ref, key in ((linux["wet"], "wav"), (darwin["wav"], "path")):
        if oc.sha256_file(os.path.join(REPO, ref[key])) != ref["sha256"]:
            raise Refuse(f"{ref[key]}: reference WAV sha256 mismatch")
    return preset, seq, {"preset_blob_sha1": blob, "sequence_sha256": digest,
                         "data_home": os.path.relpath(oc.data_home(), oc.engine_dir())}


def main():
    sp = oc.import_surgepy()
    oc.apply_engine_env()
    with open(r.CONTROL_SIDECAR, encoding="utf-8") as f:
        linux = json.load(f)
    with open(os.path.join(REPO, DARWIN), encoding="utf-8") as f:
        darwin = json.load(f)
    preset, seq, inputs = verified_inputs(linux, darwin)
    buf, hashes, _ = r.render_leg(sp, preset, seq, None)
    buf = np.asarray(buf, dtype=np.float32)
    if not np.isfinite(buf).all():
        raise Refuse("non-finite FM Combo render")
    with tempfile.TemporaryDirectory() as t:
        r.rfx.write_wav_stereo_f32(os.path.join(t, "s.wav"), buf)
        stereo = oc.sha256_file(os.path.join(t, "s.wav"))
        oc.write_wav_mono16(os.path.join(t, "m.wav"), 0.5 * (buf[0] + buf[1]), 48000)
        mono = oc.sha256_file(os.path.join(t, "m.wav"))
    ref, sr = read_wav_stereo_f32(os.path.join(REPO, linux["wet"]["wav"]))
    if sr != r.SR or ref.shape != buf.shape or not np.isfinite(ref).all():
        raise Refuse("SXT-028c: invalid or incompatible reference audio")
    ref = ref.astype(float)
    d = buf - ref
    want = 3.81785988807678
    s = sp.createSurge(48000.0)
    fx = s.getPatch()["fx"][0]
    s.setParamVal(fx["type"], 5)
    s.processMultiBlock(s.createMultiBlock(4))
    s.setParamVal(fx["p"][1], want)
    got = float(s.getParamVal(fx["p"][1]))
    darwin_sha = darwin["wav"]["sha256"]
    out = {"build_dir": os.path.basename(oc.build_dir()),
           "inputs": inputs,
           "surgepy_module_sha256": oc.binding_provenance(sp)["module_sha256"],
           "repeatable_3x": len(set(hashes)) == 1,
           "linux_reference": {"wav_sha256": linux["wet"]["sha256"], "rendered": stereo,
                               "bit_identical": stereo == linux["wet"]["sha256"],
                               "max_abs_diff": float(np.abs(d).max()),
                               "rms_rel_db": None if not d.any() else
                               float(10 * np.log10((d ** 2).mean() / (ref ** 2).mean()))},
           "darwin_reference": {"wav_sha256": darwin_sha, "rendered": mono,
                                "bit_identical": mono == darwin_sha},
           "synthetic_readback": {"param": fx["p"][1].getName(), "set": want, "read": got,
                                  "ulps": syn._f32_ulps(got, want), "bound": syn.SETPARAM_ULP_BOUND}}
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")
    print(json.dumps(out, indent=2, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (Refuse, OSError, ValueError, KeyError, oc.OracleBindingError) as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        sys.exit(2)
