"""Read only synthetic observations. References are opened by the scorer separately."""

import hashlib
import json
from datetime import datetime
from pathlib import Path

from guard.engine import NOW


ROOT = Path(__file__).resolve().parent
IDS = tuple(f"HG-{n}" for n in range(101, 137))


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Repeated JSON key: {key}")
        obj[key] = value
    return obj


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)


def digest(value):
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _instant(clock):
    if datetime.strptime(clock, "%H:%M:%S").strftime("%H:%M:%S") != clock:
        raise ValueError(f"Invalid time: {clock}")
    return NOW[:11] + clock + "Z"


def _histories(data):
    # Ignore names, IDs, amounts, notes and arrivals beyond the cutoff.
    streams = {deal["id"]: [] for deal in data["deals"]}
    for d in data["deliveries"]:
        if d["at"] <= NOW:
            streams[d["deal_id"]].append((d["target"], d["at"], d["version"], d["stage"]))
    for deal in data["deals"]:
        events = sorted(streams[deal["id"]], key=lambda event: event[:2])
        yield deal["updated"], deal["version"], tuple(events)


def inputs():
    rows = load(ROOT / "cases.json")
    if [row["id"] for row in rows] != list(IDS):
        raise ValueError("Expected each holdout ID exactly once in numerical order.")
    data = {"deals": [], "deliveries": []}
    for row in rows:
        case_id = row["id"]
        if set(row) != {"id", "sold", "version", "deliveries"}:
            raise ValueError(f"Unexpected input fields for {case_id}")
        sold = _instant(row["sold"])
        if sold > NOW:
            raise ValueError(f"Future sale: {case_id}")
        data["deals"].append(dict(id=case_id, name=case_id, owner="Demo", region="Test",
                                  amount=0, version=row["version"], updated=sold))
        for target, at, version, stage in row["deliveries"]:
            data["deliveries"].append(dict(deal_id=case_id, target=target, at=_instant(at),
                                           version=version, stage=stage, detail="Delivery"))
    development = load(ROOT.parent / "fixtures.json")
    histories = set(_histories(data))
    if len(histories) != len(IDS) or histories.intersection(_histories(development)):
        raise ValueError("Repeated history or overlap with development data.")
    return data
