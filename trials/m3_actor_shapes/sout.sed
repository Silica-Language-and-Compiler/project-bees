# The runtime writes "[silica] root actor exited (no supervisor)" on stderr when an unsupervised actor ends: in link_death
# at most once for two such actors, and at varying places among the reporter lines, sometimes inside one
# (development-plan/silica-defects.md, 2026-12-10, SD-34). The notice is dropped; a line it leaves empty is deleted.
s/\[silica\] root actor exited \(no supervisor\)//
t notice
b
:notice
/^$/d
