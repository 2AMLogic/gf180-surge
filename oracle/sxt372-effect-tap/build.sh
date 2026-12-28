#!/usr/bin/env bash
# Build the sxt372-effect-tap oracle (DR-0022 effect-input observation tap;
# #372/#444). Thin wrapper; see oracle/build_tap_oracle.sh for the method and
# environment, and oracle/sxt372-effect-tap/build_identity.py for the
# BUILDINFO.json the build writes.
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/build_tap_oracle.sh" sxt372-effect-tap
