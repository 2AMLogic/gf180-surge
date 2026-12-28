"""Shared pytest fixtures for the RTL harness reporting controls (#897).

`delegating_simulator` is the one definition of the helper that seven test
modules used to carry as a private `_delegating_simulator` copy: the lowpass,
SXT-021, SXT-022, SXT-036 and voice-oscillator harness-reporting batteries,
the SXT-043 playmode battery and the SXT-026 wavetable battery. A change to
how those controls simulate a compiler failure or a simulator timeout is now
one edit here instead of seven.
"""

import subprocess
import types

import pytest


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
