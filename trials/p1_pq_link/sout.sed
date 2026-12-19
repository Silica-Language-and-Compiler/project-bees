# The runtime writes "[silica] root actor exited (no supervisor)" on stderr each time a link, a helper or a relay ends, and
# where those lines land among the program's own varies. The whole output is read first, then every one is removed.
:a
N
$!ba
s/\[silica\] root actor exited \(no supervisor\)\n//g
