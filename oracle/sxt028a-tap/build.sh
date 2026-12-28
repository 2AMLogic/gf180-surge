#!/usr/bin/env bash
# Rebuild the sxt028a-tap oracle (DR-0006 method; issue #565). Thin wrapper;
# see oracle/build_tap_oracle.sh for the method and the environment it takes.
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/build_tap_oracle.sh" sxt028a-tap
