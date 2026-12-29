// SXT-028d Global FX slot 2 (routing form) iverilog harness.
//
// Instantiates rf_global2_core, drives it from a per-block control-plane
// stream (rf_global2_core's config and block-I/O input ports, driven per
// block here since
// fx_bypass/fx_disable/occupied/coefficients are all exercised as per-block
// test stimulus by the negative controls, not just patch-level constants),
// and dumps per-block checkpoints + output blocks for EXACT comparison
// against the frozen model (tools/compare_rtl_model_rf_global2.py).
//
// Stimulus (emitted by tools/compare_rtl_model_rf_global2.py):
//   +CTRLFILE=<path>   15 words/block: fx_bypass, fx_disable,
//                      slot1_occupied, slot2_occupied, glob_in,
//                      slot1_c[0..4], slot2_c[0..4] (Q3.29)
//   +INFILE=<path>     64 words/block: 32 x in_l, 32 x in_r (Q10.21)
//   +NBLOCKS=n
//   +MODEL_REVISION=<sha256>  frozen model used to generate the stimulus
//   +TRACE=<path>      output: "R <sha256>", then per block "T <blk> <8 reg words> <glob_out>"
//                      then "O <blk> <32 out_l> <32 out_r>"
//   +RESETAT=<comma-separated block indices>  optional state_reset pulses
//     (issued BEFORE processing the named block; used by the tail /
//     shared-state negative controls)
//
// Original to this repository (Apache-2.0).
`timescale 1ns/1ps

module tb_rf_global2 #(
    // Replay the same timing check on the pre-sharing RTL at 26e2c778.
    parameter bit BASELINE_TIMING = 0
);

  localparam int BLOCK = 32;
  localparam int CTRL_WORDS = 15;
  localparam int IN_WORDS   = 2 * BLOCK;

  logic clk = 1'b0;
  logic state_reset = 1'b0;
  logic start_block = 1'b0;
  logic block_done;

  logic [1:0]  cfg_fx_bypass;
  logic [15:0] cfg_fx_disable;
  logic        cfg_slot1_occupied, cfg_slot2_occupied;
  logic signed [31:0] cfg_slot1_c [5];
  logic signed [31:0] cfg_slot2_c [5];
  logic signed [31:0] in_l [BLOCK];
  logic signed [31:0] in_r [BLOCK];
  logic        glob_in;

  rf_global2_core core (
    .clk(clk), .state_reset(state_reset),
    .start_block(start_block), .block_done(block_done),
    .cfg_fx_bypass(cfg_fx_bypass), .cfg_fx_disable(cfg_fx_disable),
    .cfg_slot1_occupied(cfg_slot1_occupied),
    .cfg_slot2_occupied(cfg_slot2_occupied),
    .cfg_slot1_c(cfg_slot1_c), .cfg_slot2_c(cfg_slot2_c),
    .in_l(in_l), .in_r(in_r), .glob_in(glob_in)
  );

  always #1 clk = ~clk;

  integer fd_t;
  integer b, i, nblocks;
  string ctrl_name, in_name, trace_name, model_revision;

  logic [31:0] ctrl_mem [0:1 << 20];   // flat: nblocks * CTRL_WORDS
  logic [31:0] in_mem   [0:1 << 22];   // flat: nblocks * IN_WORDS
  integer resetat;
  integer active_slots, expected_cycles, cycles;

  initial begin
    if (!$value$plusargs("CTRLFILE=%s", ctrl_name)) ctrl_name = "";
    if (!$value$plusargs("INFILE=%s", in_name)) in_name = "";
    if (!$value$plusargs("TRACE=%s", trace_name)) trace_name = "/tmp/rf_global2_trace.txt";
    if (!$value$plusargs("NBLOCKS=%d", nblocks)) nblocks = 0;
    // single optional reset-before-block index (-1 = no reset); the
    // planned negative controls need at most one reset event each.
    if (!$value$plusargs("RESETAT=%d", resetat)) resetat = -1;

    $readmemh(ctrl_name, ctrl_mem);
    $readmemh(in_name, in_mem);

    fd_t = $fopen(trace_name, "w");
    if (fd_t == 0) $fatal(1, "cannot open trace file %s", trace_name);

    if (!$value$plusargs("MODEL_REVISION=%s", model_revision))
      $fatal(1, "missing stimulus model revision");
    $fdisplay(fd_t, "R %s", model_revision);

    // power-on reset
    state_reset = 1'b1;
    @(negedge clk); @(negedge clk);
    state_reset = 1'b0;

    for (b = 0; b < nblocks; b++) begin
      if (b == resetat) begin
        $fwrite(fd_t, "X RESET %0d\n", b);
        @(negedge clk); state_reset = 1'b1;
        @(negedge clk); state_reset = 1'b0;
      end

      // config-bus / block-I/O drive (core input ports)
      cfg_fx_bypass      = ctrl_mem[b*CTRL_WORDS + 0][1:0];
      cfg_fx_disable     = ctrl_mem[b*CTRL_WORDS + 1][15:0];
      cfg_slot1_occupied = ctrl_mem[b*CTRL_WORDS + 2][0];
      cfg_slot2_occupied = ctrl_mem[b*CTRL_WORDS + 3][0];
      for (i = 0; i < 5; i++) begin
        cfg_slot1_c[i] = $signed(ctrl_mem[b*CTRL_WORDS + 5 + i]);
        cfg_slot2_c[i] = $signed(ctrl_mem[b*CTRL_WORDS + 10 + i]);
      end
      glob_in = ctrl_mem[b*CTRL_WORDS + 4][0];

      for (i = 0; i < BLOCK; i++) begin
        in_l[i] = $signed(in_mem[b*IN_WORDS + i]);
        in_r[i] = $signed(in_mem[b*IN_WORDS + BLOCK + i]);
      end

      // Already at a falling edge. The first rising edge after the
      // preceding done pulse can accept the next block.
      start_block = 1'b1;
      @(negedge clk); start_block = 1'b0;
      if (block_done !== 1'b0) $fatal(1, "unexpected done on start, block %0d", b);

      active_slots = 0;
      if (cfg_fx_bypass < 2 && glob_in) begin
        if (cfg_slot1_occupied && !cfg_fx_disable[6]) active_slots++;
        if (cfg_slot2_occupied && !cfg_fx_disable[7]) active_slots++;
      end
      expected_cycles = BASELINE_TIMING ? (cfg_fx_bypass < 2 ? 66 : 2)
                                        : 2 + active_slots * BLOCK * 2 * 5;
      for (cycles = 1; cycles <= expected_cycles; cycles++) begin
        @(negedge clk); // sample after the rising-edge nonblocking updates
        if (block_done !== (cycles == expected_cycles))
          $fatal(1, "block %0d interval %0d/%0d done=%b", b, cycles,
                 expected_cycles, block_done);
      end
      $fwrite(fd_t, "C %0d %0d\n", b, cycles-1);
      dump_checkpoint(b);
    end

    // A spurious restart can accept on the first idle edge, then take a
    // full two-slot block to pulse done. Observe the accepting edge too.
    repeat (1 + 2 + 2 * BLOCK * 2 * 5) begin
      @(negedge clk);
      if (block_done !== 1'b0) $fatal(1, "unexpected completion while idle");
    end
    $fclose(fd_t);
    $display("DONE blocks=%0d", nblocks);
    $finish;
  end

  task automatic dump_checkpoint(input integer blk);
    $fwrite(fd_t, "T %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d\n", blk,
            core.s1_reg0[0], core.s1_reg0[1], core.s1_reg1[0], core.s1_reg1[1],
            core.s2_reg0[0], core.s2_reg0[1], core.s2_reg1[0], core.s2_reg1[1],
            core.glob_out);
    $fwrite(fd_t, "O %0d", blk);
    for (i = 0; i < BLOCK; i++) $fwrite(fd_t, " %0d", core.out_l[i]);
    for (i = 0; i < BLOCK; i++) $fwrite(fd_t, " %0d", core.out_r[i]);
    $fwrite(fd_t, "\n");
  endtask

endmodule
