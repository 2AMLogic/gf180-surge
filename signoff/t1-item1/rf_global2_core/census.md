# rf_global2_core — pre-ABC operator census (#695)

**Diagnostic probe, NOT item-1 evidence.** No instance count, no area, no
netlist, no `met` claim comes from this file. The synthesis outcome is in
[the group record](RECORD.md).

## Multiplier-sharing pilot (#580, 2026-12-29)

The original and first pilot were measured with the #695 pipeline on the same host.
The baseline is `26e2c778`. The pilot RTL is `04c0279e`. Use the
[sv2v and Yosys commands](../rf_global34_core/census.md#method-and-tool-versions)
with `rtl/effects/rf-rf-global2/rf_global2_core.sv` and top `rf_global2_core`.
For the baseline, extract the same source path with `git show 26e2c778:<path>`.
Both runs used sv2v v0.0.13 with `SYNTHESIS` defined, and Yosys 0.67+post
`b8e7da6f40ae8f552c116bf6c359b07c6533e159`. The JSON round trip and
fine-section prefix through the final `opt -fast; stat` were identical.

The occupancy fix (RTL SHA-256
`5ab1a94ff529c6027c9601f1e2188d59ce4dac02f1de8e2f618f6d4feb070e9c`)
was measured with the same tool revisions and commands. Its post-`proc`
multiply shapes match the first pilot. Its single coarse operator still has
`NPRODUCTS=1`, signed 81- and 32-bit inputs and a 113-bit result.
The extra 12 generic cells bring the reduction against the original to 214,228.

| Measurement | Original | First pilot | Occupancy fix |
|---|---:|---:|---:|---:|
| Cells after `proc` | 2,005 | 1,368 | 1,520 |
| Cells after `synth -run coarse:fine` | 339 | 230 | 249 |
| Product `$macc_v2` operators at that point | 20 | 1 | 1 |
| Generic cells at ABC entry | 249,489 | 35,249 | 35,261 |

Post-`proc` multiply shapes below use A × B → Y bit widths and multiplicity.
The 32-bit index arithmetic comes from sv2v's packed representation of the
arrays and folds during coarse synthesis.

| Shape | Original | Pilot |
|---|---:|---:|
| 144 × 32 → 144 | 12 | 0 |
| 144 × 144 → 144 | 8 | 0 |
| 81 × 32 → 113 | 0 | 1 |
| 32 × 32 → 32 | 16 | 6 |

The pilot's other post-`proc` arithmetic comprises three 113-bit adds,
two 81-bit adds, six 32-bit adds, one 5-bit frame increment, one 113-bit
subtract, six 32-bit index subtracts and four 33-bit negates. The original
add/subtract inventory appears in the original measurement below.

After coarse synthesis each product operator has `NPRODUCTS=1`. The
baseline has four (32,32,C=0,Y=64), eight (32,32,C=80,Y=81) and eight
(82,32,C=115,Y=115). The pilot has one (81,32,C=0,Y=113), with both
operands signed. The retained state sums and differences are separate from
the multiplier. The first pilot removed 19 product operators and **214,240 generic
cells** (85.9%) at the input to ABC. Mapped instance counts require a
successful run of the complete Liberty mapping flow.

## Historical #695 measurement (before multiplier sharing)

Method, tool versions (sv2v v0.0.13, Yosys 0.67+post `b8e7da6f`), probe
pipeline, calibration table and ablation protocol: see
`../rf_global34_core/census.md` — the three 20-multiply `rf_*` cores are
censused with the identical pipeline, one design at a time, sequentially. The
invocations here substitute this group's paths and `-top rf_global2_core`.

### Measured census (original RTL)

**Pre-synth operator inventory** (post `hierarchy` + `proc`): 2005 cells.
`$mul` shapes — identical to `rf_global34_core` cell-for-cell:

| $mul shape (A×B→Y) | count | named construct |
|---|---|---|
| 144×32→144 | 12 | `144'(out_l[kk]) * c{0,1,2}` × 2 channel halves × 2 `biquad_step` call sites |
| 144×144→144 | 8 | `144'(c{3,4}) * op{0,1}` — widened-coefficient feedback products (`rf_global2_core.sv`, `biquad_step`) |
| 32×32→32 | 16 | 32-bit coefficient/control arithmetic |

Pre-synth add/subtract inventory (identical to `rf_global34_core`): 20
`$add_144`, 16 `$add_32`, 8 `$sub_144`, 16 `$sub_32`, 8 `$neg_33`, 2 `$add_6`.

**Fine-entry product inventory** (post full coarse section): 339 cells,
**20 product `$macc_v2`**, shapes `NPRODUCTS,A,B,C,Y`:

| shape | count |
|---|---|
| (32, 32, C=0, Y=64) | 4 |
| (32, 32, C=80, Y=81) | 8 |
| (82, 32, C=115, Y=115) | 8 |

Identical to `rf_global34_core`'s inventory. **No 144-bit product operand
survives coarse** — the widening construct does not reach ABC; every product
is reduced by Yosys's own coarse passes to its integer-exact width
(#641's refutation transfers; measured here directly).

**ABC-entry gate cells (probe-measured): 249,489** — the committed 1800 s
record derives ~249,490 for the same point; the two agree within the
derivation's approximation.

### Attribution (original RTL)

Same as `rf_global34_core` (whose in-context ablation removes 97.4 % of the
design with the 20 products): this group's cost is the arithmetic of the 20
narrow products and their consumers, not a width problem. This is the group
the #695 body quoted (`rf_global34_core.sv:253`'s `144'(c3) * op0` construct
is this core's shape too); its census shows that construct never reaches ABC
as a wide multiply. Reducing the multiply-site count is a schedule/contract
question (SXT-017, `#554`), not a width edit.
