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
