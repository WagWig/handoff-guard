# Does the model improve handoff diagnosis?

For these six structured findings, **I would use the rules and inspect only the required streams**. All three approaches matched a reference diagnosis on 36 synthetic sales. The agent took five retries, all on cases that required manual review. A simpler read plan used three fewer calls than the agent.

| Method | First choice correct | Final correct | MCP reads | Median | P90 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5 1.5B with validation | 31/36 | 36/36 | 105 | 1,925 ms | 2,712 ms |
| Rules, both streams | — | 36/36 | 108 | 4 ms | 6 ms |
| Rules, required streams only (post-hoc) | — | 36/36 | 102 | Unmeasured | Unmeasured |

The first-choice score was **86.1%**. The validator rejected five answers, removed each rejected choice and allowed one more attempt. The model corrected all five. There were no abstentions, service errors or incorrectly accepted answers. SQL independently chose the expected route 36 times. A correct route alone earns no credit for a diagnosis.

In the original experiment, the comparator read the overview and both delivery streams. It chose the first finding supported by the same deterministic validator available to the agent. Both methods used local MCP over stdio. Timings cover one sequential CPU run after server startup, with the agent followed by the comparator for each case. This experiment did not time human review.

## Could a simpler plan skip more reads?

The [saved traces](predictions.json) show that the model inspected HubSpot first in all 36 cases. It skipped ChurnZero on HG-106, HG-113 and HG-128. On HG-103, HG-123 and HG-135, the overview showed that only ChurnZero required inspection, yet the model still read both streams.

After seeing that pattern, I tested a [deterministic plan](baseline.py) that uses the validator's existing requirements. The overview flags missing, repeated or mismatched deliveries. The plan inspects the flagged streams and selects the first supported finding. If neither stream is flagged, the validator still requires one inspection.

Thirty sales required both streams and six required just one. Including the 36 overviews gives **36 + 60 + 6 = 102 reads**. The scorer derives that count offline, independently of model choices and before loading the answer key. A separate integration test verified the calls and findings against the MCP server. This is a retrospective comparison on the original cases. The original timing measurements apply only to the first two rows.

## How new were the cases?

The [36 histories](cases.json) were held out from development. Python reduces each history to a short comparison before asking the model for a diagnosis. The 36 histories yielded 28 distinct comparison texts. Some matched development comparisons exactly.

| Diagnosis input | First choice correct | Final correct |
| --- | ---: | ---: |
| Text already seen in development | 16/16 | 16/16 |
| New comparison text | 15/20 | 20/20 |

On the 18 cases needing review, the first choice matched the key 13 times. It matched on all six cases in each other route. The split deliberately emphasizes conflicts. The 20 new texts still use the same vocabulary and templates. These results cannot establish generalization to customer records or unfamiliar types of evidence.

## Five rejected answers

| Case | First choice | Accepted choice | Deciding observation |
| --- | --- | --- | --- |
| HG-103 | `late_retry` | `status_conflict` | ChurnZero reported both pending and active at v46. That disagreement takes precedence over the subsequent v45 event. |
| HG-105 | `stale` | `version_ahead` | HubSpot was missing. ChurnZero reached v11 while the sale was at v7. |
| HG-127 | `status_conflict` | `late_retry` | HubSpot went from v9 to v8. ChurnZero was also ahead, so `version_ahead` would also qualify. |
| HG-135 | `late_retry` | `version_ahead` | Two events arrived at the same second. The first reached v100 on a v99 sale, which takes precedence over the drop back to v99. |
| HG-136 | `consistent` | `late_retry` | The highest HubSpot version matched the sale, but the last arrival went backwards. A same-version conflict in ChurnZero also qualified. |

HG-136 exposes a limitation of a single-label score. The accepted finding identifies the marketing retry. A reviewer also needs to know that customer success reported incompatible stages. Five cases allow either of two equally actionable findings. A [separate audit](../destinations.md) scores the findings for both systems.

## Independence and provenance

The [protocol](protocol.md) was committed at `3d3ed12`. The inputs and [answer key](reference.json) were frozen at `6fd9d37`. One AI assistant designed the cases and assigned labels. A second AI assistant reviewed the policy and inputs without seeing the implementation, original labels or outcomes. The two passes agreed on all routes and sets of acceptable findings. The exercise shares the project's policy assumptions and has no external human adjudication.

The [collector](run.py) ran at `0009b69` with the investigator from `6c990a3`, unchanged prompts, SQL, model settings and evidence checks. It uses an isolated stdio server and never opens the answer key. The [first batch](predictions.json) was committed at `f3c6dea` and includes both accepted and rejected choices. The [offline scorer](score.py) checks input identity, case coverage and trace consistency before comparing against the key. Later instrumentation counts failed second requests even when the server returns no answer. The recorded batch had no such failures.

## What makes a trace valid?

The scorer replays the recorded reads against the frozen histories for every completed diagnosis or abstention. Removing the ChurnZero inspection from HG-136 invalidates the batch even if the recorded diagnosis still matches the key. A service failure may leave partial evidence and stays in the denominator. A wrong answer with complete evidence counts as a wrong answer.

## Reproduce

From the repository root, rescore the stored batch with standard Python. Open **Evaluation → Inspect holdout cases** in [demo.html](../../demo.html) for the case view.

```sh
python -m evaluation.holdout
python -m evaluation.holdout --details
```

The details include `minimal_reads` and `minimal_finding` per sale. To check the plan against real stdio calls, install the [MCP SDK](../../docs/mcp.md) and run the following integration tests. They skip when the SDK is absent.

```sh
python -m unittest discover -s tests -p test_holdout_runner.py -v
```

To collect a new batch, follow the [local Qwen instructions](../../docs/agent.md), including the MCP SDK. Use an unused output path. A rerun on these cases is a regression check.

```sh
python -m evaluation.holdout.run fresh-run.json
python -m evaluation.holdout fresh-run.json --details
```

The collector refuses to overwrite existing files. Failed investigations count against the score and yield a nonzero exit code. Invalid batches are rejected. Timing and model choices may vary. A future study could compare missed issues and time to decision for people reviewing fresh sales with and without an assisted summary.
