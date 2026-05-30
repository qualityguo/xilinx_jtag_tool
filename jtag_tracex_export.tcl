# jtag_tracex_export.tcl
# Export a memory array from a target core to a binary .trx file via JTAG.
#
# Usage:
#   xsct jtag_tracex_export.tcl <platform> <core_id> <array_name> <output_path>
#
# Arguments:
#   platform    - "zynq" or "zynqmp"
#   core_id     - integer: 0-1 for zynq, 0-3 for zynqmp
#   array_name  - name of the C symbol to read (e.g. "g_trace_buffer")
#   output_path - full path for the output .trx file

# --- Parse command-line arguments ---
set platform  [lindex $argv 0]
set core_id   [lindex $argv 1]
set array_name [lindex $argv 2]
set output_path [lindex $argv 3]

# --- Validate argument count ---
if {[llength $argv] < 4} {
    puts "Error: expected 4 arguments (platform, core_id, array_name, output_path)"
    puts "Usage: xsct jtag_tracex_export.tcl <zynq|zynqmp> <core_id> <array_name> <output_path>"
    exit 1
}

# --- Validate platform and determine target filter ---
if {$platform eq "zynq"} {
    if {$core_id < 0 || $core_id > 1} {
        puts "Error: core_id must be 0 or 1 for zynq, got $core_id"
        exit 1
    }
    set TARGET_FILTER [subst {name =~ "*A9*#$core_id"}]
} elseif {$platform eq "zynqmp"} {
    if {$core_id < 0 || $core_id > 3} {
        puts "Error: core_id must be 0-3 for zynqmp, got $core_id"
        exit 1
    }
    set TARGET_FILTER [subst {name =~ "*A53*#$core_id"}]
} else {
    puts "Error: unsupported platform '$platform', expected 'zynq' or 'zynqmp'"
    puts "Usage: xsct jtag_tracex_export.tcl <zynq|zynqmp> <core_id> <array_name> <output_path>"
    exit 1
}

# --- Connect to hw_server ---
set HOST "127.0.0.1"
set PORT "3121"

puts "Connecting to hw_server $HOST:$PORT ..."
if {[catch {connect -url TCP:$HOST:$PORT} result]} {
    puts "Error: connect failed - $result"
    exit 1
}
puts "Connected."

# --- Select the target core ---
puts "Selecting target core $core_id ..."
if {[catch {targets -set -filter $TARGET_FILTER} result]} {
    puts "Error: select target failed - $result"
    exit 1
}
puts "Target selected."

# --- Read symbol info ---
puts "Reading symbol $array_name ..."
if {[catch {set print_result [print -dict -defs $array_name]} result]} {
    puts "Error: failed to read symbol '$array_name' - $result"
    exit 1
}

set props [lindex $print_result 1]
set addr [dict get $props addr]
set size_bytes [dict get $props size]
set word_cnt [expr {$size_bytes / 4}]

puts "Symbol: $array_name, addr=$addr, size=$size_bytes bytes, words=$word_cnt"

# --- Export binary data ---
puts "Exporting to $output_path ..."
if {[catch {mrd -bin -file $output_path $addr $word_cnt} result]} {
    puts "Error: memory read failed - $result"
    exit 1
}

puts "Export complete. Size: $size_bytes bytes"
