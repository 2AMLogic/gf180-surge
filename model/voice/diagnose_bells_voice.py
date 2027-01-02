#!/usr/bin/env python3
"""Root-cause tool for the failing Hell's Bells dry voice (#18 / #48, F-48a).

Historical diagnosis before #946. The baseline (none@21) uses the original
fixed-point chain. Other rows use a parameterised Sine chain in VoiceV2.
Each row renders the SXT-025 acceptance sequence and scores it against the
committed engine dry render with the unchanged metrics and budgets of
tools/compare_audio_reference.py.

Each candidate is a set of corrections plus an oscillator word length:

  cuts   do not run the per-oscillator low/high cut biquads. The stored patch
         predates them, and the engine leaves them deactivated (see
         --probe-cuts, which shows their parameters are inert in the engine)
  order  FM oscillators output sin(phase) before advancing the phase
  char   the CharacterFilter keeps its state across blocks (the baseline
         restarts it from zero every 64 oversampled samples)
  hp     apply the scene low-cut, which the engine runs at -72 (6.875 Hz)
  bits   fractional bits of the oscillator signal path (baseline: 21);
         0 means double precision. Only the baseline has fixed-point phase.
         See sweep_sine_word_length.py for the current fixed-point model.

Modes:
  (default)        run the committed ablation table
  --candidate C    run one, e.g. cuts+order+char+hp@26; --wav writes int16 mono
  --engine-control render the same case on an EXTERNAL engine build and score
                   it like a model. With a build that differs only in
                   -ffp-contract this measures how far a correct
                   implementation can land from the reference (GPL engine,
                   imported from outside the repository; cpython 3.11)
  --fixture-control  score the committed SXT-025 engine dry bus (no engine
                   needed); must agree exactly with the reference
  --probe-cuts     same external engine: does moving each cut parameter
                   change the render? Refuses unless the load, the FX bypass
                   and every write read back

Exit 0 = completed (the verdicts are in the JSON), 2 = refusal.
"""

import argparse
import json
import math
import multiprocessing
import os
import sys
import wave

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in ("model/voice", "tools", "fixtures", "oracle"):
    sys.path.insert(0, os.path.join(REPO, p))

SEQ = "model/integration/sequences/sxt025-accept-v1.json"
REF = "reports/SXT-042/artifacts/reference-sxt025-accept-v1-bells-dry.wav"
INPUTS = "model/voice/bells_inputs.json"
PRESET = "resources/data/patches_3rdparty/Rozzer/Bells/Hell's Bells.fxp"
SIDECAR = "reports/sxt-025/fixtures/hells_bells__sxt025-accept-v1.json"
DRY_F32 = "reports/sxt-025/fixtures/hells_bells__sxt025-accept-v1-dry.f32.wav"
PROBE_CONTROL = "scene_lowcut_to_0 (control: must change the render)"
READBACK_TOL = 1e-3         # semitones; the writes below move by far more
OS_BLOCK = 64
FIRST_NOTE = 18000          # samples before the second note-on (one voice only)
FIXES = ("cuts", "order", "char", "hp")
ALL = "+".join(FIXES)
TABLE = ["none@21", ALL + "@21", "order+char+hp@0", "cuts+char+hp@0", "cuts+order+hp@0",
         "cuts+order+char@0", ALL + "@24", ALL + "@26", ALL + "@28", ALL + "@0"]


def parse_candidate(text):
    fixes, _, bits = text.partition("@")
    got = set() if fixes == "none" else set(fixes.split("+"))
    if got - set(FIXES) or not bits.isdigit() or not (int(bits) == 0 or 16 <= int(bits) <= 40):
        raise SystemExit(f"REFUSING: bad candidate {text!r}")
    return got, int(bits)


class Chain:
    """Oscillators 3 > 2 > 1 (serial FM) of one voice; floats on a 2^-bits grid."""

    def __init__(self, voice, vm, fixes, bits, cut_coeffs):
        inp = voice.inp
        scale = float(1 << bits) if bits else None
        self.q = (lambda x: math.floor(x * scale + 0.5) / scale) if scale else (lambda x: x)
        self.fixes = fixes
        self.w = [2 * math.pi * vm.MIDI_0_FREQ * 2 ** ((voice.pitch_voice + o) / 12) / 96000
                  for o in inp.osc_pitch_offsets]
        self.depth = voice.fm_depth / vm.ONE
        q = self.q
        self.a, self.b = q(voice.char_a1 / vm.ONE), q(voice.char_b0 / vm.ONE)
        if not voice.char_b1 == 0:
            raise SystemExit("REFUSING: only the Warm character filter is modelled here")
        if scale is None or bits != 21:          # unrounded Warm coefficients
            f = (1 - 2 * 5000.0 / 48000.0) ** 2
            self.a, self.b = q(f), q(1 - f)
        self.r, self.i, self.ph = 0.0, -1.0, [0.0, 0.0]
        self.y = [0.0, 0.0, 0.0]
        self.biq = None
        if cut_coeffs:
            self.biq = [[[tuple(c / vm.ONE for c in cs), 0.0, 0.0] for cs in cut_coeffs]
                        for _ in range(3)]

    def post(self, n, x):
        """Cuts (if run) and the character filter for one oscillator block."""
        q, a, b = self.q, self.a, self.b
        if self.biq:
            for f in self.biq[n]:
                (b0, b1, b2, a1, a2), s0, s1 = f
                for k in range(OS_BLOCK):
                    o = q(b0 * x[k] + s0)
                    s0, s1 = q(b1 * x[k] - a1 * o + s1), q(b2 * x[k] - a2 * o)
                    x[k] = o
                f[1], f[2] = s0, s1
        y = self.y[n] if "char" in self.fixes else 0.0
        for k in range(OS_BLOCK):
            y = q(q(a * y) + q(b * x[k]))
            x[k] = y
        self.y[n] = y
        return x

    def fm_block(self, n, src):
        q, w, d, p, out = self.q, self.w[n], self.depth, self.ph[n], []
        first = "order" in self.fixes
        for k in range(OS_BLOCK):
            if first:
                out.append(q(pade_sin(p)))
            p += w + d * src[k]
            p -= 2 * math.pi * math.floor((p + math.pi) / (2 * math.pi))
            if not first:
                out.append(q(pade_sin(p)))
        self.ph[n] = p
        return self.post(n, out)

    def block(self):
        q, r, i, out = self.q, self.r, self.i, []
        c, s, n = q(math.cos(self.w[2])), q(math.sin(self.w[2])), 1 / math.hypot(self.r, self.i)
        r, i = q(r * n), q(i * n)
        for _ in range(OS_BLOCK):
            r, i = q(q(c * r) - q(s * i)), q(q(c * i) + q(s * r))
            out.append(r)
        self.r, self.i = r, i
        return self.fm_block(0, self.fm_block(1, self.post(2, out)))


def pade_sin(x):
    """The [7/6] Pade sine the landed model already implements (fastsin_ratio)."""
    z = x * x
    return (x * (11511339840. - z * (1640635920. - z * (52785432. - z * 479249.)))
            / (11511339840. + z * (277920720. + z * (3177720. + z * 18361.))))


def scene_lowcut(x, note=-72.0, res=0.4):
    """RBJ high-pass, 48 kHz, at the scene low-cut the patch stores."""
    w = 2 * math.pi * 440 * 2 ** (note / 12) / 48000
    al, c = math.sin(w) / (2 * res), math.cos(w)
    b0, a1, a2 = (1 + c) / 2 / (1 + al), -2 * c / (1 + al), (1 - al) / (1 + al)
    s0 = s1 = 0.0
    out = []
    for v in x:
        o = b0 * v + s0
        s0, s1 = -2 * b0 * v - a1 * o + s1, b0 * v - a2 * o
        out.append(o)
    return out


def load_events():
    with open(os.path.join(REPO, SEQ), encoding="utf-8") as f:
        return json.load(f)["events"]


def read_ref():
    import compare_audio_reference as car
    return car.read_wav(os.path.join(REPO, REF))[0]


def to_pcm(x):
    """The repository's int16 conversion: clip, scale, truncate toward zero.

    Same as oracle_common.write_wav_mono16 (every committed reference) and the
    last step of model/voice/run_model.py. Rounding would add up to 1 LSB.
    """
    import numpy as np
    return np.trunc(np.clip(np.asarray(x, dtype=float), -1.0, 1.0) * 32767.0)


def residual_rel_db(err, ref):
    """Error power relative to the reference, floored so that exact agreement
    stays a finite, strict-JSON number (same floor as rms_diff_dbfs)."""
    import numpy as np
    import compare_audio_reference as car
    e, r = float((err ** 2).mean()), float((ref ** 2).mean())
    if r == 0.0:
        raise SystemExit("REFUSING: the reference is silent over the graded region")
    floor = car.RMS_DIFF_DBFS_FLOOR
    return max(floor, float(10 * np.log10(e / r))) if e else floor


def score(x):
    """Metrics of tools/compare_audio_reference.py at shift 0, its budgets."""
    import numpy as np
    import compare_audio_reference as car
    ref = read_ref()
    mod = to_pcm(x)
    if len(mod) != len(ref):
        raise SystemExit("REFUSING: frame count differs from the reference")
    d = ref - mod
    m = {"max_abs_diff_lsb": float(np.abs(d).max()),
         "rms_diff_dbfs": car.rms_dbfs(float(np.sqrt((d * d).mean())), 32767.0),
         "spectral_corr": car.spectral_corr(ref, mod, full_scale=car.FULL_SCALE_INT16),
         "waveform_corr": float((ref * mod).sum() / np.sqrt((ref ** 2).sum() * (mod ** 2).sum()))}
    m["first_note_residual_rel_db"] = residual_rel_db(d[:FIRST_NOTE], ref[:FIRST_NOTE])
    b = car.PROPOSED
    m["within_budget"] = {"max_abs_diff_lsb": m["max_abs_diff_lsb"] <= b["max_abs_diff_lsb"],
                          "rms_diff_dbfs": m["rms_diff_dbfs"] <= b["rms_diff_dbfs"],
                          "spectral_corr": m["spectral_corr"] >= b["spectral_corr_min"]}
    m["verdict"] = "PASS" if all(m["within_budget"].values()) else "FAIL"
    return m, mod


def render(text, *, blocks=None):
    import voice_model as vm
    fixes, bits = parse_candidate(text)
    path = os.path.join(REPO, INPUTS)
    inp = vm.InputsV2(path)
    cut_coeffs = ()
    if "cuts" not in fixes:
        # Before #946 all three oscillators used osc1's stored values, even
        # when deactivated. InputsV2 now returns None for those inactive cuts.
        with open(path, encoding="utf-8") as f:
            low, high = json.load(f)["graph_echo"]["osc1"]["p"][3:5]
        cut_coeffs = (vm.biquad_hp_coeffs(low / 12), vm.biquad_lp2b_coeffs(high / 12))

    class BaselineCore(vm.SineCore):
        """Reproduce none@21 without changing the live Q3.28 voice or its globals."""

        def __init__(self):
            self.fq = vm.FQ
            self.r, self.i, self.phase = 0, -vm.ONE, 0
            self.hp, self.lp = (vm.TDFBiquad(c) for c in cut_coeffs)
            self.char_a1, self.char_b0 = vm.sine_char_coeffs(inp.character, self.fq)

        def generate(self, omega_q28, depth, master):
            self.char_y = 0  # the historical filter restarted every block
            if master is None:
                return super().generate(omega_q28, depth, master)
            out = []
            for m in master:
                fm = vm.qmul(depth, m) << (vm.FQ28 - vm.FQ)
                self.phase = vm.clamp_to_pi(self.phase + omega_q28 + fm)
                out.append(vm.fastsin_ratio(self.phase))
            return out

    class BaselineVoice(vm.VoiceV2):
        def _sine_init(self):
            super()._sine_init()
            self.sine = [BaselineCore() for _ in self.sine_omega]

        def osc_process_block(self, _block_index):
            samples = None
            for i in (2, 1, 0):
                samples = self.sine[i].block(self.sine_omega[i], self.fm_depth, samples)
            return samples

    class Voice(vm.VoiceV2):
        chain = None

        def osc_process_block(self, _block_index):
            if self.chain is None:
                self.chain = Chain(self, vm, fixes, bits, cut_coeffs)
            return [int(math.floor(v * vm.ONE + 0.5)) for v in self.chain.block()]

    cls = BaselineVoice if text == "none@21" else Voice
    if blocks is None:
        with wave.open(os.path.join(REPO, REF)) as w:
            blocks = w.getnframes() // 32
    events, ei, voices, hb, out = load_events(), 0, [], vm.HalfbandD2(), []
    amp = vm.db_to_linear(vm.qint(inp.master_db))
    for b in range(blocks):
        while ei < len(events) and -(-events[ei]["t"] // 32) <= b:
            e = events[ei]
            ei += 1
            if e["type"] == "note_on":
                voices.append(cls(inp, e["note"], e["velocity"]))
                continue
            for v in reversed(voices):
                if v.key == e["note"] and v.gate:
                    v.aeg.release()
                    v.feg.release()
                    v.gate = False
                    break
        left, right = [0] * OS_BLOCK, [0] * OS_BLOCK
        voices = [v for v in voices if v.process_block(b, left, right, None)]
        out += [vm.qmul(x, amp) / vm.ONE for x in hb.process(left)]
    return scene_lowcut(out) if "hp" in fixes else out


def run_candidate(text):
    m, mod = score(render(text))
    return {"candidate": text, **m}, mod


def _table_row(text):
    return run_candidate(text)[0]


def engine():
    import oracle_common as oc
    oc.reexec_under_pinned_python = lambda _root: None
    import render_fixture as rf
    import render_fx_fixtures as rfx
    sp = rf.import_surgepy()
    return oc, rf, rfx, sp


def preset_path(oc):
    """The external preset, checked against the blob the reference used."""
    with open(os.path.join(REPO, SIDECAR), encoding="utf-8") as f:
        want = json.load(f)["preset"]
    path = os.path.join(oc.engine_dir(), PRESET)
    if want["path"] != PRESET or oc.git_blob_sha1(path) != want["census_blob_sha1"]:
        raise SystemExit("REFUSING: preset blob differs from the SXT-025 record")
    return path


def engine_control():
    oc, rf, rfx, sp = engine()
    seq = rf.load_sequence(os.path.join(REPO, SEQ))[0]
    buf, _h, _i = rfx.render_bus_stereo(sp, preset_path(oc), seq, True, repeats=1)
    m, _ = score(buf[0].astype(float))
    return {"candidate": "external engine build", "build_dir": os.path.basename(oc.build_dir()),
            "surgepy_module_sha256": oc.binding_provenance(sp)["module_sha256"], **m}


def fixture_control():
    """Score the committed SXT-025 engine dry bus. It is the same render as the
    reference, so anything but exact agreement is an error of this harness."""
    import numpy as np
    with open(os.path.join(REPO, DRY_F32), "rb") as f:
        raw = f.read()
    left = np.frombuffer(raw[raw.index(b"data") + 8:], dtype="<f4").reshape(-1, 2)[:, 0]
    m, _ = score(left.astype(float))
    return {"candidate": "committed SXT-025 engine dry bus, left", "source": DRY_F32, **m}


def require_fx_off(s):
    """Refuse unless the settled engine really has every FX slot Off."""
    if any(int(s.getParamVal(s.getPatch()["fx"][i]["type"])) for i in range(16)):
        raise SystemExit("REFUSING: the FX slots did not read back Off")


def probe_cuts():
    """Is each cut parameter inert in the engine? Each answer is given only
    after the patch load, the FX bypass and the write itself were read back."""
    import numpy as np
    oc, _rf, _rfx, sp = engine()
    preset = preset_path(oc)

    def run(change=None):
        s = sp.createSurge(48000.0)
        if not s.loadPatch(preset):
            raise SystemExit("REFUSING: loadPatch failed")
        s.allNotesOff()
        p = s.getPatch()
        for i in range(16):
            s.setParamVal(p["fx"][i]["type"], 0)
        seen = None
        if change:
            param = change[0](p["scene"][0])
            seen = {"before": float(s.getParamVal(param)), "set": change[1]}
            s.setParamVal(param, change[1])
        s.processMultiBlock(s.createMultiBlock(375))
        require_fx_off(s)
        if change:
            seen["after"] = float(s.getParamVal(param))
            if (abs(seen["after"] - change[1]) > READBACK_TOL
                    or abs(seen["after"] - seen["before"]) <= READBACK_TOL):
                raise SystemExit(f"REFUSING: the parameter write did not land: {seen}")
        b = s.createMultiBlock(60)
        s.playNote(0, 36, 30, 0)
        s.processMultiBlock(b)
        return np.asarray(b).copy(), seen

    base = run()[0]
    if not base.any():
        raise SystemExit("REFUSING: the unmodified render is silent")
    if not np.array_equal(base, run()[0]):
        raise SystemExit("REFUSING: the unmodified render does not repeat")
    changes = {}
    for o in range(3):
        changes[f"osc{o + 1}_lowcut_to_20"] = (lambda sc, o=o: sc["osc"][o]["p"][3], 20.0)
        changes[f"osc{o + 1}_highcut_to_0"] = (lambda sc, o=o: sc["osc"][o]["p"][4], 0.0)
    changes[PROBE_CONTROL] = (lambda sc: sc["lowcut"], 0.0)
    out = {}
    for k, v in changes.items():
        buf, seen = run(v)
        out[k] = {"effect": "INERT" if np.array_equal(base, buf) else "CHANGES_RENDER",
                  "readback": seen}
    if out[PROBE_CONTROL]["effect"] != "CHANGES_RENDER":
        raise SystemExit("REFUSING: the control parameter did not change the render")
    return {"preset_blob_sha1": oc.git_blob_sha1(preset), "fx_types_readback": "all 16 Off",
            "surgepy_module_sha256": oc.binding_provenance(sp)["module_sha256"],
            "engine_version_string": sp.getVersion(), "parameters": out}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out")
    ap.add_argument("--candidate")
    ap.add_argument("--wav", help="with --candidate: int16 mono 48 kHz render")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--engine-control", action="store_true")
    ap.add_argument("--fixture-control", action="store_true")
    ap.add_argument("--probe-cuts", action="store_true")
    a = ap.parse_args()
    if a.engine_control:
        rows = engine_control()
    elif a.fixture_control:
        rows = fixture_control()
    elif a.probe_cuts:
        rows = probe_cuts()
    elif a.candidate:
        rows, mod = run_candidate(a.candidate)
        if a.wav:
            with wave.open(a.wav, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(48000)
                w.writeframes(mod.astype("<i2").tobytes())
    else:
        with multiprocessing.get_context("spawn").Pool(a.jobs) as pool:
            rows = pool.map(_table_row, TABLE, chunksize=1)
    rec = {"schema_version": 1, "kind": "Hell's Bells dry voice diagnosis (not a fidelity or "
           "support claim; none@21 is the pre-#946 baseline)",
           "reference": REF, "sequence": SEQ, "result": rows}
    text = json.dumps(rec, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
