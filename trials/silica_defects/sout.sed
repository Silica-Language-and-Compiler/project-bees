# SD-59: the mutual tail-call probe faults in either half of the ping/pong pair, depending on the build (999888 names
# either one); the fault itself is what the probe records, not which half.
s/sd59_tail_call_mutual_p(ing|ong)\+/sd59_tail_call_mutual_PINGPONG+/
