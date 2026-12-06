"""
Database Recovery Management (simple base project)
---------------------------------------------------
Simulates a tiny key-value database with:
  * Write-Ahead Logging (WAL)      -> every change is logged BEFORE it is applied
  * Transactions                   -> BEGIN / WRITE / COMMIT / ABORT
  * Checkpoints                    -> flush memory to disk, shorten recovery
  * Crash simulation               -> memory (buffer) is lost, disk + log survive
  * Recovery (REDO + UNDO)         -> committed work is redone, uncommitted undone

Files created in the working folder:
  disk_data.json  -> the "disk" copy of the database
  wal.log         -> the write-ahead log (one JSON record per line)

Run:  python database_recovery.py          (interactive menu)
      python database_recovery.py demo     (automatic demonstration)
"""
import json
import os
import sys

DATA_FILE = "disk_data.json"
LOG_FILE = "wal.log"


class RecoverableDB:
    def __init__(self):
        self.disk = self._load_disk()     # persistent state
        self.memory = dict(self.disk)     # volatile buffer (lost on crash)
        self.active = set()               # running transactions
        self.crashed = False

    # ---------- low level helpers ----------
    def _load_disk(self):
        if os.path.exists(DATA_FILE):
            with open(DATA_FILE) as f:
                return json.load(f)
        return {}

    def _flush_disk(self):
        with open(DATA_FILE, "w") as f:
            json.dump(self.memory, f, indent=2)
        self.disk = dict(self.memory)

    def _log(self, record):
        with open(LOG_FILE, "a") as f:
            f.write(json.dumps(record) + "\n")
            f.flush()
            os.fsync(f.fileno())          # force log to stable storage

    def _read_log(self):
        if not os.path.exists(LOG_FILE):
            return []
        with open(LOG_FILE) as f:
            return [json.loads(line) for line in f if line.strip()]

    def _check_up(self):
        if self.crashed:
            raise RuntimeError("System is down. Run recovery first.")

    # ---------- transaction operations ----------
    def begin(self, tid):
        self._check_up()
        self.active.add(tid)
        self._log({"type": "BEGIN", "tid": tid})
        print(f"[{tid}] BEGIN")

    def write(self, tid, key, value):
        self._check_up()
        if tid not in self.active:
            raise ValueError(f"{tid} is not active")
        old = self.memory.get(key)
        # WAL rule: log first, then change data
        self._log({"type": "UPDATE", "tid": tid, "key": key,
                   "old": old, "new": value})
        self.memory[key] = value
        print(f"[{tid}] WRITE {key}: {old} -> {value}")

    def commit(self, tid):
        self._check_up()
        self._log({"type": "COMMIT", "tid": tid})
        self.active.discard(tid)
        print(f"[{tid}] COMMIT")

    def abort(self, tid):
        """Rollback a transaction using the log (undo)."""
        self._check_up()
        for rec in reversed(self._read_log()):
            if rec["tid"] == tid and rec["type"] == "UPDATE":
                self._restore(rec["key"], rec["old"])
        self._log({"type": "ABORT", "tid": tid})
        self.active.discard(tid)
        print(f"[{tid}] ABORT (rolled back)")

    def _restore(self, key, old):
        if old is None:
            self.memory.pop(key, None)
        else:
            self.memory[key] = old

    # ---------- checkpoint ----------
    def checkpoint(self):
        self._check_up()
        self._flush_disk()
        self._log({"type": "CHECKPOINT", "tid": None,
                   "active": sorted(self.active)})
        print(f"[CHECKPOINT] data flushed to disk, active={sorted(self.active)}")

    # ---------- failure ----------
    def crash(self):
        """Power failure: memory vanishes, disk and log remain."""
        self.memory = {}
        self.active = set()
        self.crashed = True
        print("*** SYSTEM CRASH *** memory contents lost")

    # ---------- recovery ----------
    def recover(self):
        print("\n--- RECOVERY STARTED ---")
        self.memory = self._load_disk()
        log = self._read_log()

        # start scanning from the last checkpoint
        start = 0
        for i, rec in enumerate(log):
            if rec["type"] == "CHECKPOINT":
                start = i

        # Analysis: find committed / aborted transactions in the whole log
        status = {}
        for rec in log:
            if rec["type"] in ("BEGIN",):
                status.setdefault(rec["tid"], "ACTIVE")
            elif rec["type"] == "COMMIT":
                status[rec["tid"]] = "COMMITTED"
            elif rec["type"] == "ABORT":
                status[rec["tid"]] = "ABORTED"
        committed = {t for t, s in status.items() if s == "COMMITTED"}
        losers = {t for t, s in status.items() if s == "ACTIVE"}
        print(f"Committed: {sorted(committed)}  Uncommitted: {sorted(losers)}")

        # REDO pass: repeat updates of committed transactions
        for rec in log[start:]:
            if rec["type"] == "UPDATE" and rec["tid"] in committed:
                self.memory[rec["key"]] = rec["new"]
                print(f"REDO  [{rec['tid']}] {rec['key']} = {rec['new']}")

        # UNDO pass: roll back uncommitted transactions, newest first
        for rec in reversed(log):
            if rec["type"] == "UPDATE" and rec["tid"] in losers:
                self._restore(rec["key"], rec["old"])
                print(f"UNDO  [{rec['tid']}] {rec['key']} -> {rec['old']}")

        for t in losers:
            self._log({"type": "ABORT", "tid": t})

        self._flush_disk()
        self.crashed = False
        self.active = set()
        print("--- RECOVERY COMPLETE ---\n")

    # ---------- display ----------
    def show(self):
        print("Memory :", self.memory)
        print("Disk   :", self.disk)

    def show_log(self):
        for rec in self._read_log():
            print(rec)


def reset_files():
    for f in (DATA_FILE, LOG_FILE):
        if os.path.exists(f):
            os.remove(f)


def demo():
    reset_files()
    db = RecoverableDB()
    db.begin("T1"); db.write("T1", "A", 100); db.write("T1", "B", 200); db.commit("T1")
    db.checkpoint()
    db.begin("T2"); db.write("T2", "A", 150); db.commit("T2")       # committed, not on disk
    db.begin("T3"); db.write("T3", "B", 999)                        # never committed
    print("\nBefore crash:"); db.show()
    db.crash()
    db.recover()
    print("After recovery:"); db.show()
    print("\nExpected: A=150 (T2 redone), B=200 (T3 undone)")


def menu():
    db = RecoverableDB()
    help_text = """
Commands:
  begin T1            start a transaction
  write T1 key value  write a value
  commit T1           commit
  abort T1            rollback
  checkpoint          flush to disk + log checkpoint
  crash               simulate system failure
  recover             run recovery
  show                show memory and disk
  log                 show the log
  reset               delete data and log files
  quit
"""
    print(help_text)
    while True:
        try:
            parts = input("db> ").split()
            if not parts:
                continue
            cmd, args = parts[0].lower(), parts[1:]
            if cmd == "begin":        db.begin(args[0])
            elif cmd == "write":      db.write(args[0], args[1], int(args[2]) if args[2].lstrip('-').isdigit() else args[2])
            elif cmd == "commit":     db.commit(args[0])
            elif cmd == "abort":      db.abort(args[0])
            elif cmd == "checkpoint": db.checkpoint()
            elif cmd == "crash":      db.crash()
            elif cmd == "recover":    db.recover()
            elif cmd == "show":       db.show()
            elif cmd == "log":        db.show_log()
            elif cmd == "reset":      reset_files(); db = RecoverableDB(); print("Reset done.")
            elif cmd in ("quit", "exit"): break
            else: print(help_text)
        except (IndexError, ValueError, RuntimeError) as e:
            print("Error:", e)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "demo":
        demo()
    else:
        menu()
