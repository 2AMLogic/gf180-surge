read_db /workspace/work/2amlogic-gf180-surge-3dfbf373/.loom/worktrees/2amlogic-gf180-surge-3dfbf373/issue-804/signoff/t1-physical/trials/ext_mem_instr/placement-density-0p45-klt-0p10p14/.klt/place-and-route/ext_mem_instr_floorplan.odb
read_liberty /home/loom/.ciel/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu9t5v0/lib/gf180mcu_fd_sc_mcu9t5v0__tt_025C_1v80.lib
set_cmd_units -time ns -capacitance pF
set klt_root [get_ports -quiet clk]
if {[llength $klt_root] != 1 || ![string equal [get_full_name $klt_root] clk]} {
    error [format {cannot resolve clock port '%s'} clk]
}
create_clock -name clk -period 20.0 $klt_root
place_pins -hor_layers Metal3 -ver_layers Metal2
set_wire_rc -layer Metal2
global_placement -density 0.45 -routability_driven -timing_driven -random_seed 1
estimate_parasitics -placement
repair_design
repair_timing
detailed_placement
report_worst_slack_metric -setup
report_tns_metric -setup
report_worst_slack_metric -hold
report_design_area_metrics
report_fmax_metric
report_power_metric
set klt_roots [dict create]
foreach clk [all_clocks] {dict set klt_roots [get_name $clk] $clk}
foreach port [list clk] {
    set clk [dict get $klt_roots $port]
    set key [binary encode hex [encoding convertto utf-8 $port]]
    utl::metric_float clock__period_ns__$key [get_property $clk period]
    utl::metric_integer clock__registers__$key [llength [all_registers -clock $clk]]
}
utl::metric_integer timing__unclocked__registers [expr {[llength [all_registers]] - [llength [all_registers -clock [all_clocks]]]}]
puts "===KLT_SETUP_VIOLATIONS_BEGIN==="
report_check_types -max_delay -recovery -clock_gating_setup -violators -format end
puts "===KLT_SETUP_VIOLATIONS_END==="
puts "===KLT_HOLD_VIOLATIONS_BEGIN==="
report_check_types -min_delay -removal -clock_gating_hold -violators -format end
puts "===KLT_HOLD_VIOLATIONS_END==="
write_def /workspace/work/2amlogic-gf180-surge-3dfbf373/.loom/worktrees/2amlogic-gf180-surge-3dfbf373/issue-804/signoff/t1-physical/trials/ext_mem_instr/placement-density-0p45-klt-0p10p14/.klt/place-and-route/ext_mem_instr.place.def
write_db /workspace/work/2amlogic-gf180-surge-3dfbf373/.loom/worktrees/2amlogic-gf180-surge-3dfbf373/issue-804/signoff/t1-physical/trials/ext_mem_instr/placement-density-0p45-klt-0p10p14/.klt/place-and-route/ext_mem_instr_place.odb
