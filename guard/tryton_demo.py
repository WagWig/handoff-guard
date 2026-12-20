"""Run the synthetic opportunity through a disposable Tryton CRM instance."""

import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import sys

from .verification import CASE_ID, check, handoff


def open_sandbox():
    """Use Tryton's scenario harness only in this dedicated CLI process."""
    if "trytond" in sys.modules or "proteus" in sys.modules:
        raise RuntimeError("Run the sandbox in a fresh Python process.")
    for key in list(os.environ):
        if key.startswith(("TRYTOND_", "DB_CACHE")):
            del os.environ[key]
    os.environ.update(DB_NAME=":memory:", TRYTOND_DATABASE_URI="sqlite://", TZ="UTC")

    from trytond import backend, config

    if backend.name != "sqlite" or config.get("database", "uri") != "sqlite://":
        raise RuntimeError("Only in-memory SQLite is supported.")

    from trytond.tests.test_tryton import DB_NAME, DB_CACHE
    from trytond.tests.tools import activate_modules
    from trytond.modules.account.tests.tools import create_chart
    from trytond.modules.company.tests.tools import create_company

    # The test harness resets its database. Verify isolation before activation.
    if DB_NAME != ":memory:" or DB_CACHE:
        raise RuntimeError("Unsafe Tryton database configuration.")
    cfg = activate_modules("sale_opportunity", create_company, create_chart)
    if cfg.database_name != ":memory:":
        raise RuntimeError("Unexpected Tryton database.")


def read_opportunity(model, record_id):
    """Query Proteus by CRM ID and the demo's external reference on every read."""
    rows = model.find([("id", "=", record_id), ("description", "=", CASE_ID)], limit=2)
    if len(rows) != 1:
        raise ValueError("Could not identify the synthetic opportunity.")
    return check("Tryton", rows[0].state)


def run_scenario():
    """Only this scenario driver creates records. The reader above cannot fix them."""
    case = handoff()
    open_sandbox()
    from proteus import Model
    from trytond.modules.account_invoice.tests.tools import create_payment_term

    party = Model.get("party.party")
    employee = Model.get("company.employee")
    opportunity = Model.get("sale.opportunity")

    buyer = party(name=case["name"])
    buyer.save()
    rep = party(name=case["owner"])
    rep.save()
    owner = employee(party=rep)
    owner.save()
    term = create_payment_term()
    term.save()

    deal = opportunity(description=case["id"])
    deal.save()
    reads = [read_opportunity(opportunity, deal.id)]

    deal.party = buyer
    deal.address, = buyer.addresses
    deal.payment_term = term
    deal.amount = Decimal(case["amount"])
    deal.employee = owner
    deal.click("opportunity")
    reads.append(read_opportunity(opportunity, deal.id))

    sale, = deal.click("convert")
    item = sale.lines.new()
    item.description = "Annual subscription"
    item.quantity = 1
    item.unit_price = Decimal(case["amount"])
    sale.click("quote")
    reads.append(read_opportunity(opportunity, deal.id))

    sale.click("confirm")
    reads.append(read_opportunity(opportunity, deal.id))
    return reads


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--record", action="store_true", help="Refresh the bundled CRM evidence")
    cli.add_argument("--serve", action="store_true", help="Open the results in the local dashboard")
    cli.add_argument("--port", type=int, default=8787)
    args = cli.parse_args()
    if args.serve:
        print("Starting an isolated Tryton CRM and checking the stored opportunity...", flush=True)
    try:
        reads = run_scenario()
    except ImportError as exc:
        cli.error(f"{exc}. Install requirements-tryton.txt in a fresh virtual environment.")
    report = json.dumps(reads, indent=2)
    if args.record:
        path = Path(__file__).resolve().parents[1] / "docs" / "tryton-run.json"
        path.write_text(report + "\n", encoding="utf-8", newline="\n")
    if not args.serve:
        print(report)
        return
    from .site import DemoServer
    with DemoServer(args.port, crm_reads=reads) as server:
        print(f"Review the four CRM reads at {server.origin}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
