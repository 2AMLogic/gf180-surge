// SXT-028d routing-form core: Global FX slots 1+2 series bus (the second
// concurrent global-FX instance), reproducing the integer results of
// the frozen fixed-point model (model/effects/rf-rf-global2/
// rf_global2_model.py) exactly on every output sample and every per-
// instance checkpoint.
//
// Claim scope: this RTL is simulated with iverilog and must match the
// frozen model EXACTLY (integer equality of every output word and every
// per-instance biquad register; enforced by
// tools/compare_rtl_model_rf_global2.py). See signoff/t1-item1/rf_global2_core/RECORD.md
// for the separate synthesis and cycle measurements. This comparison makes
// no claim about any specific Surge FX algorithm's fidelity --
// "algorithm behavior stays with the per-algorithm leaves" (issue #56 scope
// note); the per-slot occupant modeled here is the synthetic TDF2 biquad
// documented in the frozen model's docstring.
//
// Structure citation (read, not copied): src/common/SurgeSynthesizer.cpp
// process() "apply global effects" block (fxslot_global1/global2 series
// chaining, fx_bypass/fx_disable gating, process_ringout threading);
// src/common/SurgeStorage.h fxslot_positions / fxb_* enum.
//
// Each slot and channel has independent TDF2 registers. A single signed
// multiplier serves both channels of both slots.
//
// Control-plane boundary: cfg_fx_bypass, cfg_fx_disable, cfg_slot{1,2}_c[5]
// (Q3.29 biquad coefficients), cfg_slot{1,2}_occupied are configuration-bus
// input ports; the per-block glob_in bit and in_l/in_r[32] (Q10.21) are
// block-I/O input ports. The instantiating module holds these inputs
// stable from start_block through block_done, when the results are valid.
//
// Original to this repository (Apache-2.0). No Surge source, tables, or
// assets are copied.
`timescale 1ns/1ps

module rf_global2_core (
    input  logic        clk,
    input  logic        state_reset,
    input  logic        start_block,
    output logic        block_done,
    // result words (promoted from internal arrays, #580): keeps the datapath
    // observable so synthesis cannot prune it as dead logic
    output logic signed [31:0] out_l [32],
    output logic signed [31:0] out_r [32],
    output logic        glob_out,
    // control-plane configuration
    input  logic [1:0]  cfg_fx_bypass,
    input  logic [15:0] cfg_fx_disable,
    input  logic        cfg_slot1_occupied,
    input  logic        cfg_slot2_occupied,
    input  logic signed [31:0] cfg_slot1_c [5],  // b0 b1 b2 a1 a2 (Q3.29)
    input  logic signed [31:0] cfg_slot2_c [5],
    // block I/O
    input  logic signed [31:0] in_l [32],
    input  logic signed [31:0] in_r [32],
    input  logic        glob_in
);

  localparam int BLOCK  = 32;
  localparam int C_FRAC = 29;                    // Q3.29 coefficients

  // b0*x is a signed 32x32 product. Adding an 80-bit state requires
  // at most 81 signed bits. Keep that entire sum for the 81x32 feedback
  // product; only the audio result is narrowed to 32 bits.
  typedef logic signed [80:0]  accum_t;
  typedef logic signed [112:0] product_t;
  localparam product_t REG_LIM = 113'sd1 <<< 79;

  localparam int FXSLOT_GLOBAL1 = 6, FXSLOT_GLOBAL2 = 7;
  logic signed [79:0] s1_reg0 [2], s1_reg1 [2];
  logic signed [79:0] s2_reg0 [2], s2_reg1 [2];

  // Only B0 through A2 consume the multiplier. Their encodings index
  // the five coefficients in the block-stable configuration ports.
  localparam logic [2:0] B0=0, B1=1, B2=2, A1=3, A2=4, IDLE=5, GATE=6, DONE=7;
  logic [2:0] st;
  logic [4:0] frame;
  logic slot, channel; // slot 0 = global1, channel 0 = left

  wire active1 = glob_in && cfg_slot1_occupied && !cfg_fx_disable[FXSLOT_GLOBAL1];
  wire active2 = glob_in && cfg_slot2_occupied && !cfg_fx_disable[FXSLOT_GLOBAL2];

  accum_t op, partial;
  wire signed [31:0] sample_word = channel ? out_r[frame] : out_l[frame];
  wire signed [79:0] reg0 = slot ? s2_reg0[channel] : s1_reg0[channel];
  wire signed [79:0] reg1 = slot ? s2_reg1[channel] : s1_reg1[channel];
  wire signed [31:0] coeff = slot ? cfg_slot2_c[st] : cfg_slot1_c[st];
  wire signed [80:0] operand = (st == A1 || st == A2) ? op : accum_t'(sample_word);
  wire signed [112:0] product = operand * coeff;

  function automatic product_t rndshift(input product_t x);
    rndshift = (x + (113'sd1 <<< (C_FRAC-1))) >>> C_FRAC;
  endfunction

  function automatic logic signed [31:0] audio_word(input accum_t x);
    product_t rounded;
    rounded = rndshift(product_t'(x));
    if (rounded > 113'sd2147483647)       audio_word = 32'sh7fff_ffff;
    else if (rounded < -113'sd2147483648) audio_word = 32'sh8000_0000;
    else                                  audio_word = rounded[31:0];
  endfunction

  wire signed [112:0] next_reg = product_t'(partial) - rndshift(product);
  wire signed [79:0] clamped_reg =
      next_reg >= REG_LIM ? 80'sh7fff_ffff_ffff_ffff_ffff :
      next_reg < -REG_LIM ? 80'sh8000_0000_0000_0000_0000 : next_reg[79:0];

  always @(posedge clk) begin
    if (state_reset) begin
      clear_state();
    end else begin
      block_done <= 1'b0;
      case (st)
        IDLE: if (start_block) st <= GATE;
        GATE: begin
          // Unloading discards that occupant's history even on a bypassed block.
          for (int ch = 0; ch < 2; ch++) begin
            if (!cfg_slot1_occupied) begin
              s1_reg0[ch] <= 0;
              s1_reg1[ch] <= 0;
            end
            if (!cfg_slot2_occupied) begin
              s2_reg0[ch] <= 0;
              s2_reg1[ch] <= 0;
            end
          end
          for (int i = 0; i < BLOCK; i++) begin
            out_l[i] <= in_l[i];
            out_r[i] <= in_r[i];
          end
          // This occupant reports ringing exactly while it has input.
          glob_out <= glob_in;
          slot <= !active1;
          frame <= 0;
          channel <= 0;
          st <= cfg_fx_bypass < 2 && (active1 || active2) ? B0 : DONE;
        end
        B0: begin
          op <= accum_t'(product) + accum_t'(reg0);
          st <= B1;
        end
        B1: begin
          partial <= accum_t'(product) + accum_t'(reg1);
          st <= A1;
        end
        A1: begin
          if (slot) s2_reg0[channel] <= clamped_reg;
          else      s1_reg0[channel] <= clamped_reg;
          st <= B2;
        end
        B2: begin
          partial <= accum_t'(product);
          st <= A2;
        end
        A2: begin
          if (slot) s2_reg1[channel] <= clamped_reg;
          else      s1_reg1[channel] <= clamped_reg;
          if (channel) out_r[frame] <= audio_word(op);
          else         out_l[frame] <= audio_word(op);

          channel <= !channel;
          st <= B0;
          if (channel) begin
            frame <= frame + 1'b1;
            if (frame == 5'd31) begin
              if (!slot && active2) slot <= 1'b1;
              else                  st <= DONE;
            end
          end
        end
        DONE: begin
          block_done <= 1'b1;
          st <= IDLE;
        end
      endcase
`ifndef SYNTHESIS
      if ((st == A1 || st == A2) && (next_reg >= REG_LIM || next_reg < -REG_LIM))
        $fatal(1, "slot biquad reg overflow slot=%0d channel=%0d frame=%0d", slot, channel, frame);
`endif
    end
  end

  task automatic clear_state;
    st <= IDLE;
    glob_out <= 0;
    block_done <= 0;
    for (int ch = 0; ch < 2; ch++) begin
      s1_reg0[ch] <= 0;
      s1_reg1[ch] <= 0;
      s2_reg0[ch] <= 0;
      s2_reg1[ch] <= 0;
    end
  endtask

  initial clear_state();

endmodule
