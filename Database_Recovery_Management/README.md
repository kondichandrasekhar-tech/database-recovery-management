# Database Recovery Management

A simple log-based database recovery simulation in Python (no installation needed, Python 3 only).

## Features
- Write-Ahead Logging (WAL)
- Transactions: begin, write, commit, abort
- Checkpoints
- Crash simulation
- Recovery using REDO (committed) and UNDO (uncommitted)

## How to run
    python database_recovery.py demo    # automatic demonstration
    python database_recovery.py         # interactive menu

## Interactive commands
    begin T1 | write T1 A 100 | commit T1 | abort T1
    checkpoint | crash | recover | show | log | reset | quit

## Files created at runtime
- disk_data.json : persistent database copy
- wal.log        : write-ahead log
