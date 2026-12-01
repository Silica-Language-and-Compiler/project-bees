# node B's per-type permission specs (tools/bees_tempus_gen.py spec --tempus-node): what a peer of each type may call. On
# a tempus node only tempus_edge may be permitted anything (ruling NQ-26); a type with no line may call nothing (none
# by default). demo:secret/1 is in the MFA table and not here; demo:gone/1 is here and not in the MFA table.
type tempus_edge [{demo, [{scale, 1}, {note, 1}, {gone, 1}]}]
type tempus_bridge none
type tempus_sentinel none
