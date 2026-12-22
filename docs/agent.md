# Investigate a handoff with a local model

Open [demo.html](../demo.html) in a browser and select **Agent investigation · HG-009**. The offline copy includes [the recorded runs](agent-runs.json) for all 12 synthetic cases. Expand **MCP calls** to inspect the checks in order.

## Why HG-009 stays in review

| Read | Observation | What it establishes |
| --- | --- | --- |
| `explain_handoff` | Salesforce closed the sale at v5. HubSpot's highest version and ChurnZero both match. | A comparison of the highest versions alone could miss a problem. |
| `inspect_delivery` for HubSpot | Customer v5 arrived at 09:49 UTC. Prospect v4 arrived at 10:14. | The last arrival carried an older version. The receiving system might have discarded it. |
| `read_crm_evidence` | The recorded Tryton opportunity went from lead to opportunity, converted and won. | The recording confirms a sale in the local CRM exercise. It says nothing about the stored HubSpot contact. |

The model proposed `late_retry`. The evidence checks accepted it. The right follow-up is to verify the saved lifecycle stage with the marketing owner. Replaying the sale stays blocked.

The dashboard keeps the recorded model choice and reconstructs the current report using the original tool selections. Under **Destination checks**, each system has a separate finding and evidence references. An overview can establish that a single delivery matches the expected state. If the model stopped without inspecting that stream, the report says so. A verified finding never hides an exception in the other system. See the [retrospective audit](../evaluation/destinations.md).

## Run a fresh investigation

Use Python 3.13 in an activated virtual environment at the repository root. Install the [MCP SDK](mcp.md) with `python -m pip install -r requirements-mcp.txt`. The investigator uses the bundled Tryton recording. A running CRM and API credentials are unnecessary.

**Terminal 1** · Use [llama.cpp b13368](https://github.com/ggml-org/llama.cpp/releases/tag/b13368) and the [Qwen2.5 1.5B Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9) file named below. Keep the binary and weights outside the repository. With `llama-server` on your path, run this command from the directory containing the model.

```sh
llama-server -m qwen2.5-1.5b-instruct-q4_k_m.gguf --alias handoff-qwen --host 127.0.0.1 --port 8941 -c 8192 -np 1 -t 4 -ngl 0 --offline --no-ui --no-agent --no-slots --no-ui-mcp-proxy --cors-origins localhost --no-cors-credentials
```

The [server](https://github.com/ggml-org/llama.cpp/blob/b13368/tools/server/README.md) provides inference only. The Python application owns the tool loop. The model file used here has SHA-256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`.

**Terminal 2** · From the repository root, run one case, inspect the review queue or start the dashboard.

```sh
python -m guard.agent HG-009
python -m guard.agent --queue review
python -m guard --agent
```

Open [the local dashboard](http://127.0.0.1:8787/) and choose **Investigate HG-009**. A fresh result says **Local run**. If inference fails, the dashboard shows an error and leaves the queue alone. Stop both servers with Ctrl+C. To change the inference port, set the server's `--port` and the Python command's `--model-port` to the same value. The model client always uses `127.0.0.1`.

## What the model decides

1. The [Python host](../guard/agent.py) opens an MCP stdio session, calls `list_handoffs` for batches and starts each case with `explain_handoff`. The prompt omits names, case IDs, free text, the SQL decision and reference labels.
2. The [model](../guard/local_model.py) chooses the next permitted check from a JSON schema. It can inspect either delivery stream and request the Tryton recording when available. The host binds the case and parameters. It removes completed checks and requires evidence for missing, repeated or mismatched deliveries and any available CRM recording before allowing an early finish.
3. Python computes the version gaps and arrival order. The model receives the comparisons, then chooses a finding or abstains. The six findings cover a late retry, a destination ahead of the sale, conflicting states, missing delivery, stale delivery and agreement.
4. The [validator](../guard/evidence.py) checks the finding against the observed records and SQL route. It allows one retry after removing an unsupported answer. Explicit abstention ends the run immediately. The report uses templates populated with checked facts. `verified` means the finding is supported by those observations. A live destination field can still be unknown.

Each case has at most four MCP reads, three planning turns and two diagnosis attempts. Queue listing is separate. A failed check cannot enable a repair. Only the dashboard's human approval flow can replay an eligible update in the sandbox.

The MCP server sees the original synthetic snapshot. The dashboard excludes custom queues and repaired cases from investigations and checks again for concurrent changes before returning a fresh result. The agent makes no live HubSpot calls.

## Reproduce the development run

The first implementation asked the small model to compare numeric records directly. Only 2 of 12 cases passed validation within the attempt limit. Moving arithmetic and chronological comparisons into Python made the remaining classification narrower and easier to check.

In the bundled run, 11 findings passed on the first attempt. HG-007 passed on the second. Both destinations lacked deliveries and the sale was still inside the waiting window. These cases informed the prompts and checks during development. They provide regression examples only. See the [separate 36-case evaluation](../evaluation/holdout/README.md) for first choices, retries and a comparison with rules alone. Analyst time saved remains unmeasured.

To replace the recordings and regenerate the portable demo, run the following with the local model available.

```sh
python -m guard.agent --queue all --record
python -m guard --export
python -m unittest discover -s tests -v
```

Review the JSON before committing a refresh. The CLI exits with status 2 on abstention or an input or service error. A completed batch can include abstentions. Timing and tool choices may vary across machines. Automated tests use scripted model responses and exercise the MCP transport with the optional SDK installed. Install `requirements-tryton.txt` as well to exercise the separate CRM integration tests.
