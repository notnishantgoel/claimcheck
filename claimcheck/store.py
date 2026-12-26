"""SQLite storage: claims, reviewer decisions, learned wordings and an append-only log."""
import json
import sqlite3
from datetime import UTC, datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (id INTEGER PRIMARY KEY, filename TEXT, bill TEXT, cover TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS decisions (claim_id INTEGER, target TEXT, decision TEXT, PRIMARY KEY (claim_id, target));
CREATE TABLE IF NOT EXISTS learned (wording TEXT PRIMARY KEY, category TEXT, claim_id INTEGER);
CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY, claim_id INTEGER, at TEXT, who TEXT, event TEXT);
"""


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def add_claim(self, filename, bill, cover):
        with self.db:
            return self.db.execute("INSERT INTO claims (filename, bill, cover, created) VALUES (?,?,?,?)",
                                   (filename, json.dumps(bill), json.dumps(cover), _now())).lastrowid

    def claim(self, claim_id):
        return self.db.execute("SELECT * FROM claims WHERE id=?", (claim_id,)).fetchone()

    def claims(self):
        return self.db.execute("SELECT * FROM claims ORDER BY id DESC").fetchall()

    def decide(self, claim_id, target, decision):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO decisions VALUES (?,?,?)", (claim_id, target, json.dumps(decision)))

    def decisions(self, claim_id):
        rows = self.db.execute("SELECT target, decision FROM decisions WHERE claim_id=?", (claim_id,))
        return {row["target"]: json.loads(row["decision"]) for row in rows}

    def learn(self, wording, category, claim_id):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO learned VALUES (?,?,?)", (wording.lower(), category, claim_id))

    def forget(self, wording):
        with self.db:
            self.db.execute("DELETE FROM learned WHERE wording=?", (wording.lower(),))

    def learned(self, before_claim=None):
        """Wordings learned on other claims, so a claim's own result changes only by its own decisions."""
        rows = self.db.execute("SELECT * FROM learned WHERE ? IS NULL OR claim_id < ?", (before_claim, before_claim))
        return {row["wording"]: row["category"] for row in rows}

    def write_log(self, claim_id, who, event):
        with self.db:
            self.db.execute("INSERT INTO log (claim_id, at, who, event) VALUES (?,?,?,?)", (claim_id, _now(), who, event))

    def log(self, claim_id):
        return [dict(row) for row in self.db.execute("SELECT at, who, event FROM log WHERE claim_id=? ORDER BY id", (claim_id,))]


def _now():
    return datetime.now(UTC).isoformat(timespec="seconds")
