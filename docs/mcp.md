# Inspect handoffs with MCP

The optional server takes a snapshot of the synthetic cases at startup, then closes its database connection. Dashboard actions run separately. The server has no CRM credentials, model calls, SQL interface or write tools.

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

The host can call two [read-only tools](https://py.sdk.modelcontextprotocol.io/servers/tools/).

- `list_handoffs(decision)` lists accounts marked `repair`, `review`, `wait` or `clear`.
- `explain_handoff(case_id)` returns system states, versions, the event timeline, the decision and a proposed next step.

## Try a late delivery

> List repair candidates. For HG-001, compare the stage and version in each system. Why does the latest event fail to resolve the discrepancy? Recommend one next step and leave the account unchanged.

Check that the answer identifies Cedar Labs. Salesforce marked the sale closed won at 10:02 UTC with version 8. ChurnZero shows an active customer at version 8. HubSpot's 10:27 retry still carries version 7 and leaves the account in the prospect segment.

At the 10:30 snapshot, 28 minutes have elapsed since the sale, beyond the 15-minute sync window. The suggested action is to request human approval for replaying version 8. The server cannot approve or perform a replay.
