# Does a correct headline cover both destinations?

This is a retrospective audit of the 36 sales in the [first batch](holdout/README.md).
We saw the original results before deciding to examine this question. Do not use
these examples as a new validation set.

## What to measure

A closed sale has two destinations. Assign one primary finding per destination
using the precedence in the [original protocol](holdout/protocol.md). Preserve a
missing or stale record even when a conflict elsewhere blocks the whole sale.
Two delivery problems can have the same label. Multiple anomalies *inside*
one destination still collapse to one finding.

An AI reviewer labeled [the 72 destinations](destination_key.json) from raw
arrival tuples and the written policy, without seeing the original answer key,
implementation or predictions. The labels are synthetic and have no external
human adjudication. The key belongs to the scorer only.

- Count a sale as complete when both destination labels agree with the key.
- For exception coverage, count only pairs of destination and finding where
  the expected finding is not `consistent`. Count false alarms separately.
- Compare with the one label saved for each original investigation. Give it
  credit for **every** affected destination with that label, even when the
  person reading it would have to infer which system was involved. This is an
  optimistic ceiling on label coverage. It does not assess the full narrative,
  what a person saw in raw evidence, or how long a decision took.
- Keep the recorded model output, retry counts and original score unchanged.
  Additional findings come from deterministic checks over recorded evidence.
  Neither the new key nor a model prediction can authorize a replay.

## Results on the archived run

Run `python -m evaluation.destinations` from the project root. The command
reconstructs the evidence for each successful trace using SQLite. It needs
neither a model server nor the MCP SDK. The optional integration test plays
the saved choices against the actual MCP server over stdio.

| Output | Affected destinations covered |
| --- | ---: |
| Recorded model label after validation, best possible attribution | 35 / 46 |
| Recorded rules-only label, best possible attribution | 35 / 46 |
| One deterministic check per destination | 46 / 46 |

Of 36 sales, six matched both systems, 14 had one exception and 16 had two.
In five of those 16, both destinations had the same kind of problem. The other
11 needed two different findings. For example, HG-119 has an unexpected
HubSpot stage and a missing ChurnZero delivery. The missing record matters to
the reviewer even though the stage conflict takes precedence in the SQL route.

The new checks agreed on 72 of 72 destination labels, including 26 matching
destinations. There were zero false alarms and zero missing reports in this
run. An abstention or failed run gets no checks and stays in the denominator.
The earlier agent still proposed one finding per case. The extra coverage
comes from the reporting logic. The classifier did not get a second test set.

## Try the tradeoff

Open [the offline demo](../demo.html), select **Evaluation → Try the case**,
and compare the events before revealing the checks. The exercise compares
your answers to the deterministic policy. It does not collect timing or
responses. To study human performance, use fresh cases and randomly assign
reviewers to see one summary or both checks. Measure missed destinations
and decision time separately. Avoid showing someone the same case twice.
