# Handoff Guard

Opal Harbor signed a contract. The sale reached marketing, but the onboarding record is missing. Then you read the buyer's email.

> Please keep the invoice date as signed. Move our onboarding kickoff to July 12 so it falls after our audit.

I'd fix the missing record and check the date with the account owner before anyone sends a welcome email. This prototype lets a revenue operations analyst make those decisions separately.

**[Download the offline demo](https://github.com/WagWig/handoff-guard/raw/refs/heads/main/demo.html)** and open it in a browser. All records are synthetic. No sign-in, API key or installation is required.

## A two-minute review

1. **Review queue → Opal Harbor.** Open the buyer notes and compare the model's interpretation with the keyword rule. Return to the handoff and preview a repair. Approval updates only the missing destination in the sandbox.
2. **Buyer notes → Norte Studio.** The model suggests postponing kickoff. Read what the buyer actually asked to postpone. A later email falls outside the 10:30 UTC cutoff.
3. **Evaluation → Try the case.** In HG-136, look for a second problem after you find the late marketing update. Compare your review with the agent's answer.

![A human approves a replay of version 8 to HubSpot. ChurnZero already has that version and stays untouched.](docs/flow.svg)

## The score that changed the design

The [MCP investigator](docs/agent.md) chose an acceptable diagnosis on its first attempt in 31 of 36 held-out synthetic cases. An evidence check rejected the other five choices. All five passed on retry. **The resulting 36/36 score hid a problem with the question I was asking.**

In HG-136, HubSpot received v34 after v35. The agent caught that. ChurnZero also reported two states for v35. The rubric accepted either answer. Across the batch, 11 sales had two different problems. A single finding per sale could account for at most 35 of 46 affected destinations. I kept the original predictions and added [a check for each destination](evaluation/destinations.md). It matched all 46 exceptions on the retrospective labels.

| Structured investigation | Accepted findings | MCP reads | Median local time |
| --- | ---: | ---: | ---: |
| Qwen2.5 1.5B with evidence checks | 36/36 | 105 | 1,925 ms |
| Rules reading both destinations | 36/36 | 108 | 4 ms |
| Rules reading only required evidence, added after the run | 36/36 | 102 | Unmeasured |

I'd keep rules for structured discrepancies. I then tried the model on [eight fictional buyer conversations](docs/context.md). It got seven timing decisions right, compared with six for a keyword rule. The rule deferred on Norte Studio. The model recommended a delay based on the invoice alone. I kept the original error visible and gave the model no authority to send messages or approve repairs.

The [evaluation protocol](evaluation/holdout/README.md) covers label generation, prompt overlap and retries. These exercises used synthetic data and AI-assisted labeling. There is no estimate of production accuracy or time saved. I used AI coding tools to build and test the prototype.

## What runs locally

- [SQLite](guard/reconcile.sql) compares each closed sale with simulated Salesforce, HubSpot and ChurnZero event streams. Version takes precedence over arrival time. Conflicts block replay. A missing update gets a 15-minute grace period, a demo assumption.
- [Python](guard/engine.py) rechecks version and eligibility at approval. The approval and simulated writes share one transaction. Retrying the same version cannot duplicate a delivery. A live pilot would need authenticated reviewers, durable jobs, per-destination idempotency and recovery after partial writes.
- [Read-only MCP tools](docs/mcp.md) expose evidence to the local investigator. Open **Agent investigation · HG-009** to inspect a recorded run. In **CRM check**, compare a quote with a confirmed sale from a disposable [Tryton CRM](docs/tryton.md) instance. The optional [HubSpot reader](docs/hubspot.md) has only been tested against simulated HTTP responses.

## Reproduce

Use Python 3.10+ with SQLite. The default dashboard and scoring commands use the standard library. The [offline HTML](demo.html) replays saved outcomes. The local server runs SQL on each approval.

```sh
python -m guard
```

Open [localhost](http://127.0.0.1:8787/). The server shares an in-memory database across tabs. Reset or restart to discard changes. To load another synthetic queue, copy [the fixtures](guard/fixtures.json) and run `python -m guard --data my-queue.json`.

```sh
python -m unittest discover -s tests
python -m guard.evaluation
python -m evaluation.holdout
python -m evaluation.destinations
python -m guard.context
python -m guard --export
```

The last command rebuilds `demo.html`. For the full integration suite use Python 3.13 in a virtual environment and install `requirements-tryton.txt` and `requirements-mcp.txt`. See the [local model guide](docs/agent.md) for fresh inference and the [policy tests](evaluation/README.md) for the original regression cases.
