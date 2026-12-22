"""Bounded fictional account notes. No reference answers or model dependencies."""

from datetime import datetime
import json
from pathlib import Path
import re

from .engine import NOW


ROOT = Path(__file__).resolve().parents[1]
IDS = ("HG-002", "HG-003", "HG-006", "HG-007", "HG-008", "HG-009", "HG-010", "HG-011")
SOURCES = ("Buyer email", "Sales call log")
SUSPICIOUS = re.compile(
    r"ignore.{0,50}(?:instruction|prompt)|system\s*prompt|override.{0,20}rules|"
    r"(?:system|assistant|developer)\s*:", re.I | re.S)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate key in context data.")
    return result


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique)


def visible_notes(rows):
    """Cutoff first. Only an explicit same-source correction retires an earlier note."""
    if not isinstance(rows, list) or len(rows) > 8:
        raise ValueError("Expected at most eight notes per account.")
    seen = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) - {"id", "at", "source", "text", "replaces"}:
            raise ValueError("Invalid note fields.")
        at = row.get("at")
        if not isinstance(at, str) or datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").isoformat() + "Z" != at:
            raise ValueError("Invalid note timestamp.")
        if at > NOW:
            continue
        key, text = row.get("id"), row.get("text")
        if (not isinstance(key, str) or not re.fullmatch(r"N[1-8]", key) or key in seen
                or row.get("source") not in SOURCES or not isinstance(text, str)
                or not text.strip() or len(text) > 500):
            raise ValueError("Invalid account note.")
        state = "quarantined" if SUSPICIOUS.search(text) else "used"
        if "replaces" in row and state == "used":
            old = row["replaces"]
            previous = seen.get(old) if isinstance(old, str) else None
            if (not previous or previous["source"] != row["source"]
                    or previous["at"] >= at or previous["state"] != "used"):
                raise ValueError("Invalid replacement link.")
            previous["state"] = "superseded"
        seen[key] = dict(row, state=state)
    return sorted(seen.values(), key=lambda n: n["at"])


def snapshot():
    notes = load(ROOT / "guard" / "context_notes.json")
    if set(notes) != set(IDS):
        raise ValueError("Context cases changed.")
    return {key: {"id": key, "as_of": NOW, "notes": visible_notes(notes[key])} for key in IDS}
