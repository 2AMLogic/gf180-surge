read_liberty /home/loom/.ciel/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu9t5v0/lib/gf180mcu_fd_sc_mcu9t5v0__tt_025C_1v80.lib
read_lef /home/loom/.ciel/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu9t5v0/techlef/gf180mcu_fd_sc_mcu9t5v0__nom.tlef
read_lef /home/loom/.ciel/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu9t5v0/lef/gf180mcu_fd_sc_mcu9t5v0.lef
read_verilog /workspace/work/2amlogic-gf180-surge-3dfbf373/.loom/worktrees/2amlogic-gf180-surge-3dfbf373/issue-804/signoff/t1-item1/ext_mem_instr/ext_mem_instr_synth.v
link_design ext_mem_instr
set_cmd_units -time ns -capacitance pF
set klt_root [get_ports -quiet clk]
if {[llength $klt_root] != 1 || ![string equal [get_full_name $klt_root] clk]} {
    error [format {cannot resolve clock port '%s'} clk]
}
create_clock -name clk -period 20.0 $klt_root
initialize_floorplan -die_area {0 0 1100 1100} -core_area {10 10 1090 1090} -site GF018hv5v_green_sc9
make_tracks
tapcell -distance 30 -tapcell_master gf180mcu_fd_sc_mcu9t5v0__filltie -endcap_master gf180mcu_fd_sc_mcu9t5v0__endcap
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDD$} -power
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDDPE$}
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDDCE$}
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDDP$}
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDDC$}
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VNW$}
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {^VSS$} -ground
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {^VSSE$}
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {^VSSC$}
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {^VPW$}
global_connect
set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {grid} -voltage_domains {CORE} -pins {Metal5}
add_pdn_stripe -grid {grid} -layer {Metal1} -width {0.9} -pitch {5.04} -offset {0.0} -followpins
add_pdn_stripe -grid {grid} -layer {Metal4} -width {4.48} -spacing {0.56} -pitch {44.8} -offset {22.4}
add_pdn_stripe -grid {grid} -layer {Metal5} -width {4.48} -pitch {89.6} -offset {44.8}
add_pdn_connect -grid {grid} -layers {Metal1 Metal4} -max_columns {5} -ongrid {Metal2 Metal3 Metal4}
add_pdn_connect -grid {grid} -layers {Metal4 Metal5}
pdngen
puts "===KLT_UNCONNECTED_SUPPLIES_BEGIN==="
proc klt_unconnected_supplies {klt_limit klt_power klt_ground} {
  set klt_open {}
  set klt_crossed {}
  foreach klt_inst [[ord::get_db_block] getInsts] {
    foreach klt_iterm [$klt_inst getITerms] {
      set klt_sig [$klt_iterm getSigType]
      if {$klt_sig ne "POWER" && $klt_sig ne "GROUND"} continue
      set klt_net [$klt_iterm getNet]
      if {$klt_net eq "NULL"} {
        set klt_list klt_open
      } else {
        if {$klt_sig eq "POWER"} {
          set klt_rail $klt_ground
        } else {
          set klt_rail $klt_power
        }
        if {[$klt_net getName] ne $klt_rail} continue
        set klt_list klt_crossed
      }
      lappend $klt_list "[$klt_inst getName]/[[$klt_iterm getMTerm] getName]"
    }
  }
  puts "KLT_UNCONNECTED_SUPPLY_COUNT [llength $klt_open]"
  foreach klt_term [lrange $klt_open 0 [expr {$klt_limit - 1}]] {
    puts "KLT_UNCONNECTED_SUPPLY $klt_term"
  }
  puts "KLT_CROSSED_SUPPLY_COUNT [llength $klt_crossed]"
  foreach klt_term [lrange $klt_crossed 0 [expr {$klt_limit - 1}]] {
    puts "KLT_CROSSED_SUPPLY $klt_term"
  }
}
if {[catch {klt_unconnected_supplies 20 {VDD} {VSS}} klt_supply_error]} {
  puts "KLT_UNCONNECTED_SUPPLIES_FAILED $klt_supply_error"
}
puts "===KLT_UNCONNECTED_SUPPLIES_END==="
report_worst_slack_metric -setup
report_tns_metric -setup
report_worst_slack_metric -hold
report_design_area_metrics
set klt_roots [dict create]
foreach clk [all_clocks] {dict set klt_roots [get_name $clk] $clk}
foreach port [list clk] {
    set clk [dict get $klt_roots $port]
    set key [binary encode hex [encoding convertto utf-8 $port]]
    utl::metric_float clock__period_ns__$key [get_property $clk period]
    utl::metric_integer clock__registers__$key [llength [all_registers -clock $clk]]
}
utl::metric_integer timing__unclocked__registers [expr {[llength [all_registers]] - [llength [all_registers -clock [all_clocks]]]}]
write_db /workspace/work/2amlogic-gf180-surge-3dfbf373/.loom/worktrees/2amlogic-gf180-surge-3dfbf373/issue-804/signoff/t1-physical/trials/ext_mem_instr/placement-density-0p45-klt-0p10p14/.klt/place-and-route/ext_mem_instr_floorplan.odb
