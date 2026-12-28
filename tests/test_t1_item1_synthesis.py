#!/usr/bin/env python3
"""#537 -- T1 item 1 synthesizability record is complete and fresh.

PINS: every `product` group in rtl/lint_manifest.json has either a committed
netlist + report (exit 0) or a recorded failure (no silent omission); each
committed netlist matches the report's netlist_sha256; each report's source
hash matches the live RTL bytes (stale-netlist control included); an exit-0
netlist of an OBSERVABLE_GROUPS core lists a result output and every input
port its RTL declares (block_done-only and input-less-shell controls, #694).
DOES NOT: establish P&R, timing, equivalence, fidelity, or that item 1 is
`met` -- coverage (N of 11) is reported separately and 8 groups are BLOCKED.
"""
import hashlib
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = ROOT / "signoff" / "t1-item1"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def groups():
    return json.loads((ROOT / "rtl" / "lint_manifest.json").read_text())["groups"]


def rc(g):
    return (BASE / g["id"] / "exit_status.txt").read_text().strip()


def source_is_fresh(report, rtl_bytes):
    return report["provenance"]["input"]["content_hash"] == "sha256:" + sha(rtl_bytes)


def check_route(gid, req, route, rc_value):
    """Per-request sv2v route assertion; raises AssertionError on a violation."""
    if gid in route["sv2v_groups"]:
        if req.get("sv_frontend") != "sv2v":
            raise AssertionError(f"{gid}: sv2v route not recorded in request.json")
    else:
        if "sv_frontend" in req:
            raise AssertionError(f"{gid}: native group carries sv_frontend")
        if rc_value != "0":
            raise AssertionError(f"{gid}: native group has non-zero exit")


def module_interface(text, top):
    """Return the named module's port list and body, with comments removed."""
    text = re.sub(r"//[^\n]*|/\*.*?\*/", " ", text, flags=re.S)
    module = re.search(r"\bmodule\s+" + re.escape(top) + r"\s*(?=[#(])([^;]*);", text)
    if module is None:
        raise AssertionError(f"{top}: module header not found")
    header = module[1].strip()
    if header.startswith("#"):
        params = header[1:].lstrip()
        header = params[_close_paren(params) + 1:].strip()
    if _close_paren(header) != len(header) - 1:
        raise AssertionError(f"{top}: malformed port list")
    end = re.compile(r"\bendmodule\b").search(text, module.end())
    if end is None:
        raise AssertionError(f"{top}: missing endmodule")
    return header[1:-1], text[module.end():end.start()]


def netlist_ports(netlist_text, top, direction):
    """Yosys emits bare names in its header and one direction declaration per port."""
    header, body = module_interface(netlist_text, top)
    members = {port.strip() for port in header.split(",")}
    declared = re.findall(rf"^\s*{direction}\s+(?:\[[^\]]*\]\s*)?(\w+)\s*;", body, re.M)
    return [port for port in declared if port in members]


def output_ports(netlist_text, top):
    return netlist_ports(netlist_text, top, "output")


def input_ports(netlist_text, top):
    return netlist_ports(netlist_text, top, "input")


def datapath_observable(netlist_text, top):
    """False when `block_done` is the only output (datapath pruned, #580)."""
    return bool(set(output_ports(netlist_text, top)) - {"block_done"})


def inputs_preserved(netlist_text, top, declared):
    """Require a nonempty RTL input list and every name to be an input of top."""
    return bool(declared) and set(declared) <= set(input_ports(netlist_text, top))


def rtl_input_ports(rtl_text, top):
    """Read this corpus's ANSI ports, requiring every comma-separated entry to parse."""
    header, _ = module_interface(rtl_text, top)
    direction, names = None, []
    for item in header.split(","):
        port = re.fullmatch(
            r"\s*(?:(input|output|inout)\b\s*(?:(?:logic|wire|reg)\b\s*)?"
            r"(?:signed\b\s*)?(?:\[[^\]]+\]\s*)*)?"
            r"(?!(?:input|output|inout|logic|wire|reg|signed)\b)([A-Za-z_][\w$]*)\s*(?:\[[^\]]+\]\s*)*", item)
        if port is None or (port[1] is None and direction is None):
            raise AssertionError(f"{top}: unrecognized port entry {item.strip()!r}")
        direction = port[1] or direction
        if direction == "input":
            names.append(port[2])
    return names


def _close_paren(text):
    """Index of the closing parenthesis for the leading parenthesized group."""
    if not text.startswith("("):
        raise AssertionError("expected opening parenthesis in module header")
    depth = 0
    for j, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return j
    raise AssertionError("unbalanced parentheses in module header")


# Groups whose exit-0 record must show more than the sequencer. #641 adds
# galactic_core: its result words leave through the external-memory port
# (em_addr/em_req/em_we/em_wdata), so a netlist that kept only `block_done`
# would have pruned the arithmetic this group exists for. #694 adds the
# input-side leg: rf_ains34_core's pre-#514 shell kept `out_l`/`out_r` yet
# had no config/block inputs, so an exit-0 netlist here must also list every
# input port its RTL declares. A NO_VERDICT group carries no netlist and is
# skipped, so an entry is inert until it passes.
OBSERVABLE_GROUPS = ("galactic_core", "logical4_core", "rf_ains34_core",
                     "rf_bins12_core", "rf_global2_core", "rf_global34_core",
                     "rf_send34_core")

# #695: the five groups whose committed records are 1800 s timeouts, now
# carrying a pre-ABC operator census (census.md) beside the timeout record.
CENSUS_GROUPS = ("logical4_core", "rf_bins12_core", "rf_global2_core",
                 "rf_global34_core", "rf_send34_core")


def synthesis_instance_count(gid):
    """The committed `instance_count` of a group's synthesis record.

    Defined ONLY for an exit-0 record: a timeout (NO_VERDICT) has no
    report.json and therefore no instance count, no area and no cell count
    that could back a "cost reduced" or any other verdict claim.
    """
    d = BASE / gid
    rc_text = (d / "exit_status.txt").read_text().strip()
    if rc_text != "0":
        raise AssertionError(
            f"{gid}: exit status {rc_text} is a NO_VERDICT timeout record -- "
            f"no cell count, instance count or verdict may be claimed from it")
    return json.loads((d / "report.json").read_text())["instance_count"]


def check_netlist_arg(entry):
    """The freshness argv must re-hash the committed netlist (--netlist <path>).

    Without it `klt synthesize --check` looks for the removed `out/` scratch
    netlist and reports `drifted`, so the attestation silently fails.
    """
    argv = entry["check"]["argv"]
    if "--netlist" not in argv or argv[argv.index("--netlist") + 1] != entry["path"]:
        raise AssertionError(f"{entry['path']}: freshness check lacks --netlist <committed netlist>")


class T1Item1(unittest.TestCase):
    def test_every_product_group_has_a_recorded_outcome(self):
        for g in groups():
            d = BASE / g["id"]
            if rc(g) == "0":
                self.assertTrue((d / "report.json").is_file(), g["id"])
                self.assertTrue((d / f"{g['top']}_synth.v").is_file(), g["id"])
            else:
                self.assertTrue((d / "failure.txt").read_text().strip(), g["id"])

    def test_netlists_match_reports_and_sources_are_fresh(self):
        n = 0
        for g in groups():
            if rc(g) != "0":
                continue
            n += 1
            d = BASE / g["id"]
            rep = json.loads((d / "report.json").read_text())
            net = (d / f"{g['top']}_synth.v").read_bytes()
            self.assertEqual(rep["netlist_sha256"], sha(net), g["id"])
            self.assertTrue(source_is_fresh(rep, (ROOT / g["source"]).read_bytes()), g["id"])
        self.assertGreater(n, 0)

    def test_negative_control_stale_netlist_fails_freshness(self):
        g = next(x for x in groups() if x["id"] == "control_top")
        rep = json.loads((BASE / g["id"] / "report.json").read_text())
        rtl = (ROOT / g["source"]).read_bytes()
        self.assertTrue(source_is_fresh(rep, rtl))
        self.assertFalse(source_is_fresh(rep, rtl + b"\n// edited, netlist not regenerated\n"))

    def test_pin_matches_reports(self):
        pin = json.loads((BASE / "pdk-pin.json").read_text())
        for g in groups():
            if rc(g) != "0":
                continue
            rep = json.loads((BASE / g["id"] / "report.json").read_text())
            self.assertEqual(rep["provenance"]["deck"]["content_hash"], pin["liberty"]["content_hash"])
            self.assertIn(pin["pdk"]["revision"], rep["provenance"]["pdk"]["version"])

    def test_sv2v_route_is_recorded_per_request(self):
        pin = json.loads((BASE / "pdk-pin.json").read_text())
        route = pin["sv_frontend"]
        self.assertEqual(pin["tools"]["sv2v"], "0.0.13")
        self.assertEqual(sorted(route["native_groups"] + route["sv2v_groups"]),
                         sorted(g["id"] for g in groups()))
        for g in groups():
            req = json.loads((BASE / g["id"] / "request.json").read_text())
            check_route(g["id"], req, route, rc(g))

    def test_negative_control_unrecorded_route_is_detected(self):
        req = json.loads((BASE / "rf_send34_core" / "request.json").read_text())
        route = json.loads((BASE / "pdk-pin.json").read_text())["sv_frontend"]
        self.assertIn("rf_send34_core", route["sv2v_groups"])
        # The recorded request passes the route check ...
        check_route("rf_send34_core", req, route, rc({"id": "rf_send34_core"}))
        # ... and the same request with the route stripped must FAIL it.
        stripped = {k: v for k, v in req.items() if k != "sv_frontend"}
        with self.assertRaises(AssertionError):
            check_route("rf_send34_core", stripped, route, rc({"id": "rf_send34_core"}))

    def test_committed_netlists_expose_result_ports(self):
        """#580/#694: an exit-0 record must list the result words and keep
        every input port its RTL declares."""
        for g in groups():
            gid = g["id"]
            if gid not in OBSERVABLE_GROUPS:
                continue
            d = BASE / gid
            if (d / "exit_status.txt").read_text().strip() != "0":
                continue  # NO_VERDICT groups carry no netlist
            netlist = (d / f"{gid}_synth.v").read_text()
            self.assertTrue(datapath_observable(netlist, g["top"]), gid)
            declared = rtl_input_ports((ROOT / g["source"]).read_text(), g["top"])
            self.assertTrue(inputs_preserved(netlist, g["top"], declared), gid)

    def test_negative_control_block_done_only_netlist_is_detected(self):
        pre_change = "module rf_global2_core(clk, state_reset, start_block, block_done);\n  output block_done;\n  input clk;\nendmodule\n"
        self.assertFalse(datapath_observable(pre_change, "rf_global2_core"))
        with_results = pre_change.replace("block_done);", "block_done, out_l);")
        with_results = with_results.replace("  output block_done;\n", "  output block_done;\n  output [1023:0] out_l;\n")
        self.assertTrue(datapath_observable(with_results, "rf_global2_core"))

    def test_negative_control_input_less_shell_netlist_is_detected(self):
        """#694: the pre-#514 `rf_ains34_core` netlist, as a literal fixture.

        Its header is the committed exit-0 shell's verbatim port list (three
        control inputs, `block_done`, the two result arrays): the datapath
        was constant-folded away because the config/block inputs were not
        ports. The #580 control cannot see it -- `out_l`/`out_r` satisfy that
        one -- so the input-side predicate must FAIL on it, PASS once every
        RTL-declared input is listed, and FAIL again when any one is missing.
        """
        shell = ("module rf_ains34_core(clk, state_reset, start_block, block_done, out_l, out_r);\n"
                 "  input clk;\n  input state_reset;\n  input start_block;\n"
                 "  output block_done;\n  output [1023:0] out_l;\n  output [1023:0] out_r;\n"
                 "endmodule\n")
        top = "rf_ains34_core"
        self.assertTrue(datapath_observable(shell, top))
        declared = rtl_input_ports((ROOT / "rtl/effects/rf-rf-ains34/rf_ains34_core.sv").read_text(),
                                   top)
        self.assertEqual(declared, [
            "clk", "state_reset", "start_block", "cfg_fx_bypass", "cfg_fx_disable",
            "cfg_slot3_occupied", "cfg_slot4_occupied", "cfg_slot3_reload", "cfg_slot4_reload",
            "cfg_slot3_c", "cfg_slot4_c", "in_l", "in_r", "sc_in"])
        self.assertFalse(inputs_preserved(shell, top, declared))
        self.assertFalse(inputs_preserved(shell, top, []))
        lost = [p for p in declared if p not in input_ports(shell, top)]
        self.assertEqual(len(lost), 11)
        declarations = "".join(f"  input {p};\n" for p in lost)
        body_only = shell.replace("endmodule", declarations + "endmodule")
        self.assertFalse(inputs_preserved(body_only, top, declared))
        with_inputs = body_only.replace("out_r);", f"out_r, {', '.join(lost)});")
        self.assertTrue(inputs_preserved(with_inputs, top, declared))

        other_module = with_inputs.replace("module rf_ains34_core(", "module other(")
        self.assertFalse(inputs_preserved(other_module + shell, top, declared))
        wrong_top = with_inputs.replace("input sc_in;", "output sc_in;")
        self.assertFalse(inputs_preserved(wrong_top + other_module, top, declared))
        for missing in lost:
            with self.subTest(port=missing):
                missing_header = with_inputs.replace(f", {missing}", "", 1)
                self.assertFalse(inputs_preserved(missing_header, top, declared))
                wrong_direction = with_inputs.replace(f"input {missing};", f"output {missing};")
                self.assertFalse(inputs_preserved(wrong_direction, top, declared))

    def test_negative_control_rtl_port_parser_handles_multi_name_and_array_ports(self):
        rtl = ("// module fake is named in a comment first\n"
               "module fake #(\n    parameter W = 8\n) (\n"
               "    input  logic        clk,   // clock (balanced) comment, with a comma\n"
               "    input  logic [1:0]  a, b,\n"
               "    input  logic signed [W-1:0] c [3],  // unpacked (array)\n"
               "    input  wire        d [2][0:3],\n"
               "    output logic [7:0]  y,\n"
               "    inout  wire        z\n);\n"
               "  logic not_a_port;\nendmodule\n")
        self.assertEqual(rtl_input_ports(rtl, "fake"), ["clk", "a", "b", "c", "d"])
        with self.assertRaises(AssertionError):
            rtl_input_ports(rtl, "absent")

    def test_rtl_input_ports_keep_annotated_sidechain_and_refuse_unknown_entries(self):
        top = "rf_bins12_core"
        rtl = (ROOT / "rtl/effects/rf-rf-bins12/rf_bins12_core.sv").read_text()
        original = rtl_input_ports(rtl, top)
        self.assertIn("sc_in", original)
        annotated, replacements = re.subn(r"(input\s+logic\s+sc_in\b)",
                                          r"/* sidechain, (\n */ \1", rtl)
        self.assertEqual(replacements, 1)
        self.assertEqual(rtl_input_ports(annotated, top), original)
        for bad in ("@ sc_in", "input logic sc_in ???", "input unfamiliar_type sc_in", "input logic"):
            with self.subTest(entry=bad):
                invalid = re.sub(r"input\s+logic\s+sc_in\b", bad, rtl)
                with self.assertRaisesRegex(AssertionError, "unrecognized port entry"):
                    rtl_input_ports(invalid, top)

    def test_inventory_freshness_checks_hash_the_committed_netlist(self):
        inv = json.loads((BASE / "inventory.partial.json").read_text())
        self.assertGreater(len(inv["derived"]), 0)
        for e in inv["derived"]:
            check_netlist_arg(e)
            self.assertTrue((ROOT / e["path"]).is_file(), e["path"])
        # Every attested source is a lint-manifest product source.
        srcs = {g["source"] for g in groups()}
        self.assertTrue(set(inv["sources"]) <= srcs)
        # Negative control: the pre-fix argv (no --netlist) must be rejected.
        bad = json.loads(json.dumps(inv["derived"][0]))
        i = bad["check"]["argv"].index("--netlist")
        del bad["check"]["argv"][i:i + 2]
        with self.assertRaises(AssertionError):
            check_netlist_arg(bad)

    def test_negative_control_timeout_record_yields_no_cell_count(self):
        """#695: a cell-count/verdict claim must fail on the five timeout records.

        The five #580 records are exit_status 1 with no report.json -- exactly
        the pre-change state a "cost reduced" claim would have to be made
        from. This control demonstrably bites on those records: the claim
        helper raises for every one of them, and the census files beside them
        declare themselves probes so their cell counts cannot be mistaken for
        synthesis verdicts.
        """
        for gid in CENSUS_GROUPS:
            with self.assertRaises(AssertionError):
                synthesis_instance_count(gid)
            self.assertNotEqual((BASE / gid / "exit_status.txt").read_text().strip(), "0", gid)
            self.assertFalse((BASE / gid / "report.json").is_file(), gid)
            census = (BASE / gid / "census.md").read_text()
            self.assertIn("NOT item-1 evidence", census, gid)
            self.assertIn("Diagnostic probe", census, gid)
        # Positive direction (the control is not trivially raising): a real
        # exit-0 record still yields its instance count through the same helper.
        self.assertIsInstance(synthesis_instance_count("reverb1_core"), int)

    def test_block_manifest_does_not_claim_item1_while_groups_blocked(self):
        blocked = [g["id"] for g in groups() if rc(g) != "0"]
        ev = json.loads((ROOT / "signoff" / "block-manifest.json").read_text())["evidence"]
        if blocked:
            self.assertNotIn("1", ev, f"item 1 cited while BLOCKED: {blocked}")


if __name__ == "__main__":
    unittest.main()
