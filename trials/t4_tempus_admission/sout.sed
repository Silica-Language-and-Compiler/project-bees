# A runtime report of an actor's end (=== Silica Actor Failure === to its End line) is read as one block and printed as it
# is: no report is removed (the one that was, the :normal end of the verifier actor of tempus/1, cannot occur: that
# actor is gone). Removed: the runtime's root-actor line and empty lines outside such a block.
/^=== Silica Actor Failure ===$/{
:a
N
/=== End Silica Actor Failure ===$/!ba
}
/^\[silica\] root actor exited \(no supervisor\)$/d
/^$/d
