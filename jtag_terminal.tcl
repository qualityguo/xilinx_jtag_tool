#============================================================
# JTAG Terminal Script
# Usage:
#   xsct jtag_terminal.tcl <platform>          (all cores)
#   xsct jtag_terminal.tcl <platform> <core_id> (single core)
#============================================================

set platform [lindex $argv 0]
set core_id [lindex $argv 1]

# ── Platform config ──
if {$platform eq "zynq"} {
    set ALL_FILTERS [list {name =~ "*A9*#0"} {name =~ "*A9*#1"}]
    set CORE_TYPE "Cortex-A9"
} elseif {$platform eq "zynqmp"} {
    set ALL_FILTERS [list {name =~ "*A53*#0"} {name =~ "*A53*#1"} {name =~ "*A53*#2"} {name =~ "*A53*#3"}]
    set CORE_TYPE "Cortex-A53"
} else {
    puts "Usage: xsct jtag_terminal.tcl <zynq|zynqmp> \[core_id\]"
    exit 1
}

set max_core [expr {[llength $ALL_FILTERS] - 1}]

# ── Single-core mode (for GUI) ──
if {$core_id ne ""} {
    if {$core_id < 0 || $core_id > $max_core} {
        puts "Error: core_id $core_id out of range for $platform (0-$max_core)"
        exit 1
    }

    set filter [lindex $ALL_FILTERS $core_id]
    set CORE_NAME "$CORE_TYPE Core$core_id"

    set HOST "127.0.0.1"
    set PORT "3121"

    puts "Connecting to hw_server $HOST:$PORT ..."
    if {[catch {connect -url TCP:$HOST:$PORT} result]} {
        puts "Error: connect failed - $result"
        exit 1
    }
    puts "Connected."

    puts "Selecting $CORE_NAME ..."
    if {[catch {targets -set -filter $filter} result]} {
        puts "Error: select failed - $result"
        exit 1
    }
    puts "$CORE_NAME selected."

    puts "Starting JTAG terminal for $CORE_NAME ..."
    after 1000
    if {[catch {jtagterminal -socket} port]} {
        puts "Error: jtagterminal failed - $port"
        exit 1
    }
    puts "SOCKET_PORT:$port"
    while {1} { after 2000 }
}

# ── All-cores mode (backward compat for run_xsct.bat) ──
set HOST "127.0.0.1"
set PORT "3121"

puts "Connecting to hw_server $HOST:$PORT ..."
if {[catch {connect -url TCP:$HOST:$PORT} result]} {
    puts "Error: connect failed - $result"
    exit 1
}
puts "Connected."

puts "\nAvailable targets:"
targets

set terminal_pids {}
for {set i 0} {$i <= $max_core} {incr i} {
    set filter [lindex $ALL_FILTERS $i]
    set core_name "$CORE_TYPE Core$i"

    puts "\nSelecting target $i: $filter"
    if {[catch {targets -set -filter $filter} result]} {
        puts "Error: $core_name failed - $result"
        continue
    }
    puts "$core_name selected."

    set before_pids {}
    catch {
        set before_list [split [exec tasklist /fi "imagename eq tclsh85t.exe" /fo csv /nh] "\n"]
        foreach line $before_list {
            if {[regexp {tclsh85t.exe","(\d+)"} $line -> pid]} {
                lappend before_pids $pid
            }
        }
    }

    puts "Starting JTAG terminal for $core_name ..."
    after 1000
    jtagterminal -start
    after 1000

    set new_pid {}
    catch {
        set after_list [split [exec tasklist /fi "imagename eq tclsh85t.exe" /fo csv /nh] "\n"]
        foreach line $after_list {
            if {[regexp {tclsh85t.exe","(\d+)"} $line -> pid]} {
                if {[lsearch -exact $before_pids $pid] == -1 && [lsearch -exact $terminal_pids $pid] == -1} {
                    set new_pid $pid
                    break
                }
            }
        }
    }

    if {$new_pid ne ""} {
        lappend terminal_pids $new_pid
        puts "$core_name terminal started (PID: $new_pid)"
    } else {
        puts "Warning: could not detect $core_name terminal process"
    }
    after 500
}

puts "\n=========================================="
puts "Started [llength $terminal_pids] JTAG terminals:"
for {set i 0} {$i < [llength $terminal_pids]} {incr i} {
    puts "  $CORE_TYPE Core$i: PID [lindex $terminal_pids $i]"
}
puts "==========================================\n"

if {[llength $terminal_pids] > 0} {
    puts "Monitoring terminal processes..."
    while {1} {
        after 2000
        set all_closed 1
        foreach pid $terminal_pids {
            set result [catch {exec tasklist /fi "PID eq $pid" /nh} output]
            if {$result == 0 && ![string match "*No tasks*" $output]} {
                set all_closed 0
            }
        }
        if {$all_closed} break
    }
    puts "\nAll JTAG terminals closed."
} else {
    puts "Warning: no terminals started"
}
puts "Script finished."
