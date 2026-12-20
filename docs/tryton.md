# Read a local CRM after a late delivery

Drift Orchard (HG-009) has a closed sale and an older marketing event that arrived late. One question is whether sales actually recorded a win. A second is whether marketing has a customer. The Tryton scenario checks the first question. The [HubSpot test connector](hubspot.md) checks the second separately.

## Reproduce the run

Use a fresh Python 3.13 environment, the version used for this walkthrough. From the repository root run the following commands.

```sh
python -m venv .venv
# PowerShell
.venv\Scripts\Activate.ps1
# Bash or zsh
# source .venv/bin/activate
python -m pip install -r requirements-tryton.txt
python -m guard.tryton_demo
```

The command starts an in-process [Tryton Sales Opportunity module](https://docs.tryton.org/latest/modules-sale-opportunity/) with its accounting dependencies in an empty SQLite memory database. Give it time to initialize. It uses the [Proteus client](https://docs.tryton.org/latest/client-library/) and Tryton's scenario helpers. No existing ERP installation or sign-in is needed. The CRM database disappears when the command exits. On Windows, Tryton may report the host time zone. The comparison uses stage names only.

Use `python -m guard.tryton_demo --serve` to display a fresh run in the **CRM check** tab. Open the loopback URL printed by the server. The browser shows the four recorded steps from startup. Refreshing the tab does not execute the sales workflow again. Stop the server with Ctrl+C.

The synthetic driver creates one company contact, one salesperson and a lead for the bundled deal. It advances the lead, converts it to a sale, quotes the subscription and confirms the order. The observation code performs a new model query using the record ID and the case reference after each transition. It never assigns the opportunity state directly.

| Business action | State returned by Tryton | Matches the closed sale? |
| --- | --- | --- |
| Create lead | `lead` | No |
| Qualify | `opportunity` | No |
| Convert and quote | `converted` | No |
| Confirm sale | `won` | Yes |

A converted opportunity can still be an unconfirmed quote. These deliberate, sequential mismatches exercise the check. They are not estimates of error rates. A confirmed sale does not certify the contact's lifecycle stage or prove which event a different system processed. The queue keeps the handoff under review and no repair is permitted.

## Reproduce the evidence

- [Recorded output](tryton-run.json) contains the four field checks for a synthetic deal, without raw records or account identifiers.
- Run `python -m unittest discover -s tests -p test_tryton_demo.py -v` to compare a fresh CRM run with the recording. The optional test skips when Tryton is absent.
- To intentionally refresh the recording, run `python -m guard.tryton_demo --record` and then `python -m guard --export`. Inspect the changes before committing.

Run the scenario as its own command. The setup restricts Tryton to a disposable in-memory database before activating modules. It does not accept a database address, credentials or a data import.
