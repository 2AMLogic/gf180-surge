"""Post-load `deactivated` flags of a patch (#946).

surgepy has no getter for a parameter's `deactivated` flag, and the normalized
graphs do not carry it. Two independent sources are read here and must agree:

  engine  load the patch natively, save it with the engine's own writer, and
          read the `deactivated` attributes back from that XML. This is the
          native loader's normalized state and is the authority.
  rule    the stored XML plus the loader's documented migration, restated from
          reading the pinned source (nothing copied):
            SineOscillator.cpp handleStreamingMismatches: a patch of streaming
              revision 12 or older gets both Sine cuts deactivated, whatever
              it stores;
            SurgePatch.cpp load_xml: otherwise the stored attribute wins; with
              no attribute the scene low cut defaults to active and the
              oscillator cuts to deactivated.

Importing this module does not import the engine.
"""

import os
import re
import tempfile

LAST_REVISION_WITHOUT_SINE_CUTS = 12


def patch_xml(path):
    with open(path, "rb") as f:
        return f.read().decode("latin-1")


def revision(xml):
    m = re.search(r'<patch revision="(\d+)"', xml)
    if not m:
        raise ValueError("no patch revision attribute")
    return int(m.group(1))


def attribute(xml, param, name):
    """The attribute's text, or None when the element does not carry it."""
    m = re.search(rf"<{re.escape(param)}\b([^>]*)>", xml)
    if not m:
        raise ValueError(f"no <{param}> element")
    a = re.search(rf'\b{name}="([^"]*)"', m.group(1))
    return a.group(1) if a else None


def sine_cut_deactivated(xml, param):
    """Rule for a Sine oscillator's low/high cut parameter."""
    if revision(xml) <= LAST_REVISION_WITHOUT_SINE_CUTS:
        return True
    v = attribute(xml, param, "deactivated")
    return True if v is None else v == "1"


def scene_lowcut_deactivated(xml, param="a_lowcut"):
    v = attribute(xml, param, "deactivated")
    return False if v is None else v == "1"


def engine_saved_xml(synth):
    """XML the engine writes for its current (post-load) patch state."""
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "state.fxp")
        synth.savePatch(p)
        return patch_xml(p)


def read_flags(synth, stored_path, sine_oscs, scene="a"):
    """({name: deactivated}, scene low cut slope), engine-read, rule-checked.

    `sine_oscs`: 1-based oscillator numbers that are Sine in the loaded patch.
    """
    saved, stored = engine_saved_xml(synth), patch_xml(stored_path)
    flags = {}

    def add(name, param, rule):
        v = attribute(saved, param, "deactivated")
        if v not in ("0", "1"):
            raise ValueError(f"{param}: engine wrote no deactivated flag")
        flags[name] = v == "1"
        if flags[name] != rule(stored, param):
            raise ValueError(f"{param}: engine state {flags[name]} disagrees "
                             "with the documented migration rule")

    for o in sine_oscs:
        add(f"osc{o}_lowcut", f"{scene}_osc{o}_param3", sine_cut_deactivated)
        add(f"osc{o}_highcut", f"{scene}_osc{o}_param4", sine_cut_deactivated)
    add("scene_lowcut", f"{scene}_lowcut", scene_lowcut_deactivated)
    return flags, int(attribute(saved, f"{scene}_lowcut", "deform_type") or 0)
