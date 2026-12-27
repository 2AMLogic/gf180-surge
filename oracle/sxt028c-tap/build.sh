#!/usr/bin/env bash
# Rebuild the sxt028c-tap oracle (DR-0005/0006/0007 method; issue #565). Thin
# wrapper; see oracle/build_tap_oracle.sh for the method and environment.
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/build_tap_oracle.sh" sxt028c-tap
