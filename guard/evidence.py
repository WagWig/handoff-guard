"""Small, auditable vocabulary of findings supported by the MCP records."""

from datetime import datetime, timedelta


TARGETS = {"HubSpot": ("customer", "prospect"), "ChurnZero": ("active", "pending")}
ISSUES = {
    "late_retry": "A lower version arrived after a higher one",
    "version_ahead": "A destination version exceeds the sale version",
    "status_conflict": "Incompatible states at the same version",
    "missing": "No delivery recorded for a destination",
    "stale": "A destination is behind the sale version",
    "consistent": "Both histories match the sale",
}


class EvidenceError(ValueError):
    """The available records cannot support a reliable conclusion."""


def require(ok):
    if not ok:
        raise EvidenceError("Inconsistent or incomplete handoff evidence.")


def instant(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


class Evidence:
    """Keep data seen by the model separate from routing and free-form notes."""

    def __init__(self, case_id, detail):
        require(detail["id"] == case_id)
        self.case_id = case_id
        self.cutoff = detail["as_of"]
        self.route = detail["decision"]
        require(self.route in ("review", "repair", "wait", "clear"))
        self.crm_available = detail["has_crm_recording"]
        require(type(self.crm_available) is bool)
        sale = detail["systems"]["Salesforce"]
        self.version = sale["version"]
        require(type(self.version) is int and self.version > 0 and sale["stage"] == "closed won")
        events = detail["events"]
        require(len(events) <= 100)
        sales = [e for e in events if e["source"] == "Salesforce"]
        require(len(sales) == 1 and type(sales[0]["version"]) is int
                and sales[0]["version"] == self.version)
        self.sold = sales[0]["at"]
        self.age = instant(self.cutoff) - instant(self.sold)
        require(self.age.total_seconds() >= 0)
        self.headers = {}
        self.timeline = {}
        self.required = set()
        self.reads = {}
        self.crm = []
        for target, stages in TARGETS.items():
            arrivals = [(e["at"], e["version"]) for e in events if e["source"] == target]
            require(all(type(v) is int and v > 0 and instant(at) <= instant(self.cutoff)
                        for at, v in arrivals))
            require([at for at, _ in arrivals] == sorted(at for at, _ in arrivals))
            self.timeline[target] = arrivals
            header = detail["systems"][target]
            version, stage = header["version"], header["stage"]
            require(version is None or type(version) is int)
            require(version == max((v for _, v in arrivals), default=None))
            require((not arrivals and stage is None) or (arrivals and stage in stages))
            self.headers[target] = {"version": version, "stage": stage,
                                    "arrival_versions": [v for _, v in arrivals]}
            if version != self.version or stage != stages[0] or len(arrivals) > 1:
                self.required.add(target)
        if self.crm_available:
            self.required.add("Tryton")

    def observe(self, target, result):
        require(result["id"] == self.case_id and result["as_of"] == self.cutoff)
        if target == "Tryton":
            require(self.crm_available and result["source"] == target and result["kind"] == "recording")
            rows = result["reads"]
            require(0 < len(rows) <= 20)
            require(all(r["field"] == "sale.opportunity.state" and r["observed"] in
                        ("lead", "opportunity", "converted", "won", "lost", "cancelled")
                        for r in rows))
            self.crm = [r["observed"] for r in rows]
            return f"Recorded opportunity stages: {' → '.join(self.crm)}."
        require(target in TARGETS and result["target"] == target)
        rows = result["deliveries"]
        require([(r["at"], r["version"]) for r in rows] == self.timeline[target])
        require(all(type(r["version"]) is int and r["stage"] in TARGETS[target] for r in rows))
        if rows:
            newest = max(range(len(rows)), key=lambda i: (rows[i]["version"], i))
            require(rows[newest]["stage"] == self.headers[target]["stage"])
        self.reads[target] = [(r["version"], r["stage"]) for r in rows]
        return f"{len(rows)} deliveries in arrival order." if rows else "No delivery by the cutoff."

    def model_data(self):
        return {
            "closed_won_version": self.version,
            "expected_stages": {t: stages[0] for t, stages in TARGETS.items()},
            "highest_version_per_system": self.headers,
            "inspected_in_arrival_order": self.reads,
            "recorded_sales_stages": self.crm,
        }

    def comparison(self):
        """Supply arithmetic and chronology explicitly, without the SQL action."""
        lines, aligned = [], []
        for target, header in self.headers.items():
            version = header["version"]
            if version is None:
                lines.append(f"{target}: no deliveries recorded by the cutoff.")
                continue
            gap = version - self.version
            state = "same revision as sale"
            if gap:
                direction = "ahead" if gap > 0 else "behind"
                state = f"{direction} by {abs(gap)} revisions"
            seen = self.reads.get(target, [(version, header["stage"])])
            values = sorted({s for v, s in seen if v == version})
            if len(values) > 1:
                state += ", different statuses at the same revision"
            elif not gap and values[0] != TARGETS[target][0]:
                state += ", unexpected status at the same revision"
            elif not gap:
                state += ", versions and statuses agree"
            if seen[-1][0] < version:
                state += ", arrival order goes backwards"
            normal = not gap and values == [TARGETS[target][0]] and seen[-1][0] == version
            (aligned if normal else lines).append(f"{target}: {state}.")
        # The model is asked to explain an exception, so avoid drowning it in
        # confirmations from the other system. Keep both systems in the trace.
        return "\n".join(lines or aligned)

    @property
    def ready(self):
        checked = set(self.reads)
        if self.crm:
            checked.add("Tryton")
        return bool(self.reads) and self.required <= checked

    def _issue(self, target):
        header = self.headers[target]
        version = header["version"]
        if version is None:
            return "missing"
        if version > self.version:
            return "version_ahead"
        current = {stage for v, stage in self.reads.get(target, []) if v == version}
        if len(current) > 1:
            return "status_conflict"
        if header["arrival_versions"][-1] < version:
            return "late_retry"
        if version < self.version:
            return "stale"
        if header["stage"] != TARGETS[target][0]:
            return "status_conflict"
        return "consistent"

    def supports(self, finding):
        if not self.ready or finding not in ISSUES:
            return False
        issues = {self._issue(target) for target in TARGETS}
        hazards = issues & {"late_retry", "version_ahead", "status_conflict"}
        if hazards:
            return self.route == "review" and finding in hazards
        if issues == {"consistent"}:
            return self.route == "clear" and finding == "consistent"
        expected = "wait" if self.age < timedelta(minutes=15) else "repair"
        return self.route == expected and finding in issues - {"consistent"}

    def facts(self):
        items = []

        def cite(source, text):
            items.append({"ref": f"E{len(items) + 1}", "source": source, "text": text})

        cite("Salesforce", f"Closed won at {self.sold[11:16]} UTC, version {self.version}.")
        for target, header in self.headers.items():
            if target not in self.reads:
                cite(target, f"Latest by version: {header['stage']} v{header['version']}.")
            elif not self.reads[target]:
                cite(target, f"No delivery recorded by {self.cutoff[11:16]} UTC.")
            else:
                for (at, v), (_, stage) in zip(self.timeline[target], self.reads[target]):
                    cite(target, f"{at[11:16]} UTC · {stage} v{v}")
        if self.crm:
            cite("Tryton", "Recorded sale: " + " → ".join(self.crm) + ".")
        return items

    def describe(self, finding):
        """Render only validated field values. Never display arbitrary generated claims."""
        require(self.supports(finding))
        targets = [t for t in TARGETS if self._issue(t) == finding]
        names = " and ".join(targets)
        first = targets[0]
        versions = self.headers[first]["arrival_versions"]
        if finding == "late_retry":
            summary = (f"{first} received v{max(versions)} before v{versions[-1]}. "
                       "The event log cannot tell us which update the destination kept.")
        elif finding == "status_conflict":
            summary = f"{names} reports conflicting states for the same version. A replay could hide the conflict."
        elif finding == "version_ahead":
            summary = (f"{first} reached v{max(versions)} while the sale is at v{self.version}. "
                       "Replaying the sale could overwrite a newer update.")
        elif finding == "missing":
            summary = f"There is no delivery for {names} in the observed window."
        elif finding == "stale":
            summary = f"The highest recorded version for {names} is below sale v{self.version}."
        else:
            summary = f"Both destinations have the expected status at v{self.version}."
        if self.crm:
            summary += f" The final recorded Tryton sales stage was {self.crm[-1]}."
        due = instant(self.sold) + timedelta(minutes=15)
        next_step = {
            "wait": f"Recheck at {due:%H:%M} UTC when the 15-minute window ends.",
            "clear": "No replay indicated by the delivery histories.",
            "repair": "Ask a human to preview the affected destinations before approving a replay.",
            "review": f"Verify the saved record in {names} with the owner. Keep replay blocked.",
        }[self.route]
        limits = ["Delivery records alone cannot confirm a saved CRM field or campaign membership."]
        if self.crm:
            limits.append("The Tryton recording covers the sale only. No live HubSpot contact was read.")
        return {"finding": finding, "title": ISSUES[finding], "summary": summary,
                "next_step": next_step, "limitations": limits, "evidence": self.facts()}
