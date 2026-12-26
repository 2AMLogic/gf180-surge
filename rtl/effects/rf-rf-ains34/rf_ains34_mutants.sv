// SXT-028i NEGATIVE-CONTROL RTL ONLY -- deliberately defective variants of
// rf_ains34_core, compiled INSTEAD of rtl/effects/rf-rf-ains34/
// rf_ains34_core.sv by tools/rf_ains34_negative_controls.py and required to
// FAIL the exact-equality check against the frozen model
// (model/effects/rf-rf-ains34/rf_ains34_model.py). A control that PASSES is
// a broken control (a finding), not a success.
//
// This file declares the SAME module name (`rf_ains34_core`) on purpose so
// that the production testbench (tb_rf_ains34.sv) and the production
// comparator drive it through exactly the same stimulus path as the real
// core -- the defect is the only difference. It is never compiled together
// with the real core, and nothing in the production flow references it.
//
// Select one defect at compile time:
//   iverilog -g2012 -DNC_SHARED_STATE ...   both insert slots POOL one
//       register set (the tb_fx_shared_line.sv "shared instead of
//       per-instance state" defect) -- must fail the dual-instance
//       checkpoint/output equality.
//   iverilog -g2012 -DNC_SWAP_ORDER ...     the ains3 -> ains4 series chain
//       is evaluated in the WRONG order (ains4 first; the reorderFx /
//       tools/ablate_fx.py permute defect) -- must fail the order-sensitive
//       equality.
//   iverilog -g2012 -DNC_TAIL_KILL ...      the stage is skipped whenever the
//       incoming block is all-zero (the plausible "nothing to do on silence"
//       optimisation that DROPS the occupant's arithmetic tail and freezes
//       its state) -- must fail the tail case's equality while remaining
//       UNDETECTED on a non-silent baseline case, which is precisely why the
//       declared tail span is a load-bearing acceptance case rather than a
//       formality.
//
// Original to this repository (Apache-2.0).
`timescale 1ns/1ps

module rf_ains34_core (
    input  logic        clk,
    input  logic        state_reset,
    input  logic        start_block,
    output logic        block_done,
    output logic signed [31:0] out_l [32],
    output logic signed [31:0] out_r [32],
    // control-plane config (per-block stimulus; Q3.29 coefficients b0 b1 b2 a1 a2)
    input  logic [1:0]  cfg_fx_bypass,
    input  logic [15:0] cfg_fx_disable,
    input  logic        cfg_slot3_occupied,
    input  logic        cfg_slot4_occupied,
    input  logic        cfg_slot3_reload,
    input  logic        cfg_slot4_reload,
    input  logic signed [31:0] cfg_slot3_c [5],
    input  logic signed [31:0] cfg_slot4_c [5],
    // block I/O (Q10.21) and the scene-A ring flag out of ains1/2
    input  logic signed [31:0] in_l [32],
    input  logic signed [31:0] in_r [32],
    input  logic        sc_in
);

  localparam int BLOCK  = 32;
  localparam int C_FRAC = 29;
  localparam logic signed [143:0] REG_LIM = 144'sd1 <<< 79;

  localparam logic [1:0] FXB_NO_FX = 2'd3;
  localparam int FXSLOT_AINS3 = 8, FXSLOT_AINS4 = 9;


  logic signed [79:0] s3_reg0 [2];
  logic signed [79:0] s3_reg1 [2];
  logic signed [79:0] s4_reg0 [2];
  logic signed [79:0] s4_reg1 [2];
  logic prev_occ3 = 1'b0;
  logic prev_occ4 = 1'b0;

  logic                sc_out;

  localparam logic [2:0] S_IDLE=0, S_CTRL=1, S_GATE=2, S_S3=3, S_S4=4, S_DONE=5;
  logic [2:0] st = S_IDLE;
  logic       running = 1'b0;
  logic [5:0] k = 6'd0;
  logic       run_s3, run_s4;
  logic       sc_cur;
`ifdef NC_TAIL_KILL
  // DEFECT (NC_TAIL_KILL) support: "is the incoming block entirely silent?"
  logic       blk_silent;
`endif

  function automatic logic signed [31:0] sat32(input logic signed [143:0] v);
    if      (v > 144'sd2147483647)  sat32 = 32'sd2147483647;
    else if (v < -144'sd2147483648) sat32 = -32'sd2147483648;
    else                            sat32 = v[31:0];
  endfunction

  function automatic logic signed [79:0] sat80(input logic signed [143:0] v);
    if      (v > (REG_LIM - 1))   sat80 = REG_LIM - 1;
    else if (v < -REG_LIM)        sat80 = -REG_LIM;
    else                          sat80 = v[79:0];
  endfunction

  function automatic logic signed [31:0] rndsat32(input logic signed [143:0] x,
                                                   input int f);
    logic signed [143:0] r;
    r = (x + (144'sd1 <<< (f-1))) >>> f;
    rndsat32 = sat32(r);
  endfunction

  function automatic logic signed [143:0] rndshift(input logic signed [143:0] x,
                                                     input int f);
    rndshift = (x + (144'sd1 <<< (f-1))) >>> f;
  endfunction

  always @(posedge clk) begin
    if (state_reset) begin
      panic_clear();
    end else begin
      block_done <= 1'b0;
      case (st)
        S_IDLE: begin
          if (start_block) begin
            running <= 1'b1;
            st      <= S_CTRL;
          end
        end

        S_CTRL: begin
          if (!cfg_slot3_occupied || !prev_occ3 || cfg_slot3_reload)
            clear_slot3();
          if (!cfg_slot4_occupied || !prev_occ4 || cfg_slot4_reload)
            clear_slot4();
          prev_occ3 <= cfg_slot3_occupied;
          prev_occ4 <= cfg_slot4_occupied;
          st <= S_GATE;
        end

        S_GATE: begin
          for (int i = 0; i < BLOCK; i++) begin
            out_l[i] <= in_l[i];
            out_r[i] <= in_r[i];
          end
`ifdef NC_TAIL_KILL
          blk_silent <= 1'b1;
          for (int i = 0; i < BLOCK; i++)
            if (in_l[i] != 32'sd0 || in_r[i] != 32'sd0) blk_silent <= 1'b0;
`endif
          if (cfg_fx_bypass == FXB_NO_FX) begin
            sc_out <= sc_in;
            st     <= S_DONE;
          end else begin
            run_s3 <= cfg_slot3_occupied && !cfg_fx_disable[FXSLOT_AINS3];
            run_s4 <= cfg_slot4_occupied && !cfg_fx_disable[FXSLOT_AINS4];
            sc_cur <= sc_in;
            k      <= 6'd0;
            st     <= S_S3;
          end
        end

`ifdef NC_SWAP_ORDER
        // DEFECT (NC_SWAP_ORDER): the series chain is evaluated ains4 FIRST,
        // then ains3 -- the slot-content permutation the wrong-order control
        // targets. Everything else is identical to the real core.
        S_S3: begin
          if (run_s4 && sc_cur) biquad_step(1, k);
          if (k == BLOCK-1) begin
            k  <= 6'd0;
            st <= S_S4;
          end else k <= k + 1'b1;
        end
        S_S4: begin
          if (run_s3 && sc_cur) biquad_step(0, k);
          if (k == BLOCK-1) begin
            sc_out <= sc_cur;
            st     <= S_DONE;
          end else k <= k + 1'b1;
        end
`elsif NC_TAIL_KILL
        // DEFECT (NC_TAIL_KILL): both stages are skipped when the incoming
        // block is silent, so the occupant's arithmetic tail is dropped and
        // its registers freeze instead of decaying.
        S_S3: begin
          if (run_s3 && sc_cur && !blk_silent) biquad_step(0, k);
          if (k == BLOCK-1) begin
            k  <= 6'd0;
            st <= S_S4;
          end else k <= k + 1'b1;
        end
        S_S4: begin
          if (run_s4 && sc_cur && !blk_silent) biquad_step(1, k);
          if (k == BLOCK-1) begin
            sc_out <= sc_cur;
            st     <= S_DONE;
          end else k <= k + 1'b1;
        end
`else
        S_S3: begin
          if (run_s3 && sc_cur) biquad_step(0, k);
          if (k == BLOCK-1) begin
            k  <= 6'd0;
            st <= S_S4;
          end else k <= k + 1'b1;
        end
        S_S4: begin
          if (run_s4 && sc_cur) biquad_step(1, k);
          if (k == BLOCK-1) begin
            sc_out <= sc_cur;
            st     <= S_DONE;
          end else k <= k + 1'b1;
        end
`endif

        S_DONE: begin
          block_done <= 1'b1;
          running    <= 1'b0;
          st         <= S_IDLE;
        end
        default: st <= S_IDLE;
      endcase
    end
  end

  task automatic biquad_step(input int slot, input logic [5:0] kk);
    logic signed [143:0] op0, nr00, nr10, op1, nr01, nr11;
    logic signed [31:0]  c0, c1, c2, c3, c4;
    if (slot == 0) begin
      c0 = cfg_slot3_c[0]; c1 = cfg_slot3_c[1]; c2 = cfg_slot3_c[2];
      c3 = cfg_slot3_c[3]; c4 = cfg_slot3_c[4];
    end else begin
      c0 = cfg_slot4_c[0]; c1 = cfg_slot4_c[1]; c2 = cfg_slot4_c[2];
      c3 = cfg_slot4_c[3]; c4 = cfg_slot4_c[4];
    end
`ifdef NC_SHARED_STATE
    // DEFECT (NC_SHARED_STATE): BOTH slots read and write ONE pooled
    // register set (s3_reg*), i.e. shared instead of per-instance state --
    // the tb_fx_shared_line.sv defect. s4_reg* is left permanently zero, so
    // the dual-instance checkpoint cannot match either.
    op0  = (144'(out_l[kk]) * c0) + s3_reg0[0];
    nr00 = (144'(out_l[kk]) * c1) + s3_reg1[0]
           - rndshift(144'(c3) * op0, C_FRAC);
    nr10 = (144'(out_l[kk]) * c2) - rndshift(144'(c4) * op0, C_FRAC);
    if (nr00 >= REG_LIM || nr00 < -REG_LIM || nr10 >= REG_LIM || nr10 < -REG_LIM)
      $fatal(1, "mutant biquad reg overflow (L) slot=%0d k=%0d", slot, kk);
    s3_reg0[0] = sat80(nr00); s3_reg1[0] = sat80(nr10);
    out_l[kk] = rndsat32(op0, C_FRAC);
    op1  = (144'(out_r[kk]) * c0) + s3_reg0[1];
    nr01 = (144'(out_r[kk]) * c1) + s3_reg1[1]
           - rndshift(144'(c3) * op1, C_FRAC);
    nr11 = (144'(out_r[kk]) * c2) - rndshift(144'(c4) * op1, C_FRAC);
    if (nr01 >= REG_LIM || nr01 < -REG_LIM || nr11 >= REG_LIM || nr11 < -REG_LIM)
      $fatal(1, "mutant biquad reg overflow (R) slot=%0d k=%0d", slot, kk);
    s3_reg0[1] = sat80(nr01); s3_reg1[1] = sat80(nr11);
    out_r[kk] = rndsat32(op1, C_FRAC);
`else
    op0  = (144'(out_l[kk]) * c0)
           + (slot == 0 ? s3_reg0[0] : s4_reg0[0]);
    nr00 = (144'(out_l[kk]) * c1) + (slot == 0 ? s3_reg1[0] : s4_reg1[0])
           - rndshift(144'(c3) * op0, C_FRAC);
    nr10 = (144'(out_l[kk]) * c2) - rndshift(144'(c4) * op0, C_FRAC);
    if (nr00 >= REG_LIM || nr00 < -REG_LIM || nr10 >= REG_LIM || nr10 < -REG_LIM)
      $fatal(1, "mutant biquad reg overflow (L) slot=%0d k=%0d", slot, kk);
    if (slot == 0) begin s3_reg0[0] = sat80(nr00); s3_reg1[0] = sat80(nr10); end
    else           begin s4_reg0[0] = sat80(nr00); s4_reg1[0] = sat80(nr10); end
    out_l[kk] = rndsat32(op0, C_FRAC);
    op1  = (144'(out_r[kk]) * c0)
           + (slot == 0 ? s3_reg0[1] : s4_reg0[1]);
    nr01 = (144'(out_r[kk]) * c1) + (slot == 0 ? s3_reg1[1] : s4_reg1[1])
           - rndshift(144'(c3) * op1, C_FRAC);
    nr11 = (144'(out_r[kk]) * c2) - rndshift(144'(c4) * op1, C_FRAC);
    if (nr01 >= REG_LIM || nr01 < -REG_LIM || nr11 >= REG_LIM || nr11 < -REG_LIM)
      $fatal(1, "mutant biquad reg overflow (R) slot=%0d k=%0d", slot, kk);
    if (slot == 0) begin s3_reg0[1] = sat80(nr01); s3_reg1[1] = sat80(nr11); end
    else           begin s4_reg0[1] = sat80(nr01); s4_reg1[1] = sat80(nr11); end
    out_r[kk] = rndsat32(op1, C_FRAC);
`endif
  endtask

  task automatic clear_slot3;
    integer ri;
    begin
      for (ri = 0; ri < 2; ri++) begin
        s3_reg0[ri] <= 80'sd0;
        s3_reg1[ri] <= 80'sd0;
      end
    end
  endtask

  task automatic clear_slot4;
    integer ri;
    begin
      for (ri = 0; ri < 2; ri++) begin
        s4_reg0[ri] <= 80'sd0;
        s4_reg1[ri] <= 80'sd0;
      end
    end
  endtask

  task automatic panic_clear;
    integer ri;
    begin
      st      <= S_IDLE;
      running <= 1'b0;
      k       <= 6'd0;
      run_s3  <= 1'b0;
      run_s4  <= 1'b0;
      sc_cur     <= 1'b0;
      sc_out     <= 1'b0;
      block_done <= 1'b0;
      for (ri = 0; ri < 2; ri++) begin
        s3_reg0[ri] <= 80'sd0;
        s3_reg1[ri] <= 80'sd0;
        s4_reg0[ri] <= 80'sd0;
        s4_reg1[ri] <= 80'sd0;
      end
    end
  endtask

  initial panic_clear();

  // A mutant compiled with NO defect selected would behave exactly like the
  // real core and report a spurious CONTROL-OK. Refuse to simulate instead.
`ifndef NC_SHARED_STATE
`ifndef NC_SWAP_ORDER
`ifndef NC_TAIL_KILL
  initial $fatal(1, "rf_ains34_mutants.sv compiled with no defect selected: use -DNC_SHARED_STATE, -DNC_SWAP_ORDER or -DNC_TAIL_KILL");
`endif
`endif
`endif

endmodule
