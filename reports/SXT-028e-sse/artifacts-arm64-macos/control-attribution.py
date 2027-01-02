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
import hashlib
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

DARWIN = "reports/sxt-014/ablations/fmcombo/seq-notes-coverage-v1-original.json"


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    sp = oc.import_surgepy()
    with open(r.CONTROL_SIDECAR, encoding="utf-8") as f:
        linux = json.load(f)
    with open(os.path.join(REPO, DARWIN), encoding="utf-8") as f:
        darwin = json.load(f)
    seq = r.rfx.rf.load_sequence(linux["sequence"]["id"])[0]
    buf, hashes, _ = r.render_leg(sp, os.path.join(oc.engine_dir(), r.CONTROL_PRESET), seq, None)
    buf = np.asarray(buf, dtype=np.float32)
    with tempfile.TemporaryDirectory() as t:
        r.rfx.write_wav_stereo_f32(os.path.join(t, "s.wav"), buf)
        stereo = sha(os.path.join(t, "s.wav"))
        oc.write_wav_mono16(os.path.join(t, "m.wav"), 0.5 * (buf[0] + buf[1]), 48000)
        mono = sha(os.path.join(t, "m.wav"))
    with open(os.path.join(REPO, linux["wet"]["wav"]), "rb") as f:
        raw = f.read()
    ref = np.frombuffer(raw[raw.index(b"data") + 8:], dtype="<f4").reshape(-1, 2).T.astype(float)
    d = buf - ref
    want = 3.81785988807678
    s = sp.createSurge(48000.0)
    fx = s.getPatch()["fx"][0]
    s.setParamVal(fx["type"], 5)
    s.processMultiBlock(s.createMultiBlock(4))
    s.setParamVal(fx["p"][1], want)
    got = float(s.getParamVal(fx["p"][1]))
    darwin_sha = next(v for k, v in _walk(darwin) if k.endswith("wav_sha256") or
                      (k.endswith("sha256") and len(v) == 64 and v.startswith("0fe6c078")))
    out = {"build_dir": os.path.basename(oc.build_dir()),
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
        json.dump(out, f, indent=2, sort_keys=True)
        f.write("\n")
    print(json.dumps(out, indent=2))


def _walk(o, k=""):
    if isinstance(o, dict):
        for a, b in o.items():
            yield from _walk(b, a)
    elif isinstance(o, str):
        yield k, o


main()
