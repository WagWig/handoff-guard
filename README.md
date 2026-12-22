# Handoff Guard

Cedar Labs signed at 10:02. Customer success started onboarding two minutes later. At 10:27, a retry still listed the buyer as a prospect. Should marketing receive the sale again, or could that overwrite a newer decision?

Handoff Guard is a local prototype for revenue operations teams. It compares a closed sale with its downstream records, shows what changed and asks for approval before replaying a missed update.

![A human approves a replay of version 8 to HubSpot. ChurnZero already has that version and stays untouched.](docs/flow.svg)

## Try it in a minute

Download [demo.html](demo.html) with GitHub's **Download raw file** button and open it in a browser. The file works offline. All companies, people, events and deal amounts in the simulation are synthetic.

1. **Cedar Labs** · Compare the 10:27 timestamp with the version on that delivery. Choose **Preview repair**, check the destination and select **Approve in sandbox**. The history now shows an approval and a single HubSpot update.
2. **Quartz Field** · Select **Manual review** and open this account. Both statuses look right, but ChurnZero is one version ahead of Salesforce. Replaying the sale could discard a newer update. The action is blocked.
3. **Agent investigation · HG-009** · Open the recorded investigation for Drift Orchard. Expand **MCP calls** to see how the model checked an out-of-order retry and what it learned from the sales record.
4. **CRM check** · Compare **Issue quote** with **Confirm sale** for Drift Orchard. The recorded Tryton run shows exactly when the opportunity became a win. Open **View handoff** to see why the marketing retry still needs review.
5. **Evaluation → Try the case** · Read the two delivery histories for HG-136 and choose a finding for each. Check your review, then compare it with the model's single answer. The selector lets you practice on all 36 cases.

The simulation uses a fixed clock, June 12, 2026 at 10:30 UTC. Salesforce, HubSpot and ChurnZero in the queue represent hypothetical delivery streams. The dashboard makes no external CRM calls. The optional connectors below run independently.

## Investigate a discrepancy

In [the HG-009 run](docs/agent-runs.json), a local model checks the HubSpot delivery history and the recorded Tryton opportunity. The sale is confirmed. The last marketing update carries an older version. Only the person with access to the saved contact can resolve that uncertainty.

The model chooses which read-only MCP tools to call and proposes a diagnosis. Python checks the evidence, constructs the report and can reject the diagnosis. SQL determines the available action. The agent has no approval tool.

The standalone demo and default dashboard show labeled recordings. To run a new investigation, follow the [local model setup](docs/agent.md), then choose the CLI or the dashboard.

```sh
python -m guard.agent HG-009
python -m guard --agent
```

## Did the agent help?

On [36 held-out synthetic sales](evaluation/holdout/README.md), the model chose a valid diagnosis on its first attempt in **31 cases**. All five misses involved manual review. After validation and one retry each, the agent and the rules-only comparator both matched the key in all 36 cases.

The agent used 105 MCP reads against 108 for rules alone. Median local execution took 1,925 ms with the agent and 4 ms with rules. For this fixed set of findings, I would keep the rules.

Run `python -m evaluation.holdout` to rescore the recorded batch offline. The [evaluation report](evaluation/holdout/README.md) covers prompt overlap, the five rejected choices and the limits of this comparison.

## What did a perfect case score miss?

At 10:25 in HG-136, HubSpot received v34 after v35. The agent correctly flagged an older retry. Five minutes later ChurnZero reported `pending` for v35 after reporting `active` for the same version. The original scoring rule accepted either answer. An operator checking only HubSpot could leave onboarding unresolved.

I revisited the same cases and scored each destination separately. **11 sales had two different issues.** A single label could cover at most 35 of 46 affected destinations, even with credit for both systems when they had the same issue. The report now shows one rule-based check for each destination and cites the supporting events. All 46 exceptions matched the retrospective key.

Run `python -m evaluation.destinations` to reproduce the [coverage audit](evaluation/destinations.md). The model choices and approval policy are unchanged. The review drill runs in the browser and saves no responses. Whether it improves human decisions remains unmeasured.

## Verify a stored record

The latest marketing event in HG-009 says prospect v4. The highest version ever delivered says customer v5. Did the destination actually retain the newer state? The query preserves v5 but routes the handoff to review. Two checks answer different parts of the investigation.

| Question | Evidence | How to reproduce |
| --- | --- | --- |
| Was the sale confirmed? | A real, disposable **Tryton** instance. The opportunity moves through `lead`, `opportunity`, `converted` and `won`. The quote alone is insufficient. | [Local setup](docs/tryton.md) · [Recorded field checks](docs/tryton-run.json) |
| Is the contact marked as a customer? | An optional **HubSpot** reader for a single synthetic contact in a verified developer test account. Tested against simulated HTTP responses only. | [Test account instructions](docs/hubspot.md) |

To collect a fresh set of observations and inspect it in the browser, use Python 3.13 in an isolated virtual environment.

```sh
python -m pip install -r requirements-tryton.txt
python -m guard.tryton_demo --serve
```

Open [the dashboard](http://127.0.0.1:8787/) after initialization. This starts the CRM locally, runs the scenario once and displays its four reads. The reader never changes the sales record. A separate scenario driver advances the synthetic sale. No comparison grants permission to replay events or establishes campaign membership.

## Run the Python service

Use Python 3.10+ with SQLite window functions. The core app uses the standard library. From the repository root run

```sh
python -m guard
```

Open [the local dashboard](http://127.0.0.1:8787/). The service binds to loopback and shares one in-memory database across tabs. Refreshing reads the current state. Resetting or restarting discards all changes.

To experiment with a different queue, copy [the example data](guard/fixtures.json), add a synthetic sale and run `python -m guard --data my-queue.json`. Keep timestamps at or before the demo cutoff. The [evaluation input](evaluation/fixtures.json) stays fixed, so a new account needs no reference label. Reset restores the loaded queue.

| Interface | Behavior |
| --- | --- |
| Offline HTML | Replays independent before/after snapshots generated by the Python engine. Reload to start over. |
| Local dashboard | Runs SQL against SQLite and rechecks the current record on every approval. |
| [MCP server](docs/mcp.md) | Exposes four read-only tools for listing cases, comparing systems, checking arrival order and reading recorded CRM stages. |
| [Local investigator](docs/agent.md) | Queries the original synthetic queue through MCP. Requires an optional local model for fresh runs. |

## Decision policy

Assume a single closed opportunity per case and a version number carried from the source to each destination. The 15-minute delivery window is an explicit demo assumption. Actual version semantics, mappings and delivery guarantees would need agreement with the system owners.

| Priority | Evidence | Action |
| --- | --- | --- |
| 1 | Older version arrived last, destination ahead, conflicting states at its highest version, or unexpected status at the source version | **Review** the saved record with the owner. Block replay. |
| 2 | HubSpot has `customer` and ChurnZero has `active` at the sale version | **Clear** immediately. |
| 3 | A delivery is missing or stale and the sale is less than 15 minutes old | **Wait** for normal delivery. |
| 4 | A missing or stale delivery remains at or after 15 minutes | **Repair** only the affected destinations after approval. |

[Reconciliation SQL](guard/reconcile.sql) ranks deliveries per deal and destination by business version, then timestamp and sequence. This keeps a late retry from reversing a newer event. It preserves missing destinations with a left join and checks conflicting records before choosing an action. Raw retries stay visible in the timeline without inflating deal totals.

[The Python engine](guard/engine.py) checks the submitted sale version and eligibility again, records approval and appends the simulated deliveries in one SQLite transaction. It runs the query again before committing. Retrying an approved action for the same deal and version creates no duplicate writes.

## Reproduce the checks

```sh
python -m unittest discover -s tests -v
python -m guard.evaluation
python -m evaluation.holdout
python -m evaluation.destinations
python -m guard --export
```

The last command regenerates `demo.html` after changes to the fixtures, policy or interface. The optional CRM and MCP integration tests skip without their respective packages. To run the full suite install `requirements-tryton.txt` and [the MCP SDK](docs/mcp.md) in the same environment.

| Policy | Repairs proposed | Incorrect proposals | Eligible repairs missed |
| --- | ---: | ---: | ---: |
| Destination statuses only | 7 | 3 | 0 |
| SQL policy | 4 | 0 | 0 |

The simpler rule would repair two recent handoffs and one conflict. It would also clear a newer-version conflict and a late retry that both deserve investigation. These are [designed regression scenarios](evaluation/README.md). Production accuracy, time saved and financial impact remain unmeasured.

## What a live pilot would need

Start in read-only mode. Verify how accounts and opportunities map across systems, measure normal delivery delays and review disagreements with operations staff. Compare time to a human decision and missed conflicts on independently labeled cases before enabling writes.

A local SQLite transaction cannot roll back an external API call. A live connector would need authenticated approvers, durable per-destination jobs, version checks at write time, idempotency keys, retries with backoff and a way to reconcile partial failures. Keep any assistant limited to retrieving evidence.
