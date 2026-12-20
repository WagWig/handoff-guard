# Inspect handoffs with MCP

The optional server takes a snapshot of the synthetic cases at startup, then closes its database connection. Dashboard actions run separately. The server has no CRM credentials, model calls, SQL interface or write tools.

For a working client that chooses which evidence to retrieve, see the [local investigator](agent.md). It starts the server over stdio for each investigation or batch.

## Run the integration tests

From the repository root, create a virtual environment with `python -m venv .venv`. Activate it with `.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash.

```sh
python -m pip install -r requirements-mcp.txt
python -m unittest discover -s tests -p test_mcp.py -v
```

The tests launch a real [stdio client](https://py.sdk.modelcontextprotocol.io/client/transports/) and server. They skip when the optional SDK is absent.

## Connect an MCP host

Configure the host to launch the server over stdio. Use the absolute paths on your machine.

| Setting | Value |
| --- | --- |
| Working directory | Repository root |
| Command | Path to `.venv/bin/python` or `.venv\Scripts\python.exe` |
| Arguments | `["-m", "guard.mcp_server"]` |

The host can call four [read-only tools](https://py.sdk.modelcontextprotocol.io/servers/tools/).

- `list_handoffs(decision)` lists accounts marked `repair`, `review`, `wait` or `clear`.
- `explain_handoff(case_id)` returns system states, versions, the event timeline, the decision and a proposed next step. Check `has_crm_recording` to see whether the case has independent sales evidence.
- `inspect_delivery(case_id, target)` returns timestamps, versions and stages for `HubSpot` or `ChurnZero`. Events appear in arrival order, with ingestion sequence breaking ties. An empty list means no deliveries were observed by the cutoff. Duplicate events remain visible.
- `read_crm_evidence(case_id)` returns the [recorded Tryton opportunity stages](tryton-run.json) for HG-009. Other known cases return `kind: unavailable` and an empty list. The server never contacts HubSpot or runs the Tryton workflow.

All four tools identify the same frozen snapshot in `as_of`. This timestamp describes the synthetic queue. The Tryton recording is a separate exercise with no per-stage timestamps. Unknown case IDs and unsupported destinations produce tool errors.

## Investigate an out-of-order retry

> Open HG-009. Check the arrival order in HubSpot, then inspect the recorded CRM evidence. Which field still needs verification?

The 09:49 customer delivery has version 5. The 10:14 prospect retry has version 4. Sorting by business version alone would omit an important uncertainty. The recording confirms a sale in Tryton, but the contact's current lifecycle stage in HubSpot remains unknown. Keep the handoff under review.

## Try a late delivery

> List repair candidates. For HG-001, compare the stage and version in each system. Why does the latest event fail to resolve the discrepancy? Recommend one next step and leave the account unchanged.

Check that the answer identifies Cedar Labs. Salesforce marked the sale closed won at 10:02 UTC with version 8. ChurnZero shows an active customer at version 8. HubSpot's 10:27 retry still carries version 7 and leaves the account in the prospect segment.

At the 10:30 snapshot, 28 minutes have elapsed since the sale, beyond the 15-minute sync window. The suggested action is to request human approval for replaying version 8. The server cannot approve or perform a replay.
