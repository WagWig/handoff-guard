"""Reconcile synthetic handoffs and replay only approved local changes."""

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from threading import RLock

NOW = "2026-06-12T10:30:00Z"
ROOT = Path(__file__).parent
RECONCILE = (ROOT / "reconcile.sql").read_text(encoding="utf-8")

# Preserve raw deliveries, including retries. For equal timestamps show a human
# approval before the snapshots written by that approval.
TIMELINE = """
    SELECT id AS deal_id, updated AS at, 'Salesforce' AS source, version,
           'Opportunity marked closed won.' AS detail, 0 AS position
    FROM deals WHERE updated <= :now
    UNION ALL
    SELECT deal_id, at, 'Guard', version, detail, 1
    FROM approvals WHERE at <= :now
    UNION ALL
    SELECT deal_id, at, target, version, detail, seq + 1
    FROM deliveries WHERE at <= :now
    ORDER BY deal_id, at, position
"""


class Engine:
    """An isolated, fixed-time demo. Each instance starts with a clean ledger."""

    now = NOW

    def __init__(self, data=None):
        if data is None:
            data = json.loads((ROOT / "fixtures.json").read_text(encoding="utf-8"))
        self._lock = RLock()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        try:
            self.db.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
            with self.db:
                self.db.executemany(
                    "INSERT INTO deals VALUES (:id, :name, :owner, :region, :amount, :version, :updated)",
                    data["deals"],
                )
                self.db.executemany(
                    """INSERT INTO deliveries (deal_id, target, at, version, stage, detail)
                       VALUES (:deal_id, :target, :at, :version, :stage, :detail)""",
                    data["deliveries"],
                )
        except Exception:
            self.db.close()
            raise

    def close(self):
        with self._lock:
            self.db.close()

    def cases(self):
        """Include the evidence behind each decision in chronological order."""
        with self._lock:
            params = {"now": self.now}
            history = defaultdict(list)
            for row in self.db.execute(TIMELINE, params):
                event = {k: row[k] for k in ("at", "source", "detail", "version")}
                history[row["deal_id"]].append(event)

            return [
                dict(row, events=history[row["id"]], repairable=row["decision"] == "repair")
                for row in self.db.execute(RECONCILE, params)
            ]

    def _get(self, case_id):
        for case in self.cases():
            if case["id"] == case_id:
                return case
        raise KeyError(case_id)

    def review(self, case_id, version):
        """Atomically apply a human-approved repair to the simulated destinations."""
        with self._lock, self.db:
            case = self._get(case_id)
            if type(version) is not int or case["version"] != version:
                raise ValueError("Expected the current integer Salesforce version.")

            prior = self.db.execute(
                "SELECT 1 FROM approvals WHERE deal_id = ? AND version = ?",
                (case_id, version),
            ).fetchone()
            if prior and case["decision"] == "clear":
                return case
            if prior or not case["repairable"]:
                raise ValueError("This case is not eligible for a repair.")

            targets = []
            if case["marketing_version"] != version:
                targets.append(("HubSpot", "customer"))
            if case["success_version"] != version:
                targets.append(("ChurnZero", "active"))

            names = " and ".join(target for target, _ in targets)
            self.db.execute(
                "INSERT INTO approvals VALUES (?, ?, ?, ?)",
                (case_id, version, self.now, f"Human approved replay to {names}."),
            )
            for target, stage in targets:
                self.db.execute(
                    """INSERT INTO deliveries (deal_id, target, at, version, stage, detail)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (case_id, target, self.now, version, stage, f"Replay set status to {stage}."),
                )
            updated = self._get(case_id)
            if updated["decision"] != "clear":
                raise ValueError("Reconciliation failed. No changes were saved.")
            return updated
