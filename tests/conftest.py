"""Shared pytest fixtures: the RTL harness reporting controls (#897) and the
carrier-screen injected responses (#905).

`delegating_simulator` is the one definition of the helper that seven test
modules used to carry as a private `_delegating_simulator` copy: the lowpass,
SXT-021, SXT-022, SXT-036 and voice-oscillator harness-reporting batteries,
the SXT-043 playmode battery and the SXT-026 wavetable battery. A change to
how those controls simulate a compiler failure or a simulator timeout is now
one edit here instead of seven.

`carrier_screen_responses` is the one driver that feeds an injected, NON-LIVE
screen response into a per-leaf carrier screen's real `screen_shape` path, so
the SXT-028d (rf-global2) and SXT-028g (Phaser) batteries assert the same six
responses through the same harness instead of a private copy each.
"""

import os
import subprocess
import sys
import types

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def delegating_simulator(monkeypatch):
    """Return an installer that runs REAL subprocesses, substituting argv
    per tool.

    Used by the compile-failure / TimeoutExpired / CalledProcessError controls
    so the exception the harness must handle is raised by the real
    `subprocess` machinery (including its quirks: `TimeoutExpired.stdout` may
    be None) rather than by a hand-rolled stub.

    `install(mod, substitutions, calls)` replaces `mod.subprocess` with a
    namespace whose `run` appends the ORIGINAL command name (`cmd[0]`) to
    `calls`, runs `substitutions[cmd[0]]` when that command name is mapped
    and the original argv otherwise, and forwards every keyword argument to
    the real `subprocess.run`. `DEVNULL`, `CalledProcessError` and
    `TimeoutExpired` are the real `subprocess` objects. `monkeypatch` restores
    the module when the test ends.

    The first six batteries pass their `rcc` module (`_rtl_compile_common`);
    the wavetable battery passes its loaded harness module directly.
    """
    def install(mod, substitutions, calls):
        def real_run(cmd, **kwargs):
            calls.append(cmd[0])
            return subprocess.run(substitutions.get(cmd[0], cmd), **kwargs)

        monkeypatch.setattr(mod, "subprocess", types.SimpleNamespace(
            run=real_run, DEVNULL=subprocess.DEVNULL,
            CalledProcessError=subprocess.CalledProcessError,
            TimeoutExpired=subprocess.TimeoutExpired))

    return install


# ---------------------------------------------------------------------------
# Carrier-screen injected responses (#905)
# ---------------------------------------------------------------------------

# The originals' historical engine-side drift A, injected here as the
# nonzero-drift response (an injected value, not a measurement).
ORIG_DRIFT = (0.1875, 0.0)
RESPONSES = ("passing_original", "failed_original", "refused_original",
             "original_absent", "BLOCKED", "NOT_RUN")
# The shared formatter's report of a drift-gate PASS: the screening condition
# only, never render eligibility.
NOT_ESTABLISHED = "NOT_ESTABLISHED (drift 0 is necessary, never sufficient)"


class _RespSession:
    def __init__(self, types, drifts):
        self.types = types
        self.v = {"fxb": 0, "fxd": 0, "mode": 0, "act": 0,
                  "dA": drifts[0], "dB": drifts[1]}

    def getParamVal(self, k):
        return self.types[k[1]] if isinstance(k, tuple) else self.v[k]


class _RespLoader:
    """Injected, non-live loader: every same-shape candidate of the committed
    corpus screens with drift 0, except `drifts[path]` and the refused paths;
    `open_exc` stops the run (BLOCKED / NOT_RUN) before any load. The native
    fx type vector it reports is each candidate's own graphs.jsonl vector, so
    the leaf's shape check passes exactly as it would on a conforming engine.
    """
    is_live = False

    def __init__(self, cds, scr, shape, drifts=None, refuse=(), open_exc=None):
        self.cds = cds
        self.types = {
            c["path"]: [fx.get("t", 0) for fx in c["graph"]["fx"]]
            for c in cds.enumerate_candidates(scr.make_predicate(shape))}
        self.drifts = drifts or {}
        self.refuse = set(refuse)
        self.open_exc = open_exc

    def open(self):
        if self.open_exc is not None:
            raise self.open_exc
        return {"pin": self.cds.ENGINE_PIN}

    def load(self, rel, sha):
        if rel in self.refuse:
            raise self.cds.LoadRefusal(self.cds.R_LOAD_FAILED,
                                       f"injected: {rel}")
        types = self.types[rel]
        patch = {"fx": [{"type": ("t", i)} for i in range(len(types))],
                 "fx_bypass": "fxb", "fx_disable": "fxd", "scenemode": "mode",
                 "scene_active": "act",
                 "scene": [{"drift": "dA"}, {"drift": "dB"}]}
        drifts = self.drifts.get(rel, (0.0, 0.0))
        return _RespSession(types, drifts), patch, sha


def _expected_eligibility(shape, response):
    """The report each screen must write for `response`, reason strings
    exact."""
    p = shape["path"]
    return {
        "passing_original": {"drift_screen": "PASS",
                             "render_eligible": NOT_ESTABLISHED},
        "failed_original": {"drift_screen": "FAIL", "render_eligible": False,
                            "reason": f"{p}: drift gate FAIL {{'A': 0.1875}}"},
        "refused_original": {
            "drift_screen": "REFUSED", "render_eligible": False,
            "reason": f"{p}: not screened ({{'code': 'native_load_failed', "
                      f"'detail': 'injected: {p}'}})"},
        "original_absent": {"drift_screen": "NOT_IN_DENOMINATOR",
                            "render_eligible": False},
    }[response]


@pytest.fixture
def carrier_screen_responses(monkeypatch):
    """Return the driver for a per-leaf carrier screen (`scr`: a module with
    `SHAPES`, `make_predicate`, `screen_shape`) over the committed corpus.

    `run(scr, shape, response, bypass_gate=False) -> (record, handed)` drives
    the REAL `screen_shape` path under one injected response of `RESPONSES`
    and returns the per-shape record plus `handed`, the objects the screen
    passed to `carrier_drift_screen.original_eligibility` (`None` when it
    passed None; empty when it made no call). `original_absent` drops the
    original from the enumerated denominator; `bypass_gate=True` replaces the
    shared `assert_drift_gate_passed` with an always-pass stand-in. Every
    patch is undone when `run` returns. An injected run is never live
    evidence: `carrier_drift_screen.write_record` refuses it.

    `expected_eligibility(shape, response)` is the report `response` must
    produce; `ORIG_DRIFT`, `RESPONSES` and `NOT_ESTABLISHED` are the driver's
    declared inputs and the passing-original value.
    """
    def run(scr, shape, response, bypass_gate=False):
        assert response in RESPONSES, response
        tools_dir = os.path.join(REPO, "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import carrier_drift_screen as cds  # noqa: PLC0415 - lazy on purpose
        p = shape["path"]
        loader = _RespLoader(
            cds, scr, shape,
            drifts={p: ORIG_DRIFT} if response == "failed_original" else None,
            refuse={p} if response == "refused_original" else (),
            open_exc={"BLOCKED": cds.RunBlocked("injected refusal"),
                      "NOT_RUN": cds.OracleAbsent("injected absent oracle")
                      }.get(response))
        handed = []
        with monkeypatch.context() as mp:
            real_fmt = cds.original_eligibility
            mp.setattr(cds, "original_eligibility",
                       lambda rec: handed.append(rec) or real_fmt(rec))
            shape_arg = shape
            if response == "original_absent":
                real_enum = cds.enumerate_candidates
                mp.setattr(cds, "enumerate_candidates",
                           lambda pred, graphs_path=None: [
                               c for c in real_enum(pred, graphs_path)
                               if c["path"] != p])
                shape_arg = dict(shape, expected_count=len(loader.types) - 1)
            if bypass_gate:
                mp.setattr(cds, "assert_drift_gate_passed",
                           lambda rec: True)
            rec = scr.screen_shape(shape_arg, loader)
        return rec, handed

    return types.SimpleNamespace(
        run=run, expected_eligibility=_expected_eligibility,
        ORIG_DRIFT=ORIG_DRIFT, RESPONSES=RESPONSES,
        NOT_ESTABLISHED=NOT_ESTABLISHED)
